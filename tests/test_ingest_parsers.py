import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from aqi.ingest import boundaries, firms, openaq, weather

FIX = Path(__file__).parent / "fixtures"


# -- weather -------------------------------------------------------------------
def test_wind_components_meteorological_convention():
    u, v = weather.wind_components(pd.Series([10.0, 10.0]), pd.Series([0.0, 270.0]))
    # from north -> blows southward (v<0); from west -> blows eastward (u>0)
    assert np.allclose([u[0], v[0]], [0, -10], atol=1e-9)
    assert np.allclose([u[1], v[1]], [10, 0], atol=1e-9)


def test_weather_parse_real_fixture():
    payload = json.loads((FIX / "openmeteo_era5_2pts_3h.json").read_text())
    df = weather.parse(payload, ["delhi", "ludhiana"])
    assert len(df) == 6
    assert set(df.grid_id) == {"delhi", "ludhiana"}
    assert str(df.ts_utc.dt.tz) == "UTC"
    assert df["blh"].notna().all()
    assert {"u10", "v10", "u100", "v100"} <= set(df.columns)


def test_weather_parse_rejects_location_count_mismatch():
    payload = json.loads((FIX / "openmeteo_era5_2pts_3h.json").read_text())
    with pytest.raises(ValueError):
        weather.parse(payload, ["delhi"])


# -- FIRMS ---------------------------------------------------------------------
# Column layout per FIRMS VIIRS CSV docs; replace with a trimmed real response once a key exists.
VIIRS_CSV = (
    "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,"
    "confidence,version,bright_ti5,frp,daynight\n"
    "30.5,75.5,330.1,0.4,0.37,2023-11-01,832,N20,VIIRS,n,2.0NRT,290.2,5.1,D\n"
    "30.6,75.6,301.0,0.4,0.37,2023-11-01,2045,N20,VIIRS,h,2.0NRT,280.0,1.2,N\n"
)


def test_firms_parse_viirs():
    df = firms.parse(VIIRS_CSV, "VIIRS_NOAA20_NRT")
    assert len(df) == 2
    assert df.acq_ts_utc.iloc[0] == pd.Timestamp("2023-11-01 08:32", tz="UTC")
    assert df.acq_ts_utc.iloc[1] == pd.Timestamp("2023-11-01 20:45", tz="UTC")
    assert list(df.confidence) == ["n", "h"]
    assert (df.source == "VIIRS_NOAA20_NRT").all()


@pytest.mark.parametrize(
    ("fixture", "product"),
    [("firms_viirs_3rows.csv", "VIIRS_NOAA20_SP"), ("firms_modis_3rows.csv", "MODIS_SP")],
)
def test_firms_parse_real_fixtures(fixture, product):
    df = firms.parse((FIX / fixture).read_text(encoding="utf-8"), product)
    assert len(df) == 3
    assert str(df.acq_ts_utc.dt.tz) == "UTC"
    assert df.lat.between(27.5, 32.5).all() and df.lon.between(73.5, 78.5).all()
    assert set(df.confidence.dropna()) <= {"l", "n", "h"}
    assert (df.frp >= 0).all()


def test_openaq_parse_locations_real_fixture():
    res = json.loads((FIX / "openaq_location_1.json").read_text(encoding="utf-8"))
    st, se = openaq.parse_locations(res)
    assert len(st) == 1 and st.distance_km.iloc[0] <= 25
    assert set(se.parameter) <= {"pm25", "pm10"} and len(se) >= 1


def test_firms_invalid_key_message_raises():
    with pytest.raises(RuntimeError):
        firms.parse("Invalid MAP_KEY.", "VIIRS_NOAA20_SP")


def test_firms_modis_confidence_mapping():
    c = firms._confidence(pd.Series(["10", "50", "95"]), "MODIS_SP")
    assert list(c) == ["l", "n", "h"]


def test_firms_plan_prefers_sp_then_nrt():
    avail = pd.DataFrame(
        {
            "data_id": ["VIIRS_NOAA20_SP", "VIIRS_NOAA20_NRT", "VIIRS_NOAA21_NRT"],
            "min_date": [date(2018, 4, 1), date(2023, 1, 1), date(2024, 1, 17)],
            "max_date": [date(2024, 6, 30), date(2026, 12, 1), date(2026, 12, 1)],
        }
    )
    plan = firms.plan_products(avail, date(2024, 1, 1), date(2024, 12, 31))
    assert ("VIIRS_NOAA20_SP", date(2024, 1, 1), date(2024, 6, 30)) in plan
    assert ("VIIRS_NOAA20_NRT", date(2024, 7, 1), date(2024, 12, 31)) in plan
    assert ("VIIRS_NOAA21_NRT", date(2024, 1, 17), date(2024, 12, 31)) in plan


# -- boundaries ----------------------------------------------------------------
def test_assign_states_point_in_polygon():
    areas = pd.DataFrame(
        {
            "country": ["India", "India"],
            "state": ["A", "B"],
            "geom_wkt": [
                "POLYGON ((0 0, 1 0, 1 1, 0 1, 0 0))",
                "POLYGON ((1 0, 2 0, 2 1, 1 1, 1 0))",
            ],
        }
    )
    pts = pd.DataFrame({"lat": [0.5, 0.5, 5.0], "lon": [0.5, 1.5, 5.0]})
    out = boundaries.assign_states(pts, areas)
    assert list(out.state) == ["A", "B", boundaries.OUTSIDE]
    assert len(out) == 3


# -- OpenAQ --------------------------------------------------------------------
# Shapes follow the OpenAQ v3 docs; replace with a trimmed real response once a key exists.
def test_openaq_parse_locations_keeps_pm_sensors_only():
    res = [
        {
            "id": 1,
            "name": "Anand Vihar",
            "coordinates": {"latitude": 28.65, "longitude": 77.32},
            "provider": {"name": "CPCB"},
            "owner": {"name": "CPCB"},
            "timezone": "Asia/Kolkata",
            "datetimeFirst": {"utc": "2018-01-01T00:00:00Z"},
            "datetimeLast": {"utc": "2026-12-01T00:00:00Z"},
            "sensors": [
                {"id": 10, "parameter": {"name": "pm25", "units": "µg/m³"}},
                {"id": 11, "parameter": {"name": "no2", "units": "µg/m³"}},
            ],
        },
        {"id": 2, "name": "O3 only", "sensors": [{"id": 20, "parameter": {"name": "o3"}}]},
    ]
    st, se = openaq.parse_locations(res)
    assert list(st.location_id) == [1]
    assert list(se.sensor_id) == [10]
    assert 10 < st.distance_km.iloc[0] < 15


def test_openaq_parse_hours():
    res = [
        {
            "value": 250.5,
            "period": {
                "datetimeFrom": {"utc": "2023-11-01T00:00:00Z"},
                "datetimeTo": {"utc": "2023-11-01T01:00:00Z"},
            },
            "coverage": {"percentComplete": 100},
        }
    ]
    df = openaq.parse_hours(res, 10)
    assert df.ts_utc.iloc[0] == pd.Timestamp("2023-11-01", tz="UTC")
    assert df.value.iloc[0] == 250.5


def test_haversine_delhi_ludhiana():
    assert 270 < openaq.haversine_km(28.61, 77.21, 30.90, 75.85) < 300


def test_openaq_parse_sensor_range():
    r = openaq.parse_sensor(
        {
            "id": 35,
            "datetimeFirst": {"utc": "2016-02-05T00:00:00Z"},
            "datetimeLast": {"utc": "2018-02-20T00:00:00Z"},
        }
    )
    assert r == {
        "sensor_id": 35,
        "first_ts_utc": "2016-02-05T00:00:00Z",
        "last_ts_utc": "2018-02-20T00:00:00Z",
    }
