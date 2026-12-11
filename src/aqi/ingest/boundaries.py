"""Tag raw.fire_points with country/state via point-in-polygon against ref.admin_areas."""

from __future__ import annotations

import logging

import geopandas as gpd
import pandas as pd
from shapely import wkt
from sqlalchemy import text

from aqi.db import get_engine, transaction

log = logging.getLogger(__name__)
OUTSIDE = "outside"  # marker for points in no polygon, so they are not re-processed


def assign_states(points: pd.DataFrame, areas: pd.DataFrame) -> pd.DataFrame:
    """points: lat, lon (+ keys). areas: country, state, geom_wkt. Adds country, state."""
    gp = gpd.GeoDataFrame(
        points, geometry=gpd.points_from_xy(points.lon, points.lat), crs="EPSG:4326"
    )
    ga = gpd.GeoDataFrame(
        areas[["country", "state"]],
        geometry=areas.geom_wkt.map(wkt.loads),
        crs="EPSG:4326",
    )
    j = gpd.sjoin(gp, ga, how="left", predicate="within")
    j = j[~j.index.duplicated(keep="first")]  # border points: keep first match
    out = pd.DataFrame(j.drop(columns=["geometry", "index_right"]))
    out["country"] = out["country"].fillna(OUTSIDE)
    out["state"] = out["state"].fillna(OUTSIDE)
    return out


def tag_untagged(batch: int = 200_000) -> int:
    """Tag all fire points with state IS NULL. Returns number of rows tagged."""
    with get_engine().connect() as conn:
        areas = pd.read_sql("SELECT country, state, geom_wkt FROM ref.admin_areas", conn)
    if areas.empty:
        raise RuntimeError("ref.admin_areas is empty; run scripts/load_ref.py first")
    total = 0
    while True:
        with get_engine().connect() as conn:
            pts = pd.read_sql(
                text(
                    "SELECT source, acq_ts_utc, lat, lon FROM raw.fire_points "
                    "WHERE state IS NULL LIMIT :n"
                ),
                conn,
                params={"n": batch},
            )
        if pts.empty:
            return total
        tagged = assign_states(pts, areas)
        with transaction() as conn:
            conn.exec_driver_sql(
                "CREATE TEMP TABLE tmp_tags (source text, acq_ts_utc timestamptz, "
                "lat double precision, lon double precision, country text, state text) "
                "ON COMMIT DROP"
            )
            tagged.to_sql(
                "tmp_tags", conn, if_exists="append", index=False, method="multi", chunksize=5000
            )
            conn.exec_driver_sql(
                "UPDATE raw.fire_points f SET country = t.country, state = t.state "
                "FROM tmp_tags t WHERE f.source = t.source AND f.acq_ts_utc = t.acq_ts_utc "
                "AND f.lat = t.lat AND f.lon = t.lon"
            )
        total += len(tagged)
        log.info("tagged %d fire points (total %d)", len(tagged), total)
