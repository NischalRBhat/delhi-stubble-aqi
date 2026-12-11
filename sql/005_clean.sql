-- 005: clean layer (QC'd hourly AQ, IST-daily tables). Rebuilt deterministically from raw.*
-- by `python -m aqi.clean`, using idempotent upserts. Definitions: PLAN §5, ADR-002, ADR-004.

-- Hourly PM values with a QC bitmask (0 = passed). Flagged rows are kept so removals are explainable.
-- Bits: 1 overlapping :00 period (OpenAQ quirk) · 2 out of range · 4 sentinel · 8 flatline
--       16 isolated spike · 32 PM2.5 > PM10 at the same station-hour
CREATE TABLE IF NOT EXISTS clean.aq_hourly (
    sensor_id    integer          NOT NULL REFERENCES raw.sensors (sensor_id),
    ts_utc       timestamptz      NOT NULL,
    location_id  integer          NOT NULL,
    parameter    text             NOT NULL,
    value        double precision,
    qc_flags     smallint         NOT NULL,
    PRIMARY KEY (sensor_id, ts_utc)
);
CREATE INDEX IF NOT EXISTS aq_hourly_loc_ts_idx ON clean.aq_hourly (location_id, ts_utc);

-- One row per station (OpenAQ location) per IST day, from QC-passed hours only.
-- site_key groups locations that are the same physical monitor (CPCB vs caaqm mirror, re-listed IDs).
CREATE TABLE IF NOT EXISTS clean.station_daily (
    location_id  integer          NOT NULL,
    date_ist     date             NOT NULL,
    parameter    text             NOT NULL,
    site_key     text             NOT NULL,
    provider     text,
    mean         double precision NOT NULL,
    n_hours      smallint         NOT NULL,   -- QC-passed hours in the IST day
    n_flagged    smallint         NOT NULL,   -- hours removed by QC (bits 2..32; overlap rows excluded)
    is_valid     boolean          NOT NULL,   -- n_hours >= 18 (PLAN §5)
    PRIMARY KEY (location_id, date_ist, parameter)
);

-- City-level daily target: median over sites of valid station-days (one location per site).
-- Rows exist for every day with >= 1 valid site; is_valid marks city-days with >= 10 sites.
CREATE TABLE IF NOT EXISTS clean.delhi_daily (
    date_ist     date             PRIMARY KEY,
    pm25         double precision,
    p25          double precision,
    p75          double precision,
    n_stations   smallint         NOT NULL,
    is_valid     boolean          NOT NULL,
    pm10         double precision             -- reserved: PM10 not ingested yet (PLAN §15)
);

-- Fire activity per IST day of detection, satellite family, state and distance ring from Delhi.
-- Sparse: only groups with >= 1 detection. family merges SP and NRT of the same satellite.
CREATE TABLE IF NOT EXISTS clean.fire_daily (
    date_ist     date             NOT NULL,
    family       text             NOT NULL,   -- VIIRS_SNPP / VIIRS_NOAA20 / VIIRS_NOAA21 / MODIS
    state        text             NOT NULL,
    ring_km      text             NOT NULL,   -- 0-150 / 150-300 / 300-500 / 500+
    n            integer          NOT NULL,
    n_hi         integer          NOT NULL,   -- confidence nominal or high
    frp_sum      double precision NOT NULL,   -- MW
    frp_p90      double precision,
    PRIMARY KEY (date_ist, family, state, ring_km)
);

-- Weather per grid point per IST day.
CREATE TABLE IF NOT EXISTS clean.weather_daily (
    grid_id        text             NOT NULL,
    date_ist       date             NOT NULL,
    n_hours        smallint         NOT NULL,
    t2m_mean       real, t2m_min real, t2m_max real,
    rh_mean        real,
    dewpoint_mean  real,
    sp_mean        real,
    precip_sum     real,
    ws10_mean      real,
    ws100_mean     real,
    u10_mean       real, v10_mean real,      -- vector means (direction-safe)
    u100_mean      real, v100_mean real,
    blh_mean       real,
    blh_min        real,
    blh_night_min  real,                     -- min over 00:00-06:59 IST (known before 18:00 issue time)
    calm_hours     smallint,                 -- hours with ws10 < 1 m/s
    PRIMARY KEY (grid_id, date_ist)
);
