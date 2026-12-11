"""Database engine factory. Run `python -m aqi.db` for a connection check."""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Connection, Engine, create_engine, text

from aqi.config import get_settings


@lru_cache
def get_engine(database: str | None = None) -> Engine:
    return create_engine(
        get_settings().database_url(database),
        pool_pre_ping=True,
        future=True,
    )


@contextmanager
def transaction(database: str | None = None) -> Iterator[Connection]:
    """Connection inside a transaction: commits on success, rolls back on error."""
    with get_engine(database).begin() as conn:
        yield conn


def main() -> None:
    s = get_settings()
    with get_engine().connect() as conn:
        version = conn.execute(text("SHOW server_version")).scalar_one()
        schemas = conn.execute(
            text(
                "SELECT string_agg(schema_name, ', ' ORDER BY schema_name) "
                "FROM information_schema.schemata "
                "WHERE schema_name IN ('raw','ref','clean','features','ml','meta')"
            )
        ).scalar_one()
    print(f"Connected to {s.pghost}:{s.pgport}/{s.pgdatabase} as {s.pguser}")
    print(f"PostgreSQL {version}; project schemas: {schemas or '(none yet)'}")


if __name__ == "__main__":
    main()
