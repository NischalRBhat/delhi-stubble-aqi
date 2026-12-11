"""Static snapshot of our derived outputs (ADR-011): the public dashboard and sample_data/.

uv run python -m aqi.snapshot [--out sample_data/snapshot]

Writes small parquet/JSON files that `aqi.static` serves with the same response shapes as the
API, so the dashboard runs without PostgreSQL, API keys or the model files. Only derived
outputs, never raw rows (licences: docs/data_sources.md):

* predictions.parquet   forecasts of the active models (ml.predictions)
* observed.parquet      Delhi daily PM2.5: median over valid sites (clean.delhi_daily)
* attribution.parquet   daily stubble share, both variants (ml.attribution_daily)
* fire_grid.parquet     VIIRS NOAA-20 detections per IST day and 0.1° cell: count and FRP sum,
                        by confidence class, in-season days only (same rules as API /fires)
* path_wind.parquet     daily path wind at 100 m (our feature, from ERA5 via Open-Meteo)
* whatif.parquet        what-if nowcast per in-season day for 0, 10, ..., 100 % fewer fires
* regions.geojson       simplified Natural Earth admin-1 outlines
* monitoring.json       model-health report at snapshot time
* meta.json             snapshot time, git sha, active models, row counts, credits

v2 (PLAN 10.2, ADR-013), for the static web app:

* shap_daily.parquet    per-day drivers of the what-if nowcast: grouped steps in µg/m³ and the
                        top single features (TreeSHAP, in-sample)
* weather_daily.parquet daily weather at the 12 grid points (our ERA5 aggregates)
* fires_state_daily     VIIRS NOAA-20 detections and FRP per state per day
* drivers_daily.parquet a few daily features: fire load, transport, mixing, rain
* forecast_eval.parquet 2025/2026 forecasts next to persistence and climatology
* forecast_log.parquet  forecasts as issued by the daily refresh (live)
* events.parquet        verified reference events with their sources
* checks.json           the attribution validity checks (reports/attribution_validation.md)
* grid_points.json      the 12 weather grid points
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import text

from aqi.config import PROJECT_ROOT

log = logging.getLogger("aqi.snapshot")

DEFAULT_OUT = PROJECT_ROOT / "sample_data" / "snapshot"
SEASONS = (2018, 2019, 2020, 2021, 2025, 2026)
CELL = 0.1
REDUCTIONS = tuple(range(0, 101, 10))
FIRE_SOURCES = ("VIIRS_NOAA20_SP", "VIIRS_NOAA20_NRT")


def season_days(season: int) -> tuple[date, date]:
    """Dashboard season window (Sep 15 - Dec 15)."""
    return date(season, 9, 15), date(season, 12, 15)


def _frame(conn, sql: str, **params) -> pd.DataFrame:
    res = conn.execute(text(sql), params)
    return pd.DataFrame(res.fetchall(), columns=list(res.keys()))


def predictions(conn) -> pd.DataFrame:
    return _frame(
        conn,
        """
        SELECT p.run_id, p.issue_date, p.horizon, p.target_date, p.p10, p.p50, p.p90,
               p.p_severe, p.alert
        FROM ml.predictions p
        JOIN ml.model_registry m ON m.run_id = p.run_id AND m.horizon = p.horizon AND m.is_active
        ORDER BY p.issue_date, p.horizon""",
    )


def observed(conn) -> pd.DataFrame:
    return _frame(
        conn,
        """
        SELECT date_ist AS date, pm25, p25, p75, n_stations AS n_sites FROM clean.delhi_daily
        WHERE is_valid ORDER BY date_ist""",
    )


def attribution(conn) -> pd.DataFrame:
    return _frame(
        conn,
        """
        SELECT date_ist AS date, variant, season, pm25_obs, pm25_pred, pm25_nofire, fire_ugm3,
               stubble_share, share_lo, share_hi
        FROM ml.attribution_daily ORDER BY variant, date_ist""",
    )


def fire_grid(conn, seasons=SEASONS) -> pd.DataFrame:
    """Per IST day, confidence class and cell; SP preferred over NRT per day (as API /fires)."""
    parts = []
    for s in seasons:
        a, b = season_days(s)
        parts.append(
            _frame(
                conn,
                """
            WITH f AS (
                SELECT (acq_ts_utc AT TIME ZONE 'Asia/Kolkata')::date AS date, source,
                       confidence, lat, lon, frp
                FROM raw.fire_points
                WHERE source = ANY(:src)
                  AND acq_ts_utc >= (CAST(:a AS date)::timestamp AT TIME ZONE 'Asia/Kolkata')
                  AND acq_ts_utc < ((CAST(:b AS date) + 1)::timestamp AT TIME ZONE 'Asia/Kolkata')
            ), sp_days AS (SELECT DISTINCT date FROM f WHERE source = :sp)
            SELECT f.date, f.confidence AS conf,
                   floor(f.lat / :c) * :c + :c / 2 AS lat, floor(f.lon / :c) * :c + :c / 2 AS lon,
                   count(*) AS n, sum(f.frp) AS frp_sum
            FROM f LEFT JOIN sp_days d ON d.date = f.date
            WHERE f.source = :sp OR d.date IS NULL
            GROUP BY 1, 2, 3, 4""",
                src=list(FIRE_SOURCES),
                sp=FIRE_SOURCES[0],
                a=a,
                b=b,
                c=CELL,
            )
        )
    df = pd.concat(parts, ignore_index=True)
    df["lat"], df["lon"] = df["lat"].astype(float).round(4), df["lon"].astype(float).round(4)
    df["frp_sum"] = df["frp_sum"].astype(float).round(1)
    df["n"] = df["n"].astype("int32")
    return df.sort_values(["date", "conf", "lat", "lon"], ignore_index=True)


def path_wind(conn) -> pd.DataFrame:
    return _frame(
        conn,
        """
        SELECT date_ist AS date, (features->>'path_u100')::float AS u100,
               (features->>'path_v100')::float AS v100
        FROM features.daily ORDER BY date_ist""",
    ).dropna()


def whatif(conn, seasons=SEASONS) -> pd.DataFrame:
    from aqi.models.whatif import MODEL_FILE, WhatIfModel, frame_for

    if not MODEL_FILE.exists():
        raise FileNotFoundError("what-if model missing: run `python -m aqi.models.whatif`")
    model = WhatIfModel.load()
    out = []
    for s in seasons:
        x = frame_for(conn, *season_days(s))
        if x.empty:
            continue
        for pct in REDUCTIONS:
            r = model.scenario(x, pct / 100).assign(reduction_pct=pct)
            r.index = pd.Index(pd.to_datetime(r.index).date, name="date")
            out.append(r.reset_index())
    df = pd.concat(out, ignore_index=True)
    return df[["date", "reduction_pct", "pm25_pred", "pm25_scenario", "pm25_nofire"]]


def regions() -> dict:
    from aqi.api.main import _regions_geojson

    return _regions_geojson()


# ---------------------------------------------------------------- v2 exports (Phase 10.2)

SCHEMA_VERSION = 2
SIZE_BUDGET_MB = 5.0
SHAP_GROUPS = {
    "cal": "calendar",
    "met": "weather",
    "day": "weather",
    "path": "weather",
    "pm": "recent PM2.5",
    "fire": "fires",
}
SHAP_ORDER = ("calendar", "weather", "recent PM2.5", "fires")
SHAP_TOP = 6
WEATHER_COLS = (
    "t2m_mean",
    "rh_mean",
    "precip_sum",
    "ws10_mean",
    "u100_mean",
    "v100_mean",
    "blh_mean",
    "blh_night_min",
    "calm_hours",
)
DRIVER_COLS = (
    "fire_n",
    "fire_frp",
    "fire_tw24",
    "fire_tw24_sum3",
    "path_nw_share",
    "path_ws100",
    "path_u100",
    "path_v100",
    "met_blh_night_min",
    "met_vent",
    "met_ws10",
    "met_rain24",
    "met_rh",
    "met_t2m",
    "cal_diwali_window",
)
EVAL_SEASONS = (2025, 2026)
REPORT_END = {2026: date(2026, 11, 30)}
# Leave-one-season-out 2018-2021, pooled MAE of the final configuration (reports/results.md,
# README). These folds are not stored row by row; tests/test_snapshot_v2.py checks the README.
LOSO_MAE = {"lightgbm": {1: 35.1, 2: 38.8, 3: 40.7}, "persistence": {1: 40.1, 2: 53.6, 3: 57.5}}


def shap_group(col: str) -> str:
    return SHAP_GROUPS.get(col.split("_")[0], "other")


def shap_waterfall(phi: pd.Series, bias: float) -> list[dict]:
    """Group TreeSHAP values (log1p scale) and convert them to µg/m³ steps in SHAP_ORDER.

    The model predicts log1p(PM2.5), so contributions add up in log space. Each group's µg/m³
    step is the change in expm1(...) when it is added after the groups before it; the steps
    sum exactly to the prediction minus the baseline, but depend on the (fixed) order."""
    g = phi.groupby(phi.index.map(shap_group)).sum()
    out, cum = [], bias
    for name in SHAP_ORDER + tuple(k for k in g.index if k not in SHAP_ORDER):
        v = float(g.get(name, 0.0))
        out.append({"name": name, "phi": v, "ugm3": float(np.expm1(cum + v) - np.expm1(cum))})
        cum += v
    return out


def shap_daily(conn, seasons=SEASONS) -> pd.DataFrame:
    """Per-day drivers of the what-if nowcast (pm_lags variant, in-sample): group steps in
    µg/m³ plus the SHAP_TOP single features (effect in % on 1 + PM2.5)."""
    from aqi.models.whatif import WhatIfModel, frame_for

    model = WhatIfModel.load()
    rows = []
    for s in seasons:
        x = frame_for(conn, *season_days(s))
        if x.empty:
            continue
        contrib = model.booster.predict(x[model.cols], pred_contrib=True)
        for day, c in zip(pd.to_datetime(x.index).date, contrib, strict=True):
            phi, bias = pd.Series(c[:-1], index=model.cols), float(c[-1])
            base = {
                "date": day,
                "season": s,
                "baseline_ugm3": float(np.expm1(bias)),
                "pred_ugm3": float(np.expm1(bias + phi.sum())),
            }
            for step in shap_waterfall(phi, bias):
                rows.append({**base, "kind": "group", **step})
            for f in phi.abs().sort_values(ascending=False).index[:SHAP_TOP]:
                rows.append(
                    {
                        **base,
                        "kind": "feature",
                        "name": f,
                        "phi": float(phi[f]),
                        "ugm3": float(np.expm1(phi[f]) * 100),
                    }
                )
    df = pd.DataFrame(rows)
    return df.astype({c: "float32" for c in ("baseline_ugm3", "pred_ugm3", "phi", "ugm3")})


def _season_filter(col: str) -> str:
    return " OR ".join(
        f"{col} BETWEEN '{a}' AND '{b}'" for a, b in (season_days(s) for s in SEASONS)
    )


def weather_daily(conn) -> pd.DataFrame:
    """Daily weather at the 12 grid points, season windows only (our ERA5 aggregates)."""
    df = _frame(
        conn,
        f"SELECT grid_id, date_ist AS date, {', '.join(WEATHER_COLS)} "
        f"FROM clean.weather_daily WHERE {_season_filter('date_ist')} ORDER BY 2, 1",
    )
    return df.astype({c: "float32" for c in WEATHER_COLS})


def fires_state_daily(conn) -> pd.DataFrame:
    """VIIRS NOAA-20 detections and FRP per state per IST day (season windows)."""
    df = _frame(
        conn,
        f"SELECT date_ist AS date, state, sum(n)::int AS n, sum(frp_sum) AS frp "
        f"FROM clean.fire_daily WHERE family = 'VIIRS_NOAA20' "
        f"AND ({_season_filter('date_ist')}) GROUP BY 1, 2 ORDER BY 1, 2",
    )
    return df.astype({"frp": "float32"})


def drivers_daily(conn) -> pd.DataFrame:
    """A few of our daily features (fire load, transport, mixing, rain), season windows."""
    sel = ", ".join(f"(features->>'{c}')::float AS {c}" for c in DRIVER_COLS)
    df = _frame(
        conn,
        f"SELECT date_ist AS date, {sel} FROM features.daily "
        f"WHERE {_season_filter('date_ist')} ORDER BY 1",
    )
    return df.astype({c: "float32" for c in DRIVER_COLS})


def forecast_eval(conn) -> pd.DataFrame:
    """2025 holdout and 2026 forecasts per day next to persistence and climatology, fitted
    exactly as in the final evaluation (models.final). The holdout was evaluated once in
    PLAN 4.11; this only re-displays it, nothing is tuned."""
    from aqi.models import evaluate as ev
    from aqi.models.baselines import Climatology, Persistence
    from aqi.models.final import FROZEN, test_rows

    full = ev.load_dataset(conn, include_holdout=True)
    dev = ev.drop_holdout(full)
    off = json.loads(FROZEN.read_text(encoding="utf-8"))["training"]["off_season"]
    preds = predictions(conn)
    preds["issue_date"] = pd.to_datetime(preds["issue_date"])
    out = []
    for h in (1, 2, 3):
        train = dev[dev[f"y_h{h}"].notna() & (dev["season"].notna() | off)]
        pers, clim = Persistence().fit(train, h), Climatology().fit(train, h)
        for s in EVAL_SEASONS:
            idx = test_rows(full, s, h)
            if not len(idx):
                continue
            t = full.loc[idx]
            d = pd.DataFrame(
                {
                    "issue_date": idx,
                    "horizon": h,
                    "season": s,
                    "y": t[f"y_h{h}"].to_numpy(),
                    "persistence": pers.predict(t),
                    "climatology": clim.predict(t),
                }
            )
            out.append(d.merge(preds.drop(columns="run_id"), on=["issue_date", "horizon"]))
    df = pd.concat(out, ignore_index=True)
    df["issue_date"] = df["issue_date"].dt.date
    # reports/results.md scored 2025 in full and 2026 target days up to 30 Nov (the data then
    # available); later 2026 days are new and flagged as such
    end = {s: REPORT_END.get(s, date(s, 12, 31)) for s in EVAL_SEASONS}
    df["in_report"] = [t <= end[s] for t, s in zip(df["target_date"], df["season"], strict=True)]
    return df


def forecast_log(conn) -> pd.DataFrame:
    return _frame(
        conn,
        "SELECT issue_date, horizon, target_date, p10, p50, p90, p_severe, "
        "alert, is_live, issued_at FROM ml.forecast_log ORDER BY 1, 2",
    )


def events(conn) -> pd.DataFrame:
    return _frame(
        conn,
        "SELECT event_date AS date, event_type, description, source_url "
        "FROM ref.events WHERE verified ORDER BY 1",
    )


def grid_points(conn) -> list[dict]:
    return [
        dict(r._mapping)
        for r in conn.execute(
            text("SELECT grid_id, name, lat, lon, role FROM ref.grid_points ORDER BY grid_id")
        )
    ]


def parse_checks(md: str) -> list[dict]:
    """The validity-check table of reports/attribution_validation.md as records."""
    rows, lines = [], md.splitlines()
    head = next(i for i, ln in enumerate(lines) if ln.startswith("| check | criterion"))
    for ln in lines[head + 2 :]:
        if not ln.startswith("|"):
            break
        c = [x.strip() for x in ln.strip("|").split("|")]
        clean = lambda v: v.replace("*", "")  # noqa: E731
        rows.append(
            {
                "check": c[0],
                "criterion": c[1],
                "main": {"result": c[2], "verdict": clean(c[3])},
                "pm_lags": {"result": c[4], "verdict": clean(c[5])},
            }
        )
    return rows


def to_utc(df: pd.DataFrame) -> pd.DataFrame:
    """Store time-zone-aware columns in UTC (ADR-002).

    The database session returns timestamptz in the server's zone (e.g. "Asia/Calcutta", an alias
    that newer Linux tz databases no longer ship by default), and readers elsewhere must be able to
    resolve the zone name.
    """
    out = df.copy()
    for col in out.columns:
        if isinstance(out[col].dtype, pd.DatetimeTZDtype):
            out[col] = out[col].dt.tz_convert("UTC")
    return out


def write(out: Path = DEFAULT_OUT) -> dict:
    from aqi.api.texts import CREDITS, DISCLAIMER
    from aqi.db import get_engine
    from aqi.models import tracking
    from aqi.models.monitoring import report

    out.mkdir(parents=True, exist_ok=True)
    counts = {}
    with get_engine().connect() as conn:
        tables = {
            "predictions": predictions(conn),
            "observed": observed(conn),
            "attribution": attribution(conn),
            "fire_grid": fire_grid(conn),
            "path_wind": path_wind(conn),
            "whatif": whatif(conn),
            "shap_daily": shap_daily(conn),
            "weather_daily": weather_daily(conn),
            "fires_state_daily": fires_state_daily(conn),
            "drivers_daily": drivers_daily(conn),
            "forecast_eval": forecast_eval(conn),
            "forecast_log": forecast_log(conn),
            "events": events(conn),
        }
        grid = grid_points(conn)
        mon = report(conn)
        models = [
            dict(r._mapping)
            for r in conn.execute(
                text(
                    "SELECT horizon, run_id, model_name FROM ml.model_registry WHERE is_active "
                    "ORDER BY horizon"
                )
            )
        ]
    for name, df in tables.items():
        to_utc(df).to_parquet(out / f"{name}.parquet", index=False, compression="zstd")
        counts[name] = len(df)
    (out / "regions.geojson").write_text(json.dumps(regions()), encoding="utf-8")
    (out / "monitoring.json").write_text(json.dumps(mon, default=str), encoding="utf-8")
    (out / "grid_points.json").write_text(json.dumps(grid), encoding="utf-8")
    checks_md = PROJECT_ROOT / "reports" / "attribution_validation.md"
    (out / "checks.json").write_text(
        json.dumps(parse_checks(checks_md.read_text(encoding="utf-8")), indent=1), encoding="utf-8"
    )
    meta = {
        "schema_version": SCHEMA_VERSION,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_sha": tracking.git_sha(),
        "active_models": models,
        "rows": counts,
        "loso_mae": LOSO_MAE,
        "seasons": list(SEASONS),
        "disclaimer": DISCLAIMER,
        "credits": CREDITS,
        "contents": "Derived outputs only (ADR-011); no raw FIRMS, OpenAQ or Open-Meteo rows.",
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    size = sum(p.stat().st_size for p in out.iterdir())
    log.info("snapshot -> %s: %s, %.1f MB", out, counts, size / 1e6)
    if size / 1e6 > SIZE_BUDGET_MB:
        raise RuntimeError(f"snapshot is {size / 1e6:.1f} MB, over the {SIZE_BUDGET_MB} MB budget")
    return {"rows": counts, "mb": round(size / 1e6, 2)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    a = ap.parse_args(argv)
    write(a.out)
    return 0


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    sys.exit(main())
