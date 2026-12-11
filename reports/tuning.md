# Hyperparameter tuning (PLAN 4.4)

Nested CV. For each outer test season (2018–2021), Optuna (TPE, 50 trials) searched
on the other seasons only, scored by inner leave-one-season-out MAE. Search space: target
mode (anchor/level), n_rounds 50–1000, num_leaves 4–31, min_data_in_leaf 5–40,
learning_rate 0.01–0.1, feature_fraction 0.4–1, lambda_l2 0.001–10. The default is the 4.3
model (anchor mode, early-stopped). Met-free features. MAE in µg/m³.

Rule (fixed in advance): use the tuned procedure for a horizon only if the mean per-season
gain exceeds the standard deviation of the per-season gains.

## h = 1: **default kept** (gain 0.3 ± 4.0)

| model | 2018 | 2019 | 2020 | 2021 | mean | oct_nov |
|---|---|---|---|---|---|---|
| default | 35.5 | 28.7 | 46.6 | 37.7 | 37.2 | 43.0 |
| tuned | 36.5 | 31.5 | 40.4 | 38.9 | 36.8 | 44.0 |
| gain | -1.0 | -2.8 | 6.2 | -1.1 | 0.3 | -1.0 |

Config chosen per outer fold:

- 2018: anchor, 924 rounds, num_leaves=8, min_data_in_leaf=8, learning_rate=0.0822, feature_fraction=0.65, lambda_l2=0.00527 (inner MAE 36.39)
- 2019: level, 374 rounds, num_leaves=4, min_data_in_leaf=21, learning_rate=0.0555, feature_fraction=0.438, lambda_l2=1.74 (inner MAE 36.33)
- 2020: level, 787 rounds, num_leaves=13, min_data_in_leaf=5, learning_rate=0.0123, feature_fraction=0.705, lambda_l2=0.403 (inner MAE 32.04)
- 2021: level, 253 rounds, num_leaves=22, min_data_in_leaf=8, learning_rate=0.0444, feature_fraction=0.639, lambda_l2=0.553 (inner MAE 34.45)

Frozen for h = 1: `{"use": "default", "mode": "anchor"}`

## h = 2: **tuned** (gain 8.9 ± 7.1)

| model | 2018 | 2019 | 2020 | 2021 | mean | oct_nov |
|---|---|---|---|---|---|---|
| default | 39.9 | 40.9 | 63.4 | 51.0 | 48.8 | 59.0 |
| tuned | 29.7 | 38.9 | 45.1 | 45.7 | 39.8 | 48.3 |
| gain | 10.2 | 2.1 | 18.3 | 5.2 | 8.9 | 10.7 |

Config chosen per outer fold:

- 2018: level, 267 rounds, num_leaves=21, min_data_in_leaf=6, learning_rate=0.0183, feature_fraction=0.439, lambda_l2=0.0652 (inner MAE 42.85)
- 2019: level, 126 rounds, num_leaves=17, min_data_in_leaf=13, learning_rate=0.0727, feature_fraction=0.92, lambda_l2=0.178 (inner MAE 39.62)
- 2020: level, 473 rounds, num_leaves=10, min_data_in_leaf=5, learning_rate=0.0216, feature_fraction=0.781, lambda_l2=1.1 (inner MAE 38.41)
- 2021: level, 512 rounds, num_leaves=15, min_data_in_leaf=12, learning_rate=0.0265, feature_fraction=0.42, lambda_l2=0.00846 (inner MAE 38.9)

Frozen for h = 2: `{"use": "tuned", "mode": "level", "n_rounds": 216, "params": {"num_leaves": 25, "min_data_in_leaf": 11, "learning_rate": 0.02297005764703767, "feature_fraction": 0.8863548762133393, "lambda_l2": 0.02156687982880773}, "inner_mae": 39.36}`

## h = 3: **tuned** (gain 9.3 ± 8.3)

| model | 2018 | 2019 | 2020 | 2021 | mean | oct_nov |
|---|---|---|---|---|---|---|
| default | 37.8 | 48.8 | 68.5 | 44.8 | 50.0 | 58.8 |
| tuned | 32.1 | 39.1 | 47.9 | 43.6 | 40.7 | 46.8 |
| gain | 5.8 | 9.7 | 20.7 | 1.2 | 9.3 | 12.0 |

Config chosen per outer fold:

- 2018: level, 260 rounds, num_leaves=19, min_data_in_leaf=5, learning_rate=0.0304, feature_fraction=0.512, lambda_l2=0.005 (inner MAE 45.03)
- 2019: level, 562 rounds, num_leaves=30, min_data_in_leaf=27, learning_rate=0.0166, feature_fraction=0.512, lambda_l2=0.0212 (inner MAE 44.24)
- 2020: level, 375 rounds, num_leaves=28, min_data_in_leaf=5, learning_rate=0.0319, feature_fraction=0.93, lambda_l2=0.0189 (inner MAE 38.82)
- 2021: level, 353 rounds, num_leaves=30, min_data_in_leaf=5, learning_rate=0.0435, feature_fraction=0.405, lambda_l2=0.0499 (inner MAE 39.48)

Frozen for h = 3: `{"use": "tuned", "mode": "level", "n_rounds": 886, "params": {"num_leaves": 8, "min_data_in_leaf": 34, "learning_rate": 0.01608069179805841, "feature_fraction": 0.7610339130782984, "lambda_l2": 0.30980282452978314}, "inner_mae": 41.49}`

Frozen configs: `models/frozen_config.json`.

Data hash `89039eb30e641274`, code `1a16f54-dirty`. MLflow experiment `forecast` (stage=tuning).
