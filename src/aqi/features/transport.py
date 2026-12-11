"""Fire features (PLAN §9): raw activity and the transport-aware fire load.

Fires count for issue day T if acquired in [T-1 15:00, T 15:00) IST (FIRMS NRT latency, config).
Only the primary family (VIIRS NOAA-20, ADR-006) with nominal/high confidence is used. A day with
0 primary detections while the check family sees >= outage_other_min is an outage: every fire
feature for that day is NaN, not 0.

Transport-aware load for day T, per travel time tau:
    sum_i FRP_i * exp(-d_i / (ws * tau)) over fires i with angle(bearing_i, wind_from) < cone
where bearing_i / d_i are from Delhi to the fire, and wind_from / ws come from the 100 m vector-mean
wind over the path grid points in the issue window (met.path_wind).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from aqi.constants import DELHI_LAT, DELHI_LON
from aqi.features.config import CFG, FeatureConfig
from aqi.features.geo import angular_diff_deg, haversine_km, initial_bearing_deg
from aqi.features.windows import issue_key


def family(source: pd.Series) -> pd.Series:
    return source.str.replace(r"_(SP|NRT)$", "", regex=True)


def prepare_fires(fires: pd.DataFrame, cfg: FeatureConfig = CFG) -> pd.DataFrame:
    """fires: source, acq_ts_utc, lat, lon, frp, confidence, state.

    Adds family, issue-day key, distance and bearing from Delhi."""
    f = fires.assign(family=family(fires["source"]),
                     key=issue_key(fires["acq_ts_utc"], cfg.fire_cutoff_hour))  # fmt: skip
    f["dist_km"] = haversine_km(DELHI_LAT, DELHI_LON, f["lat"], f["lon"])
    f["bearing"] = initial_bearing_deg(DELHI_LAT, DELHI_LON, f["lat"], f["lon"])
    return f


def primary(f: pd.DataFrame, cfg: FeatureConfig = CFG) -> pd.DataFrame:
    return f[(f["family"] == cfg.fire_family) & f["confidence"].isin(cfg.fire_confidence)]


def outage_days(f: pd.DataFrame, idx: pd.DatetimeIndex, cfg: FeatureConfig = CFG) -> pd.Series:
    n_p = f[f["family"] == cfg.fire_family].groupby("key").size().reindex(idx, fill_value=0)
    n_o = f[f["family"] == cfg.outage_check_family].groupby("key").size()
    n_o = n_o.reindex(idx, fill_value=0)
    return (n_p == 0) & (n_o >= cfg.outage_other_min)


def _ring_label(d: pd.Series, rings: tuple[float, ...]) -> pd.Series:
    edges = [0.0, *rings, np.inf]
    labels = [f"{int(a)}_{int(b)}" if np.isfinite(b) else f"{int(a)}plus"
              for a, b in zip(edges[:-1], edges[1:], strict=True)]  # fmt: skip
    return pd.cut(d, edges, right=False, labels=labels)


def fire_activity(fp: pd.DataFrame, idx: pd.DatetimeIndex, cfg: FeatureConfig = CFG):
    """fp: primary fires (prepare_fires + primary). Zero-filled counts/FRP per issue day."""
    grp = np.where(fp["state"].isin(cfg.source_states), fp["state"].str.lower(), "other")
    fp = fp.assign(grp=grp, ring=_ring_label(fp["dist_km"], cfg.rings_km))
    out = pd.DataFrame(index=idx)
    out["fire_n"] = fp.groupby("key").size()
    out["fire_frp"] = fp.groupby("key")["frp"].sum()
    src = fp[fp["state"].isin(cfg.source_states)]
    out["fire_n_src"] = src.groupby("key").size()
    out["fire_frp_src"] = src.groupby("key")["frp"].sum()
    for g, sub in fp.groupby("grp"):
        out[f"fire_frp_{g}"] = sub.groupby("key")["frp"].sum()
    for r, sub in fp.groupby("ring", observed=False):
        out[f"fire_frp_ring_{r}"] = sub.groupby("key")["frp"].sum()
    for g in (*[s.lower() for s in cfg.source_states], "other"):
        if f"fire_frp_{g}" not in out:
            out[f"fire_frp_{g}"] = 0.0
    return out.reindex(idx).fillna(0.0)


def transport_load(fp: pd.DataFrame, pw: pd.DataFrame, idx: pd.DatetimeIndex,
                   cfg: FeatureConfig = CFG) -> pd.DataFrame:  # fmt: skip
    """pw: per issue day wind (columns wd_from, ws100 in m/s), from met.path_wind."""
    f = fp.join(pw[["wd_from", "ws100"]], on="key", how="inner")
    up = pd.Series(angular_diff_deg(f["bearing"], f["wd_from"]) < cfg.cone_deg, index=f.index)
    speed_kmh = np.maximum(f["ws100"], cfg.min_ws_ms) * 3.6
    out = pd.DataFrame(index=idx)
    for tau in cfg.taus_h:
        w = f["frp"] * np.exp(-f["dist_km"] / (speed_kmh * tau)) * up
        out[f"fire_tw{tau}"] = w.groupby(f["key"]).sum()
    out["fire_n_upwind"] = up.groupby(f["key"]).sum()
    # days with wind but no fires are true zeros; days without wind stay NaN
    has_wind = pd.Series(idx.isin(pw.dropna(subset=["wd_from"]).index), index=idx)
    out = out.reindex(idx)
    out[has_wind] = out[has_wind].fillna(0.0)
    return out
