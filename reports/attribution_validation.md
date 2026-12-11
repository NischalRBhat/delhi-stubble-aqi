# Attribution validity checks (PLAN 5.5)

Both nowcast variants (ADR-008), out-of-fold, in-season days with fire data. The criteria
were written down before the first run (`attribution_checks.CRITERIA`) and not changed.
The first run checked only the main model; the same checks were then also run on
pm_lags.

| check | criterion | main: result | main | pm_lags: result | pm_lags |
|---|---|---|---|---|---|
| East-wind placebo | Placebo 1: mean daily share on east/south-east path-wind days (wind from 67.5–157.5°) is ≤ 5% and at most half the mean on north-west days (270–360°). | E/SE 23.8% vs NW 36.7% | **fail** | E/SE 7.3% vs NW 17.1% | **fail** |
| Shuffled-fire placebo | Placebo 2: with the fire features shuffled across training days (whole block, 3 repeats), the pooled season share is ≤ 5% and at most 1/4 of the real one. | 2.0% vs real 39.8% | **pass** | 1.1% vs real 16.1% | **pass** |
| Dose-response | Dose-response: Spearman ρ between same-day upwind fire load (`fire_tw24`) and the daily share is ≥ 0.3, and the top-quintile mean share exceeds the bottom-quintile mean. | ρ = 0.68 | **pass** | ρ = 0.73 | **pass** |
| Literature | Literature: the mean share on the 10 worst days of each season, averaged over 2018–2021, lies in 10–40% (PLAN §3 Q1, 'roughly 10–40% on peak days'). | 50.7% | **fail** | 21.9% | **pass** |

## main

East-wind placebo, daily share by path-wind sector (%):

| sector | mean | median | days |
|---|---|---|---|
| E/SE | 23.8 | 22.1 | 101 |
| NW | 36.7 | 37.0 | 312 |
| other | 27.0 | 26.6 | 40 |

Dose-response, daily share by quintile of `fire_tw24`:

| quintile | load_median | share_mean_% | n |
|---|---|---|---|
| 1 | 0.0 | 16.4 | 91 |
| 2 | 8.9 | 27.7 | 90 |
| 3 | 82.9 | 31.0 | 91 |
| 4 | 438.1 | 38.2 | 90 |
| 5 | 3558.6 | 51.6 | 91 |

Shuffled repeats (pooled share, %): 3.4, 1.4, 1.2.

Post-hoc diagnostics (added after the first run; no pass/fail). Mean daily share (%)
when only one group of fire features is set to its no-fire value. Groups overlap in
what they explain, so they need not add up to the total. The last column uses the
43 days whose path wind was east/south-east on T, T−1
and T−2.

| features set to no-fire | all days | NW days | E/SE days | E/SE 3 days running |
|---|---|---|---|---|
| all fire | 33.0 | 36.7 | 23.8 | 13.5 |
| same-day fire | 14.5 | 16.7 | 9.4 | 5.2 |
| previous days (lags, 3-day sum) | 19.1 | 21.2 | 13.8 | 6.9 |
| season-to-date count | 4.7 | 4.9 | 4.0 | 2.5 |

Sensitivity of the no-fire baseline: pooled share 39.8% with fire features at early-September levels, 42.7% with zero detections.

## pm_lags

East-wind placebo, daily share by path-wind sector (%):

| sector | mean | median | days |
|---|---|---|---|
| E/SE | 7.3 | 4.8 | 101 |
| NW | 17.1 | 17.1 | 312 |
| other | 9.7 | 7.8 | 40 |

Dose-response, daily share by quintile of `fire_tw24`:

| quintile | load_median | share_mean_% | n |
|---|---|---|---|
| 1 | 0.0 | 4.6 | 91 |
| 2 | 8.9 | 9.7 | 90 |
| 3 | 82.9 | 15.1 | 91 |
| 4 | 438.1 | 17.8 | 90 |
| 5 | 3558.6 | 24.1 | 91 |

Shuffled repeats (pooled share, %): 1.8, 0.5, 1.1.

Post-hoc diagnostics (added after the first run; no pass/fail). Mean daily share (%)
when only one group of fire features is set to its no-fire value. Groups overlap in
what they explain, so they need not add up to the total. The last column uses the
43 days whose path wind was east/south-east on T, T−1
and T−2.

| features set to no-fire | all days | NW days | E/SE days | E/SE 3 days running |
|---|---|---|---|---|
| all fire | 14.2 | 17.1 | 7.3 | 4.5 |
| same-day fire | 9.1 | 11.1 | 4.1 | 2.2 |
| previous days (lags, 3-day sum) | 5.1 | 6.0 | 3.0 | 1.9 |
| season-to-date count | 1.6 | 1.7 | 1.4 | 1.3 |

Sensitivity of the no-fire baseline: pooled share 16.1% with fire features at early-September levels, 19.1% with zero detections.

## Comparison with published and official figures

Ours (point estimates, %):

| season | main season % | main worst-10 % | pm_lags season % | pm_lags worst-10 % |
|---|---|---|---|---|
| 2018 | 44.6 | 55.1 | 18.8 | 23.2 |
| 2019 | 26.2 | 30.3 | 10.1 | 12.7 |
| 2020 | 50.2 | 60.7 | 22.6 | 26.3 |
| 2021 | 46.8 | 56.8 | 20.9 | 25.4 |
| 2025 | 30.0 | 34.0 | 7.9 | 8.3 |
| 2026 | 38.0 | 47.9 | 17.7 | 16.9 |

Published / official (details and links in `docs/references.md`):

| source | period | figure | verified |
|---|---|---|---|
| SAFAR daily estimate (PTI via Telangana Today, 5 Nov 2020) | single peak days | 44% (1 Nov 2019); 42% (5 Nov 2020) | yes |
| CPCB RTI reply (Tribune, 30 Dec 2025) | season averages | 13% (2020), 13% (2021), 9% (2022), 11% (2023), 10.6% (2024), 3.5% (2025) | yes (method not stated) |
| Heliyon 2023 (PMC10275965), model study | Oct–Nov 2021, max daily mean | about 30–35% | no (page blocked; search summary only) |
| npj Clim. Atmos. Sci. 2025, sensors + CTM | Oct–Nov, Punjab only | about 14% (Delhi-NCR) | no (page blocked; search summary only) |

Different methods measure different things: SAFAR and the decision-support system use
emission inventories and chemical-transport models; ours is a statistical association.

## Takeaways

- **pm_lags passes 3 of the 4 checks.**
  - East-wind placebo: 7.3% on east/south-east days against 17.1% on north-west days. That
    meets the "at most half" condition but misses the ≤ 5% limit, so the verdict is fail.
  - On 43 days with east/south-east path wind three days running it falls to 4.5%, close to
    the expected 0.
  - The residual comes mostly from same-day raw fire counts, which do not depend on wind
    direction.
- **The main model over-attributes.**
  - After three east-wind days it still gives 13.5%.
  - Its worst-10-day share for 2018–2021 is 51%, against the 10–40% range.
  - Most of its share comes from the previous days' fire features (lags and the 3-day sum).
    Those also track the seasonal build-up of pollution as nights get colder and mixing
    weakens, and the weather features do not fully separate the two.
  - Because pm_lags includes yesterday's PM2.5, it does not have this confound, but it is a
    lower bound by construction.
- **Both models pass the shuffled-fire placebo** (1–2% when fire is shuffled) **and the
  dose-response check** (ρ = 0.68–0.73). So the fire signal is real, not an artefact of model
  capacity.
- **Comparison with the literature (pm_lags):**
  - Season shares of 23% (2020) and 21% (2021) are above the CPCB-reported averages of 13%
    for both years.
  - 2025: 8% (5–14%) against the reported 3.5%.
  - Worst-10-day means of 13–26% are below SAFAR's single-day peaks (42–44%). That is expected:
    a 10-day mean is lower than a single-day maximum, and ours is a lower bound.
- **Rerun 2026-12-10 (ADR-012).** After the Diwali 2026 correction and the newer data, every
  verdict is the same as in the first run; the numbers moved by up to 3 points.
- **Conclusion.** The checks support the conservative pm_lags numbers. The true association is
  probably somewhere between pm_lags and main, but only the lower one is validated. Public text
  uses pm_lags and states the main-model range as an unvalidated upper bound.

Data hash `7bcc5ccbd11be060,89039eb30e641274,e26f9c48d7cbc3f7,ee1825d4219aaf59`, code `2306ea5`. MLflow run `8de6e9c6e2e94c22a6a688e39110fabc` (experiment `attribution`).
