# Hypotheses to test in Phase 4 (PLAN 2.6)

Derived from `reports/eda_findings.md`. Each is tested with leave-one-season-out CV on 2018–2021 (+Oct 2022 rows), never on the 2025 holdout. The comparison metric is daily-mean PM2.5 MAE in µg/m³, unless stated otherwise.

| # | Hypothesis | Evidence that motivates it | Test (Phase 4) | Supported if |
|---|---|---|---|---|
| H1 | An upwind-, distance- and wind-speed-weighted fire load predicts Delhi PM2.5 better than raw Punjab+Haryana counts or FRP. | Seasonal-anomaly correlation is only 0.22–0.24 for raw FRP (fig. 3), while severe days are more often north-westerly (fig. 4). | Ablation: the same LightGBM with (a) raw fire features vs (b) transport-weighted fire features. | (b) has lower LOSO MAE in ≥ 3 of 4 folds |
| H2 | Fire influence peaks at a 1-day lag and is negligible beyond 3 days. | The anomaly correlation peaks at lag 1 and decays to 0.10 by lag 5 (fig. 3). | Permutation importance / SHAP of fire lags 0–5 in the t+1 model. | Lags 0–2 carry > 75% of the total fire importance |
| H3 | Night-time BLH and ventilation explain more PM2.5 variance than fire activity on most season days. Fire dominates only on peak-burning days. | ρ(PM, night BLH) = −0.50 vs ρ ≈ 0.23 for fire anomalies (figs. 3, 5). | Grouped SHAP: meteorology vs fire, split by fire-load tercile. | Meteorology > fire overall; fire > meteorology in the top fire tercile |
| H4 | Adding fire features improves t+1 forecasts beyond persistence + meteorology, and the gain shrinks at t+3. | Fire signal is short-lived (fig. 3). | Model with vs without the fire group, at h = 1, 2, 3. | MAE gain at h=1 > the gain at h=3, and > 0 in ≥ 3 of 4 folds |
| H5 | The post-Diwali increase stays significant after controlling for fire load and weather. | Jumps in 3 of 4 seasons, and the 2020 exception coincides with rain (fig. 6). | Coefficient of `is_diwali_window` in a Ridge model with fire + met covariates (bootstrap CI over days). | 90% CI of the Diwali effect excludes 0 |

Notes. 2023–2024 cannot be used for any test (no city-wide target, ADR-004). Fire counts fell sharply after 2021 (fig. 2), so models trained on 2018–2021 meet a different fire regime in 2025–2026. The final holdout will show whether the relationships transfer, and that will be reported either way.
