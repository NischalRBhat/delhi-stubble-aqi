"""Build features.daily and the parquet snapshot.

uv run python -m aqi.features [--start 2018-04-01] [--end 2026-11-27]
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import Connection

from aqi.config import PROJECT_ROOT
from aqi.db import get_engine
from aqi.features.build import (
    SNAPSHOT_DIR,
    TARGETS,
    add_targets,
    build_features,
    load_inputs,
    load_target,
    table_hash,
)
from aqi.ingest.base import run_window, upsert

log = logging.getLogger("aqi.features")


def _json_row(row: pd.Series) -> dict:
    """A dict for the jsonb column (the driver serialises it once; NaN -> null)."""
    return {k: (None if pd.isna(v) else (bool(v) if isinstance(v, np.bool_) else float(v)))
            for k, v in sorted(row.items())}  # fmt: skip


def build(conn: Connection, start: date, end: date) -> tuple[int, int]:
    inp = load_inputs(conn, start, end)
    df = add_targets(build_features(inp, start, end), load_target(conn))
    h = table_hash(df)
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    path = SNAPSHOT_DIR / f"features_{h}.parquet"
    df.to_parquet(path)
    feats = df.drop(columns=TARGETS)
    rows = pd.DataFrame(
        {
            "date_ist": df.index.date,
            "build_hash": h,
            "features": [_json_row(r) for _, r in feats.iterrows()],
            **{t: df[t].to_numpy() for t in TARGETS},
        }
    )
    n = upsert(conn, "features.daily", rows, ["date_ist"])
    log.info(
        "features: %d days x %d features, hash %s -> %s; targets present: %s",
        len(df),
        feats.shape[1],
        h,
        path.relative_to(PROJECT_ROOT),
        {t: int(df[t].notna().sum()) for t in TARGETS},
    )
    return len(df), n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m aqi.features")
    ap.add_argument("--start", type=date.fromisoformat, default=date(2018, 4, 1))
    ap.add_argument("--end", type=date.fromisoformat, default=date(2026, 11, 27))
    args = ap.parse_args(argv)
    (PROJECT_ROOT / "logs").mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(PROJECT_ROOT / "logs" / "features.log", encoding="utf-8"),
        ],
    )
    r = run_window("features:daily", args.start, args.end, build, force=True)
    get_engine().dispose()
    if r.error:
        log.error("features failed: %s", r.error[:800])
    return 1 if r.status == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())
