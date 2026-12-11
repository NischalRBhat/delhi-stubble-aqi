"""Prediction intervals (PLAN 4.6) and severe-day probability (PLAN 4.7).

uv run python -m aqi.models.uncertainty

Split-conformal on the log scale. For each outer LOSO fold, the frozen model is run with inner
leave-one-season-out on the training seasons; the out-of-fold log residuals r = log1p(y) -
log1p(yhat) on in-season days form the calibration set. Interval: yhat scaled by the residual
quantiles. P(PM2.5 > 250) = share of calibration residuals that would push yhat above 250. The
severe-alert threshold is chosen on the calibration (training) predictions only.
"""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass

import numpy as np
import pandas as pd

from aqi.models import evaluate as ev
from aqi.models.baselines import Persistence
from aqi.models.tune import frozen_model, frozen_off_season

log = logging.getLogger("aqi.models")
LEVELS = (0.1, 0.5, 0.9)
MIN_PRECISION = 0.5  # PLAN §3 Q3: recall >= 0.7 at precision >= 0.5


def prob_above(yhat: np.ndarray, resid: np.ndarray, threshold: float = ev.SEVERE) -> np.ndarray:
    """P(y > threshold) with y = expm1(log1p(yhat) + r), r drawn from the calibration residuals."""
    need = np.log1p(threshold) - np.log1p(np.asarray(yhat, dtype=float))
    r = np.sort(resid)
    return 1.0 - np.searchsorted(r, need, side="right") / len(r)


def choose_threshold(p: np.ndarray, y_severe: np.ndarray, min_precision: float = MIN_PRECISION):
    """Highest-recall probability cut with precision >= min_precision; else the best-F1 cut."""
    best, best_f1 = None, (-1.0, 0.5)
    for t in np.unique(np.round(p, 3)):
        flag = p >= t
        tp = int((flag & y_severe).sum())
        prec = tp / max(int(flag.sum()), 1)
        rec = tp / max(int(y_severe.sum()), 1)
        f1 = 2 * prec * rec / (prec + rec) if tp else 0.0
        if prec >= min_precision and (best is None or rec > best[1] or
                                      (rec == best[1] and t > best[0])):  # fmt: skip
            best = (float(t), rec)
        if f1 > best_f1[0]:
            best_f1 = (f1, float(t))
    return best[0] if best is not None else best_f1[1]


@dataclass
class ConformalModel:
    name: str = "lightgbm_conformal"

    def fit(self, train: pd.DataFrame, h: int) -> ConformalModel:
        off = frozen_off_season()
        seasons = tuple(s for s in ev.CV_SEASONS if (train["season"] == s).any())
        cal = []
        for f in ev.loso_folds(train, h, seasons, off_season=off):
            m = frozen_model(h).fit(train.loc[f.train], h)
            cal.append(pd.DataFrame({"y": train.loc[f.test, f"y_h{h}"],
                                     "yhat": m.predict(train.loc[f.test])}))  # fmt: skip
        self.cal = pd.concat(cal)
        self.resid = np.log1p(self.cal["y"].to_numpy()) - np.log1p(self.cal["yhat"].to_numpy())
        # finite-sample split-conformal order statistics for a central 80% interval
        r, n = np.sort(self.resid), len(self.resid)
        k_lo = max(int(np.floor(0.1 * (n + 1))), 1)
        k_hi = min(int(np.ceil(0.9 * (n + 1))), n)
        self.q = (r[k_lo - 1], r[k_hi - 1])
        cal_p = prob_above(self.cal["yhat"].to_numpy(), self.resid)
        self.threshold = choose_threshold(cal_p, self.cal["y"].to_numpy() > ev.SEVERE)
        self.model = frozen_model(h).fit(train, h)
        return self

    def predict(self, test: pd.DataFrame) -> pd.DataFrame:
        yhat = self.model.predict(test)
        ly = np.log1p(yhat)
        return pd.DataFrame({"q10": np.expm1(ly + self.q[0]), "q50": yhat,
                             "q90": np.expm1(ly + self.q[1]),
                             "p_severe": prob_above(yhat, self.resid),
                             "alert": prob_above(yhat, self.resid) >= self.threshold,
                             "threshold": self.threshold}, index=test.index)  # fmt: skip


def interval_scores(p: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for s, g in [*p.groupby("season"), ("pooled", p)]:
        rows.append({"season": str(s), "n": len(g),
                     "coverage_%": 100 * ev.coverage(g["y"], g["q10"], g["q90"]),
                     "below_p10_%": 100 * float(np.mean(g["y"] < g["q10"])),
                     "above_p90_%": 100 * float(np.mean(g["y"] > g["q90"])),
                     "width_median": float(np.median(g["q90"] - g["q10"])),
                     "pinball_p10": ev.pinball(g["y"], g["q10"], 0.1),
                     "pinball_p50": ev.pinball(g["y"], g["q50"], 0.5),
                     "pinball_p90": ev.pinball(g["y"], g["q90"], 0.9),
                     "mae": ev.mae(g["y"], g["q50"])})  # fmt: skip
    return pd.DataFrame(rows)


def severe_scores(p: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for s, g in [*p.groupby("season"), ("pooled", p)]:
        obs = g["y"] > ev.SEVERE
        tp = int((g["alert"] & obs).sum())
        rows.append(
            {
                "season": str(s),
                "n": len(g),
                "severe_days": int(obs.sum()),
                "alerts": int(g["alert"].sum()),
                "hits": tp,
                "precision": tp / g["alert"].sum() if g["alert"].sum() else np.nan,
                "recall": tp / obs.sum() if obs.sum() else np.nan,
                "threshold": float(g["threshold"].iloc[0]) if s != "pooled" else np.nan,
            }
        )
    return pd.DataFrame(rows)  # fmt: skip


def plot_pr(preds: dict[int, pd.DataFrame], path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.metrics import average_precision_score, precision_recall_curve

    from aqi.eda import SERIES

    fig, ax = plt.subplots(figsize=(6.5, 5))
    for (h, p), c in zip(preds.items(), SERIES, strict=False):
        obs = p["y"] > ev.SEVERE
        prec, rec, _ = precision_recall_curve(obs, p["p_severe"])
        ap = average_precision_score(obs, p["p_severe"])
        ax.step(rec, prec, where="post", color=c, lw=1.6)
        ax.text(0.99, 0.97 - 0.06 * (h - 1), f"h = {h} (AP {ap:.2f})", color=c, fontsize=9,
                ha="right", va="top", transform=ax.transAxes, fontweight="bold")  # fmt: skip
        tp = (p["alert"] & obs).sum()
        ax.plot(tp / obs.sum(), tp / max(p["alert"].sum(), 1), "o", color=c, ms=6)
    ax.axhline(MIN_PRECISION, color="#888888", lw=0.8, ls="--")
    ax.axvline(0.7, color="#888888", lw=0.8, ls="--")
    ax.text(0.71, 0.02, "target: recall ≥ 0.7, precision ≥ 0.5", fontsize=7, color="#666666")
    ax.set(xlabel="Recall", ylabel="Precision", xlim=(0, 1.02), ylim=(0, 1.05))
    ax.set_title("Severe day (PM2.5 > 250): precision–recall, LOSO test seasons\n"
                 "dots = threshold chosen on training folds", loc="left", fontsize=10)  # fmt: skip
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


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
    off = frozen_off_season()
    preds, sections = {}, []
    for h in (1, 2, 3):
        p = ev.run_loso(ConformalModel, df, h, off_season=off)
        preds[h] = p
        isc, ssc = interval_scores(p), severe_scores(p)
        point = ev.score(p).set_index(["scope", "season"])
        pers = ev.score(ev.run_loso(Persistence, df, h, off_season=off))
        pers = pers.set_index(["scope", "season"])
        sections.append((h, isc, ssc, point, pers))
        pooled = isc.set_index("season").loc["pooled"]
        sv = ssc.set_index("season").loc["pooled"]
        with mlflow.start_run(run_name=f"conformal_h{h}"):
            mlflow.set_tags(
                {
                    "stage": "uncertainty",
                    "git_sha": sha,
                    "data_hash": dhash,
                    "training": "full-year (ADR-007)" if off else "season",
                }
            )
            mlflow.log_params({"h": h})
            mlflow.log_metrics({"coverage": pooled["coverage_%"], "mae_pooled": pooled["mae"],
                                "pinball_p10": pooled["pinball_p10"],
                                "pinball_p90": pooled["pinball_p90"],
                                "severe_precision": sv["precision"],
                                "severe_recall": sv["recall"]})  # fmt: skip
        log.info("h=%d\n%s\n%s", h, isc.round(2).to_string(index=False),
                 ssc.round(2).to_string(index=False))  # fmt: skip
    rep = PROJECT_ROOT / "reports"
    plot_pr(preds, rep / "figures" / "severe_pr.png")
    for h, p in preds.items():
        ev.plot_seasons(
            {"lightgbm": p},
            h,
            rep / "figures" / f"intervals_h{h}.png",
            f"LightGBM p50 with 80% interval, h = {h}",
            band=("q10", "q90"),
        )
    write_report(rep / "uncertainty.md", sections, off, dhash, sha)
    get_engine().dispose()
    return 0


def write_report(path, sections, off: bool, dhash: str, sha: str) -> None:
    lines = [
        "# Uncertainty and severe-day alerts (PLAN 4.6, 4.7)",
        "",
        "LOSO over 2018–2021, frozen per-horizon LightGBM config, "
        + (
            "full-year training (ADR-007; chosen after seeing LOSO results, so these numbers are "
            "slightly optimistic)."
            if off
            else "season-only training."
        ),
        "The 2025 holdout is not used. Units µg/m³.",
        "",
        "**Method.** Split-conformal on the log scale. In each outer fold the model is run with",
        "inner leave-one-season-out on the training seasons; the out-of-fold log residuals of",
        "in-season days are the calibration set. p10/p90 = point forecast × exp(residual",
        "quantiles), nominal 80%. P(severe) = share of calibration residuals that would put the",
        "forecast above 250 µg/m³. The alert threshold on that probability is chosen on the",
        "calibration predictions only: the highest recall with precision ≥ 0.5.",
        "",
        "Targets: [p10, p90] coverage 75–85% (PLAN 4.6); severe recall ≥ 0.7 at precision ≥ 0.5",
        "(PLAN §3 Q3).",
        "",
    ]
    for h, isc, ssc, point, pers in sections:
        sv = ssc.set_index("season").loc["pooled"]
        cov = isc.set_index("season").loc["pooled", "coverage_%"]
        m_all, p_all = point.loc[("season", "pooled"), "mae"], pers.loc[("season", "pooled"), "mae"]
        m_on, p_on = point.loc[("oct_nov", "pooled"), "mae"], pers.loc[("oct_nov", "pooled"), "mae"]
        lines += [
            f"## h = {h}",
            "",
            f"Point MAE (p50) {m_all:.1f} vs persistence {p_all:.1f} (skill "
            f"{100 * ev.skill(m_all, p_all):.1f}%); Oct–Nov {m_on:.1f} vs {p_on:.1f} (skill "
            f"{100 * ev.skill(m_on, p_on):.1f}%).",
            "",
            f"Interval coverage {cov:.1f}% ({'within' if 75 <= cov <= 85 else 'outside'} 75–85%).",
            "",
            ev.md_table(isc, "{:.2f}"),
            "",
            f"Severe alerts: precision {sv['precision']:.2f}, recall {sv['recall']:.2f} "
            f"({int(sv['hits'])} of {int(sv['severe_days'])} severe days caught, "
            f"{int(sv['alerts'])} alerts).",
            "",
            ev.md_table(ssc, "{:.2f}"),
            "",
        ]
    lines += ["Figures: `reports/figures/severe_pr.png`, `reports/figures/intervals_h{1,2,3}.png`.",
              "", f"Data hash `{dhash}`, code `{sha}`. MLflow experiment `forecast` "
              "(stage=uncertainty).", ""]  # fmt: skip
    path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
