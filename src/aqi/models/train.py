"""LightGBM point models (PLAN 4.3): one model per horizon, LOSO-evaluated, logged to MLflow.

uv run python -m aqi.models.train

Target: by default the model learns log1p(y) - log1p(persistence) ("anchor" mode), because trees
cannot extrapolate levels and persistence is the reference to beat; "level" mode learns log1p(y)
directly and is reported for comparison. The mode was fixed before any LightGBM result was seen.
Tree count: early stopping on each inner leave-one-season-out split of the training seasons; the
median best iteration is used to refit on all training rows. Test seasons are never seen.
"""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass, field

import lightgbm as lgb
import numpy as np
import pandas as pd

from aqi.models import evaluate as ev
from aqi.models.baselines import Persistence

log = logging.getLogger("aqi.models")

DEFAULT_PARAMS: dict = {
    "objective": "l1",
    "learning_rate": 0.03,
    "num_leaves": 15,
    "min_data_in_leaf": 20,
    "feature_fraction": 0.8,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "lambda_l2": 1.0,
    "max_bin": 63,
    "verbose": -1,
    "seed": 7,
    "deterministic": True,
    "force_row_wise": True,
    "num_threads": 4,
}
MAX_ROUNDS = 2000
PATIENCE = 100


def anchor(df: pd.DataFrame) -> pd.Series:
    """log1p of the persistence forecast (NaN where no recent PM2.5)."""
    return pd.Series(np.log1p(Persistence().predict(df)), index=df.index)


@dataclass
class LGBMForecaster:
    perfect_met: bool = False
    mode: str = "anchor"  # "anchor" | "level"
    params: dict = field(default_factory=dict)
    n_rounds: int | None = None  # fixed tree count (skips the inner early stopping)
    cols: list[str] | None = None  # explicit feature list (ablations)
    off_season_weight: float = 0.3  # sample weight of off-season rows, when the fold has any
    name: str = "lightgbm"

    def _xy(self, df: pd.DataFrame, h: int | None = None):
        a = anchor(df) if self.mode == "anchor" else pd.Series(0.0, index=df.index)
        y = None if h is None else np.log1p(df[f"y_h{h}"]) - a
        return df[self.cols], y, a

    def _data(self, df: pd.DataFrame, h: int) -> lgb.Dataset:
        x, y, _ = self._xy(df, h)
        w = np.where(df["season"].isna(), self.off_season_weight, 1.0)
        return lgb.Dataset(x, y, weight=w)

    def _params(self) -> dict:
        return {**DEFAULT_PARAMS, **self.params}

    def fit(self, train: pd.DataFrame, h: int) -> LGBMForecaster:
        if self.mode == "anchor":
            train = train[anchor(train).notna()]  # anchor undefined: row not usable
        self.cols = self.cols or ev.feature_columns(train, self.perfect_met)
        self.h = h
        self.rounds_ = self.n_rounds or self._inner_rounds(train, h)
        self.booster = lgb.train(self._params(), self._data(train, h), self.rounds_)
        return self

    def _inner_rounds(self, train: pd.DataFrame, h: int) -> int:
        seasons = tuple(s for s in ev.CV_SEASONS if (train["season"] == s).any())
        off = bool(train["season"].isna().any())  # full-year training: same in the inner folds
        best = []
        for f in ev.loso_folds(train, h, seasons, off_season=off):
            b = lgb.train(self._params(), self._data(train.loc[f.train], h), MAX_ROUNDS,
                          valid_sets=[self._data(train.loc[f.test], h)],
                          callbacks=[lgb.early_stopping(PATIENCE, verbose=False)])  # fmt: skip
            best.append(b.best_iteration)
        self.inner_rounds_ = best
        return max(int(np.median(best)), 10)

    def predict(self, test: pd.DataFrame) -> np.ndarray:
        x, _, a = self._xy(test)
        return np.expm1(self.booster.predict(x) + a.to_numpy())

    def importance(self) -> pd.Series:
        g = self.booster.feature_importance("gain")
        return pd.Series(g, index=self.booster.feature_name()).sort_values(ascending=False)


def run_with_importance(make, df: pd.DataFrame, h: int) -> tuple[pd.DataFrame, pd.DataFrame, list]:
    """run_loso, also collecting per-fold gain importance and tree counts."""
    imps, rounds, out = [], [], []
    for fold in ev.loso_folds(df, h):
        m = make().fit(df.loc[fold.train], h)
        res = pd.DataFrame({"season": fold.season, "h": h, "y": df.loc[fold.test, f"y_h{h}"]})
        res["yhat"] = m.predict(df.loc[fold.test])
        out.append(res)
        imps.append(m.importance().rename(fold.season))
        rounds.append(m.rounds_)
    imp = pd.concat(imps, axis=1).fillna(0)
    imp = imp.div(imp.sum()).mean(axis=1).sort_values(ascending=False).rename("gain_share")
    return pd.concat(out), imp.to_frame(), rounds


def main() -> int:
    from aqi.config import PROJECT_ROOT
    from aqi.db import get_engine
    from aqi.models import tracking
    from aqi.models.baselines import Climatology, RidgeModel, summary_table

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s",
                        stream=sys.stdout)  # fmt: skip
    with get_engine().connect() as conn:
        df = ev.load_dataset(conn)
        dhash = tracking.data_hash(conn)
    mlflow = tracking.setup("forecast")
    sha = tracking.git_sha()
    reports = PROJECT_ROOT / "reports"
    sections = []
    for h in (1, 2, 3):
        preds = {n: ev.run_loso(M, df, h) for n, M in
                 (("persistence", Persistence), ("climatology", Climatology),
                  ("ridge", RidgeModel))}  # fmt: skip
        variants = {
            "lightgbm": lambda: LGBMForecaster(),
            "lightgbm_level": lambda: LGBMForecaster(mode="level", name="lightgbm_level"),
        }
        imps = {}
        for name, make in variants.items():
            p, imp, rounds = run_with_importance(make, df, h)
            preds[name], imps[name] = p, imp
            sc = ev.score(p).set_index(["scope", "season"])
            with mlflow.start_run(run_name=f"{name}_h{h}"):
                mlflow.set_tags({"stage": "lightgbm", "model": name, "git_sha": sha,
                                 "data_hash": dhash, "cv": "LOSO 2018-2021",
                                 "features": "met-free"})  # fmt: skip
                mlflow.log_params({"h": h, "mode": make().mode, "rounds": str(rounds),
                                   **DEFAULT_PARAMS})  # fmt: skip
                mlflow.log_metrics({
                    "mae_mean": sc.loc[("season", "mean"), "mae"],
                    "mae_sd": sc.loc[("season", "sd"), "mae"],
                    "mae_pooled": sc.loc[("season", "pooled"), "mae"],
                    "rmse_pooled": sc.loc[("season", "pooled"), "rmse"],
                    "mae_oct_nov": sc.loc[("oct_nov", "pooled"), "mae"],
                    **{f"mae_{s}": sc.loc[("season", str(s)), "mae"]
                       for s in p["season"].unique()},
                })  # fmt: skip
                mlflow.log_text(imp.to_csv(), "feature_importance.csv")
        ev.same_rows(preds)
        tab = summary_table(preds)
        log.info("h=%d\n%s", h, tab.round(1).to_string(index=False))
        ev.plot_seasons({k: preds[k] for k in ("persistence", "ridge", "lightgbm")}, h,
                        reports / "figures" / f"lightgbm_h{h}.png",
                        f"LightGBM vs baselines, h = {h} (LOSO test seasons)")  # fmt: skip
        sections.append((h, tab, imps["lightgbm"].head(15)))
    write_report(sections, reports / "lightgbm.md", dhash, sha)
    get_engine().dispose()
    return 0


def write_report(sections, path, dhash: str, sha: str) -> None:
    lines = [
        "# LightGBM point models (PLAN 4.3)",
        "",
        "Same LOSO protocol and test days as `reports/baselines.md` (2018–2021 seasons; 2025",
        "not used). Met-free features only (no `fut_*`). MAE in µg/m³.",
        "",
        "- **lightgbm** (default): L1 objective on log1p(y) − log1p(persistence), i.e. it learns",
        "  the change from today's level. Fixed before any result was seen.",
        "- **lightgbm_level**: the same model learning log1p(y) directly, for comparison.",
        "- Tree count: early stopping (patience 100, lr 0.03) on each inner leave-one-season-out",
        "  split of the training seasons; refit on all training rows with the median.",
        "",
        "The level variant scores better on these test seasons, but choosing it from this table",
        "would be selecting on the test folds. The choice is made in 4.4 by inner LOSO only.",
        "",
    ]
    for h, tab, imp in sections:
        lines += [f"## h = {h}", "", ev.md_table(tab), "",
                  "Top features (mean share of gain over folds, default model):", "",
                  ev.md_table(imp.reset_index(names="feature"), "{:.3f}"), ""]  # fmt: skip
    lines += [f"Data hash `{dhash}`, code `{sha}`. MLflow experiment `forecast` "
              "(stage=lightgbm).", ""]  # fmt: skip
    path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
