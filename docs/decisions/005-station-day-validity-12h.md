# ADR-005: A station-day is valid with ≥ 12 QC-passed hours

- **Date:** 2026-12-07 · **Status:** accepted (user decision; changes PLAN §5)

**Context.** PLAN §5 required ≥ 18 hourly values for a valid station-day and ≥ 10 valid sites for a valid city-day. OpenAQ's CPCB data for 2020 is sparse (about 11 QC-passed hours per station-day), so under the 18 h rule only 21 of the 92 days in the 2020 burning season (Sep 15 – Dec 15) were usable. A sensitivity run on 2018–2022 (no writes) gave valid season days:

| min hours / min sites | 2018 | 2019 | 2020 | 2021 | 2022 |
|---|---|---|---|---|---|
| 18 / 10 (original) | 58 | 77 | 21 | 75 | 31 |
| 16 / 10 | 59 | 77 | 41 | 75 | 31 |
| **12 / 10 (chosen)** | 63 | 78 | 70 | 76 | 31 |

**Decision.** `MIN_HOURS = 12` (`src/aqi/clean/daily.py`). The city-day rule stays at ≥ 10 sites. The test season 2025 was not inspected for this choice.

**Consequences.** 2020 becomes a usable training season (70 days), giving 4 workable LOSO folds. A 12-hour mean can over-represent part of the day if the missing hours cluster (e.g. night). That bias is partly averaged out by the median over ≥ 10 sites. It is listed as a limitation, and Phase 2 EDA should check the daily cycle of missing hours. The SQL comment on `clean.station_daily.is_valid` (migration 005) still says 18, because applied migrations are never edited.
