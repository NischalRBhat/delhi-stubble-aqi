# Met-free vs perfect-met (PLAN 4.8, §10.4)

Same LOSO test days (2018–2021), frozen per-horizon LightGBM config, full-year training (ADR-007).
**met-free** uses only what is known at the 18:00 IST issue time; this is the model the
project reports as its forecast. **perfect-met** also sees the observed ERA5 weather of
the target days (`fut_*`), i.e. a perfect weather forecast: an upper bound, not
achievable skill. The live system would sit between the two (PLAN §10.4b). MAE in µg/m³;
skill vs persistence. The config was tuned on these seasons, so absolute values are
slightly optimistic; the 2025 holdout is not used.

## h = 1

| model | 2018 | 2019 | 2020 | 2021 | mean | sd | oct_nov | skill_% | skill_oct_nov_% |
|---|---|---|---|---|---|---|---|---|---|
| persistence | 39.5 | 32.6 | 49.2 | 39.3 | 40.1 | 6.8 | 47.0 | 0.0 | 0.0 |
| met-free | 34.7 | 25.8 | 43.5 | 36.3 | 35.1 | 7.2 | 41.2 | 12.7 | 12.4 |
| perfect-met | 32.3 | 23.4 | 43.0 | 30.8 | 32.4 | 8.1 | 37.6 | 19.6 | 20.0 |

## h = 2

| model | 2018 | 2019 | 2020 | 2021 | mean | sd | oct_nov | skill_% | skill_oct_nov_% |
|---|---|---|---|---|---|---|---|---|---|
| persistence | 49.6 | 47.2 | 64.6 | 53.1 | 53.6 | 7.7 | 63.5 | 0.0 | 0.0 |
| met-free | 29.2 | 39.4 | 44.9 | 41.8 | 38.8 | 6.8 | 46.1 | 27.0 | 27.4 |
| perfect-met | 23.1 | 32.7 | 42.8 | 36.6 | 33.8 | 8.3 | 39.9 | 36.4 | 37.2 |

## h = 3

| model | 2018 | 2019 | 2020 | 2021 | mean | sd | oct_nov | skill_% | skill_oct_nov_% |
|---|---|---|---|---|---|---|---|---|---|
| persistence | 46.6 | 57.6 | 71.6 | 54.3 | 57.5 | 10.5 | 66.7 | 0.0 | 0.0 |
| met-free | 30.5 | 38.6 | 48.7 | 44.9 | 40.7 | 8.0 | 46.9 | 29.1 | 29.7 |
| perfect-met | 19.9 | 30.8 | 42.0 | 39.7 | 33.1 | 10.1 | 39.1 | 42.0 | 41.3 |

Gap met-free − perfect-met (mean MAE): {1: 2.7, 2: 5.0, 3: 7.6}. This is the most that better weather
forecasts could add under this model.

Figures: `reports/figures/met_variants_h{1,2,3}.png`.

Data hash `89039eb30e641274`, code `c694345-dirty`. MLflow experiment `forecast` (stage=met_variants).
