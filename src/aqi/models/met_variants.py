"""Met-free vs perfect-met variants (PLAN 4.8, §10.4).

uv run python -m aqi.models.met_variants

met-free: only data available at the 18:00 IST issue time (the honest model).
perfect-met: also the observed (reanalysis) Delhi weather of days T+1..T+h (`fut_*` columns), i.e.
a perfect weather forecast. It is an upper bound on what forecast weather could add, not a skill
the live system will have (PLAN §10.4).
"""

from __future__ import annotations

import logging
import sys

import pandas as pd

from aqi.models import evaluate as ev
from aqi.models.baselines import Persistence
from aqi.models.tune import frozen_model, frozen_off_season

log = logging.getLogger("aqi.models")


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
    rows, preds_h = [], {}
    for h in (1, 2, 3):
        preds = {
            "persistence": ev.run_loso(Persistence, df, h, off_season=off),
            "met-free": ev.run_loso(lambda h=h: frozen_model(h), df, h, off_season=off),
            "perfect-met": ev.run_loso(
                lambda h=h: frozen_model(h, perfect_met=True), df, h, off_season=off
            ),  # fmt: skip
        }
        ev.same_rows(preds)
        preds_h[h] = preds
        ref = ev.score(preds["persistence"]).set_index(["scope", "season"])
        for name, p in preds.items():
            sc = ev.score(p).set_index(["scope", "season"])
            r = {"h": h, "model": name}
            for s in ev.CV_SEASONS:
                r[str(s)] = sc.loc[("season", str(s)), "mae"]
            r["mean"] = sc.loc[("season", "mean"), "mae"]
            r["sd"] = sc.loc[("season", "sd"), "mae"]
            r["oct_nov"] = sc.loc[("oct_nov", "pooled"), "mae"]
            r["skill_%"] = 100 * ev.skill(sc.loc[("season", "pooled"), "mae"],
                                          ref.loc[("season", "pooled"), "mae"])  # fmt: skip
            r["skill_oct_nov_%"] = 100 * ev.skill(
                sc.loc[("oct_nov", "pooled"), "mae"], ref.loc[("oct_nov", "pooled"), "mae"]
            )
            rows.append(r)
            if name != "persistence":
                with mlflow.start_run(run_name=f"{name}_h{h}"):
                    mlflow.set_tags({"stage": "met_variants", "variant": name, "git_sha": sha,
                                     "data_hash": dhash})  # fmt: skip
                    mlflow.log_params({"h": h})
                    mlflow.log_metrics({"mae_mean": r["mean"], "mae_sd": r["sd"],
                                        "mae_oct_nov": r["oct_nov"]})  # fmt: skip
    tab = pd.DataFrame(rows)
    log.info("\n%s", tab.round(1).to_string(index=False))
    for h, preds in preds_h.items():
        ev.plot_seasons({k: v for k, v in preds.items()}, h,
                        PROJECT_ROOT / "reports" / "figures" / f"met_variants_h{h}.png",
                        f"Met-free vs perfect-met, h = {h} (LOSO test seasons)")  # fmt: skip
    write_report(PROJECT_ROOT / "reports" / "met_variants.md", tab, off, dhash, sha)
    get_engine().dispose()
    return 0


def write_report(path, tab: pd.DataFrame, off: bool, dhash: str, sha: str) -> None:
    lines = [
        "# Met-free vs perfect-met (PLAN 4.8, §10.4)",
        "",
        "Same LOSO test days (2018–2021), frozen per-horizon LightGBM config, "
        + ("full-year training (ADR-007)." if off else "season-only training."),
        "**met-free** uses only what is known at the 18:00 IST issue time; this is the model the",
        "project reports as its forecast. **perfect-met** also sees the observed ERA5 weather of",
        "the target days (`fut_*`), i.e. a perfect weather forecast: an upper bound, not",
        "achievable skill. The live system would sit between the two (PLAN §10.4b). MAE in µg/m³;",
        "skill vs persistence. The config was tuned on these seasons, so absolute values are",
        "slightly optimistic; the 2025 holdout is not used.",
        "",
    ]
    for h, g in tab.groupby("h"):
        lines += [f"## h = {h}", "", ev.md_table(g.drop(columns="h")), ""]
    piv = tab.pivot_table(index="h", columns="model", values="mean")
    gap = (piv["met-free"] - piv["perfect-met"]).round(1).to_dict()
    lines += [f"Gap met-free − perfect-met (mean MAE): {gap}. This is the most that better weather",
              "forecasts could add under this model.", "",
              "Figures: `reports/figures/met_variants_h{1,2,3}.png`.", "",
              f"Data hash `{dhash}`, code `{sha}`. MLflow experiment `forecast` "
              "(stage=met_variants).", ""]  # fmt: skip
    path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
