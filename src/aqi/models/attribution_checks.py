"""Validity checks and figures for the stubble attribution (PLAN 5.5, §10.5 step 5).

Called by `aqi.models.attribution`. The pass criteria below were written down before the first
attribution run and are not changed after seeing results.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from aqi.models import attribution as at
from aqi.models import evaluate as ev

# pre-specified (before the first run); thresholds are not tuned afterwards
CRITERIA = {
    "east_wind": "Placebo 1: mean daily share on east/south-east path-wind days (wind from "
    "67.5–157.5°) is ≤ 5% and at most half the mean on north-west days (270–360°).",
    "shuffled": "Placebo 2: with the fire features shuffled across training days (whole block, "
    "3 repeats), the pooled season share is ≤ 5% and at most 1/4 of the real one.",
    "dose": "Dose-response: Spearman ρ between same-day upwind fire load (`fire_tw24`) and the "
    "daily share is ≥ 0.3, and the top-quintile mean share exceeds the bottom-quintile mean.",
    "literature": "Literature: the mean share on the 10 worst days of each season, averaged over "
    "2018–2021, lies in 10–40% (PLAN §3 Q1, 'roughly 10–40% on peak days').",
}
EAST, NW = (67.5, 157.5), (270.0, 360.0)
SHUFFLE_REPEATS = 3

# Published / official figures (docs/references.md). verified = figure read on the source page.
LITERATURE = [
    {"source": "SAFAR daily estimate (PTI via Telangana Today, 5 Nov 2020)",
     "period": "single peak days", "figure": "44% (1 Nov 2019); 42% (5 Nov 2020)",
     "verified": "yes"},
    {"source": "CPCB RTI reply (Tribune, 30 Dec 2025)", "period": "season averages",
     "figure": "13% (2020), 13% (2021), 9% (2022), 11% (2023), 10.6% (2024), 3.5% (2025)",
     "verified": "yes (method not stated)"},
    {"source": "Heliyon 2023 (PMC10275965), model study",
     "period": "Oct–Nov 2021, max daily mean", "figure": "about 30–35%",
     "verified": "no (page blocked; search summary only)"},
    {"source": "npj Clim. Atmos. Sci. 2025, sensors + CTM", "period": "Oct–Nov, Punjab only",
     "figure": "about 14% (Delhi-NCR)", "verified": "no (page blocked; search summary only)"},
]  # fmt: skip


def _pooled_share(pred: np.ndarray, nofire: np.ndarray) -> float:
    ok = ~np.isnan(nofire)
    return float(np.clip(pred[ok] - nofire[ok], 0, None).sum() / pred[ok].sum())


def wind_sector(df: pd.DataFrame, idx: pd.DatetimeIndex) -> pd.Series:
    from aqi.eda import wind_from_deg

    wd = wind_from_deg(df.loc[idx, "path_u100"], df.loc[idx, "path_v100"])
    out = pd.Series("other", index=idx)
    out[(wd >= EAST[0]) & (wd <= EAST[1])] = "E/SE"
    out[(wd >= NW[0]) & (wd < NW[1])] = "NW"
    out[wd.isna()] = "unknown"
    return out


def east_wind_check(df: pd.DataFrame, daily: pd.DataFrame) -> dict:
    d = daily.dropna(subset=["stubble_share"])
    sec = wind_sector(df, d.index)
    g = d.groupby(sec)["stubble_share"].agg(["mean", "median", "count"])
    e, nw = g.loc["E/SE", "mean"], g.loc["NW", "mean"]
    return {"table": g.reset_index(names="sector"), "east": float(e), "nw": float(nw),
            "passed": bool(e <= 0.05 and e <= 0.5 * nw)}  # fmt: skip


def shuffled_check(df: pd.DataFrame, results: dict[int, at.FoldResult], seed: int = 11) -> dict:
    rng = np.random.default_rng(seed)
    cols = next(iter(results.values())).model.cols
    fire = [c for c in cols if at.is_fire(c)]
    real_p, real_n, shuf = [], [], []
    for rep in range(SHUFFLE_REPEATS):
        preds, nofs = [], []
        for fold in at.folds(df):
            r = results[fold.season]
            train, test = df.loc[fold.train].copy(), df.loc[fold.test]
            train[fire] = train[fire].to_numpy()[rng.permutation(len(train))]
            m = at.Nowcast(cols, seed=seed + rep, rounds=r.rounds).fit(train)
            nof = m.predict(at.counterfactual(test, r.base))
            nof[test["fire_n"].isna().to_numpy()] = np.nan
            preds.append(m.predict(test))
            nofs.append(nof)
            if rep == 0:
                real_p.append(r.daily["pm25_pred"].to_numpy())
                real_n.append(r.daily["pm25_nofire"].to_numpy())
        shuf.append(_pooled_share(np.concatenate(preds), np.concatenate(nofs)))
    real = _pooled_share(np.concatenate(real_p), np.concatenate(real_n))
    s = float(np.mean(shuf))
    return {"real": real, "shuffled": s, "repeats": shuf,
            "passed": bool(s <= 0.05 and s <= 0.25 * real)}  # fmt: skip


def dose_check(df: pd.DataFrame, daily: pd.DataFrame) -> dict:
    d = daily.dropna(subset=["stubble_share"]).copy()
    d["load"] = df.loc[d.index, "fire_tw24"]
    d = d.dropna(subset=["load"])
    rho = float(d["load"].corr(d["stubble_share"], method="spearman"))
    d["quintile"] = pd.qcut(d["load"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5])
    q = d.groupby("quintile", observed=True).agg(
        load_median=("load", "median"), share_mean=("stubble_share", "mean"),
        n=("stubble_share", "size")).reset_index()  # fmt: skip
    q["quintile"] = q["quintile"].astype(int)
    passed = rho >= 0.3 and q["share_mean"].iloc[-1] > q["share_mean"].iloc[0]
    return {"rho": rho, "table": q, "passed": bool(passed)}


def literature_check(table: pd.DataFrame) -> dict:
    dev = table[table["season"].isin([2018, 2019, 2020, 2021])]
    v = float(dev["share_worst10"].mean())
    return {"worst10_2018_21": v, "passed": bool(0.10 <= v <= 0.40)}


def zero_baseline(daily: pd.DataFrame) -> dict:
    """Sensitivity: 'no detections at all' instead of early-September background."""
    p = daily["pm25_pred"].to_numpy()
    return {"early_sep": _pooled_share(p, daily["pm25_nofire"].to_numpy()),
            "zero": _pooled_share(p, daily["nofire_zero"].to_numpy())}  # fmt: skip


GROUPS = {
    "same-day fire": lambda c: not ("lag" in c or "sum3" in c or c == "fire_n_season_to_date"),
    "previous days (lags, 3-day sum)": lambda c: "lag" in c or "sum3" in c,
    "season-to-date count": lambda c: c == "fire_n_season_to_date",
}


def posthoc_checks(df: pd.DataFrame, results: dict[int, at.FoldResult]) -> dict:
    """Added after the first run (not pre-specified, no pass/fail): which fire-feature group
    carries the share overall and on east-wind days, and the share on days whose path wind was
    east/south-east on T, T-1 and T-2 (smoke from earlier north-west days should have cleared)."""
    sec_all = wind_sector(df, df.index)
    persistent = (
        (sec_all == "E/SE")
        & (sec_all.shift(1, freq="D").reindex(df.index) == "E/SE")
        & (sec_all.shift(2, freq="D").reindex(df.index) == "E/SE")
    )
    parts = []
    for r in results.values():
        te = df.loc[r.daily.index]
        cf = at.counterfactual(te, r.base)
        p = r.daily["pm25_pred"].to_numpy()
        out = pd.DataFrame({"sector": sec_all[te.index], "persistent": persistent[te.index],
                            "all fire": r.daily["stubble_share"]}, index=te.index)  # fmt: skip
        for g, f in GROUPS.items():
            gc = [c for c in r.model.cols if at.is_fire(c) and f(c)]
            x = te.copy()
            x[gc] = cf[gc]
            out[g] = at.share(p, r.model.predict(x))
        parts.append(out[te["fire_n"].notna().to_numpy()])
    d = pd.concat(parts)
    cols = ["all fire", *GROUPS]
    tab = pd.DataFrame({"all days": d[cols].mean(), "NW days": d.loc[d["sector"] == "NW", cols]
                        .mean(), "E/SE days": d.loc[d["sector"] == "E/SE", cols].mean(),
                        "E/SE 3 days running": d.loc[d["persistent"], cols].mean()})  # fmt: skip
    return {"table": (100 * tab).reset_index(names="features set to no-fire"),
            "n_persistent": int(d["persistent"].sum())}  # fmt: skip


def run_checks(df: pd.DataFrame, daily: pd.DataFrame, results: dict) -> dict:
    from aqi.models.attribution import season_table

    return {"east_wind": east_wind_check(df, daily), "shuffled": shuffled_check(df, results),
            "dose": dose_check(df, daily), "literature": literature_check(season_table(results)),
            "zero": zero_baseline(daily), "posthoc": posthoc_checks(df, results)}  # fmt: skip


# ---------------------------------------------------------------- figures


def figures(df: pd.DataFrame, daily: pd.DataFrame, results: dict, table: pd.DataFrame) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import shap

    from aqi.eda import SERIES

    at.FIGS.mkdir(parents=True, exist_ok=True)
    # 1. seasons: predicted vs no-fire, fire part shaded
    seasons = sorted(results)
    fig, axes = plt.subplots(len(seasons), 1, figsize=(10, 2.5 * len(seasons)), sharey=True)
    for ax, s in zip(axes, seasons, strict=True):
        d = results[s].daily
        days = pd.date_range(d.index.min(), d.index.max())
        d = d.reindex(days)
        ax.fill_between(days, d["pm25_nofire"], d["pm25_pred"], color=SERIES[1], alpha=0.25,
                        lw=0)  # fmt: skip
        items = [("observed", "#222222", d["pm25_obs"]), ("model", SERIES[0], d["pm25_pred"]),
                 ("no-fire scenario", SERIES[1], d["pm25_nofire"])]  # fmt: skip
        for name, c, v in items:
            ax.plot(days, v, color=c, lw=1.5 if name == "observed" else 1.2,
                    marker="o" if name == "observed" else None, ms=2.2)  # fmt: skip
        ev._end_labels(ax, days[-1], [(n, c, v.dropna().iloc[-1]) for n, c, v in items])
        r = table[table["season"] == s].iloc[0]
        ax.set_title(f"Season {s}: fire share of season-mean PM2.5 {100 * r.share_season:.0f}% "
                     f"(90% band {100 * r.share_season_lo:.0f}–{100 * r.share_season_hi:.0f}%)",
                     loc="left", fontsize=10)  # fmt: skip
        ax.set_ylabel("PM2.5 (µg/m³)")
        ax.spines[["top", "right"]].set_visible(False)
        ax.margins(x=0.13)
    fig.suptitle("Delhi PM2.5: nowcast vs the same model with fires at early-September levels "
                 "(shaded = fire part)", x=0.01, ha="left", fontsize=12)  # fmt: skip
    fig.tight_layout()
    fig.savefig(at.FIGS / "attribution_seasons.png", dpi=130)
    plt.close(fig)

    # 2. SHAP summary (pooled out-of-fold test days, log1p scale)
    sh = pd.concat([r.shap for r in results.values()])
    x = df.loc[sh.index, sh.columns]
    plt.figure()
    shap.summary_plot(sh.to_numpy(), x, max_display=15, show=False, plot_size=(8, 6.5))
    plt.title("TreeSHAP, main nowcast (log1p PM2.5 units), all test seasons", loc="left",
              fontsize=11)  # fmt: skip
    plt.savefig(at.FIGS / "attribution_shap_summary.png", dpi=130, bbox_inches="tight")
    plt.close("all")

    # 3. SHAP dependence for two fire features, as % change of predicted PM2.5
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), sharey=True)
    for ax, f, xlabel in zip(axes, ("fire_tw24_sum3", "fire_n_season_to_date"),
                             ("Upwind fire load, last 3 days (MW, transport-weighted)",
                              "Detections since Sep 15 (count)"), strict=True):  # fmt: skip
        ax.scatter(x[f], 100 * np.expm1(sh[f]), s=9, alpha=0.4, color=SERIES[0], lw=0)
        ax.axhline(0, color="#888888", lw=0.8)
        if f == "fire_tw24_sum3":
            ax.set_xscale("symlog", linthresh=100)
        ax.set_xlabel(xlabel)
        ax.set_title(f, loc="left", fontsize=10)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("SHAP effect on PM2.5 (%)")
    fig.tight_layout()
    fig.savefig(at.FIGS / "attribution_shap_dependence.png", dpi=130)
    plt.close(fig)

    # 4. dose-response, east-wind days highlighted
    d = daily.dropna(subset=["stubble_share"]).copy()
    d["load"] = df.loc[d.index, "fire_tw24"]
    d["sector"] = wind_sector(df, d.index)
    fig, ax = plt.subplots(figsize=(8, 4.5))
    for sec, c in (("other", "#bbbbbb"), ("NW", SERIES[0]), ("E/SE", SERIES[2])):
        s = d[d["sector"] == sec]
        lab = {"other": "other wind", "NW": "north-west wind", "E/SE": "east / south-east wind"}
        ax.scatter(s["load"], 100 * s["stubble_share"], s=12, alpha=0.55, color=c, lw=0,
                   label=lab[sec])  # fmt: skip
    q = dose_check(df, daily)["table"]
    ax.plot(q["load_median"], 100 * q["share_mean"], color=SERIES[1], marker="o", lw=2,
            label="quintile mean")  # fmt: skip
    ax.set_xscale("symlog", linthresh=10)
    ax.set_xlabel("Same-day upwind fire load, fire_tw24 (MW, transport-weighted)")
    ax.set_ylabel("Daily stubble share (%)")
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_title("Daily stubble share vs same-day upwind fire load (main model)", loc="left",
                 fontsize=11)  # fmt: skip
    fig.tight_layout()
    fig.savefig(at.FIGS / "attribution_dose_response.png", dpi=130)
    plt.close(fig)


# ---------------------------------------------------------------- report


def write_report(checks: dict, t_main: pd.DataFrame, t_lags: pd.DataFrame, dhash: str, sha: str,
                 run_id: str) -> None:  # fmt: skip
    from aqi.models.ablations import _kept_takeaways

    path = at.REPORTS / "attribution_validation.md"
    keep = _kept_takeaways(path)
    ok = {True: "**pass**", False: "**fail**"}
    ours = pd.DataFrame({"season": t_main["season"],
                         "main season %": 100 * t_main["share_season"],
                         "main worst-10 %": 100 * t_main["share_worst10"],
                         "pm_lags season %": 100 * t_lags["share_season"],
                         "pm_lags worst-10 %": 100 * t_lags["share_worst10"]})  # fmt: skip

    def results_row(c: dict, k: str) -> str:
        if k == "east_wind":
            r = f"E/SE {100 * c[k]['east']:.1f}% vs NW {100 * c[k]['nw']:.1f}%"
        elif k == "shuffled":
            r = f"{100 * c[k]['shuffled']:.1f}% vs real {100 * c[k]['real']:.1f}%"
        elif k == "dose":
            r = f"ρ = {c[k]['rho']:.2f}"
        else:
            r = f"{100 * c[k]['worst10_2018_21']:.1f}%"
        return f"{r} | {ok[c[k]['passed']]}"

    names = {"east_wind": "East-wind placebo", "shuffled": "Shuffled-fire placebo",
             "dose": "Dose-response", "literature": "Literature"}  # fmt: skip
    lines = [
        "# Attribution validity checks (PLAN 5.5)",
        "",
        "Both nowcast variants (ADR-008), out-of-fold, in-season days with fire data. The criteria",
        "were written down before the first run (`attribution_checks.CRITERIA`) and not changed.",
        "The first run checked only the main model; the same checks were then also run on",
        "pm_lags.",
        "",
        "| check | criterion | main: result | main | pm_lags: result | pm_lags |",
        "|---|---|---|---|---|---|",
        *[f"| {names[k]} | {CRITERIA[k]} | {results_row(checks['main'], k)} | "
          f"{results_row(checks['pm_lags'], k)} |" for k in names],
        "",
    ]  # fmt: skip
    for v, c in checks.items():
        ewt = c["east_wind"]["table"].assign(mean=lambda t: 100 * t["mean"],
                                             median=lambda t: 100 * t["median"])  # fmt: skip
        dot = (c["dose"]["table"].assign(share_mean=lambda t: 100 * t["share_mean"])
               .rename(columns={"share_mean": "share_mean_%"}))  # fmt: skip
        lines += [
            f"## {v}",
            "",
            "East-wind placebo, daily share by path-wind sector (%):",
            "",
            ev.md_table(ewt.rename(columns={"count": "days"})),
            "",
            "Dose-response, daily share by quintile of `fire_tw24`:",
            "",
            ev.md_table(dot),
            "",
            "Shuffled repeats (pooled share, %): "
            + ", ".join(f"{100 * x:.1f}" for x in c["shuffled"]["repeats"])
            + ".",
            "",
            "Post-hoc diagnostics (added after the first run; no pass/fail). Mean daily share (%)",
            "when only one group of fire features is set to its no-fire value. Groups overlap in",
            "what they explain, so they need not add up to the total. The last column uses the",
            f"{c['posthoc']['n_persistent']} days whose path wind was east/south-east on T, T−1",
            "and T−2.",
            "",
            ev.md_table(c["posthoc"]["table"]),
            "",
            f"Sensitivity of the no-fire baseline: pooled share {100 * c['zero']['early_sep']:.1f}%"
            f" with fire features at early-September levels, {100 * c['zero']['zero']:.1f}% with"
            " zero detections.",
            "",
        ]
    lines += [
        "## Comparison with published and official figures",
        "",
        "Ours (point estimates, %):",
        "",
        ev.md_table(ours),
        "",
        "Published / official (details and links in `docs/references.md`):",
        "",
        ev.md_table(pd.DataFrame(LITERATURE)),
        "",
        "Different methods measure different things: SAFAR and the decision-support system use",
        "emission inventories and chemical-transport models; ours is a statistical association.",
        "",
        "## Takeaways",
        "",
        keep,
        "",
        f"Data hash `{dhash}`, code `{sha}`. MLflow run `{run_id}` (experiment `attribution`).",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")
