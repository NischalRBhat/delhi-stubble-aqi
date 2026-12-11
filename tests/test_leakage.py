"""Leakage test (PLAN 3.5): features for issue day T must not change when every input observed at
or after T's issue time (18:00 IST) is removed. Declared future-met columns (fut_*) are exempt.

The synthetic test runs in CI (no database). The DB test repeats it on real data when available.
"""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from aqi.features.build import Inputs, build_features, future_columns, issue_cutoff


def _synthetic_inputs(seed: int = 0) -> Inputs:
    rng = np.random.default_rng(seed)
    hours = pd.date_range("2021-10-20", "2021-11-20", freq="h", tz="UTC")
    n_loc = 12
    stations = pd.DataFrame(
        {
            "location_id": range(n_loc),
            "name": [f"Site{i}, Delhi - CPCB" for i in range(n_loc)],
            "provider": "CPCB",
        }
    )
    aq = pd.concat(
        [
            pd.DataFrame(
                {
                    "sensor_id": i,
                    "location_id": i,
                    "parameter": "pm25",
                    "ts_utc": hours + pd.Timedelta(minutes=30),
                    "value": rng.gamma(4, 40, len(hours)),
                    "qc_flags": 0,
                }
            ).sample(frac=0.9, random_state=i)  # some missing hours
            for i in range(n_loc)
        ],
        ignore_index=True,
    )
    wx = pd.concat(
        [
            pd.DataFrame(
                {
                    "grid_id": g,
                    "ts_utc": hours,
                    **{c: rng.normal(0, 3, len(hours)) for c in ("u10", "v10", "u100", "v100")},
                    "ws10": rng.gamma(2, 1, len(hours)),
                    "ws100": rng.gamma(3, 1.5, len(hours)),
                    "t2m": rng.normal(18, 4, len(hours)),
                    "rh": rng.uniform(30, 95, len(hours)),
                    "dewpoint": rng.normal(10, 3, len(hours)),
                    "precip": rng.exponential(0.05, len(hours)),
                    "blh": rng.gamma(2, 200, len(hours)),
                }
            )
            for g in ("delhi", "panipat", "karnal", "ambala")
        ],
        ignore_index=True,
    )
    n_f = 4000
    fires = pd.DataFrame(
        {
            "source": rng.choice(["VIIRS_NOAA20_NRT", "VIIRS_SNPP_NRT"], n_f),
            "acq_ts_utc": hours[0] + pd.to_timedelta(rng.uniform(0, len(hours), n_f), unit="h"),
            "lat": rng.uniform(29, 32, n_f),
            "lon": rng.uniform(74, 77, n_f),
            "frp": rng.gamma(1.5, 5, n_f),
            "confidence": rng.choice(["l", "n", "h"], n_f),
            "state": rng.choice(["Punjab", "Haryana", "Rajasthan"], n_f),
        }
    )
    return Inputs(aq, stations, wx, fires, pd.DatetimeIndex([pd.Timestamp("2021-11-04")]))


def _assert_no_leak(inp: Inputs, days: list[date], full: pd.DataFrame) -> None:
    for d in days:
        t = pd.Timestamp(d)
        trunc = build_features(inp.truncate(issue_cutoff(t)), d, d)
        cols = [c for c in full.columns if c not in future_columns(full.columns)]
        a, b = full.loc[[t], cols], trunc.loc[[t], cols]
        pd.testing.assert_frame_equal(a, b, check_dtype=False, check_freq=False, atol=1e-9)


def test_no_leakage_synthetic():
    inp = _synthetic_inputs()
    start, end = date(2021, 10, 25), date(2021, 11, 15)
    full = build_features(inp, start, end)
    assert len(full) == 22 and full.index.is_unique
    # sanity: the truncation really removes data the full build used for T's future columns
    assert full["fut_h1_ws10"].notna().all()
    _assert_no_leak(inp, [date(2021, 10, 28), date(2021, 11, 4), date(2021, 11, 12)], full)


def test_truncation_changes_future_columns_only():
    inp = _synthetic_inputs(1)
    d = date(2021, 11, 5)
    full = build_features(inp, d, d)
    trunc = build_features(inp.truncate(issue_cutoff(pd.Timestamp(d))), d, d)
    fut = future_columns(full.columns)
    assert trunc[fut].isna().all(axis=None) and full[fut].notna().any(axis=None)


@pytest.mark.db
def test_no_leakage_real_data(db_conn):
    from aqi.features.build import load_inputs

    start, end = date(2021, 10, 1), date(2021, 11, 30)
    inp = load_inputs(db_conn, start, end)
    if inp.aq.empty:
        pytest.skip("no AQ data loaded")
    full = build_features(inp, start, end)
    _assert_no_leak(inp, [date(2021, 10, 20), date(2021, 11, 5), date(2021, 11, 12)], full)


def test_build_is_deterministic_under_row_order():
    from dataclasses import replace

    from aqi.features.build import table_hash

    inp = _synthetic_inputs(2)
    shuffled = replace(
        inp,
        aq=inp.aq.sample(frac=1, random_state=1),
        wx=inp.wx.sample(frac=1, random_state=2),
        fires=inp.fires.sample(frac=1, random_state=3),
    )
    a = build_features(inp, date(2021, 11, 1), date(2021, 11, 10))
    b = build_features(shuffled, date(2021, 11, 1), date(2021, 11, 10))
    assert table_hash(a) == table_hash(b)


def test_every_feature_is_catalogued_exactly_once():
    from aqi.features.catalog import match

    cols = build_features(_synthetic_inputs(3), date(2021, 11, 1), date(2021, 11, 3)).columns
    bad = {c: len(match(c)) for c in cols if len(match(c)) != 1}
    assert not bad, f"catalogue entries per column (want exactly 1): {bad}"
