-- 003: reference tables (small, hand-curated; loaded from data_ref/ by scripts/load_ref.py)

CREATE TABLE IF NOT EXISTS ref.grid_points (
    grid_id  text PRIMARY KEY,
    name     text NOT NULL,
    lat      double precision NOT NULL,
    lon      double precision NOT NULL,
    role     text NOT NULL CHECK (role IN ('receptor', 'path', 'source'))
);

CREATE TABLE IF NOT EXISTS ref.events (
    event_date   date    NOT NULL,
    event_type   text    NOT NULL,     -- diwali, grap_stage, firecracker_ban, odd_even, lockdown, ...
    description  text,
    verified     boolean NOT NULL DEFAULT false,
    source_url   text,
    PRIMARY KEY (event_date, event_type)
);

CREATE TABLE IF NOT EXISTS ref.admin_areas (
    area_id   text PRIMARY KEY,       -- e.g. IN-PB, PK-PB
    country   text NOT NULL,
    state     text NOT NULL,
    geom_wkt  text NOT NULL,          -- WGS84 polygon / multipolygon (no PostGIS, see ADR-001)
    source    text NOT NULL
);
