"""FastAPI service (PLAN 6.1, ADR-009). Read-only; serves only our own derived outputs.

uv run uvicorn aqi.api.main:app --port 8000      # docs at http://127.0.0.1:8000/docs
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, time, timedelta, timezone
from functools import lru_cache
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy import Connection, Engine, text

from aqi import naqi
from aqi.api import schemas as s
from aqi.api.texts import ATTRIBUTION_NOTES, CREDITS, DISCLAIMER, WHATIF_NOTE

IST = timezone(timedelta(hours=5, minutes=30))
MAX_DAYS = 400  # longest date range per request
MAX_CELLS = 5000
FIRE_SOURCES = ("VIIRS_NOAA20_SP", "VIIRS_NOAA20_NRT")  # ADR-006 family; SP preferred per day
CONFIDENCE = {"l": ["l", "n", "h"], "n": ["n", "h"], "h": ["h"]}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Warm the slow caches (what-if model, region outlines) so first requests are fast."""
    try:
        _whatif_model()
        _regions_geojson()
    except Exception:  # noqa: BLE001 - endpoints report their own errors later
        pass
    yield


app = FastAPI(
    lifespan=lifespan,
    title="Delhi stubble-burning & PM2.5 API",
    version="0.6.0",
    description=f"{DISCLAIMER}\n\n{CREDITS}",
)


@lru_cache(maxsize=1)
def engine() -> Engine:
    from aqi.db import get_engine

    return get_engine()


def get_conn() -> Iterator[Connection]:
    with engine().connect() as conn:
        yield conn


Conn = Annotated[Connection, Depends(get_conn)]


def check_range(start: date, end: date) -> None:
    if end < start:
        raise HTTPException(422, "end must not be before start")
    if (end - start).days + 1 > MAX_DAYS:
        raise HTTPException(422, f"at most {MAX_DAYS} days per request")


def cat(pm25: float | None) -> s.Category | None:
    c = naqi.category(pm25)
    return s.Category(name=c.name, colour=c.colour, text=c.text) if c else None


def active_models(conn: Connection) -> list[s.ActiveModel]:
    rows = conn.execute(text("SELECT horizon, run_id, model_name FROM ml.model_registry "
                             "WHERE is_active ORDER BY horizon")).all()  # fmt: skip
    return [s.ActiveModel(horizon=r.horizon, run_id=r.run_id, model_name=r.model_name)
            for r in rows]  # fmt: skip


# ---------------------------------------------------------------- endpoints


@app.get("/health", response_model=s.Health)
def health() -> s.Health:
    try:
        with engine().connect() as conn:
            models = active_models(conn)
            r = conn.execute(text("""
                SELECT (SELECT max(p.issue_date) FROM ml.predictions p
                        JOIN ml.model_registry m ON m.run_id = p.run_id
                         AND m.horizon = p.horizon AND m.is_active) AS issue,
                       (SELECT max(date_ist) FROM features.daily) AS feat,
                       (SELECT max(date_ist) FROM ml.attribution_daily) AS attr
            """)).one()  # fmt: skip
    except Exception:  # noqa: BLE001 - health must answer even when the database is down
        return s.Health(status="degraded", database=False, active_models=[],
                        disclaimer=DISCLAIMER)  # fmt: skip
    return s.Health(status="ok", database=True, active_models=models, latest_issue_date=r.issue,
                    latest_features_date=r.feat, latest_attribution_date=r.attr,
                    disclaimer=DISCLAIMER)  # fmt: skip


@app.get("/forecast", response_model=s.Forecast)
def forecast(conn: Conn, issue_date: date | None = None) -> s.Forecast:
    """h = 1-3 forecasts of the active models for one issue day (default: the latest)."""
    rows = conn.execute(text("""
        WITH p AS (
            SELECT p.* FROM ml.predictions p
            JOIN ml.model_registry m ON m.run_id = p.run_id AND m.horizon = p.horizon
             AND m.is_active
        )
        SELECT * FROM p
        WHERE issue_date = COALESCE(CAST(:d AS date), (SELECT max(issue_date) FROM p))
        ORDER BY horizon
    """), {"d": issue_date}).all()  # fmt: skip
    if not rows:
        raise HTTPException(404, "no forecast for this issue date")
    items = [s.ForecastItem(horizon=r.horizon, target_date=r.target_date, p10=r.p10, p50=r.p50,
                            p90=r.p90, p_severe=r.p_severe, alert=r.alert, category=cat(r.p50))
             for r in rows]  # fmt: skip
    return s.Forecast(issue_date=rows[0].issue_date, run_id=rows[0].run_id, items=items)


@app.get("/forecast/series", response_model=list[s.ForecastPoint])
def forecast_series(
    conn: Conn, start: date, end: date, horizon: Annotated[int, Query(ge=1, le=3)] = 1
) -> list[s.ForecastPoint]:
    """Forecasts by target day with the observed value (season explorer)."""
    check_range(start, end)
    rows = conn.execute(text("""
        SELECT p.issue_date, p.target_date, p.p10, p.p50, p.p90, p.alert,
               CASE WHEN d.is_valid THEN d.pm25 END AS observed
        FROM ml.predictions p
        JOIN ml.model_registry m ON m.run_id = p.run_id AND m.horizon = p.horizon AND m.is_active
        LEFT JOIN clean.delhi_daily d ON d.date_ist = p.target_date
        WHERE p.horizon = :h AND p.target_date BETWEEN :a AND :b
        ORDER BY p.target_date
    """), {"h": horizon, "a": start, "b": end}).all()  # fmt: skip
    return [s.ForecastPoint(**r._mapping) for r in rows]


@app.get("/attribution", response_model=s.Attribution)
def attribution(conn: Conn, start: date, end: date,
                variant: Literal["pm_lags", "main"] = "pm_lags") -> s.Attribution:  # fmt: skip
    """Daily stubble share with 90% bands (ADR-008). `pm_lags` is the validated, conservative
    variant; `main` failed two validity checks and is an unvalidated upper bound."""
    check_range(start, end)
    rows = conn.execute(text("""
        SELECT date_ist AS date, season, pm25_obs, pm25_pred, pm25_nofire, fire_ugm3,
               stubble_share, share_lo, share_hi
        FROM ml.attribution_daily WHERE variant = :v AND date_ist BETWEEN :a AND :b
        ORDER BY date_ist
    """), {"v": variant, "a": start, "b": end}).all()  # fmt: skip
    note = ATTRIBUTION_NOTES[variant]
    return s.Attribution(variant=variant, validated=variant == "pm_lags", note=note,
                         days=[s.AttributionDay(**r._mapping) for r in rows])  # fmt: skip


@app.get("/observed", response_model=list[s.ObservedDay])
def observed(conn: Conn, start: date, end: date) -> list[s.ObservedDay]:
    """Delhi daily PM2.5: median over valid sites (our derived series, not station rows)."""
    check_range(start, end)
    rows = conn.execute(text("""
        SELECT date_ist, pm25, p25, p75, n_stations FROM clean.delhi_daily
        WHERE is_valid AND date_ist BETWEEN :a AND :b ORDER BY date_ist
    """), {"a": start, "b": end}).all()  # fmt: skip
    return [s.ObservedDay(date=r.date_ist, pm25=r.pm25, p25=r.p25, p75=r.p75,
                          n_sites=r.n_stations, category=cat(r.pm25)) for r in rows]  # fmt: skip


@app.get("/fires")
def fires(conn: Conn, date: date,
          min_confidence: Literal["l", "n", "h"] = "n",
          cell: Annotated[float, Query(ge=0.05, le=1.0)] = 0.1) -> dict:  # fmt: skip
    """Derived fire grid (ADR-009): VIIRS NOAA-20 detections per IST day, aggregated to cells
    of `cell` degrees, with count and total FRP (MW), as GeoJSON points at cell centres. Also
    the day's path wind (Panipat-Karnal-Ambala, 100 m) from our features."""
    t0 = datetime.combine(date, time(0), IST).astimezone(UTC)
    rows = conn.execute(text("""
        SELECT floor(lat / :c) * :c + :c / 2 AS lat, floor(lon / :c) * :c + :c / 2 AS lon,
               count(*) AS n, sum(frp) AS frp_sum
        FROM raw.fire_points f
        WHERE f.source = ANY(:src) AND f.acq_ts_utc >= :t0 AND f.acq_ts_utc < :t1
          AND f.confidence = ANY(:conf)
          AND (f.source = :sp OR NOT EXISTS (
                SELECT 1 FROM raw.fire_points x WHERE x.source = :sp
                AND x.acq_ts_utc >= :t0 AND x.acq_ts_utc < :t1))
        GROUP BY 1, 2 ORDER BY n DESC LIMIT :cap
    """), {"c": cell, "src": list(FIRE_SOURCES), "t0": t0, "t1": t0 + timedelta(days=1),
           "conf": CONFIDENCE[min_confidence], "sp": FIRE_SOURCES[0],
           "cap": MAX_CELLS}).all()  # fmt: skip
    w = conn.execute(text(
        "SELECT (features->>'path_u100')::float AS u, (features->>'path_v100')::float AS v "
        "FROM features.daily WHERE date_ist = :d"), {"d": date}).one_or_none()  # fmt: skip
    wind = None
    if w and w.u is not None and w.v is not None:
        wind = {"u100": w.u, "v100": w.v, "speed": math.hypot(w.u, w.v),
                "from_deg": (math.degrees(math.atan2(-w.u, -w.v)) + 360) % 360}  # fmt: skip
    feats = [{"type": "Feature",
              "geometry": {"type": "Point", "coordinates": [round(r.lon, 4), round(r.lat, 4)]},
              "properties": {"n": r.n, "frp_sum": round(float(r.frp_sum or 0), 1)}}
             for r in rows]  # fmt: skip
    return {"type": "FeatureCollection", "features": feats,
            "properties": {"date": date.isoformat(), "cell_deg": cell,
                           "min_confidence": min_confidence, "n_cells": len(feats),
                           "n_detections": int(sum(r.n for r in rows)), "path_wind": wind,
                           "truncated": len(feats) == MAX_CELLS,
                           "source": "Derived from NASA FIRMS VIIRS NOAA-20"}}  # fmt: skip


@lru_cache(maxsize=1)
def _regions_geojson() -> dict:
    from shapely import wkt
    from shapely.geometry import mapping

    with engine().connect() as conn:
        rows = conn.execute(text("SELECT country, state, geom_wkt FROM ref.admin_areas")).all()
    feats = [{"type": "Feature",
              "geometry": mapping(wkt.loads(r.geom_wkt).simplify(0.02, preserve_topology=True)),
              "properties": {"country": r.country, "state": r.state}} for r in rows]  # fmt: skip
    return {
        "type": "FeatureCollection",
        "features": feats,
        "properties": {"source": "Made with Natural Earth (admin-1, simplified)"},
    }


@app.get("/regions")
def regions() -> dict:
    """State outlines around the study area (Natural Earth, simplified) for maps."""
    return _regions_geojson()


@app.get("/whatif", response_model=s.WhatIf)
def whatif(conn: Conn, date: date,
           reduction_pct: Annotated[float, Query(ge=0, le=100)] = 50.0) -> s.WhatIf:  # fmt: skip
    """Re-predict one day's PM2.5 with fires reduced by `reduction_pct` (towards the
    early-September 'no burning' level), using the validated attribution nowcast."""
    from aqi.models.whatif import frame_for

    model = _whatif_model()
    x = frame_for(conn, date, date)
    if x.empty:
        raise HTTPException(404, "no features for this date")
    r = model.scenario(x, reduction_pct / 100).iloc[0]

    def f(v):
        return None if v != v else float(v)  # NaN -> None

    return s.WhatIf(date=date, reduction_pct=reduction_pct, pm25_pred=float(r.pm25_pred),
                    pm25_scenario=f(r.pm25_scenario), pm25_nofire=f(r.pm25_nofire),
                    note=WHATIF_NOTE)  # fmt: skip


@app.get("/monitoring")
def monitoring(conn: Conn) -> dict:
    """Model health (PLAN 7.3): input freshness, last refresh run, realised rolling 7-day MAE
    (live forecasts as issued, and the retrospective out-of-sample series kept separate),
    feature drift (PSI with a no-drift noise floor) and the retrain trigger. Cached 10 min."""
    bucket = int(datetime.now(UTC).timestamp() // 600)
    return _monitoring_report(bucket, conn)


_MON_CACHE: dict[int, dict] = {}


def _monitoring_report(bucket: int, conn: Connection) -> dict:
    if bucket not in _MON_CACHE:
        from aqi.models.monitoring import report

        _MON_CACHE.clear()
        _MON_CACHE[bucket] = report(conn)
    return _MON_CACHE[bucket]


@lru_cache(maxsize=1)
def _whatif_model():
    from aqi.models.whatif import MODEL_FILE, WhatIfModel

    if not MODEL_FILE.exists():
        raise HTTPException(503, "what-if model missing: run `python -m aqi.models.whatif`")
    return WhatIfModel.load()
