"""Baselines (PLAN 4.2): persistence, climatology, ridge; h = 1, 2, 3.

uv run python -m aqi.models.baselines
"""

from __future__ import annotations

import logging
import sys

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from aqi.models import evaluate as ev

log = logging.getLogger("aqi.models")

# persistence: today's PM2.5 up to the 18:00 issue time; if too few stations reported, the
# previous full days, then the 3- and 7-day means. The fallback counts are reported.
PERSISTENCE_CHAIN = ev.RECENT_PM


class Persistence:
    name = "persistence"

    def fit(self, train: pd.DataFrame, h: int) -> Persistence:
        return self

    def predict(self, test: pd.DataFrame) -> np.ndarray:
        out = pd.Series(np.nan, index=test.index)
        for c in PERSISTENCE_CHAIN:
            out = out.fillna(test[c])
        return out.to_numpy()

    @staticmethod
    def fallback_counts(test: pd.DataFrame) -> dict[str, int]:
        used, left = {}, pd.Series(True, index=test.index)
        for c in PERSISTENCE_CHAIN:
            hit = left & test[c].notna()
            used[c] = int(hit.sum())
            left &= ~hit
        used["none"] = int(left.sum())
        return used


class Climatology:
    """Mean of log1p(PM2.5) by day of season of the target day, over the training seasons,
    smoothed with a centred 15-day window."""

    name = "climatology"

    def __init__(self, window: int = 15):
        self.window = window

    def fit(self, train: pd.DataFrame, h: int) -> Climatology:
        self.h = h
        doy = train["cal_day_of_season"] + h
        m = np.log1p(train[f"y_h{h}"]).groupby(doy).mean()
        full = m.reindex(np.arange(int(doy.min()) - 30, int(doy.max()) + 31))
        self.curve = full.rolling(self.window, center=True, min_periods=1).mean()
        self.curve = self.curve.interpolate(limit_direction="both")
        return self

    def predict(self, test: pd.DataFrame) -> np.ndarray:
        doy = (test["cal_day_of_season"] + self.h).clip(self.curve.index.min(),
                                                        self.curve.index.max())  # fmt: skip
        return np.expm1(self.curve.reindex(doy).to_numpy())


class RidgeModel:
    """Ridge on log1p(PM2.5). Median imputation + missing indicators, fitted on the training
    fold only. Alpha chosen by inner leave-one-season-out on the training seasons."""

    name = "ridge"
    ALPHAS = (0.3, 1.0, 3.0, 10.0, 30.0, 100.0, 300.0)

    def __init__(self, perfect_met: bool = False, alpha: float | None = None):
        self.perfect_met = perfect_met
        self.alpha = alpha

    def _pipe(self, alpha: float):
        return make_pipeline(SimpleImputer(strategy="median", add_indicator=True),
                             StandardScaler(), Ridge(alpha=alpha))  # fmt: skip

    def fit(self, train: pd.DataFrame, h: int) -> RidgeModel:
        self.cols = ev.feature_columns(train, self.perfect_met)
        alpha = self.alpha if self.alpha is not None else self._select_alpha(train, h)
        self.alpha_ = alpha
        y = np.log1p(train[f"y_h{h}"])
        self.pipe = self._pipe(alpha).fit(train[self.cols], y)
        return self

    def _select_alpha(self, train: pd.DataFrame, h: int) -> float:
        seasons = tuple(s for s in ev.CV_SEASONS if (train["season"] == s).any())
        scores = {}
        for a in self.ALPHAS:
            err = []
            for f in ev.loso_folds(train, h, seasons):
                p = self._pipe(a).fit(train.loc[f.train, self.cols],
                                      np.log1p(train.loc[f.train, f"y_h{h}"]))  # fmt: skip
                pred = np.expm1(p.predict(train.loc[f.test, self.cols]))
                err.append(ev.mae(train.loc[f.test, f"y_h{h}"], pred))
            scores[a] = np.mean(err)
        return min(scores, key=scores.get)

    def predict(self, test: pd.DataFrame) -> np.ndarray:
        return np.expm1(self.pipe.predict(test[self.cols]))


MODELS = {"persistence": Persistence, "climatology": Climatology, "ridge": RidgeModel}


def summary_table(preds: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """One row per model: MAE per season, mean ± sd, pooled, Oct-Nov pooled, skill."""
    cmp = ev.comparison_table(preds, reference="persistence")
    rows = []
    for name, g in cmp.groupby("model", sort=False):
        s = g[g["scope"] == "season"].set_index("season")
        o = g[g["scope"] == "oct_nov"].set_index("season")
        r = {"model": name}
        for season in s.index:
            if season not in ("pooled", "mean", "sd"):
                r[season] = s.loc[season, "mae"]
        r["mean"] = s.loc["mean", "mae"]
        r["sd"] = s.loc["sd", "mae"]
        r["pooled"] = s.loc["pooled", "mae"]
        r["skill_%"] = 100 * s.loc["pooled", "skill"]
        r["oct_nov"] = o.loc["pooled", "mae"]
        r["skill_oct_nov_%"] = 100 * o.loc["pooled", "skill"]
        r["bias"] = s.loc["pooled", "bias"]
        rows.append(r)
    return pd.DataFrame(rows)


def main() -> int:
    from aqi.config import PROJECT_ROOT
    from aqi.db import get_engine
    from aqi.models import tracking

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s",
                        stream=sys.stdout)  # fmt: skip
    with get_engine().connect() as conn:
        df = ev.load_dataset(conn)
        dhash = tracking.data_hash(conn)
    mlflow = tracking.setup("forecast")
    sha = tracking.git_sha()
    sections = []
    for h in (1, 2, 3):
        preds = {n: ev.run_loso(M, df, h) for n, M in MODELS.items()}
        ev.same_rows(preds)
        tab = summary_table(preds)
        test = df.loc[preds["persistence"].index]
        fb = Persistence.fallback_counts(test)
        for name, p in preds.items():
            sc = ev.score(p).set_index(["scope", "season"])
            with mlflow.start_run(run_name=f"{name}_h{h}"):
                mlflow.set_tags({"stage": "baseline", "model": name, "git_sha": sha,
                                 "data_hash": dhash, "cv": "LOSO 2018-2021"})  # fmt: skip
                mlflow.log_params({"h": h, "n_test": len(p)})
                mlflow.log_metrics({
                    "mae_mean": sc.loc[("season", "mean"), "mae"],
                    "mae_sd": sc.loc[("season", "sd"), "mae"],
                    "mae_pooled": sc.loc[("season", "pooled"), "mae"],
                    "rmse_pooled": sc.loc[("season", "pooled"), "rmse"],
                    "mae_oct_nov": sc.loc[("oct_nov", "pooled"), "mae"],
                    **{f"mae_{s}": sc.loc[("season", str(s)), "mae"]
                       for s in p["season"].unique()},
                })  # fmt: skip
        ev.plot_seasons(
            preds,
            h,
            PROJECT_ROOT / "reports" / "figures" / f"baselines_h{h}.png",
            f"Baselines, h = {h}: observed vs predicted (LOSO test seasons)",
        )
        log.info("h=%d\n%s", h, tab.round(1).to_string(index=False))
        sections.append((h, tab, fb, len(p), ev.n_unscored(df, h)))
    write_report(sections, PROJECT_ROOT / "reports" / "baselines.md", dhash, sha)
    get_engine().dispose()
    return 0


def write_report(sections, path, dhash: str, sha: str) -> None:
    lines = [
        "# Baselines (PLAN 4.2)",
        "",
        "Leave-one-season-out over the 2018–2021 burning seasons (Sep 15 – Dec 15). Each model is",
        "fitted on the other seasons plus Oct 2022 and scored on the held-out season (ADR-004).",
        "The 2025 season is not used. MAE in µg/m³ of Delhi daily PM2.5 on the target day T+h.",
        "Skill % = 100·(1 − MAE / MAE(persistence)). *mean ± sd* is over the four seasons;",
        "*pooled* is over all test days. *oct_nov* = target day in Oct or Nov (PLAN §3 Q2).",
        "",
        "- **persistence**: today's PM2.5 up to the 18:00 issue time (00:00–17:59 IST), falling",
        "  back to the latest earlier daily mean (T−1, T−2) and then the 3- and 7-day means.",
        "- **climatology**: mean of log PM2.5 by day of season of the target day over the training",
        "  seasons, 15-day smoothing.",
        "- **ridge**: ridge regression on log1p(PM2.5) with every met-free feature (no `fut_*`),",
        "  median imputation + missing-value indicators fitted per fold, alpha by inner LOSO.",
        "",
    ]
    for h, tab, fb, n, skipped in sections:
        lines += [f"## h = {h} ({n} test days; {skipped} without any PM2.5 in the previous 7 days "
                  "are not scored, see below)", "", ev.md_table(tab), "",
                  f"Persistence inputs used: {fb}.", ""]  # fmt: skip
    lines += ["Unscored days are the last days of the documented OpenAQ outages (2019-11-09..11,",
              "2021-10-11..13) and 2020-09-25. With no recent observation persistence is",
              "undefined, so all models are scored on the same reduced set.",
              "Nothing is imputed (ADR-006).", "",
              "Figures: `reports/figures/baselines_h{1,2,3}.png`.", "",
              f"Data hash `{dhash}`, code `{sha}`. MLflow experiment `forecast` (stage=baseline).",
              ""]  # fmt: skip
    path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
