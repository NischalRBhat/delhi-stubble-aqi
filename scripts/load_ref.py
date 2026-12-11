"""Load reference data into ref.*: grid points, events, admin-area polygons.

Usage: uv run python scripts/load_ref.py
Admin polygons: Natural Earth 10m admin-1 (public domain), cached in data/cache/naturalearth/.
"""

import logging
from datetime import timedelta

import geopandas as gpd
import pandas as pd
import requests
from shapely.geometry import box

from aqi.config import PROJECT_ROOT
from aqi.constants import STUDY_BBOX
from aqi.db import transaction
from aqi.ingest.base import upsert
from aqi.ingest.http import USER_AGENT

log = logging.getLogger("load_ref")
REF = PROJECT_ROOT / "data_ref"
NE_URL = "https://naciscdn.org/naturalearth/10m/cultural/ne_10m_admin_1_states_provinces.zip"
NE_DIR = PROJECT_ROOT / "data" / "cache" / "naturalearth"


def load_grid() -> pd.DataFrame:
    return pd.read_csv(REF / "grid_points.csv")


def load_events() -> pd.DataFrame:
    """Expand start/end ranges into one row per day."""
    ev = pd.read_csv(REF / "events.csv", parse_dates=["start_date", "end_date"])
    rows = []
    for r in ev.itertuples():
        d = r.start_date
        while d <= r.end_date:
            rows.append(
                {
                    "event_date": d.date(),
                    "event_type": r.event_type,
                    "description": r.description,
                    "verified": bool(r.verified),
                    "source_url": None if pd.isna(r.source_url) else r.source_url,
                }
            )
            d += timedelta(days=1)
    return pd.DataFrame(rows)


def load_admin_areas() -> pd.DataFrame:
    zip_path = NE_DIR / "ne_10m_admin_1_states_provinces.zip"
    if not zip_path.exists():
        NE_DIR.mkdir(parents=True, exist_ok=True)
        log.info("downloading Natural Earth admin-1 ...")
        resp = requests.get(NE_URL, headers={"User-Agent": USER_AGENT}, timeout=300)
        resp.raise_for_status()
        zip_path.write_bytes(resp.content)
    gdf = gpd.read_file(zip_path)
    w, s, e, n = STUDY_BBOX
    # buffer the bbox a little so border fires still get tagged
    gdf = gdf[gdf.intersects(box(w - 1, s - 1, e + 1, n + 1))].copy()
    gdf["geometry"] = gdf.geometry.make_valid()
    return pd.DataFrame(
        {
            "area_id": gdf["iso_3166_2"],
            "country": gdf["admin"],
            "state": gdf["name"],
            "geom_wkt": gdf.geometry.to_wkt(),
            "source": "Natural Earth 10m admin-1",
        }
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    grid, events, areas = load_grid(), load_events(), load_admin_areas()
    with transaction() as conn:
        n1 = upsert(conn, "ref.grid_points", grid, ["grid_id"])
        n2 = upsert(conn, "ref.events", events, ["event_date", "event_type"])
        n3 = upsert(conn, "ref.admin_areas", areas, ["area_id"])
    print(f"grid_points={n1} events={n2} admin_areas={n3}")
    print(
        "areas:", ", ".join(f"{a} ({c})" for a, c in zip(areas.state, areas.country, strict=True))
    )


if __name__ == "__main__":
    main()
