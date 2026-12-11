# ADR-004: Accept the OpenAQ 2022–2024 Delhi PM2.5 gap

- **Date:** 2026-12-07 · **Status:** accepted (user decision)

**Context.** The OpenAQ PM2.5 backfill (2018-01-01..2026-11-30) finished with 0 failed windows, but OpenAQ itself holds no CPCB/caaqm PM2.5 for Delhi from 2022-10-16 to 2025-01: older sensors end in 2022 and their replacements start in 2025. A direct probe of sensor 14717 (Aya Nagar) for Nov 2023 returned 0 hours. Only the AirNow US Embassy sensor spans the gap. Ground-truth coverage per burning season: 2018–2021 full (39–61 sensors); 2022 October only; 2023–2024 one station; 2025–2026 ~50 sensors. Alternatives considered: (2) user-downloaded CPCB CCR files for 2022–24 (terms unchecked; possible later), (3) US Embassy single station as the target for all years (consistent, but one point, not city-wide).

**Decision.** Keep OpenAQ as the only ground-truth source. Use city-wide PM2.5 where available and do not fill the gap.
- Model training / LOSO folds: seasons 2018, 2019, 2020, 2021 (4 folds). October 2022 days may be used as extra training rows, not as a fold.
- 2023 and 2024 have no city-wide target; they are excluded from training and evaluation. The US Embassy series is shown only descriptively (charts), labelled as a single station.
- The 2025 locked holdout is unchanged. 2026 is an additional out-of-sample test.
- FIRMS and weather for 2022–2024 are still used (fire/weather descriptives, attribution feature context).

**Consequences.** Fewer training seasons (4 instead of 7) means wider uncertainty and higher risk of overfitting; the small Optuna search space and regularised LightGBM matter more. Recent burning patterns (2023–24 decline, later burning) are not in the training data, which the 2025/2026 tests will expose honestly. The README and model card state this limitation. If CPCB's own data becomes legitimately obtainable later, it can be added under a new ADR without redesign.
