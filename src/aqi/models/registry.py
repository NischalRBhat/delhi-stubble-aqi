"""Model registry (PLAN 4.12): register the final models from 4.11 in ml.model_registry.

uv run python -m aqi.models.registry

Idempotent: upsert on (run_id, horizon, model_name). Activating a model deactivates any other
active model of the same horizon in the same transaction.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime

from sqlalchemy import text

from aqi.models.final import FINAL_DIR, RESULTS

log = logging.getLogger("aqi.models")
MODEL_NAME = "lightgbm_conformal"


def cv_mae(mlflow, h: int) -> float | None:
    """LOSO mean MAE of the frozen met-free model (stage met_variants, 4.8), latest run."""
    runs = mlflow.search_runs(
        experiment_names=["forecast"],
        filter_string=(
            f"tags.stage = 'met_variants' AND tags.variant = 'met-free' AND params.h = '{h}'"
        ),  # fmt: skip
        order_by=["start_time DESC"],
        max_results=1,
    )
    return float(runs["metrics.mae_mean"].iloc[0]) if len(runs) else None


def holdout_mae(h: int) -> float | None:
    """LightGBM MAE on the 2025 holdout, read from reports/results.md."""
    md = RESULTS.read_text(encoding="utf-8")
    sec = md.split("## 2025 season (holdout)")[1].split("## 2026")[0]
    block = sec.split(f"### h = {h}")[1]
    m = re.search(r"\| lightgbm \| \d+ \| ([\d.]+) \|", block)
    return float(m.group(1)) if m else None


def main() -> int:
    from aqi.db import transaction
    from aqi.models import tracking

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s",
                        stream=sys.stdout)  # fmt: skip
    mlflow = tracking.setup("forecast")
    run_id = (FINAL_DIR / "run_id.txt").read_text(encoding="utf-8").strip()
    trained = datetime.fromtimestamp(mlflow.get_run(run_id).info.start_time / 1000, tz=UTC)
    with transaction() as conn:
        for h in (1, 2, 3):
            meta = json.loads((FINAL_DIR / f"lightgbm_h{h}.json").read_text(encoding="utf-8"))
            row = {
                "run_id": run_id, "h": h, "name": MODEL_NAME, "trained_at": trained,
                "cv_mae": cv_mae(mlflow, h), "holdout_mae": holdout_mae(h),
                "path": f"models/final/lightgbm_h{h}.txt", "data_hash": meta["data_hash"],
                "git_sha": meta["git_sha"],
                "notes": ("Frozen config, full-year training (ADR-007), met-free. 2025 holdout "
                          "skill vs persistence is low (reports/results.md); fire regime shift."),
            }  # fmt: skip
            conn.execute(
                text(
                    "UPDATE ml.model_registry SET is_active = false "
                    "WHERE horizon = :h AND is_active AND run_id <> :run_id"
                ),
                row,
            )
            conn.execute(text("""
                INSERT INTO ml.model_registry (run_id, horizon, quantile, model_name, trained_at,
                    cv_mae, holdout_mae, path, data_hash, git_sha, is_active, notes)
                VALUES (:run_id, :h, NULL, :name, :trained_at, :cv_mae, :holdout_mae, :path,
                    :data_hash, :git_sha, true, :notes)
                ON CONFLICT (run_id, horizon, model_name) DO UPDATE SET
                    cv_mae = EXCLUDED.cv_mae, holdout_mae = EXCLUDED.holdout_mae,
                    path = EXCLUDED.path, is_active = true, notes = EXCLUDED.notes
            """), row)  # fmt: skip
            log.info(
                "registered h=%d run %s cv_mae=%.1f holdout_mae=%.1f",
                h,
                run_id,
                row["cv_mae"] or float("nan"),
                row["holdout_mae"] or float("nan"),
            )
        conn.execute(text(
            "INSERT INTO meta.ingest_log (source, window_start, window_end, rows_in, "
            "rows_upserted, status, started_at, finished_at) VALUES ('ml:model_registry', "
            "CURRENT_DATE, CURRENT_DATE, 3, 3, 'success', now(), now())"))  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
