"""MLflow setup: tracking store and artifacts live in ./mlruns (gitignored), never outside."""

from __future__ import annotations

import os
import subprocess

from sqlalchemy import Connection, text

from aqi.config import PROJECT_ROOT

MLRUNS = PROJECT_ROOT / "mlruns"
os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")
os.environ.setdefault("DO_NOT_TRACK", "true")
os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")


def setup(experiment: str = "forecast"):
    import mlflow

    MLRUNS.mkdir(exist_ok=True)
    mlflow.set_tracking_uri(f"sqlite:///{(MLRUNS / 'mlflow.db').as_posix()}")
    if mlflow.get_experiment_by_name(experiment) is None:
        art = (MLRUNS / "artifacts" / experiment).as_uri()
        mlflow.create_experiment(experiment, artifact_location=art)
    mlflow.set_experiment(experiment)
    return mlflow


def git_sha() -> str:
    r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=PROJECT_ROOT,
                       capture_output=True, text=True, check=False)  # fmt: skip
    dirty = subprocess.run(["git", "status", "--porcelain", "--", "src"], cwd=PROJECT_ROOT,
                           capture_output=True, text=True, check=False).stdout.strip()  # fmt: skip
    return r.stdout.strip() + ("-dirty" if dirty else "")


def data_hash(conn: Connection) -> str:
    hs = conn.execute(text("SELECT DISTINCT build_hash FROM features.daily")).scalars().all()
    return ",".join(sorted(hs))
