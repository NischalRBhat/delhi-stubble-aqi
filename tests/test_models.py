"""Evaluation harness and baselines (PLAN 4.1, 4.2) on synthetic data."""

import numpy as np
import pandas as pd
import pytest

from aqi.models import evaluate as ev
from aqi.models.baselines import Climatology, Persistence, RidgeModel


def _frame(start="2018-01-01", end="2026-11-30", seed=0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start, end, freq="D", name="date_ist")
    df = pd.DataFrame(index=idx)
    sep15 = pd.to_datetime([f"{y}-09-15" for y in idx.year])
    dec15 = pd.to_datetime([f"{y}-12-15" for y in idx.year])
    in_season = (idx >= sep15) & (idx <= dec15)
    df["in_season"] = in_season.astype(float)
    df["season"] = np.where(in_season, idx.year, np.nan)
    df["cal_day_of_season"] = (idx - sep15).days.astype(float)
    df["cal_year_idx"] = idx.year - 2018.0
    seasonal = 80 + 150 * np.exp(-(((df["cal_day_of_season"] - 55) / 20) ** 2))
    pm = seasonal * rng.lognormal(0, 0.25, len(idx))
    df["pm_lag1"] = pd.Series(pm, idx).shift(1)
    df["pm_lag2"] = pd.Series(pm, idx).shift(2)
    df["pm_roll3"] = pd.Series(pm, idx).shift(1).rolling(3).mean()
    df["pm_roll7"] = pd.Series(pm, idx).shift(1).rolling(7).mean()
    df["pm_t0_partial"] = pm * rng.lognormal(0, 0.1, len(idx))
    df["fire_tw24"] = rng.gamma(2, 100, len(idx))
    df["fut_h1_ws10"] = rng.gamma(2, 1, len(idx))
    for h in (1, 2, 3):
        df[f"y_h{h}"] = pd.Series(pm, idx).shift(-h)
    return df


class Dummy:
    name = "dummy"

    def fit(self, train, h):
        self.h, self.m = h, train[f"y_h{h}"].median()
        self.train_index = train.index
        return self

    def predict(self, test):
        return np.full(len(test), self.m)


def test_holdout_dropped_by_default():
    df = ev.drop_holdout(_frame())
    assert df.index.max() + pd.Timedelta(days=3) < ev.HOLDOUT_START
    assert not (df["season"] >= 2025).any()


def test_folds_refuse_holdout_rows():
    with pytest.raises(ValueError, match="holdout"):
        next(ev.loso_folds(_frame(), 1))


def test_loso_folds_are_disjoint_and_season_pure():
    df = ev.drop_holdout(_frame())
    folds = list(ev.loso_folds(df, 1))
    assert [f.season for f in folds] == list(ev.CV_SEASONS)
    for f in folds:
        assert set(df.loc[f.test, "season"]) == {f.season}
        assert f.train.intersection(f.test).empty
        assert f.season not in set(df.loc[f.train, "season"])
        assert df.loc[f.train, "season"].notna().all()  # in-season only by default
        assert 2022 in set(df.loc[f.train, "season"])  # Oct 2022 rows train only
    # off-season rows keep a buffer around the test season
    for f in ev.loso_folds(df, 1, off_season=True):
        gap = np.abs(f.train.to_numpy()[:, None] - f.test.to_numpy()[None, :])
        assert gap.min() > pd.Timedelta(days=10)


def test_run_loso_with_dummy_model_and_score():
    df = ev.drop_holdout(_frame())
    preds = ev.run_loso(Dummy, df, 2)
    assert set(preds["season"]) == set(ev.CV_SEASONS) and preds["yhat"].notna().all()
    sc = ev.score(preds)
    assert {"pooled", "mean", "sd"} <= set(sc["season"])
    assert set(sc["scope"]) == {"season", "oct_nov"}
    on = preds[ev.peak_mask(preds.index, 2)]
    assert ((on.index + pd.Timedelta(days=2)).month.isin([10, 11])).all()


def test_metrics():
    y, p = np.array([100.0, 200.0]), np.array([110.0, 180.0])
    assert ev.mae(y, p) == 15.0
    assert ev.rmse(y, p) == pytest.approx(np.sqrt(250))
    assert ev.mape(y, p) == pytest.approx(10.0)
    assert ev.bias(y, p) == -5.0
    assert ev.skill(80, 100) == pytest.approx(0.2)
    assert ev.pinball([10.0], [8.0], 0.9) == pytest.approx(1.8)
    assert ev.coverage([1, 5, 9], [0, 0, 0], [6, 6, 6]) == pytest.approx(2 / 3)


def test_feature_columns_default_is_met_free():
    df = _frame()
    cols = ev.feature_columns(df)
    assert "fut_h1_ws10" not in cols and "season" not in cols and "y_h1" not in cols
    assert "cal_year_idx" not in cols
    assert "fut_h1_ws10" in ev.feature_columns(df, perfect_met=True)


def test_persistence_fallback_chain():
    t = pd.DataFrame({"pm_t0_partial": [100, np.nan, np.nan, np.nan],
                      "pm_lag1": [1, 200, np.nan, np.nan],
                      "pm_lag2": np.nan, "pm_roll3": [2, 3, 300, np.nan],
                      "pm_roll7": np.nan}, dtype=float)  # fmt: skip
    p = Persistence().predict(t)
    np.testing.assert_array_equal(p[:3], [100, 200, 300])
    assert Persistence.fallback_counts(t) == {"pm_t0_partial": 1, "pm_lag1": 1, "pm_lag2": 0,
                                             "pm_roll3": 1, "pm_roll7": 0, "none": 1}  # fmt: skip


def test_baselines_beat_constant_on_synthetic():
    df = ev.drop_holdout(_frame())
    dummy = ev.score(ev.run_loso(Dummy, df, 1)).set_index(["scope", "season"])
    for M in (Climatology, Persistence, RidgeModel):
        s = ev.score(ev.run_loso(M, df, 1)).set_index(["scope", "season"])
        assert s.loc[("season", "pooled"), "mae"] < dummy.loc[("season", "pooled"), "mae"]


def test_lightgbm_forecaster_fits_inner_folds_only():
    from aqi.models.train import LGBMForecaster

    df = ev.drop_holdout(_frame())
    fold = next(ev.loso_folds(df, 1))
    for mode in ("anchor", "level"):
        m = LGBMForecaster(mode=mode).fit(df.loc[fold.train], 1)
        assert len(m.inner_rounds_) == 3  # inner LOSO over the 3 other CV seasons
        assert "fut_h1_ws10" not in m.cols and "season" not in m.cols
        p = m.predict(df.loc[fold.test])
        assert np.isfinite(p).all() and (p > 0).all()


def test_frozen_model_from_config():
    from aqi.models.tune import frozen_model

    frozen = {"h1": {"use": "default", "mode": "anchor"},
              "h2": {"use": "tuned", "mode": "level", "n_rounds": 50,
                     "params": {"num_leaves": 4}}}  # fmt: skip
    m1, m2 = frozen_model(1, frozen), frozen_model(2, frozen, perfect_met=True)
    assert m1.mode == "anchor" and m1.n_rounds is None
    assert m2.mode == "level" and m2.n_rounds == 50 and m2.params == {"num_leaves": 4}
    assert m2.perfect_met


def test_ablation_variants_partition_fire_columns():
    from aqi.models.ablations import fire_lag_group, variant_columns

    cols = ["pm_lag1", "met_vent", "met_blh_night_min", "fire_n", "fire_frp_src", "fire_tw24",
            "fire_tw24_lag1", "fire_n_upwind", "fire_n_lag2", "fire_tw24_per_vent",
            "fire_n_season_to_date", "fire_tw24_sum3"]  # fmt: skip
    v = variant_columns(cols)
    assert not any(c.startswith("fire_") for c in v["no_fire"])
    assert set(v["raw_fire_only"]) & {"fire_tw24", "fire_tw24_lag1", "fire_n_upwind"} == set()
    assert "fire_n" not in v["transport_only"] and "fire_tw24_sum3" in v["transport_only"]
    assert "met_vent" not in v["no_blh"] and "fire_tw24_per_vent" not in v["no_blh"]
    assert fire_lag_group("fire_n_lag2") == "lag2" and fire_lag_group("fire_n") == "lag0"
    assert fire_lag_group("met_vent") is None


def test_prob_above_and_threshold_choice():
    from aqi.models.uncertainty import choose_threshold, prob_above

    resid = np.log(np.array([0.5, 1.0, 1.0, 2.0]))  # y = yhat * {0.5, 1, 1, 2}
    p = prob_above(np.array([100.0, 200.0, 600.0]), resid)
    # 100: never > 250; 200: only x2 (=400) -> 0.25; 600: x0.5 = 300 > 250 -> 1.0
    np.testing.assert_allclose(p, [0.0, 0.25, 1.0], atol=0.02)
    probs = np.array([0.1, 0.2, 0.4, 0.6, 0.8, 0.9])
    severe = np.array([False, False, True, False, True, True])
    t = choose_threshold(probs, severe)
    flag = probs >= t
    assert (flag & severe).sum() / flag.sum() >= 0.5 and (flag & severe).sum() == 3
