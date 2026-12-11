"""Map timestamps to the issue day T whose information window contains them.

A window "ending at hour H" for issue day T is [T-1 H:00, T H:00) in IST. Data in it is available
when the forecast for T is issued (H = 18 for observations, 15 for FIRMS fires; see config).
"""

from __future__ import annotations

import pandas as pd

from aqi.constants import IST


def to_ist(ts_utc: pd.Series) -> pd.Series:
    return ts_utc.dt.tz_convert(IST)


def issue_key(ts_utc: pd.Series, end_hour: int) -> pd.Series:
    """Issue day (naive midnight Timestamp) of the window [T-1 end_hour, T end_hour) IST."""
    ist = to_ist(ts_utc).dt.tz_localize(None)
    return (ist - pd.Timedelta(hours=end_hour)).dt.normalize() + pd.Timedelta(days=1)


def ist_date(ts_utc: pd.Series) -> pd.Series:
    """IST calendar day as a naive midnight Timestamp."""
    return to_ist(ts_utc).dt.tz_localize(None).dt.normalize()


def ist_hour(ts_utc: pd.Series) -> pd.Series:
    return to_ist(ts_utc).dt.hour


def issue_cutoff_utc(day: pd.Timestamp, hour: int) -> pd.Timestamp:
    """UTC instant of `hour`:00 IST on `day` (exclusive upper bound of data usable for day)."""
    return (
        (pd.Timestamp(day).normalize() + pd.Timedelta(hours=hour))
        .tz_localize(IST)
        .tz_convert("UTC")
    )
