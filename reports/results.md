# Results: final holdout evaluation (PLAN 4.11)

Evaluated **once**. The models were retrained with the frozen configuration
(`models/frozen_config.json`; full-year training, ADR-007) on all development
data (issue days before 2025; targets 2018–Oct 2022, ADR-004) and scored on the locked
2025 season (Sep 15 – Dec 15) and on the 2026 season as an extra test (data to Nov 30).
No tuning or model change was made after seeing these numbers. Met-free features only.
Units µg/m³. Skill = 1 − MAE / MAE(persistence) on the same days. Interval = split-
conformal 80% (p10–p90); severe = PM2.5 > 250 alerts with the threshold fixed on the
training seasons.

## Summary (written after the single evaluation; nothing was changed afterwards)

| LightGBM vs persistence (MAE skill) | h = 1 | h = 2 | h = 3 |
|---|---|---|---|
| LOSO 2018–2021 (development) | +12.7% | +27% | +29% |
| **2025 holdout** | **+2.0%** | **+13.5%** | **+14.9%** |
| 2026 extra test | 0.0% | −12.8% | −10.0% |

- **The forecast does not transfer as well as cross-validation suggested.** On 2025 it is level
  with persistence at h = 1 (32.6 vs 33.3 µg/m³) and better at h = 2–3, but simple climatology is
  as good or better at h = 2–3 (39.2 / 39.8). On 2026 it is worse than persistence at h = 2–3.
  The §3 Q2 target (Oct–Nov h = 1 skill ≥ 15%) is **not met** (2025: 1.7%).
- **Likely main cause: the fire regime changed.** Mean Oct–Nov VIIRS NOAA-20 detections per day
  in our fire window: 2018–2021: 905–1,569; 2025: 212; 2026: 221. The transport-weighted load
  fell by more than 90%. Delhi PM2.5 in Oct–Nov 2025 (about 164 µg/m³) stayed close to the
  2018–2021 levels (144–184). The models learned "high PM2.5 comes with high fire load", so with
  far fewer detections they under-forecast. Bias at h = 2–3 is −20 and −26 µg/m³ in 2025. Our
  data cannot tell apart a real fall in burning from burning that the satellites detect less
  (for example after the early-afternoon VIIRS overpass). Both would break the learned link. The
  2022–2024 seasons, which would have shown the transition, have no target data (ADR-004).
- **Uncertainty partly holds.** In 2025, 80% interval coverage is 84 / 79 / 76% (inside or at
  the 75–85% target band). In 2026 it is 80 / 68 / 66%. Severe-day alerts: h = 1 2025 recall 0.62
  at precision 0.53 (Q3 target recall ≥ 0.7 not met); h = 2–3 recall 0.23 / 0.00.
- **What this means for the project.** Persistence and climatology remain strong references,
  and the honest headline is that a 2018–2021 model does not carry over to the low-fire-count
  regime of 2025–26. Phase 5 attribution should treat fire-feature effects learned on 2018–2021
  with this caveat. Possible remedies, all for a *new* model version evaluated on new data (2027)
  rather than re-tested on this holdout: features relative to each season's own fire level,
  fewer fire-count features, and adding 2025–26 to training.

## Attribution: stubble share of Delhi PM2.5 (Phase 5, PLAN 5.6)

These are shares attributable under model assumptions. They are associations from a nowcast model
with fire features set to early-September levels, not a chemical source apportionment. Numbers
come from the conservative `pm_lags` model, which passed 3 of 4 pre-specified validity checks.
Bands are 90%. Details: `attribution.md`, `attribution_validation.md`.

- In 2018, 2020 and 2021, crop-residue fires were associated with **19–23%** of Delhi's
  season-mean PM2.5 (Sep 15 – Dec 15):
  - 2018: 19% (band 17–25%)
  - 2020: 23% (14–24%)
  - 2021: 21% (14–26%)
- In 2019 the share was 10% (8–13%).
- In the Oct 15 – Nov 20 peak the share rises to 20–27% in those three years, about 39–47 µg/m³
  a day.
- On the 10 worst days of each 2018–2021 season the mean share was 13–26% (average 22%).
- In 2025, with about one sixth of the earlier fire detections, the share was **8% (5–14%)**.
  In 2026 it was 18% (12–20%).
- These numbers are from the rerun of 2026-12-10 (ADR-012: Diwali 2026 correction plus the
  newer data). The first run gave 16–20% for 2018/2020/2021 and 9% for 2025; every value moved
  by at most 3 points and stayed inside its earlier band. Read season shares as ±3 points on top
  of the bands.
- A model without PM2.5 inputs gives 26–50%. It fails the east-wind placebo and the literature
  check, so it is reported only as an unvalidated upper bound. The validated numbers are a
  lower bound by construction, because yesterday's PM2.5 already contains some of yesterday's
  smoke.

## 2025 season (holdout)

### h = 1

| model | n | mae | rmse | bias | skill_% | mae_oct_nov | skill_oct_nov_% |
|---|---|---|---|---|---|---|---|
| persistence | 91 | 33.3 | 47.2 | -1.7 | 0.0 | 34.9 | 0.0 |
| climatology | 91 | 39.0 | 59.7 | -16.6 | -17.3 | 42.0 | -20.6 |
| ridge | 91 | 35.8 | 51.5 | -12.1 | -7.6 | 37.0 | -6.1 |
| lightgbm | 91 | 32.6 | 44.6 | -9.0 | 2.0 | 34.2 | 1.7 |

LightGBM interval and severe alerts:

| coverage_% | severe_days | alerts | hits | precision | recall |
|---|---|---|---|---|---|
| 83.52 | 13.00 | 15.00 | 8.00 | 0.53 | 0.62 |

### h = 2

| model | n | mae | rmse | bias | skill_% | mae_oct_nov | skill_oct_nov_% |
|---|---|---|---|---|---|---|---|
| persistence | 91 | 44.1 | 63.2 | -3.1 | 0.0 | 43.3 | 0.0 |
| climatology | 91 | 39.1 | 59.7 | -16.7 | 11.3 | 42.0 | 3.0 |
| ridge | 91 | 44.5 | 62.9 | -19.6 | -0.8 | 46.7 | -7.8 |
| lightgbm | 91 | 38.2 | 54.3 | -20.3 | 13.5 | 40.6 | 6.4 |

LightGBM interval and severe alerts:

| coverage_% | severe_days | alerts | hits | precision | recall |
|---|---|---|---|---|---|
| 79.12 | 13.00 | 8.00 | 3.00 | 0.38 | 0.23 |

### h = 3

| model | n | mae | rmse | bias | skill_% | mae_oct_nov | skill_oct_nov_% |
|---|---|---|---|---|---|---|---|
| persistence | 91 | 48.1 | 70.3 | -5.4 | 0.0 | 45.6 | 0.0 |
| climatology | 91 | 39.7 | 60.1 | -17.3 | 17.3 | 42.0 | 7.9 |
| ridge | 91 | 46.4 | 64.9 | -25.5 | 3.6 | 49.7 | -8.9 |
| lightgbm | 91 | 40.9 | 58.3 | -25.7 | 14.9 | 42.4 | 7.2 |

LightGBM interval and severe alerts:

| coverage_% | severe_days | alerts | hits | precision | recall |
|---|---|---|---|---|---|
| 75.82 | 13.00 | 3.00 | 0.00 | 0.00 | 0.00 |

## 2026 season (extra test)

> **Erratum (2026-12-10, ADR-012).** Diwali 2026 (8 Nov) was missing from the event calendar,
> so `cal_diwali_window` was 0 on 7–10 Nov 2026 when the tables below were made. With the
> corrected feature, the registered models (unchanged) give LightGBM MAE 23.2 / 35.1 / 40.0 at
> h = 1 / 2 / 3 (was 23.3 / 35.3 / 40.0) and 80% coverage 80 / 69 / 66% (was 80 / 68 / 66%).
> Baselines do not use the feature. The tables are kept as first produced; the 2025 holdout is
> not affected.

### h = 1

| model | n | mae | rmse | bias | skill_% | mae_oct_nov | skill_oct_nov_% |
|---|---|---|---|---|---|---|---|
| persistence | 71 | 23.3 | 33.2 | -3.8 | 0.0 | 25.7 | 0.0 |
| climatology | 71 | 31.1 | 42.7 | 19.8 | -33.4 | 33.2 | -29.4 |
| ridge | 71 | 28.2 | 38.9 | -15.5 | -21.0 | 31.5 | -22.5 |
| lightgbm | 71 | 23.3 | 30.7 | -4.4 | 0.0 | 26.5 | -3.1 |

LightGBM interval and severe alerts:

| coverage_% | severe_days | alerts | hits | precision | recall |
|---|---|---|---|---|---|
| 80.28 | 2.00 | 4.00 | 1.00 | 0.25 | 0.50 |

### h = 2

| model | n | mae | rmse | bias | skill_% | mae_oct_nov | skill_oct_nov_% |
|---|---|---|---|---|---|---|---|
| persistence | 71 | 31.2 | 43.2 | -5.2 | 0.0 | 33.5 | 0.0 |
| climatology | 71 | 31.4 | 42.7 | 20.1 | -0.6 | 33.0 | 1.5 |
| ridge | 71 | 30.3 | 43.9 | -17.2 | 3.0 | 32.9 | 2.0 |
| lightgbm | 71 | 35.3 | 44.9 | -2.5 | -12.8 | 38.4 | -14.4 |

LightGBM interval and severe alerts:

| coverage_% | severe_days | alerts | hits | precision | recall |
|---|---|---|---|---|---|
| 67.61 | 2.00 | 0.00 | 0.00 | – | 0.00 |

### h = 3

| model | n | mae | rmse | bias | skill_% | mae_oct_nov | skill_oct_nov_% |
|---|---|---|---|---|---|---|---|
| persistence | 71 | 36.3 | 48.9 | -6.7 | 0.0 | 37.2 | 0.0 |
| climatology | 71 | 31.7 | 42.9 | 20.6 | 12.7 | 33.0 | 11.4 |
| ridge | 71 | 35.3 | 50.9 | -19.7 | 2.9 | 38.2 | -2.6 |
| lightgbm | 71 | 40.0 | 50.7 | -1.8 | -10.0 | 42.9 | -15.5 |

LightGBM interval and severe alerts:

| coverage_% | severe_days | alerts | hits | precision | recall |
|---|---|---|---|---|---|
| 66.20 | 2.00 | 0.00 | 0.00 | – | 0.00 |

Figures: `reports/figures/final_{2025,2026}_h{1,2,3}.png`.

Data hash `89039eb30e641274`, code `69c0719-dirty`, MLflow run `2d59eb4812294ed180b21e412e4b4ea4` (experiment
`forecast`, stage=final). Model files: `models/final/` (not committed).
