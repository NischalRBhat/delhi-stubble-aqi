-- 008: daily stubble attribution (PLAN §8, 5.3-5.4; ADR-008). One row per IST day and model
-- variant; rerunning overwrites a day with the latest run (upsert on date_ist, variant).

CREATE TABLE IF NOT EXISTS ml.attribution_daily (
    date_ist        date        NOT NULL,
    variant         text        NOT NULL CHECK (variant IN ('main', 'pm_lags')),
    season          smallint    NOT NULL,
    pm25_obs        double precision,                 -- clean.delhi_daily (valid city-days)
    pm25_pred       double precision NOT NULL,        -- out-of-fold nowcast (µg/m³)
    pm25_nofire     double precision,                 -- same model, fire features at "no burning"
    fire_ugm3       double precision,                 -- pm25_pred - pm25_nofire
    stubble_share   double precision CHECK (stubble_share BETWEEN 0 AND 1),
    share_lo        double precision CHECK (share_lo BETWEEN 0 AND 1),  -- 5th pct, bootstrap
    share_hi        double precision CHECK (share_hi BETWEEN 0 AND 1),  -- 95th pct, bootstrap
    shap_fire_ugm3  double precision,                 -- TreeSHAP fire group, in µg/m³
    run_id          text        NOT NULL,             -- MLflow run (experiment attribution)
    created_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (date_ist, variant)
);
