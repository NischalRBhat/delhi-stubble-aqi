"""Daily refresh (PLAN 7.1, ADR-010): one command, idempotent.

uv run python scripts/daily_refresh.py [--start YYYY-MM-DD] [--end YYYY-MM-DD] [--dry-run]

Order: ingest (FIRMS, OpenAQ, ERA5, live weather) -> state tags -> clean layer -> DQ checks ->
features -> predictions (+ forecast log) -> live attribution -> monitoring -> static snapshot
(sample_data/snapshot) -> run summary.

Window (default): from max(last features day - 2, today - 14) to the last issue day whose 18:00
IST cutoff has passed (today after 18:30 IST, else yesterday). Gaps longer than 14 days need a
manual backfill. Every ingest window is forced and uncached (recent data changes), every write
is an upsert, so running it twice gives the same tables. Requests stay sequential and paced by
HttpClient; the ingest circuit breaker still applies. Run at most once a day
(API limits: docs/data_sources.md).
"""

from __future__ import annotations

import argparse
import json
import logging
import runpy
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
IST = ZoneInfo("Asia/Kolkata")
CUTOFF = (18, 30)  # issue time 18:00 IST + 30 min for the last data to arrive
MAX_CATCHUP_DAYS = 14
ERA5_LOOKBACK_DAYS = 10
log = logging.getLogger("aqi.refresh")


def default_window(conn, now_ist: datetime) -> tuple[date, date]:
    today = now_ist.date()
    end = today if (now_ist.hour, now_ist.minute) >= CUTOFF else today - timedelta(days=1)
    feat_end = conn.execute(text("SELECT max(date_ist) FROM features.daily")).scalar()
    earliest = today - timedelta(days=MAX_CATCHUP_DAYS)
    if feat_end is None or feat_end < earliest:
        log.warning(
            "features end %s is more than %d days back: only the last %d days are "
            "refreshed; backfill the gap manually",
            feat_end,
            MAX_CATCHUP_DAYS,
            MAX_CATCHUP_DAYS,
        )
    start = max((feat_end or earliest) - timedelta(days=2), earliest)
    return min(start, end), end


class Steps:
    """Runs named steps, records status/seconds/detail; later steps can require earlier ones."""

    def __init__(self) -> None:
        self.records: list[dict] = []

    def ok(self, name: str) -> bool:
        return any(r["step"] == name and r["status"] == "success" for r in self.records)

    def run(self, name: str, fn, requires: tuple[str, ...] = ()) -> object:
        missing = [r for r in requires if not self.ok(r)]
        if missing:
            self.records.append(
                {"step": name, "status": "skipped", "seconds": 0, "detail": f"requires {missing}"}
            )
            log.warning("step %s skipped (requires %s)", name, missing)
            return None
        t = time.perf_counter()
        try:
            out = fn()
            status = "success"
            detail = out
        except Exception as exc:  # noqa: BLE001 - recorded, later steps decide
            from aqi.ingest.http import redact

            status, detail, out = "failed", redact(f"{type(exc).__name__}: {exc}")[:500], None
            log.exception("step %s failed", name)
        self.records.append(
            {
                "step": name,
                "status": status,
                "seconds": round(time.perf_counter() - t, 1),
                "detail": detail,
            }
        )
        log.info(
            "step %-12s %s (%.1fs) %s", name, status, self.records[-1]["seconds"], str(detail)[:200]
        )
        return out


def ingest_detail(results) -> dict:
    from collections import Counter

    c = Counter(r.status for r in results)
    if c.get("failed"):
        raise RuntimeError(
            f"{c['failed']} window(s) failed: "
            + "; ".join(
                f"{r.source}: {(r.error or '')[:80]}" for r in results if r.status == "failed"
            )[:400]
        )
    return {"windows": dict(c), "rows_upserted": sum(r.rows_upserted for r in results)}


def freshness(conn) -> dict:
    r = conn.execute(
        text("""
        SELECT (SELECT max(acq_ts_utc) FROM raw.fire_points) AS fire,
               (SELECT max(ts_utc) FROM raw.aq_measurements) AS aq,
               (SELECT max(ts_utc) FROM raw.weather_hourly) AS era5,
               (SELECT max(ts_utc) FROM raw.weather_live) AS live,
               (SELECT max(date_ist) FROM features.daily) AS features
    """)
    ).one()
    return {k: (v.isoformat() if v is not None else None) for k, v in r._mapping.items()}


def unattended_streak(runs: list[tuple[datetime, str]], today: date, days: int = 3) -> bool:
    """PLAN 7.2 check: a successful run after the 18:30 IST cutoff on each of the last `days`
    days (today included only once today's cutoff has passed and it ran)."""
    ok_days = {
        t.astimezone(IST).date()
        for t, status in runs
        if status == "success" and (t.astimezone(IST).hour, t.astimezone(IST).minute) >= CUTOFF
    }
    last = today if today in ok_days else today - timedelta(days=1)
    return all(last - timedelta(days=i) in ok_days for i in range(days))


def print_history(n: int = 10) -> int:
    from aqi.db import get_engine

    with get_engine().connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, started_at, finished_at, status, window_start, window_end "
                "FROM meta.refresh_runs ORDER BY id DESC LIMIT 60"
            )
        ).all()
    for r in rows[:n]:
        print(
            f"run {r.id:>4}  {r.started_at.astimezone(IST):%Y-%m-%d %H:%M} IST  {r.status:8s}  "
            f"window {r.window_start}..{r.window_end}"
        )
    ok = unattended_streak([(r.started_at, r.status) for r in rows], datetime.now(IST).date())
    print(f"3 days in a row after 18:30 IST: {'yes' if ok else 'not yet'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="daily_refresh")
    ap.add_argument("--start", type=date.fromisoformat)
    ap.add_argument("--end", type=date.fromisoformat)
    ap.add_argument("--dry-run", action="store_true", help="print the window and steps only")
    ap.add_argument(
        "--history", action="store_true", help="last runs + the PLAN 7.2 check (3 days in a row)"
    )
    args = ap.parse_args(argv)
    if args.history:
        return print_history()
    (ROOT / "logs").mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(ROOT / "logs" / "refresh.log", encoding="utf-8"),
        ],
    )
    logging.getLogger("urllib3").setLevel(logging.WARNING)

    from aqi.clean.__main__ import load_aq, load_fire, load_weather
    from aqi.db import get_engine, transaction
    from aqi.features.__main__ import build as build_features
    from aqi.ingest import boundaries
    from aqi.ingest.__main__ import cmd_firms, cmd_openaq, cmd_weather, cmd_weather_live
    from aqi.ingest.base import run_window
    from aqi.ingest.http import set_cache_enabled
    from aqi.models import attribution_live, tracking
    from aqi.models.predict import predict_window

    now_ist = datetime.now(IST)
    with get_engine().connect() as conn:
        start, end = default_window(conn, now_ist)
    start, end = args.start or start, args.end or end
    live_issue = end if end == now_ist.date() else None
    log.info("refresh window %s .. %s (live issue day: %s)", start, end, live_issue)
    if args.dry_run:
        print(f"window {start}..{end}; live issue day {live_issue}")
        return 0

    with transaction() as conn:
        run_id = conn.execute(
            text(
                "INSERT INTO meta.refresh_runs (window_start, window_end) VALUES (:a, :b) "
                "RETURNING id"
            ),
            {"a": start, "b": end},
        ).scalar_one()
    set_cache_enabled(False)  # recent windows change between runs
    s = Steps()
    day = timedelta(days=1)
    s.run("firms", lambda: ingest_detail(cmd_firms(start - day, end, False, True)))
    s.run("openaq", lambda: ingest_detail(cmd_openaq(start - day, end, False, True, {"pm25"})))
    s.run(
        "era5",
        lambda: ingest_detail(
            cmd_weather(now_ist.date() - timedelta(days=ERA5_LOOKBACK_DAYS), end, False, True)
        ),
    )
    s.run("weather_live", lambda: ingest_detail(cmd_weather_live(start - 2 * day, end, False)))
    s.run("tag", lambda: {"tagged": boundaries.tag_untagged()})

    def clean() -> dict:
        out = {}
        for name, job in (("aq", load_aq), ("fire", load_fire), ("weather", load_weather)):
            r = run_window(f"clean:{name}", start - 3 * day, end, job, force=True)
            if r.status == "failed":
                raise RuntimeError(f"clean:{name}: {(r.error or '')[:300]}")
            out[name] = r.rows_upserted
        return out

    s.run("clean", clean)

    def dq() -> dict:
        g = runpy.run_path(str(ROOT / "scripts" / "dq.py"), run_name="dq")
        code = g["main"]()
        with get_engine().connect() as conn:
            failed = conn.execute(
                text(
                    "SELECT count(*) FROM meta.dq_results WHERE run_at = (SELECT max(run_at) FROM "
                    "meta.dq_results) AND NOT passed"
                )
            ).scalar()
        return {"exit_code": code, "failed_checks": failed}

    s.run("dq", dq, requires=("clean",))

    def features() -> dict:
        r = run_window("features:daily", start, end, build_features, force=True)
        if r.status == "failed":
            raise RuntimeError((r.error or "")[:400])
        return {"rows": r.rows_upserted}

    s.run("features", features, requires=("clean",))
    s.run("predict", lambda: predict_window(start, end, live_issue), requires=("features",))

    def attribution() -> dict:
        with transaction() as conn:
            d = attribution_live.compute(conn, start, end)
            n = attribution_live.write(conn, d, f"live:{tracking.git_sha()}")
        return {"days": len(d), "upserted": n}

    s.run("attribution", attribution, requires=("features",))

    def monitor() -> dict:
        from aqi.models.monitoring import report

        with get_engine().connect() as conn:
            r = report(conn)
        return {
            "retrain_flag": r["retrain_flag"],
            "stale": [f["name"] for f in r["freshness"] if f["stale"]],
            "live_mae7": {h["horizon"]: h["mae7"] for h in r["live"]["horizons"]},
            "drift_alert": [d["feature"] for d in r["drift"]["features"] if d["level"] == "alert"],
        }

    mon = s.run("monitor", monitor, requires=("predict",))

    def snapshot() -> dict:
        from aqi.snapshot import write

        return write()  # local files only; publishing = committing and pushing them (ADR-011)

    s.run("snapshot", snapshot, requires=("predict",))

    statuses = {r["status"] for r in s.records}
    status = (
        "success" if statuses <= {"success"} else "failed" if not s.ok("features") else "partial"
    )
    with get_engine().connect() as conn:
        summary = {
            "window": [str(start), str(end)],
            "live_issue": str(live_issue) if live_issue else None,
            "freshness": freshness(conn),
        }
        fc = conn.execute(
            text("""
            SELECT f.issue_date, f.horizon, f.p50, f.alert FROM ml.forecast_log f
            WHERE f.issue_date = :d ORDER BY horizon"""),
            {"d": end},
        ).all()
        summary["forecast"] = [
            {"issue": str(r.issue_date), "h": r.horizon, "p50": round(r.p50, 1), "alert": r.alert}
            for r in fc
        ]
        summary["severe_alert"] = any(r.alert for r in fc)
        summary["monitoring"] = mon
    with transaction() as conn:
        conn.execute(
            text(
                "UPDATE meta.refresh_runs SET finished_at = now(), status = :st, "
                "steps = CAST(:steps AS jsonb), summary = CAST(:sm AS jsonb) WHERE id = :id"
            ),
            {
                "st": status,
                "steps": json.dumps(s.records, default=str),
                "sm": json.dumps(summary, default=str),
                "id": run_id,
            },
        )
    out = ROOT / "logs" / f"refresh_{now_ist:%Y-%m-%d_%H%M}.json"
    out.write_text(
        json.dumps(
            {"run": run_id, "status": status, "steps": s.records, "summary": summary},
            indent=1,
            default=str,
        ),
        encoding="utf-8",
    )
    log.info("refresh %s: %s (summary %s)", run_id, status, out.relative_to(ROOT))
    if summary["severe_alert"]:
        log.warning("SEVERE-DAY ALERT in the forecast issued %s", end)
    if mon and mon["retrain_flag"]:
        log.warning("RETRAIN TRIGGER: live rolling MAE above 1.3 x LOSO MAE for 7 days")
    if mon and mon["stale"]:
        log.warning("stale inputs: %s", ", ".join(mon["stale"]))
    get_engine().dispose()
    return 0 if status == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
