"""Feature catalogue (PLAN 3.6): one entry per feature or per family of features (regex).

`scripts/feature_catalog.py` renders docs/features.md from this list, and a test checks that every
column the builder produces matches exactly one entry, so the docs cannot drift from the code.
Windows: "obs window" = [T-1 18:00, T 18:00) IST; "fire window" = [T-1 15:00, T 15:00) IST.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Entry:
    pattern: str  # full-match regex over column names
    group: str
    formula: str
    timing: str  # what period of data the value uses, relative to issue day T
    unit: str
    source: str


CATALOG: list[Entry] = [
    # meta
    Entry(r"season", "meta", "Season year if T is in Sep 15 – Dec 15, else null (CV fold id)",
          "T", "year", "calendar"),
    Entry(r"in_season", "meta", "T within Sep 15 – Dec 15", "T", "bool", "calendar"),
    # calendar
    Entry(r"cal_day_of_season", "calendar", "Days since Sep 15 of T's year (negative before)",
          "T", "days", "calendar"),
    Entry(r"cal_weekday", "calendar", "Day of week (0 = Monday)", "T", "0–6", "calendar"),
    Entry(r"cal_month", "calendar", "Calendar month", "T", "1–12", "calendar"),
    Entry(r"cal_year_idx", "calendar", "Year − 2018 (trend)", "T", "years", "calendar"),
    Entry(r"cal_diwali_window", "calendar", "T in Diwali D−1 … D+2", "T", "bool", "ref.events"),
    # persistence
    Entry(r"pm_t0_partial", "persistence",
          "Delhi PM2.5 from hours 00:00–17:59 IST of T (≥ 9 h per station, ≥ 10 sites, median)",
          "T 00:00–17:59", "µg/m³", "clean.aq_hourly"),
    Entry(r"pm_t0_eve", "persistence", "As pm_t0_partial, hours 12:00–17:59 (≥ 4 h per station)",
          "T 12:00–17:59", "µg/m³", "clean.aq_hourly"),
    Entry(r"pm_lag(\d+)", "persistence", "Delhi daily PM2.5 of day T−k (clean.delhi_daily rule)",
          "T−k (full day)", "µg/m³", "clean.aq_hourly"),
    Entry(r"pm_roll(\d+)", "persistence", "Mean of daily PM2.5 over T−1 … T−k (≥ half present)",
          "T−k … T−1", "µg/m³", "clean.aq_hourly"),
    # observed meteorology at Delhi
    Entry(r"met_ws10|met_ws100", "met", "Mean wind speed at 10 m / 100 m", "obs window", "m/s",
          "raw.weather_hourly (delhi)"),
    Entry(r"met_wd10_(sin|cos)", "met", "sin/cos of the vector-mean 10 m wind 'from' direction",
          "obs window", "–", "raw.weather_hourly (delhi)"),
    Entry(r"met_t2m", "met", "Mean 2 m temperature", "obs window", "°C", "raw.weather_hourly"),
    Entry(r"met_rh", "met", "Mean relative humidity", "obs window", "%", "raw.weather_hourly"),
    Entry(r"met_dpd", "met", "Mean dew-point depression (t2m − dewpoint)", "obs window", "°C",
          "raw.weather_hourly"),
    Entry(r"met_rain24", "met", "Precipitation sum", "obs window", "mm", "raw.weather_hourly"),
    Entry(r"met_calm_hours", "met", "Hours with 10 m wind < 1 m/s", "obs window", "h",
          "raw.weather_hourly"),
    Entry(r"met_n_hours", "met", "Weather hours present (QA)", "obs window", "h",
          "raw.weather_hourly"),
    Entry(r"met_blh_night_min", "met", "Minimum boundary-layer height 00:00–06:59 IST of T",
          "T 00:00–06:59", "m", "raw.weather_hourly"),
    Entry(r"met_blh_day", "met", "Mean BLH 07:00–17:59 IST of T", "T 07:00–17:59", "m",
          "raw.weather_hourly"),
    Entry(r"met_vent", "met", "Ventilation index: mean ws10 × mean BLH, 07:00–17:59 IST of T",
          "T 07:00–17:59", "m²/s", "raw.weather_hourly"),
    # path meteorology
    Entry(r"path_(u|v)100", "path", "Vector-mean 100 m wind component over Panipat, Karnal, Ambala",
          "obs window", "m/s", "raw.weather_hourly (path)"),
    Entry(r"path_ws100", "path", "Mean 100 m wind speed over the path points", "obs window", "m/s",
          "raw.weather_hourly (path)"),
    Entry(r"path_nw_share", "path", "Share of hours with path wind from 270–360°", "obs window",
          "0–1", "raw.weather_hourly (path)"),
    # future (declared) meteorology
    Entry(r"fut_h(\d)_(ws10|blh|blh_min|rain|rh|t2m|wd10_sin|wd10_cos)", "future met (declared)",
          "Delhi weather of the full IST day T+h (perfect-forecast; excluded from the met-free "
          "variant and from the leakage test, PLAN §10.4)", "T+h (full day)", "as met_*",
          "raw.weather_hourly (delhi)"),
    # fires
    Entry(r"fire_n|fire_frp", "fire", "Count / total FRP of NOAA-20 detections (conf. n/h)",
          "fire window", "count / MW", "raw.fire_points"),
    Entry(r"fire_n_src|fire_frp_src", "fire", "As above, Punjab + Haryana only", "fire window",
          "count / MW", "raw.fire_points"),
    Entry(r"fire_frp_(punjab|haryana|other)", "fire", "Total FRP by state group", "fire window",
          "MW", "raw.fire_points"),
    Entry(r"fire_frp_ring_(\w+)", "fire", "Total FRP by distance ring from Delhi (km)",
          "fire window", "MW", "raw.fire_points"),
    Entry(r"fire_(n|frp_src|tw24)_lag(\d)", "fire", "The same feature for issue day T−k",
          "fire window of T−k", "as base", "raw.fire_points"),
    Entry(r"fire_n_season_to_date", "fire", "Cumulative fire_n since Sep 15 (outage days add 0)",
          "Sep 15 … T", "count", "raw.fire_points"),
    Entry(r"fire_tw(\d+)", "fire (transport)",
          "Σ FRP·exp(−d / (ws100·τ)) over fires within ±30° of the path wind's 'from' direction; "
          "τ = 12/24/48 h, d = distance from Delhi, ws100 = path mean speed (floor 0.5 m/s)",
          "fire window + obs window", "MW", "raw.fire_points + raw.weather_hourly"),
    Entry(r"fire_n_upwind", "fire (transport)", "Number of detections inside the upwind cone",
          "fire window", "count", "raw.fire_points"),
    Entry(r"fire_tw24_sum3", "fire (transport)", "fire_tw24 summed over T−2 … T",
          "3 fire windows", "MW", "derived"),
    Entry(r"fire_tw24_per_vent", "interaction", "fire_tw24 / max(met_vent, 1)", "as inputs",
          "MW·s/m²", "derived"),
]  # fmt: skip


def match(column: str) -> list[Entry]:
    return [e for e in CATALOG if re.fullmatch(e.pattern, column)]
