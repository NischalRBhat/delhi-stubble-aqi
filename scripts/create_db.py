"""Create the project database (PGDATABASE) if it does not exist. Safe to rerun."""

import re

from sqlalchemy import create_engine, text

from aqi.config import get_settings


def main() -> None:
    s = get_settings()
    name = s.pgdatabase
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", name):
        raise SystemExit(f"Refusing unusual database name: {name!r}")

    # CREATE DATABASE cannot run inside a transaction -> AUTOCOMMIT.
    engine = create_engine(s.database_url("postgres"), isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}
        ).scalar()
        if exists:
            print(f"Database {name} already exists.")
        else:
            conn.execute(text(f"CREATE DATABASE \"{name}\" ENCODING 'UTF8'"))
            print(f"Created database {name}.")
    engine.dispose()


if __name__ == "__main__":
    main()
