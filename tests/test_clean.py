from datetime import date

import pandas as pd

from aqi.clean import aq_qc, daily
from aqi.clean.__main__ import _bounds


def hourly(values, start="2021-11-01 00:30", sensor=1, location=10, freq="h", param="pm25"):
    ts = pd.date_range(start, periods=len(values), freq=freq, tz="UTC")
    return pd.DataFrame(
        {
            "sensor_id": sensor,
            "location_id": location,
            "parameter": param,
            "ts_utc": ts,
            "value": [float(v) if v is not None else None for v in values],
        }
    )


# -- QC rules ------------------------------------------------------------------
def test_overlap_keeps_one_reading_per_ist_hour():
    # UTC 00:00 00:30 01:00 01:30 = IST 05:30 06:00 06:30 07:00
    both = hourly([1, 2, 3, 4], start="2021-11-01 00:00", freq="30min")
    only00 = hourly([5, 6], start="2021-11-03 00:00", sensor=2)  # AirNow-style, :00 only
    df = pd.concat([both, only00], ignore_index=True)
    m = aq_qc.overlap_mask(df)
    # IST 05:30 has no hour-aligned partner -> kept; IST 06:30 duplicates hour 06 -> set aside
    assert list(m) == [False, False, True, False, False, False]


def test_range_and_sentinel():
    v = pd.Series([-1, 0, 5, 999, 985, 1000, 1001, None])
    assert list(aq_qc.range_mask(v)) == [True, True, False, False, False, False, True, True]
    assert list(aq_qc.sentinel_mask(v)) == [False, False, False, True, True, False, False, False]


def test_flatline_needs_four_consecutive_hours():
    df = hourly([50, 80, 80, 80, 80, 90, 70, 70, 70, 60])
    assert list(aq_qc.flatline_mask(df)) == [False, True, True, True, True] + [False] * 5


def test_flatline_broken_by_gap():
    df = hourly([80, 80, 80, 80])
    df.loc[2:, "ts_utc"] += pd.Timedelta(hours=3)  # 2 h + gap + 2 h
    assert not aq_qc.flatline_mask(df).any()


def test_spike_isolated_flagged_sustained_kept():
    base = [100] * 12
    iso = hourly(base[:6] + [900] + base[6:])
    assert aq_qc.spike_mask(iso).sum() == 1
    assert aq_qc.spike_mask(iso).iloc[6]
    sustained = hourly(base[:6] + [900, 950] + base[6:])  # e.g. Diwali night
    assert not aq_qc.spike_mask(sustained).any()


def test_pm25_gt_pm10():
    pm25 = hourly([50, 300])
    pm10 = hourly([100, 200], sensor=2, param="pm10")
    df = pd.concat([pm25, pm10], ignore_index=True)
    assert list(aq_qc.pm25_gt_pm10_mask(df)) == [False, True, False, False]
    assert not aq_qc.pm25_gt_pm10_mask(pm25).any()  # no pm10 -> not applicable


def test_qc_flags_combines_bits_and_counts():
    df = hourly([100, -5, 999, 100, 100, 100, 100, 120])
    f = aq_qc.qc_flags(df)
    assert f.iloc[1] == aq_qc.RANGE and f.iloc[2] == aq_qc.SENTINEL
    assert (f.iloc[3:7] == aq_qc.FLATLINE).all() and f.iloc[7] == 0
    c = aq_qc.flag_counts(f)
    assert c["range"] == 1 and c["sentinel"] == 1 and c["flatline"] == 4


# -- daily ---------------------------------------------------------------------
def test_site_key_merges_mirrors_but_not_agencies():
    assert daily.site_key("R K Puram, New Delhi - DPCC") == daily.site_key(
        "R K Puram, Delhi - DPCC"
    )
    assert daily.site_key("Sector- 16A, Faridabad - HSPCB") == daily.site_key(
        "Sector16A, Faridabad - HSPCB"
    )
    assert daily.site_key("Pusa, New Delhi - IMD") != daily.site_key("Pusa, Delhi - DPCC")


def test_station_daily_uses_ist_day_and_validity():
    # 20 hours starting 18:30 UTC = 00:00 IST -> all on one IST day
    h = hourly([100] * 20, start="2021-11-01 18:30")
    h["qc_flags"] = 0
    h.loc[0, "qc_flags"] = aq_qc.RANGE
    st = pd.DataFrame({"location_id": [10], "name": ["ITO, Delhi - CPCB"], "provider": ["CPCB"]})
    sd = daily.station_daily(h, st)
    assert len(sd) == 1
    r = sd.iloc[0]
    assert r.date_ist == date(2021, 11, 2) and r.n_hours == 19 and r.n_flagged == 1 and r.is_valid
    assert r.site_key == "ito|cpcb"


def _sd(rows):
    return pd.DataFrame(
        rows, columns=["site_key", "location_id", "provider", "date_ist", "mean", "n_hours"]
    ).assign(parameter="pm25", is_valid=lambda d: d["n_hours"] >= daily.MIN_HOURS)


def test_pick_site_days_prefers_cpcb_and_counts_site_once():
    d = date(2021, 11, 5)
    sd = _sd(
        [
            ("ito|cpcb", 1, "caaqm", d, 400.0, 24),
            ("ito|cpcb", 2, "CPCB", d, 300.0, 20),
            ("rk|dpcc", 3, "CPCB", d, 200.0, 10),  # invalid (<18 h)
        ]
    )
    p = daily.pick_site_days(sd)
    assert list(p["location_id"]) == [2]


def test_delhi_daily_median_and_validity():
    d = date(2021, 11, 5)
    rows = [(f"s{i}|x", i, "CPCB", d, float(100 + 10 * i), 24) for i in range(10)]
    dd = daily.delhi_daily(_sd(rows))
    r = dd.iloc[0]
    assert r.n_stations == 10 and r.is_valid and r.pm25 == 145.0
    dd2 = daily.delhi_daily(_sd(rows[:9]))
    assert not dd2.iloc[0].is_valid


def test_bounds_cover_ist_days():
    b = _bounds(date(2021, 11, 1), date(2021, 11, 1))
    assert b["a"] == pd.Timestamp("2021-10-31 18:30", tz="UTC")
    assert b["b"] == pd.Timestamp("2021-11-01 18:30", tz="UTC")


# -- EDA helpers -----------------------------------------------------------------
def test_wind_from_direction_convention():
    from aqi.eda import wind_from_deg

    # wind blowing towards south (v<0) comes from north; towards east (u>0) comes from west
    d = wind_from_deg(pd.Series([0.0, 5.0, -3.0]), pd.Series([-5.0, 0.0, 3.0]))
    assert list(d.round()) == [0.0, 270.0, 135.0]


def test_day_of_season():
    from aqi.eda import day_of_season, season_mask

    d = pd.Series(pd.to_datetime(["2021-09-15", "2021-11-01", "2021-12-16"]))
    assert list(day_of_season(d)) == [0, 47, 92]
    assert list(season_mask(d)) == [True, True, False]
