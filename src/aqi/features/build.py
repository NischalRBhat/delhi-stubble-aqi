"""Feature builder (PLAN 3.4): inputs -> one row per issue day T with features and targets.

`build_features` is pure: it sees only the `Inputs` it is given, so the leakage test can rebuild a
day from inputs truncated at that day's issue time and compare.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import Connection, text

from aqi.config import PROJECT_ROOT
from aqi.features import calendar, met, persistence, transport
from aqi.features.config import CFG, FeatureConfig
from aqi.features.windows import issue_cutoff_utc

SNAPSHOT_DIR = PROJECT_ROOT / "data" / "features"
TARGETS = [f"y_h{h}" for h in CFG.horizons]
FIRE_LAG_COLS = ("fire_frp_src", "fire_n", "fire_tw24")


@dataclass(frozen=True)
class Inputs:
    aq: pd.DataFrame  # QC-passed hourly PM2.5: sensor_id, location_id, parameter, ts_utc, value
    stations: pd.DataFrame  # location_id, name, provider
    wx: pd.DataFrame  # hourly weather: grid_id, ts_utc, u10, v10, ws10, ... blh
    fires: pd.DataFrame  # source, acq_ts_utc, lat, lon, frp, confidence, state
    diwali: pd.DatetimeIndex

    def sorted(self) -> Inputs:
        """Canonical row order, so the built table is identical whatever order rows came in."""
        return replace(
            self,
            aq=self.aq.sort_values(["sensor_id", "ts_utc"], kind="stable", ignore_index=True),
            wx=self.wx.sort_values(["grid_id", "ts_utc"], kind="stable", ignore_index=True),
            fires=self.fires.sort_values(
                ["acq_ts_utc", "source", "lat", "lon"], kind="stable", ignore_index=True
            ),
        )

    def truncate(self, cutoff_utc: pd.Timestamp) -> Inputs:
        """Everything observed before `cutoff_utc` (hourly rows are labelled by period start)."""
        return replace(
            self,
            aq=self.aq[self.aq["ts_utc"] < cutoff_utc],
            wx=self.wx[self.wx["ts_utc"] < cutoff_utc],
            fires=self.fires[self.fires["acq_ts_utc"] < cutoff_utc],
        )


def load_inputs(conn: Connection, start: date, end: date, cfg: FeatureConfig = CFG) -> Inputs:
    """Read inputs with margins: 10 days before start (lags), 4 after end (future met)."""
    a = pd.Timestamp(start) - pd.Timedelta(days=10)
    b = pd.Timestamp(end) + pd.Timedelta(days=4)
    p = {"a": a.tz_localize("UTC").to_pydatetime(), "b": b.tz_localize("UTC").to_pydatetime()}
    aq = pd.read_sql(
        text(
            "SELECT sensor_id, location_id, parameter, ts_utc, value, qc_flags "
            "FROM clean.aq_hourly WHERE qc_flags = 0 AND parameter = 'pm25' "
            "AND ts_utc >= :a AND ts_utc < :b"
        ),
        conn,
        params=p,
    )
    stations = pd.read_sql(text("SELECT location_id, name, provider FROM raw.stations"), conn)
    grids = [cfg.receptor_grid, *cfg.path_grids]
    # ERA5 (raw.weather_hourly) wherever it exists; the live forecast-API rows (raw.weather_live,
    # ADR-010) only for hours ERA5 does not cover yet (the archive lags about 5 days).
    cols = "grid_id, ts_utc, u10, v10, ws10, u100, v100, ws100, t2m, rh, dewpoint, precip, blh"
    wx = pd.read_sql(
        text(
            f"SELECT {cols} FROM raw.weather_hourly "
            "WHERE grid_id = ANY(:g) AND ts_utc >= :a AND ts_utc < :b "
            f"UNION ALL SELECT {cols} FROM raw.weather_live l "
            "WHERE grid_id = ANY(:g) AND ts_utc >= :a AND ts_utc < :b AND NOT EXISTS ("
            "SELECT 1 FROM raw.weather_hourly e WHERE e.grid_id = l.grid_id "
            "AND e.ts_utc = l.ts_utc) ORDER BY grid_id, ts_utc"
        ),
        conn,
        params={**p, "g": grids},
    )
    fams = [cfg.fire_family, cfg.outage_check_family]
    fires = pd.read_sql(
        text(
            "SELECT source, acq_ts_utc, lat, lon, frp, confidence, state FROM raw.fire_points "
            "WHERE regexp_replace(source, '_(SP|NRT)$', '') = ANY(:f) "
            "AND acq_ts_utc >= :a AND acq_ts_utc < :b"
        ),
        conn,
        params={**p, "f": fams},
    )
    diwali = pd.read_sql(
        text("SELECT event_date FROM ref.events WHERE event_type = 'diwali'"), conn
    )
    for df, c in ((aq, "ts_utc"), (wx, "ts_utc"), (fires, "acq_ts_utc")):
        df[c] = pd.to_datetime(df[c], utc=True)
    return Inputs(aq, stations, wx, fires, pd.DatetimeIndex(pd.to_datetime(diwali["event_date"])))


def build_features(inp: Inputs, start: date, end: date, cfg: FeatureConfig = CFG) -> pd.DataFrame:
    idx = pd.date_range(pd.Timestamp(start), pd.Timestamp(end), freq="D", name="date_ist")
    inp = inp.sorted()  # float sums must not depend on the order rows arrive in

    full = persistence.city_daily(inp.aq, inp.stations, cfg)
    partial = persistence.city_window(inp.aq, inp.stations, 0, cfg.issue_hour,
                                      cfg.partial_min_hours, cfg)  # fmt: skip
    eve = persistence.city_window(inp.aq, inp.stations, 12, cfg.issue_hour, cfg.eve_min_hours, cfg)
    pers = persistence.persistence_features(full, partial, eve, idx)

    rec = inp.wx[inp.wx["grid_id"] == cfg.receptor_grid]
    pw = met.path_wind(inp.wx[inp.wx["grid_id"].isin(cfg.path_grids)], cfg)
    mets = [met.receptor_features(rec, idx, cfg), met.path_features(pw, idx),
            met.future_features(rec, idx, cfg)]  # fmt: skip

    # fire features on an extended range so that lags and the season-to-date count at the start
    # of idx are the same whatever start date is requested
    fstart = idx.min() - pd.Timedelta(days=3)
    season_start = pd.Timestamp(idx.min().year, *calendar.SEASON_START)
    if idx.min() >= season_start:
        fstart = min(fstart, season_start)
    fidx = pd.date_range(fstart, idx.max(), freq="D", name="date_ist")
    f = transport.prepare_fires(inp.fires, cfg)
    fp = transport.primary(f, cfg)
    fires = transport.fire_activity(fp, fidx, cfg).join(transport.transport_load(fp, pw, fidx, cfg))
    fires[transport.outage_days(f, fidx, cfg)] = np.nan
    for c in FIRE_LAG_COLS:
        for k in (1, 2, 3):
            fires[f"{c}_lag{k}"] = fires[c].shift(k)
    fires["fire_tw24_sum3"] = fires["fire_tw24"].rolling(3, min_periods=3).sum()
    # season-to-date fire count (Sep 15 .. T; outage days add 0); NaN outside the season
    calf = calendar.calendar_features(fidx, inp.diwali)
    std = fires["fire_n"].fillna(0).groupby(calf["season"]).cumsum()
    fires["fire_n_season_to_date"] = std.where(calf["in_season"])
    fires = fires.reindex(idx)

    cal = calendar.calendar_features(idx, inp.diwali)

    out = pd.concat([cal, pers, *mets, fires], axis=1)
    out["fire_tw24_per_vent"] = out["fire_tw24"] / out["met_vent"].clip(lower=1.0)
    out = out.reindex(sorted(out.columns), axis=1)
    out.index.name = "date_ist"
    return out


def add_targets(feat: pd.DataFrame, target: pd.Series, cfg: FeatureConfig = CFG) -> pd.DataFrame:
    """target: valid Delhi daily PM2.5 indexed by IST day (clean.delhi_daily, is_valid)."""
    rng = pd.date_range(feat.index.min(), feat.index.max() + pd.Timedelta(days=max(cfg.horizons)))
    t = target.reindex(rng)
    out = feat.copy()
    for h in cfg.horizons:
        out[f"y_h{h}"] = t.shift(-h).reindex(feat.index)
    return out


def load_target(conn: Connection) -> pd.Series:
    df = pd.read_sql(text("SELECT date_ist, pm25 FROM clean.delhi_daily WHERE is_valid"), conn)
    return df.set_index(pd.to_datetime(df["date_ist"]))["pm25"]


def future_columns(cols) -> list[str]:
    return [c for c in cols if c.startswith(met.FUTURE_PREFIX)]


def table_hash(df: pd.DataFrame) -> str:
    """Deterministic content hash (values rounded to 1e-9, column names, index)."""
    h = hashlib.sha256()
    h.update(json.dumps(list(df.columns)).encode())
    num = df.astype("float64").round(9)
    h.update(pd.util.hash_pandas_object(num, index=True).to_numpy().tobytes())
    return h.hexdigest()[:16]


def issue_cutoff(day: pd.Timestamp, cfg: FeatureConfig = CFG) -> pd.Timestamp:
    return issue_cutoff_utc(day, cfg.issue_hour)
