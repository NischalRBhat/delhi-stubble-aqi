# ADR-010: Live weather from the Open-Meteo forecast API (ecmwf_ifs); refresh design

- **Date:** 2026-12-10 · **Status:** accepted (Phase 7; scheduling deferred to Phase 8 by the user)

**Context.**
- The forecast features use weather up to the 18:00 IST issue time (`met_*`, `path_*`), and
  attribution uses the target day's weather.
- The ERA5 archive we train on lags about 5 days, so live forecasts cannot be built from it.
- PLAN §10.4(b) foresaw using the Open-Meteo forecast API in live mode.

**Evidence (2026-12-10).** The forecast API's past days (`past_days=92`) were compared with ERA5
at the Delhi grid point over the overlapping hours, about 1,400 per model.

| model | bias ws10 | bias rh | bias blh | r t2m | r blh |
|---|---|---|---|---|---|
| best_match | −0.61 m/s | −8.3 % | +42 m | 0.96 | 0.89 |
| gfs_seamless | −0.04 m/s | −41.7 % | +382 m | 0.91 | 0.79 |
| **ecmwf_ifs** | −0.66 m/s | −7.1 % | +22 m | **0.97** | **0.91** |

**Decision.**
1. **Live weather source.**
   - `ecmwf_ifs` from `https://api.open-meteo.com/v1/forecast` is stored in `raw.weather_live`,
     separate from ERA5.
   - Features use ERA5 wherever it exists and live rows only for the hours ERA5 lacks.
   - Every later rebuild switches to ERA5 automatically once ERA5 arrives.
   - No bias correction: inputs are never "fixed" silently. The differences above are
     documented and monitored (drift, Model health page).
2. **Daily refresh** (`scripts/daily_refresh.py`), one command.
   - **Window:** from max(features end − 2 days, today − 14) to the last issue day whose 18:00 IST
     cutoff has passed. Gaps longer than 14 days need a manual backfill.
   - **Ingest.** Every ingest step is forced and uncached (`set_cache_enabled(False)`), because
     recent windows change:
     - FIRMS (products by availability)
     - OpenAQ
     - ERA5 for the last 10 days
     - live weather
   - **Then:** state tagging, clean layer (with a 3-day margin for the QC context), DQ checks,
     features, predictions, live attribution, run summary.
3. **Forecast log.**
   - `ml.forecast_log` keeps each forecast as first issued (insert-only).
   - `is_live` marks forecasts issued on their own issue day; catch-up days are retrospective.
   - Realised error (7.3) uses this log.
4. **Live attribution.**
   - The validated pm_lags nowcast (ADR-008 outcome), trained on all seasons, gives the point
     share; the drop-one-season ensemble gives the 90% band.
   - Live rows have run_id `live:<git sha>` and never overwrite the out-of-fold rows from Phase 5.
5. **Scheduling and alerting.**
   - Scheduling is deferred to Phase 8, together with the hosted-database decision (user,
     2026-12-10).
   - Alerting is log-only: run summary, logs and the Model health page.

**Consequences.**
- Live features differ slightly from training features. In particular, `ws10` is about
  0.7 m/s lower and RH about 7 points lower. Live skill may be a little worse than on ERA5 days.
  The rolling MAE shows how much.
- About 12 Open-Meteo calls, a few FIRMS calls and about 50–150 OpenAQ calls per run, which is
  well under every limit.
- PLAN 7.2's "Done when" (3 unattended days) cannot be met until scheduling exists.
