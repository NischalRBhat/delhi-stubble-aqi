# Baselines (PLAN 4.2)

Leave-one-season-out over the 2018–2021 burning seasons (Sep 15 – Dec 15). Each model is
fitted on the other seasons plus Oct 2022 and scored on the held-out season (ADR-004).
The 2025 season is not used. MAE in µg/m³ of Delhi daily PM2.5 on the target day T+h.
Skill % = 100·(1 − MAE / MAE(persistence)). *mean ± sd* is over the four seasons;
*pooled* is over all test days. *oct_nov* = target day in Oct or Nov (PLAN §3 Q2).

- **persistence**: today's PM2.5 up to the 18:00 issue time (00:00–17:59 IST), falling
  back to the latest earlier daily mean (T−1, T−2) and then the 3- and 7-day means.
- **climatology**: mean of log PM2.5 by day of season of the target day over the training
  seasons, 15-day smoothing.
- **ridge**: ridge regression on log1p(PM2.5) with every met-free feature (no `fut_*`),
  median imputation + missing-value indicators fitted per fold, alpha by inner LOSO.

## h = 1 (284 test days; 3 without any PM2.5 in the previous 7 days are not scored, see below)

| model | 2018 | 2019 | 2020 | 2021 | mean | sd | pooled | skill_% | oct_nov | skill_oct_nov_% | bias |
|---|---|---|---|---|---|---|---|---|---|---|---|
| persistence | 39.5 | 32.6 | 49.2 | 39.3 | 40.1 | 6.8 | 39.9 | 0.0 | 47.0 | 0.0 | -2.3 |
| climatology | 42.8 | 50.9 | 56.4 | 54.4 | 51.1 | 6.0 | 51.3 | -28.6 | 59.3 | -26.2 | -13.3 |
| ridge | 34.2 | 38.0 | 54.0 | 55.4 | 45.4 | 10.9 | 45.7 | -14.4 | 54.6 | -16.2 | 0.4 |

Persistence inputs used: {'pm_t0_partial': 257, 'pm_lag1': 21, 'pm_lag2': 4, 'pm_roll3': 0, 'pm_roll7': 2, 'none': 0}.

## h = 2 (282 test days; 5 without any PM2.5 in the previous 7 days are not scored, see below)

| model | 2018 | 2019 | 2020 | 2021 | mean | sd | pooled | skill_% | oct_nov | skill_oct_nov_% | bias |
|---|---|---|---|---|---|---|---|---|---|---|---|
| persistence | 49.6 | 47.2 | 64.6 | 53.1 | 53.6 | 7.7 | 53.6 | 0.0 | 63.5 | 0.0 | -2.2 |
| climatology | 43.4 | 49.6 | 56.1 | 55.1 | 51.0 | 5.9 | 51.3 | 4.3 | 59.0 | 7.0 | -12.7 |
| ridge | 38.1 | 43.9 | 62.6 | 72.9 | 54.4 | 16.2 | 54.9 | -2.4 | 65.5 | -3.2 | -0.7 |

Persistence inputs used: {'pm_t0_partial': 260, 'pm_lag1': 16, 'pm_lag2': 5, 'pm_roll3': 0, 'pm_roll7': 1, 'none': 0}.

## h = 3 (279 test days; 7 without any PM2.5 in the previous 7 days are not scored, see below)

| model | 2018 | 2019 | 2020 | 2021 | mean | sd | pooled | skill_% | oct_nov | skill_oct_nov_% | bias |
|---|---|---|---|---|---|---|---|---|---|---|---|
| persistence | 46.6 | 57.6 | 71.6 | 54.3 | 57.5 | 10.5 | 57.8 | 0.0 | 66.7 | 0.0 | -2.4 |
| climatology | 43.8 | 47.8 | 56.0 | 54.6 | 50.5 | 5.8 | 50.8 | 12.2 | 58.3 | 12.5 | -11.9 |
| ridge | 41.5 | 46.3 | 63.4 | 73.8 | 56.2 | 15.0 | 56.7 | 1.9 | 66.0 | 1.0 | -2.4 |

Persistence inputs used: {'pm_t0_partial': 251, 'pm_lag1': 22, 'pm_lag2': 4, 'pm_roll3': 0, 'pm_roll7': 2, 'none': 0}.

Unscored days are the last days of the documented OpenAQ outages (2019-11-09..11,
2021-10-11..13) and 2020-09-25. With no recent observation persistence is
undefined, so all models are scored on the same reduced set.
Nothing is imputed (ADR-006).

Figures: `reports/figures/baselines_h{1,2,3}.png`.

Data hash `89039eb30e641274`, code `4e79bf0-dirty`. MLflow experiment `forecast` (stage=baseline).
