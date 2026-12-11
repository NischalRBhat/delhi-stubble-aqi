-- Data-quality checks. Each block: "-- name: <check_name>" then ONE query returning
-- (passed boolean, details text). Run with: uv run python scripts/dq.py
-- Checks on raw.* are structural; value plausibility is handled by QC in Phase 2.

-- name: ingest_no_unresolved_failures
SELECT count(*) = 0, count(*) || ' failed windows with no later success: ' ||
       coalesce(string_agg(DISTINCT source, ', '), '-')
FROM meta.ingest_log f
WHERE f.status = 'failed'
  AND NOT EXISTS (SELECT 1 FROM meta.ingest_log s WHERE s.status = 'success'
                  AND s.source = f.source AND s.window_start = f.window_start
                  AND s.window_end = f.window_end);

-- name: weather_hours_complete
WITH d AS (
  SELECT grid_id, (ts_utc AT TIME ZONE 'UTC')::date AS day, count(*) n
  FROM raw.weather_hourly GROUP BY 1, 2)
SELECT count(*) FILTER (WHERE n <> 24) = 0,
       count(*) FILTER (WHERE n <> 24) || ' grid-days without 24 hours (of ' || count(*) || ')'
FROM d;

-- name: weather_all_grid_points_present
SELECT count(DISTINCT w.grid_id) = (SELECT count(*) FROM ref.grid_points),
       count(DISTINCT w.grid_id) || ' of ' || (SELECT count(*) FROM ref.grid_points) || ' grid points'
FROM raw.weather_hourly w;

-- name: weather_values_plausible
SELECT count(*) = 0, count(*) || ' rows outside plausible ranges'
FROM raw.weather_hourly
WHERE t2m NOT BETWEEN -15 AND 55 OR rh NOT BETWEEN 0 AND 100 OR ws100 NOT BETWEEN 0 AND 70
   OR blh NOT BETWEEN 0 AND 7000 OR precip < 0 OR sp NOT BETWEEN 800 AND 1100;

-- name: fire_points_in_bbox
SELECT count(*) = 0, count(*) || ' fire points outside study bbox'
FROM raw.fire_points
WHERE lon NOT BETWEEN 73.5 AND 78.5 OR lat NOT BETWEEN 27.5 AND 32.5;

-- name: fire_points_not_in_future
SELECT count(*) = 0, count(*) || ' fire points in the future' FROM raw.fire_points
WHERE acq_ts_utc > now();

-- name: fire_frp_non_negative
SELECT count(*) = 0, count(*) || ' fire points with negative FRP' FROM raw.fire_points
WHERE frp < 0;

-- name: fire_points_state_tagged
SELECT count(*) = 0, count(*) || ' fire points without state tag (run: python -m aqi.ingest tag)'
FROM raw.fire_points WHERE state IS NULL;

-- name: fire_peak_days_have_fires
-- Every Oct 20 - Nov 15 day in loaded years should have at least one detection.
WITH yrs AS (SELECT DISTINCT extract(year FROM acq_ts_utc)::int y FROM raw.fire_points),
days AS (SELECT gs::date d FROM yrs,
         generate_series(make_date(y, 10, 20), make_date(y, 11, 15), '1 day') gs
         WHERE gs < now()),
hit AS (SELECT DISTINCT (acq_ts_utc AT TIME ZONE 'UTC')::date d FROM raw.fire_points)
SELECT count(*) = 0, count(*) || ' peak-season days with zero detections'
FROM days LEFT JOIN hit USING (d) WHERE hit.d IS NULL;

-- name: aq_not_in_future
SELECT count(*) = 0, count(*) || ' AQ rows in the future' FROM raw.aq_measurements
WHERE ts_utc > now();

-- name: aq_sensors_have_station
SELECT count(*) = 0, count(*) || ' sensors without a station row'
FROM raw.sensors se LEFT JOIN raw.stations st USING (location_id) WHERE st.location_id IS NULL;

-- name: aq_peak_season_station_coverage
-- Informational threshold: >= 10 PM2.5 sensors reporting on Oct-Nov days (PLAN §5).
WITH d AS (
  SELECT (m.ts_utc AT TIME ZONE 'Asia/Kolkata')::date AS day_ist, count(DISTINCT m.sensor_id) AS n
  FROM raw.aq_measurements m JOIN raw.sensors s USING (sensor_id)
  WHERE s.parameter = 'pm25' AND extract(month FROM m.ts_utc) IN (10, 11)
  GROUP BY 1),
-- Known OpenAQ-side outages (verified by direct API probes; docs/data_dictionary.md, ADR-004).
-- Excluded so the check still flags any NEW low-coverage day.
known AS (
  SELECT * FROM (VALUES
    ('2018-11-20'::date, '2018-11-30'::date),
    ('2019-10-31', '2019-11-10'),
    ('2021-10-01', '2021-10-12'),
    ('2022-10-16', '2025-01-31'),
    ('2026-10-24', '2026-10-26')) v(a, b)),
e AS (
  SELECT d.*, EXISTS (SELECT 1 FROM known k WHERE d.day_ist BETWEEN k.a AND k.b) AS excused FROM d)
SELECT count(*) FILTER (WHERE n < 10 AND NOT excused) = 0,
       count(*) FILTER (WHERE n < 10 AND NOT excused) || ' of ' || count(*) ||
       ' Oct-Nov days with < 10 PM2.5 sensors reporting (' ||
       count(*) FILTER (WHERE excused) || ' days in documented outages excused)'
FROM e;
