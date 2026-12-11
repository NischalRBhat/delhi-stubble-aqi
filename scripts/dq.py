"""Run data-quality checks from sql/checks/*.sql, store results in meta.dq_results.

Usage: uv run python scripts/dq.py   (exit code 1 if any check fails)
"""

import re
import sys

from sqlalchemy import text

from aqi.config import PROJECT_ROOT
from aqi.db import get_engine, transaction

CHECK_RE = re.compile(r"^-- name: (\w+)\s*$", re.MULTILINE)


def load_checks() -> list[tuple[str, str]]:
    checks = []
    for f in sorted((PROJECT_ROOT / "sql" / "checks").glob("*.sql")):
        parts = CHECK_RE.split(f.read_text(encoding="utf-8"))
        # parts = [preamble, name1, sql1, name2, sql2, ...]
        checks += [(parts[i], parts[i + 1].strip()) for i in range(1, len(parts), 2)]
    return checks


def main() -> int:
    results = []
    with get_engine().connect() as conn:
        for name, sql in load_checks():
            try:
                passed, details = conn.execute(text(sql)).one()
                results.append((name, bool(passed), details))
            except Exception as exc:  # noqa: BLE001 - a broken check is a failed check
                results.append((name, False, f"check errored: {type(exc).__name__}"))
            conn.rollback()
    with transaction() as conn:
        for name, passed, details in results:
            conn.execute(
                text("INSERT INTO meta.dq_results (check_name, passed, details) VALUES (:n,:p,:d)"),
                {"n": name, "p": passed, "d": details},
            )
    for name, passed, details in results:
        print(f"{'PASS' if passed else 'FAIL'}  {name:36s} {details}")
    failed = sum(not p for _, p, _ in results)
    print(f"{len(results) - failed}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
