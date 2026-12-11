# LightGBM point models (PLAN 4.3)

Same LOSO protocol and test days as `reports/baselines.md` (2018–2021 seasons; 2025
not used). Met-free features only (no `fut_*`). MAE in µg/m³.

- **lightgbm** (default): L1 objective on log1p(y) − log1p(persistence), i.e. it learns
  the change from today's level. Fixed before any result was seen.
- **lightgbm_level**: the same model learning log1p(y) directly, for comparison.
- Tree count: early stopping (patience 100, lr 0.03) on each inner leave-one-season-out
  split of the training seasons; refit on all training rows with the median.

The level variant scores better on these test seasons, but choosing it from this table
would be selecting on the test folds. The choice is made in 4.4 by inner LOSO only.

## h = 1

| model | 2018 | 2019 | 2020 | 2021 | mean | sd | pooled | skill_% | oct_nov | skill_oct_nov_% | bias |
|---|---|---|---|---|---|---|---|---|---|---|---|
| persistence | 39.5 | 32.6 | 49.2 | 39.3 | 40.1 | 6.8 | 39.9 | 0.0 | 47.0 | 0.0 | -2.3 |
| climatology | 42.8 | 50.9 | 56.4 | 54.4 | 51.1 | 6.0 | 51.3 | -28.6 | 59.3 | -26.2 | -13.3 |
| ridge | 34.2 | 38.0 | 54.0 | 55.4 | 45.4 | 10.9 | 45.7 | -14.4 | 54.6 | -16.2 | 0.4 |
| lightgbm | 35.5 | 28.7 | 46.6 | 37.7 | 37.2 | 7.4 | 37.0 | 7.4 | 43.0 | 8.5 | 0.8 |
| lightgbm_level | 29.0 | 32.3 | 41.2 | 38.0 | 35.1 | 5.5 | 35.2 | 11.7 | 41.5 | 11.7 | -7.9 |

Top features (mean share of gain over folds, default model):

| feature | gain_share |
|---|---|
| pm_t0_partial | 0.138 |
| pm_lag1 | 0.058 |
| met_wd10_sin | 0.052 |
| met_blh_night_min | 0.040 |
| met_vent | 0.039 |
| pm_lag7 | 0.036 |
| met_rh | 0.030 |
| met_t2m | 0.028 |
| pm_lag2 | 0.028 |
| path_v100 | 0.026 |
| met_wd10_cos | 0.025 |
| fire_frp_ring_500plus | 0.023 |
| pm_t0_eve | 0.023 |
| fire_frp_other | 0.022 |
| path_ws100 | 0.022 |

## h = 2

| model | 2018 | 2019 | 2020 | 2021 | mean | sd | pooled | skill_% | oct_nov | skill_oct_nov_% | bias |
|---|---|---|---|---|---|---|---|---|---|---|---|
| persistence | 49.6 | 47.2 | 64.6 | 53.1 | 53.6 | 7.7 | 53.6 | 0.0 | 63.5 | 0.0 | -2.2 |
| climatology | 43.4 | 49.6 | 56.1 | 55.1 | 51.0 | 5.9 | 51.3 | 4.3 | 59.0 | 7.0 | -12.7 |
| ridge | 38.1 | 43.9 | 62.6 | 72.9 | 54.4 | 16.2 | 54.9 | -2.4 | 65.5 | -3.2 | -0.7 |
| lightgbm | 39.9 | 40.9 | 63.4 | 51.0 | 48.8 | 10.9 | 48.9 | 8.7 | 59.0 | 7.0 | 7.6 |
| lightgbm_level | 30.7 | 39.2 | 47.5 | 43.7 | 40.3 | 7.2 | 40.6 | 24.3 | 47.8 | 24.7 | -5.9 |

Top features (mean share of gain over folds, default model):

| feature | gain_share |
|---|---|
| pm_t0_partial | 0.105 |
| met_wd10_sin | 0.071 |
| met_blh_night_min | 0.062 |
| pm_lag1 | 0.059 |
| pm_lag7 | 0.040 |
| met_rh | 0.034 |
| fire_tw24_lag3 | 0.034 |
| met_t2m | 0.034 |
| pm_lag2 | 0.033 |
| path_u100 | 0.027 |
| pm_t0_eve | 0.026 |
| pm_roll3 | 0.026 |
| met_wd10_cos | 0.024 |
| fire_frp_src_lag3 | 0.022 |
| met_blh_day | 0.021 |

## h = 3

| model | 2018 | 2019 | 2020 | 2021 | mean | sd | pooled | skill_% | oct_nov | skill_oct_nov_% | bias |
|---|---|---|---|---|---|---|---|---|---|---|---|
| persistence | 46.6 | 57.6 | 71.6 | 54.3 | 57.5 | 10.5 | 57.8 | 0.0 | 66.7 | 0.0 | -2.4 |
| climatology | 43.8 | 47.8 | 56.0 | 54.6 | 50.5 | 5.8 | 50.8 | 12.2 | 58.3 | 12.5 | -11.9 |
| ridge | 41.5 | 46.3 | 63.4 | 73.8 | 56.2 | 15.0 | 56.7 | 1.9 | 66.0 | 1.0 | -2.4 |
| lightgbm | 37.8 | 48.8 | 68.5 | 44.8 | 50.0 | 13.2 | 50.3 | 13.0 | 58.8 | 11.8 | 4.5 |
| lightgbm_level | 33.2 | 43.7 | 51.7 | 44.3 | 43.2 | 7.6 | 43.6 | 24.7 | 49.6 | 25.5 | -3.1 |

Top features (mean share of gain over folds, default model):

| feature | gain_share |
|---|---|
| pm_t0_partial | 0.111 |
| met_t2m | 0.070 |
| pm_t0_eve | 0.054 |
| pm_lag1 | 0.051 |
| met_ws10 | 0.049 |
| met_wd10_sin | 0.040 |
| met_rh | 0.035 |
| fire_tw24_lag3 | 0.030 |
| fire_frp_ring_500plus | 0.030 |
| path_ws100 | 0.029 |
| met_wd10_cos | 0.027 |
| pm_lag2 | 0.026 |
| pm_lag7 | 0.025 |
| met_vent | 0.023 |
| fire_frp_other | 0.023 |

Data hash `89039eb30e641274`, code `475b230-dirty`. MLflow experiment `forecast` (stage=lightgbm).
