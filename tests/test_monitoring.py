"""Model-health helpers (PLAN 7.3)."""

from datetime import UTC, date, datetime

import numpy as np
import pandas as pd

from aqi.models import monitoring as mon


def _err(days, h=1, value=10.0, start="2026-11-01"):
    d = pd.date_range(start, periods=days, freq="D")
    return pd.DataFrame({"target_date": d.date, "horizon": h, "abs_err": value})


def test_rolling_mae_uses_calendar_window_and_min_obs():
    e = _err(10)
    e.loc[e.index[-1], "abs_err"] = 80.0  # last day
    r = mon.rolling_mae(e)
    assert r["mae7"].iloc[:3].isna().all()  # < 4 scored days in the window
    assert r["mae7"].iloc[3] == 10.0
    assert r["mae7"].iloc[-1] == (6 * 10 + 80) / 7
    # a 5-day gap leaves too few scored days -> NaN, not a stale value carried forward
    gap = pd.concat([_err(7), _err(3, start="2026-11-13")])
    r = mon.rolling_mae(gap).set_index("date")
    assert np.isnan(r.loc[date(2026, 11, 13), "mae7"])
    assert r.loc[date(2026, 11, 13), "n"] == 2  # Nov 7 and Nov 13


def test_rolling_mae_per_horizon():
    r = mon.rolling_mae(pd.concat([_err(7, h=1, value=5), _err(7, h=2, value=9)]))
    last = r.groupby("horizon")["mae7"].last()
    assert last.to_dict() == {1: 5.0, 2: 9.0}


def test_retrain_flag_needs_seven_consecutive_days_over_threshold():
    over = pd.Series([50.0] * 7)
    assert mon.retrain_flag(over, ref_mae=35.0)  # 50 > 1.3 * 35 = 45.5
    assert not mon.retrain_flag(pd.Series([50.0] * 6), ref_mae=35.0)  # too short
    assert not mon.retrain_flag(pd.Series([50.0] * 6 + [40.0]), ref_mae=35.0)
    assert not mon.retrain_flag(pd.Series([45.0] * 7), ref_mae=35.0)


def test_psi_zero_for_same_distribution_and_large_for_shift():
    rng = np.random.default_rng(1)
    ref = rng.normal(0, 1, 2000)
    assert mon.psi(ref, ref.copy()) < 0.01
    assert mon.psi(ref, rng.normal(0, 1, 2000)) < 0.05
    assert mon.psi(ref, rng.normal(2, 1, 2000)) > 1.0
    assert np.isnan(mon.psi(ref[:5], ref))  # too few reference values
    # NaNs are ignored, not counted as a bin
    assert mon.psi(np.r_[ref, np.nan], np.r_[ref, np.nan, np.nan]) < 0.01


def test_noise_floor_flags_small_window_noise_as_ok():
    rng = np.random.default_rng(2)
    ref = rng.normal(0, 1, 300)
    cur = rng.normal(0, 1, 20)  # no drift, small window
    b = mon.n_bins(len(cur))
    assert b == 4
    v, floor = mon.psi(ref, cur, b), mon.psi_null95(ref, len(cur), b)
    assert mon.drift_level(v, floor) == "ok"
    shifted = rng.normal(3, 1, 20)
    assert mon.drift_level(mon.psi(ref, shifted, b), floor) == "alert"
    assert mon.drift_level(float("nan"), floor) == "n/a"


def test_daily_items_count_from_end_of_ist_day():
    assert mon.as_utc(date(2026, 12, 9)) == datetime(2026, 12, 9, 18, 30, tzinfo=UTC)
    assert mon.label_ist(date(2026, 12, 9)) == "2026-12-09 (IST day)"
    assert mon.label_ist(datetime(2026, 12, 9, 21, 0, tzinfo=UTC)) == "2026-12-10 02:30 IST"
    assert mon.doy_distance(pd.DatetimeIndex(["2026-12-31", "2026-01-02"]), 1).tolist() == [1, 1]
