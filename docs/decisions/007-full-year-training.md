# ADR-007: Train the forecast models on the full year (off-season days weighted 0.3)

- **Date:** 2026-12-07 · **Status:** accepted (user decision after the 4.5 ablations)

**Context.** PLAN §10.1 trains on burning-season rows (Sep 15 – Dec 15) and lists off-season rows
with a sample weight as an ablation. The hyperparameter config was frozen in 4.4 with
season-only training. In the 4.5 ablations, adding off-season days (weight 0.3; days within 10
days of the test season excluded) lowered LOSO MAE by 2.1 / 0.6 / 0.8 µg/m³ at h = 1 / 2 / 3. It
was better in 4 of 4 seasons at h = 1, 2 of 4 at h = 2 and 3 of 4 at h = 3 (`reports/ablations.md`).

**Decision.** From step 4.6 on, every LightGBM model trains on all development days with a target:
in-season days at weight 1, off-season days at weight 0.3. The hyperparameters stay as frozen in
4.4. Test days and metrics are unchanged: in-season days only. Recorded in
`models/frozen_config.json` (`training`).

**Consequences.**
- The choice was made after seeing LOSO results on the same four seasons, so LOSO numbers from
  4.6 on are slightly optimistic. Reports say so.
- The 2025 holdout was not looked at and stays the honest test (4.11).
- More training rows (about 1,500 instead of about 320). Most of the gain is at h = 1, where the
  model learns general weather-driven day-to-day changes that also happen outside the season.
