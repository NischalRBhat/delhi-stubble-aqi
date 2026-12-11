"""Snapshot v2 exports (PLAN 10.2): pure helpers and the committed snapshot files."""

import json

import numpy as np
import pandas as pd
import pytest

from aqi import snapshot as sn
from aqi.config import PROJECT_ROOT

SNAP = PROJECT_ROOT / "sample_data" / "snapshot"
FORBIDDEN_COLUMNS = {"location_id", "sensor_id", "station_id", "station", "provider", "owner"}


def test_shap_group_mapping():
    assert sn.shap_group("fire_tw24") == "fires"
    assert sn.shap_group("pm_lag1") == "recent PM2.5"
    assert sn.shap_group("met_rh") == sn.shap_group("day_blh") == sn.shap_group("path_u100")
    assert sn.shap_group("cal_weekday") == "calendar"
    assert sn.shap_group("xyz_other") == "other"


def test_shap_waterfall_sums_to_prediction():
    phi = pd.Series({"fire_n": 0.3, "pm_lag1": -0.2, "met_rh": 0.1, "cal_weekday": 0.05})
    bias = np.log1p(100.0)
    steps = sn.shap_waterfall(phi, bias)
    assert [s["name"] for s in steps] == list(sn.SHAP_ORDER)
    total = np.expm1(bias) + sum(s["ugm3"] for s in steps)
    assert total == pytest.approx(np.expm1(bias + phi.sum()))


def test_parse_checks_reads_the_report():
    md = (PROJECT_ROOT / "reports" / "attribution_validation.md").read_text(encoding="utf-8")
    checks = sn.parse_checks(md)
    assert len(checks) == 4
    assert {c["pm_lags"]["verdict"] for c in checks} <= {"pass", "fail"}
    assert sum(c["pm_lags"]["verdict"] == "pass" for c in checks) == 3


def test_loso_constants_match_readme():
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    for model in ("lightgbm", "persistence"):
        v = sn.LOSO_MAE[model]
        assert f"| {v[1]} | {v[2]} | {v[3]} |" in readme


snapshot = pytest.mark.skipif(not (SNAP / "meta.json").exists(), reason="no snapshot")


@snapshot
def test_snapshot_meta_and_budget():
    meta = json.loads((SNAP / "meta.json").read_text(encoding="utf-8"))
    assert meta["schema_version"] == sn.SCHEMA_VERSION
    size = sum(p.stat().st_size for p in SNAP.iterdir()) / 1e6
    assert size < sn.SIZE_BUDGET_MB
    for name in meta["rows"]:
        assert (SNAP / f"{name}.parquet").exists()
    for name in ("checks.json", "grid_points.json", "regions.geojson", "monitoring.json"):
        assert (SNAP / name).exists()


@snapshot
def test_snapshot_has_no_station_level_or_raw_columns():
    for f in SNAP.glob("*.parquet"):
        cols = set(pd.read_parquet(f).columns)
        assert not cols & FORBIDDEN_COLUMNS, f.name


@snapshot
def test_forecast_eval_reproduces_the_holdout():
    fe = pd.read_parquet(SNAP / "forecast_eval.parquet")
    h1 = fe[(fe.season == 2025) & (fe.horizon == 1) & fe.in_report]
    assert len(h1) == 91
    assert (h1.p50 - h1.y).abs().mean() == pytest.approx(32.6, abs=0.05)
    assert (h1.persistence - h1.y).abs().mean() == pytest.approx(33.3, abs=0.05)
    x = fe[(fe.season == 2026) & (fe.horizon == 1) & fe.in_report]
    assert (x.p50 - x.y).abs().mean() == pytest.approx(23.2, abs=0.05)  # ADR-012 erratum value


@snapshot
def test_shap_daily_groups_close():
    sh = pd.read_parquet(SNAP / "shap_daily.parquet")
    g = sh[sh.kind == "group"].groupby("date")
    gap = (g.baseline_ugm3.first() + g.ugm3.sum() - g.pred_ugm3.first()).abs().max()
    assert gap < 0.01


def test_to_utc_converts_aware_columns():
    df = pd.DataFrame(
        {
            "issued_at": pd.to_datetime(["2026-12-10 18:30"]).tz_localize("Asia/Kolkata"),
            "day": pd.to_datetime(["2026-12-10"]),
        }
    )
    out = sn.to_utc(df)
    assert str(out["issued_at"].dt.tz) == "UTC"
    assert out["issued_at"].iloc[0] == pd.Timestamp("2026-12-10 13:00", tz="UTC")
    assert out["day"].dt.tz is None  # naive dates are left alone


def test_snapshot_timestamps_are_utc_or_naive():
    """Every time zone in the published snapshot must be UTC, so any platform can read it."""
    import pyarrow.parquet as pq

    for f in sorted(SNAP.glob("*.parquet")):
        for field in pq.read_schema(f):
            tz = getattr(field.type, "tz", None)
            assert tz in (None, "UTC"), f"{f.name}:{field.name} has tz={tz}"
