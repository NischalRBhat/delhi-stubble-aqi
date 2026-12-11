# Data dictionary (raw & reference layers)

All raw timestamps are UTC (`*_ts_utc`, `timestamptz`). Daily tables (Phase 2) use IST days (ADR-002).
Coordinates are WGS84 degrees. The study bbox is lon 73.5–78.5, lat 27.5–32.5.

## raw.fire_points: NASA FIRMS active-fire detections
Source: FIRMS area API (CSV), one row per detected fire pixel. Key: (`source`, `acq_ts_utc`, `lat`, `lon`).

| Column | Unit | Description / caveats |
|---|---|---|
| source | – | FIRMS product, e.g. `VIIRS_NOAA20_SP`. Standard (`_SP`) for history, near-real-time (`_NRT`) after the SP coverage ends |
| acq_ts_utc | UTC | Satellite overpass time (`acq_date` + `acq_time` HHMM). VIIRS overpasses are around 13:30 and 01:30 local time, so fires burning at other times are missed |
| lat, lon | deg | Pixel centre. VIIRS pixel ≈ 375 m, MODIS ≈ 1 km |
| frp | MW | Fire radiative power: a proxy for burn intensity and smoke emission |
| confidence | l/n/h | Normalised confidence. MODIS 0–100 is mapped <30→l, <80→n, else h |
| confidence_raw | – | As delivered |
| daynight | D/N | Day or night detection |
| satellite, instrument, version | – | e.g. N20 / VIIRS / 2.0NRT |
| brightness, bright_t31 | K | VIIRS I4/I5 or MODIS 21/31 brightness temperatures |
| scan, track | km | Pixel size along scan/track (larger at the swath edges) |
| country, state | – | From point-in-polygon against `ref.admin_areas`. `outside` = no polygon matched |

**Caveats:**
- Several satellites (S-NPP, NOAA-20, NOAA-21, MODIS) can detect the same fire. Rows aren't de-duplicated across products; aggregation handles it (Phase 2).
- Cloud and thick smoke hide fires; small fires are under-detected.
- The bbox includes Pakistani Punjab, whose fires can also be transported towards Delhi.

## raw.stations / raw.sensors: OpenAQ locations within 25 km of Delhi
| Column | Description |
|---|---|
| location_id | OpenAQ location id (one monitoring station) |
| name, provider, owner | e.g. "Anand Vihar", CPCB |
| lat, lon, distance_km | Position and distance from the Delhi reference point (28.61 N, 77.21 E) |
| first_ts_utc, last_ts_utc | Data availability range reported by OpenAQ |
| sensor_id, parameter, units | One sensor per pollutant per station. Only `pm25`/`pm10` are kept |
| sensors.first_ts_utc, sensors.last_ts_utc | The sensor's own availability range (`/sensors/{id}`, migration 004). Stations replace sensors over time, so this is narrower than the station range |

## raw.aq_measurements: hourly sensor values (OpenAQ `/sensors/{id}/hours`)
Key: (`sensor_id`, `ts_utc`).

| Column | Unit | Description / caveats |
|---|---|---|
| ts_utc | UTC | **Start** of the hour |
| value | µg/m³ | Hourly mean as delivered. **Not QC'd.** Expect sentinel values (985, 999), negatives, flatlines and spikes; Phase 2 QC removes them |
| coverage_pct | % | Share of expected sub-hourly readings present |

**Quirk (seen 2026-12-05, CPCB sensor 23534):** OpenAQ returns *overlapping* 1-hour periods every 30 min (starts at :00 and :30 UTC), each built from 2 raw readings, so `coverage_pct` = 200. Stored as delivered (~48 rows/day). Phase 2 (step 2.1) must pick one series per hour; :30 UTC starts are whole IST hours.

**Known coverage gaps (OpenAQ-side, PM2.5, reference providers).** Confirmed by direct API probes
returning 0 hours; nothing was imputed. Excused in the DQ check `aq_peak_season_station_coverage`.

| Period (IST days) | Sensors reporting | Note |
|---|---|---|
| 2018-11-20 .. 2018-11-30 | 1 | Outage across CPCB/caaqm |
| 2019-10-31 .. 2019-11-10 | 1 | Peak-season outage (sensor 14860 probe: 0 hours on 2019-11-03) |
| 2021-10-01 .. 2021-10-12 | 1 | Early-season outage |
| 2022-10-16 .. 2025-01-31 | 1 (AirNow US Embassy) | Old CPCB sensors end, new ones start 2025; ADR-004 |
| 2026-10-24 .. 2026-10-26 | 1 | Short outage |

## raw.weather_hourly: ERA5 reanalysis via the Open-Meteo archive (`models=era5`, ~0.25°)
Key: (`grid_id`, `ts_utc`). Grid points are in `ref.grid_points`.

| Column | Unit | Description |
|---|---|---|
| ws10, wd10 / ws100, wd100 | m/s, ° | Wind speed and direction (direction the wind comes **from**) at 10 m / 100 m |
| u10, v10, u100, v100 | m/s | Derived eastward/northward components: u = −ws·sin(wd), v = −ws·cos(wd) |
| t2m, dewpoint | °C | 2 m temperature and dew point |
| rh | % | 2 m relative humidity |
| precip | mm | Hourly precipitation |
| sp | hPa | Surface pressure |
| blh | m | Boundary-layer height. Low values (night, winter) trap pollution |

**Caveats:** this is reanalysis, not observations; it is about 5 days behind real time. Recent hours come from `raw.weather_live` (below); features use ERA5 wherever it exists.


**Known gap:** `blh` is null for all grid points from 2024-01-01 to 2024-06-30. Open-Meteo returned nulls, and a re-probe on 2026-12-07 still did (ADR-006). All other variables are complete.

## raw.weather_live: Open-Meteo forecast API, model `ecmwf_ifs` (migration 010, ADR-010)
Key: (`grid_id`, `ts_utc`). Same columns and units as `raw.weather_hourly`, plus `model` and `fetched_at`. Written only by the daily refresh (`python -m aqi.ingest weather_live`), uncached: the recent past and today up to the fetch time, never forecast hours. `features.build` uses a live row only when ERA5 has no row for the same point and hour. Versus ERA5 at Delhi: wind speed −0.66 m/s, RH −7 points, BLH +22 m (no bias correction).

## clean.* (built by `uv run python -m aqi.clean all`; IST days; definitions PLAN §5)

| Table | Key | Contents / rules |
|---|---|---|
| clean.aq_hourly | sensor_id, ts_utc | Raw hourly PM plus a `qc_flags` bitmask (0 = passed). Bits: 1 overlapping :00 period (one reading per sensor and IST hour is kept, preferring the :30-UTC / IST-aligned one) · 2 value ≤ 0, > 1000 or null · 4 sentinel 985/999 · 8 flatline ≥ 4 h · 16 isolated spike > 5× the centred 24 h median · 32 PM2.5 > PM10 (not applicable yet: PM10 not ingested). Rows are kept, not deleted |
| clean.station_daily | location_id, date_ist, parameter | Mean of QC-passed hours (several sensors of one location are averaged per hour first); `n_hours`, `n_flagged`; `is_valid` = n_hours ≥ 12 (ADR-005); `site_key` = name stem + agency, which groups CPCB/caaqm mirrors and re-listed IDs |
| clean.delhi_daily | date_ist | **Target.** Median over sites of valid station-day means (one location per site: CPCB first, then most hours); p25/p75; `n_stations` = sites; `is_valid` = ≥ 10 sites. Invalid days are never imputed (ADR-006). `pm10` reserved |
| clean.fire_daily | date_ist, family, state, ring_km | Detections by IST day of acquisition. `family` merges SP+NRT of one satellite. Ring = great-circle distance from 28.61 N 77.21 E (0-150/150-300/300-500/500+ km). `n`, `n_hi` (confidence n/h), `frp_sum` (MW), `frp_p90`. Sparse: only groups with detections |
| clean.weather_daily | grid_id, date_ist | Daily means; vector-mean u/v; `precip_sum`; `blh_min`, `blh_night_min` (00:00–06:59 IST, known before the 18:00 issue time); `calm_hours` (ws10 < 1 m/s). The first and last days are partial (UTC→IST shift) |

QC volumes (full rebuild, 2026-12-07): 1,847,252 raw rows → 512,331 overlap rows set aside → of the remaining rows, range 1.93%, sentinel 0.01%, flatline 0.22%, spike 0.04%; total removed 2.20%.

## features.daily (built by `uv run python -m aqi.features`; migration 006)

| Column | Description |
|---|---|
| date_ist | Issue day T (IST); forecast issued 18:00 IST |
| build_hash | Content hash of the whole table; the same table is in `data/features/features_<hash>.parquet` |
| features | jsonb name → value (null = missing). Names, formulas and timing: `docs/features.md` |
| y_h1..y_h3 | Delhi daily PM2.5 of T+1..T+3 (valid city-days only) |

## ml.model_registry (written by `uv run python -m aqi.models.registry`; migration 007)

| Column | Description |
|---|---|
| model_id | Surrogate key |
| run_id, horizon, model_name | Natural key: MLflow run (experiment `forecast`), h ∈ 1–3, e.g. `lightgbm_conformal` |
| quantile | NULL = point model; its p10/p90 come from the split-conformal residuals in the model's JSON |
| trained_at | Start time of the MLflow run that trained it |
| cv_mae / holdout_mae | LOSO 2018–2021 mean MAE / 2025 holdout MAE (µg/m³) |
| path | Booster file (`models/final/lightgbm_h{h}.txt`, gitignored); a JSON next to it holds features, calibration residuals and severe threshold. Both are also MLflow artifacts (`final_models/`) |
| data_hash, git_sha | features.daily build hash and code version |
| is_active | At most one active model per horizon (partial unique index) |
| notes | Caveats (e.g. holdout performance) |

## ml.predictions (written by `uv run python -m aqi.models.predict`; migration 009)

Forecasts of the active models in `ml.model_registry`, rebuilt from their saved files (ADR-009). Upsert on (`run_id`, `issue_date`, `horizon`). Default window: issue days from 2025-01-01, which are out of sample for the final models. Only days with some recent PM2.5 are predicted (the PLAN 4.1 scoring rule).

| Column | Description |
|---|---|
| run_id, model_name | Model (MLflow run, experiment `forecast`) |
| issue_date, horizon, target_date | Issued 18:00 IST on issue_date; target_date = issue_date + horizon |
| p10, p50, p90 | µg/m³; p50 = point forecast, p10–p90 = split-conformal 80% interval |
| p_severe | P(PM2.5 > 250) from the calibration residuals |
| alert | p_severe ≥ the model's fixed threshold (chosen on the training seasons, 4.7) |

## ml.attribution_daily (written by `uv run python -m aqi.models.attribution`; migration 008)

One row per in-season IST day and variant (ADR-008). Upsert on (`date_ist`, `variant`); a rerun overwrites with the latest run. All values are out-of-fold (leave-one-season-out over 2018–2021, 2025, 2026).

| Column | Description |
|---|---|
| date_ist, season | Day and burning season |
| variant | `main` = no PM2.5 inputs; `pm_lags` = plus PM2.5 lags 1–7 and rolling means (lower bound) |
| pm25_obs | Delhi daily PM2.5 (clean.delhi_daily, valid days) |
| pm25_pred | Nowcast of that day (µg/m³) |
| pm25_nofire | Same model with every fire feature at its early-September (Sep 1–14) median |
| fire_ugm3 | pm25_pred − pm25_nofire |
| stubble_share | 1 − pm25_nofire / pm25_pred, clipped to [0, 1]. Attributable under model assumptions; not a chemical source apportionment |
| share_lo, share_hi | 5th / 95th percentile over replicate fold models (one more training season dropped, new seed) |
| shap_fire_ugm3 | Fire-group TreeSHAP in µg/m³: expm1(f) − expm1(f − φ_fire). Relative to the average training day, not to "no fire" |
| run_id | MLflow run (experiment `attribution`) |

NULL nofire/share columns = FIRMS outage day (fire features unknown).

Live rows: the daily refresh writes `pm_lags` rows for recent in-season days with `run_id = live:<git sha>` (`aqi.models.attribution_live`; point estimate from the full-data what-if model, band from its 7 drop-one-season models, so these are in-sample). The upsert only replaces rows whose run_id starts with `live:`; out-of-fold rows are never overwritten.

## ml.forecast_log (written by the daily refresh; migration 010)

The forecasts as first issued: insert-only (`ON CONFLICT DO NOTHING` on `run_id`, `issue_date`, `horizon`), so a re-run or later data never changes them. Same forecast columns as `ml.predictions`, plus:

| Column | Description |
|---|---|
| is_live | true when the row was written by the refresh for the issue day whose 18:00 IST cutoff had just passed (a real forecast); false for catch-up days predicted later |
| issued_at | When the row was written |

Realised error for monitoring (`aqi.models.monitoring`) uses `is_live` rows only; `ml.predictions` gives the separate retrospective series.

## ref.* (loaded by `scripts/load_ref.py` from `data_ref/`)
| Table | Description |
|---|---|
| ref.grid_points | 12 weather points. `role`: receptor (Delhi), path (Panipat, Karnal, Ambala), source (Punjab/Haryana farm districts) |
| ref.events | One row per day for Diwali (2018–2026, New Delhi Lakshmi Puja date), odd-even 2019 and the COVID lockdown 2020, from `data_ref/events.csv`. All rows verified against the cited `source_url` on 2026-12-10 (ADR-012); `tests/test_ref_events.py` fails if a year lacks its Diwali. GRAP stages and firecracker bans are **not** included: no feature uses them, and no single authoritative archive of CAQM orders across 2018–2026 was found (press reports disagree on dates) |
| ref.admin_areas | Natural Earth 10m admin-1 polygons (WKT) intersecting the bbox (+1° buffer), including Pakistani Punjab |

## meta.*
| Table | Description |
|---|---|
| meta.migrations | Applied SQL migrations and their checksums |
| meta.ingest_log | One row per ingest window: source, dates, rows, status, redacted error |
| meta.dq_results | Results of `scripts/dq.py` runs |
| meta.refresh_runs | One row per daily refresh (`scripts/daily_refresh.py`, migration 010): window, status (running / success / partial / failed), per-step status, seconds and detail (`steps`), and a `summary` (freshness, issued forecast, severe alert, monitoring). The same JSON goes to `logs/refresh_<time>.json` |
