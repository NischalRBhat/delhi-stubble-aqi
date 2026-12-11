from sqlalchemy.engine import make_url

from aqi.config import Settings


def test_env_vars_override_defaults(monkeypatch):
    monkeypatch.setenv("PGHOST", "db.example")
    monkeypatch.setenv("PGPORT", "6543")
    monkeypatch.setenv("PGDATABASE", "testdb")
    s = Settings(_env_file=None)
    assert (s.pghost, s.pgport, s.pgdatabase) == ("db.example", 6543, "testdb")


def test_database_url_escapes_special_characters():
    s = Settings(_env_file=None, pgpassword="p@ss:w/rd#1", pguser="u")
    url = make_url(s.database_url())
    assert url.password == "p@ss:w/rd#1"
    assert url.drivername == "postgresql+psycopg"


def test_secrets_hidden_in_repr():
    s = Settings(_env_file=None, pgpassword="topsecret", firms_map_key="k123")
    assert "topsecret" not in repr(s)
    assert "k123" not in repr(s)
