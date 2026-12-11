"""Phase 5 attribution: frame building, folds, counterfactual, share, summaries (synthetic frames;
no database)."""

import numpy as np
import pandas as pd
import pytest

from aqi.models import attribution as at


def frame(n_years=(2018, 2019, 2020)) -> pd.DataFrame:
    idx = pd.date_range(f"{n_years[0]}-04-01", f"{n_years[-1]}-12-31", freq="D", name="date_ist")
    rng = np.random.default_rng(0)
    md = idx.month * 100 + idx.day
    in_season = (md >= 915) & (md <= 1215)
    df = pd.DataFrame(index=idx)
    df["season"] = np.where(in_season, idx.year, np.nan)
    df["cal_day_of_season"] = (idx - pd.to_datetime(idx.year.astype(str) + "-09-15")).days
    for c in ("cal_weekday", "cal_month", "cal_diwali_window", "met_ws10", "path_u100",
              "path_v100", "met_n_hours", "pm_t0_partial", "pm_lag1", "pm_roll3"):  # fmt: skip
        df[c] = rng.normal(size=len(idx))
    for v in at.DAY_MET:
        df[f"fut_h1_{v}"] = np.arange(len(idx), dtype=float)
    df["fire_n"] = np.where(in_season, 500.0, 9.0)
    df["fire_tw24_lag1"] = np.where(in_season, 300.0, 0.0)
    df["fire_n_season_to_date"] = np.where(in_season, 1000.0, np.nan)
    y = pd.Series(100 + rng.normal(size=len(idx)), index=idx)
    return at.build_frame(df, y)


def test_build_frame_day_weather_is_previous_rows_h1():
    df = frame()
    # row T's day_* = row T-1's fut_h1_* (the full IST day T)
    assert df["day_ws10"].iloc[5] == df["fut_h1_ws10"].iloc[4]
    assert np.isnan(df["day_ws10"].iloc[0])


def test_columns_exclude_same_day_pm_and_qa():
    df = frame()
    main, lags = at.columns(df, "main"), at.columns(df, "pm_lags")
    assert not any(c.startswith("pm_") for c in main)
    assert "met_n_hours" not in main and "fut_h1_ws10" not in main
    assert {"pm_lag1", "pm_roll3"} <= set(lags) and "pm_t0_partial" not in lags
    with pytest.raises(ValueError):
        at.columns(df, "other")


def test_folds_hold_out_season_with_buffer():
    df = frame()
    for f in at.folds(df, seasons=(2019,)):
        assert (df.loc[f.test, "season"] == 2019).all()
        assert not (df.loc[f.train, "season"] == 2019).any()
        gap = (f.train.to_series() - f.test.min()).abs().min()
        assert gap > pd.Timedelta(days=at.BUFFER_DAYS)


def test_counterfactual_sets_fire_to_early_september():
    df = frame()
    cols = at.columns(df, "main")
    base = at.no_fire_baseline(df, cols)
    assert base["fire_n"] == 9.0
    cf = at.counterfactual(df, base)
    assert (cf["fire_n"] == 9.0).all() and (cf["fire_tw24_lag1"] == 0.0).all()
    day = df["cal_day_of_season"].clip(lower=-1) + 1
    assert np.allclose(cf["fire_n_season_to_date"], 9.0 * day)
    assert (cf["met_ws10"] == df["met_ws10"]).all()  # non-fire features unchanged


def test_share_clipped():
    assert list(at.share([100, 100, 100], [60, 120, -5])) == [0.4, 0.0, 1.0]


def test_stats_mass_weighted_and_skips_outage():
    idx = pd.to_datetime(["2020-10-20", "2020-11-01", "2020-12-10"])
    s = at.stats(np.array([100.0, 300.0, 50.0]), np.array([50.0, 150.0, np.nan]),
                 np.array([90.0, 310.0, 60.0]), idx)  # fmt: skip
    assert s["share_season"] == pytest.approx(200 / 400)
    assert s["share_peak"] == pytest.approx(0.5)
    assert s["fire_ugm3_season"] == pytest.approx(100.0)


def test_peak_window():
    idx = pd.to_datetime(["2020-10-14", "2020-10-15", "2020-11-20", "2020-11-21"])
    assert list(at.peak_window(idx)) == [False, True, True, False]
