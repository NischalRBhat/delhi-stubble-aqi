"""Model health (PLAN 7.3): data freshness, realised error, feature drift, retrain trigger.

uv run python -m aqi.models.monitoring          # prints the report as JSON

* Freshness: latest timestamp of every input and output, with its age and a stale flag.
* Realised error: forecasts joined with the valid Delhi daily PM2.5 of their target day.
  Two sources, never mixed: ``live`` (ml.forecast_log, as issued at 18:00 IST by the daily
  refresh) and ``retrospective`` (ml.predictions of the active models; out of sample because
  the final models were trained on data before 2025, but computed after the fact).
* Rolling 7-day MAE per horizon, over target days, compared with the model's LOSO CV MAE
  (ml.model_registry.cv_mae). Retrain trigger (model card): the rolling MAE stays above
  1.3 x LOSO MAE on each of the last 7 days.
* Drift: PSI of the 10 most important features (h1 gain) over the last 30 issue days, against
  the training rows from the same time of year (+-15 days of day of year), because the
  features are strongly seasonal and a full-year reference would flag every season.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, date, datetime, timedelta, timezone
from functools import lru_cache

import lightgbm as lgb
import numpy as np
import pandas as pd
from sqlalchemy import text

from aqi.config import PROJECT_ROOT
from aqi.models import evaluate as ev

log = logging.getLogger("aqi.models")
IST = timezone(timedelta(hours=5, minutes=30))

WINDOW_DAYS = 7
MIN_OBS = 4  # rolling MAE needs at least this many scored target days in its window
RETRAIN_RATIO = 1.3
RETRAIN_DAYS = 7
DRIFT_DAYS = 30
DRIFT_TOP = 10
DOY_HALF_WIDTH = 15
PSI_BINS = 10
PSI_WARN, PSI_ALERT = 0.1, 0.25  # common rule of thumb

# name -> (SQL returning one timestamp/date, hours after which it counts as stale)
FRESHNESS = {
    "fires": ("SELECT max(acq_ts_utc) FROM raw.fire_points", 48),
    "air_quality": ("SELECT max(ts_utc) FROM raw.aq_measurements", 48),
    "era5": ("SELECT max(ts_utc) FROM raw.weather_hourly", 24 * 8),
    "live_weather": ("SELECT max(ts_utc) FROM raw.weather_live", 36),
    "features": ("SELECT max(date_ist) FROM features.daily", 48),
    "predictions": (
        """SELECT max(p.issue_date) FROM ml.predictions p JOIN ml.model_registry m
                       ON m.run_id = p.run_id AND m.horizon = p.horizon AND m.is_active""",
        48,
    ),
    "attribution": ("SELECT max(date_ist) FROM ml.attribution_daily", 24 * 30),
}


# ---------------------------------------------------------------- pure helpers


def as_utc(v) -> datetime | None:
    """Timestamps as UTC; a date (IST day) counts as the end of that day, 18:30 UTC."""
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.astimezone(UTC)
    return datetime(v.year, v.month, v.day, 18, 30, tzinfo=UTC)


def label_ist(v) -> str | None:
    """Readable latest value: an IST day as YYYY-MM-DD, a timestamp as IST date and time."""
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.astimezone(IST).strftime("%Y-%m-%d %H:%M IST")
    return f"{v:%Y-%m-%d} (IST day)"


def rolling_mae(
    err: pd.DataFrame, window: int = WINDOW_DAYS, min_obs: int = MIN_OBS
) -> pd.DataFrame:
    """err: target_date, horizon, abs_err -> date, horizon, mae7, n (calendar-day window).

    Days with fewer than ``min_obs`` scored target days in the window get mae7 = NaN.
    """
    out = []
    for h, g in err.groupby("horizon"):
        s = g.groupby(pd.to_datetime(g["target_date"]))["abs_err"].agg(["sum", "count"])
        s = s.asfreq("D", fill_value=0)
        r = s.rolling(window, min_periods=1).sum()
        mae = (r["sum"] / r["count"]).where(r["count"] >= min_obs)
        out.append(
            pd.DataFrame(
                {
                    "date": r.index.date,
                    "horizon": int(h),
                    "mae7": mae.to_numpy(),
                    "n": r["count"].astype(int).to_numpy(),
                }
            )
        )
    cols = ["date", "horizon", "mae7", "n"]
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=cols)


def retrain_flag(
    mae7: pd.Series, ref_mae: float, ratio: float = RETRAIN_RATIO, days: int = RETRAIN_DAYS
) -> bool:
    """True when each of the last ``days`` values exceeds ratio x ref (NaN days do not count)."""
    tail = mae7.tail(days)
    return len(tail) == days and bool((tail > ratio * ref_mae).all())


def n_bins(n_cur: int, max_bins: int = PSI_BINS) -> int:
    """About 5 current values per bin, between 4 and max_bins (small windows are noisy)."""
    return int(min(max_bins, max(4, n_cur // 5)))


def psi(ref: np.ndarray, cur: np.ndarray, bins: int = PSI_BINS) -> float:
    """Population stability index on quantile bins of the reference (NaNs dropped).

    Counts get +0.5 (Laplace smoothing), so an empty bin in a small window costs a bounded
    amount instead of exploding as it does with a tiny epsilon.
    """
    ref, cur = ref[np.isfinite(ref)], cur[np.isfinite(cur)]
    if len(ref) < bins or len(cur) == 0:
        return float("nan")
    edges = np.unique(np.quantile(ref, np.linspace(0, 1, bins + 1)[1:-1]))
    k = len(edges) + 1
    p = np.bincount(np.searchsorted(edges, ref, side="right"), minlength=k) + 0.5
    q = np.bincount(np.searchsorted(edges, cur, side="right"), minlength=k) + 0.5
    p, q = p / p.sum(), q / q.sum()
    return float(np.sum((q - p) * np.log(q / p)))


def psi_null95(ref: np.ndarray, n_cur: int, bins: int, reps: int = 200, seed: int = 0) -> float:
    """95th percentile of PSI for samples of size n_cur drawn from the reference itself.

    The PSI a window of this size shows with no drift at all; values below it are noise.
    """
    ref = ref[np.isfinite(ref)]
    if len(ref) < bins or n_cur == 0:
        return float("nan")
    rng = np.random.default_rng(seed)
    vals = [psi(ref, rng.choice(ref, n_cur, replace=True), bins) for _ in range(reps)]
    return float(np.quantile(vals, 0.95))


def drift_level(v: float, null95: float) -> str:
    """ok below max(0.1, noise); alert at max(0.25, noise) or more; warn in between."""
    if not np.isfinite(v):
        return "n/a"
    floor = null95 if np.isfinite(null95) else 0.0
    if v >= max(PSI_ALERT, floor):
        return "alert"
    return "warn" if v >= max(PSI_WARN, floor) else "ok"


def doy_distance(a: pd.DatetimeIndex, doy: int) -> np.ndarray:
    d = np.abs(a.day_of_year.to_numpy() - doy)
    return np.minimum(d, 365 - d)


# ---------------------------------------------------------------- database parts


def freshness(conn, now: datetime | None = None) -> tuple[list[dict], dict | None]:
    now = now or datetime.now(UTC)
    out = []
    for name, (sql, stale_h) in FRESHNESS.items():
        raw = conn.execute(text(sql)).scalar()
        ts = as_utc(raw)
        age = (now - ts).total_seconds() / 3600 if ts else None
        out.append(
            {
                "name": name,
                "latest": ts.isoformat() if ts else None,
                "latest_label": label_ist(raw),
                "age_hours": round(age, 1) if age is not None else None,
                "stale_after_hours": stale_h,
                "stale": age is None or age > stale_h,
            }
        )
    r = conn.execute(
        text(
            "SELECT id, started_at, finished_at, status, window_start, window_end "
            "FROM meta.refresh_runs ORDER BY id DESC LIMIT 1"
        )
    ).one_or_none()
    last = None
    if r:
        last = {
            "id": r.id,
            "started_at": r.started_at.isoformat(),
            "status": r.status,
            "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            "window": [str(r.window_start), str(r.window_end)],
        }
    return out, last


def errors(conn, source: str) -> pd.DataFrame:
    """Absolute errors of the active run per (target_date, horizon) for one source."""
    if source == "live":
        sql = """SELECT f.target_date, f.horizon, abs(f.p50 - d.pm25) AS abs_err
                 FROM ml.forecast_log f
                 JOIN ml.model_registry m ON m.run_id = f.run_id AND m.horizon = f.horizon
                  AND m.is_active
                 JOIN clean.delhi_daily d ON d.date_ist = f.target_date AND d.is_valid
                 WHERE f.is_live"""
    elif source == "retrospective":
        sql = """SELECT p.target_date, p.horizon, abs(p.p50 - d.pm25) AS abs_err
                 FROM ml.predictions p
                 JOIN ml.model_registry m ON m.run_id = p.run_id AND m.horizon = p.horizon
                  AND m.is_active
                 JOIN clean.delhi_daily d ON d.date_ist = p.target_date AND d.is_valid"""
    else:
        raise ValueError(source)
    rows = conn.execute(text(sql + " ORDER BY 1, 2")).all()
    return pd.DataFrame(rows, columns=["target_date", "horizon", "abs_err"])


def reference_mae(conn) -> dict[int, float]:
    rows = conn.execute(text("SELECT horizon, cv_mae FROM ml.model_registry WHERE is_active")).all()
    return {int(r.horizon): float(r.cv_mae) for r in rows if r.cv_mae is not None}


def error_report(conn, source: str, days: int = 60) -> dict:
    err = errors(conn, source)
    ref = reference_mae(conn)
    roll = rolling_mae(err)
    out = {"source": source, "n_scored": int(len(err)), "horizons": []}
    for h in sorted(ref):
        r = roll[roll["horizon"] == h].dropna(subset=["mae7"])
        last = r.iloc[-1] if len(r) else None
        out["horizons"].append(
            {
                "horizon": h,
                "loso_mae": round(ref[h], 2),
                "threshold": round(RETRAIN_RATIO * ref[h], 2),
                "latest_date": str(last["date"]) if last is not None else None,
                "mae7": round(float(last["mae7"]), 2) if last is not None else None,
                "retrain_flag": retrain_flag(r["mae7"], ref[h]),
                "series": [
                    {"date": str(x.date), "mae7": round(float(x.mae7), 2), "n": int(x.n)}
                    for x in r.tail(days).itertuples()
                ],
            }
        )
    return out


@lru_cache(maxsize=4)
def top_features(path: str, k: int = DRIFT_TOP) -> tuple[list[str], str]:
    """The k features with the highest total gain, and the training end date."""
    p = PROJECT_ROOT / path
    meta = json.loads(p.with_suffix(".json").read_text(encoding="utf-8"))
    b = lgb.Booster(model_file=str(p))
    gain = pd.Series(b.feature_importance("gain"), index=b.feature_name()).sort_values()
    return list(gain.index[::-1][:k]), meta["train_end"]


def drift(conn, end: date | None = None) -> dict:
    path = conn.execute(
        text("SELECT path FROM ml.model_registry WHERE is_active AND horizon = 1")
    ).scalar()
    if path is None:
        return {"features": []}
    feats, train_end = top_features(path)
    df = ev.load_dataset(conn, include_holdout=True)
    end_ts = pd.Timestamp(end) if end else df.index.max()
    cur = df[(df.index > end_ts - pd.Timedelta(days=DRIFT_DAYS)) & (df.index <= end_ts)]
    train = df[df.index <= pd.Timestamp(train_end)]
    mid = (cur.index.min() + (cur.index.max() - cur.index.min()) / 2) if len(cur) else end_ts
    ref = train[doy_distance(train.index, mid.day_of_year) <= DRIFT_DAYS // 2 + DOY_HALF_WIDTH]
    rows = []
    for f in feats:
        r, c = ref[f].to_numpy(float), cur[f].to_numpy(float)
        b = n_bins(int(np.isfinite(c).sum()))
        v, null95 = psi(r, c, b), psi_null95(r, int(np.isfinite(c).sum()), b)
        rows.append(
            {
                "feature": f,
                "psi": round(v, 3) if np.isfinite(v) else None,
                "noise95": round(null95, 3) if np.isfinite(null95) else None,
                "bins": b,
                "level": drift_level(v, null95),
                "cur_mean": _mean(cur, f),
                "ref_mean": _mean(ref, f),
            }
        )
    return {
        "window": [str(cur.index.min().date()) if len(cur) else None, str(end_ts.date())],
        "n_current": int(len(cur)),
        "n_reference": int(len(ref)),
        "reference": f"training rows up to {train_end}, same time of year",
        "features": rows,
    }


def _mean(df: pd.DataFrame, f: str) -> float | None:
    if f not in df or df[f].notna().sum() == 0:
        return None
    return round(float(df[f].mean()), 3)


def report(conn, now: datetime | None = None) -> dict:
    fresh, last = freshness(conn, now)
    live, retro = error_report(conn, "live"), error_report(conn, "retrospective")
    flag = any(h["retrain_flag"] for h in live["horizons"])
    return {
        "generated_at": (now or datetime.now(UTC)).isoformat(),
        "freshness": fresh,
        "last_refresh": last,
        "live": live,
        "retrospective": retro,
        "drift": drift(conn),
        "retrain_flag": flag,
        "retrain_rule": f"live rolling {WINDOW_DAYS}-day MAE > {RETRAIN_RATIO} x LOSO MAE "
        f"on each of the last {RETRAIN_DAYS} days (any horizon)",
    }


def main() -> int:
    from aqi.db import get_engine

    with get_engine().connect() as conn:
        r = report(conn)
    for side in ("live", "retrospective"):
        for h in r[side]["horizons"]:
            h["series"] = h["series"][-3:]
    print(json.dumps(r, indent=1, default=str))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    sys.exit(main())
