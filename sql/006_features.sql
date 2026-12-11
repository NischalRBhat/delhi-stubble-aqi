-- 006: feature store (PLAN 3.4). One row per issue day T (IST). The feature set is wide and
-- evolves, so features are stored as jsonb; the exact table is also snapshotted to
-- data/features/features_<hash>.parquet. Rebuilt deterministically by `python -m aqi.features`.

CREATE TABLE IF NOT EXISTS features.daily (
    date_ist    date        PRIMARY KEY,           -- issue day T
    build_hash  text        NOT NULL,              -- hash of the whole feature table
    features    jsonb       NOT NULL,              -- name -> value (null = missing)
    y_h1        double precision,                  -- Delhi PM2.5 on T+1 (valid city-days only)
    y_h2        double precision,
    y_h3        double precision,
    built_at    timestamptz NOT NULL DEFAULT now()
);
