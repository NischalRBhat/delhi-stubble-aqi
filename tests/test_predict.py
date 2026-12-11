"""Saved final models reproduce the 4.11 holdout numbers (reports/results.md)."""

import pytest

from aqi.models import evaluate as ev
from aqi.models.predict import active_models, season_mae

RESULTS_MAE_2025 = {1: 32.6, 2: 38.2, 3: 40.9}  # reports/results.md, LightGBM, 2025 season


def test_saved_models_reproduce_holdout_mae(db_conn):
    models = active_models(db_conn)
    if not models:
        pytest.skip("no active models registered")
    full = ev.load_dataset(db_conn, include_holdout=True)
    got = season_mae(models, full)
    for h, v in RESULTS_MAE_2025.items():
        assert got[h] == pytest.approx(v, abs=0.05)
