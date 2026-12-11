# Uncertainty and severe-day alerts (PLAN 4.6, 4.7)

LOSO over 2018–2021, frozen per-horizon LightGBM config, full-year training (ADR-007; chosen after seeing LOSO results, so these numbers are slightly optimistic).
The 2025 holdout is not used. Units µg/m³.

**Method.** Split-conformal on the log scale. In each outer fold the model is run with
inner leave-one-season-out on the training seasons; the out-of-fold log residuals of
in-season days are the calibration set. p10/p90 = point forecast × exp(residual
quantiles), nominal 80%. P(severe) = share of calibration residuals that would put the
forecast above 250 µg/m³. The alert threshold on that probability is chosen on the
calibration predictions only: the highest recall with precision ≥ 0.5.

Targets: [p10, p90] coverage 75–85% (PLAN 4.6); severe recall ≥ 0.7 at precision ≥ 0.5
(PLAN §3 Q3).

## h = 1

Point MAE (p50) 34.8 vs persistence 39.9 (skill 12.7%); Oct–Nov 41.2 vs 47.0 (skill 12.4%).

Interval coverage 81.3% (within 75–85%).

| season | n | coverage_% | below_p10_% | above_p90_% | width_median | pinball_p10 | pinball_p50 | pinball_p90 | mae |
|---|---|---|---|---|---|---|---|---|---|
| 2018 | 63 | 82.54 | 7.94 | 9.52 | 112.41 | 7.50 | 17.33 | 13.68 | 34.67 |
| 2019 | 77 | 83.12 | 12.99 | 3.90 | 105.97 | 5.93 | 12.91 | 7.37 | 25.82 |
| 2020 | 69 | 78.26 | 7.25 | 14.49 | 124.78 | 9.96 | 21.73 | 11.50 | 43.45 |
| 2021 | 75 | 81.33 | 6.67 | 12.00 | 124.96 | 7.25 | 18.16 | 9.88 | 36.33 |
| pooled | 284 | 81.34 | 8.80 | 9.86 | 115.87 | 7.61 | 17.42 | 10.44 | 34.84 |

Severe alerts: precision 0.53, recall 0.78 (31 of 40 severe days caught, 58 alerts).

| season | n | severe_days | alerts | hits | precision | recall | threshold |
|---|---|---|---|---|---|---|---|
| 2018 | 63 | 7 | 10 | 5 | 0.50 | 0.71 | 0.28 |
| 2019 | 77 | 9 | 11 | 7 | 0.64 | 0.78 | 0.37 |
| 2020 | 69 | 11 | 20 | 9 | 0.45 | 0.82 | 0.28 |
| 2021 | 75 | 13 | 17 | 10 | 0.59 | 0.77 | 0.31 |
| pooled | 284 | 40 | 58 | 31 | 0.53 | 0.78 | – |

## h = 2

Point MAE (p50) 39.1 vs persistence 53.6 (skill 27.0%); Oct–Nov 46.1 vs 63.5 (skill 27.4%).

Interval coverage 81.2% (within 75–85%).

| season | n | coverage_% | below_p10_% | above_p90_% | width_median | pinball_p10 | pinball_p50 | pinball_p90 | mae |
|---|---|---|---|---|---|---|---|---|---|
| 2018 | 62 | 87.10 | 3.23 | 9.68 | 120.35 | 7.17 | 14.58 | 9.73 | 29.16 |
| 2019 | 76 | 71.05 | 21.05 | 7.89 | 107.23 | 7.73 | 19.71 | 9.89 | 39.41 |
| 2020 | 70 | 82.86 | 7.14 | 10.00 | 154.54 | 8.70 | 22.44 | 13.50 | 44.89 |
| 2021 | 74 | 85.14 | 9.46 | 5.41 | 149.01 | 8.61 | 20.88 | 11.18 | 41.76 |
| pooled | 282 | 81.21 | 10.64 | 8.16 | 139.53 | 8.08 | 19.57 | 11.09 | 39.13 |

Severe alerts: precision 0.62, recall 0.46 (18 of 39 severe days caught, 29 alerts).

| season | n | severe_days | alerts | hits | precision | recall | threshold |
|---|---|---|---|---|---|---|---|
| 2018 | 62 | 7 | 8 | 4 | 0.50 | 0.57 | 0.34 |
| 2019 | 76 | 8 | 0 | 0 | – | 0.00 | 0.36 |
| 2020 | 70 | 11 | 9 | 7 | 0.78 | 0.64 | 0.42 |
| 2021 | 74 | 13 | 12 | 7 | 0.58 | 0.54 | 0.37 |
| pooled | 282 | 39 | 29 | 18 | 0.62 | 0.46 | – |

## h = 3

Point MAE (p50) 41.0 vs persistence 57.8 (skill 29.1%); Oct–Nov 46.9 vs 66.7 (skill 29.7%).

Interval coverage 81.0% (within 75–85%).

| season | n | coverage_% | below_p10_% | above_p90_% | width_median | pinball_p10 | pinball_p50 | pinball_p90 | mae |
|---|---|---|---|---|---|---|---|---|---|
| 2018 | 61 | 86.89 | 1.64 | 11.48 | 109.31 | 7.42 | 15.27 | 7.77 | 30.55 |
| 2019 | 75 | 76.00 | 18.67 | 5.33 | 117.96 | 8.04 | 19.28 | 8.44 | 38.57 |
| 2020 | 70 | 80.00 | 10.00 | 10.00 | 152.29 | 8.39 | 24.37 | 13.47 | 48.74 |
| 2021 | 73 | 82.19 | 10.96 | 6.85 | 154.31 | 10.10 | 22.45 | 10.74 | 44.89 |
| pooled | 279 | 81.00 | 10.75 | 8.24 | 139.45 | 8.53 | 20.51 | 10.16 | 41.02 |

Severe alerts: precision 0.50, recall 0.55 (21 of 38 severe days caught, 42 alerts).

| season | n | severe_days | alerts | hits | precision | recall | threshold |
|---|---|---|---|---|---|---|---|
| 2018 | 61 | 7 | 6 | 4 | 0.67 | 0.57 | 0.37 |
| 2019 | 75 | 7 | 4 | 1 | 0.25 | 0.14 | 0.34 |
| 2020 | 70 | 11 | 18 | 8 | 0.44 | 0.73 | 0.33 |
| 2021 | 73 | 13 | 14 | 8 | 0.57 | 0.62 | 0.43 |
| pooled | 279 | 38 | 42 | 21 | 0.50 | 0.55 | – |

Figures: `reports/figures/severe_pr.png`, `reports/figures/intervals_h{1,2,3}.png`.

Data hash `89039eb30e641274`, code `b7699cd-dirty`. MLflow experiment `forecast` (stage=uncertainty).
