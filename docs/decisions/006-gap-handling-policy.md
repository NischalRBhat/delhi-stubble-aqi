# ADR-006: Gap-handling policy (targets and features)

- **Date:** 2026-12-07 · **Status:** accepted (the policy recommended in PLAN 2.4)

**Decision.**
1. **Target:** never imputed. A city-day that is not valid (< 10 valid sites, or no data) has no target and is dropped from training and evaluation for every horizon that would use it as a label.
2. **Features:** forward-fill at most 1 day, with an `*_ffilled` flag column. Longer gaps stay NaN (LightGBM handles missing values; Ridge baselines use median imputation, fitted inside each fold only).
3. **Fire counts:** a day with no detections is a real zero only if the satellite was observing. A family-day with 0 detections in Oct–Nov while another VIIRS family detects ≥ 50 fires in the study area is treated as a probable outage (missing, not zero). VIIRS NOAA-20 is the most complete family and is the default for fire features. Whether to also use MODIS is still open (PLAN §15).
4. **Weather:** ERA5 via Open-Meteo is complete except `boundary_layer_height`, which is null for all grid points from 2024-01-01 to 2024-06-30 (re-probed 2026-12-07: still null upstream). It is outside every training and test season and is left as NaN.

**Affected days (burning season Sep 15 – Dec 15, training seasons).**

| Season | Days | Target valid | No AQ row | < 10 sites |
|---|---|---|---|---|
| 2018 | 92 | 63 | 5 | 24 |
| 2019 | 92 | 78 | 3 | 11 |
| 2020 | 92 | 70 | 4 | 18 |
| 2021 | 92 | 76 | 5 | 11 |
| 2022 | 92 | 31 | 3 | 58 (no CPCB data after Oct 16; ADR-004) |

Fire family-days with 0 detections in Oct–Nov 2018–2026: NOAA-20 3, MODIS 27, SNPP 36 (29 of them from 2026-10-13 on, a probable outage), NOAA-21 n/a before 2023.

**Consequences.** About 318 labelled season days for training (2018–2022). Outage-aware fire features are built in Phase 3, and the rule above has to be implemented and tested there.
