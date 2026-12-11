"""Daily refresh (PLAN 7.1, ADR-010): live weather window, refresh window, forecast log."""

import importlib.util
import json
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pytest
from sqlalchemy import text

from aqi.ingest import weather, weather_live

FIX = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).parents[1]


def _refresh_module():
    spec = importlib.util.spec_from_file_location(
        "daily_refresh", ROOT / "scripts/daily_refresh.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# -- live weather ------------------------------------------------------------------
def _frame():
    # the forecast API returns the same JSON layout as the archive API (real ERA5 fixture)
    payload = json.loads((FIX / "openmeteo_era5_2pts_3h.json").read_text())
    return weather.parse(payload, ["delhi", "ludhiana"])  # 2023-11-01 00..02 UTC, 2 points


def test_past_days_reaches_back_to_start_and_respects_api_limit():
    assert weather_live.past_days(date(2026, 12, 8), date(2026, 12, 10)) == 3
    assert weather_live.past_days(date(2026, 12, 10), date(2026, 12, 10)) == 1
    with pytest.raises(ValueError):
        weather_live.past_days(date(2026, 8, 1), date(2026, 12, 10))  # > 92 days back
    with pytest.raises(ValueError):
        weather_live.past_days(date(2026, 12, 11), date(2026, 12, 10))  # future start


def test_in_window_keeps_ist_days_and_drops_hours_after_now():
    df = _frame()
    now = pd.Timestamp("2026-01-01", tz="UTC")
    # 2023-11-01 00..02 UTC belong to IST day 2023-11-01
    assert (
        len(weather_live.in_window(df, date(2023, 11, 1), date(2023, 11, 1), date(2026, 1, 1), now))
        == 6
    )
    assert weather_live.in_window(
        df, date(2023, 11, 2), date(2023, 11, 3), date(2026, 1, 1), now
    ).empty
    # hours after "now" (forecast hours) are never stored
    cut = weather_live.in_window(
        df,
        date(2023, 11, 1),
        date(2023, 11, 1),
        date(2023, 11, 1),
        pd.Timestamp("2023-11-01 01:30", tz="UTC"),
    )
    assert sorted(cut["ts_utc"].dt.hour.unique()) == [0, 1]
    # end is clipped to today: nothing after the end of IST day "today"
    assert weather_live.in_window(
        df, date(2023, 10, 31), date(2023, 11, 5), date(2023, 10, 31), now
    ).empty


# -- refresh window ----------------------------------------------------------------
class _Conn:
    def __init__(self, feat_end):
        self.feat_end = feat_end

    def execute(self, *_a, **_k):
        return self

    def scalar(self):
        return self.feat_end


IST = ZoneInfo("Asia/Kolkata")


def test_default_window_issue_cutoff_and_catchup():
    m = _refresh_module()
    before = datetime(2026, 12, 10, 10, 0, tzinfo=IST)
    after = datetime(2026, 12, 10, 18, 45, tzinfo=IST)
    # before 18:30 IST today is not issued yet; window re-does the last 2 built days
    assert m.default_window(_Conn(date(2026, 12, 9)), before) == (
        date(2026, 12, 7),
        date(2026, 12, 9),
    )
    assert m.default_window(_Conn(date(2026, 12, 9)), after) == (
        date(2026, 12, 7),
        date(2026, 12, 10),
    )
    # long gaps: capped at 14 days of catch-up
    assert m.default_window(_Conn(date(2026, 10, 1)), after) == (
        date(2026, 11, 26),
        date(2026, 12, 10),
    )
    assert m.default_window(_Conn(None), after) == (date(2026, 11, 26), date(2026, 12, 10))


def test_steps_skip_dependents_of_failed_steps():
    m = _refresh_module()
    s = m.Steps()
    s.run("a", lambda: {"x": 1})
    s.run("b", lambda: 1 / 0)
    s.run("c", lambda: "never", requires=("b",))
    s.run("d", lambda: "ok", requires=("a",))
    assert [r["status"] for r in s.records] == ["success", "failed", "skipped", "success"]
    assert "ZeroDivisionError" in s.records[1]["detail"]


# -- forecast log ------------------------------------------------------------------
def test_forecast_log_is_insert_only(db_conn):
    from aqi.db import get_engine
    from aqi.models.predict import log_forecasts

    def frame(p50):
        return pd.DataFrame(
            [{"run_id": "test:insert-only", "issue_date": date(2000, 1, 1), "horizon": 1,
              "target_date": date(2000, 1, 2), "p10": p50 - 10, "p50": p50, "p90": p50 + 10,
              "p_severe": 0.1, "alert": False}]
        )  # fmt: skip

    with get_engine().connect() as conn:
        tx = conn.begin()
        try:
            assert log_forecasts(conn, frame(100.0), live_issue=date(2000, 1, 1)) == 1
            assert log_forecasts(conn, frame(250.0), live_issue=None) == 0  # re-run: no update
            row = conn.execute(
                text("SELECT p50, is_live FROM ml.forecast_log WHERE run_id = 'test:insert-only'")
            ).one()
            assert row.p50 == 100.0 and row.is_live
        finally:
            tx.rollback()


def test_unattended_streak_needs_three_days_after_cutoff():
    m = _refresh_module()

    def at(d, hh, mm=0, status="success"):
        return (datetime(2026, 12, d, hh, mm, tzinfo=IST), status)

    runs = [at(8, 18, 45), at(9, 18, 50), at(10, 19, 0)]
    assert m.unattended_streak(runs, date(2026, 12, 10))
    # today not run yet: count up to yesterday
    assert m.unattended_streak(runs[:2] + [at(7, 18, 40)], date(2026, 12, 10))
    assert not m.unattended_streak([at(8, 18, 45), at(9, 10, 0), at(10, 19, 0)], date(2026, 12, 10))
    assert not m.unattended_streak(
        [at(8, 18, 45), at(9, 18, 50, "partial"), at(10, 19)], date(2026, 12, 10)
    )
