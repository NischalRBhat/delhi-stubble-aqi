"""Ingest framework: date chunking, logged + resumable windows, idempotent upserts."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import Connection, MetaData, Table, literal_column, text
from sqlalchemy.dialects.postgresql import insert

from aqi.db import get_engine, transaction
from aqi.ingest.http import redact

log = logging.getLogger(__name__)

LoadFn = Callable[[Connection, date, date], tuple[int, int]]  # -> (rows_in, rows_upserted)


def date_chunks(start: date, end: date, days: int) -> list[tuple[date, date]]:
    """Split the inclusive range [start, end] into consecutive inclusive chunks of <= `days`."""
    if end < start:
        raise ValueError("end before start")
    out, cur = [], start
    while cur <= end:
        stop = min(cur + timedelta(days=days - 1), end)
        out.append((cur, stop))
        cur = stop + timedelta(days=1)
    return out


@dataclass
class WindowResult:
    source: str
    start: date
    end: date
    status: str  # success | failed | skipped
    rows_in: int = 0
    rows_upserted: int = 0
    error: str | None = None


def already_done(source: str, start: date, end: date) -> bool:
    with get_engine().connect() as conn:
        return bool(
            conn.execute(
                text(
                    "SELECT 1 FROM meta.ingest_log WHERE source=:s AND window_start=:a "
                    "AND window_end=:b AND status='success' LIMIT 1"
                ),
                {"s": source, "a": start, "b": end},
            ).scalar()
        )


def run_window(
    source: str, start: date, end: date, load: LoadFn, *, force: bool = False
) -> WindowResult:
    """Run one window: log it, load inside a transaction, record the outcome.

    Successful windows are skipped unless force=True, which makes backfills resumable.
    """
    if not force and already_done(source, start, end):
        return WindowResult(source, start, end, "skipped")

    with transaction() as conn:
        log_id = conn.execute(
            text(
                "INSERT INTO meta.ingest_log (source, window_start, window_end) "
                "VALUES (:s, :a, :b) RETURNING id"
            ),
            {"s": source, "a": start, "b": end},
        ).scalar_one()

    try:
        with transaction() as conn:
            rows_in, rows_up = load(conn, start, end)
            conn.execute(
                text(
                    "UPDATE meta.ingest_log SET status='success', rows_in=:i, rows_upserted=:u, "
                    "finished_at=now() WHERE id=:id"
                ),
                {"i": rows_in, "u": rows_up, "id": log_id},
            )
        log.info("%s %s..%s ok: in=%d upserted=%d", source, start, end, rows_in, rows_up)
        return WindowResult(source, start, end, "success", rows_in, rows_up)
    except Exception as exc:  # noqa: BLE001 - recorded and reported, backfill continues
        msg = redact(f"{type(exc).__name__}: {exc}")[:2000]
        with transaction() as conn:
            conn.execute(
                text(
                    "UPDATE meta.ingest_log SET status='failed', error=:e, finished_at=now() "
                    "WHERE id=:id"
                ),
                {"e": msg, "id": log_id},
            )
        log.error("%s %s..%s FAILED: %s", source, start, end, msg)
        return WindowResult(source, start, end, "failed", error=msg)


_tables: dict[str, Table] = {}


def _table(conn: Connection, qualified: str) -> Table:
    if qualified not in _tables:
        schema, name = qualified.split(".")
        _tables[qualified] = Table(name, MetaData(), schema=schema, autoload_with=conn)
    return _tables[qualified]


def _records(df: pd.DataFrame) -> list[dict]:
    clean = df.astype(object).where(pd.notna(df), None)
    recs = clean.to_dict("records")
    for r in recs:  # numpy scalars -> python
        for k, v in r.items():
            if isinstance(v, np.generic):
                r[k] = v.item()
    return recs


PG_MAX_PARAMS = 65535


def batch_rows(n_cols: int, requested: int = 5000) -> int:
    """Rows per INSERT so that rows * columns stays under PostgreSQL's parameter limit."""
    return max(1, min(requested, (PG_MAX_PARAMS - 1) // max(n_cols, 1)))


def upsert(
    conn: Connection,
    table: str,
    df: pd.DataFrame,
    key_cols: Iterable[str],
    *,
    update: bool = True,
    batch_size: int = 5000,
) -> int:
    """INSERT ... ON CONFLICT (keys) DO UPDATE (or DO NOTHING). Returns rows affected."""
    if df.empty:
        return 0
    key_cols = list(key_cols)
    tbl = _table(conn, table)
    df = df.drop_duplicates(subset=key_cols, keep="last")
    batch_size = batch_rows(len(df.columns), batch_size)
    affected = 0
    for i in range(0, len(df), batch_size):
        recs = _records(df.iloc[i : i + batch_size])
        stmt = insert(tbl).values(recs)
        non_key = [c for c in df.columns if c not in key_cols]
        if update and non_key:
            stmt = stmt.on_conflict_do_update(
                index_elements=key_cols, set_={c: stmt.excluded[c] for c in non_key}
            )
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=key_cols)
        # rowcount is unreliable for multi-row VALUES with psycopg3; RETURNING gives
        # exactly the inserted (or inserted+updated) rows.
        affected += len(conn.execute(stmt.returning(literal_column("1"))).all())
    return affected
