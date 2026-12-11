"""Reference events (data_ref/events.csv): every year the features cover has its Diwali.

Added after Diwali 2026 turned out to be missing (ADR-012): cal_diwali_window was silently 0
around 8 Nov 2026. A missing year must fail a test, not a model.
"""

from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import text

EVENTS = Path(__file__).parents[1] / "data_ref" / "events.csv"


@pytest.fixture(scope="module")
def events():
    return pd.read_csv(EVENTS, parse_dates=["start_date", "end_date"])


def test_one_diwali_per_year_up_to_the_current_season(events):
    d = events[events["event_type"] == "diwali"]
    years = d["start_date"].dt.year
    assert years.is_unique
    last_season = max(date.today().year, 2026)
    assert set(range(2018, last_season + 1)) <= set(years)
    # Lakshmi Puja always falls between mid-October and mid-November
    assert d["start_date"].dt.month.isin([10, 11]).all()


def test_every_event_is_verified_with_a_source(events):
    assert events["verified"].all()
    assert events["source_url"].str.startswith("https://").all()
    assert (events["end_date"] >= events["start_date"]).all()


def test_database_matches_the_csv(db_conn, events):
    db = {
        r[0]
        for r in db_conn.execute(
            text("SELECT event_date FROM ref.events WHERE event_type = 'diwali'")
        )
    }
    csv = set(events.loc[events["event_type"] == "diwali", "start_date"].dt.date)
    assert db == csv
