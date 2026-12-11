"""Calendar & event features (PLAN §9).

GRAP stage is not included: there is no GRAP data in ref.events yet."""

from __future__ import annotations

import numpy as np
import pandas as pd

SEASON_START = (9, 15)
SEASON_END = (12, 15)
BASE_YEAR = 2018


def calendar_features(idx: pd.DatetimeIndex, diwali: pd.DatetimeIndex) -> pd.DataFrame:
    out = pd.DataFrame(index=idx)
    start = pd.to_datetime([f"{y}-{SEASON_START[0]:02d}-{SEASON_START[1]:02d}" for y in idx.year])
    out["cal_day_of_season"] = (idx - start).days
    md = idx.month * 100 + idx.day
    in_season = (md >= SEASON_START[0] * 100 + SEASON_START[1]) & (
        md <= SEASON_END[0] * 100 + SEASON_END[1]
    )
    out["in_season"] = in_season
    out["season"] = np.where(in_season, idx.year, np.nan)
    out["cal_weekday"] = idx.day_of_week
    out["cal_month"] = idx.month
    out["cal_year_idx"] = idx.year - BASE_YEAR
    # Diwali window D-1 .. D+2 (night of fireworks and the following days)
    win = set()
    for d in pd.DatetimeIndex(diwali).normalize():
        win.update(d + pd.Timedelta(days=k) for k in range(-1, 3))
    out["cal_diwali_window"] = idx.isin(list(win))
    return out
