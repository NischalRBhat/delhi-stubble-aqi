"""API tests (PLAN 6.1) against the local database; skipped when it is unreachable."""

import pytest
from fastapi.testclient import TestClient

from aqi.api.main import MAX_DAYS, app


@pytest.fixture(scope="module")
def client(db_conn):  # db_conn skips the module when PostgreSQL is down
    with TestClient(app) as c:
        yield c


def test_health(client):
    r = client.get("/health").json()
    assert r["status"] == "ok" and r["database"]
    assert sorted(m["horizon"] for m in r["active_models"]) == [1, 2, 3]
    assert "not an official" in r["disclaimer"]


def test_forecast_latest_has_three_ordered_horizons(client):
    r = client.get("/forecast")
    assert r.status_code == 200
    items = r.json()["items"]
    assert [i["horizon"] for i in items] == [1, 2, 3]
    for i in items:
        assert i["p10"] <= i["p50"] <= i["p90"]
        assert i["category"]["name"] in {"Good", "Satisfactory", "Moderate", "Poor",
                                         "Very Poor", "Severe"}  # fmt: skip


def test_forecast_missing_date_is_404(client):
    assert client.get("/forecast", params={"issue_date": "2019-11-01"}).status_code == 404


def test_forecast_series_and_range_limits(client):
    r = client.get("/forecast/series", params={"start": "2025-11-01", "end": "2025-11-10",
                                               "horizon": 2})  # fmt: skip
    rows = r.json()
    assert r.status_code == 200 and len(rows) == 10
    assert all(x["target_date"] >= "2025-11-01" for x in rows)
    bad = {"start": "2025-11-10", "end": "2025-11-01"}
    assert client.get("/forecast/series", params=bad).status_code == 422
    assert client.get("/observed", params={"start": "2020-01-01",
                                           "end": "2022-01-01"}).status_code == 422  # fmt: skip
    assert MAX_DAYS >= 366


def test_attribution_validated_variant_by_default(client):
    r = client.get("/attribution", params={"start": "2021-11-01", "end": "2021-11-07"}).json()
    assert r["variant"] == "pm_lags" and r["validated"]
    assert len(r["days"]) == 7
    for d in r["days"]:
        if d["stubble_share"] is not None:
            assert 0 <= d["share_lo"] <= d["share_hi"] <= 1
    m = client.get("/attribution", params={"start": "2021-11-01", "end": "2021-11-07",
                                           "variant": "main"}).json()  # fmt: skip
    assert not m["validated"]


def test_observed_has_categories(client):
    rows = client.get("/observed", params={"start": "2025-11-01", "end": "2025-11-05"}).json()
    assert rows and all(r["category"] is not None and r["n_sites"] >= 10 for r in rows)


def test_fires_is_derived_grid_without_raw_fields(client):
    r = client.get("/fires", params={"date": "2021-11-05"}).json()
    assert r["type"] == "FeatureCollection" and r["features"]
    props = r["features"][0]["properties"]
    assert set(props) == {"n", "frp_sum"}  # no raw columns (ADR-009)
    lon, lat = r["features"][0]["geometry"]["coordinates"]
    assert abs((lon - 0.05) / 0.1 - round((lon - 0.05) / 0.1)) < 1e-6  # cell centre
    assert r["properties"]["n_detections"] >= len(r["features"])
    assert r["properties"]["path_wind"] is not None
    hi = client.get("/fires", params={"date": "2021-11-05", "min_confidence": "h"}).json()
    assert hi["properties"]["n_detections"] < r["properties"]["n_detections"]


def test_regions(client):
    r = client.get("/regions").json()
    states = {f["properties"]["state"] for f in r["features"]}
    assert {"Punjab", "Haryana", "Delhi"} <= states


def test_whatif_monotone_between_actual_and_nofire(client):
    vals = [client.get("/whatif", params={"date": "2021-11-05", "reduction_pct": p}).json()
            for p in (0, 50, 100)]  # fmt: skip
    assert vals[0]["pm25_scenario"] == pytest.approx(vals[0]["pm25_pred"])
    assert vals[2]["pm25_scenario"] == pytest.approx(vals[2]["pm25_nofire"])
    assert vals[0]["pm25_scenario"] >= vals[1]["pm25_scenario"] >= vals[2]["pm25_scenario"]
    assert client.get("/whatif", params={"date": "2021-11-05",
                                         "reduction_pct": 150}).status_code == 422  # fmt: skip


def test_openapi_docs_render(client):
    spec = client.get("/openapi.json").json()
    assert {"/health", "/forecast", "/attribution", "/fires", "/observed"} <= set(spec["paths"])
    assert client.get("/docs").status_code == 200


def test_monitoring_reports_freshness_and_rolling_mae(client):
    r = client.get("/monitoring")
    assert r.status_code == 200
    m = r.json()
    names = {f["name"] for f in m["freshness"]}
    assert {"fires", "air_quality", "features", "predictions"} <= names
    for side in ("live", "retrospective"):
        assert [h["horizon"] for h in m[side]["horizons"]] == [1, 2, 3]
        for h in m[side]["horizons"]:
            assert h["threshold"] == pytest.approx(1.3 * h["loso_mae"], abs=0.02)
    assert m["retrospective"]["n_scored"] > 0
    assert len(m["drift"]["features"]) == 10
    assert isinstance(m["retrain_flag"], bool)
