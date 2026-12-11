"""Ingestion CLI.

  uv run python -m aqi.ingest weather --start 2018-01-01 --end 2026-11-30
  uv run python -m aqi.ingest firms   --start 2023-11-01 --end 2023-11-10
  uv run python -m aqi.ingest openaq  --start 2023-11-01 --end 2023-11-30
  uv run python -m aqi.ingest weather_live --start <today-7> --end <today>  # ADR-010, uncached
  uv run python -m aqi.ingest tag            # state-tag untagged fire points
  uv run python -m aqi.ingest all --start ... --end ...

Successful windows are skipped on rerun (resumable); --force re-fetches them.
Logs go to the console and logs/ingest_<source>.log. Exit code 1 if any window failed.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections import Counter
from datetime import date

from aqi.config import PROJECT_ROOT
from aqi.db import get_engine
from aqi.ingest import boundaries, firms, openaq, weather, weather_live
from aqi.ingest.base import WindowResult, date_chunks, run_window

log = logging.getLogger("aqi.ingest")


def year_chunks(start: date, end: date) -> list[tuple[date, date]]:
    out = []
    for y in range(start.year, end.year + 1):
        a, b = max(start, date(y, 1, 1)), min(end, date(y, 12, 31))
        if a <= b:
            out.append((a, b))
    return out


MAX_CONSECUTIVE_FAILURES = 5  # circuit breaker: stop hitting an API that keeps refusing us


def _run(windows, dry: bool, force: bool) -> list[WindowResult]:
    results = []
    streak = 0
    for i, (source, a, b, loader) in enumerate(windows, 1):
        if dry:
            print(f"[dry-run] {source} {a}..{b}")
            continue
        r = run_window(source, a, b, loader, force=force)
        results.append(r)
        streak = streak + 1 if r.status == "failed" else 0
        if streak >= MAX_CONSECUTIVE_FAILURES:
            log.error(
                "ABORTED: %d consecutive failed windows (last: %s). Not retrying further to "
                "respect the API's limits; rerun later (successful windows are skipped).",
                streak,
                (r.error or "")[:200],
            )
            return results
        if i % 25 == 0 or r.status == "failed":
            done = Counter(x.status for x in results)
            log.info("progress %d/%d %s", i, len(windows), dict(done))
    return results


def cmd_weather(a: date, b: date, dry: bool, force: bool) -> list[WindowResult]:
    w = [(weather.SOURCE, x, y, weather.load) for x, y in year_chunks(a, b)]
    return _run(w, dry, force)


def cmd_weather_live(a: date, b: date, dry: bool) -> list[WindowResult]:
    """Always re-fetched (force): recent model output changes between runs."""
    return _run([(weather_live.SOURCE, a, b, weather_live.load)], dry, force=True)


def cmd_firms(a: date, b: date, dry: bool, force: bool) -> list[WindowResult]:
    if not dry:
        log.info("FIRMS key status: %s", firms.key_status().strip()[:200])
    plan = firms.plan_products(firms.availability(), a, b)
    w = [
        (f"firms:{prod}", x, y, firms.make_loader(prod))
        for prod, pa, pb in plan
        for x, y in date_chunks(pa, pb, firms.CHUNK_DAYS)
    ]
    log.info("FIRMS plan: %s -> %d windows", [(p, str(x), str(y)) for p, x, y in plan], len(w))
    return _run(w, dry, force)


def cmd_openaq(a: date, b: date, dry: bool, force: bool, params: set[str]) -> list[WindowResult]:
    today = date.today()
    results = []
    if not dry:
        results.append(
            run_window(
                "openaq:locations", today, today, lambda c, *_: openaq.discover(c), force=True
            )
        )
        results.append(
            run_window(
                "openaq:sensor_ranges",
                today,
                today,
                lambda c, *_: (n := openaq.refresh_sensor_ranges(c, params), n),
                force=True,
            )
        )
    with get_engine().connect() as conn:
        sensors = openaq.sensors_for(conn, a, b, params)
    w = [
        (f"openaq:sensor:{sid}", x, y, openaq.make_loader(sid))
        for sid, sa, sb in sensors
        for x, y in date_chunks(sa, sb, openaq.CHUNK_DAYS)
    ]
    log.info("OpenAQ: %d sensors -> %d windows", len(sensors), len(w))
    return results + _run(w, dry, force)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m aqi.ingest")
    ap.add_argument("source", choices=["weather", "weather_live", "firms", "openaq", "tag", "all"])
    ap.add_argument("--start", type=date.fromisoformat)
    ap.add_argument("--end", type=date.fromisoformat)
    ap.add_argument("--force", action="store_true", help="re-fetch successful windows")
    ap.add_argument("--dry-run", action="store_true", help="list windows, fetch nothing")
    ap.add_argument(
        "--params",
        default="pm25",
        help="OpenAQ parameters, comma-separated (pm25,pm10); default pm25",
    )
    args = ap.parse_args(argv)

    (PROJECT_ROOT / "logs").mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            # one file per source so parallel runs (different APIs) don't interleave
            logging.FileHandler(
                PROJECT_ROOT / "logs" / f"ingest_{args.source}.log", encoding="utf-8"
            ),
        ],
    )
    logging.getLogger("urllib3").setLevel(logging.WARNING)

    if args.source != "tag" and (args.start is None or args.end is None):
        ap.error("--start and --end are required")

    results: list[WindowResult] = []
    s = args.source
    if s in ("weather", "all"):
        results += cmd_weather(args.start, args.end, args.dry_run, args.force)
    if s == "weather_live":
        results += cmd_weather_live(args.start, args.end, args.dry_run)
    if s in ("firms", "all"):
        results += cmd_firms(args.start, args.end, args.dry_run, args.force)
    if s in ("tag", "all") and not args.dry_run:
        log.info("state-tagged %d fire points", boundaries.tag_untagged())
    if s in ("openaq", "all"):
        params = {x.strip() for x in args.params.split(",") if x.strip()}
        if not params <= openaq.PARAMETERS:
            ap.error(f"--params must be within {sorted(openaq.PARAMETERS)}")
        results += cmd_openaq(args.start, args.end, args.dry_run, args.force, params)

    counts = Counter(r.status for r in results)
    rows = sum(r.rows_upserted for r in results)
    log.info("SUMMARY %s windows=%s rows_upserted=%d", s, dict(counts), rows)
    for r in results:
        if r.status == "failed":
            log.info("FAILED %s %s..%s: %s", r.source, r.start, r.end, (r.error or "")[:200])
    return 1 if counts.get("failed") else 0


if __name__ == "__main__":
    sys.exit(main())
