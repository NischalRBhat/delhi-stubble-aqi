# ADR-012: Remaining open decisions (PLAN §15); correction of the event calendar

- **Date:** 2026-12-10 · **Status:** accepted (the user asked to close the pending steps)

## 1. Open decisions of PLAN §15

The work already answered these four in practice. This ADR records the answers.

| Question | Decision | Why |
|---|---|---|
| BLH source: Open-Meteo or CDS? | **Open-Meteo** (ERA5 `boundary_layer_height`) | Same source and grid as every other weather variable. No second account or licence (CDS). The only gap, 2024-01-01 to 06-30, is outside every training and test season (ADR-006). |
| MODIS, or VIIRS only? | **VIIRS NOAA-20 for all features.** MODIS and the other VIIRS satellites stay in `raw.fire_points` for outage detection and context | NOAA-20 is the most complete family over 2018–2026. MODIS (1 km) misses many small fires and would mix two detection sensitivities in one feature (ADR-006). |
| PM10 as a secondary target? | **Dropped** | The 124 PM10 sensors were catalogued in `raw.sensors`, but their hourly data were never backfilled (`clean.delhi_daily.pm10` is empty). The QC rule PM2.5 ≤ PM10 is tested but not applicable. Adding PM10 would double the OpenAQ calls for a target the research questions do not need. |
| Cropland mask to filter non-agricultural fires? | **Not used** | Fire features count detections in fixed rings and by state over Punjab/Haryana in Oct–Nov, where agricultural burning dominates. Industrial hot spots are persistent and mostly enter the early-September "no burning" baseline, so the counterfactual already nets them out. The mask stays on the list of future work (ESA WorldCover). |

## 2. Event calendar verified; two corrections

`data_ref/events.csv` was checked against sources on 2026-12-10; each row now carries its
`source_url`, and every row is `verified = true`.
- Diwali (Lakshmi Puja, New Delhi) dates: Drik Panchang and press, 2018–2026.
- The 2019 odd-even scheme: 4–15 November 2019.
- The 2020 national lockdown: ordered 24 March and in force from 25 March; phases 1–4 ran to
  31 May (PIB).

Two corrections:
1. **Diwali 2026 (8 November) was missing.** `cal_diwali_window` (issue day within
   D−1…D+2) was 0 instead of 1 on 7–10 November 2026. Both the forecast models and the
   attribution nowcast use this feature.
2. **Diwali 2024** changed from 31 October to **1 November**, the New Delhi date in Drik
   Panchang (many places observed 31 October). 2024 has no target data (ADR-004), so no scored
   row changes.

**What was rerun.**
- The features around both dates.
- The 2026 forecasts of the registered models. The models themselves are unchanged: they
  were trained on data before 2025.
- The attribution (all seasons out of fold, because 2026 rows are training data for the other
  folds), its validity checks, and the what-if model.

The 2025 holdout is not affected: its Diwali date was right, and nothing was re-tuned.

**Effect on the 2026 extra test** (MAE in µg/m³, same scoring rows as PLAN 4.11; 80%
coverage):

| | h = 1 | h = 2 | h = 3 |
|---|---|---|---|
| Before | 23.3 (80%) | 35.3 (68%) | 40.0 (66%) |
| After | 23.2 (80%) | 35.1 (69%) | 40.0 (66%) |

**Effect on the attribution:** see the table below, filled in from the rerun.

Shares of season-mean PM2.5, `pm_lags` (conservative, headline) with 90% bands, first run →
rerun. The rerun also includes the data that arrived after the first run (2026 scored days
71 → 75, re-ingested recent days):

| | 2018 | 2019 | 2020 | 2021 | 2025 | 2026 |
|---|---|---|---|---|---|---|
| first run | 16% (16–23) | 9% (9–14) | 20% (16–24) | 18% (14–26) | 9% (5–14) | 18% (13–21) |
| rerun | 19% (17–25) | 10% (8–13) | 23% (14–24) | 21% (14–26) | 8% (5–14) | 18% (12–20) |

- `main` (unvalidated upper bound): 22–49% → 26–50%.
- All four validity-check verdicts are unchanged (pm_lags 3/4, main 2/4).
- The 2018–2021 feature rows did not change. Their out-of-fold shares moved only because the
  2025–26 rows are training data for those folds.
- A repeat run on the same data was identical apart from the MLflow run id. So the training is
  deterministic, and the movement measures how sensitive the estimates are to a few weeks of
  extra training data.
- Consequence for reporting: the headline uses the rerun, and season shares are read as
  ±3 points on top of the bands (README, model card, `reports/results.md`).

**Prevention.** `tests/test_ref_events.py` fails when any year up to the current season has
no Diwali row, when a row has no source, or when the database and the CSV disagree.
