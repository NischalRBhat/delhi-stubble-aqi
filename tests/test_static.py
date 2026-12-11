"""Static snapshot backend (ADR-011): same answers as the API, and runs without a database."""

from pathlib import Path

import pytest

from aqi.static import NotFound, StaticBackend

ROOT = Path(__file__).parents[1]
SAMPLE = ROOT / "sample_data" / "snapshot"


def _approx(a, b):
    """Compare JSON-like values with float tolerance."""
    if isinstance(a, dict):
        assert set(a) == set(b), set(a) ^ set(b)
        for k in a:
            _approx(a[k], b[k])
    elif isinstance(a, list):
        assert len(a) == len(b)
        for x, y in zip(a, b, strict=True):
            _approx(x, y)
    elif isinstance(a, float) or isinstance(b, float):
        assert a == pytest.approx(b, rel=1e-6, abs=1e-6)
    else:
        assert a == b


# -- without a database: the committed sample snapshot ------------------------------
@pytest.fixture(scope="module")
def sample():
    if not (SAMPLE / "meta.json").exists():
        pytest.skip("sample_data/snapshot not built")
    return StaticBackend(SAMPLE)


def test_sample_snapshot_serves_every_dashboard_endpoint(sample):
    assert sample.get("/health")["database"] is False
    fc = sample.get("/forecast")
    assert [i["horizon"] for i in fc["items"]] == [1, 2, 3]
    assert sample.get("/observed", start="2021-11-01", end="2021-11-10")
    assert sample.get("/forecast/series", start="2025-11-01", end="2025-11-10", horizon=2)
    att = sample.get("/attribution", start="2021-10-15", end="2021-11-15")
    assert att["validated"] and att["days"]
    fires = sample.get("/fires", date="2021-11-05", min_confidence="n")
    assert fires["properties"]["n_detections"] > 0
    assert sample.get("/regions")["features"]
    w = sample.get("/whatif", date="2021-11-05", reduction_pct=50)
    assert w["pm25_scenario"] <= w["pm25_pred"] + 1e-9
    assert "freshness" in sample.get("/monitoring")
    with pytest.raises(NotFound):
        sample.get("/forecast", issue_date="2019-11-01")
    with pytest.raises(NotFound):
        sample.get("/whatif", date="2021-06-01", reduction_pct=50)  # off-season: not in snapshot


def test_sample_snapshot_holds_derived_outputs_only(sample):
    import pandas as pd

    meta = sample.meta
    assert "Derived outputs only" in meta["contents"]
    files = {p.name for p in SAMPLE.iterdir()}
    assert files == {
        "meta.json",
        "monitoring.json",
        "regions.geojson",
        "predictions.parquet",
        "observed.parquet",
        "attribution.parquet",
        "fire_grid.parquet",
        "path_wind.parquet",
        "whatif.parquet",
        # v2 (PLAN 10.2)
        "shap_daily.parquet",
        "weather_daily.parquet",
        "fires_state_daily.parquet",
        "drivers_daily.parquet",
        "forecast_eval.parquet",
        "forecast_log.parquet",
        "events.parquet",
        "checks.json",
        "grid_points.json",
    }
    fire = pd.read_parquet(SAMPLE / "fire_grid.parquet")
    # aggregated cells, not detections: no per-detection columns
    assert set(fire.columns) == {"date", "conf", "lat", "lon", "n", "frp_sum"}
    assert ((fire["lat"] * 100).round() % 10 == 5).all()  # 0.1° cell centres
    assert sum(p.stat().st_size for p in SAMPLE.iterdir()) < 5_000_000


# -- with the database: parity with the API -----------------------------------------
@pytest.fixture(scope="module")
def pair(db_conn):
    from fastapi.testclient import TestClient

    from aqi.api.main import app
    from aqi.snapshot import write

    out = ROOT / "tmp" / "test_snapshot"
    write(out)
    with TestClient(app) as c:
        yield c, StaticBackend(out)


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/forecast", {}),
        ("/forecast/series", {"start": "2025-11-01", "end": "2025-11-20", "horizon": 2}),
        ("/attribution", {"start": "2021-10-15", "end": "2021-11-15", "variant": "pm_lags"}),
        ("/attribution", {"start": "2025-10-15", "end": "2025-11-15", "variant": "main"}),
        ("/observed", {"start": "2021-10-01", "end": "2021-11-30"}),
        ("/whatif", {"date": "2021-11-05", "reduction_pct": 30}),
        ("/regions", {}),
    ],
)
def test_static_matches_api(pair, path, params):
    client, static = pair
    _approx(static.get(path, **params), client.get(path, params=params).json())


@pytest.mark.parametrize("conf", ["l", "n", "h"])
def test_static_fire_grid_matches_api(pair, conf):
    client, static = pair
    params = {"date": "2021-11-05", "min_confidence": conf}
    a, b = static.get("/fires", **params), client.get("/fires", params=params).json()

    def cells(g):
        return sorted(
            (f["geometry"]["coordinates"][0], f["geometry"]["coordinates"][1], f["properties"]["n"])
            for f in g["features"]
        )

    assert cells(a) == cells(b)
    _approx(a["properties"], b["properties"])
