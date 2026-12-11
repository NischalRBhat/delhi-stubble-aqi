"""Stubble attribution (PLAN Phase 5, §10.5, ADR-008).

uv run python -m aqi.models.attribution [--n-boot 30] [--no-db]

- 5.1 Nowcast: an h = 0 model of Delhi daily PM2.5 on day T from same-day fire, weather and
  calendar features. Main variant: no PM2.5 inputs. `pm_lags` variant: plus PM2.5 lags 1-7 and
  rolling means (no same-day PM2.5), giving a lower bound. Leave-one-season-out over 2018-2021,
  2025 and 2026 (2022 is training-only); off-season days weighted 0.3 (ADR-007).
- 5.2 SHAP: TreeSHAP of the fire feature group, converted to µg/m³ as a difference of
  predictions: expm1(f) - expm1(f - phi_fire).
- 5.3 Counterfactual: fire features set to "no burning" (early-September medians of the training
  years) and re-predicted. stubble_share = 1 - pm25_nofire / pm25_pred, clipped to [0, 1].
- 5.4 Bands: replicate fold models, each trained without one more training season (cycling)
  and with a new seed; 5th-95th percentiles. (A row-level block bootstrap was tried first and
  dropped: duplicated rows at a fixed tree count biased the shares upwards by 4-16 points.)
- 5.5 Validity checks are in `attribution_checks`.
Shares are model-based and associative ("attributable under model assumptions"), not a chemical
source apportionment (PLAN §14).
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
from dataclasses import dataclass

import lightgbm as lgb
import numpy as np
import pandas as pd

from aqi.config import PROJECT_ROOT
from aqi.models import evaluate as ev
from aqi.models.train import DEFAULT_PARAMS, MAX_ROUNDS, PATIENCE

log = logging.getLogger("aqi.models")

SEASONS = (2018, 2019, 2020, 2021, 2025, 2026)  # test folds; 2022 (Oct only) is training-only
VARIANTS = ("main", "pm_lags")
DAY_MET = ("ws10", "blh", "blh_min", "rain", "rh", "t2m", "wd10_sin", "wd10_cos")
CALENDAR = ("cal_day_of_season", "cal_weekday", "cal_month", "cal_diwali_window")
PM_LAGS = re.compile(r"pm_(lag|roll)\d+$")  # excludes the same-day pm_t0_* features
OFF_SEASON_WEIGHT = 0.3
BUFFER_DAYS = 10
REPORTS = PROJECT_ROOT / "reports"
FIGS = REPORTS / "figures"


def is_fire(c: str) -> bool:
    return c.startswith("fire_")


# ---------------------------------------------------------------- data


def load_target(conn) -> pd.Series:
    from sqlalchemy import text

    rows = conn.execute(
        text("SELECT date_ist, pm25 FROM clean.delhi_daily WHERE is_valid ORDER BY 1")
    ).all()
    idx = pd.DatetimeIndex([pd.Timestamp(r.date_ist) for r in rows], name="date_ist")
    return pd.Series([float(r.pm25) for r in rows], index=idx, name="y0")


def build_frame(df: pd.DataFrame, y0: pd.Series) -> pd.DataFrame:
    """Nowcast rows. Row T keeps issue day T's features, adds the full IST-day weather of T
    (`day_*` = row T-1's `fut_h1_*`) and the target y0 = Delhi PM2.5 of T (valid days only)."""
    out = df.copy()
    for v in DAY_MET:
        out[f"day_{v}"] = df[f"fut_h1_{v}"].shift(1, freq="D").reindex(df.index)
    out["y0"] = y0.reindex(df.index)
    return out


def columns(df: pd.DataFrame, variant: str = "main") -> list[str]:
    met = [c for c in df.columns
           if c.startswith(("met_", "path_", "day_")) and c != "met_n_hours"]  # fmt: skip
    cols = list(CALENDAR) + met + [c for c in df.columns if is_fire(c)]
    if variant == "pm_lags":
        cols += [c for c in df.columns if PM_LAGS.match(c)]
    elif variant != "main":
        raise ValueError(variant)
    return cols


def folds(df: pd.DataFrame, seasons: tuple[int, ...] = SEASONS,
          buffer_days: int = BUFFER_DAYS):  # fmt: skip
    """Leave-one-season-out on y0. Test = in-season days of one season with a valid target.
    Train = every other day with a target (off-season included), except days within
    `buffer_days` of the test season."""
    has_y = df["y0"].notna()
    for s in seasons:
        is_test = (df["season"] == s) & has_y
        if not is_test.any():
            continue
        lo = df.index[is_test].min() - pd.Timedelta(days=buffer_days)
        hi = df.index[is_test].max() + pd.Timedelta(days=buffer_days)
        near = (df.index >= lo) & (df.index <= hi)
        yield ev.Fold(s, df.index[has_y & (df["season"] != s) & ~near], df.index[is_test])


# ---------------------------------------------------------------- counterfactual


def no_fire_baseline(train: pd.DataFrame, cols: list[str]) -> pd.Series:
    """'No burning' value of each fire feature: its median over Sep 1-14 of the training years
    (PLAN §10.5). `fire_n_season_to_date` is undefined before Sep 15; `counterfactual` gives it
    the early-September daily count accumulated since Sep 15."""
    early = train[(train.index.month == 9) & (train.index.day < 15)]
    return early[[c for c in cols if is_fire(c)]].median()


def counterfactual(x: pd.DataFrame, base: pd.Series) -> pd.DataFrame:
    cf = x.copy()
    for c, v in base.items():
        if c != "fire_n_season_to_date":
            cf[c] = v
    if "fire_n_season_to_date" in base.index:
        days = (x["cal_day_of_season"] + 1).clip(lower=0)
        cf["fire_n_season_to_date"] = base["fire_n"] * days
    return cf


def share(pred, nofire) -> np.ndarray:
    return np.clip(1 - np.asarray(nofire) / np.asarray(pred), 0.0, 1.0)


# ---------------------------------------------------------------- model


@dataclass
class Nowcast:
    cols: list[str]
    seed: int = 7
    rounds: int | None = None

    def _ds(self, d: pd.DataFrame) -> lgb.Dataset:
        w = np.where(d["season"].isna(), OFF_SEASON_WEIGHT, 1.0)
        return lgb.Dataset(d[self.cols], np.log1p(d["y0"]), weight=w)

    def _params(self) -> dict:
        return {**DEFAULT_PARAMS, "seed": self.seed}

    def fit(self, train: pd.DataFrame) -> Nowcast:
        if self.rounds is None:
            self.rounds = self._inner_rounds(train)
        self.booster = lgb.train(self._params(), self._ds(train), self.rounds)
        return self

    def _inner_rounds(self, train: pd.DataFrame) -> int:
        """Early stopping on inner leave-one-season-out splits of the training seasons."""
        seasons = tuple(s for s in SEASONS if (train["season"] == s).any())
        best = []
        for f in folds(train, seasons):
            b = lgb.train(self._params(), self._ds(train.loc[f.train]), MAX_ROUNDS,
                          valid_sets=[self._ds(train.loc[f.test])],
                          callbacks=[lgb.early_stopping(PATIENCE, verbose=False)])  # fmt: skip
            best.append(b.best_iteration)
        return max(int(np.median(best)), 10)

    def predict_log(self, x: pd.DataFrame) -> np.ndarray:
        return self.booster.predict(x[self.cols])

    def predict(self, x: pd.DataFrame) -> np.ndarray:
        return np.expm1(self.predict_log(x))

    def contributions(self, x: pd.DataFrame) -> pd.DataFrame:
        """TreeSHAP values (log1p scale), one column per feature (bias column dropped)."""
        c = self.booster.predict(x[self.cols], pred_contrib=True)[:, :-1]
        return pd.DataFrame(c, columns=self.cols, index=x.index)


@dataclass
class FoldResult:
    daily: pd.DataFrame  # one row per test day
    boot_pred: np.ndarray  # (n_boot, n_test)
    boot_nofire: np.ndarray
    shap: pd.DataFrame  # TreeSHAP of the point model on the test days
    rounds: int
    base: pd.Series
    model: Nowcast | None = None


def attribute_fold(df: pd.DataFrame, fold, variant: str, n_boot: int,
                   seed: int = 7) -> FoldResult:  # fmt: skip
    train, test = df.loc[fold.train], df.loc[fold.test]
    cols = columns(df, variant)
    m = Nowcast(cols, seed=seed).fit(train)
    base = no_fire_baseline(train, cols)
    cf = counterfactual(test, base)
    pred, nof = m.predict(test), m.predict(cf)
    sh = m.contributions(test)
    phi = sh[[c for c in cols if is_fire(c)]].sum(axis=1).to_numpy()
    flog = m.predict_log(test)
    zero = counterfactual(test, base * 0.0)  # sensitivity: no detections at all
    d = pd.DataFrame({
        "season": fold.season, "variant": variant, "pm25_obs": test["y0"],
        "pm25_pred": pred, "pm25_nofire": nof, "fire_ugm3": pred - nof,
        "stubble_share": share(pred, nof), "shap_fire_ugm3": np.expm1(flog) - np.expm1(flog - phi),
        "nofire_zero": m.predict(zero),
    }, index=test.index)  # fmt: skip
    seasons = sorted(train["season"].dropna().unique())
    bp, bn = np.empty((n_boot, len(test))), np.empty((n_boot, len(test)))
    for b in range(n_boot):  # drop one more training season (off-season days stay), new seed
        keep = train["season"] != seasons[b % len(seasons)]
        mb = Nowcast(cols, seed=seed + 1 + b, rounds=m.rounds).fit(train[keep])
        bp[b], bn[b] = mb.predict(test), mb.predict(cf)
    if n_boot:
        bs = share(bp, bn)
        d["share_lo"], d["share_hi"] = np.percentile(bs, 5, axis=0), np.percentile(bs, 95, axis=0)
    else:
        d["share_lo"] = d["share_hi"] = np.nan
    outage = test["fire_n"].isna().to_numpy()  # fire features unknown: no attribution
    d.loc[outage, ["pm25_nofire", "fire_ugm3", "stubble_share", "shap_fire_ugm3",
                   "nofire_zero", "share_lo", "share_hi"]] = np.nan  # fmt: skip
    bn[:, outage] = np.nan
    return FoldResult(d, bp, bn, sh, m.rounds, base, m)


# ---------------------------------------------------------------- summaries


def peak_window(idx: pd.DatetimeIndex) -> np.ndarray:
    """Oct 15 - Nov 20 (PLAN §5 'peak')."""
    md = idx.month * 100 + idx.day
    return np.asarray((md >= 1015) & (md <= 1120))


def stats(pred: np.ndarray, nofire: np.ndarray, obs: np.ndarray,
          idx: pd.DatetimeIndex) -> dict:  # fmt: skip
    """Season numbers for one set of predictions (days without fire data are skipped).
    season/peak share: fire part of the mean predicted PM2.5 (mass-weighted);
    worst-10 share: mean daily share on the 10 highest observed days."""
    ok = ~np.isnan(nofire)
    pred, nofire, obs, idx = pred[ok], nofire[ok], obs[ok], idx[ok]
    fire = np.clip(pred - nofire, 0, None)
    pk = peak_window(idx)
    top = np.argsort(-obs)[:10]
    return {
        "share_season": fire.sum() / pred.sum(),
        "share_peak": fire[pk].sum() / pred[pk].sum() if pk.any() else np.nan,
        "share_worst10": float(share(pred[top], nofire[top]).mean()),
        "fire_ugm3_season": float(fire.mean()),
        "fire_ugm3_peak": float(fire[pk].mean()) if pk.any() else np.nan,
    }


def season_table(results: dict[int, FoldResult]) -> pd.DataFrame:
    rows = []
    for s, r in results.items():
        d = r.daily
        obs, idx = d["pm25_obs"].to_numpy(), d.index
        point = stats(d["pm25_pred"].to_numpy(), d["pm25_nofire"].to_numpy(), obs, idx)
        boot = pd.DataFrame([stats(p, n, obs, idx) for p, n in zip(r.boot_pred, r.boot_nofire,
                                                                     strict=True)])  # fmt: skip
        row = {"season": s, "n_days": int(d["stubble_share"].notna().sum()),
               "pm25_obs_mean": float(d["pm25_obs"].mean())}  # fmt: skip
        for k, v in point.items():
            row[k] = v
            if len(boot):
                row[k + "_lo"], row[k + "_hi"] = boot[k].quantile(0.05), boot[k].quantile(0.95)
        rows.append(row)
    return pd.DataFrame(rows)


def fmt_band(t: pd.DataFrame, k: str, pct: bool = True) -> pd.Series:
    f = 100.0 if pct else 1.0
    if k + "_lo" not in t:
        return (t[k] * f).map("{:.0f}".format)
    return [f"{v * f:.0f} ({lo * f:.0f}–{hi * f:.0f})"
            for v, lo, hi in zip(t[k], t[k + "_lo"], t[k + "_hi"], strict=True)]  # fmt: skip


def accuracy_table(df: pd.DataFrame, daily: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """5.1: out-of-fold MAE of both nowcasts and day-0 persistence (yesterday's PM2.5) on the
    days where all three are defined."""
    main, lags = daily["main"], daily["pm_lags"]
    pers = df.loc[main.index, "pm_lag1"]
    ok = pers.notna()
    rows = []
    for s in [*SEASONS, "all"]:
        sel = main["season"] == s if s != "all" else pd.Series(True, index=main.index)
        m = ok & sel
        if not m.any():
            continue
        y = main.loc[m, "pm25_obs"]
        rows.append({"season": str(s), "n": int(m.sum()),
                     "persistence (T-1)": ev.mae(y, pers[m]),
                     "nowcast main (no PM)": ev.mae(y, main.loc[m, "pm25_pred"]),
                     "nowcast pm_lags": ev.mae(y, lags.loc[m, "pm25_pred"]),
                     "n all": int(sel.sum()),
                     "main, all days": ev.mae(main.loc[sel, "pm25_obs"],
                                              main.loc[sel, "pm25_pred"])})  # fmt: skip
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- database


def write_db(daily: pd.DataFrame, run_id: str) -> int:
    from sqlalchemy import text

    from aqi.db import transaction

    cols = ["season", "pm25_obs", "pm25_pred", "pm25_nofire", "fire_ugm3", "stubble_share",
            "share_lo", "share_hi", "shap_fire_ugm3"]  # fmt: skip
    recs = []
    for dt, r in daily.iterrows():
        rec = {c: (None if pd.isna(r[c]) else float(r[c])) for c in cols}
        rec.update(date_ist=dt.date(), variant=r["variant"], season=int(r["season"]),
                   run_id=run_id)  # fmt: skip
        recs.append(rec)
    start = pd.Timestamp.now(tz="UTC")
    with transaction() as conn:
        conn.execute(text("""
            INSERT INTO ml.attribution_daily (date_ist, variant, season, pm25_obs, pm25_pred,
                pm25_nofire, fire_ugm3, stubble_share, share_lo, share_hi, shap_fire_ugm3, run_id)
            VALUES (:date_ist, :variant, :season, :pm25_obs, :pm25_pred, :pm25_nofire,
                :fire_ugm3, :stubble_share, :share_lo, :share_hi, :shap_fire_ugm3, :run_id)
            ON CONFLICT (date_ist, variant) DO UPDATE SET
                season = EXCLUDED.season, pm25_obs = EXCLUDED.pm25_obs,
                pm25_pred = EXCLUDED.pm25_pred, pm25_nofire = EXCLUDED.pm25_nofire,
                fire_ugm3 = EXCLUDED.fire_ugm3, stubble_share = EXCLUDED.stubble_share,
                share_lo = EXCLUDED.share_lo, share_hi = EXCLUDED.share_hi,
                shap_fire_ugm3 = EXCLUDED.shap_fire_ugm3, run_id = EXCLUDED.run_id,
                created_at = now()
        """), recs)  # fmt: skip
        conn.execute(text(
            "INSERT INTO meta.ingest_log (source, window_start, window_end, rows_in, "
            "rows_upserted, status, started_at, finished_at) VALUES ('ml:attribution_daily', "
            ":ws, :we, :n, :n, 'success', :st, now())"),
            {"ws": daily.index.min().date(), "we": daily.index.max().date(), "n": len(recs),
             "st": start.to_pydatetime()})  # fmt: skip
    return len(recs)


# ---------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    from aqi.db import get_engine
    from aqi.models import attribution_checks as chk
    from aqi.models import tracking

    ap = argparse.ArgumentParser(prog="python -m aqi.models.attribution")
    ap.add_argument("--n-boot", type=int, default=30)
    ap.add_argument("--no-db", action="store_true", help="do not write ml.attribution_daily")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s",
                        stream=sys.stdout)  # fmt: skip
    with get_engine().connect() as conn:
        # 2025-26 are used for attribution only (ADR-008); the forecast holdout is closed (4.11)
        df = build_frame(ev.load_dataset(conn, include_holdout=True), load_target(conn))
        dhash = tracking.data_hash(conn)
    sha = tracking.git_sha()
    results: dict[str, dict[int, FoldResult]] = {v: {} for v in VARIANTS}
    for fold in folds(df):
        for v in VARIANTS:
            results[v][fold.season] = attribute_fold(df, fold, v, args.n_boot)
            log.info("season %d %s: %d test days, %d rounds", fold.season, v, len(fold.test),
                     results[v][fold.season].rounds)  # fmt: skip
    daily = {v: pd.concat([r.daily for r in results[v].values()]) for v in VARIANTS}
    tables = {v: season_table(results[v]) for v in VARIANTS}
    acc = accuracy_table(df, daily)
    log.info("\n%s", acc.round(1).to_string(index=False))
    checks = {v: chk.run_checks(df, daily[v], results[v]) for v in VARIANTS}
    chk.figures(df, daily["main"], results["main"], tables["main"])

    mlflow = tracking.setup("attribution")
    with mlflow.start_run(run_name="attribution"):
        mlflow.set_tags({"stage": "attribution", "git_sha": sha, "data_hash": dhash})
        mlflow.log_params({"n_boot": args.n_boot, "replicates": "drop-one-season + seed",
                           "off_season_weight": OFF_SEASON_WEIGHT,
                           "seasons": str(SEASONS)})  # fmt: skip
        for v, t in tables.items():
            for r in t.itertuples():
                mlflow.log_metrics({f"{v}_share_season_{r.season}": r.share_season,
                                    f"{v}_share_worst10_{r.season}": r.share_worst10})  # fmt: skip
        a = acc[acc["season"] == "all"].iloc[0]
        mlflow.log_metrics({"mae_main": a["nowcast main (no PM)"],
                            "mae_pm_lags": a["nowcast pm_lags"],
                            "mae_persistence": a["persistence (T-1)"]})  # fmt: skip
        run_id = mlflow.active_run().info.run_id
        write_report(acc, tables, daily, results, dhash, sha, run_id)
        chk.write_report(checks, tables["main"], tables["pm_lags"], dhash, sha, run_id)
        for p in ("attribution.md", "attribution_validation.md"):
            mlflow.log_artifact(str(REPORTS / p))
    if not args.no_db:
        n = write_db(pd.concat(daily.values()), run_id)
        log.info("ml.attribution_daily: %d rows upserted (run %s)", n, run_id)
    get_engine().dispose()
    return 0


def write_report(acc, tables, daily, results, dhash, sha, run_id) -> None:
    from aqi.models.ablations import _kept_takeaways

    path = REPORTS / "attribution.md"
    keep = _kept_takeaways(path)
    rounds = {v: {s: r.rounds for s, r in res.items()} for v, res in results.items()}
    m = daily["main"].dropna(subset=["fire_ugm3"])
    corr = float(np.corrcoef(m["fire_ugm3"], m["shap_fire_ugm3"])[0, 1])
    sh_tab = (m.groupby("season")[["fire_ugm3", "shap_fire_ugm3"]].mean()
              .rename(columns={"fire_ugm3": "counterfactual µg/m³",
                               "shap_fire_ugm3": "SHAP µg/m³"}).reset_index())  # fmt: skip
    lines = [
        "# Stubble attribution (PLAN 5.1–5.4)",
        "",
        "Method (ADR-008, PLAN §10.5): a same-day nowcast of Delhi daily PM2.5 from fire, weather",
        "and calendar features, trained leave-one-season-out over 2018–2021, 2025 and 2026",
        "(2022 training-only; off-season days weighted 0.3). Every number below is",
        "**out-of-fold**: each season is explained by models that never saw it. The **main**",
        "model has no PM2.5 inputs; **pm_lags** adds PM2.5 lags 1–7 and rolling means (a lower",
        "bound, because yesterday's PM2.5 already carries yesterday's smoke). The counterfactual",
        "sets every fire feature to its early-September (Sep 1–14) median, i.e. background fires",
        "but no residue burning, and re-predicts. Bands: 5th–95th percentile over "
        f"{len(next(iter(results['main'].values())).boot_pred)} replicate fold models, each",
        "trained without one more training season (cycling) and with a new seed. Days with a FIRMS",
        "outage (fire features unknown) get no share.",
        "",
        "These are shares **attributable under model assumptions**: an association learned from",
        "data, not a chemical source apportionment. Checks: `attribution_validation.md`.",
        "",
        "## 5.1 Nowcast accuracy (MAE, µg/m³, out-of-fold)",
        "",
        "Same days for the first three columns (yesterday's PM2.5 known). For reference, the",
        "h = 1 forecaster's LOSO MAE is 35.1 (2018–2021, `met_variants.md`).",
        "",
        ev.md_table(acc),
        "",
        f"Tree counts (inner LOSO early stopping): main {rounds['main']}, "
        f"pm_lags {rounds['pm_lags']}.",
        "",
        "## 5.3–5.4 Stubble share by season, % (90% band)",
        "",
        "season = fire part of the season-mean predicted PM2.5 (Sep 15 – Dec 15); peak = same for",
        "Oct 15 – Nov 20; worst-10 = mean daily share on the season's 10 highest observed days;",
        "µg/m³ = mean fire contribution per day.",
        "",
    ]
    for v, t in tables.items():
        out = pd.DataFrame({
            "season": t["season"], "days": t["n_days"], "PM2.5 mean": t["pm25_obs_mean"],
            "season %": fmt_band(t, "share_season"), "peak %": fmt_band(t, "share_peak"),
            "worst-10 %": fmt_band(t, "share_worst10"),
            "µg/m³ season": fmt_band(t, "fire_ugm3_season", pct=False),
            "µg/m³ peak": fmt_band(t, "fire_ugm3_peak", pct=False)})  # fmt: skip
        lines += [f"### {v}", "", ev.md_table(out), ""]
    lines += [
        "## 5.2 SHAP vs counterfactual (main model)",
        "",
        "Fire-group TreeSHAP converted to µg/m³ as expm1(f) − expm1(f − φ_fire). SHAP measures",
        "fire against the average training day (which has some fire), the counterfactual against",
        "early-September fire levels, so SHAP is lower and can be negative on low-fire days.",
        f"Daily correlation of the two: {corr:.2f}.",
        "",
        ev.md_table(sh_tab),
        "",
        "Figures: `figures/attribution_seasons.png`, `figures/attribution_shap_summary.png`,",
        "`figures/attribution_shap_dependence.png`, `figures/attribution_dose_response.png`.",
        "",
        "## Takeaways",
        "",
        keep,
        "",
        f"Data hash `{dhash}`, code `{sha}`. MLflow run `{run_id}` (experiment `attribution`).",
        "Daily values: `ml.attribution_daily`.",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
