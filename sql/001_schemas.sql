-- 001: project schemas + ingest log. See docs/PLAN.md §8.
CREATE SCHEMA IF NOT EXISTS raw;       -- data as received from APIs
CREATE SCHEMA IF NOT EXISTS ref;       -- small hand-curated reference tables
CREATE SCHEMA IF NOT EXISTS clean;     -- QC'd, IST-daily aggregates
CREATE SCHEMA IF NOT EXISTS features;  -- model-ready tables
CREATE SCHEMA IF NOT EXISTS ml;        -- predictions, attribution, registry
CREATE SCHEMA IF NOT EXISTS meta;      -- pipeline bookkeeping

CREATE TABLE IF NOT EXISTS meta.ingest_log (
    id            bigserial PRIMARY KEY,
    source        text        NOT NULL,           -- e.g. firms:VIIRS_NOAA20_SP
    window_start  date        NOT NULL,
    window_end    date        NOT NULL,
    rows_in       integer,
    rows_upserted integer,
    status        text        NOT NULL DEFAULT 'running'
                  CHECK (status IN ('running', 'success', 'failed')),
    error         text,
    started_at    timestamptz NOT NULL DEFAULT now(),
    finished_at   timestamptz
);
CREATE INDEX IF NOT EXISTS ingest_log_source_window_idx
    ON meta.ingest_log (source, window_start, window_end);

CREATE TABLE IF NOT EXISTS meta.dq_results (
    id         bigserial PRIMARY KEY,
    check_name text        NOT NULL,
    run_at     timestamptz NOT NULL DEFAULT now(),
    passed     boolean     NOT NULL,
    details    text
);
