# ADR-008: Attribution uses a PM-free same-day model, trained out-of-fold on all seasons

- **Date:** 2026-12-07 · **Status:** accepted (user decision at the start of Phase 5)

**Context.** PLAN 5.1 describes the attribution nowcast (h = 0) as "same-day features plus lags".
Two PM2.5 inputs are a problem for a "no-fire" counterfactual:
- `pm_t0_partial` covers 00:00–18:00 IST of the target day itself.
- Yesterday's PM2.5 (`pm_lag*`, `pm_roll*`) already contains yesterday's smoke.
With either as an input, switching the fire features to "no burning" removes only the new fire
effect on top of an already smoky level. The share would come out too low.

The 4.11 holdout showed a fire regime shift: Oct–Nov detections in 2025–26 are about 1/6 of
the 2018–21 level. A model trained only on 2018–21 has never seen that regime.

**Decision.**
1. **Main attribution model:** fire, weather and calendar features only. No PM2.5 inputs.
   - It can use the full weather of the target day, because attribution looks back and is not
     a forecast.
   - Its accuracy is reported, but it is not expected to beat the forecasters.
2. **Lower-bound check:** the same model plus PM2.5 lags 1–7 and rolling means, with no same-day
   PM2.5. Its share is reported as a lower bound.
3. **Training:** leave-one-season-out over 2018–2021, 2025 and 2026 (2022 is training-only).
   - Each season's shares come from models that never saw that season.
   - Off-season days are weighted 0.3, as in ADR-007.
   - The 2025 holdout was already evaluated once (4.11). This uses 2025–26 for attribution
     only; no forecast metric or forecast model changes.

**Consequences.**
- PLAN 5.1's "should beat the forecast models" will likely not be met by the main model. The
  lag model is the comparison, and the report says so.
- The share includes smoke that builds up over several days and is carried by fire lag
  features. It cannot separate fire smoke from anything else that moves with fire activity
  in the data (weather seasonality is partly controlled by the weather features).
- The validity checks (5.5) decide whether the numbers are fit to publish.

**Outcome (after 5.5, same day).**
- The main model failed 2 of the 4 pre-specified checks: the east-wind placebo (23.5% on
  east-wind days) and the literature check (48% on the worst days).
- The pm_lags model passed 3 of 4. On east-wind days it gave 7.1%, against 16.0% on
  north-west days, which misses the ≤ 5% limit.
- Following the rule above, the headline numbers use **pm_lags** and are labelled as a
  conservative lower bound. The main model is reported as an unvalidated upper bound.
- The criteria were not changed. Diagnostics added after the run are labelled post hoc in
  `reports/attribution_validation.md`.
