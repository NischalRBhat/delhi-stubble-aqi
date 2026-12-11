"""Final holdout evaluation (PLAN 4.11). Run once.

uv run python -m aqi.models.final

Retrains every model with the frozen configuration (models/frozen_config.json, ADR-007) on all
development data (issue days before 2025, targets 2018-2022) and scores it once on the locked
2025 season, plus the 2026 season as an extra test. Nothing is tuned afterwards. The script
refuses to run if reports/results.md exists, so the holdout cannot be "re-tried".
Saves the final boosters + calibration under models/final/ for registration (4.12).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

import numpy as np
import pandas as pd

from aqi.config import PROJECT_ROOT
from aqi.models import evaluate as ev
from aqi.models.baselines import Climatology, Persistence, RidgeModel
from aqi.models.tune import FROZEN
from aqi.models.uncertainty import ConformalModel

log = logging.getLogger("aqi.models")
TEST_SEASONS = {2025: "holdout", 2026: "extra test"}
RESULTS = PROJECT_ROOT / "reports" / "results.md"
FINAL_DIR = PROJECT_ROOT / "models" / "final"


def test_rows(full: pd.DataFrame, season: int, h: int) -> pd.DatetimeIndex:
    """Same scoring rule as LOSO: in-season, target present, some recent PM2.5."""
    recent = full[list(ev.RECENT_PM)].notna().any(axis=1)
    m = (full["season"] == season) & full[f"y_h{h}"].notna() & recent
    return full.index[m]


def scores(y: pd.Series, p: pd.DataFrame, h: int) -> dict:
    on = ev.peak_mask(y.index, h)
    out = {"n": len(y), "mae": ev.mae(y, p["yhat"]), "rmse": ev.rmse(y, p["yhat"]),
           "bias": ev.bias(y, p["yhat"]), "n_oct_nov": int(on.sum()),
           "mae_oct_nov": ev.mae(y[on], p["yhat"][on]) if on.any() else np.nan}  # fmt: skip
    if "q10" in p:
        out["coverage_%"] = 100 * ev.coverage(y, p["q10"], p["q90"])
        obs = y > ev.SEVERE
        tp = int((p["alert"] & obs).sum())
        out.update({"severe_days": int(obs.sum()), "alerts": int(p["alert"].sum()), "hits": tp,
                    "precision": tp / p["alert"].sum() if p["alert"].sum() else np.nan,
                    "recall": tp / obs.sum() if obs.sum() else np.nan})  # fmt: skip
    return out


def main(argv: list[str] | None = None) -> int:
    from aqi.db import get_engine
    from aqi.models import tracking

    ap = argparse.ArgumentParser(prog="python -m aqi.models.final")
    ap.parse_args(argv)
    if RESULTS.exists():
        print(f"{RESULTS.relative_to(PROJECT_ROOT)} exists: the holdout has been evaluated. "
              "Not running again (PLAN 4.11).")  # fmt: skip
        return 1
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s",
                        stream=sys.stdout)  # fmt: skip
    with get_engine().connect() as conn:
        full = ev.load_dataset(conn, include_holdout=True)  # 4.11 is the only caller allowed
        dhash = tracking.data_hash(conn)
    dev = ev.drop_holdout(full)
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    off = frozen["training"]["off_season"]
    mlflow = tracking.setup("forecast")
    sha = tracking.git_sha()
    FINAL_DIR.mkdir(parents=True, exist_ok=True)

    rows, preds_all = [], {}
    for h in (1, 2, 3):
        train = dev[dev[f"y_h{h}"].notna() & (dev["season"].notna() | off)]
        models = {"persistence": Persistence(), "climatology": Climatology(),
                  "ridge": RidgeModel(), "lightgbm": ConformalModel()}  # fmt: skip
        for m in models.values():
            m.fit(train, h)
        lgbm = models["lightgbm"]
        lgbm.model.booster.save_model(str(FINAL_DIR / f"lightgbm_h{h}.txt"))
        meta = {"h": h, "mode": lgbm.model.mode, "rounds": lgbm.model.rounds_,
                "features": lgbm.model.cols, "resid_q10": float(lgbm.q[0]),
                "resid_q90": float(lgbm.q[1]), "severe_threshold": float(lgbm.threshold),
                "calibration_residuals": [round(float(r), 6) for r in lgbm.resid],
                "n_train": len(train), "train_end": str(train.index.max().date()),
                "data_hash": dhash, "git_sha": sha, "frozen_config": frozen[f"h{h}"],
                "training": frozen["training"]}  # fmt: skip
        (FINAL_DIR / f"lightgbm_h{h}.json").write_text(json.dumps(meta, indent=1),
                                                        encoding="utf-8")  # fmt: skip
        for season, label in TEST_SEASONS.items():
            idx = test_rows(full, season, h)
            if not len(idx):
                continue
            test, y = full.loc[idx], full.loc[idx, f"y_h{h}"]
            for name, m in models.items():
                p = m.predict(test)
                p = p if isinstance(p, pd.DataFrame) else pd.DataFrame({"yhat": p}, index=idx)
                if "q50" in p:
                    p["yhat"] = p["q50"]
                rows.append({"h": h, "season": season, "set": label, "model": name,
                             **scores(y, p, h)})  # fmt: skip
                preds_all[(h, season, name)] = p.assign(y=y, season=season, h=h)
        log.info("h=%d trained on %d rows", h, len(train))
    res = pd.DataFrame(rows)
    pers = res[res["model"] == "persistence"].set_index(["h", "season"])
    res["skill_%"] = [100 * ev.skill(r.mae, pers.loc[(r.h, r.season), "mae"])
                      for r in res.itertuples()]  # fmt: skip
    res["skill_oct_nov_%"] = [100 * ev.skill(r.mae_oct_nov, pers.loc[(r.h, r.season),
                                                                     "mae_oct_nov"])
                              for r in res.itertuples()]  # fmt: skip
    log.info("\n%s", res.round(2).to_string(index=False))

    with mlflow.start_run(run_name="final_holdout"):
        mlflow.set_tags({"stage": "final", "git_sha": sha, "data_hash": dhash,
                         "training": "full-year (ADR-007)" if off else "season"})  # fmt: skip
        lg = res[res["model"] == "lightgbm"]
        for _, r in lg.iterrows():
            k = f"h{r['h']}_{r['season']}"
            mlflow.log_metrics({f"mae_{k}": r["mae"], f"skill_{k}": r["skill_%"],
                                f"coverage_{k}": r["coverage_%"]})  # fmt: skip
        mlflow.log_artifacts(str(FINAL_DIR), "final_models")
        run_id = mlflow.active_run().info.run_id
    (FINAL_DIR / "run_id.txt").write_text(run_id + "\n", encoding="utf-8")
    for h in (1, 2, 3):
        for season in TEST_SEASONS:
            sel = {n: preds_all[(h, season, n)] for n in ("persistence", "ridge", "lightgbm")
                   if (h, season, n) in preds_all}  # fmt: skip
            if sel:
                ev.plot_seasons(sel, h, PROJECT_ROOT / "reports" / "figures" /
                                f"final_{season}_h{h}.png",
                                f"Final models on the {season} season "
                                f"({TEST_SEASONS[season]}), h = {h}",
                                band=None)  # fmt: skip
    write_results(res, off, dhash, sha, run_id)
    get_engine().dispose()
    return 0


def write_results(res: pd.DataFrame, off: bool, dhash: str, sha: str, run_id: str) -> None:
    lines = [
        "# Results: final holdout evaluation (PLAN 4.11)",
        "",
        "Evaluated **once**. The models were retrained with the frozen configuration",
        "(`models/frozen_config.json`; "
        + ("full-year training, ADR-007" if off else "season-only training")
        + ") on all development",
        "data (issue days before 2025; targets 2018–Oct 2022, ADR-004) and scored on the locked",
        "2025 season (Sep 15 – Dec 15) and on the 2026 season as an extra test (data to Nov 30).",
        "No tuning or model change was made after seeing these numbers. Met-free features only.",
        "Units µg/m³. Skill = 1 − MAE / MAE(persistence) on the same days. Interval = split-",
        "conformal 80% (p10–p90); severe = PM2.5 > 250 alerts with the threshold fixed on the",
        "training seasons.",
        "",
    ]
    cols = ["model", "n", "mae", "rmse", "bias", "skill_%", "mae_oct_nov", "skill_oct_nov_%"]
    extra = ["coverage_%", "severe_days", "alerts", "hits", "precision", "recall"]
    for (season, label), g in res.groupby(["season", "set"], sort=True):
        lines += [f"## {season} season ({label})", ""]
        for h, gh in g.groupby("h"):
            lines += [f"### h = {h}", "", ev.md_table(gh[cols]), ""]
            lg = gh[gh["model"] == "lightgbm"][extra]
            lines += ["LightGBM interval and severe alerts:", "",
                      ev.md_table(lg, "{:.2f}"), ""]  # fmt: skip
    lines += [
        "Figures: `reports/figures/final_{2025,2026}_h{1,2,3}.png`.",
        "",
        f"Data hash `{dhash}`, code `{sha}`, MLflow run `{run_id}` (experiment",
        "`forecast`, stage=final). Model files: `models/final/` (not committed).",
        "",
    ]
    RESULTS.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
