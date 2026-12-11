"""Open-Meteo historical (ERA5) hourly weather for ref.grid_points -> raw.weather_hourly."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import Connection, text

from aqi.ingest.base import upsert
from aqi.ingest.http import HttpClient

SOURCE = "openmeteo:era5"
CHUNK_DAYS = 366
URL = "https://archive-api.open-meteo.com/v1/archive"
VARS = {
    "wind_speed_10m": "ws10",
    "wind_direction_10m": "wd10",
    "wind_speed_100m": "ws100",
    "wind_direction_100m": "wd100",
    "temperature_2m": "t2m",
    "relative_humidity_2m": "rh",
    "dew_point_2m": "dewpoint",
    "precipitation": "precip",
    "surface_pressure": "sp",
    "boundary_layer_height": "blh",
}

_client: HttpClient | None = None


def client() -> HttpClient:
    global _client
    if _client is None:
        _client = HttpClient("openmeteo", min_interval_s=2.0, cache=True)
    return _client


def wind_components(speed: pd.Series, direction_from_deg: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Meteorological convention: direction is where wind comes FROM. Returns (u east, v north)."""
    rad = np.deg2rad(direction_from_deg)
    return -speed * np.sin(rad), -speed * np.cos(rad)


def parse(payload: list[dict] | dict, grid_ids: list[str]) -> pd.DataFrame:
    items = payload if isinstance(payload, list) else [payload]
    if len(items) != len(grid_ids):
        raise ValueError(f"expected {len(grid_ids)} locations, got {len(items)}")
    frames = []
    for gid, item in zip(grid_ids, items, strict=True):
        h = item["hourly"]
        df = pd.DataFrame({VARS[k]: h[k] for k in VARS})
        df["ts_utc"] = pd.to_datetime(h["time"], utc=True)
        df["grid_id"] = gid
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    df["u10"], df["v10"] = wind_components(df.ws10, df.wd10)
    df["u100"], df["v100"] = wind_components(df.ws100, df.wd100)
    return df


def load(conn: Connection, start: date, end: date) -> tuple[int, int]:
    grid = conn.execute(
        text("SELECT grid_id, lat, lon FROM ref.grid_points ORDER BY grid_id")
    ).all()
    if not grid:
        raise RuntimeError("ref.grid_points is empty; run scripts/load_ref.py first")
    payload = client().get_json(
        URL,
        {
            "latitude": ",".join(str(g.lat) for g in grid),
            "longitude": ",".join(str(g.lon) for g in grid),
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "hourly": ",".join(VARS),
            "models": "era5",
            "timezone": "UTC",
            "wind_speed_unit": "ms",
        },
    )
    df = parse(payload, [g.grid_id for g in grid])
    df = df.dropna(subset=["ws10", "t2m"], how="all")  # archive lags ~5 days: trailing NaNs
    return len(df), upsert(conn, "raw.weather_hourly", df, ["grid_id", "ts_utc"])
