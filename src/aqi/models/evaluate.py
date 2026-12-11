"""Evaluation harness (PLAN 4.1): dataset, leave-one-season-out splits, metrics, reports, plots.

Rules (PLAN §10.2):
- Development data ends before `HOLDOUT_START` (2025-01-01). Rows whose issue day or target day
  is on or after it are dropped unless `include_holdout=True`, which only step 4.11 may pass.
- Test folds are the burning seasons 2018-2021 (ADR-004). Season 2022 (Oct 2022 rows) is training
  data only. No shuffling, no random K-fold.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Protocol

import numpy as np
import pandas as pd
from sqlalchemy import Connection, text

from aqi.features.build import TARGETS, future_columns

HOLDOUT_START = pd.Timestamp("2025-01-01")  # 2025 season = locked holdout; 2026 = extra test
CV_SEASONS = (2018, 2019, 2020, 2021)
SEVERE = 250.0  # µg/m³, Indian NAQI "Severe" (PLAN §5)
# columns never used as model inputs: fold ids, and the year trend (2025/26 lie outside the
# training years, and LOSO with interior seasons cannot test that extrapolation)
NON_FEATURES = ("season", "in_season", "cal_year_idx")
# a test day is scored only if Delhi PM2.5 was observed at least once in the 7 days up to the
# issue time (otherwise persistence is undefined). These are the ends of the OpenAQ outages.
RECENT_PM = ("pm_t0_partial", "pm_lag1", "pm_lag2", "pm_roll3", "pm_roll7")


class Model(Protocol):
    name: str

    def fit(self, train: pd.DataFrame, h: int) -> Model: ...

    def predict(self, test: pd.DataFrame) -> np.ndarray: ...


# ---------------------------------------------------------------- dataset


def load_dataset(conn: Connection, include_holdout: bool = False) -> pd.DataFrame:
    """features.daily as a wide frame indexed by issue day (IST)."""
    rows = conn.execute(
        text(f"SELECT date_ist, features, {', '.join(TARGETS)} FROM features.daily ORDER BY 1")
    ).all()
    df = pd.DataFrame([r.features for r in rows], index=pd.DatetimeIndex(
        [pd.Timestamp(r.date_ist) for r in rows], name="date_ist"))  # fmt: skip
    for t in TARGETS:
        df[t] = [getattr(r, t) for r in rows]
    df = df.astype("float64")
    return df if include_holdout else drop_holdout(df)


def drop_holdout(df: pd.DataFrame) -> pd.DataFrame:
    """Remove every row whose issue day, or any target day (T+3), reaches the holdout."""
    h_max = len(TARGETS)
    keep = df.index + pd.Timedelta(days=h_max) < HOLDOUT_START
    return df[keep]


def feature_columns(df: pd.DataFrame, perfect_met: bool = False) -> list[str]:
    """Model inputs. The default is the strictly honest met-free set (no fut_* columns)."""
    fut = set(future_columns(df.columns))
    return [
        c
        for c in df.columns
        if c not in TARGETS and c not in NON_FEATURES and (perfect_met or c not in fut)
    ]


# ---------------------------------------------------------------- splits


@dataclass(frozen=True)
class Fold:
    season: int
    train: pd.DatetimeIndex
    test: pd.DatetimeIndex


def loso_folds(
    df: pd.DataFrame,
    h: int,
    seasons: tuple[int, ...] = CV_SEASONS,
    off_season: bool = False,
    buffer_days: int = 10,
) -> Iterator[Fold]:
    """Leave-one-season-out. Test = in-season rows of one season with a target at horizon h and
    some recent PM2.5 (`RECENT_PM`); every model is scored on exactly these days.

    Train = in-season rows of every other development season (incl. 2022) with a target; with
    `off_season`, also off-season rows, except those within `buffer_days` of the test season
    (lags reach back 7 days and targets forward 3, so neighbours would share information).
    """
    if (df.index + pd.Timedelta(days=h) >= HOLDOUT_START).any():
        raise ValueError("holdout rows present: call drop_holdout() first")
    y = f"y_h{h}"
    has_y = df[y].notna()
    recent = df[[c for c in RECENT_PM if c in df.columns]].notna().any(axis=1)
    for s in seasons:
        is_test = (df["season"] == s) & has_y & recent
        if not is_test.any():
            continue
        lo = df.index[is_test].min() - pd.Timedelta(days=buffer_days)
        hi = df.index[is_test].max() + pd.Timedelta(days=buffer_days)
        near = (df.index >= lo) & (df.index <= hi)
        pool = df["season"].notna() | off_season
        is_train = has_y & pool & (df["season"] != s) & ~near
        yield Fold(s, df.index[is_train], df.index[is_test])


# ---------------------------------------------------------------- metrics


def mae(y, p) -> float:
    return float(np.mean(np.abs(np.asarray(y) - np.asarray(p))))


def rmse(y, p) -> float:
    return float(np.sqrt(np.mean((np.asarray(y) - np.asarray(p)) ** 2)))


def mape(y, p) -> float:
    y, p = np.asarray(y), np.asarray(p)
    return float(np.mean(np.abs(p - y) / y) * 100)


def mae_log(y, p) -> float:
    """MAE of log1p values (a scale-free error, PLAN §3 'MAPE on log scale')."""
    return float(np.mean(np.abs(np.log1p(np.asarray(y)) - np.log1p(np.asarray(p)))))


def bias(y, p) -> float:
    return float(np.mean(np.asarray(p) - np.asarray(y)))


def pinball(y, q, alpha: float) -> float:
    d = np.asarray(y) - np.asarray(q)
    return float(np.mean(np.maximum(alpha * d, (alpha - 1) * d)))


def coverage(y, lo, hi) -> float:
    y = np.asarray(y)
    return float(np.mean((y >= np.asarray(lo)) & (y <= np.asarray(hi))))


POINT_METRICS: dict[str, Callable] = {
    "mae": mae, "rmse": rmse, "mape": mape, "mae_log": mae_log, "bias": bias,
}  # fmt: skip


# ---------------------------------------------------------------- running and reporting


def n_unscored(df: pd.DataFrame, h: int, seasons: tuple[int, ...] = CV_SEASONS) -> int:
    """Test-season days with a target but no recent PM2.5 (excluded from scoring)."""
    recent = df[[c for c in RECENT_PM if c in df.columns]].notna().any(axis=1)
    return int((df["season"].isin(seasons) & df[f"y_h{h}"].notna() & ~recent).sum())


def target_day(index: pd.DatetimeIndex, h: int) -> pd.DatetimeIndex:
    return index + pd.Timedelta(days=h)


def run_loso(
    make_model: Callable[[], Model],
    df: pd.DataFrame,
    h: int,
    seasons: tuple[int, ...] = CV_SEASONS,
    off_season: bool = False,
) -> pd.DataFrame:
    """Fit a fresh model per fold. Returns one row per test day: season, h, y, yhat (+ extras)."""
    out = []
    for fold in loso_folds(df, h, seasons, off_season):
        model = make_model().fit(df.loc[fold.train], h)
        pred = model.predict(df.loc[fold.test])
        res = pd.DataFrame({"season": fold.season, "h": h, "y": df.loc[fold.test, f"y_h{h}"]})
        if isinstance(pred, pd.DataFrame):  # quantile models return columns q10, q50, q90
            res = res.join(pred.set_axis(fold.test))
            res["yhat"] = res["q50"]
        else:
            res["yhat"] = np.asarray(pred, dtype=float)
        out.append(res)
    if not out:
        raise ValueError(f"no LOSO folds with targets for h={h}")
    res = pd.concat(out)
    if res["yhat"].isna().any():
        raise ValueError(
            f"{make_model().name}: {int(res['yhat'].isna().sum())} missing predictions"
        )
    return res


def peak_mask(index: pd.DatetimeIndex, h: int) -> np.ndarray:
    """Target day in October-November (PLAN §3, Q2 success criterion)."""
    return np.isin(target_day(index, h).month, (10, 11))


def score(preds: pd.DataFrame) -> pd.DataFrame:
    """Per-season and pooled metrics. preds: output of run_loso (one model, one horizon)."""
    rows = []
    h = int(preds["h"].iloc[0])
    for scope, part in (("season", preds), ("oct_nov", preds[peak_mask(preds.index, h)])):
        groups = [(str(s), g) for s, g in part.groupby("season")] + [("pooled", part)]
        for name, g in groups:
            r = {"scope": scope, "season": name, "n": len(g)}
            r.update({k: f(g["y"], g["yhat"]) for k, f in POINT_METRICS.items()})
            rows.append(r)
    out = pd.DataFrame(rows)
    # mean over seasons and its spread (the noise floor for comparing models, PLAN 4.4)
    for scope in ("season", "oct_nov"):
        per = out[(out["scope"] == scope) & (out["season"] != "pooled")]
        out.loc[len(out)] = {"scope": scope, "season": "mean", "n": int(per["n"].sum()),
                             **{k: per[k].mean() for k in POINT_METRICS}}  # fmt: skip
        out.loc[len(out)] = {"scope": scope, "season": "sd", "n": int(per["n"].sum()),
                             **{k: per[k].std(ddof=1) for k in POINT_METRICS}}  # fmt: skip
    return out


def skill(model_mae: float, reference_mae: float) -> float:
    """1 - MAE_model / MAE_reference (PLAN §3)."""
    return 1.0 - model_mae / reference_mae


def comparison_table(all_preds: dict[str, pd.DataFrame], reference: str) -> pd.DataFrame:
    """MAE per model x season (+ pooled, mean, sd) with skill vs `reference`, for one horizon."""
    rows = []
    ref = score(all_preds[reference]).set_index(["scope", "season"])
    for name, p in all_preds.items():
        s = score(p).set_index(["scope", "season"])
        for (scope, season), r in s.iterrows():
            rows.append({"model": name, "scope": scope, "season": season, "n": r["n"],
                         "mae": r["mae"], "rmse": r["rmse"], "bias": r["bias"],
                         "skill": skill(r["mae"], ref.loc[(scope, season), "mae"])
                         if season not in ("sd",) else np.nan})  # fmt: skip
    return pd.DataFrame(rows)


def same_rows(all_preds: dict[str, pd.DataFrame]) -> None:
    """All models must be scored on exactly the same test days."""
    idx = [p.index for p in all_preds.values()]
    if any(not i.equals(idx[0]) for i in idx[1:]):
        raise ValueError("models were evaluated on different test days")


# ---------------------------------------------------------------- plots


def plot_seasons(
    all_preds: dict[str, pd.DataFrame], h: int, path: Path, title: str,
    band: tuple[str, str] | None = None,
) -> Path:  # fmt: skip
    """Observed vs predicted per test season (one panel per season), direct-labelled lines."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from aqi.eda import SERIES

    first = next(iter(all_preds.values()))
    seasons = sorted(first["season"].unique())
    fig, axes = plt.subplots(len(seasons), 1, figsize=(10, 2.6 * len(seasons)), sharey=True)
    axes = np.atleast_1d(axes)
    for ax, s in zip(axes, seasons, strict=True):
        obs = first[first["season"] == s]
        days = pd.date_range(obs.index.min(), obs.index.max())  # NaN breaks lines at data gaps
        x = target_day(days, h)
        series = [("observed", "#222222", obs["y"].reindex(days))]
        series += [(name, c, p.loc[p["season"] == s, "yhat"].reindex(days))
                   for (name, p), c in zip(all_preds.items(), SERIES, strict=False)]  # fmt: skip
        if band:
            for (_, p), c in zip(all_preds.items(), SERIES, strict=False):
                ps = p[p["season"] == s].reindex(days)
                ax.fill_between(x, ps[band[0]], ps[band[1]], color=c, alpha=0.18, lw=0)
        for name, c, v in series:
            obs_line = name == "observed"
            ax.plot(x, v, color=c, lw=1.6 if obs_line else 1.2, marker="o" if obs_line else None,
                    ms=2.5)  # fmt: skip
        _end_labels(ax, x[-1], [(n, c, v.dropna().iloc[-1]) for n, c, v in series])
        ax.axhline(SEVERE, color="#888888", lw=0.8, ls="--")
        ax.text(x[0], SEVERE, "Severe > 250", color="#666666", fontsize=7, va="bottom")
        ax.set_title(f"Season {s}", loc="left", fontsize=10)
        ax.set_ylabel("PM2.5 (µg/m³)")
        ax.spines[["top", "right"]].set_visible(False)
        ax.margins(x=0.12)
    fig.suptitle(title, x=0.01, ha="left", fontsize=12)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return path


def _end_labels(ax, x, items, min_gap: float = 0.07) -> None:
    """Direct labels at the right end of each line, pushed apart so they do not overlap."""
    lo, hi = ax.get_ylim()
    gap = (hi - lo) * min_gap
    items = sorted(items, key=lambda t: t[2])
    ys = [t[2] for t in items]
    for i in range(1, len(ys)):
        ys[i] = max(ys[i], ys[i - 1] + gap)
    for (name, c, _), y in zip(items, ys, strict=True):
        ax.text(x, y, f"  {name}", color=c, va="center", fontsize=8)


# ---------------------------------------------------------------- helpers for reports


def md_table(df: pd.DataFrame, floatfmt: str = "{:.1f}") -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in df.itertuples(index=False):  # keeps ints as ints (iterrows casts)
        cells = [floatfmt.format(v) if isinstance(v, float) and not np.isnan(v)
                 else ("–" if isinstance(v, float) else str(v)) for v in r]  # fmt: skip
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def dev_period(df: pd.DataFrame) -> tuple[date, date]:
    return df.index.min().date(), df.index.max().date()
