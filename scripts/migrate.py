"""Apply sql/NNN_*.sql migrations in order, each in its own transaction.

Applied files are recorded in meta.migrations with a checksum; editing an
already-applied file is an error (write a new migration instead).

Usage: uv run python scripts/migrate.py [--status]
"""

import argparse
import hashlib
import re
from pathlib import Path

from sqlalchemy import text

from aqi.config import PROJECT_ROOT
from aqi.db import get_engine, transaction

SQL_DIR = PROJECT_ROOT / "sql"
MIGRATION_RE = re.compile(r"^\d{3}_[a-z0-9_]+\.sql$")

BOOTSTRAP = """
CREATE SCHEMA IF NOT EXISTS meta;
CREATE TABLE IF NOT EXISTS meta.migrations (
    filename   text PRIMARY KEY,
    checksum   text NOT NULL,
    applied_at timestamptz NOT NULL DEFAULT now()
);
"""


def checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def discover(sql_dir: Path = SQL_DIR) -> list[Path]:
    """Migration files sorted by name; non-matching files are ignored."""
    return sorted(p for p in sql_dir.glob("*.sql") if MIGRATION_RE.match(p.name))


def plan(files: list[Path], applied: dict[str, str]) -> list[Path]:
    """Return files still to apply; raise if an applied file was modified."""
    pending = []
    for f in files:
        if f.name in applied:
            if applied[f.name] != checksum(f):
                raise SystemExit(
                    f"{f.name} was modified after being applied. Add a new migration instead."
                )
        else:
            pending.append(f)
    return pending


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true", help="show pending migrations only")
    args = ap.parse_args()

    with transaction() as conn:
        conn.exec_driver_sql(BOOTSTRAP)
        applied = dict(conn.execute(text("SELECT filename, checksum FROM meta.migrations")).all())

    pending = plan(discover(), applied)
    if args.status or not pending:
        print(f"{len(applied)} applied, {len(pending)} pending: {[p.name for p in pending]}")
        return

    for f in pending:
        with transaction() as conn:
            conn.exec_driver_sql(f.read_text(encoding="utf-8"))
            conn.execute(
                text("INSERT INTO meta.migrations (filename, checksum) VALUES (:f, :c)"),
                {"f": f.name, "c": checksum(f)},
            )
        print(f"applied {f.name}")
    get_engine().dispose()


if __name__ == "__main__":
    main()
