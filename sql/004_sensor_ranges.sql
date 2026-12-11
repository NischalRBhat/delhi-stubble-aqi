-- 004: per-sensor availability range (OpenAQ /sensors/{id} datetimeFirst/Last).
-- Stations replace sensors over time, so the station range overstates each sensor's range.

ALTER TABLE raw.sensors ADD COLUMN IF NOT EXISTS first_ts_utc timestamptz;
ALTER TABLE raw.sensors ADD COLUMN IF NOT EXISTS last_ts_utc  timestamptz;
