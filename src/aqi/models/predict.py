"""Write forecasts of the active models to ml.predictions (ADR-009).

uv run python -m aqi.models.predict [--start 2025-01-01] [--end YYYY-MM-DD]

Loads each active model of ml.model_registry from its saved files (booster + JSON with
features, mode and split-conformal calibration) and predicts every issue day in the window
that has some recent PM2.5 (the scoring rule of PLAN 4.1). The default window starts at the
holdout start: the final models were trained on data before 2025, so these forecasts are out
of sample. As a self-check, the 2025-season MAE is compared with reports/results.md (4.11).
Idempotent upsert on (run_id, issue_date, horizon), logged in meta.ingest_log.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import dataclass
from datetime import date

import lightgbm as lgb
import numpy as np
import pandas as pd
from sqlalchemy import text

from aqi.config import PROJECT_ROOT
from aqi.models import evaluate as ev
from aqi.models.train import anchor
from aqi.models.uncertainty import prob_above

log = logging.getLogger("aqi.models")


@dataclass
class SavedModel:
    run_id: str
    horizon: int
    model_name: str
    booster: lgb.Booster
    meta: dict

    @classmethod
    def load(cls, run_id: str, horizon: int, model_name: str, path: str) -> SavedModel:
        p = PROJECT_ROOT / path
        meta = json.loads(p.with_suffix(".json").read_text(encoding="utf-8"))
        return cls(run_id, horizon, model_name, lgb.Booster(model_file=str(p)), meta)

    def predict(self, df: pd.DataFrame) -> pd.DataFrame:
        """p10/p50/p90, P(severe) and alert, exactly as uncertainty.ConformalModel.predict."""
        raw = self.booster.predict(df[self.meta["features"]])
        a = anchor(df).to_numpy() if self.meta["mode"] == "anchor" else 0.0
        ly = raw + a
        yhat = np.expm1(ly)
        resid = np.asarray(self.meta["calibration_residuals"])
        p = prob_above(yhat, resid)
        out = pd.DataFrame({"p10": np.expm1(ly + self.meta["resid_q10"]), "p50": yhat,
                            "p90": np.expm1(ly + self.meta["resid_q90"]), "p_severe": p,
                            "alert": p >= self.meta["severe_threshold"]},
                           index=df.index)  # fmt: skip
        return out[np.isfinite(out["p50"])]


def active_models(conn) -> list[SavedModel]:
    rows = conn.execute(text(
        "SELECT run_id, horizon, model_name, path FROM ml.model_registry WHERE is_active "
        "ORDER BY horizon")).all()  # fmt: skip
    return [SavedModel.load(r.run_id, r.horizon, r.model_name, r.path) for r in rows]


def scorable(df: pd.DataFrame) -> pd.DataFrame:
    """Issue days with some recent PM2.5 (same rule as evaluation)."""
    return df[df[list(ev.RECENT_PM)].notna().any(axis=1)]


def predictions(models: list[SavedModel], df: pd.DataFrame) -> pd.DataFrame:
    parts = []
    for m in models:
        p = m.predict(scorable(df))
        p["run_id"], p["horizon"], p["model_name"] = m.run_id, m.horizon, m.model_name
        p["issue_date"] = p.index.date
        p["target_date"] = (p.index + pd.Timedelta(days=m.horizon)).date
        parts.append(p)
    return pd.concat(parts)


def season_mae(models: list[SavedModel], df: pd.DataFrame, season: int = 2025) -> dict[int, float]:
    """LightGBM MAE on the 2025 season days scored in 4.11 (target present, recent PM2.5)."""
    out = {}
    for m in models:
        y = df[f"y_h{m.horizon}"]
        rows = scorable(df[(df["season"] == season) & y.notna()])
        out[m.horizon] = ev.mae(rows[f"y_h{m.horizon}"], m.predict(rows)["p50"])
    return out


def write(conn, p: pd.DataFrame) -> int:
    recs = [{"run_id": r.run_id, "issue_date": r.issue_date, "horizon": int(r.horizon),
             "target_date": r.target_date, "model_name": r.model_name, "p10": float(r.p10),
             "p50": float(r.p50), "p90": float(r.p90), "p_severe": float(r.p_severe),
             "alert": bool(r.alert)} for r in p.itertuples()]  # fmt: skip
    conn.execute(text("""
        INSERT INTO ml.predictions (run_id, issue_date, horizon, target_date, model_name,
            p10, p50, p90, p_severe, alert)
        VALUES (:run_id, :issue_date, :horizon, :target_date, :model_name, :p10, :p50, :p90,
            :p_severe, :alert)
        ON CONFLICT (run_id, issue_date, horizon) DO UPDATE SET
            target_date = EXCLUDED.target_date, model_name = EXCLUDED.model_name,
            p10 = EXCLUDED.p10, p50 = EXCLUDED.p50, p90 = EXCLUDED.p90,
            p_severe = EXCLUDED.p_severe, alert = EXCLUDED.alert, created_at = now()
    """), recs)  # fmt: skip
    return len(recs)


def log_forecasts(conn, p: pd.DataFrame, live_issue: date | None) -> int:
    """Append forecasts to ml.forecast_log as first issued (insert-only, never updated)."""
    recs = [{"run_id": r.run_id, "issue_date": r.issue_date, "horizon": int(r.horizon),
             "target_date": r.target_date, "p10": float(r.p10), "p50": float(r.p50),
             "p90": float(r.p90), "p_severe": float(r.p_severe), "alert": bool(r.alert),
             "is_live": live_issue is not None and r.issue_date == live_issue}
            for r in p.itertuples()]  # fmt: skip
    if not recs:
        return 0
    res = conn.execute(text("""
        INSERT INTO ml.forecast_log (run_id, issue_date, horizon, target_date, p10, p50, p90,
            p_severe, alert, is_live)
        VALUES (:run_id, :issue_date, :horizon, :target_date, :p10, :p50, :p90, :p_severe,
            :alert, :is_live)
        ON CONFLICT (run_id, issue_date, horizon) DO NOTHING
    """), recs)  # fmt: skip
    return res.rowcount


def predict_window(start: date, end: date, live_issue: date | None = None) -> dict:
    """Daily refresh step: predict issue days start..end, upsert ml.predictions, log as issued."""
    from aqi.db import get_engine, transaction

    with get_engine().connect() as conn:
        full = ev.load_dataset(conn, include_holdout=True)
        models = active_models(conn)
    if not models:
        raise RuntimeError("no active models in ml.model_registry")
    window = full[(full.index.date >= start) & (full.index.date <= end)]
    p = predictions(models, window) if len(window) else pd.DataFrame()
    if p.empty:
        return {"predictions": 0, "logged": 0, "issue_days": []}
    with transaction() as conn:
        n = write(conn, p)
        logged = log_forecasts(conn, p, live_issue)
    return {"predictions": n, "logged": logged,
            "issue_days": sorted({str(d) for d in p["issue_date"]})}  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    from aqi.db import get_engine, transaction

    ap = argparse.ArgumentParser(prog="python -m aqi.models.predict")
    ap.add_argument("--start", type=date.fromisoformat, default=ev.HOLDOUT_START.date())
    ap.add_argument("--end", type=date.fromisoformat, default=None)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s",
                        stream=sys.stdout)  # fmt: skip
    if args.start < ev.HOLDOUT_START.date():
        log.warning("start %s is before 2025: those days were in the final models' training "
                    "data (in-sample forecasts)", args.start)  # fmt: skip
    started = pd.Timestamp.now(tz="UTC").to_pydatetime()
    with get_engine().connect() as conn:
        full = ev.load_dataset(conn, include_holdout=True)
        models = active_models(conn)
    if not models:
        log.error("no active models in ml.model_registry")
        return 1
    for h, v in season_mae(models, full).items():
        log.info("self-check h=%d: 2025-season MAE %.2f (reports/results.md)", h, v)
    window = full[(full.index.date >= args.start)
                  & ((args.end is None) | (full.index.date <= (args.end or date.max)))]  # fmt: skip
    p = predictions(models, window)
    with transaction() as conn:
        n = write(conn, p)
        conn.execute(text(
            "INSERT INTO meta.ingest_log (source, window_start, window_end, rows_in, "
            "rows_upserted, status, started_at, finished_at) VALUES ('ml:predictions', :ws, "
            ":we, :n, :n, 'success', :st, now())"),
            {"ws": min(p["issue_date"]), "we": max(p["issue_date"]), "n": n,
             "st": started})  # fmt: skip
    log.info("ml.predictions: %d rows upserted (%s .. %s)", n, min(p["issue_date"]),
             max(p["issue_date"]))  # fmt: skip
    get_engine().dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
