# Model card: Delhi PM2.5 forecast (h = 1–3 days) and stubble attribution

Version: run `2d59eb48…` (forecast) and the `pm_lags` attribution nowcast, as of 2026-12-10.
Research project, **not an official air-quality advisory**. Code: MIT. Data: see
`docs/data_sources.md`.

## Models

| | Forecast | Attribution nowcast |
|---|---|---|
| Task | Delhi daily PM2.5 (median of valid CPCB stations) for T+1, T+2, T+3, issued 18:00 IST on day T | Same-day PM2.5, re-predicted with fire features at early-September levels |
| Algorithm | LightGBM, one model per horizon; split-conformal 80% interval; severe (> 250 µg/m³) probability and alert | LightGBM `pm_lags` variant + 7 drop-one-season models for the band (ADR-008) |
| Inputs | Met-free feature set (fires, transport proxy, observed weather up to T, PM2.5 lags), 55 features | Fires, weather of the day, PM2.5 lags (no same-day PM) |
| Training data | Issue days before 2025; targets 2018 to Oct 2022 (ADR-004), full year (ADR-007) | All seasons out of fold (2018–21, 2025, 2026) |
| Registry | `ml.model_registry`, run `2d59eb48…`, files in `models/final/` | `models/attribution/` |

**Data.**
- Fires: NASA FIRMS VIIRS NOAA-20 detections.
- PM2.5: OpenAQ, originally from CPCB; daily median over valid Delhi sites.
- Weather: ECMWF ERA5 via Open-Meteo; ECMWF IFS for the latest days in live mode (ADR-010).
- Known gap: there is no city-wide PM2.5 from mid-October 2022 to January 2025 (ADR-004), so
  2022–24 cannot be used for training or evaluation.

## Performance by season (MAE, µg/m³; `reports/lightgbm.md`, `reports/results.md`)

Leave-one-season-out CV on the development seasons. h = 1 by held-out season:

| h = 1 | 2018 | 2019 | 2020 | 2021 | pooled |
|---|---|---|---|---|---|
| LightGBM (final configuration) | 29.0 | 32.3 | 41.2 | 38.0 | 35.2 |
| Persistence | 39.5 | 32.6 | 49.2 | 39.3 | 39.9 |

The 2025 holdout was evaluated once, with no changes afterwards; 2026 is an extra test:

| MAE | h = 1 | h = 2 | h = 3 |
|---|---|---|---|
| LOSO CV 2018–2021 (`cv_mae`, monitoring reference) | 35.1 | 38.8 | 40.7 |
| **2025**: LightGBM / persistence / climatology | 32.6 / 33.3 / 39.0 | 38.2 / 44.1 / 39.1 | 40.9 / 48.1 / 39.7 |
| **2026**: LightGBM / persistence / climatology | 23.2 / 23.3 / 31.1 | 35.1 / 31.2 / 31.4 | 40.0 / 36.3 / 31.7 |
| Skill vs persistence, 2025 / 2026 | +2.0% / ≈ 0% | +13.5% / ≈ −12.5% | +14.9% / −10.0% |

Uncertainty and alerts:
- 80% interval coverage in 2025 was 84 / 79 / 76% (h = 1 / 2 / 3); in 2026 it was 80 / 69 / 66% (after the Diwali correction, ADR-012).
- Severe-day alerts at h = 1 in 2025: recall 0.62, precision 0.53.

The forecast does not transfer well from the 2018–21 regime of high fire counts to 2025–26,
when Oct–Nov VIIRS fire detections fell by roughly 75–85%. Persistence and climatology remain
strong references.

**Attribution** (`reports/attribution.md`). The `pm_lags` nowcast is out of fold, with MAE 26.4
against 30.3 for persistence. Stubble share of season-mean PM2.5, with 90% bands:

| 2018 | 2019 | 2020 | 2021 | 2025 | 2026 |
|---|---|---|---|---|---|
| 19% (17–25) | 10% (8–13) | 23% (14–24) | 21% (14–26) | 8% (5–14) | 18% (12–20) |

- This is a conservative lower bound: yesterday's PM2.5 already carries part of the smoke.
- It passed 3 of 4 pre-registered validity checks. The PM-free `main` variant (26–50%) failed
  two checks and is reported only as an unvalidated upper bound (ADR-008).
- Shares from the rerun of 2026-12-10 (ADR-012); they moved by up to 3 points from the first
  run, so read them as ±3 points on top of the bands.

## Intended use

- Research, explanation and a public demonstration of a reproducible pipeline.
- **Not** for health decisions or alerts to the public. Official forecasts and advisories come
  from the national agencies (e.g. CPCB, IITM/SAFAR, IMD).

## Known failure modes

- **Low fire counts but high PM2.5:** the forecast under-predicts (2025 bias −20 to −26 µg/m³
  at h = 2–3). The model learned "high PM2.5 comes with high fire load" from 2018–21.
- **Satellite blind spots.** VIIRS misses small, cloudy or late-afternoon fires (after the
  early-afternoon overpass). If the timing of burning changes, the fire features under-count.
- **FIRMS outages:** fire features are unknown, so attribution is left blank (NULL) for those
  days and is never filled in.
- **Live weather** comes from IFS forecast runs, not ERA5. It is slightly drier, with lighter
  winds (bias −0.66 m/s, −7% RH), and no bias correction is applied (ADR-010).
- **Sudden jumps** cause the largest errors: 60% of the worst days, against 19% of all days.
  Diwali (4.4×) and wind reversals over 90° (1.8×) are over-represented; rain is not. See
  `reports/error_analysis.md`.

## Ethical considerations

- Attribution shares are associations under model assumptions, not chemical source
  apportionment. The wind-proxy transport ignores vertical mixing, chemistry and secondary
  aerosol.
- Residue burning is driven by narrow sowing windows between rice and wheat, labour costs and
  economics. Alternatives exist, such as happy seeders and bio-decomposers. The project does not
  blame farmers, states or agencies, and public surfaces use neutral wording.
- No personal data. Only official APIs are used, within their terms. Only derived outputs are
  published (ADR-009, ADR-011).
- Every public surface states that it is not an official advisory and credits NASA FIRMS,
  OpenAQ/CPCB, Open-Meteo/ECMWF and Natural Earth, without implying endorsement.

## Serving (PLAN 10.7, ADR-013)

- **Public website** (`web/`, Observable Framework, GitHub Pages): a static site built from the
  derived snapshot (`sample_data/snapshot`, schema v2). It shows the latest forecast, season
  replay, a per-day explainer, season comparison, forecast evaluation, the fire-reduction
  what-if, weather and methods. It has no server, makes no third-party requests and does no
  tracking. It is rebuilt when a new snapshot is pushed to `main`.
- **Per-day drivers** on the site are TreeSHAP values of the attribution nowcast (the same-day
  model with yesterday's PM2.5), computed **in sample**. They explain that model's estimate,
  not the 1–3-day forecast.
- **What-if** scales all fire inputs together towards their early-September level. There is no
  per-state scenario: only the FRP totals (`fire_frp_punjab/haryana/other`) are split by state,
  while the other fire inputs (counts by distance, upwind fire load) combine all states.
- **Local views:** the Streamlit app (`run.bat` option 2 or 3) and the FastAPI service stay as
  the operator view (full database, model health, retrain trigger).

## Monitoring (PLAN 7.3)

`aqi.models.monitoring`, exposed at API `/monitoring` and on the dashboard page "Model health":

- **Freshness** of fires, air quality, ERA5, live weather, features, predictions and
  attribution, plus the status of the last `meta.refresh_runs` row.
- **Realised error**: rolling 7-day MAE per horizon over target days with valid PM2.5 (at least
  4 scored days in the window). There are two separate series:
  - *live*: `ml.forecast_log`, the forecasts as issued by the daily refresh after 18:30 IST.
    Rows are insert-only, so later re-runs cannot change them.
  - *retrospective*: `ml.predictions` of the active models over 2025–26. These are out of
    sample but were computed after the fact, so they are shown for context only.
- **Drift**: PSI of the 10 features with the highest h = 1 gain, over the last 30 issue days,
  against training rows from the same time of year (±30 days of day of year).
  - Each PSI is compared with a noise floor: the 95th percentile of PSI for same-size samples
    drawn from the reference. A window of about 20 days reaches PSI of about 0.3–0.4 with no
    drift at all.
  - Drift informs the investigation; it does not trigger retraining on its own.
- Alerts are **logged only** (ADR-010): failed steps, severe-day alerts and the retrain
  trigger. No email or Telegram messages.

## Retraining policy (PLAN 7.5)

1. **Scheduled: once a year, after the season ends** (after 15 December, when the season's
   PM2.5 and fire data are complete).
   - Retrain with the frozen configuration on all seasons with target data. A new run gets a
     new `run_id` and the old run stays in the registry.
   - Hyper-parameters are re-tuned only with nested LOSO. The data already used for testing
     (the 2025 holdout, 2026) may join training, but they no longer count as a test.
   - The new version is judged prospectively, on the next season's live forecast log.
2. **Triggered: the live rolling 7-day MAE stays above 1.3 × LOSO MAE** (`cv_mae`; thresholds
   45.6 / 50.4 / 52.9 µg/m³) **on each of the last 7 days, for any horizon.**
   - The dashboard shows "Retrain trigger" and the refresh log records it.
   - First rule out data faults: freshness, `meta.dq_results`, station coverage.
   - Then look at the drift table. If the cause is a regime change (as in 2025–26), retrain
     outside the yearly cycle.
3. **Promotion.** A retrained model becomes active (`is_active`) only when:
   - its LOSO MAE is no worse than the current model's on the same seasons; and
   - it beats persistence on the most recent complete season.
   - The decision is recorded in an ADR. Forecasts already issued keep their old `run_id` in
     `ml.forecast_log`.

**Caveat (checked on the retrospective series, 2026-12-10).** `cv_mae` is a full-year average,
and errors in Oct–Nov are naturally larger. Had the rule been run on the retrospective series,
it would have fired:

- in November 2025 at all three horizons;
- in January 2026 at h = 2;
- in November 2026 at h = 3.

These periods match the documented change in the fire regime, so the rule flags a real
problem. Expect it to fire in most seasons until the model is retrained on 2025–26 data. A
season-matched reference is a possible refinement; adopting it would need an ADR.
