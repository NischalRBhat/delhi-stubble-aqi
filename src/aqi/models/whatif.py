"""What-if model for the dashboard (PLAN 6.2 page 4, ADR-009): "reduce fires by X %".

uv run python -m aqi.models.whatif     # train + save models/attribution/nowcast_pm_lags.*

Uses the attribution nowcast variant that passed the validity checks (`pm_lags`, ADR-008
outcome), trained once on every day with a target (all seasons). Its predictions on past days
are therefore in-sample; the dashboard says so. A reduction r in [0, 1] moves every fire
feature linearly from its actual value towards the "no burning" counterfactual:
x_r = (1 - r) * actual + r * no_fire. With r = 1 this is the Phase 5 counterfactual. PM2.5 lags
stay as observed, so the effect is conservative (a lower bound, like the headline shares).
"""

from __future__ import annotations

import json
import logging
import sys
from dataclasses import dataclass
from datetime import date, timedelta

import lightgbm as lgb
import numpy as np
import pandas as pd
from sqlalchemy import text

from aqi.config import PROJECT_ROOT
from aqi.models import attribution as at

log = logging.getLogger("aqi.models")
VARIANT = "pm_lags"
MODEL_DIR = PROJECT_ROOT / "models" / "attribution"
MODEL_FILE = MODEL_DIR / f"nowcast_{VARIANT}.txt"


def scenario_frame(x: pd.DataFrame, base: pd.Series, reduction: float) -> pd.DataFrame:
    if not 0.0 <= reduction <= 1.0:
        raise ValueError("reduction must be in [0, 1]")
    cf = at.counterfactual(x, base)
    out = x.copy()
    fire = [c for c in base.index if c in x.columns]
    out[fire] = (1 - reduction) * x[fire].to_numpy() + reduction * cf[fire].to_numpy()
    return out


@dataclass
class WhatIfModel:
    booster: lgb.Booster
    cols: list[str]
    base: pd.Series
    meta: dict

    @classmethod
    def load(cls, path=MODEL_FILE) -> WhatIfModel:
        meta = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        return cls(lgb.Booster(model_file=str(path)), meta["features"],
                   pd.Series(meta["no_fire_baseline"], dtype="float64"), meta)  # fmt: skip

    def predict(self, x: pd.DataFrame) -> np.ndarray:
        return np.expm1(self.booster.predict(x[self.cols]))

    def ensemble(self) -> list[lgb.Booster]:
        """Drop-one-season replicate models (for share bands)."""
        return [lgb.Booster(model_file=str(MODEL_DIR / f)) for f in self.meta.get("ensemble", [])]

    def scenario(self, x: pd.DataFrame, reduction: float) -> pd.DataFrame:
        """Predicted PM2.5 with actual fires, with fires reduced by `reduction`, and with no
        burning. NaN on FIRMS outage days (fire features unknown)."""
        out = pd.DataFrame({"pm25_pred": self.predict(x),
                            "pm25_scenario": self.predict(scenario_frame(x, self.base, reduction)),
                            "pm25_nofire": self.predict(scenario_frame(x, self.base, 1.0))},
                           index=x.index)  # fmt: skip
        out.loc[x["fire_n"].isna().to_numpy(), ["pm25_scenario", "pm25_nofire"]] = np.nan
        return out


def frame_for(conn, start: date, end: date) -> pd.DataFrame:
    """Nowcast rows for [start, end] from features.daily (the day before is read for day_*)."""
    rows = conn.execute(text(
        "SELECT date_ist, features FROM features.daily WHERE date_ist BETWEEN :a AND :b "
        "ORDER BY 1"), {"a": start - timedelta(days=1), "b": end}).all()  # fmt: skip
    if not rows:
        return pd.DataFrame()
    idx = pd.DatetimeIndex([pd.Timestamp(r.date_ist) for r in rows], name="date_ist")
    df = pd.DataFrame([r.features for r in rows], index=idx).astype("float64")
    df = at.build_frame(df, pd.Series(dtype="float64"))
    return df[df.index >= pd.Timestamp(start)]


def main() -> int:
    from aqi.db import get_engine
    from aqi.models import evaluate as ev
    from aqi.models import tracking

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s",
                        stream=sys.stdout)  # fmt: skip
    with get_engine().connect() as conn:
        df = at.build_frame(ev.load_dataset(conn, include_holdout=True), at.load_target(conn))
        dhash = tracking.data_hash(conn)
    train = df[df["y0"].notna()]
    cols = at.columns(df, VARIANT)
    m = at.Nowcast(cols).fit(train)
    base = at.no_fire_baseline(train, cols)
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    m.booster.save_model(str(MODEL_FILE))
    # drop-one-season ensemble (same tree count, new seed): the 90% band of live attribution
    ensemble = []
    seasons = sorted(int(x) for x in train["season"].dropna().unique())
    for i, season in enumerate(seasons):
        mb = at.Nowcast(cols, seed=8 + i, rounds=m.rounds).fit(train[train["season"] != season])
        f = MODEL_FILE.with_name(f"{MODEL_FILE.stem}_drop{season}.txt")
        mb.booster.save_model(str(f))
        ensemble.append(f.name)
    meta = {"ensemble": ensemble, "variant": VARIANT, "features": cols, "rounds": m.rounds,
            "no_fire_baseline": {k: float(v) for k, v in base.items()},
            "n_train": len(train), "train_start": str(train.index.min().date()),
            "train_end": str(train.index.max().date()), "data_hash": dhash,
            "git_sha": tracking.git_sha(),
            "note": "in-sample on past days (all seasons)"}  # fmt: skip
    MODEL_FILE.with_suffix(".json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    log.info("saved %s (%d rows, %d rounds)", MODEL_FILE.relative_to(PROJECT_ROOT), len(train),
             m.rounds)  # fmt: skip
    get_engine().dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
