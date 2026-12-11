"""Shared HTTP client: retries with backoff, polite pacing, optional disk cache, key redaction."""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from aqi import __version__
from aqi.config import PROJECT_ROOT, get_settings

log = logging.getLogger(__name__)

CACHE_ROOT = PROJECT_ROOT / "data" / "cache"
USER_AGENT = f"delhi-stubble-aqi/{__version__} (portfolio research project)"
_CACHE_ENABLED = True


def set_cache_enabled(enabled: bool) -> None:
    """Turn the disk cache on or off for every client. The daily refresh turns it off: recent
    windows change as new data arrives, so a cached response would be stale. Backfills keep it on
    (never download the same historical data twice)."""
    global _CACHE_ENABLED
    _CACHE_ENABLED = enabled


def _secrets() -> list[str]:
    s = get_settings()
    vals = [
        s.firms_map_key.get_secret_value(),
        s.openaq_api_key.get_secret_value(),
        s.pgpassword.get_secret_value(),
    ]
    return [v for v in vals if len(v) >= 6]


def redact(text: str, secrets: list[str] | None = None) -> str:
    """Replace any configured secret value in `text` with ***."""
    for v in _secrets() if secrets is None else secrets:
        text = text.replace(v, "***")
    return text


class HttpError(RuntimeError):
    """HTTP failure with secrets already redacted from the message."""


class HttpClient:
    def __init__(
        self,
        name: str,
        *,
        min_interval_s: float = 0.0,
        timeout_s: float = 90,
        headers: dict[str, str] | None = None,
        cache: bool = False,
        retries: int = 6,
    ) -> None:
        self.name = name
        self.min_interval_s = min_interval_s
        self.timeout_s = timeout_s
        self.cache_dir = CACHE_ROOT / name if cache else None
        self._last_call = 0.0
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, **(headers or {})})
        retry = Retry(
            total=retries,
            backoff_factor=2,  # 2, 4, 8, 16 ... seconds
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET",),
            respect_retry_after_header=True,
            raise_on_status=False,
        )
        self.session.mount("https://", HTTPAdapter(max_retries=retry))

    # -- cache ---------------------------------------------------------------
    def _cache_path(self, url: str, params: dict[str, Any] | None) -> Path | None:
        if self.cache_dir is None or not _CACHE_ENABLED:
            return None
        key = url + "?" + json.dumps(params or {}, sort_keys=True, default=str)
        return self.cache_dir / (hashlib.sha256(key.encode()).hexdigest()[:32] + ".txt.gz")

    @staticmethod
    def _read_cache(path: Path) -> str | None:
        """New entries are gzip-compressed; plain .txt entries from earlier runs still count."""
        if path.exists():
            return gzip.decompress(path.read_bytes()).decode("utf-8")
        legacy = path.with_suffix("")  # .txt
        if legacy.exists():
            return legacy.read_text(encoding="utf-8")
        return None

    # -- requests ------------------------------------------------------------
    def get_text(
        self, url: str, params: dict[str, Any] | None = None, *, use_cache: bool = True
    ) -> str:
        """GET with pacing. use_cache=False always fetches fresh (for metadata that changes)."""
        path = self._cache_path(url, params) if use_cache else None
        if path is not None:
            cached = self._read_cache(path)
            if cached is not None:
                return cached

        wait = self.min_interval_s - (time.monotonic() - self._last_call)
        if wait > 0:
            time.sleep(wait)
        try:
            resp = self.session.get(url, params=params, timeout=self.timeout_s)
        except requests.RequestException as exc:
            raise HttpError(redact(f"{self.name}: request failed: {exc}")) from None
        finally:
            self._last_call = time.monotonic()

        if resp.status_code >= 400:
            raise HttpError(
                redact(f"{self.name}: HTTP {resp.status_code} for {resp.url}: {resp.text[:300]}")
            )
        text = resp.text
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".part")
            tmp.write_bytes(gzip.compress(text.encode("utf-8")))
            tmp.replace(path)
        return text

    def get_json(
        self, url: str, params: dict[str, Any] | None = None, *, use_cache: bool = True
    ) -> Any:
        return json.loads(self.get_text(url, params, use_cache=use_cache))
