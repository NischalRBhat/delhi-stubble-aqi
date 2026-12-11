"""Hyperparameter tuning (PLAN 4.4): Optuna with inner leave-one-season-out only.

uv run python -m aqi.models.tune [--trials 50]

Nested CV: for each outer test season, Optuna searches on the remaining training seasons (inner
LOSO), the chosen config is refitted on all of them and scored on the outer season. This gives an
honest estimate of "default vs tuned". Decision rule (fixed in advance): keep the tuned procedure
for a horizon only if its mean per-season MAE gain over the default exceeds the standard deviation
of those per-season gains; otherwise keep the default. The frozen config for the final model
(4.11) is then chosen once by the same search over all four development seasons.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

import numpy as np
import optuna
import pandas as pd

from aqi.config import PROJECT_ROOT
from aqi.models import evaluate as ev
from aqi.models.train import LGBMForecaster

log = logging.getLogger("aqi.models")
FROZEN = PROJECT_ROOT / "models" / "frozen_config.json"


def suggest(trial: optuna.Trial) -> dict:
    return {
        "mode": trial.suggest_categorical("mode", ["anchor", "level"]),
        "n_rounds": trial.suggest_int("n_rounds", 50, 1000, log=True),
        "params": {
            "num_leaves": trial.suggest_int("num_leaves", 4, 31, log=True),
            "min_data_in_leaf": trial.suggest_int("min_data_in_leaf", 5, 40),
            "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.1, log=True),
            "feature_fraction": trial.suggest_float("feature_fraction", 0.4, 1.0),
            "lambda_l2": trial.suggest_float("lambda_l2", 1e-3, 10.0, log=True),
        },
    }


def from_best(best: dict) -> dict:
    keys = ("num_leaves", "min_data_in_leaf", "learning_rate", "feature_fraction", "lambda_l2")
    return {"mode": best["mode"], "n_rounds": int(best["n_rounds"]),
            "params": {k: best[k] for k in keys}}  # fmt: skip


def make(cfg: dict) -> LGBMForecaster:
    return LGBMForecaster(mode=cfg["mode"], n_rounds=cfg["n_rounds"], params=cfg["params"],
                          name="lightgbm_tuned")  # fmt: skip


def search(train: pd.DataFrame, h: int, trials: int, seed: int = 0) -> tuple[dict, float]:
    """Best config by mean inner-LOSO MAE over the CV seasons present in `train`."""
    seasons = tuple(s for s in ev.CV_SEASONS if (train["season"] == s).any())
    folds = list(ev.loso_folds(train, h, seasons))

    def objective(trial: optuna.Trial) -> float:
        cfg = suggest(trial)
        errs = []
        for f in folds:
            m = make(cfg).fit(train.loc[f.train], h)
            errs.append(ev.mae(train.loc[f.test, f"y_h{h}"], m.predict(train.loc[f.test])))
        return float(np.mean(errs))

    study = optuna.create_study(direction="minimize", sampler=optuna.samplers.TPESampler(seed=seed))
    study.optimize(objective, n_trials=trials)
    return from_best(study.best_params), study.best_value


def main(argv: list[str] | None = None) -> int:
    from aqi.db import get_engine
    from aqi.models import tracking

    ap = argparse.ArgumentParser(prog="python -m aqi.models.tune")
    ap.add_argument("--trials", type=int, default=50)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s",
                        stream=sys.stdout)  # fmt: skip
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    with get_engine().connect() as conn:
        df = ev.load_dataset(conn)
        dhash = tracking.data_hash(conn)
    mlflow = tracking.setup("forecast")
    sha = tracking.git_sha()

    # keep the training setup (ADR-007) if a frozen config exists; 4.4 itself was season-only
    old = json.loads(FROZEN.read_text(encoding="utf-8")) if FROZEN.exists() else {}
    frozen, sections = {"training": old.get("training", {"off_season": False})}, []
    for h in (1, 2, 3):
        default = ev.run_loso(LGBMForecaster, df, h)
        outs, chosen = [], {}
        for fold in ev.loso_folds(df, h):
            cfg, inner = search(df.loc[fold.train], h, args.trials, seed=fold.season)
            chosen[fold.season] = {**cfg, "inner_mae": round(inner, 2)}
            m = make(cfg).fit(df.loc[fold.train], h)
            res = pd.DataFrame({"season": fold.season, "h": h, "y": df.loc[fold.test, f"y_h{h}"]})
            res["yhat"] = m.predict(df.loc[fold.test])
            outs.append(res)
            log.info("h=%d season %d: %s inner MAE %.1f", h, fold.season, cfg, inner)
        tuned = pd.concat(outs)
        ev.same_rows({"default": default, "tuned": tuned})
        sd_ = ev.score(default).set_index(["scope", "season"])
        st = ev.score(tuned).set_index(["scope", "season"])
        seasons = [str(s) for s in ev.CV_SEASONS]
        gain = np.array([sd_.loc[("season", s), "mae"] - st.loc[("season", s), "mae"]
                         for s in seasons])  # fmt: skip
        accept = bool(gain.mean() > gain.std(ddof=1))
        # frozen config for the final model: same search over all four development seasons
        final_cfg, final_inner = search(df, h, args.trials, seed=100 + h)
        frozen[f"h{h}"] = ({"use": "tuned", **final_cfg, "inner_mae": round(final_inner, 2)}
                           if accept else {"use": "default", "mode": "anchor"})  # fmt: skip
        with mlflow.start_run(run_name=f"tuning_h{h}"):
            mlflow.set_tags({"stage": "tuning", "git_sha": sha, "data_hash": dhash,
                             "decision": "tuned" if accept else "default"})  # fmt: skip
            mlflow.log_params({"h": h, "trials": args.trials})
            mlflow.log_metrics(
                {
                    "mae_default_mean": sd_.loc[("season", "mean"), "mae"],
                    "mae_tuned_mean": st.loc[("season", "mean"), "mae"],
                    "gain_mean": gain.mean(),
                    "gain_sd": gain.std(ddof=1),
                }
            )
            mlflow.log_text(json.dumps(chosen, indent=1), "chosen_per_fold.json")
        sections.append((h, sd_, st, gain, accept, chosen, frozen[f"h{h}"]))
        log.info("h=%d gain per season %s -> %s", h, gain.round(1),
                 "tuned" if accept else "default")  # fmt: skip
    FROZEN.parent.mkdir(exist_ok=True)
    FROZEN.write_text(json.dumps(frozen, indent=2) + "\n", encoding="utf-8")
    write_report(sections, PROJECT_ROOT / "reports" / "tuning.md", args.trials, dhash, sha)
    get_engine().dispose()
    return 0


def write_report(sections, path, trials: int, dhash: str, sha: str) -> None:
    lines = [
        "# Hyperparameter tuning (PLAN 4.4)",
        "",
        f"Nested CV. For each outer test season (2018–2021), Optuna (TPE, {trials} trials)",
        "searched on the other seasons only, scored by inner leave-one-season-out MAE. Search",
        "space: target mode (anchor/level), n_rounds 50–1000, num_leaves 4–31,",
        "min_data_in_leaf 5–40, learning_rate 0.01–0.1, feature_fraction 0.4–1, lambda_l2",
        "0.001–10. The default is the 4.3 model (anchor mode, early-stopped). Met-free features.",
        "MAE in µg/m³.",
        "",
        "Rule (fixed in advance): use the tuned procedure for a horizon only if the mean",
        "per-season gain exceeds the standard deviation of the per-season gains.",
        "",
    ]
    for h, sd_, st, gain, accept, chosen, frozen in sections:
        seasons = [str(s) for s in ev.CV_SEASONS]
        od, ot = sd_.loc[("oct_nov", "pooled"), "mae"], st.loc[("oct_nov", "pooled"), "mae"]
        tab = pd.DataFrame({
            "model": ["default", "tuned", "gain"],
            **{s: [sd_.loc[("season", s), "mae"], st.loc[("season", s), "mae"], g]
               for s, g in zip(seasons, gain, strict=True)},
            "mean": [sd_.loc[("season", "mean"), "mae"], st.loc[("season", "mean"), "mae"],
                     gain.mean()],
            "oct_nov": [od, ot, od - ot],
        })  # fmt: skip
        verdict = "**tuned**" if accept else "**default kept**"
        lines += [f"## h = {h}: {verdict} (gain {gain.mean():.1f} ± {gain.std(ddof=1):.1f})", "",
                  ev.md_table(tab), "", "Config chosen per outer fold:", ""]  # fmt: skip
        for s, c in chosen.items():
            p = ", ".join(f"{k}={v:.3g}" for k, v in c["params"].items())
            lines.append(f"- {s}: {c['mode']}, {c['n_rounds']} rounds, {p} "
                         f"(inner MAE {c['inner_mae']})")  # fmt: skip
        lines += ["", f"Frozen for h = {h}: `{json.dumps(frozen)}`", ""]
    lines += ["Frozen configs: `models/frozen_config.json`.", "",
              f"Data hash `{dhash}`, code `{sha}`. MLflow experiment `forecast` (stage=tuning).",
              ""]  # fmt: skip
    path.write_text("\n".join(lines), encoding="utf-8")


def frozen_model(h: int, frozen: dict | None = None, **overrides) -> LGBMForecaster:
    """The model for horizon h under the frozen config (models/frozen_config.json)."""
    frozen = frozen or json.loads(FROZEN.read_text(encoding="utf-8"))
    cfg = frozen[f"h{h}"]
    m = LGBMForecaster(mode=cfg["mode"]) if cfg["use"] == "default" else make(cfg)
    m.name = "lightgbm"
    m.off_season_weight = frozen.get("training", {}).get("off_season_weight", m.off_season_weight)
    for k, v in overrides.items():
        setattr(m, k, v)
    return m


def frozen_off_season(frozen: dict | None = None) -> bool:
    """Whether the frozen setup trains on off-season days too (ADR-007)."""
    frozen = frozen or json.loads(FROZEN.read_text(encoding="utf-8"))
    return bool(frozen.get("training", {}).get("off_season", False))


if __name__ == "__main__":
    sys.exit(main())
