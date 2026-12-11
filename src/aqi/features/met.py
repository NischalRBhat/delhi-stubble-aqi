"""Meteorology features (PLAN §9) from ERA5 hourly (raw.weather_hourly columns).

Observed met for issue day T uses the 24 h window [T-1 18:00, T 18:00) IST. Night BLH uses
00:00-06:59 IST of T and daytime ventilation 07:00-17:59 IST of T (both inside that window).
`fut_h{h}_*` columns are the full IST day T+h: "perfect forecast" information, declared future
(PLAN §10.4). They are excluded from the met-free model variant and from the leakage test.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from aqi.features.config import CFG, FeatureConfig
from aqi.features.geo import wind_from_deg
from aqi.features.windows import issue_key, ist_date, ist_hour

FUTURE_PREFIX = "fut_"


def _dir_cols(prefix: str, u: pd.Series, v: pd.Series) -> dict[str, pd.Series]:
    wd = np.radians(wind_from_deg(u, v))
    return {f"{prefix}_sin": pd.Series(np.sin(wd), index=u.index),
            f"{prefix}_cos": pd.Series(np.cos(wd), index=u.index)}  # fmt: skip


def receptor_features(wx: pd.DataFrame, idx: pd.DatetimeIndex, cfg: FeatureConfig = CFG):
    """wx: hourly rows of the receptor grid point."""
    w = wx.assign(key=issue_key(wx["ts_utc"], cfg.issue_hour), hr=ist_hour(wx["ts_utc"]),
                  day=ist_date(wx["ts_utc"]))  # fmt: skip
    g = w.groupby("key")
    out = pd.DataFrame(
        {
            "met_ws10": g["ws10"].mean(),
            "met_ws100": g["ws100"].mean(),
            "met_t2m": g["t2m"].mean(),
            "met_rh": g["rh"].mean(),
            "met_dpd": (w["t2m"] - w["dewpoint"]).groupby(w["key"]).mean(),
            "met_rain24": g["precip"].sum(min_count=1),
            "met_calm_hours": (w["ws10"] < cfg.calm_ms).groupby(w["key"]).sum(),
            "met_n_hours": g.size(),
        }
    )
    uv = g[["u10", "v10"]].mean()
    out = out.join(pd.DataFrame(_dir_cols("met_wd10", uv["u10"], uv["v10"])))
    today = w[w["day"] == w["key"]]  # hours 00:00-17:59 of T (window part on day T)
    night = today[today["hr"] < 7].groupby("key")["blh"].min()
    day = today[today["hr"] >= 7]
    blh_day = day.groupby("key")["blh"].mean()
    ws_day = day.groupby("key")["ws10"].mean()
    out["met_blh_night_min"] = night
    out["met_blh_day"] = blh_day
    out["met_vent"] = ws_day * blh_day  # ventilation index, m2/s
    return out.reindex(idx)


def path_wind(wx_path: pd.DataFrame, cfg: FeatureConfig = CFG) -> pd.DataFrame:
    """Per issue day: vector-mean 100 m wind over the path grid points, its 'from' direction,
    mean speed, and the share of hours with flow from the north-west quadrant (270-360 deg)."""
    w = wx_path.assign(key=issue_key(wx_path["ts_utc"], cfg.issue_hour))
    hourly = w.groupby(["key", "ts_utc"])[["u100", "v100", "ws100"]].mean().reset_index()
    hourly["wd"] = wind_from_deg(hourly["u100"], hourly["v100"])
    g = hourly.groupby("key")
    out = g[["u100", "v100", "ws100"]].mean()
    out["wd_from"] = wind_from_deg(out["u100"], out["v100"])
    out["nw_share"] = (hourly["wd"] >= 270).groupby(hourly["key"]).mean()
    return out


def path_features(pw: pd.DataFrame, idx: pd.DatetimeIndex) -> pd.DataFrame:
    out = pd.DataFrame(
        {
            "path_u100": pw["u100"],
            "path_v100": pw["v100"],
            "path_ws100": pw["ws100"],
            "path_nw_share": pw["nw_share"],
        }
    )
    return out.reindex(idx)


def future_features(wx: pd.DataFrame, idx: pd.DatetimeIndex, cfg: FeatureConfig = CFG):
    """Full IST-day receptor weather for T+h (declared future columns)."""
    w = wx.assign(day=ist_date(wx["ts_utc"]))
    g = w.groupby("day")
    d = pd.DataFrame(
        {
            "ws10": g["ws10"].mean(),
            "blh": g["blh"].mean(),
            "blh_min": g["blh"].min(),
            "rain": g["precip"].sum(min_count=1),
            "rh": g["rh"].mean(),
            "t2m": g["t2m"].mean(),
        }
    )
    uv = g[["u10", "v10"]].mean()
    d = d.join(pd.DataFrame(_dir_cols("wd10", uv["u10"], uv["v10"])))
    rng = pd.date_range(idx.min(), idx.max() + pd.Timedelta(days=max(cfg.horizons)))
    d = d.reindex(rng)
    parts = [d.shift(-h).add_prefix(f"{FUTURE_PREFIX}h{h}_") for h in cfg.horizons]
    return pd.concat(parts, axis=1).reindex(idx)
