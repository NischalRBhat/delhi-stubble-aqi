"""IST-daily station and city aggregates (PLAN 2.2, definitions in PLAN §5).

- A station-day is valid with >= MIN_HOURS (12, ADR-005) QC-passed hourly values.
  (The comment on clean.station_daily.is_valid in sql/005 still says 18; applied migrations are
  never edited.)
- Locations that are the same physical monitor share a `site_key` (OpenAQ lists CPCB stations again
  under 'caaqm', and re-lists some sites under new IDs). Each site counts once per day: CPCB is
  preferred, then the location with more hours.
- Delhi daily PM2.5 = median over sites of valid station-day means; valid with >= MIN_SITES sites.
"""

from __future__ import annotations

import re

import pandas as pd

from aqi.clean.aq_qc import OVERLAP
from aqi.constants import IST

MIN_HOURS = 12  # ADR-005 (the original plan said 18)
MIN_SITES = 10
PROVIDER_RANK = {"CPCB": 0, "AirNow": 1, "caaqm": 2}


def site_key(name: str) -> str:
    """'R K Puram, New Delhi - DPCC' -> 'rkpuram|dpcc' (stem before the first comma + agency)."""
    stem, _, agency = (name or "").partition(" - ")
    stem = re.sub(r"[^a-z0-9]", "", stem.split(",")[0].lower())
    return f"{stem}|{agency.strip().lower()}"


def station_daily(hourly: pd.DataFrame, stations: pd.DataFrame) -> pd.DataFrame:
    """hourly: sensor_id, location_id, parameter, ts_utc, value, qc_flags.
    stations: location_id, name, provider."""
    h = hourly.assign(date_ist=hourly["ts_utc"].dt.tz_convert(IST).dt.date)
    ok = h[h["qc_flags"] == 0]
    # several sensors of one location in the same hour -> one hourly value
    per_hour = ok.groupby(["location_id", "parameter", "date_ist", "ts_utc"])["value"].mean()
    day = (
        per_hour.groupby(["location_id", "parameter", "date_ist"])
        .agg(mean="mean", n_hours="size")
        .reset_index()
    )
    removed = h[(h["qc_flags"] & ~OVERLAP) != 0]
    n_flagged = (
        removed.groupby(["location_id", "parameter", "date_ist"])["ts_utc"]
        .nunique()
        .rename("n_flagged")
    )
    day = day.join(n_flagged, on=["location_id", "parameter", "date_ist"])
    day["n_flagged"] = day["n_flagged"].fillna(0).astype(int)
    day["is_valid"] = day["n_hours"] >= MIN_HOURS
    st = stations.assign(site_key=stations["name"].map(site_key))[
        ["location_id", "site_key", "provider"]
    ]
    return day.merge(st, on="location_id", how="left")


def pick_site_days(station_days: pd.DataFrame) -> pd.DataFrame:
    """One valid station-day per (site, date, parameter): CPCB first, then most hours, lowest id."""
    v = station_days[station_days["is_valid"]].copy()
    v["_rank"] = v["provider"].map(PROVIDER_RANK).fillna(9)
    v = v.sort_values(["_rank", "n_hours", "location_id"], ascending=[True, False, True])
    return v.drop_duplicates(["site_key", "date_ist", "parameter"]).drop(columns="_rank")


def delhi_daily(station_days: pd.DataFrame, parameter: str = "pm25") -> pd.DataFrame:
    s = pick_site_days(station_days)
    s = s[s["parameter"] == parameter]
    g = s.groupby("date_ist")["mean"]
    out = pd.DataFrame(
        {
            parameter: g.median(),
            "p25": g.quantile(0.25),
            "p75": g.quantile(0.75),
            "n_stations": g.size(),
        }
    ).reset_index()
    out["is_valid"] = out["n_stations"] >= MIN_SITES
    return out
