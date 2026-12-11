"""Hourly PM QC (PLAN 2.1). Every rule is a pure function returning a boolean mask; the pipeline
ORs them into a `qc_flags` bitmask. Flagged rows are kept (not deleted) so removals are explainable.

Input frame columns: sensor_id, location_id, parameter, ts_utc (tz-aware UTC), value.
"""

from __future__ import annotations

import pandas as pd

from aqi.constants import IST

OVERLAP = 1  # OpenAQ quirk: overlapping :00 period when the IST-aligned :30 series exists
RANGE = 2  # value <= 0 or > 1000 ug/m3
SENTINEL = 4  # instrument placeholder values
FLATLINE = 8  # same value >= FLATLINE_HOURS consecutive hours
SPIKE = 16  # > SPIKE_FACTOR x rolling 24 h median, isolated
PM25_GT_PM10 = 32  # physically implausible at the same station-hour

FLAG_NAMES = {
    OVERLAP: "overlap_00",
    RANGE: "range",
    SENTINEL: "sentinel",
    FLATLINE: "flatline",
    SPIKE: "spike",
    PM25_GT_PM10: "pm25_gt_pm10",
}
SENTINELS = (985.0, 999.0)
MAX_VALUE = 1000.0
FLATLINE_HOURS = 4
SPIKE_FACTOR = 5.0


def overlap_mask(df: pd.DataFrame) -> pd.Series:
    """True for a :00-UTC row when the same sensor has a :30-UTC row in the same IST clock hour.

    For CPCB sensors (2018-2024) OpenAQ returns overlapping hourly periods every 30 min, mostly as
    duplicated values. :30 UTC starts are whole IST hours, so per sensor and IST hour the :30 row is
    kept; an unpartnered :00 row (IST hh:30) is the only reading for that hour and is kept too.
    Sensors reporting only on :00 UTC (AirNow, CPCB from 2025) are untouched.
    """
    minute = df["ts_utc"].dt.minute
    ist_hour = df["ts_utc"].dt.tz_convert(IST).dt.floor("h")
    has30 = (minute == 30).groupby([df["sensor_id"], ist_hour]).transform("any")
    return (minute == 0) & has30


def range_mask(v: pd.Series) -> pd.Series:
    return v.isna() | (v <= 0) | (v > MAX_VALUE)


def sentinel_mask(v: pd.Series) -> pd.Series:
    return v.isin(SENTINELS)


def flatline_mask(df: pd.DataFrame, min_hours: int = FLATLINE_HOURS) -> pd.Series:
    """True for every row in a run of >= min_hours identical values on consecutive hours.

    A gap of more than 1 h, or a change of value, starts a new run. Expects one series per sensor
    (overlap rows already removed).
    """
    d = df.sort_values(["sensor_id", "ts_utc"])
    same_sensor = d["sensor_id"].eq(d["sensor_id"].shift())
    step_1h = d["ts_utc"].diff().eq(pd.Timedelta(hours=1))
    same_val = d["value"].eq(d["value"].shift())
    new_run = ~(same_sensor & step_1h & same_val)
    run_id = new_run.cumsum()
    run_len = run_id.map(run_id.value_counts())
    return (run_len >= min_hours).reindex(df.index)


def spike_mask(df: pd.DataFrame, factor: float = SPIKE_FACTOR) -> pd.Series:
    """True for isolated values above factor x the centred rolling 24 h median of the sensor.

    Isolated: the previous and next readings of the same sensor are not themselves above the
    threshold (a sustained rise is a real episode, e.g. Diwali night, and is kept).
    """
    out = pd.Series(False, index=df.index)
    for _, g in df.sort_values("ts_utc").groupby("sensor_id", sort=False):
        s = g.set_index("ts_utc")["value"]
        med = s.rolling("24h", center=True, min_periods=6).median()
        high = (s > factor * med).to_numpy()
        prev_high = pd.Series(high).shift(1, fill_value=False).to_numpy()
        next_high = pd.Series(high).shift(-1, fill_value=False).to_numpy()
        out.loc[g.index] = high & ~prev_high & ~next_high
    return out


def pm25_gt_pm10_mask(df: pd.DataFrame) -> pd.Series:
    """True for pm25 rows exceeding the pm10 value at the same location and hour."""
    pm10 = df[df["parameter"] == "pm10"].groupby(["location_id", "ts_utc"])["value"].mean()
    if pm10.empty:
        return pd.Series(False, index=df.index)
    key = pd.MultiIndex.from_frame(df[["location_id", "ts_utc"]])
    ref = pd.Series(pm10.reindex(key).to_numpy(), index=df.index)
    return (df["parameter"] == "pm25") & ref.notna() & (df["value"] > ref)


def qc_flags(df: pd.DataFrame) -> pd.Series:
    """Apply all rules in order; later rules only look at rows that passed the earlier ones."""
    flags = pd.Series(0, index=df.index, dtype="int16")
    flags[overlap_mask(df)] |= OVERLAP
    flags[range_mask(df["value"])] |= RANGE
    flags[sentinel_mask(df["value"])] |= SENTINEL
    ok = flags == 0
    flags[flatline_mask(df[ok]).reindex(df.index, fill_value=False)] |= FLATLINE
    ok = flags == 0
    flags[spike_mask(df[ok]).reindex(df.index, fill_value=False)] |= SPIKE
    ok = flags == 0
    flags[pm25_gt_pm10_mask(df[ok]).reindex(df.index, fill_value=False)] |= PM25_GT_PM10
    return flags


def flag_counts(flags: pd.Series) -> dict[str, int]:
    """Rows carrying each flag bit (a row can carry several only via the first three rules)."""
    return {name: int(((flags & bit) > 0).sum()) for bit, name in FLAG_NAMES.items()}
