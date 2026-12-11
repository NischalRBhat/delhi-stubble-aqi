"""Live attribution for recent days (PLAN 7.1 step 6, ADR-010) -> ml.attribution_daily.

Point share from the validated pm_lags nowcast trained on all seasons (`whatif` model); 90% band
from its drop-one-season ensemble. In-season days only. Rows get run_id `live:<git sha>` and never
overwrite the out-of-fold rows written by Phase 5 (`aqi.models.attribution`).
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import Connection, text

from aqi.models import attribution as at
from aqi.models.whatif import WhatIfModel, frame_for, scenario_frame


def compute(conn: Connection, start: date, end: date, model: WhatIfModel | None = None):
    model = model or WhatIfModel.load()
    x = frame_for(conn, start, end)
    if x.empty:
        return pd.DataFrame()
    x = x[x["season"].notna()]
    if x.empty:
        return pd.DataFrame()
    cf = scenario_frame(x, model.base, 1.0)
    pred, nof = model.predict(x), model.predict(cf)
    fire = [c for c in model.cols if at.is_fire(c)]
    contrib = model.booster.predict(x[model.cols], pred_contrib=True)[:, :-1]
    phi = contrib[:, [model.cols.index(c) for c in fire]].sum(axis=1)
    flog = np.log1p(pred)
    shares = np.array(
        [
            at.share(np.expm1(b.predict(x[model.cols])), np.expm1(b.predict(cf[model.cols])))
            for b in model.ensemble()
        ]
    )
    obs = conn.execute(
        text(
            "SELECT date_ist, pm25 FROM clean.delhi_daily WHERE is_valid "
            "AND date_ist BETWEEN :a AND :b"
        ),
        {"a": start, "b": end},
    ).all()
    obs_s = pd.Series({pd.Timestamp(r.date_ist): float(r.pm25) for r in obs}, dtype="float64")
    d = pd.DataFrame(
        {
            "season": x["season"].astype(int),
            "pm25_obs": obs_s.reindex(x.index),
            "pm25_pred": pred,
            "pm25_nofire": nof,
            "fire_ugm3": pred - nof,
            "stubble_share": at.share(pred, nof),
            "share_lo": np.percentile(shares, 5, axis=0) if len(shares) else np.nan,
            "share_hi": np.percentile(shares, 95, axis=0) if len(shares) else np.nan,
            "shap_fire_ugm3": np.expm1(flog) - np.expm1(flog - phi),
        },
        index=x.index,
    )
    outage = x["fire_n"].isna().to_numpy()
    d.loc[
        outage,
        ["pm25_nofire", "fire_ugm3", "stubble_share", "share_lo", "share_hi", "shap_fire_ugm3"],
    ] = np.nan
    return d


def write(conn: Connection, d: pd.DataFrame, run_id: str) -> int:
    if d.empty:
        return 0
    cols = [
        "pm25_obs",
        "pm25_pred",
        "pm25_nofire",
        "fire_ugm3",
        "stubble_share",
        "share_lo",
        "share_hi",
        "shap_fire_ugm3",
    ]
    recs = [
        {
            **{c: (None if pd.isna(r[c]) else float(r[c])) for c in cols},
            "date_ist": dt.date(),
            "season": int(r["season"]),
            "run_id": run_id,
        }
        for dt, r in d.iterrows()
    ]
    res = conn.execute(
        text("""
        INSERT INTO ml.attribution_daily (date_ist, variant, season, pm25_obs, pm25_pred,
            pm25_nofire, fire_ugm3, stubble_share, share_lo, share_hi, shap_fire_ugm3, run_id)
        VALUES (:date_ist, 'pm_lags', :season, :pm25_obs, :pm25_pred, :pm25_nofire, :fire_ugm3,
            :stubble_share, :share_lo, :share_hi, :shap_fire_ugm3, :run_id)
        ON CONFLICT (date_ist, variant) DO UPDATE SET
            season = EXCLUDED.season, pm25_obs = EXCLUDED.pm25_obs,
            pm25_pred = EXCLUDED.pm25_pred, pm25_nofire = EXCLUDED.pm25_nofire,
            fire_ugm3 = EXCLUDED.fire_ugm3, stubble_share = EXCLUDED.stubble_share,
            share_lo = EXCLUDED.share_lo, share_hi = EXCLUDED.share_hi,
            shap_fire_ugm3 = EXCLUDED.shap_fire_ugm3, run_id = EXCLUDED.run_id,
            created_at = now()
        WHERE ml.attribution_daily.run_id LIKE 'live:%'
    """),
        recs,
    )
    return res.rowcount
