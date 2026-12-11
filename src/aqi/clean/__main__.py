"""Build the clean layer from raw.* (idempotent upserts; each build is logged in meta.ingest_log).

uv run python -m aqi.clean aq        # QC hourly PM -> clean.aq_hourly, station_daily, delhi_daily
uv run python -m aqi.clean fire      # clean.fire_daily
uv run python -m aqi.clean weather   # clean.weather_daily
uv run python -m aqi.clean all
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date

import pandas as pd
from sqlalchemy import Connection, text

from aqi.clean import aq_qc, daily
from aqi.config import PROJECT_ROOT
from aqi.constants import DELHI_LAT, DELHI_LON
from aqi.db import get_engine
from aqi.ingest.base import run_window, upsert

log = logging.getLogger("aqi.clean")

# Hour of the IST day = hour of (ts_utc AT TIME ZONE 'Asia/Kolkata').
IST_DAY = "(ts_utc AT TIME ZONE 'Asia/Kolkata')::date"

FIRE_SQL = f"""
WITH f AS (
  SELECT (acq_ts_utc AT TIME ZONE 'Asia/Kolkata')::date AS date_ist,
         regexp_replace(source, '_(SP|NRT)$', '') AS family,
         coalesce(state, 'untagged') AS state,
         frp, confidence,
         2 * 6371 * asin(sqrt(
             power(sin(radians(lat - {DELHI_LAT}) / 2), 2) +
             cos(radians({DELHI_LAT})) * cos(radians(lat)) *
             power(sin(radians(lon - {DELHI_LON}) / 2), 2))) AS dist_km
  FROM raw.fire_points
  WHERE acq_ts_utc >= :a AND acq_ts_utc < :b
)
INSERT INTO clean.fire_daily (date_ist, family, state, ring_km, n, n_hi, frp_sum, frp_p90)
SELECT date_ist, family, state,
       CASE WHEN dist_km < 150 THEN '0-150' WHEN dist_km < 300 THEN '150-300'
            WHEN dist_km < 500 THEN '300-500' ELSE '500+' END AS ring_km,
       count(*), count(*) FILTER (WHERE confidence IN ('n', 'h')),
       coalesce(sum(frp), 0), percentile_cont(0.9) WITHIN GROUP (ORDER BY frp)
FROM f GROUP BY 1, 2, 3, 4
ON CONFLICT (date_ist, family, state, ring_km) DO UPDATE SET
  n = EXCLUDED.n, n_hi = EXCLUDED.n_hi, frp_sum = EXCLUDED.frp_sum, frp_p90 = EXCLUDED.frp_p90
RETURNING 1
"""

WEATHER_SQL = f"""
WITH w AS (
  SELECT *, {IST_DAY} AS date_ist,
         extract(hour FROM ts_utc AT TIME ZONE 'Asia/Kolkata') AS hr_ist
  FROM raw.weather_hourly
  WHERE ts_utc >= :a AND ts_utc < :b
)
INSERT INTO clean.weather_daily
SELECT grid_id, date_ist, count(*),
       avg(t2m), min(t2m), max(t2m), avg(rh), avg(dewpoint), avg(sp), sum(precip),
       avg(ws10), avg(ws100), avg(u10), avg(v10), avg(u100), avg(v100),
       avg(blh), min(blh), min(blh) FILTER (WHERE hr_ist < 7),
       count(*) FILTER (WHERE ws10 < 1.0)
FROM w GROUP BY 1, 2
ON CONFLICT (grid_id, date_ist) DO UPDATE SET
  n_hours = EXCLUDED.n_hours, t2m_mean = EXCLUDED.t2m_mean, t2m_min = EXCLUDED.t2m_min,
  t2m_max = EXCLUDED.t2m_max, rh_mean = EXCLUDED.rh_mean, dewpoint_mean = EXCLUDED.dewpoint_mean,
  sp_mean = EXCLUDED.sp_mean, precip_sum = EXCLUDED.precip_sum, ws10_mean = EXCLUDED.ws10_mean,
  ws100_mean = EXCLUDED.ws100_mean, u10_mean = EXCLUDED.u10_mean, v10_mean = EXCLUDED.v10_mean,
  u100_mean = EXCLUDED.u100_mean, v100_mean = EXCLUDED.v100_mean, blh_mean = EXCLUDED.blh_mean,
  blh_min = EXCLUDED.blh_min, blh_night_min = EXCLUDED.blh_night_min,
  calm_hours = EXCLUDED.calm_hours
RETURNING 1
"""


def _bounds(start: date, end: date) -> dict:
    """UTC bounds covering the IST days start..end (IST = UTC+5:30)."""
    a = pd.Timestamp(start).tz_localize("Asia/Kolkata").tz_convert("UTC")
    b = (pd.Timestamp(end) + pd.Timedelta(days=1)).tz_localize("Asia/Kolkata").tz_convert("UTC")
    return {"a": a.to_pydatetime(), "b": b.to_pydatetime()}


def load_fire(conn: Connection, start: date, end: date) -> tuple[int, int]:
    n = len(conn.execute(text(FIRE_SQL), _bounds(start, end)).all())
    return n, n


def load_weather(conn: Connection, start: date, end: date) -> tuple[int, int]:
    n = len(conn.execute(text(WEATHER_SQL), _bounds(start, end)).all())
    return n, n


def load_aq(conn: Connection, start: date, end: date) -> tuple[int, int]:
    p = _bounds(start, end)
    hourly = pd.read_sql(
        text(
            "SELECT m.sensor_id, s.location_id, s.parameter, m.ts_utc, m.value "
            "FROM raw.aq_measurements m JOIN raw.sensors s USING (sensor_id) "
            "WHERE m.ts_utc >= :a AND m.ts_utc < :b"
        ),
        conn,
        params=p,
    )
    hourly["ts_utc"] = pd.to_datetime(hourly["ts_utc"], utc=True)
    hourly["qc_flags"] = aq_qc.qc_flags(hourly)
    counts = aq_qc.flag_counts(hourly["qc_flags"])
    n = len(hourly)
    n_after_overlap = n - counts["overlap_00"]
    log.info("AQ QC: %d raw rows; %d overlap :00 rows set aside", n, counts["overlap_00"])
    for name, c in counts.items():
        if name != "overlap_00":
            log.info(
                "  QC %-13s %8d rows (%.2f%% of de-overlapped)", name, c, 100 * c / n_after_overlap
            )
    removed = int(((hourly["qc_flags"] & ~aq_qc.OVERLAP) != 0).sum())
    log.info("  QC total removed %d (%.2f%%)", removed, 100 * removed / n_after_overlap)
    if not counts["pm25_gt_pm10"]:
        log.info("  QC pm25_gt_pm10 not applicable: no pm10 rows ingested")

    up = upsert(conn, "clean.aq_hourly", hourly, ["sensor_id", "ts_utc"])

    stations = pd.read_sql(text("SELECT location_id, name, provider FROM raw.stations"), conn)
    sd = daily.station_daily(hourly, stations)
    up += upsert(conn, "clean.station_daily", sd, ["location_id", "date_ist", "parameter"])
    dd = daily.delhi_daily(sd, "pm25")
    up += upsert(conn, "clean.delhi_daily", dd, ["date_ist"])
    log.info(
        "station_daily %d rows (%d valid); delhi_daily %d days (%d valid city-days)",
        len(sd),
        int(sd["is_valid"].sum()),
        len(dd),
        int(dd["is_valid"].sum()),
    )
    return n, up


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m aqi.clean")
    ap.add_argument("what", choices=["aq", "fire", "weather", "all"])
    ap.add_argument("--start", type=date.fromisoformat, default=date(2018, 1, 1))
    ap.add_argument("--end", type=date.fromisoformat, default=date(2026, 11, 30))
    args = ap.parse_args(argv)

    (PROJECT_ROOT / "logs").mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(PROJECT_ROOT / "logs" / "clean.log", encoding="utf-8"),
        ],
    )
    jobs = {"aq": load_aq, "fire": load_fire, "weather": load_weather}
    todo = list(jobs) if args.what == "all" else [args.what]
    failed = 0
    for name in todo:
        r = run_window(f"clean:{name}", args.start, args.end, jobs[name], force=True)
        failed += r.status == "failed"
        if r.error:
            log.error("clean:%s failed: %s", name, r.error[:500])
    get_engine().dispose()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
