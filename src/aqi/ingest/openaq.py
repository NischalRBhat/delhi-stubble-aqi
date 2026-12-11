"""OpenAQ v3: Delhi PM2.5/PM10 stations + hourly values -> raw.stations, raw.sensors,
raw.aq_measurements. Rate limits (~60/min, ~2000/h) -> requests are paced at 2 s."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta

import pandas as pd
from sqlalchemy import Connection, text

from aqi.config import get_settings
from aqi.constants import AQ_RADIUS_KM, DELHI_LAT, DELHI_LON
from aqi.ingest.base import upsert
from aqi.ingest.http import HttpClient

BASE = "https://api.openaq.org/v3"
PARAMETERS = {"pm25", "pm10"}
# Reference-grade monitors only (decision 2026-12-03): low-cost AirGradient and unlabelled
# "N/A" providers are excluded. 'caaqm' mirrors CPCB stations; dedup happens in Phase 2.
REFERENCE_PROVIDERS = ("CPCB", "caaqm", "AirNow")
PAGE_LIMIT = 1000
CHUNK_DAYS = 92

_client: HttpClient | None = None


def client() -> HttpClient:
    global _client
    if _client is None:
        key = get_settings().openaq_api_key.get_secret_value()
        if not key:
            raise RuntimeError("OPENAQ_API_KEY is empty in .env")
        _client = HttpClient("openaq", min_interval_s=2.0, cache=True, headers={"X-API-Key": key})
    return _client


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _utc(obj: dict | None) -> str | None:
    return (obj or {}).get("utc")


def parse_locations(results: list[dict]) -> tuple[pd.DataFrame, pd.DataFrame]:
    st, se = [], []
    for loc in results:
        sensors = [s for s in loc.get("sensors", []) if s["parameter"]["name"] in PARAMETERS]
        if not sensors:
            continue
        c = loc.get("coordinates") or {}
        st.append(
            {
                "location_id": loc["id"],
                "name": loc.get("name"),
                "lat": c.get("latitude"),
                "lon": c.get("longitude"),
                "provider": (loc.get("provider") or {}).get("name"),
                "owner": (loc.get("owner") or {}).get("name"),
                "timezone": loc.get("timezone"),
                "first_ts_utc": _utc(loc.get("datetimeFirst")),
                "last_ts_utc": _utc(loc.get("datetimeLast")),
                "distance_km": round(
                    haversine_km(DELHI_LAT, DELHI_LON, c.get("latitude"), c.get("longitude")), 2
                )
                if c.get("latitude") is not None
                else None,
            }
        )
        for s in sensors:
            se.append(
                {
                    "sensor_id": s["id"],
                    "location_id": loc["id"],
                    "parameter": s["parameter"]["name"],
                    "units": s["parameter"].get("units"),
                }
            )
    return pd.DataFrame(st), pd.DataFrame(se)


def discover(conn: Connection) -> tuple[int, int]:
    """Refresh stations + sensors within AQ_RADIUS_KM of Delhi."""
    results, page = [], 1
    while True:
        d = client().get_json(
            f"{BASE}/locations",
            {
                "coordinates": f"{DELHI_LAT},{DELHI_LON}",
                "radius": AQ_RADIUS_KM * 1000,
                "limit": PAGE_LIMIT,
                "page": page,
            },
            use_cache=False,
        )
        res = d.get("results", [])
        results += res
        if len(res) < PAGE_LIMIT:
            break
        page += 1
    st, se = parse_locations(results)
    n = upsert(conn, "raw.stations", st, ["location_id"])
    upsert(conn, "raw.sensors", se, ["sensor_id"])
    return len(st), n


def parse_hours(results: list[dict], sensor_id: int) -> pd.DataFrame:
    rows = []
    for r in results:
        period = r.get("period") or {}
        rows.append(
            {
                "sensor_id": sensor_id,
                "ts_utc": _utc(period.get("datetimeFrom")),
                "value": r.get("value"),
                "coverage_pct": (r.get("coverage") or {}).get("percentComplete"),
            }
        )
    df = pd.DataFrame(rows)
    if not df.empty:
        df["ts_utc"] = pd.to_datetime(df["ts_utc"], utc=True)
        df = df.dropna(subset=["ts_utc"])
    return df


def make_loader(sensor_id: int):
    def load(conn: Connection, start: date, end: date) -> tuple[int, int]:
        frm = datetime.combine(start, datetime.min.time(), tzinfo=UTC)
        to = datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=UTC)
        frames, page = [], 1
        while True:
            d = client().get_json(
                f"{BASE}/sensors/{sensor_id}/hours",
                {
                    "datetime_from": frm.isoformat().replace("+00:00", "Z"),
                    "datetime_to": to.isoformat().replace("+00:00", "Z"),
                    "limit": PAGE_LIMIT,
                    "page": page,
                },
            )
            res = d.get("results", [])
            frames.append(parse_hours(res, sensor_id))
            if len(res) < PAGE_LIMIT:
                break
            page += 1
        df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        if not df.empty:
            df = df[(df.ts_utc >= frm) & (df.ts_utc < to)]
        return len(df), upsert(conn, "raw.aq_measurements", df, ["sensor_id", "ts_utc"])

    return load


def parse_sensor(result: dict) -> dict:
    """One /sensors/{id} result -> its own availability range."""
    return {
        "sensor_id": result["id"],
        "first_ts_utc": _utc(result.get("datetimeFirst")),
        "last_ts_utc": _utc(result.get("datetimeLast")),
    }


def refresh_sensor_ranges(conn: Connection, parameters: set[str]) -> int:
    """Fetch each in-scope sensor's own datetimeFirst/Last (one paced request per sensor)."""
    ids = conn.execute(
        text(
            "SELECT se.sensor_id FROM raw.sensors se JOIN raw.stations st USING (location_id) "
            "WHERE st.provider = ANY(:p) AND se.parameter = ANY(:par) ORDER BY 1"
        ),
        {"p": list(REFERENCE_PROVIDERS), "par": sorted(parameters)},
    ).scalars()
    rows = []
    for sid in ids:
        d = client().get_json(f"{BASE}/sensors/{sid}", use_cache=False)
        res = d.get("results") or []
        if res:
            rows.append(parse_sensor(res[0]))
    if not rows:
        return 0
    df = pd.DataFrame(rows)
    for c in ("first_ts_utc", "last_ts_utc"):
        df[c] = pd.to_datetime(df[c], utc=True)
    n = 0
    for r in df.itertuples(index=False):
        n += conn.execute(
            text("UPDATE raw.sensors SET first_ts_utc=:f, last_ts_utc=:l WHERE sensor_id=:s"),
            {
                "f": None if pd.isna(r.first_ts_utc) else r.first_ts_utc.to_pydatetime(),
                "l": None if pd.isna(r.last_ts_utc) else r.last_ts_utc.to_pydatetime(),
                "s": int(r.sensor_id),
            },
        ).rowcount
    return n


def sensors_for(
    conn: Connection, start: date, end: date, parameters: set[str]
) -> list[tuple[int, date, date]]:
    """In-scope sensors active within [start, end], clipped to each sensor's own range.

    Sensors without a known range (refresh not run / API gave none) are skipped, not guessed.
    """
    rows = conn.execute(
        text(
            "SELECT se.sensor_id, se.first_ts_utc, se.last_ts_utc FROM raw.sensors se "
            "JOIN raw.stations st USING (location_id) "
            "WHERE st.provider = ANY(:p) AND se.parameter = ANY(:par) "
            "AND se.first_ts_utc IS NOT NULL AND se.last_ts_utc IS NOT NULL "
            "ORDER BY se.sensor_id"
        ),
        {"p": list(REFERENCE_PROVIDERS), "par": sorted(parameters)},
    ).all()
    out = []
    for sid, first, last in rows:
        a, b = max(start, first.date()), min(end, last.date())
        if a <= b:
            out.append((sid, a, b))
    return out
