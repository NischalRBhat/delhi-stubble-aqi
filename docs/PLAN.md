# Delhi Stubble-Burning → AQI: Project Plan

> Living document. The checkboxes in §12 are the single source of truth for progress.
> Each step lists **What** (the task), **How** (the approach) and **Done when** (the acceptance check).
> Last updated: 2026-12-02

---

## Contents
1. Pitch · 2. Why this project · 3. Questions & success criteria · 4. Scope & non-goals · 5. Key definitions
6. Data sources · 7. Architecture · 8. Database design · 9. Feature design · 10. Modeling & evaluation design
11. Cross-cutting engineering standards · **12. Phases & steps** · 13. Risks · 14. Limitations & ethics
15. Open decisions · 16. Timeline · 17. Resume & interview kit · 18. Glossary · 19. References · 20. Progress log

---

## 1. Pitch

**How much of Delhi's October–November PM2.5 comes from crop-residue fires in Punjab and Haryana, and can we forecast bad-air days 1–3 days ahead?**

The project is end-to-end: satellite fire detections, ground air-quality sensors and weather reanalysis feed a PostgreSQL warehouse. ML models produce forecasts and attribution, served through an API and a dashboard. A daily automated refresh keeps it current.

## 2. Why this is a strong resume project

| Signal recruiters look for | Where this project shows it |
|---|---|
| Real, messy, multi-source data | NASA FIRMS (satellite), OpenAQ/CPCB (ground sensors), ERA5 (reanalysis) |
| SQL / data engineering | Layered schemas, idempotent incremental ingestion, data-quality checks, views |
| Domain-driven feature engineering | Wind-transport-weighted fire load, boundary-layer and ventilation physics |
| ML rigor | Baselines, time-aware CV, leakage tests, quantile intervals, ablations |
| Causal / explainability thinking | SHAP + counterfactual "no-fire" scenario, control days, uncertainty bands |
| MLOps | MLflow, reproducible env, daily pipeline, monitoring, Docker, CI |
| Product & communication | API, interactive dashboard, README with findings, model card, blog post |

The story for interviews: *"I took a public-health question, turned it into a measurable ML problem, built the data platform, showed the model beats sensible baselines, quantified the fires' contribution with honest uncertainty, and shipped it."*

## 3. Research questions & success criteria

| # | Question | Output | Success criterion |
|---|---|---|---|
| Q1 | **Attribution:** what share of Delhi PM2.5 on day *d* is linked to upwind fires? | `stubble_share` per day with a 90% band | Peak-season estimates are physically plausible: near 0 on east-wind days and broadly in line with published ranges (roughly 10–40% on peak days). Bands come from bootstrap |
| Q2 | **Forecast:** Delhi daily-mean PM2.5 at t+1, t+2, t+3 | p10/p50/p90 per horizon | t+1 MAE in Oct–Nov ≥15% better than persistence; p10–p90 coverage 75–85% |
| Q3 | **Alerting:** will tomorrow be "Severe" (PM2.5 > 250 µg/m³)? | Probability / flag | Recall ≥ 0.7 at precision ≥ 0.5 on held-out seasons |
| Q4 | **Insight:** which conditions turn fires into smog episodes? | EDA figures + SHAP interaction plots | 3–5 clear, defensible findings in the README |

**Metrics glossary:** MAE (main metric, in µg/m³ and easy to explain), RMSE, MAPE on log scale, skill score = 1 − MAE_model / MAE_persistence, pinball loss for quantiles, interval coverage, precision/recall for the Severe class.

## 4. Scope & non-goals

**In scope:** Delhi city-level daily PM2.5 (and PM10 as a secondary target), fires in Punjab, Haryana, western UP and Delhi NCR, burning seasons 2018–2025, a daily refresh during the live season.

**Non-goals (explicitly out of scope, so the project gets finished):**
- Station-level or hyper-local maps (a stretch goal at most).
- A full chemical-transport model or real HYSPLIT trajectories. A wind-based proxy is used instead and the trade-off is documented.
- True operational forecasting with forecast weather. Training uses reanalysis as a stand-in; see §14.
- A mobile app, user accounts, or a paid cloud deployment.

## 5. Key definitions (decide once, use everywhere)

| Term | Definition |
|---|---|
| **Local day** | Calendar day in IST (UTC+5:30). Raw data is stored in UTC; daily aggregates use IST days because that is how Delhi AQI is reported |
| **Delhi daily PM2.5** | Median across valid sites of each station's daily mean (CPCB/caaqm mirrors count once). A station-day is valid with ≥12 hourly values that pass QC (ADR-005; originally 18). A city-day is valid with ≥10 valid sites |
| **Burning season** | Sep 15 – Dec 15. "Peak" is Oct 15 – Nov 20 |
| **Season ID** | The year of the season, e.g. `2023` covers Sep 15 – Dec 15 2023 |
| **Issue time** | 18:00 IST on day *T* (the forecast is made that evening) |
| **Horizon h** | The target is the Delhi daily PM2.5 of day *T+h*, h ∈ {1, 2, 3} |
| **Study area (bbox)** | lon 73.5–78.5, lat 27.5–32.5 (Punjab, Haryana, Delhi, north-western UP) |
| **Delhi reference point** | 28.61 N, 77.21 E (India Gate). Distances and bearings are measured from here |
| **AQI category (PM2.5, 24 h, Indian NAQI)** | Good 0–30 · Satisfactory 31–60 · Moderate 61–90 · Poor 91–120 · Very Poor 121–250 · Severe > 250 |

## 6. Data sources

### 6.1 NASA FIRMS (fire detections)
- **What:** active-fire points, each with lat, lon, acquisition date and time (UTC), FRP (fire radiative power, MW), confidence, day/night flag and satellite.
- **Products:** VIIRS S-NPP, NOAA-20 and NOAA-21 at 375 m (primary) and MODIS at 1 km (secondary, longer history). Use `*_SP` (standard processing, archive) for history and `*_NRT` (near real-time) for the live refresh.
- **Access:** `https://firms.modaps.eosdis.nasa.gov/api/area/csv/{MAP_KEY}/{SOURCE}/{W,S,E,N}/{DAY_RANGE}/{START_DATE}`. DAY_RANGE is 1–10, so history is pulled in 10-day chunks. There is a transaction quota per 10 minutes (check `/mapserver/mapkey_status/`). For very large history, the FIRMS archive download form is an alternative.
- **Volume:** on the order of 10⁵ detections per peak season across sensors.
- **Gotchas:** S-NPP and NOAA-20 often detect the same fire, so the same burn can appear twice; this is handled by aggregation, not deletion. Cloud and haze hide fires. Satellite overpasses are only around 13:30 and 01:30 local time, so afternoon burning is over-represented. VIIRS confidence is categorical (l/n/h) while MODIS is 0–100.
- **License:** NASA open data; cite FIRMS in the README.

### 6.2 OpenAQ v3 (ground PM2.5 / PM10)
- **What:** hourly measurements from CPCB CAAQMS stations in Delhi (around 40), plus some other providers.
- **Access:** header `X-API-Key: $OPENAQ_API_KEY`. Find locations with `/v3/locations?coordinates=28.61,77.21&radius=25000`, filter to PM2.5/PM10 sensors, then pull `/v3/sensors/{id}/hours` (or `/measurements`) with `datetime_from`/`datetime_to` and pagination. Rate limits apply (per minute and per hour); use backoff.
- **Gotchas:** gaps of days to weeks, stuck values, 999/985 sentinel values, negative values, station moves, and timezone labels that must be checked (are timestamps the start or end of the hour?). Some older history may be missing; the fallback is CPCB CCR CSV exports.
- **License:** varies by provider (CC-BY for most); attribute OpenAQ and CPCB.

### 6.3 Open-Meteo Historical Weather API (ERA5 / ERA5-Land)
- **What:** hourly 10 m and 100 m wind speed and direction, 2 m temperature, RH, dew point, precipitation, surface pressure and boundary-layer height (if exposed; verify in Phase 1).
- **Access:** `https://archive-api.open-meteo.com/v1/archive?latitude=..&longitude=..&start_date=..&end_date=..&hourly=..&timezone=UTC`. No key; fair-use limits apply. Multiple coordinates can go in one call.
- **Grid:** about 12 points covering Delhi, Panipat, Karnal, Ambala, Patiala, Ludhiana, Bathinda, Sangrur, Amritsar, Hisar, Sirsa and Ferozepur, which spans the source region and the transport path.
- **Fallback:** Copernicus CDS (`cdsapi`, needs a free key) for ERA5 single levels: BLH, 850 hPa winds, and t2m vs t850 for an inversion proxy.
- **Live season:** the Open-Meteo **forecast** API (same variables) supplies future weather at inference time.

### 6.4 Boundaries & static data
- State polygons for Punjab, Haryana, Delhi and UP from Natural Earth admin-1 (simple, public domain) or GADM (finer; non-commercial license).
- Optional: cropland mask (ESA WorldCover) to separate farm fires from industrial or urban hot spots.

### 6.5 Event calendar (confounders) – hand-curated `ref.events`
- Diwali dates (verify before use): 2018-11-07, 2019-10-27, 2020-11-14, 2021-11-04, 2022-10-24, 2023-11-12, 2024-10-31, 2025-10-20.
- Policy events: GRAP stage changes, firecracker bans, odd-even 2019 (Nov 4–15), school closures, construction bans, and the COVID lockdown (2020, which affects the baseline).
- Source: news archives and CAQM orders. Keep a `source_url` column for every row.

### 6.6 Benchmarks
- CAMS PM2.5 forecast via the Open-Meteo Air Quality API: the "my model vs a physical model" comparison.
- Published stubble-share estimates (SAFAR/IITM, the IITK source-apportionment study, papers) for the attribution sanity check.

## 7. Architecture

```
 FIRMS API ──┐
 OpenAQ API ─┼─► src/aqi/ingest/*  ─────► PostgreSQL  raw.*      (append/upsert, ingest_log)
 Open-Meteo ─┤   (chunked, retried,                   │
 ref CSVs  ──┘    idempotent)                         ▼  SQL views + Python QC
                                                    clean.*     (QC'd, IST daily)
                                                      │
                                                      ▼  src/aqi/features
                                                    features.daily (+ snapshot to parquet)
                                                      │
                   ┌──────────────────────────────────┼────────────────────────────┐
                   ▼                                  ▼                            ▼
       models/baselines + train.py          models/attribution.py            MLflow (mlruns/)
       LGBM h=1..3, quantiles               SHAP + counterfactual
                   └──────────────┬───────────────────┘
                                  ▼
                       ml.predictions / ml.attribution_daily
                                  │
                 FastAPI (aqi.api) ◄──┴──► Streamlit dashboard (app/)
                                  ▲
              scripts/daily_refresh.py  (Task Scheduler / GitHub Actions cron)
```

## 8. Database design

**Database:** the one named in `PGDATABASE` (suggested `delhi_aqi`). **Schemas:** `raw`, `ref`, `clean`, `features`, `ml`, `meta`.

| Table | Key columns | Notes |
|---|---|---|
| `raw.fire_points` | `source, acq_ts_utc, lat, lon` (unique), `frp, confidence, daynight, satellite, state, district, ingested_at` | Index on `acq_ts_utc`. `state` is filled by a Python point-in-polygon step |
| `raw.stations` | `station_id` PK, `name, lat, lon, provider, first_seen, last_seen` | |
| `raw.aq_measurements` | PK `(station_id, ts_utc, parameter)`, `value, unit, ingested_at` | Index `(parameter, ts_utc)` |
| `raw.weather_hourly` | PK `(grid_id, ts_utc)`, `u10, v10, ws10, wd10, ws100, wd100, t2m, rh, dewpoint, precip, sp, blh` | Store both u/v components and speed/direction |
| `ref.grid_points` | `grid_id, name, lat, lon, role` | role = source / path / receptor |
| `ref.events` | `date, event_type, description, source_url` | Diwali, GRAP, bans |
| `ref.states` | `state, geom_wkt` | Stored as WKT because there is no PostGIS |
| `clean.station_daily` | `(station_id, date_ist, parameter)`, `mean, n_hours, qc_flags` | |
| `clean.delhi_daily` | `date_ist`, `pm25, pm10, n_stations, p25, p75` | Target table |
| `clean.fire_daily` | `date_ist, state, ring_km`, `count, frp_sum, frp_p90` | |
| `clean.weather_daily` | `date_ist, grid_id`, daily means and minimums, night BLH | |
| `features.daily` | `date_ist` PK + ~60 feature columns + targets `y_h1..y_h3` | Rebuilt deterministically |
| `ml.model_registry` | `run_id, horizon, quantile, trained_at, cv_mae, path, is_active` | Points at MLflow artifacts |
| `ml.predictions` | `(run_id, issue_date, horizon)`, `target_date, p10, p50, p90, created_at` | |
| `ml.attribution_daily` | `date_ist`, `pm25_obs, pm25_pred, pm25_nofire, stubble_share, share_lo, share_hi, run_id` | |
| `meta.ingest_log` | `id, source, window_start, window_end, rows_in, rows_upserted, status, error, started_at, finished_at` | Rerunning a window is safe |
| `meta.dq_results` | `check_name, run_at, passed, details` | Results of the data-quality checks |

DDL lives in numbered files `sql/001_schemas.sql`, `sql/002_raw.sql` and so on, applied in order by `scripts/migrate.py`, which records applied files in `meta.migrations`.

## 9. Feature design

All features for issue day *T* use only information available by 18:00 IST on *T* (weather for *T+h* is the exception; see §10.4).

| Group | Features | Why |
|---|---|---|
| **Persistence** | PM2.5 at T, T−1, T−2, T−7; 3- and 7-day rolling means; T−0 evening mean (12:00–18:00 IST) | Pollution is strongly autocorrelated; this is the baseline to beat |
| **Raw fire activity** | Count and ΣFRP per state, per distance ring (0–150, 150–300, 300–500 km), lags 0–3 days; season-to-date cumulative count | Volume of burning |
| **Transport-aware fire load (key feature)** | For each fire *i* on day *t*: bearing θᵢ and distance dᵢ from Delhi. Upwind check: angle(θᵢ, wind-from direction over the path) < 30°. Weight = FRPᵢ · exp(−dᵢ / (ws · τ)) for travel time τ ∈ {12, 24, 48 h}, with ws the mean 100 m wind speed at path grid points. Sum per day and add lags | Fires only matter if the wind carries the smoke to Delhi |
| **Meteorology at Delhi** | Wind speed; wind direction as sin and cos; night-time minimum BLH; ventilation index = ws × BLH; t2m; RH; dew-point depression; rain in the last 24 h; calm-hours count | Stagnant, shallow, humid nights trap pollution |
| **Meteorology on the path** | Mean 100 m u/v between Punjab and Delhi; share of hours with north-westerly flow | Transport efficiency |
| **Calendar & events** | Day of season, weekday, `is_diwali_window` (D−1 … D+2), GRAP stage, year index | Confounders and trend |
| **Interactions (for linear models)** | fire_load × (1/ventilation) | Tree models learn this on their own |

**Feature hygiene:** one function per group in `src/aqi/features/`, each with unit tests. A feature catalogue (`docs/features.md`) is generated from docstrings.

## 10. Modeling & evaluation design

### 10.1 Target & transforms
- Train on `log1p(pm25)` and report errors back in µg/m³. Separate models per horizon.
- Train on burning-season rows. Optionally add off-season rows with a sample weight; this is an ablation.

### 10.2 Validation scheme
- **Leave-one-season-out (LOSO):** 4 folds (2018…2021; ADR-004: OpenAQ has no city-wide Delhi PM2.5 for Nov 2022–2024). Train on the other seasons and test on the held-out one; October 2022 days are extra training rows only. Report the mean and the per-season numbers.
- **Final holdout:** the 2025 season is locked away until the end of Phase 4 and evaluated exactly once.
- Hyperparameter tuning uses inner LOSO on the training seasons only (Optuna, ~50 trials, small search space).
- Never shuffle; never use random K-fold.

### 10.3 Model ladder (each must justify the next)
1. Persistence (ŷ = PM2.5 at T).
2. Climatology (mean by day of season across the training years).
3. Ridge regression on persistence + met + fire features.
4. **LightGBM** point model (L1 / MAE objective).
5. LightGBM quantile models (α = 0.1, 0.5, 0.9), or conformalised intervals around the point model.
6. Stretch: a small temporal deep model. Keep it only if LOSO MAE improves by more than its variation across seasons.

### 10.4 The forecast-weather problem
Training uses observed (reanalysis) weather for *T+h*, which is "perfect forecast" information the live system won't have. Mitigations:
- (a) Report two model variants: **met-free** (no future weather; strictly honest) and **perfect-met** (an upper bound).
- (b) In live mode, feed the Open-Meteo forecast. Once a season of live data has been archived, measure the gap between the two.

### 10.5 Attribution method
1. Fit the forecaster (or a dedicated same-day "nowcast" model with h = 0).
2. **SHAP:** sum the SHAP values of all fire-group features, convert from log space to µg/m³, and get a daily fire contribution.
3. **Counterfactual:** replace the fire features with their "no-burning" values (early-September median, or zero transport load), re-predict, and compute `stubble_share = 1 − pm25_nofire / pm25_pred`, clipped to [0, 1].
4. **Uncertainty:** bootstrap over LOSO-fold models and seeds, giving the 5th–95th percentile of the share.
5. **Validity checks:**
   - Placebo: on east or south-east wind days the share should be about 0.
   - Placebo: shuffled fire features should give about 0.
   - Dose-response: the share rises with upwind FRP.
   - Compare with published estimates.
6. Wording: "associated with / attributable under model assumptions", never "caused" without qualification.

### 10.6 Ablations (these make good README tables)
No fire features · raw fire counts only · transport-weighted only · no BLH · burning season only vs full year · VIIRS vs MODIS.

## 11. Cross-cutting engineering standards

| Area | Standard |
|---|---|
| **Config** | `pydantic-settings` in `src/aqi/config.py` reads `.env`. Constants (bbox, grid, season dates, Diwali dates) live in `src/aqi/constants.py` or `ref` CSVs, never scattered |
| **Logging** | stdlib `logging` with one-line structured output; every job logs its source, window and row counts |
| **HTTP** | One shared `requests.Session` with retries and backoff (`urllib3.Retry`), timeouts, rate-limit sleeps, and raw responses optionally cached to `data/cache/` |
| **Idempotency** | Each ingest window is upserted inside a transaction and recorded in `meta.ingest_log`; reruns are safe |
| **Data quality** | `sql/checks/*.sql` run by `scripts/dq.py`, writing to `meta.dq_results`. Examples: no future timestamps, lat/lon inside the bbox, at least N stations per day, no FRP < 0, every season day present |
| **Testing** | pytest: unit tests for parsers (fixtures stored in `tests/fixtures/`, small trimmed API responses), feature math (bearing, distance, upwind, decay), QC rules and the leakage test. One integration test runs against a throwaway test schema |
| **Reproducibility** | `uv.lock` committed, fixed random seeds, `features.daily` snapshot to parquet with a hash logged in MLflow, model trained from a git commit recorded in MLflow tags |
| **Code quality** | ruff (lint + format), type hints, docstrings on public functions, pre-commit hooks |
| **Secrets** | Only in `.env`; `.env.example` lists the names; GitHub Actions secrets for CI or cron |
| **Git workflow** | `main` + short feature branches, small commits per step, a tag per phase (`v0.1-ingest` …) |
| **Docs** | README (overview), `docs/PLAN.md` (plan), `docs/data_dictionary.md`, `docs/features.md`, `docs/model_card.md`, `docs/decisions/NNN-*.md` (short ADRs) |

---

## 12. Phases & steps

### Phase 0: Foundations (½–1 day)

- [x] **0.1 Version control** (local repo done; GitHub remote still to create)
  - What: initialise git and add the ignore files.
  - How: `git init`, commit `.gitignore`, `.env.example` and `docs/`. Create a private GitHub repo (make it public once secrets are verified absent).
  - Done when: `git status` is clean and `.env` is not tracked (`git check-ignore .env` prints it).
- [x] **0.2 Python environment**
  - What: an isolated, pinned environment.
  - How: install `uv`; `uv init --package --name aqi`; `uv python pin 3.12`; add dependencies in groups. Core: pandas, numpy, pyarrow, sqlalchemy, psycopg[binary], requests, pydantic-settings, python-dotenv, shapely, pyproj, geopandas. ML: scikit-learn, lightgbm, shap, optuna, mlflow. Serving: fastapi, uvicorn, streamlit, plotly. Dev: pytest, ruff, pre-commit, ipykernel.
  - Done when: `uv run python -c "import lightgbm, shap, geopandas"` succeeds and `uv.lock` is committed.
- [x] **0.3 Project skeleton**
  - What: the folder structure from §21.
  - How: create the `src/aqi/` packages with `__init__.py`, plus `tests/`, `sql/`, `scripts/`, `app/`, `notebooks/`, `reports/figures/` and `data/` (gitignored).
  - Done when: `uv run pytest` runs (zero tests is fine).
- [x] **0.4 Config & DB connection**
  - What: `config.py` (Settings from env) and `db.py` (`get_engine()` and a `session()` context manager).
  - How: SQLAlchemy 2.x with the psycopg3 driver, `pool_pre_ping=True`.
  - Done when: `uv run python -m aqi.db` prints the server version.
- [x] **0.5 Database & migrations**
  - What: create the database and schemas, plus a migration runner.
  - How: `CREATE DATABASE delhi_aqi;`. `sql/001_schemas.sql` creates the 6 schemas and `meta.migrations`. `scripts/migrate.py` applies any `sql/NNN_*.sql` file not yet recorded, each in its own transaction.
  - Done when: running migrate twice is a no-op, and `\dn` shows the schemas.
- [x] **0.6 Tooling** (CI goes green once pushed)
  - What: ruff config in `pyproject.toml`, a versioned git hook `.githooks/pre-commit` (secret/data guard + ruff; replaces the pre-commit framework, see ADR-003), `.gitattributes` (LF), and a basic GitHub Actions workflow (ruff + pytest).
  - Done when: a pre-commit run is clean and CI is green on the first push.
- [x] **0.7 Decisions log**
  - What: write ADR-001 (no PostGIS; spatial work in Python), ADR-002 (IST daily aggregation) and ADR-003 (Python 3.12 via uv).
  - Done when: three short files exist in `docs/decisions/`.

### Phase 1: Data ingestion (4–5 days)

- [x] **1.1 Shared HTTP client** (`src/aqi/ingest/http.py`)
  - What: a session with retries on 429/5xx, exponential backoff, a timeout, a user-agent `delhi-stubble-aqi/0.1`, and optional disk caching of raw responses.
  - Done when: a unit test with a mocked 429-then-200 sequence succeeds.
- [x] **1.2 Ingest framework** (`src/aqi/ingest/base.py`)
  - What: a function `run_window(source, start, end, fetch_fn, load_fn)` that writes the `meta.ingest_log` row, runs fetch then load inside a transaction, and records the outcome. A helper splits a date range into chunks.
  - Done when: a failed window is logged as `failed` with the error, and a rerun overwrites it cleanly.
- [x] **1.3 Raw tables DDL** (`sql/002_raw.sql`, `sql/003_ref.sql`)
  - What: the tables from §8 with PKs, unique constraints and indexes.
  - Done when: the migration applies and the constraints are visible in `\d raw.fire_points`.
- [x] **1.4 Reference data** (event dates still `verified=false`; GRAP stages and bans to add)
  - What: `ref.grid_points` (≈12 points), `ref.events` (Diwali and policy events with a source URL each) and `ref.states` (WKT polygons from Natural Earth).
  - How: CSVs in `data_ref/` (committed, small) plus `scripts/load_ref.py`.
  - Done when: the row counts match the CSVs and the state polygons are valid (`shapely.is_valid`).
- [ ] **1.5 FIRMS ingester** (`ingest/firms.py`) (backfill 2018-01-01..2026-11-30 done: 2,227,131 pts; rerun of Nov 1-10 2023 adds 0 rows; remaining: manual spot-check vs FIRMS web map)
  - What: for each source (VIIRS_SNPP_SP/NRT, VIIRS_NOAA20_SP/NRT, VIIRS_NOAA21_NRT, MODIS_SP/NRT) and each 10-day chunk, download the CSV for the bbox.
  - How:
    1. Check the key status first.
    2. Parse with pandas and normalise columns across VIIRS and MODIS (`confidence` becomes text l/n/h, with MODIS mapped as <30 → l, <80 → n, else h).
    3. Build `acq_ts_utc` from `acq_date` + `acq_time` (HHMM).
    4. Upsert with `ON CONFLICT DO NOTHING`.
    5. Respect the transaction quota with a sleep between calls.
    6. Use SP for history and NRT for the last ~2 months.
  - Done when: a 10-day Nov 2023 window loads; the count roughly matches the FIRMS web map for the same box and dates; a rerun inserts 0 rows.
- [x] **1.6 State tagging** (`ingest/boundaries.py`) (0 untagged; Oct-Nov: Punjab 86.4%, Haryana 9.1%)
  - What: assign `state` (and optionally district) to each fire point.
  - How: geopandas `sjoin` in batches; update only rows where `state IS NULL`.
  - Done when: under 1% of in-bbox points are untagged; Punjab plus Haryana dominate in Oct–Nov.
- [ ] **1.7 OpenAQ ingester** (`ingest/openaq.py`) (PM2.5 backfill 2018-01-01..2026-11-30 done: 1,847,668 rows, 0 failed windows. Done-when not met for Nov 2023 (1 station) because OpenAQ has no CPCB data 2022-10-16..2025-01; gap accepted in ADR-004. Remaining: hand-check one station vs the OpenAQ explorer)
  - What: discover locations and sensors within 25 km of Delhi for PM2.5 and PM10, store them in `raw.stations`, then pull hourly data per sensor per 30–90-day chunk.
  - How: paginate until the result is empty; sleep based on the rate-limit headers; confirm whether timestamps mark the start or end of the period and store a consistent UTC hour-start. Log sensors that return nothing.
  - Done when: Nov 2023 has more than 30 stations with data; one station checked by hand matches the OpenAQ explorer.
- [x] **1.8 Weather ingester** (`ingest/weather.py`) (Open-Meteo `models=era5` includes BLH, so CDS isn't needed; backfilled 2018-01-01..2026-11-27, 936,576 rows)
  - What: hourly variables for all grid points from the Open-Meteo archive, split into yearly chunks.
  - How: verify which variables exist, especially `boundary_layer_height`. If BLH is missing, add a CDS-based ERA5 BLH loader (needs a CDS key, added to `.env.example`). Compute u/v from speed and direction.
  - Done when: every grid point has 24 rows per day for 2018–2025, and the Delhi temperature curve looks right (spot-check against the IMD record).
- [x] **1.9 CLI** (`src/aqi/ingest/__main__.py`)
  - What: `uv run python -m aqi.ingest {firms,openaq,weather,ref,all} --start --end [--dry-run]`.
  - Done when: `--help` works and every source runs from the CLI.
- [x] **1.10 Historical backfill** (2018-01-01..2026-11-30, full years; every failed window later re-run successfully; FIRMS 2,227,131 / OpenAQ PM2.5 1,847,814 / weather 937,152 rows)
  - What: Sep 1 – Dec 31 for each year 2018–2025, plus full years of weather and AQ for the baseline.
  - How: run in the background per year and per source; watch `meta.ingest_log`; rerun the failed windows.
  - Done when: `SELECT source, status, count(*) FROM meta.ingest_log GROUP BY 1,2` shows no failures, and the volumes are recorded in the progress log.
- [x] **1.11 Data-quality checks v1** (12/12 pass; OpenAQ-side outages documented in data_dictionary and excused in the coverage check) (`sql/checks/`, `scripts/dq.py`)
  - What: no duplicate keys; all coordinates in the bbox; no timestamps in the future; fires per day > 0 on peak days; weather complete; AQ station count per day.
  - Done when: all checks pass, or known exceptions are documented in `docs/data_dictionary.md`.
- [x] **1.12 Data dictionary** (first version; extend after the FIRMS/OpenAQ loads)
  - What: `docs/data_dictionary.md` with every raw column, its unit, source and caveats.

### Phase 2: Cleaning, QC & exploratory analysis (3–4 days)

- [x] **2.1 Station QC rules** (`src/aqi/clean/aq_qc.py`) (7 rule tests; 2.20% removed; PM2.5>PM10 rule tested but n/a without PM10)
  - What: flag and remove readings that are:
    - ≤ 0 or > 1000 µg/m³, or known sentinel values (985, 999);
    - flatlines (the same value for ≥ 4 consecutive hours);
    - spikes (above 5× the rolling 24 h median and isolated);
    - PM2.5 > PM10 at the same station and hour, which is physically implausible.
  - Also: OpenAQ delivers overlapping half-hour-offset "hourly" periods for CPCB sensors (coverage 200%, see data_dictionary). Keep one series per hour (IST-aligned, :30 UTC starts) and log how many rows were dropped.
  - How: vectorised pandas; a `qc_flags` bitmask is kept so you can explain what was removed.
  - Done when: each rule has a unit test, and the share of data removed per rule is logged (usually <5% total).
- [x] **2.2 Daily aggregation** (`clean.station_daily`, `clean.delhi_daily`) (2023 has no data (ADR-004), so checked on 2021: top days Nov 5 and Nov 12 = CPCB severe AQI 462/471; 2018 peak Nov 8 = post-Diwali)
  - What: convert to IST, apply the station-day validity rule (≥ 18 h), then take the city median and IQR with `n_stations`.
  - Done when: the Delhi daily series plotted for 2023 matches publicly reported AQI peaks (e.g. early-November severe episodes).
- [x] **2.3 Fire & weather daily tables** (fire sums equal raw 2,227,093; weather 12 grids × 3,253 days complete)
  - What: `clean.fire_daily` (by IST day, state, ring) and `clean.weather_daily` (daily means, night-time minimum BLH, rain sums).
  - How: SQL views where simple, Python where geometry is needed. Remember the satellite overpass times when defining which day a fire counts for.
  - Done when: the row counts match the expected days × groups.
- [x] **2.4 Gap handling policy** (ADR-006 with affected-day counts)
  - What: decide how missing target days and missing feature days are treated. Recommended:
    - Never impute the target; drop those days.
    - For features, forward-fill up to 1 day and flag it; otherwise leave the value missing (LightGBM handles NaN).
  - Done when: the policy is written as an ADR and the counts of affected days are reported.
- [x] **2.5 EDA notebook** (`notebooks/01_eda.ipynb`, code in `src/aqi/eda.py`, `scripts/eda.py`; 7 PNGs + `reports/eda_findings.md`; PM2.5 shown for 2018–2022 only)
  - Questions to answer, one figure each:
    1. Seasonal profile: PM2.5 by day of season, one line per year.
    2. Fire counts per season by state; trend across 2018–2025.
    3. Lagged cross-correlation of daily ΣFRP with Delhi PM2.5 (which lag peaks?).
    4. Wind rose on Severe days vs Moderate days.
    5. PM2.5 vs night BLH (scatter, coloured by fire load).
    6. The Diwali effect: PM2.5 around Diwali on low-fire vs high-fire years.
    7. Data coverage heatmap (stations × days).
  - Done when: 5–7 PNGs are saved to `reports/figures/` with one-sentence takeaways in `reports/eda_findings.md`.
- [x] **2.6 Hypotheses list** (`reports/hypotheses.md`, H1–H5)
  - What: from the EDA, write 3–5 testable hypotheses (e.g. "the upwind-weighted fire load explains more variance than raw counts") to check in Phase 4.

### Phase 3: Feature engineering (3 days)

- [x] **3.1 Geo utilities** (`features/geo.py`) (Delhi→Ludhiana 270–310 km, bearing 320–340° tests pass)
  - What: haversine distance, initial bearing, angular difference, and wind (u, v) to "from" direction.
  - Done when: unit tests against known city pairs (Delhi to Ludhiana ≈ 300 km, bearing ≈ 330°) pass.
- [x] **3.2 Transport-aware fire load** (`features/transport.py`) (unit tests: upwind > 0, downwind 0, decays with distance; Nov 2–9 2023 NW wind → load 1.6k–6.2k vs Oct 30–Nov 1 E/NE wind → 3–11 despite 4–10k MW of fires)
  - What: the formula in §9, vectorised over fires × days. Parameters (cone width, τ values) come from config.
  - Done when: unit tests show that a fire directly upwind gives a high weight, a downwind fire gives 0, and the weight decays with distance. On a known smoky day (e.g. early Nov 2023) the load is high, and it is low on an east-wind day.
- [x] **3.3 Remaining feature groups** (`features/persistence.py`, `met.py`, `calendar.py`) (synthetic-frame tests; GRAP omitted: no data)
  - What: the groups from §9, each a pure function `df_in → df_features`.
  - Done when: each has a test on a tiny synthetic frame.
- [x] **3.4 Feature builder** (`features/build.py`, `python -m aqi.features`) (3,163 days × 82 columns + 3 targets; two runs → same hash 89039eb30e641274; migration 006)
  - What: join all groups on `date_ist`, add targets `y_h1..y_h3`, write `features.daily`, and snapshot to `data/features/features_<hash>.parquet`.
  - Done when: it is deterministic (two runs give an identical hash), with one row per date.
- [x] **3.5 Leakage test** (`tests/test_leakage.py`) (synthetic test in CI + real-data test; mutation check: injected leaks are caught)
  - What: for a sample of issue dates, rebuild the features using only data truncated at the issue time and assert they equal the stored values (except the declared future-met columns).
  - Done when: the test passes and is part of CI.
- [x] **3.6 Feature catalogue** (`docs/features.md` generated from `features/catalog.py`; test enforces 1 entry per column)
  - What: `docs/features.md` with name, group, formula, lag, unit and source table.

### Phase 4: Forecast modeling (5–6 days)

- [x] **4.1 Evaluation harness** (`models/evaluate.py`)
  - What: a LOSO splitter, metric functions (§3), per-season and pooled reports, and a plot of predicted vs observed for each season.
  - Done when: the harness runs on a dummy model, and the 2025 holdout is excluded by default.
- [x] **4.2 Baselines** (`models/baselines.py`)
  - What: persistence, climatology and ridge, for h = 1, 2, 3.
  - Done when: a metrics table is logged to MLflow under the experiment `forecast` and saved as `reports/baselines.md`.
- [x] **4.3 LightGBM point models** (`models/train.py`)
  - What: one model per horizon, early stopping on the inner validation season, logged to MLflow (params, metrics, feature importance, data hash, git SHA).
  - Done when: LOSO MAE beats persistence, or the reason it doesn't is understood and documented.
- [x] **4.4 Hyperparameter tuning**
  - What: Optuna over num_leaves, min_data_in_leaf, learning_rate, feature_fraction, lambda_l2 and n_estimators, using inner LOSO only.
  - Done when: the tuned config beats the default config by a margin larger than the variation across seasons, or the default is kept.
- [x] **4.5 Ablations**
  - What: run the §10.6 list and test the Phase 2 hypotheses.
  - Done when: `reports/ablations.md` has a table and three bullet takeaways.
- [x] **4.6 Uncertainty**
  - What: quantile models (or split-conformal intervals) for p10 and p90.
  - Done when: LOSO coverage of [p10, p90] is within 75–85%.
- [x] **4.7 Severe-day classification**
  - What: derive P(PM2.5 > 250) from the quantiles, or fit a separate classifier; choose the threshold on the training folds.
  - Done when: precision, recall and a PR curve are reported.
- [x] **4.8 Met-free vs perfect-met variants** (§10.4)
  - Done when: both are reported side by side.
- [x] **4.9 CAMS benchmark**
  - What: pull archived CAMS PM2.5 for Delhi (if available for past seasons) and compare MAE.
  - Done when: the comparison is in the results, or it's documented as not available.
- [x] **4.10 Error analysis**
  - What: the 10 worst days per season. What happened (Diwali, rain, missing stations, a sudden wind shift)?
  - Done when: `reports/error_analysis.md` is written.
- [x] **4.11 Final holdout evaluation**
  - What: retrain on all available training data (2018–2021 + Oct 2022, ADR-004) with the frozen configuration and evaluate once on 2025 (and report 2026 as an extra test).
  - Done when: the numbers are recorded in `reports/results.md`, with no further tuning afterwards.
- [x] **4.12 Model registry**
  - What: save the final models, register them in `ml.model_registry` with `is_active = true`, and save their artifacts via MLflow.

### Phase 5: Attribution (3–4 days)

- [x] **5.1 Nowcast model** (optional, recommended)
  - What: an h = 0 model (same-day PM2.5 from same-day features plus lags) used purely for attribution.
  - Done when: its LOSO MAE is reported; it should beat the forecast models.
- [x] **5.2 SHAP contributions** (`models/attribution.py`)
  - What: TreeExplainer; group the fire features; convert from log-space contributions to µg/m³ (use the difference in predictions, not raw SHAP sums).
  - Done when: a daily fire contribution series exists, and SHAP summary and dependence plots are saved.
- [x] **5.3 Counterfactual "no-fire" scenario**
  - What: as in §10.5 step 3. Write the results to `ml.attribution_daily`.
  - Done when: the season-average share and the peak-day share are computed per year.
- [x] **5.4 Uncertainty bands**
  - What: bootstrap over fold models and seeds, giving `share_lo` and `share_hi`.
- [x] **5.5 Validity checks**
  - What: the placebo checks (east-wind days, shuffled fires), the dose-response check and the literature comparison.
  - Done when: `reports/attribution_validation.md` shows each check passes, or explains why not.
- [x] **5.6 Headline findings**
  - What: 3–5 sentences with numbers and bands, e.g. "On the 10 worst days of 2023, fires were associated with X% (Y–Z%) of PM2.5".
  - Done when: added to `reports/results.md` and the README draft.

### Phase 6: Serving – API & dashboard (3–4 days)

- [x] **6.1 FastAPI service** (`src/aqi/api/main.py`)
  - Endpoints:
    - `GET /health`: database reachable, plus the active model run IDs.
    - `GET /forecast?issue_date=YYYY-MM-DD`: h1–h3 p10/p50/p90 plus the AQI category.
    - `GET /attribution?start=&end=`: the daily share and bands.
    - `GET /fires?date=`: GeoJSON of fire points (capped, filterable by confidence).
    - `GET /observed?start=&end=`: the Delhi daily series.
  - How: Pydantic response models; reads from the database only (no training in the API).
  - Done when: `uv run pytest tests/test_api.py` (TestClient) passes and the OpenAPI docs render.
- [x] **6.2 Streamlit dashboard** (`app/dashboard.py`)
  - Pages:
    1. **Today:** forecast cards for 3 days with AQI colour and range.
    2. **Fire map:** date slider, fire points sized by FRP, the wind arrow at Delhi, state outlines.
    3. **Season explorer:** observed vs predicted series with bands, and the stubble share as a stacked bar.
    4. **What-if:** a slider "reduce fires by X%", re-predicting via the counterfactual function.
    5. **About / method:** short methods, limitations and data credits.
  - How: the dashboard calls the API (or the database directly for simplicity; pick one and record the choice in an ADR), with `st.cache_data`.
  - Done when: it runs locally, all pages load in under 3 seconds, and screenshots are saved to `reports/figures/`.
- [x] **6.3 AQI helper**
  - What: a PM2.5 to NAQI category and colour function in one place, used by both the API and the dashboard.
  - Done when: boundary values are unit-tested.

### Phase 7: Automation & monitoring (2 days)

- [x] **7.1 Daily refresh** (`scripts/daily_refresh.py`)
  - What, in order:
    1. Ingest FIRMS NRT for the last 3 days, OpenAQ for the last 3 days and the weather forecast for the next 3 days.
    2. Tag fires with their state.
    3. Run the QC checks.
    4. Rebuild features for the recent window.
    5. Predict.
    6. Compute attribution for yesterday.
    7. Write a run summary.
  - Done when: one command does everything, and running it twice gives the same result (idempotent).
- [ ] **7.2 Scheduling**: local Windows Task Scheduler (static deployment, ADR-011): `scripts/schedule_refresh.ps1 -Register` (registered 2026-12-11 with the user's OK, daily 18:45; done after 3 unattended days); check with `daily_refresh.py --history`
  - What: Windows Task Scheduler at 18:30 IST locally, or a GitHub Actions cron that uses a hosted database (needed if the dashboard is public).
  - Done when: it has run unattended on 3 consecutive days.
- [x] **7.3 Monitoring**
  - What:
    - Store live predictions and later compute realised error (rolling 7-day MAE).
    - Data freshness checks (latest fire and AQ timestamp).
    - Feature drift: a simple PSI on the top 10 features vs training.
    - Show these on a "Model health" dashboard page.
  - Done when: the page shows freshness and rolling MAE.
- [ ] **7.4 Alerting** (optional): not built; alerts are logged only (user, ADR-010)
  - What: if a pipeline step fails or a Severe day is predicted, send an email or Telegram message.
- [x] **7.5 Retraining policy** (`docs/model_card.md`)
  - What: documented in the model card: retrain once per year after the season ends; also retrain if the rolling MAE stays more than 30% worse than LOSO MAE for 7 days.

### Phase 8: Packaging, documentation & deployment (3 days)

- [ ] **8.1 Docker**
  - What: `Dockerfile` (uv-based, slim) for the API and dashboard, plus `docker-compose.yml` with postgres:17 or 18 (whichever matches available images; data via pg_dump), api and dashboard.
  - Done when: `docker compose up` gives a working dashboard on a fresh machine with a sample data dump.
- [x] **8.2 Sample data** (static snapshot of derived outputs, ADR-011)
  - What: a small public extract (e.g. the 2023 season of daily tables, a few MB) under `sample_data/`, so reviewers can run it without API keys.
  - Done when: the README quick start works using only the sample data.
- [x] **8.3 CI hardening** (first runs on GitHub passed: tests, public-app check, Docker build)
  - What: GitHub Actions running ruff, pytest (unit), the leakage test and a Docker build. Add a badge to the README.
- [ ] **8.4 README** (the most-read artifact)
  - Sections: hook + headline result, dashboard GIF, problem, data, architecture diagram, method, results table vs baselines, attribution findings with bands, limitations, how to run (sample vs full), project structure, credits and licenses.
  - Done when: a friend unfamiliar with the project can explain it after 2 minutes of reading.
- [x] **8.5 Model card** (`docs/model_card.md`)
  - What: intended use, training data, metrics by season, known failure modes, ethical considerations, retraining policy.
- [ ] **8.6 Public deployment**
  - What: Streamlit Community Cloud (dashboard) plus Neon or Supabase free-tier Postgres, or a static mode that reads parquet snapshots (no database).
  - How: if you use a hosted database, push only the `clean`, `features` and `ml` tables.
  - Done when: a public URL works on mobile, and it is linked in the README and on the resume.
- [x] **8.7 License & attribution**
  - What: an MIT license for the code, plus a data-credits section (NASA FIRMS, OpenAQ/CPCB, Copernicus/ECMWF via Open-Meteo, Natural Earth).

### Phase 9: Career packaging (1–2 days)

- [x] **9.1 Resume bullets** (drafted in `career/resume_bullets.md`, private; fill in URLs once public) with the real numbers (§17); 2–3 bullets, impact first.
- [ ] **9.2 Write-up** (draft: `docs/writeup/blog_post.md`; publishing is up to the user): a 1,200–1,500-word blog post (Medium, Hashnode or a personal site) titled roughly "How much of Delhi's smog comes from stubble burning? A data science investigation".
- [ ] **9.3 LinkedIn post** (draft in `career/linkedin_post.md`, private; post after the dashboard is live) with the dashboard GIF and one headline chart.
- [x] **9.4 Interview prep** (notes in `career/interview_prep.md`, private; rehearsal is up to the user): rehearse the 2-minute walkthrough and the talking points in §17, and be ready to whiteboard the transport feature and the validation scheme.
- [ ] **9.5 GitHub polish** (local phase tags done; description/topics in career/github_polish.md, applied once the repo exists): pinned repo, description and topics (`air-quality`, `machine-learning`, `geospatial`, `postgresql`, `mlops`), a clean commit history and phase tags.

### Phase 10: Dashboard overhaul (5–8 days)

Goal: replace the six utilitarian pages with an app that explains the story on its own: what
happened in each season, why a given day was bad, how much the fires mattered, and how good the
forecasts really are. It stays a **public, static, derived-data-only** app (ADR-011): no
database, no keys, no raw source rows, no user tracking, attribution on every page, and the
"not an official advisory" notice.

**Decisions (2026-12-11, user; [ADR-013](decisions/013-dashboard-v2-static-web-app.md)):** a static web app with Observable Framework on GitHub Pages (the Streamlit app stays as the local view); all experiences E1–E9 in scope; no station-level PM2.5 (no licence listed for CPCB locations in OpenAQ). Design spec: [docs/design/dashboard_v2.md](design/dashboard_v2.md).

**Experiences (candidates):**

| # | Experience | What the user can do | Data (new exports marked *) |
|---|---|---|---|
| E1 | **Story landing page** | Scroll through one season: fires rise, wind turns north-west, PM2.5 climbs; the fire share builds up as a stacked area; key numbers animate in | attribution, observed, fire_grid |
| E2 | **Season replay map** | Press play: daily fire hexbins over Punjab and Haryana, wind arrows along the transport path, Delhi's PM2.5 strip and NAQI colour in sync; scrub to any day | fire_grid, path_wind, *wind at the 12 grid points (daily) |
| E3 | **"Why was this day bad?"** | Pick a day (or click one anywhere): observed vs nowcast, fire part vs rest, top drivers as a waterfall (SHAP), weather that day, upwind fires | attribution, *daily SHAP top drivers, *daily weather |
| E4 | **Season comparison** | Calendar heatmap (day × season) in NAQI colours; ridgelines of daily PM2.5 per season; fire-season timing by state; the 2025–26 detection drop with its caveat | observed, *fires by state and day |
| E5 | **Forecast lab** | Fan charts of issued forecasts; how one target day's forecast changed from 3 days to 1 day ahead; skill vs persistence by season and horizon; interval reliability; an alert-threshold slider with a live confusion matrix | predictions, *live forecast log, observed |
| E6 | **What-if studio** | Sliders for fire reduction, overall and by state; see Severe and Very Poor days avoided, the season mean, and the scenario curve against reality | whatif, *what-if by state |
| E7 | **Weather lens** | Wind rose by season; mixing height vs PM2.5; fire-to-Delhi lag correlation (which lag matters most) | *daily weather, attribution |
| E8 | **Today** | NAQI-style gauge for the next 3 days, probability of a Severe day, the 7-day live track record, data freshness | predictions, *live forecast log, monitoring |
| E9 | **Methods, interactive** | Pipeline diagram; the four validity checks as small charts (placebos, dose-response); limitations; downloadable derived CSVs with credits | attribution checks, *check summaries |

**Cross-cutting:**
- One design system: a validated categorical palette, the official NAQI category colours used
  only for air-quality status (with labels, never colour alone), light and dark modes, and
  consistent typography and spacing.
- Linked interaction: a single selected day and season shared by every view and kept in the URL,
  so any view can be shared as a link.
- Annotations: Diwali, the 2020 lockdown, odd-even days, the 2022–24 data gap, all from
  `ref.events` with sources.
- Accessible and fast: a table view for each chart, keyboard navigation, readable on a phone,
  first view under about 2 s with snapshot size kept under about 5 MB.
- Neutral wording everywhere (§14): "associated with", ranges shown, never accusations.

**Steps:**
- [x] **10.1 Decisions and design** (ADR-013, design spec, palettes validated 2026-12-11): decide the stack and scope (ADR-013); write a short design
  spec with page wireframes, palette (validated) and interaction model.
  - Done when: ADR-013 is accepted by the user and the palette passes the validator in light and
    dark mode.
- [x] **10.2 Snapshot v2** (schema v2, 1.0 MB, tests pass, 2026-12-11): add the new derived exports (*), with a schema version in
  `meta.json`, tests for each, and a size budget check.
  - Done when: the snapshot builds from the database, tests pass, the size is under budget, and
    no export contains raw source rows.
- [x] **10.3 App shell and design system** (Observable Framework, theme/CB toggles, URL state, 2026-12-11): navigation, theme, shared day and season state in
  the URL, chart helpers, credits and notices on every page.
  - Done when: an empty page renders in light, dark and mobile layouts with the shared state
    working.
- [x] **10.4 Core experiences** (E1, E2, E3, E5, E8, 2026-12-11): build the agreed first-release set (suggested: E1, E2, E3, E5,
  E8).
  - Done when: each experience works on the snapshot, has a table view and passes the render
    checks.
- [x] **10.5 Remaining experiences** (E4, E6, E7, E9; per-state what-if dropped, 2026-12-11): E4, E6, E7, E9 (or as agreed).
  - Done when: as 10.4.
- [ ] **10.6 Quality**: automated render tests for every page, screenshot checks at desktop and
  phone widths, an accessibility pass, a load-time check.
  - Done when: all checks pass in CI.
- [ ] **10.7 Deploy and document**: publish, update the README (new GIF and screenshots), the
  model card's serving section and the `run.bat` dashboard option.
  - Done when: the public URL works on desktop and phone, and the README links it.

---

## 13. Risks & mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| OpenAQ gaps or outages for older years | Fewer training rows | Backfill early; CPCB CSV fallback; minimum-station rule; report coverage |
| FIRMS misses fires (cloud, haze, small burns, overpass timing) | Underestimates fire load | VIIRS 375 m as primary; mention under-detection in limitations; consider a cumulative season-to-date feature |
| Confounders (Diwali, traffic, winter inversion, policy) | Biased attribution | Event features, met features, placebo checks, honest wording |
| Small sample (~8 seasons × 90 days) | Overfitting, noisy metrics | Simple models, regularisation, LOSO, report variation across seasons |
| Reanalysis weather used in training | Optimistic forecast skill | Met-free variant; live-season evaluation with forecast weather |
| API quotas or key revocation | Pipeline stalls | Raw response cache, chunked backfill, `ingest_log` makes resume easy |
| Python 3.14 / Postgres 19 being very new | Install failures | uv-pinned 3.12; no PostGIS dependency; Docker uses a mainstream Postgres image |
| Scope creep (deep learning, station-level maps) | Never finishing | Non-goals list (§4); stretch goals only after Phase 8 |
| Mixing up time zones | Silent off-by-one errors | UTC storage, IST aggregation only in `clean`, a unit test on the day boundary |

## 14. Limitations & ethics (also goes in the README and model card)
- Attribution is **model-based and associative**, not a chemical source apportionment. Present it with bands and caveats.
- Wind-proxy transport ignores vertical mixing, chemistry and secondary aerosol formation.
- Farmers are not the "villains". Residue burning is driven by narrow sowing windows and economics. Keep the framing neutral and mention alternatives (e.g. happy seeders, bio-decomposers).
- Live forecasts are not official advisories; the dashboard must say so.
- Respect data licenses and API terms; no scraping that breaks a site's terms.
- Ground truth has a gap: OpenAQ holds no city-wide Delhi PM2.5 from mid-Oct 2022 to Jan 2025 (ADR-004). Models train on 2018–2021 only; 2023–24 appear only via the single US Embassy station, labelled as such.

## 15. Open decisions (resolve them as they come up and record each as an ADR)
- [x] Dashboard reads from the API or directly from the database? → through the API (ADR-009)
- [x] Hosted database (Neon or Supabase) vs a static parquet deployment? → static snapshot (ADR-011)
- [x] BLH source: Open-Meteo or CDS? → Open-Meteo (ADR-012)
- [x] Include MODIS, or VIIRS only? → VIIRS NOAA-20 for features; MODIS kept raw for context (ADR-012)
- [x] Is PM10 a secondary target, or should it be dropped to save time? → dropped (ADR-012)
- [x] A cropland mask to filter non-agricultural fires: worth it? → not used; future work (ADR-012)

## 16. Timeline (part-time, ~12–15 h/week)

| Week | Phases | Milestone |
|---|---|---|
| 1 | 0, 1 (1.1–1.9) | All ingesters working on one season |
| 2 | 1.10–1.12, 2 | Full backfill, clean tables, EDA figures |
| 3 | 3, 4 (4.1–4.5) | Features + LGBM beating baselines |
| 4 | 4.6–4.12, 5 | Final metrics + attribution findings |
| 5 | 6, 7 | Dashboard + daily refresh running |
| 6 | 8, 9 | Public URL, README, blog post, resume updated |

Buffer: +1 week for data surprises. If time is tight, the minimum shippable version is Phases 0–4 + 5.2/5.3 + 8.4: the analysis, models and a great README, without a live pipeline.

## 17. Resume & interview kit

**Bullets (fill in the real numbers):**
- Built an end-to-end air-quality ML system ingesting **X M** NASA FIRMS fire detections, **Y M** hourly sensor readings and ERA5 weather into a PostgreSQL warehouse with idempotent daily refresh and automated data-quality checks.
- Engineered wind-transport-aware fire features. LightGBM forecasts of Delhi PM2.5 1–3 days ahead achieved **Z% lower MAE** than persistence under leave-one-season-out validation, with calibrated 80% intervals.
- Quantified that crop-residue fires were associated with **A% (90% CI B–C%)** of Delhi PM2.5 on peak November days, using SHAP and counterfactual analysis with placebo validation.
- Deployed a FastAPI + Streamlit dashboard (Docker, CI, MLflow tracking) serving live forecasts and attribution.

**Talking points to prepare:**
1. Why leave-one-season-out validation and not random K-fold (autocorrelation, leakage, regime shifts).
2. How the transport feature works, and why it beat raw fire counts (show the ablation).
3. The reanalysis vs forecast-weather caveat, and how it was handled.
4. How you checked that the attribution isn't nonsense (placebo checks, dose-response, literature).
5. One data-quality bug found, and how the QC framework caught it.
6. What you would do with more time: real HYSPLIT trajectories, station-level models, satellite AOD.

## 18. Glossary
- **AOD:** aerosol optical depth (satellite haze measure).
- **BLH:** boundary-layer height (the depth of the air layer pollution mixes into).
- **CAAQMS:** CPCB's continuous monitoring stations.
- **CAMS:** Copernicus Atmosphere Monitoring Service.
- **ERA5:** ECMWF reanalysis.
- **FRP:** fire radiative power (MW), a proxy for burn intensity.
- **GRAP:** Delhi's Graded Response Action Plan.
- **LOSO:** leave-one-season-out.
- **NAQI:** India's National Air Quality Index.
- **NRT / SP:** FIRMS near-real-time vs standard-processing products.
- **PSI:** population stability index (a drift measure).
- **Ventilation index:** wind speed × BLH.

## 19. References (to read during Phases 2 and 5)
- NASA FIRMS API docs and the VIIRS 375 m active-fire user guide.
- OpenAQ v3 API docs.
- Open-Meteo Historical Weather and Air Quality API docs; ECMWF ERA5 documentation.
- CPCB NAQI breakpoints.
- Published Delhi source-apportionment and stubble-contribution studies (SAFAR/IITM reports, IIT Kanpur source apportionment, peer-reviewed papers). Collect citations in `docs/references.md`.

## 20. Progress log

| Date | Phase | Note |
|---|---|---|
| 2026-12-02 | – | Plan and project settings created. Postgres 19 running; PostGIS not installed; Python 3.14 on the system (project will use 3.12) |
| 2026-12-02 | – | Plan expanded: detailed steps with acceptance criteria; added definitions, DB design, attribution validation, automation/monitoring, career packaging and the open-decisions list |
| 2026-12-02 | 0 | Phase 0 mostly done: uv env (Py 3.12.16, lightgbm 4.7, shap 0.54, geopandas 1.2), skeleton, config/db, migration runner, tests (8 pass, 1 DB test skipped), git hook, CI, ADRs 001–003; first commit `ff90f13`. Blocked: Postgres rejects the `.env` password, so DB creation and migrations have not run |
| 2026-12-02 | 0 | Password fixed. `delhi_aqi` created, 001 applied (rerun is a no-op), 6 schemas present, 9/9 tests pass. Phase 0 complete except the GitHub remote |
| 2026-12-02 | 1 | Framework, schema, ref data (12 grid pts, 88 event days, 15 admin areas incl. Pakistani Punjab), all ingesters, CLI, DQ, data dictionary. Weather backfilled (936,576 rows, 12/12 DQ pass). Fixed upsert >65,535-parameter bug. Blocked: FIRMS and OpenAQ keys are empty in `.env`. Scope note: raw ingestion runs through Nov 2026 so the 2026 season is available as an extra out-of-sample test |
| 2026-12-03 | 1 | Keys added. Terms checked (`docs/data_sources.md`); project guardrails gained API limits, a circuit breaker and a legal/licensing section. FIRMS DAY_RANGE is now max 5. FIRMS 1-day test OK (5,012 pts; Indian Punjab 4,471). OpenAQ: 99 stations / 264 PM sensors; CPCB rows carry no licence in OpenAQ (keep raw private); 'caaqm' duplicates CPCB stations (dedup in Phase 2); AirGradient/N/A sensors excluded. FIRMS backfill **paused by user** at 2018-05 (32 windows, 41,502 pts); OpenAQ scope decision deferred |
| 2026-12-05 | 1 | OpenAQ: sensor-level ranges (migration 004), reference providers only, gzip cache, per-source logs. FIRMS backfill 2018-01-01..2026-11-30 complete (2,179 windows, 0 failed, 2,227,131 pts); tagged, 0 untagged. OpenAQ PM2.5 backfill running (118 sensors, 1,137 windows). Found: OpenAQ CPCB 'hours' overlap at :00/:30 (coverage 200%), handled in 2.1 |
| 2026-12-05 | 1 | OpenAQ PM2.5 backfill complete (1,139 windows, 0 failed, 1,847,668 rows). **Gap:** OpenAQ itself has no CPCB Delhi PM2.5 from mid-Oct 2022 to Jan 2025: old sensors end 2022, new sensors start 2025; probe of sensor 14717 for Nov 2023 returned 0. Overlapping :00/:30 hours occur 2018-2024 only. Step 1.7 blocked pending a source decision |
| 2026-12-07 | 1 | User accepted the OpenAQ 2022–24 gap (ADR-004): LOSO on 2018–2021 (+Oct 2022 rows), 2025 holdout unchanged, 2026 extra test; PLAN §10.2, 4.11, §14 updated |
| 2026-12-07 | 1 | 1.10 done (no unresolved failed windows). 1.11 done: 12/12 DQ checks pass; 4 short OpenAQ outages (Nov 2018, Oct–Nov 2019, Oct 2021, Oct 2026) confirmed at the API and documented. Open in Phase 1: manual spot-checks for 1.5 (FIRMS web map) and 1.7 (OpenAQ explorer) |
| 2026-12-07 | 2 | Clean layer (migration 005, `python -m aqi.clean`). QC: OpenAQ overlap handled as one reading per IST hour (the first rule version lost unpartnered hours; fixed). Station-day rule changed to ≥12 h (ADR-005, user): 2020 season 21→70 valid days. Gap policy ADR-006. Training season valid days: 63/78/70/76/31 (2018–2022). Open-Meteo BLH null Jan–Jun 2024 (upstream). 2.1–2.4 done |
| 2026-12-07 | 2 | EDA: 7 figures + findings. Raw fire–PM correlation 0.62–0.70 drops to 0.22–0.24 once the seasonal cycle is removed (peak lag 1 d); night BLH ρ = −0.50; severe days 60% NW wind; post-Diwali jump in 3 of 4 seasons (2020 rain). ADR-005 check: missing hours not clustered at night. Hypotheses H1–H5. **Phase 2 complete** |
| 2026-12-07 | 3 | Features: issue time 18:00 IST, fire window ends 15:00 IST (NRT latency), today's PM2.5 only from 00–18 h. 82 columns (incl. 24 declared fut_* met), targets y_h1..3 (1,528 days each). Fixed: non-deterministic float sums (inputs now sorted) and double-encoded jsonb. Leakage test catches injected leaks. Known limit: clean-layer QC flags use ±12 h context (~0.3% rows). **Phase 3 complete** |
| 2026-12-07 | 4 | 4.1–4.10 done. LOSO harness (2025 excluded by default; days with no PM2.5 in the previous 7 days unscored). Persistence MAE h1/2/3 40.1/53.6/57.5. Nested Optuna kept the default for h1 and tuned h2/h3 (level mode). Ablations: fire features help at h2–3 (−2.8/−3.6), not h1; transport load ≤ raw FRP (H1 not supported); full-year training better, adopted (ADR-007, user). Met-free skill vs persistence 12.7/27/29% (Oct–Nov h1 12.4%, short of the 15% target); perfect-met 20/36/42%. Conformal 80% interval coverage ~81% at every h; severe alert h1 recall 0.78 at precision 0.53. CAMS: no archive before Aug 2022 (documented). 4.11 holdout not yet run |
| 2026-12-07 | 4 | 4.11: single holdout evaluation (user go-ahead; CAMS comparison not included). LightGBM skill vs persistence on 2025: +2.0/+13.5/+14.9% (h1/2/3), vs LOSO +12.7/27/29%; 2026: 0/−12.8/−10%; Oct–Nov h1 target not met. Likely cause: fire detections in Oct–Nov 2025–26 are ~1/6 of 2018–21 while PM2.5 stayed high (under-forecast bias −20/−26 at h2/3). Interval coverage 2025 84/79/76%. 4.12: migration 007, three models active in `ml.model_registry`, artifacts in MLflow. **Phase 4 complete** |
| 2026-12-07 | 5 | 5.1–5.6 done (ADR-008: PM-free main nowcast + pm_lags lower bound, LOSO over 2018–21/2025/2026). Nowcast MAE: pm_lags 26.4 vs persistence 30.4; main 39.9. Pre-specified checks: main fails east-wind placebo (23.5%) and literature (48% worst-10); pm_lags passes 3/4 (east-wind 7.1% vs NW 16.0%). Headline = pm_lags: season share 16–20% in 2018/20/21, 9% in 2019 and 2025 (5–14%); main 22–49% = unvalidated upper bound. Row-level block bootstrap replaced by drop-one-season replicates (it biased shares up). ml.attribution_daily (migration 008). **Phase 5 complete.** |
| 2026-12-10 | 6 | 6.1–6.3 done (ADR-009: dashboard via API; /fires serves our 0.1° grid, no raw FIRMS rows). ml.predictions (migration 009): 1,923 out-of-sample forecasts from the registered models (self-check reproduces 2025 MAE 32.6/38.2/40.9). API: /health, /forecast, /forecast/series, /attribution, /observed, /fires, /regions, /whatif; 10 TestClient tests pass, docs render. Dashboard (5 pages) through the API: cold page loads 0.5–1.4 s (+1.5–2 s one-time imports); screenshots in reports/figures/dashboard_*.png. What-if uses the validated pm_lags nowcast (in-sample). New deps: httpx, playwright (dev; drives the installed Edge). **Phase 6 complete.** |
| 2026-12-10 | 7 | 7.1, 7.3, 7.5 done (ADR-010). Live weather from the Open-Meteo forecast API (ecmwf_ifs, chosen against ERA5) in raw.weather_live; features use ERA5 where it exists. `scripts/daily_refresh.py`: 11 steps, forced uncached ingest, meta.refresh_runs + logs/. Test window 2026-12-08..09 run twice: features, predictions, forecast_log, attribution and delhi_daily identical (second run logged 0 forecasts: insert-only). Monitoring: /monitoring + dashboard "Model health" (freshness, live and retrospective rolling 7-day MAE, PSI with a no-drift noise floor). Retrospective series would have hit the retrain rule in Nov 2025 (all h), Jan 2026 (h2), Nov 2026 (h3). 7.2 deferred to Phase 8; 7.4 log only (user). No live forecast scored yet (first after an 18:30 IST run) |
| 2026-12-10 | 8 | ADR-011 (user): static snapshot instead of a hosted DB; Docker and CI for that mode; sample data = derived outputs only. `aqi.snapshot` (0.7 MB) + `aqi.static` (same JSON as the API; 10 parity tests pass) + `app/public.py` with slim `app/requirements.txt` (all 6 pages render in a clean env without the ML stack; phone viewport has no horizontal scroll). 8.2, 8.5, 8.7 done. 8.1/8.3 written (Dockerfile, compose, CI jobs test/public/docker) but unverified until the first push (no Docker locally). 8.4 README rewritten (needs the reader check). 8.6 waits for the GitHub repo and the user's Streamlit Cloud deploy. 7.2 stays optional (local Task Scheduler). |
| 2026-12-10 | 7–9 | First live refresh (12/12 steps; forecasts issued for Dec 11–13, scored once PM2.5 arrives). Ref-event audit: every row sourced; Diwali 2024 → 11-01, Diwali 2026 added; features, 2026 predictions and attribution rerun (shares moved ≤ 3 pts, verdicts unchanged; 2026 h1 MAE 23.3 → 23.2); ADR-012 also closes the §15 decisions; test_ref_events.py. Refresh writes the static snapshot and has `--history`; `scripts/schedule_refresh.ps1` written, not registered (needs user OK). Phase 9 drafts: blog post (public), resume/LinkedIn/interview notes (career/, gitignored). Blocked on user: GitHub repo, Streamlit deploy, Docker build in CI |
| 2026-12-11 | 7–9 | Daily refresh registered in Task Scheduler (18:45). run.bat expanded (first-run setup, schedule and publish options). README rewritten for readers. Repository published to GitHub with a fresh history (initial commit on main, project via pull request `initial-release`); local phase tags stay on the old local history |
| 2026-12-11 | 8–10 | PR #1 merged; repo public; CI green (tests, public-app check, Docker build) → 8.3 done. Phase 10 planned. 10.1: user chose Observable Framework on GitHub Pages and all experiences; OpenAQ licence check: no licence listed for any CPCB/caaqm location → no station-level data (ADR-013, data_sources.md). Design spec with validated palettes (series, fire ramp, NAQI + colour-blind-safe ramp) |
| 2026-12-11 | 10 | 10.2–10.5 done: snapshot v2; static site (Observable Framework) with 9 pages (story, today, replay, day, compare, forecast lab, what-if, weather, methods), each chart with table view and CSV. 10.6 checks written (`scripts/check_web.py`: JS/cell errors, no third-party requests, phone overflow, page weight ≤ 2.5 MB, lang/h1/labels) and pass locally, 18/18 views; CI web job added, waits for its first run. 10.7: README, model card, run.bat site option, Pages workflow; waits for merge and Pages being enabled. Per-state what-if dropped (ADR-013 notes) |

## 21. Repo layout (target)

```
delhi-stubble-aqi/
├── README.md  LICENSE  pyproject.toml  uv.lock
├── .env  .env.example  .gitignore  .pre-commit-config.yaml
├── .github/workflows/ci.yml  (+ daily.yml if using cron)
├── docs/       PLAN.md  data_dictionary.md  features.md  model_card.md  references.md  decisions/
├── sql/        001_schemas.sql 002_raw.sql 003_ref.sql 004_clean.sql 005_ml.sql  checks/
├── data_ref/   grid_points.csv  events.csv  (small, committed)
├── src/aqi/
│   ├── config.py  constants.py  db.py  aqi_scale.py
│   ├── ingest/    http.py base.py firms.py openaq.py weather.py boundaries.py __main__.py
│   ├── clean/     aq_qc.py daily.py
│   ├── features/  geo.py transport.py persistence.py met.py calendar.py build.py
│   ├── models/    evaluate.py baselines.py train.py attribution.py predict.py
│   └── api/       main.py schemas.py
├── app/        dashboard.py  pages/
├── scripts/    migrate.py load_ref.py dq.py daily_refresh.py
├── notebooks/  01_eda.ipynb 02_feature_checks.ipynb 03_model_review.ipynb
├── tests/      fixtures/  test_*.py
├── reports/    figures/  results.md  ablations.md  error_analysis.md  eda_findings.md
├── sample_data/            # small public extract for reviewers
└── data/  mlruns/  tmp/    # gitignored
```
