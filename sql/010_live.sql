-- 010: live operation (PLAN 7.1, 7.3; ADR-010).

-- Open-Meteo forecast API (model ecmwf_ifs), recent past + today, for the hours ERA5 does not
-- cover yet (the archive lags about 5 days). Kept apart from raw.weather_hourly (ERA5) so every
-- row stays traceable to its source. A refetch overwrites the hour with the latest model output.
CREATE TABLE IF NOT EXISTS raw.weather_live (
    grid_id     text        NOT NULL REFERENCES ref.grid_points (grid_id),
    ts_utc      timestamptz NOT NULL,
    model       text        NOT NULL,
    ws10 double precision, wd10 double precision, ws100 double precision, wd100 double precision,
    u10 double precision, v10 double precision, u100 double precision, v100 double precision,
    t2m double precision, rh double precision, dewpoint double precision,
    precip double precision, sp double precision, blh double precision,
    fetched_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (grid_id, ts_utc)
);

-- Forecasts exactly as first issued (insert-only; never updated). ml.predictions keeps the
-- latest recomputation. is_live = issued on its own issue day by the daily refresh; catch-up
-- runs for earlier days are retrospective (is_live = false).
CREATE TABLE IF NOT EXISTS ml.forecast_log (
    run_id       text        NOT NULL,
    issue_date   date        NOT NULL,
    horizon      smallint    NOT NULL CHECK (horizon BETWEEN 1 AND 3),
    target_date  date        NOT NULL,
    p10          double precision NOT NULL,
    p50          double precision NOT NULL,
    p90          double precision NOT NULL,
    p_severe     double precision,
    alert        boolean     NOT NULL,
    is_live      boolean     NOT NULL,
    issued_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, issue_date, horizon)
);

-- One row per daily refresh run (run summary, PLAN 7.1 step 7).
CREATE TABLE IF NOT EXISTS meta.refresh_runs (
    id           bigserial   PRIMARY KEY,
    started_at   timestamptz NOT NULL DEFAULT now(),
    finished_at  timestamptz,
    window_start date        NOT NULL,
    window_end   date        NOT NULL,
    status       text        NOT NULL DEFAULT 'running'
                 CHECK (status IN ('running', 'success', 'partial', 'failed')),
    steps        jsonb       NOT NULL DEFAULT '[]'::jsonb,  -- [{step, status, seconds, detail}]
    summary      jsonb
);
