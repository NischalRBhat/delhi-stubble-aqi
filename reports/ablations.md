# Ablations and hypothesis tests (PLAN 4.5)

LOSO over 2018–2021 with the frozen per-horizon LightGBM config
(`models/frozen_config.json`) and the same test days for every variant. The config was
tuned on these seasons, so the absolute MAEs are slightly optimistic; the differences
between variants are the point.
Met-free features (no `fut_*`). MAE in µg/m³; Δ = variant − full (negative = better).

Variants: **no_fire** drops every `fire_*` column; **raw_fire_only** keeps counts/FRP
(by state, ring, lags) and drops the transport-weighted load; **transport_only** keeps
only the transport-weighted load (`fire_tw*`, `fire_n_upwind` and its lags); **no_blh**
drops boundary-layer height and ventilation; **full_year_training** adds off-season
days to training (weight 0.3, test days unchanged); **modis_fire** rebuilds every fire
feature from MODIS instead of VIIRS NOAA-20.

## MAE by variant

### h = 1

| variant | 2018 | 2019 | 2020 | 2021 | mean | sd | delta_vs_full |
|---|---|---|---|---|---|---|---|
| full | 35.5 | 28.7 | 46.6 | 37.7 | 37.2 | 7.4 | 0.0 |
| no_fire | 35.8 | 27.7 | 45.8 | 34.1 | 35.9 | 7.5 | -1.3 |
| raw_fire_only | 34.5 | 26.0 | 46.0 | 36.7 | 35.8 | 8.2 | -1.3 |
| transport_only | 36.1 | 27.8 | 46.8 | 37.4 | 37.0 | 7.8 | -0.1 |
| no_blh | 36.1 | 28.1 | 45.8 | 36.9 | 36.7 | 7.2 | -0.4 |
| full_year_training | 34.7 | 25.8 | 43.5 | 36.3 | 35.1 | 7.2 | -2.1 |
| modis_fire | 36.8 | 27.6 | 47.1 | 37.3 | 37.2 | 8.0 | 0.0 |

### h = 2

| variant | 2018 | 2019 | 2020 | 2021 | mean | sd | delta_vs_full |
|---|---|---|---|---|---|---|---|
| full | 28.5 | 39.3 | 45.5 | 44.1 | 39.4 | 7.7 | 0.0 |
| no_fire | 32.5 | 43.4 | 46.9 | 45.7 | 42.1 | 6.5 | 2.8 |
| raw_fire_only | 30.7 | 39.8 | 45.6 | 42.6 | 39.7 | 6.4 | 0.3 |
| transport_only | 31.7 | 43.0 | 47.6 | 46.3 | 42.1 | 7.2 | 2.8 |
| no_blh | 29.9 | 39.1 | 45.7 | 43.8 | 39.6 | 7.1 | 0.3 |
| full_year_training | 29.2 | 39.4 | 44.9 | 41.8 | 38.8 | 6.8 | -0.6 |
| modis_fire | 31.3 | 40.3 | 46.3 | 47.3 | 41.3 | 7.4 | 1.9 |

### h = 3

| variant | 2018 | 2019 | 2020 | 2021 | mean | sd | delta_vs_full |
|---|---|---|---|---|---|---|---|
| full | 31.8 | 38.5 | 50.6 | 45.1 | 41.5 | 8.1 | 0.0 |
| no_fire | 31.9 | 44.8 | 52.9 | 50.6 | 45.0 | 9.4 | 3.6 |
| raw_fire_only | 31.8 | 37.9 | 50.4 | 46.1 | 41.6 | 8.3 | 0.1 |
| transport_only | 36.4 | 42.5 | 53.1 | 50.3 | 45.6 | 7.6 | 4.1 |
| no_blh | 31.0 | 38.4 | 52.0 | 44.7 | 41.5 | 8.9 | 0.1 |
| full_year_training | 30.5 | 38.6 | 48.7 | 44.9 | 40.7 | 8.0 | -0.8 |
| modis_fire | 32.3 | 39.8 | 47.6 | 51.8 | 42.9 | 8.6 | 1.4 |

## Hypotheses (reports/hypotheses.md)

- **H1** transport-weighted beats raw fire features (h = 1, ≥ 3 of 4 folds): **not supported**. Gain raw − transport per season: {2018: -1.64, 2019: -1.72, 2020: -0.82, 2021: -0.71} (0/4 wins).
- **H2** lags 0–2 carry > 75% of fire importance (h = 1, grouped permutation on the test folds): **supported**. Share = 0.88. MAE increase per group: {'lag0': 0.27, 'lag0-2 (sum)': 0.07, 'season_to_date': 0.05, 'lag2': -0.1, 'lag1': -0.14, 'lag3': -0.28}.
- **H3** meteorology > fire overall, fire > meteorology on high-fire days (grouped TreeSHAP, |log-scale contribution|, h = 1): **not supported**. Overall met 0.060 vs fire 0.038; by fire-load tercile:

| tercile | met | fire |
|---|---|---|
| low | 0.065 | 0.036 |
| mid | 0.061 | 0.032 |
| high | 0.055 | 0.046 |

- **H4** fire features help more at h = 1 than h = 3, and help at h = 1 in ≥ 3 of 4 folds: **not supported**. Mean gain (no_fire − full) by horizon: {1: -1.3, 2: 2.76, 3: 3.56}; h = 1 per season: {2018: 0.27, 2019: -1.03, 2020: -0.83, 2021: -3.6}.
- **H5** post-Diwali effect after controlling for fire and weather (Ridge, 90% moving-block bootstrap CI): **not supported**. Effect on next-day PM2.5 +17% (90% CI -2% to +46%), 16 Diwali-window days of 287.

## Takeaways

- **Fire features pay off 2–3 days ahead, not next day.** Without them MAE rises by 2.8 (h = 2)
  and 3.6 µg/m³ (h = 3), worse in 4 of 4 seasons at both horizons. At h = 1 the model is
  1.3 µg/m³ *better* without them: today's PM2.5 already carries yesterday's smoke, and extra fire
  columns add noise on ~280 training days. H4 is therefore reversed, not just unsupported.
- **The hand-built transport load does not beat raw fire counts/FRP** (H1 not supported, 0/4
  seasons at h = 1). Alone it is the weakest fire representation at h = 2–3; raw counts/FRP by
  state and distance ring already let the trees learn the geography. Keeping both (the full set)
  is as good as raw-only. VIIRS NOAA-20 beats MODIS at h = 2–3 (+1.9 / +1.4 µg/m³ with MODIS),
  and removing BLH changes little because other weather features carry the same signal.
- **Training on the whole year helps** (off-season days at weight 0.3): −2.1 µg/m³ at h = 1 (4/4
  seasons), −0.6 and −0.8 at h = 2–3. Adopting it would change the frozen config, which was set
  before this result; it is listed as a decision for the user before the final holdout run (4.11).
  Meteorology outweighs fire in every fire-load tercile (H3 not supported), though the fire share
  is largest in the top tercile. The post-Diwali effect (+17%) is not significant (90% CI −2% to
  +46%, only 16 window days).

Data hash `89039eb30e641274`, code `f7405cb-dirty`. MLflow experiment `forecast` (stage=ablation).
