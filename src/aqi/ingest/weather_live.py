"""Open-Meteo forecast API (model ecmwf_ifs): recent past + today -> raw.weather_live (ADR-010).

Covers the hours the ERA5 archive does not have yet (it lags about 5 days), so live features can
be built. One request for all grid points (10 variables, <= 2 weeks: about one call per point
under Open-Meteo's counting). Never cached: recent model output changes between runs.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
from sqlalchemy import Connection, text

from aqi.ingest.base import upsert
from aqi.ingest.weather import VARS, client, parse

SOURCE = "openmeteo:ifs_live"
URL = "https://api.open-meteo.com/v1/forecast"
MODEL = "ecmwf_ifs"  # closest to ERA5 of the models probed on 2026-12-10 (ADR-010)
MAX_PAST_DAYS = 92  # API limit


def past_days(start: date, today: date) -> int:
    """past_days parameter that reaches back to the start of IST day ``start`` (UTC output)."""
    past = (today - start).days + 1
    if not 0 < past <= MAX_PAST_DAYS:
        raise ValueError(
            f"start {start} outside the forecast API's past window ({MAX_PAST_DAYS} d)"
        )
    return past


def in_window(
    df: pd.DataFrame, start: date, end: date, today: date, now: pd.Timestamp
) -> pd.DataFrame:
    """Rows of IST days start..min(end, today), never later than ``now`` (no forecast hours)."""
    lo = pd.Timestamp(start).tz_localize("Asia/Kolkata").tz_convert("UTC")
    hi = pd.Timestamp(min(end, today)) + pd.Timedelta(days=1)
    hi = min(hi.tz_localize("Asia/Kolkata").tz_convert("UTC"), now)
    keep = (df["ts_utc"] >= lo) & (df["ts_utc"] < hi)
    return df[keep].dropna(subset=["ws10", "t2m"], how="all")


def load(conn: Connection, start: date, end: date) -> tuple[int, int]:
    """Hourly rows for the IST days start..end (end may be today; future hours are dropped)."""
    today = date.today()
    past = past_days(start, today)
    grid = conn.execute(
        text("SELECT grid_id, lat, lon FROM ref.grid_points ORDER BY grid_id")
    ).all()
    payload = client().get_json(
        URL,
        {
            "latitude": ",".join(str(g.lat) for g in grid),
            "longitude": ",".join(str(g.lon) for g in grid),
            "past_days": past,
            "forecast_days": 1,
            "hourly": ",".join(VARS),
            "models": MODEL,
            "timezone": "UTC",
            "wind_speed_unit": "ms",
        },
        use_cache=False,
    )
    df = parse(payload, [g.grid_id for g in grid])
    df = in_window(df, start, end, today, pd.Timestamp.now(tz="UTC"))
    df["model"] = MODEL
    df["fetched_at"] = pd.Timestamp.now(tz="UTC")
    return len(df), upsert(conn, "raw.weather_live", df, ["grid_id", "ts_utc"])
