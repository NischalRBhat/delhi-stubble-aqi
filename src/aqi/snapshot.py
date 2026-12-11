"""Static snapshot of our derived outputs (ADR-011): the public dashboard and sample_data/.

uv run python -m aqi.snapshot [--out sample_data/snapshot]

Writes small parquet/JSON files that `aqi.static` serves with the same response shapes as the
API, so the dashboard runs without PostgreSQL, API keys or the model files. Only derived
outputs, never raw rows (licences: docs/data_sources.md):

* predictions.parquet   forecasts of the active models (ml.predictions)
* observed.parquet      Delhi daily PM2.5: median over valid sites (clean.delhi_daily)
* attribution.parquet   daily stubble share, both variants (ml.attribution_daily)
* fire_grid.parquet     VIIRS NOAA-20 detections per IST day and 0.1° cell: count and FRP sum,
                        by confidence class, in-season days only (same rules as API /fires)
* path_wind.parquet     daily path wind at 100 m (our feature, from ERA5 via Open-Meteo)
* whatif.parquet        what-if nowcast per in-season day for 0, 10, ..., 100 % fewer fires
* regions.geojson       simplified Natural Earth admin-1 outlines
* monitoring.json       model-health report at snapshot time
* meta.json             snapshot time, git sha, active models, row counts, credits
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import text

from aqi.config import PROJECT_ROOT

log = logging.getLogger("aqi.snapshot")

DEFAULT_OUT = PROJECT_ROOT / "sample_data" / "snapshot"
SEASONS = (2018, 2019, 2020, 2021, 2025, 2026)
CELL = 0.1
REDUCTIONS = tuple(range(0, 101, 10))
FIRE_SOURCES = ("VIIRS_NOAA20_SP", "VIIRS_NOAA20_NRT")


def season_days(season: int) -> tuple[date, date]:
    """Dashboard season window (Sep 15 - Dec 15)."""
    return date(season, 9, 15), date(season, 12, 15)


def _frame(conn, sql: str, **params) -> pd.DataFrame:
    res = conn.execute(text(sql), params)
    return pd.DataFrame(res.fetchall(), columns=list(res.keys()))


def predictions(conn) -> pd.DataFrame:
    return _frame(
        conn,
        """
        SELECT p.run_id, p.issue_date, p.horizon, p.target_date, p.p10, p.p50, p.p90,
               p.p_severe, p.alert
        FROM ml.predictions p
        JOIN ml.model_registry m ON m.run_id = p.run_id AND m.horizon = p.horizon AND m.is_active
        ORDER BY p.issue_date, p.horizon""",
    )


def observed(conn) -> pd.DataFrame:
    return _frame(
        conn,
        """
        SELECT date_ist AS date, pm25, p25, p75, n_stations AS n_sites FROM clean.delhi_daily
        WHERE is_valid ORDER BY date_ist""",
    )


def attribution(conn) -> pd.DataFrame:
    return _frame(
        conn,
        """
        SELECT date_ist AS date, variant, season, pm25_obs, pm25_pred, pm25_nofire, fire_ugm3,
               stubble_share, share_lo, share_hi
        FROM ml.attribution_daily ORDER BY variant, date_ist""",
    )


def fire_grid(conn, seasons=SEASONS) -> pd.DataFrame:
    """Per IST day, confidence class and cell; SP preferred over NRT per day (as API /fires)."""
    parts = []
    for s in seasons:
        a, b = season_days(s)
        parts.append(
            _frame(
                conn,
                """
            WITH f AS (
                SELECT (acq_ts_utc AT TIME ZONE 'Asia/Kolkata')::date AS date, source,
                       confidence, lat, lon, frp
                FROM raw.fire_points
                WHERE source = ANY(:src)
                  AND acq_ts_utc >= (CAST(:a AS date)::timestamp AT TIME ZONE 'Asia/Kolkata')
                  AND acq_ts_utc < ((CAST(:b AS date) + 1)::timestamp AT TIME ZONE 'Asia/Kolkata')
            ), sp_days AS (SELECT DISTINCT date FROM f WHERE source = :sp)
            SELECT f.date, f.confidence AS conf,
                   floor(f.lat / :c) * :c + :c / 2 AS lat, floor(f.lon / :c) * :c + :c / 2 AS lon,
                   count(*) AS n, sum(f.frp) AS frp_sum
            FROM f LEFT JOIN sp_days d ON d.date = f.date
            WHERE f.source = :sp OR d.date IS NULL
            GROUP BY 1, 2, 3, 4""",
                src=list(FIRE_SOURCES),
                sp=FIRE_SOURCES[0],
                a=a,
                b=b,
                c=CELL,
            )
        )
    df = pd.concat(parts, ignore_index=True)
    df["lat"], df["lon"] = df["lat"].astype(float).round(4), df["lon"].astype(float).round(4)
    df["frp_sum"] = df["frp_sum"].astype(float).round(1)
    df["n"] = df["n"].astype("int32")
    return df.sort_values(["date", "conf", "lat", "lon"], ignore_index=True)


def path_wind(conn) -> pd.DataFrame:
    return _frame(
        conn,
        """
        SELECT date_ist AS date, (features->>'path_u100')::float AS u100,
               (features->>'path_v100')::float AS v100
        FROM features.daily ORDER BY date_ist""",
    ).dropna()


def whatif(conn, seasons=SEASONS) -> pd.DataFrame:
    from aqi.models.whatif import MODEL_FILE, WhatIfModel, frame_for

    if not MODEL_FILE.exists():
        raise FileNotFoundError("what-if model missing: run `python -m aqi.models.whatif`")
    model = WhatIfModel.load()
    out = []
    for s in seasons:
        x = frame_for(conn, *season_days(s))
        if x.empty:
            continue
        for pct in REDUCTIONS:
            r = model.scenario(x, pct / 100).assign(reduction_pct=pct)
            r.index = pd.Index(pd.to_datetime(r.index).date, name="date")
            out.append(r.reset_index())
    df = pd.concat(out, ignore_index=True)
    return df[["date", "reduction_pct", "pm25_pred", "pm25_scenario", "pm25_nofire"]]


def regions() -> dict:
    from aqi.api.main import _regions_geojson

    return _regions_geojson()


def write(out: Path = DEFAULT_OUT) -> dict:
    from aqi.api.texts import CREDITS, DISCLAIMER
    from aqi.db import get_engine
    from aqi.models import tracking
    from aqi.models.monitoring import report

    out.mkdir(parents=True, exist_ok=True)
    counts = {}
    with get_engine().connect() as conn:
        tables = {
            "predictions": predictions(conn),
            "observed": observed(conn),
            "attribution": attribution(conn),
            "fire_grid": fire_grid(conn),
            "path_wind": path_wind(conn),
            "whatif": whatif(conn),
        }
        mon = report(conn)
        models = [
            dict(r._mapping)
            for r in conn.execute(
                text(
                    "SELECT horizon, run_id, model_name FROM ml.model_registry WHERE is_active "
                    "ORDER BY horizon"
                )
            )
        ]
    for name, df in tables.items():
        df.to_parquet(out / f"{name}.parquet", index=False, compression="zstd")
        counts[name] = len(df)
    (out / "regions.geojson").write_text(json.dumps(regions()), encoding="utf-8")
    (out / "monitoring.json").write_text(json.dumps(mon, default=str), encoding="utf-8")
    meta = {
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_sha": tracking.git_sha(),
        "active_models": models,
        "rows": counts,
        "disclaimer": DISCLAIMER,
        "credits": CREDITS,
        "contents": "Derived outputs only (ADR-011); no raw FIRMS, OpenAQ or Open-Meteo rows.",
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    size = sum(p.stat().st_size for p in out.iterdir())
    log.info("snapshot -> %s: %s, %.1f MB", out, counts, size / 1e6)
    return {"rows": counts, "mb": round(size / 1e6, 2)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    a = ap.parse_args(argv)
    write(a.out)
    return 0


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    sys.exit(main())
