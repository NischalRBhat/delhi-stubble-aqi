# ADR-011: Public deployment as a static snapshot; Docker and CI for that mode

- **Date:** 2026-12-10 · **Status:** accepted (Phase 8; decided by the user; resolves PLAN §15
  "hosted database vs static parquet")

**Context.**
- PLAN 8.6 offered a free-tier hosted PostgreSQL (Neon/Supabase) or a static mode.
- The dashboard reads everything through the API (ADR-009). The API needs the database and,
  for the what-if page, the LightGBM model files.
- Daily refresh runs locally (Phase 7). Scheduling was deferred to this phase.
- Neither Docker nor a GitHub remote existed on the development machine.

**Decision.**
1. **Static snapshot.** `python -m aqi.snapshot` writes our derived outputs to
   `sample_data/snapshot/`: parquet and JSON files, about 0.7 MB. They hold forecasts,
   observed daily median, attribution (both variants), a 0.1° daily fire-count grid for
   in-season days, path wind, a what-if grid (0–100 % in steps of 10) and the monitoring report.
   `aqi.static.StaticBackend` answers the dashboard's API paths from these files with the same
   response shapes. Parity with the API is checked by tests/test_static.py.
2. **Sample data = the snapshot** (PLAN 8.2). It holds derived outputs only, no raw rows, so
   publishing it needs attribution but no raw-data licence check (docs/data_sources.md).
3. **Public app.** Streamlit Community Cloud with entrypoint `app/public.py`. It sets
   `AQI_DATA_DIR`, adds `src/` to the path, and needs only `app/requirements.txt`. Streamlit
   Cloud finds that file before the root `uv.lock`, so the ML stack is not installed.
4. **Updates.** The daily refresh rewrites the snapshot as its last data step. Publishing means
   committing and pushing it: a manual, deliberate step. There is no hosted database, so
   **7.2 scheduling stays local** (Windows Task Scheduler) and is optional.
5. **Docker (8.1)** packages the same static dashboard: one image, compose publishes it on
   `127.0.0.1:8501`. This replaces the PLAN's postgres + api + dashboard compose. The full stack
   stays a local uv setup.
   - Docker is not installed on the development machine; installing it would write outside the
     project folder.
   - So the image is built and smoke-tested in CI, where every page renders inside the
     container.
6. **CI (8.3).** Jobs:
   - lint, the leakage tests, and the unit tests;
   - the slim public dependency set with a render check of every page;
   - Docker build, compose up, and the health check plus the page check.

**Consequences.**
- No credentials online, no hosted-database terms, and no egress of `clean`/`features` tables.
  The public app cannot go stale silently, because the sidebar shows the snapshot date.
- The public app is not live. Forecasts are as of the last pushed snapshot.
- The what-if slider works in steps of 10 % from a precomputed grid. Out-of-season dates
  answer "no features" in static mode.
- Snapshot commits add about 0.7 MB each to git history. Push snapshots occasionally (for
  example weekly in season), not every day.
