import pytest
from sqlalchemy import text


@pytest.fixture(scope="session")
def db_conn():
    """Live DB connection; skips the test when PostgreSQL is unreachable (e.g. in CI)."""
    from aqi.db import get_engine

    try:
        conn = get_engine().connect()
        conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"database unavailable: {type(exc).__name__}")
    yield conn
    conn.close()
