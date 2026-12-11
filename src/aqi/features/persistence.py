"""Persistence features (PLAN §9): past Delhi PM2.5 and today's partial-day level.

Full daily values are used only for days T-1 and earlier (complete by the 18:00 issue time).
For day T itself only hours 00:00-17:59 IST are used ("partial") and 12:00-17:59 ("evening").
City values reuse the clean-layer rules: station means -> one location per site -> median, with
at least `min_sites` sites.
"""

from __future__ import annotations

import pandas as pd

from aqi.clean import daily
from aqi.features.config import CFG, FeatureConfig
from aqi.features.windows import ist_hour


def _city(aq: pd.DataFrame, stations: pd.DataFrame, min_hours: int, min_sites: int) -> pd.Series:
    """aq: QC-passed hourly rows (sensor_id, location_id, parameter, ts_utc, value, qc_flags=0)."""
    if aq.empty:
        return pd.Series(dtype=float)
    sd = daily.station_daily(aq, stations)
    sd["is_valid"] = sd["n_hours"] >= min_hours
    dd = daily.delhi_daily(sd, "pm25")
    dd = dd[dd["n_stations"] >= min_sites]
    return dd.set_index(pd.to_datetime(dd["date_ist"]))["pm25"].rename(None)


def city_daily(aq: pd.DataFrame, stations: pd.DataFrame, cfg: FeatureConfig = CFG) -> pd.Series:
    """Full-day Delhi PM2.5 per IST day (same rule as clean.delhi_daily)."""
    return _city(aq, stations, daily.MIN_HOURS, cfg.min_sites)


def city_window(
    aq: pd.DataFrame, stations: pd.DataFrame, hour_lo: int, hour_hi: int, min_hours: int,
    cfg: FeatureConfig = CFG,
) -> pd.Series:  # fmt: skip
    """Delhi PM2.5 from hours [hour_lo, hour_hi) IST of each day."""
    h = ist_hour(aq["ts_utc"])
    return _city(aq[(h >= hour_lo) & (h < hour_hi)], stations, min_hours, cfg.min_sites)


def persistence_features(
    full: pd.Series, partial: pd.Series, eve: pd.Series, idx: pd.DatetimeIndex
) -> pd.DataFrame:
    """full/partial/eve: Series indexed by IST day. idx: the issue days to output."""
    start = min(idx.min(), full.index.min()) if len(full) else idx.min()
    rng = pd.date_range(start, idx.max())
    f = full.reindex(rng)
    out = pd.DataFrame(index=rng)
    out["pm_t0_partial"] = partial.reindex(rng)
    out["pm_t0_eve"] = eve.reindex(rng)
    for k in (1, 2, 7):
        out[f"pm_lag{k}"] = f.shift(k)
    out["pm_roll3"] = f.shift(1).rolling(3, min_periods=2).mean()
    out["pm_roll7"] = f.shift(1).rolling(7, min_periods=4).mean()
    return out.reindex(idx)
