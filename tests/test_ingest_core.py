import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from aqi.ingest.base import date_chunks
from aqi.ingest.http import HttpClient, HttpError, redact


def test_date_chunks_cover_range_without_gaps():
    ch = date_chunks(date(2023, 11, 1), date(2023, 11, 25), 10)
    assert ch == [
        (date(2023, 11, 1), date(2023, 11, 10)),
        (date(2023, 11, 11), date(2023, 11, 20)),
        (date(2023, 11, 21), date(2023, 11, 25)),
    ]


def test_date_chunks_single_day_and_bad_range():
    assert date_chunks(date(2023, 1, 1), date(2023, 1, 1), 10) == [
        (date(2023, 1, 1), date(2023, 1, 1))
    ]
    with pytest.raises(ValueError):
        date_chunks(date(2023, 1, 2), date(2023, 1, 1), 10)


def test_batch_rows_respects_postgres_param_limit():
    from aqi.ingest.base import PG_MAX_PARAMS, batch_rows

    for cols in (1, 4, 16, 17, 100):
        assert batch_rows(cols) * cols < PG_MAX_PARAMS
    assert batch_rows(2) == 5000  # small tables keep the requested size


def test_redact_hides_secrets():
    assert redact("url/abc123secret/x", ["abc123secret"]) == "url/***/x"


class _FlakyHandler(BaseHTTPRequestHandler):
    calls = 0

    def do_GET(self):  # noqa: N802
        type(self).calls += 1
        if type(self).calls == 1:
            self.send_response(429)
            self.end_headers()
            return
        body = b'{"ok": true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def local_server():
    _FlakyHandler.calls = 0
    srv = HTTPServer(("127.0.0.1", 0), _FlakyHandler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_client_retries_429_then_succeeds(local_server):
    c = HttpClient("test", retries=3)
    c.session.mount("http://", c.session.get_adapter("https://"))
    assert c.get_json(local_server + "/x") == {"ok": True}
    assert _FlakyHandler.calls == 2


def test_client_raises_redacted_error(local_server):
    c = HttpClient("test", retries=0)
    with pytest.raises(HttpError):
        c.get_text(local_server + "/first-call-429")


def test_cache_is_gzipped_and_reads_legacy_txt(tmp_path, monkeypatch):
    import gzip

    c = HttpClient("test", cache=True)
    monkeypatch.setattr(c, "cache_dir", tmp_path)
    path = c._cache_path("https://example.org/x", {"a": 1})
    assert path.name.endswith(".txt.gz")
    assert c._read_cache(path) is None
    path.with_suffix("").write_text("legacy", encoding="utf-8")  # old plain-text entry
    assert c._read_cache(path) == "legacy"
    path.write_bytes(gzip.compress(b'{"new": true}'))
    assert c.get_json("https://example.org/x", {"a": 1}) == {"new": True}  # no network
