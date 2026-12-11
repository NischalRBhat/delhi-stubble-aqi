import numpy as np
import pandas as pd
import pytest

from aqi.constants import DELHI_LAT, DELHI_LON
from aqi.features import calendar, geo, met, persistence, transport
from aqi.features.config import FeatureConfig
from aqi.features.windows import issue_cutoff_utc, issue_key

LUDHIANA = (30.90, 75.85)


# -- 3.1 geo -------------------------------------------------------------------
def test_delhi_to_ludhiana_distance_and_bearing():
    d = geo.haversine_km(DELHI_LAT, DELHI_LON, *LUDHIANA)
    b = geo.initial_bearing_deg(DELHI_LAT, DELHI_LON, *LUDHIANA)
    assert 270 < d < 310  # PLAN: ~300 km
    assert 320 < b < 340  # PLAN: ~330 deg (north-west)


def test_bearing_cardinal_and_angular_diff():
    assert geo.initial_bearing_deg(0, 0, 1, 0) == pytest.approx(0)
    assert geo.initial_bearing_deg(0, 0, 0, 1) == pytest.approx(90)
    assert geo.angular_diff_deg(350, 10) == pytest.approx(20)
    assert geo.angular_diff_deg(90, 270) == pytest.approx(180)


def test_wind_from():
    # u>0 blows towards east => from west (270); v<0 blows south => from north (0)
    assert geo.wind_from_deg(5.0, 0.0) == pytest.approx(270)
    assert geo.wind_from_deg(0.0, -5.0) == pytest.approx(0)
    assert geo.wind_from_deg(3.0, -3.0) == pytest.approx(315)  # north-westerly


# -- windows -------------------------------------------------------------------
def test_issue_key_window_boundaries():
    # 17:59 IST on Nov 5 belongs to issue day Nov 5; 18:00 IST belongs to Nov 6
    ts = pd.Series(pd.to_datetime(["2021-11-05 12:29", "2021-11-05 12:30"], utc=True))
    k = issue_key(ts, 18)
    assert list(k) == [pd.Timestamp("2021-11-05"), pd.Timestamp("2021-11-06")]
    assert issue_cutoff_utc(pd.Timestamp("2021-11-05"), 18) == pd.Timestamp(
        "2021-11-05 12:30", tz="UTC"
    )


# -- 3.2 transport -------------------------------------------------------------
def _fires(points, day="2021-11-05", frp=100.0):
    """points: list of (lat, lon). Acquired 13:30 IST = 08:00 UTC on `day`."""
    ts = pd.Timestamp(f"{day} 08:00", tz="UTC")
    df = pd.DataFrame(
        {
            "source": "VIIRS_NOAA20_NRT",
            "acq_ts_utc": ts,
            "lat": [p[0] for p in points],
            "lon": [p[1] for p in points],
            "frp": frp,
            "confidence": "n",
            "state": "Punjab",
        }
    )
    return transport.prepare_fires(df)


def _wind(wd_from, ws=5.0, day="2021-11-05"):
    return pd.DataFrame({"wd_from": [wd_from], "ws100": [ws]}, index=[pd.Timestamp(day)])


IDX = pd.DatetimeIndex([pd.Timestamp("2021-11-05")])


def test_upwind_fire_weighted_downwind_zero():
    fp = _fires([LUDHIANA])  # bearing ~333 from Delhi
    up = transport.transport_load(fp, _wind(330), IDX)
    down = transport.transport_load(fp, _wind(150), IDX)
    assert up["fire_tw24"].iloc[0] > 0
    assert down["fire_tw24"].iloc[0] == 0
    assert up["fire_n_upwind"].iloc[0] == 1


def test_weight_decays_with_distance_and_tau():
    near = transport.transport_load(_fires([(29.6, 76.6)]), _wind(330), IDX)  # ~125 km NW
    far = transport.transport_load(_fires([(31.6, 75.0)]), _wind(330), IDX)  # ~390 km NW
    assert near["fire_tw24"].iloc[0] > far["fire_tw24"].iloc[0] > 0
    assert near["fire_tw12"].iloc[0] < near["fire_tw24"].iloc[0] < near["fire_tw48"].iloc[0]


def test_no_fires_with_wind_is_zero_not_nan():
    empty = _fires([LUDHIANA]).iloc[0:0]
    out = transport.transport_load(empty, _wind(330), IDX)
    assert out["fire_tw24"].iloc[0] == 0


def test_fire_window_uses_15h_cutoff():
    # 15:30 IST (10:00 UTC) on Nov 5 counts for Nov 6, 14:30 IST for Nov 5
    df = _fires([LUDHIANA, LUDHIANA])
    df["acq_ts_utc"] = pd.to_datetime(["2021-11-05 09:00", "2021-11-05 10:00"], utc=True)
    df = transport.prepare_fires(df.drop(columns=["family", "key", "dist_km", "bearing"]))
    assert list(df["key"]) == [pd.Timestamp("2021-11-05"), pd.Timestamp("2021-11-06")]


def test_activity_groups_and_outage():
    f = _fires([LUDHIANA, (29.0, 76.0)])
    f.loc[1, "state"] = "Haryana"
    idx = pd.DatetimeIndex([pd.Timestamp("2021-11-05"), pd.Timestamp("2021-11-06")])
    act = transport.fire_activity(transport.primary(f), idx)
    assert act.loc["2021-11-05", "fire_n"] == 2 and act.loc["2021-11-05", "fire_n_src"] == 2
    assert act.loc["2021-11-05", "fire_frp_punjab"] == 100 and act.loc["2021-11-06", "fire_n"] == 0
    # outage: 0 NOAA-20 on Nov 6 while SNPP sees 60
    snpp = _fires([LUDHIANA] * 60, day="2021-11-06")
    snpp["family"] = "VIIRS_SNPP"
    out = transport.outage_days(pd.concat([f, snpp]), idx)
    assert list(out) == [False, True]


# -- 3.3 persistence / met / calendar --------------------------------------------
def test_persistence_lags_and_rolling():
    days = pd.date_range("2021-11-01", periods=8)
    full = pd.Series([100, 110, 120, 130, 140, 150, 160, 170.0], index=days)
    part = pd.Series([999.0], index=[days[-1]])
    out = persistence.persistence_features(full, part, part, pd.DatetimeIndex([days[-1]]))
    r = out.iloc[0]
    assert r.pm_lag1 == 160 and r.pm_lag2 == 150 and r.pm_lag7 == 100
    assert r.pm_roll3 == 150 and r.pm_roll7 == 130 and r.pm_t0_partial == 999


def _wx_hours(start, n, grid="delhi", **vals):
    ts = pd.date_range(start, periods=n, freq="h", tz="UTC")
    base = {"u10": 1.0, "v10": -1.0, "ws10": 2.0, "u100": 3.0, "v100": -3.0, "ws100": 4.0,
            "t2m": 15.0, "rh": 80.0, "dewpoint": 10.0, "precip": 0.0, "blh": 300.0}  # fmt: skip
    base.update(vals)
    return pd.DataFrame({"grid_id": grid, "ts_utc": ts, **base})


def test_receptor_window_and_future_columns():
    # 48 h from 2021-11-04 12:30 UTC (= Nov 4 18:00 IST): exactly issue days Nov 5 and Nov 6
    wx = _wx_hours("2021-11-04 12:30", 48)
    idx = pd.DatetimeIndex([pd.Timestamp("2021-11-05")])
    r = met.receptor_features(wx, idx).iloc[0]
    assert r.met_n_hours == 24 and r.met_ws10 == 2.0 and r.met_dpd == 5.0
    assert r.met_blh_night_min == 300 and r.met_vent == pytest.approx(2.0 * 300)
    assert r.met_wd10_sin == pytest.approx(np.sin(np.radians(315)))
    fut = met.future_features(wx, idx, FeatureConfig(horizons=(1,)))
    assert all(c.startswith("fut_h1_") for c in fut.columns)


def test_path_wind_nw_share():
    wx = pd.concat([_wx_hours("2021-11-04 12:30", 24, g) for g in ("panipat", "karnal")])
    pw = met.path_wind(wx)
    assert pw.loc["2021-11-05", "wd_from"] == pytest.approx(315)
    assert pw.loc["2021-11-05", "nw_share"] == 1.0


def test_calendar():
    idx = pd.DatetimeIndex(pd.to_datetime(["2021-09-14", "2021-09-15", "2021-11-05", "2021-12-16"]))
    c = calendar.calendar_features(idx, pd.DatetimeIndex([pd.Timestamp("2021-11-04")]))
    assert list(c.cal_day_of_season) == [-1, 0, 51, 92]
    assert list(c.in_season) == [False, True, True, False]
    assert list(c.cal_diwali_window) == [False, False, True, False]
