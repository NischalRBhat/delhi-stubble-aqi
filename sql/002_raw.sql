-- 002: raw tables (data as received from APIs). See docs/PLAN.md §8 and docs/data_dictionary.md.

-- NASA FIRMS active-fire detections
CREATE TABLE IF NOT EXISTS raw.fire_points (
    source         text             NOT NULL,  -- FIRMS product, e.g. VIIRS_NOAA20_SP
    acq_ts_utc     timestamptz      NOT NULL,  -- acq_date + acq_time (UTC)
    lat            double precision NOT NULL,
    lon            double precision NOT NULL,
    frp            real,                       -- fire radiative power, MW
    confidence     text,                       -- normalised: l / n / h
    confidence_raw text,                       -- as delivered (VIIRS l/n/h, MODIS 0-100)
    daynight       char(1),                    -- D / N
    satellite      text,
    instrument     text,
    brightness     real,                       -- VIIRS bright_ti4 / MODIS brightness (K)
    bright_t31     real,                       -- VIIRS bright_ti5 / MODIS bright_t31 (K)
    scan           real,
    track          real,
    version        text,
    country        text,                       -- filled by state tagging (ingest.boundaries)
    state          text,
    ingested_at    timestamptz      NOT NULL DEFAULT now(),
    PRIMARY KEY (source, acq_ts_utc, lat, lon)
);
CREATE INDEX IF NOT EXISTS fire_points_ts_idx ON raw.fire_points (acq_ts_utc);
CREATE INDEX IF NOT EXISTS fire_points_untagged_idx ON raw.fire_points (acq_ts_utc) WHERE state IS NULL;

-- OpenAQ locations (monitoring stations) and their sensors
CREATE TABLE IF NOT EXISTS raw.stations (
    location_id     integer PRIMARY KEY,       -- OpenAQ location id
    name            text,
    lat             double precision,
    lon             double precision,
    provider        text,
    owner           text,
    timezone        text,
    first_ts_utc    timestamptz,
    last_ts_utc     timestamptz,
    distance_km     real,                      -- from Delhi reference point
    ingested_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS raw.sensors (
    sensor_id    integer PRIMARY KEY,          -- OpenAQ sensor id
    location_id  integer NOT NULL REFERENCES raw.stations (location_id),
    parameter    text    NOT NULL,             -- pm25 / pm10
    units        text,
    ingested_at  timestamptz NOT NULL DEFAULT now()
);

-- Hourly values per sensor (OpenAQ /sensors/{id}/hours)
CREATE TABLE IF NOT EXISTS raw.aq_measurements (
    sensor_id     integer          NOT NULL REFERENCES raw.sensors (sensor_id),
    ts_utc        timestamptz      NOT NULL,   -- start of the hour (UTC)
    value         double precision,
    coverage_pct  real,                        -- share of expected raw values present
    ingested_at   timestamptz      NOT NULL DEFAULT now(),
    PRIMARY KEY (sensor_id, ts_utc)
);
CREATE INDEX IF NOT EXISTS aq_measurements_ts_idx ON raw.aq_measurements (ts_utc);

-- Hourly ERA5 weather from Open-Meteo per grid point
CREATE TABLE IF NOT EXISTS raw.weather_hourly (
    grid_id      text             NOT NULL,
    ts_utc       timestamptz      NOT NULL,
    ws10         real,   -- wind speed 10 m, m/s
    wd10         real,   -- wind direction 10 m, degrees (from)
    ws100        real,   -- wind speed 100 m, m/s
    wd100        real,   -- wind direction 100 m, degrees (from)
    u10          real,   -- eastward component 10 m, m/s (derived)
    v10          real,   -- northward component 10 m, m/s (derived)
    u100         real,
    v100         real,
    t2m          real,   -- °C
    rh           real,   -- %
    dewpoint     real,   -- °C
    precip       real,   -- mm
    sp           real,   -- surface pressure, hPa
    blh          real,   -- boundary layer height, m
    ingested_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (grid_id, ts_utc)
);
