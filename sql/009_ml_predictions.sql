-- 009: stored forecasts (PLAN §8, ADR-009). Written by `python -m aqi.models.predict` from the
-- active models in ml.model_registry; the API only reads. Upsert on (run_id, issue_date, horizon).

CREATE TABLE IF NOT EXISTS ml.predictions (
    run_id       text        NOT NULL,              -- MLflow run of the model (ml.model_registry)
    issue_date   date        NOT NULL,              -- forecast issued 18:00 IST on this day
    horizon      smallint    NOT NULL CHECK (horizon BETWEEN 1 AND 3),
    target_date  date        NOT NULL,
    model_name   text        NOT NULL,
    p10          double precision NOT NULL,         -- µg/m³, split-conformal 80 percent interval
    p50          double precision NOT NULL,
    p90          double precision NOT NULL,
    p_severe     double precision CHECK (p_severe BETWEEN 0 AND 1),  -- P(PM2.5 > 250)
    alert        boolean     NOT NULL,              -- p_severe >= the model's fixed threshold
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, issue_date, horizon),
    CHECK (target_date = issue_date + horizon)
);

CREATE INDEX IF NOT EXISTS predictions_issue ON ml.predictions (issue_date);
