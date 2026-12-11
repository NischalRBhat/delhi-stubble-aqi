import importlib.util

import pytest

from aqi.config import PROJECT_ROOT

_spec = importlib.util.spec_from_file_location("migrate", PROJECT_ROOT / "scripts" / "migrate.py")
migrate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(migrate)


def _write(d, name, body="SELECT 1;"):
    p = d / name
    p.write_text(body, encoding="utf-8")
    return p


def test_discover_sorts_and_ignores_non_migrations(tmp_path):
    _write(tmp_path, "002_b.sql")
    _write(tmp_path, "001_a.sql")
    _write(tmp_path, "notes.sql")
    _write(tmp_path, "1_bad.sql")
    assert [p.name for p in migrate.discover(tmp_path)] == ["001_a.sql", "002_b.sql"]


def test_plan_returns_only_unapplied(tmp_path):
    a = _write(tmp_path, "001_a.sql")
    _write(tmp_path, "002_b.sql")
    pending = migrate.plan(migrate.discover(tmp_path), {"001_a.sql": migrate.checksum(a)})
    assert [p.name for p in pending] == ["002_b.sql"]


def test_plan_rejects_modified_applied_file(tmp_path):
    _write(tmp_path, "001_a.sql", "SELECT 2;")
    with pytest.raises(SystemExit):
        migrate.plan(migrate.discover(tmp_path), {"001_a.sql": "stale-checksum"})


def test_checksum_ignores_line_endings(tmp_path):
    a = _write(tmp_path, "001_a.sql")
    b = tmp_path / "001_b.sql"
    b.write_bytes(a.read_bytes().replace(b"\n", b"\r\n"))
    assert migrate.checksum(a) == migrate.checksum(b)


def test_repo_migrations_are_well_named():
    assert migrate.discover(), "expected at least sql/001_schemas.sql"


@pytest.mark.db
def test_project_schemas_exist(db_conn):
    from sqlalchemy import text

    rows = db_conn.execute(
        text(
            "SELECT schema_name FROM information_schema.schemata "
            "WHERE schema_name IN ('raw','ref','clean','features','ml','meta')"
        )
    ).scalars()
    assert set(rows) == {"raw", "ref", "clean", "features", "ml", "meta"}
