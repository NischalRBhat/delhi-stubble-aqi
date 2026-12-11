"""NASA FIRMS active fires (area API, CSV) for the study bbox -> raw.fire_points.

Products: standard processing (*_SP) where available, near-real-time (*_NRT) after that.
The MAP_KEY is part of the URL path: never log URLs unredacted (HttpClient redacts errors).
"""

from __future__ import annotations

import io
from datetime import date, timedelta

import pandas as pd
from sqlalchemy import Connection

from aqi.config import get_settings
from aqi.constants import STUDY_BBOX
from aqi.ingest.base import upsert
from aqi.ingest.http import HttpClient

BASE = "https://firms.modaps.eosdis.nasa.gov"
CHUNK_DAYS = 5  # API maximum DAY_RANGE is 1..5 (docs checked 2026-12-03); key cap 5000 tx/10 min

# platform -> (standard product, near-real-time product)
PLATFORMS = {
    "VIIRS_SNPP": ("VIIRS_SNPP_SP", "VIIRS_SNPP_NRT"),
    "VIIRS_NOAA20": ("VIIRS_NOAA20_SP", "VIIRS_NOAA20_NRT"),
    "VIIRS_NOAA21": ("VIIRS_NOAA21_SP", "VIIRS_NOAA21_NRT"),
    "MODIS": ("MODIS_SP", "MODIS_NRT"),
}

_client: HttpClient | None = None


def client() -> HttpClient:
    global _client
    if _client is None:
        _client = HttpClient("firms", min_interval_s=1.0, cache=True)
    return _client


def _key() -> str:
    k = get_settings().firms_map_key.get_secret_value()
    if not k:
        raise RuntimeError("FIRMS_MAP_KEY is empty in .env")
    return k


def key_status() -> str:
    """Quota/usage text from FIRMS (safe to print: contains no key)."""
    return client().get_text(f"{BASE}/mapserver/mapkey_status/", {"MAP_KEY": _key()})


def availability() -> pd.DataFrame:
    """data_id, min_date, max_date per product (not cached: changes daily)."""
    txt = HttpClient("firms-meta").get_text(f"{BASE}/api/data_availability/csv/{_key()}/ALL")
    df = pd.read_csv(io.StringIO(txt))
    df["min_date"] = pd.to_datetime(df["min_date"]).dt.date
    df["max_date"] = pd.to_datetime(df["max_date"]).dt.date
    return df


def plan_products(avail: pd.DataFrame, start: date, end: date) -> list[tuple[str, date, date]]:
    """For each platform: SP for dates it covers, NRT for later dates. Returns (product, a, b)."""
    rng = {r.data_id: (r.min_date, r.max_date) for r in avail.itertuples()}
    out = []
    for sp, nrt in PLATFORMS.values():
        sp_end = None
        if sp in rng:
            a, b = max(start, rng[sp][0]), min(end, rng[sp][1])
            if a <= b:
                out.append((sp, a, b))
            sp_end = rng[sp][1]
        if nrt in rng:
            lo = rng[nrt][0] if sp_end is None else max(rng[nrt][0], sp_end + timedelta(days=1))
            a, b = max(start, lo), min(end, rng[nrt][1])
            if a <= b:
                out.append((nrt, a, b))
    return out


def _confidence(raw: pd.Series, product: str) -> pd.Series:
    if product.startswith("MODIS"):
        c = pd.to_numeric(raw, errors="coerce")
        return pd.cut(c, [-1, 29, 79, 100], labels=["l", "n", "h"]).astype(object)
    return raw.astype(str).str.lower().str[0].where(raw.notna())


def parse(csv_text: str, product: str) -> pd.DataFrame:
    if csv_text.lstrip().lower().startswith("invalid"):
        raise RuntimeError("FIRMS rejected the request: " + csv_text[:100])
    df = pd.read_csv(io.StringIO(csv_text))
    if df.empty:
        return df
    hhmm = df["acq_time"].astype(int).astype(str).str.zfill(4)
    ts = pd.to_datetime(df["acq_date"] + " " + hhmm, format="%Y-%m-%d %H%M", utc=True)
    is_viirs = "bright_ti4" in df.columns
    return pd.DataFrame(
        {
            "source": product,
            "acq_ts_utc": ts,
            "lat": df["latitude"].astype(float),
            "lon": df["longitude"].astype(float),
            "frp": df["frp"],
            "confidence": _confidence(df["confidence"], product),
            "confidence_raw": df["confidence"].astype(str),
            "daynight": df["daynight"],
            "satellite": df["satellite"].astype(str),
            "instrument": df["instrument"],
            "brightness": df["bright_ti4" if is_viirs else "brightness"],
            "bright_t31": df["bright_ti5" if is_viirs else "bright_t31"],
            "scan": df["scan"],
            "track": df["track"],
            "version": df["version"].astype(str),
        }
    )


def make_loader(product: str):
    w, s, e, n = STUDY_BBOX

    def load(conn: Connection, start: date, end: date) -> tuple[int, int]:
        days = (end - start).days + 1
        if not 1 <= days <= CHUNK_DAYS:
            raise ValueError(f"window must be 1..{CHUNK_DAYS} days, got {days}")
        txt = client().get_text(
            f"{BASE}/api/area/csv/{_key()}/{product}/{w},{s},{e},{n}/{days}/{start.isoformat()}"
        )
        df = parse(txt, product)
        if not df.empty:  # API returns [start, start+days-1]; guard anyway
            d = df["acq_ts_utc"].dt.date
            df = df[(d >= start) & (d <= end)]
        return len(df), upsert(
            conn, "raw.fire_points", df, ["source", "acq_ts_utc", "lat", "lon"], update=False
        )

    return load
