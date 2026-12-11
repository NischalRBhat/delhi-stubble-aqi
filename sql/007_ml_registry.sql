-- 007: model registry (PLAN §8, 4.12). One row per registered model; at most one active model
-- per horizon. Model files live in MLflow artifacts (and models/final/ locally).

CREATE TABLE IF NOT EXISTS ml.model_registry (
    model_id     bigserial   PRIMARY KEY,
    run_id       text        NOT NULL,              -- MLflow run holding the artifacts
    horizon      smallint    NOT NULL CHECK (horizon BETWEEN 1 AND 3),
    quantile     double precision,                  -- NULL = point model (+ conformal interval)
    model_name   text        NOT NULL,
    trained_at   timestamptz NOT NULL,
    cv_mae       double precision,                  -- LOSO 2018-2021 mean MAE (µg/m³)
    holdout_mae  double precision,                  -- 2025 holdout MAE (µg/m³), PLAN 4.11
    path         text        NOT NULL,              -- artifact path relative to the project
    data_hash    text,
    git_sha      text,
    is_active    boolean     NOT NULL DEFAULT false,
    notes        text,
    UNIQUE (run_id, horizon, model_name)
);

CREATE UNIQUE INDEX IF NOT EXISTS model_registry_one_active
    ON ml.model_registry (horizon) WHERE is_active;
