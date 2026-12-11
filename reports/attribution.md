# Stubble attribution (PLAN 5.1–5.4)

Method (ADR-008, PLAN §10.5): a same-day nowcast of Delhi daily PM2.5 from fire, weather
and calendar features, trained leave-one-season-out over 2018–2021, 2025 and 2026
(2022 training-only; off-season days weighted 0.3). Every number below is
**out-of-fold**: each season is explained by models that never saw it. The **main**
model has no PM2.5 inputs; **pm_lags** adds PM2.5 lags 1–7 and rolling means (a lower
bound, because yesterday's PM2.5 already carries yesterday's smoke). The counterfactual
sets every fire feature to its early-September (Sep 1–14) median, i.e. background fires
but no residue burning, and re-predicts. Bands: 5th–95th percentile over 30 replicate fold models, each
trained without one more training season (cycling) and with a new seed. Days with a FIRMS
outage (fire features unknown) get no share.

These are shares **attributable under model assumptions**: an association learned from
data, not a chemical source apportionment. Checks: `attribution_validation.md`.

## 5.1 Nowcast accuracy (MAE, µg/m³, out-of-fold)

Same days for the first three columns (yesterday's PM2.5 known). For reference, the
h = 1 forecaster's LOSO MAE is 35.1 (2018–2021, `met_variants.md`).

| season | n | persistence (T-1) | nowcast main (no PM) | nowcast pm_lags | n all | main, all days |
|---|---|---|---|---|---|---|
| 2018 | 60 | 31.6 | 27.1 | 22.4 | 63 | 26.2 |
| 2019 | 75 | 28.0 | 37.4 | 26.5 | 78 | 39.1 |
| 2020 | 54 | 43.5 | 46.5 | 38.4 | 70 | 42.9 |
| 2021 | 72 | 34.0 | 38.3 | 26.4 | 76 | 38.5 |
| 2025 | 90 | 28.3 | 51.4 | 25.9 | 91 | 51.0 |
| 2026 | 73 | 20.8 | 37.2 | 21.3 | 75 | 37.8 |
| all | 424 | 30.3 | 40.2 | 26.4 | 453 | 40.0 |

Tree counts (inner LOSO early stopping): main {2018: 166, 2019: 214, 2020: 267, 2021: 167, 2025: 233, 2026: 269}, pm_lags {2018: 879, 2019: 362, 2020: 486, 2021: 474, 2025: 293, 2026: 358}.

## 5.3–5.4 Stubble share by season, % (90% band)

season = fire part of the season-mean predicted PM2.5 (Sep 15 – Dec 15); peak = same for
Oct 15 – Nov 20; worst-10 = mean daily share on the season's 10 highest observed days;
µg/m³ = mean fire contribution per day.

### main

| season | days | PM2.5 mean | season % | peak % | worst-10 % | µg/m³ season | µg/m³ peak |
|---|---|---|---|---|---|---|---|
| 2018 | 63 | 140.2 | 45 (40–50) | 50 (45–57) | 55 (49–61) | 54 (47–61) | 86 (74–98) |
| 2019 | 78 | 128.0 | 26 (25–37) | 34 (34–47) | 30 (26–44) | 28 (26–40) | 44 (41–64) |
| 2020 | 70 | 163.5 | 50 (43–54) | 57 (51–61) | 61 (53–65) | 76 (63–82) | 105 (87–113) |
| 2021 | 76 | 151.5 | 47 (42–52) | 55 (52–61) | 57 (52–62) | 72 (63–80) | 108 (99–121) |
| 2025 | 91 | 148.3 | 30 (23–34) | 36 (31–41) | 34 (23–39) | 32 (24–40) | 47 (39–57) |
| 2026 | 75 | 103.3 | 38 (26–41) | 43 (30–47) | 48 (32–49) | 45 (30–47) | 69 (44–72) |

### pm_lags

| season | days | PM2.5 mean | season % | peak % | worst-10 % | µg/m³ season | µg/m³ peak |
|---|---|---|---|---|---|---|---|
| 2018 | 63 | 140.2 | 19 (17–25) | 20 (18–28) | 23 (20–31) | 25 (22–34) | 39 (34–55) |
| 2019 | 78 | 128.0 | 10 (8–13) | 12 (11–17) | 13 (12–18) | 11 (9–15) | 18 (16–25) |
| 2020 | 70 | 163.5 | 23 (14–24) | 25 (15–26) | 26 (17–27) | 33 (21–35) | 45 (27–47) |
| 2021 | 76 | 151.5 | 21 (14–26) | 27 (20–32) | 25 (20–32) | 32 (21–40) | 47 (36–59) |
| 2025 | 91 | 148.3 | 8 (5–14) | 10 (7–15) | 8 (5–15) | 11 (7–19) | 17 (11–27) |
| 2026 | 75 | 103.3 | 18 (12–20) | 19 (13–23) | 17 (12–24) | 19 (13–22) | 29 (20–35) |

## 5.2 SHAP vs counterfactual (main model)

Fire-group TreeSHAP converted to µg/m³ as expm1(f) − expm1(f − φ_fire). SHAP measures
fire against the average training day (which has some fire), the counterfactual against
early-September fire levels, so SHAP is lower and can be negative on low-fire days.
Daily correlation of the two: 0.97.

| season | counterfactual µg/m³ | SHAP µg/m³ |
|---|---|---|
| 2018 | 53.7 | 27.2 |
| 2019 | 28.0 | 9.8 |
| 2020 | 75.5 | 43.9 |
| 2021 | 72.4 | 40.8 |
| 2025 | 32.4 | 6.8 |
| 2026 | 45.3 | 13.7 |

Figures: `figures/attribution_seasons.png`, `figures/attribution_shap_summary.png`,
`figures/attribution_shap_dependence.png`, `figures/attribution_dose_response.png`.

## Takeaways

- **Use pm_lags for the headline; treat main as an unsupported upper bound.** pm_lags passes 3
  of the 4 pre-specified checks and nearly passes the fourth. The main model fails the east-wind
  placebo and the literature check (`attribution_validation.md`).
- **pm_lags (conservative) shares:** 8–23% of the season-mean PM2.5 and 10–27% in the Oct 15 –
  Nov 20 peak. In µg/m³ that is 17–47 a day in the peak.
  - 2018, 2020 and 2021 are the highest (season 19–23%).
  - 2019 (10%) and 2025 (8%) are the lowest.
- **Main-model shares:** 26–50%. On the 10 worst days of 2018–2021 its shares are 55–61% in
  three of the four seasons, above every published figure we found.
- **2025 vs 2026.** 2025 has the lowest share, 8% (5–14%), with Oct–Nov detections about 1/6
  of the 2018–21 level. 2026 has similar detection counts but 18% (12–20%). The share depends
  on wind transport and the overall PM2.5 level as well as on counts, so detection counts alone
  do not set it.
- **Sensitivity to the training data (rerun 2026-12-10, ADR-012).** Correcting Diwali 2026 and
  adding the data that arrived since the first run moved the season shares by up to 3 points
  (e.g. 2018 16% → 19%, 2025 9% → 8%), each inside the earlier band; the verdicts of all four
  checks are unchanged. The training is deterministic (a repeat run is identical), so this is
  how much a few weeks of extra data move the estimates: read season shares as ±3 points on top
  of the bands.
- **5.1 accuracy.** The pm_lags nowcast beats day-0 persistence: 26.4 vs 30.3 µg/m³ on the same
  days. The main model (40.2) is worse than persistence. It is an explanatory model without
  PM2.5 inputs and is not meant to forecast.
- **5.2 SHAP vs counterfactual.** The fire-group SHAP and the counterfactual agree day by day
  (correlation 0.97). SHAP is smaller because its reference is the average training day, which
  already has some fire. The counterfactual is the quantity reported.

Data hash `7bcc5ccbd11be060,89039eb30e641274,e26f9c48d7cbc3f7,ee1825d4219aaf59`, code `2306ea5`. MLflow run `8de6e9c6e2e94c22a6a688e39110fabc` (experiment `attribution`).
Daily values: `ml.attribution_daily`.
