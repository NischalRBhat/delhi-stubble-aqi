"""Ablations and hypothesis tests (PLAN 4.5, §10.6, reports/hypotheses.md).

uv run python -m aqi.models.ablations

Every variant uses the frozen per-horizon LightGBM config (models/frozen_config.json) and the same
LOSO test days. The config was chosen on these seasons, so absolute numbers are slightly optimistic;
the comparisons between variants are what matter here. The 2025 holdout is not used.
"""

from __future__ import annotations

import logging
import re
import sys
from dataclasses import replace

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from aqi.models import evaluate as ev
from aqi.models.tune import frozen_model

log = logging.getLogger("aqi.models")

TRANSPORT = re.compile(r"fire_(tw\d+|n_upwind|tw24_sum3|tw24_lag\d|tw24_per_vent)")
BLH = re.compile(r"met_(blh_\w+|vent)|fire_tw24_per_vent")


def is_fire(c: str) -> bool:
    return c.startswith("fire_")


def variant_columns(cols: list[str]) -> dict[str, list[str]]:
    fire = [c for c in cols if is_fire(c)]
    transport = [c for c in fire if TRANSPORT.fullmatch(c)]
    raw = [c for c in fire if c not in transport]
    rest = [c for c in cols if not is_fire(c)]
    return {
        "full": cols,
        "no_fire": rest,
        "raw_fire_only": rest + raw,
        "transport_only": rest + transport,
        "no_blh": [c for c in cols if not BLH.fullmatch(c)],
    }


def fire_lag_group(c: str) -> str | None:
    """H2 grouping of fire columns by how far back their fire window reaches."""
    if not is_fire(c):
        return None
    if c == "fire_n_season_to_date":
        return "season_to_date"
    if c == "fire_tw24_sum3":
        return "lag0-2 (sum)"
    m = re.search(r"_lag(\d)$", c)
    return f"lag{m.group(1)}" if m else "lag0"


def run_variant(df: pd.DataFrame, h: int, cols: list[str] | None, off_season: bool = False):
    return ev.run_loso(lambda: frozen_model(h, cols=list(cols) if cols else None), df, h,
                       off_season=off_season)  # fmt: skip


def modis_frame(conn, df: pd.DataFrame) -> pd.DataFrame:
    """df with every fire column rebuilt from MODIS (same rules), development range only."""
    from aqi.features.build import build_features, load_inputs
    from aqi.features.config import CFG

    cfg = replace(CFG, fire_family="MODIS")
    start, end = df.index.min().date(), df.index.max().date()
    inp = load_inputs(conn, start, end, cfg)
    feats = build_features(inp, start, end, cfg)
    fire = [c for c in df.columns if is_fire(c)]
    out = df.copy()
    out[fire] = feats.reindex(df.index)[fire]
    return out


def permutation_groups(df: pd.DataFrame, h: int, groups: dict[str, list[str]], repeats: int = 10):
    """Mean MAE increase on the outer test folds when a column group is permuted jointly."""
    rng = np.random.default_rng(0)
    rows = []
    for fold in ev.loso_folds(df, h):
        m = frozen_model(h).fit(df.loc[fold.train], h)
        test = df.loc[fold.test]
        y = test[f"y_h{h}"]
        base = ev.mae(y, m.predict(test))
        for g, cols in groups.items():
            inc = []
            for _ in range(repeats):
                perm = test.copy()
                order = rng.permutation(len(test))
                perm[cols] = test[cols].to_numpy()[order]
                inc.append(ev.mae(y, m.predict(perm)) - base)
            rows.append({"season": fold.season, "group": g, "mae_increase": float(np.mean(inc))})
    return pd.DataFrame(rows)


def grouped_shap(df: pd.DataFrame, h: int) -> pd.DataFrame:
    """Mean |TreeSHAP| (log scale) of the met and fire groups on test days, by fire-load tercile."""
    rows = []
    for fold in ev.loso_folds(df, h):
        m = frozen_model(h).fit(df.loc[fold.train], h)
        test = df.loc[fold.test]
        contrib = m.booster.predict(test[m.cols], pred_contrib=True)[:, :-1]  # drop bias column
        c = pd.DataFrame(contrib, columns=m.cols, index=test.index)
        met = [x for x in m.cols if x.startswith(("met_", "path_"))]
        fire = [x for x in m.cols if is_fire(x)]
        rows.append(pd.DataFrame({"met": c[met].sum(axis=1).abs(),
                                  "fire": c[fire].sum(axis=1).abs(),
                                  "fire_load": test["fire_tw24"]}))  # fmt: skip
    out = pd.concat(rows)
    known = out["fire_load"].notna()
    out.loc[known, "tercile"] = pd.qcut(out.loc[known, "fire_load"].rank(method="first"), 3,
                                        labels=["low", "mid", "high"]).astype(str)  # fmt: skip
    return out


def diwali_effect(df: pd.DataFrame, n_boot: int = 2000, block: int = 7) -> dict:
    """H5: Ridge on log PM2.5 of day T+1 with a Diwali-window dummy for T+1, controlling for fire
    (up to T) and weather (observed, including T+1), day of season and season. Moving-block
    bootstrap over days (block 7) for the 90% CI. An explanatory model, not a forecaster."""
    d = df[df["season"].isin(ev.CV_SEASONS) & df["y_h1"].notna()].copy()
    d["diwali_t1"] = df["cal_diwali_window"].shift(-1).reindex(d.index)
    controls = ["fire_frp_src", "fire_tw24", "fire_tw24_lag1", "fire_tw24_sum3",
                "met_blh_night_min", "met_vent", "met_ws10", "met_rh", "met_t2m", "met_rain24",
                "fut_h1_ws10", "fut_h1_blh_min", "fut_h1_rain", "fut_h1_rh", "fut_h1_t2m",
                "cal_day_of_season"]  # fmt: skip
    d = d.dropna(subset=[*controls, "diwali_t1"])
    d["cal_day_of_season_sq"] = d["cal_day_of_season"] ** 2
    controls.append("cal_day_of_season_sq")
    seasons = pd.get_dummies(d["season"].astype(int), prefix="s", drop_first=True, dtype=float)
    y = np.log1p(d["y_h1"]).to_numpy()

    def coef(idx: np.ndarray) -> float:
        xs = StandardScaler().fit_transform(d[controls].to_numpy()[idx])
        x = np.column_stack([d["diwali_t1"].to_numpy()[idx], xs, seasons.to_numpy()[idx]])
        return float(Ridge(alpha=1.0).fit(x, y[idx]).coef_[0])

    n = len(d)
    point = coef(np.arange(n))
    rng = np.random.default_rng(0)
    starts_max = n - block
    boots = []
    for _ in range(n_boot):
        starts = rng.integers(0, starts_max + 1, size=int(np.ceil(n / block)))
        idx = np.concatenate([np.arange(s, s + block) for s in starts])[:n]
        if d["diwali_t1"].to_numpy()[idx].sum() == 0:
            continue
        boots.append(coef(idx))
    lo, hi = np.percentile(boots, [5, 95])
    return {"n_days": n, "n_diwali_days": int(d["diwali_t1"].sum()), "coef": point,
            "pct": 100 * np.expm1(point), "pct_lo": 100 * np.expm1(lo),
            "pct_hi": 100 * np.expm1(hi), "n_boot": len(boots)}  # fmt: skip


def per_season_mae(p: pd.DataFrame) -> pd.Series:
    return p.groupby("season").apply(lambda g: ev.mae(g["y"], g["yhat"]))


def main() -> int:
    from aqi.config import PROJECT_ROOT
    from aqi.db import get_engine
    from aqi.models import tracking

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s",
                        stream=sys.stdout)  # fmt: skip
    with get_engine().connect() as conn:
        df = ev.load_dataset(conn)
        dhash = tracking.data_hash(conn)
        log.info("building MODIS fire features for %s..%s", *ev.dev_period(df))
        dfm = modis_frame(conn, df)
    mlflow = tracking.setup("forecast")
    sha = tracking.git_sha()
    cols = ev.feature_columns(df)
    variants = variant_columns(cols)

    per_season, summary = {}, []
    for h in (1, 2, 3):
        runs = {name: run_variant(df, h, c) for name, c in variants.items()}
        runs["full_year_training"] = run_variant(df, h, None, off_season=True)
        runs["modis_fire"] = run_variant(dfm, h, None)
        ev.same_rows(runs)
        for name, p in runs.items():
            ps = per_season_mae(p)
            per_season[(h, name)] = ps
            summary.append({"h": h, "variant": name, **{str(s): v for s, v in ps.items()},
                            "mean": ps.mean(), "sd": ps.std(ddof=1)})  # fmt: skip
            with mlflow.start_run(run_name=f"ablation_{name}_h{h}"):
                mlflow.set_tags({"stage": "ablation", "variant": name, "git_sha": sha,
                                 "data_hash": dhash})  # fmt: skip
                mlflow.log_params({"h": h})
                mlflow.log_metrics({"mae_mean": ps.mean(), "mae_sd": ps.std(ddof=1)})
        log.info("h=%d done", h)
    summ = pd.DataFrame(summary)
    full = summ[summ["variant"] == "full"].set_index("h")["mean"]
    summ["delta_vs_full"] = summ["mean"] - summ["h"].map(full)

    # H1: transport-only beats raw-only in >= 3 of 4 folds (h = 1)
    d1 = per_season[(1, "raw_fire_only")] - per_season[(1, "transport_only")]
    h1 = {"gain_per_season": d1.round(2).to_dict(), "wins": int((d1 > 0).sum()),
          "supported": bool((d1 > 0).sum() >= 3)}  # fmt: skip
    # H4: fire gain at h=1 > gain at h=3, and > 0 in >= 3 of 4 folds at h=1
    g = {h: per_season[(h, "no_fire")] - per_season[(h, "full")] for h in (1, 2, 3)}
    h4 = {
        "gain_mean": {h: round(float(v.mean()), 2) for h, v in g.items()},
        "gain_per_season_h1": g[1].round(2).to_dict(),
        "wins_h1": int((g[1] > 0).sum()),
    }
    h4["supported"] = bool(g[1].mean() > g[3].mean() and h4["wins_h1"] >= 3)
    # H2: permutation importance of fire lag groups (h = 1)
    groups: dict[str, list[str]] = {}
    for c in cols:
        k = fire_lag_group(c)
        if k:
            groups.setdefault(k, []).append(c)
    perm = permutation_groups(df, 1, groups)
    pm = perm.groupby("group")["mae_increase"].mean().sort_values(ascending=False)
    pos = pm.clip(lower=0)
    early = pos[[k for k in pos.index if k in ("lag0", "lag1", "lag2", "lag0-2 (sum)")]].sum()
    h2 = {"share_lag0_2": float(early / pos.sum()) if pos.sum() > 0 else float("nan")}
    h2["supported"] = bool(h2["share_lag0_2"] > 0.75)
    # H3: grouped SHAP met vs fire, overall and by fire-load tercile (h = 1)
    sh = grouped_shap(df, 1)
    h3_tab = sh.groupby("tercile")[["met", "fire"]].mean().reindex(["low", "mid", "high"])
    h3_all = sh[["met", "fire"]].mean()
    h3 = {
        "overall_met_gt_fire": bool(h3_all["met"] > h3_all["fire"]),
        "high_tercile_fire_gt_met": bool(h3_tab.loc["high", "fire"] > h3_tab.loc["high", "met"]),
    }
    h3["supported"] = h3["overall_met_gt_fire"] and h3["high_tercile_fire_gt_met"]
    # H5: Diwali effect
    h5 = diwali_effect(df)
    h5["supported"] = bool(h5["pct_lo"] > 0 or h5["pct_hi"] < 0)

    write_report(PROJECT_ROOT / "reports" / "ablations.md", summ, h1, h2, pm, h3, h3_tab, h3_all,
                 h4, h5, dhash, sha)  # fmt: skip
    log.info("H1 %s | H2 %s | H3 %s | H4 %s | H5 %s", h1, h2, h3, h4, h5)
    get_engine().dispose()
    return 0


def _kept_takeaways(path) -> str:
    """Hand-written takeaways survive regeneration (written after reading the results)."""
    if path.exists():
        text = path.read_text(encoding="utf-8")
        m = re.search(r"## Takeaways\n\n(.*?)\n\nData hash", text, re.DOTALL)
        if m:
            return m.group(1)
    return "(to be written after reading the results)"


def write_report(path, summ, h1, h2, pm, h3, h3_tab, h3_all, h4, h5, dhash, sha) -> None:
    yes = {True: "**supported**", False: "**not supported**"}
    lines = [
        "# Ablations and hypothesis tests (PLAN 4.5)",
        "",
        "LOSO over 2018–2021 with the frozen per-horizon LightGBM config",
        "(`models/frozen_config.json`) and the same test days for every variant. The config was",
        "tuned on these seasons, so the absolute MAEs are slightly optimistic; the differences",
        "between variants are the point.",
        "Met-free features (no `fut_*`). MAE in µg/m³; Δ = variant − full (negative = better).",
        "",
        "Variants: **no_fire** drops every `fire_*` column; **raw_fire_only** keeps counts/FRP",
        "(by state, ring, lags) and drops the transport-weighted load; **transport_only** keeps",
        "only the transport-weighted load (`fire_tw*`, `fire_n_upwind` and its lags); **no_blh**",
        "drops boundary-layer height and ventilation; **full_year_training** adds off-season",
        "days to training (weight 0.3, test days unchanged); **modis_fire** rebuilds every fire",
        "feature from MODIS instead of VIIRS NOAA-20.",
        "",
        "## MAE by variant",
        "",
    ]
    for h, g in summ.groupby("h"):
        lines += [f"### h = {h}", "", ev.md_table(g.drop(columns="h")), ""]
    lines += [
        "## Hypotheses (reports/hypotheses.md)",
        "",
        f"- **H1** transport-weighted beats raw fire features (h = 1, ≥ 3 of 4 folds): "
        f"{yes[h1['supported']]}. Gain raw − transport per season: {h1['gain_per_season']} "
        f"({h1['wins']}/4 wins).",
        f"- **H2** lags 0–2 carry > 75% of fire importance (h = 1, grouped permutation on the test "
        f"folds): {yes[h2['supported']]}. Share = {h2['share_lag0_2']:.2f}. MAE increase per "
        f"group: {pm.round(2).to_dict()}.",
        f"- **H3** meteorology > fire overall, fire > meteorology on high-fire days (grouped "
        f"TreeSHAP, |log-scale contribution|, h = 1): {yes[h3['supported']]}. Overall met "
        f"{h3_all['met']:.3f} vs fire {h3_all['fire']:.3f}; by fire-load tercile:",
        "",
        ev.md_table(h3_tab.reset_index(), "{:.3f}"),
        "",
        f"- **H4** fire features help more at h = 1 than h = 3, and help at h = 1 in ≥ 3 of 4 "
        f"folds: {yes[h4['supported']]}. Mean gain (no_fire − full) by horizon: "
        f"{h4['gain_mean']}; h = 1 per season: {h4['gain_per_season_h1']}.",
        f"- **H5** post-Diwali effect after controlling for fire and weather (Ridge, 90% "
        f"moving-block bootstrap CI): {yes[h5['supported']]}. Effect on next-day PM2.5 "
        f"{h5['pct']:+.0f}% (90% CI {h5['pct_lo']:+.0f}% to {h5['pct_hi']:+.0f}%), "
        f"{h5['n_diwali_days']} Diwali-window days of {h5['n_days']}.",
        "",
        "## Takeaways",
        "",
        _kept_takeaways(path),
        "",
        f"Data hash `{dhash}`, code `{sha}`. MLflow experiment `forecast` (stage=ablation).",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
