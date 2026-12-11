# ADR-002: Store UTC, aggregate by IST day

- **Date:** 2026-12-02 · **Status:** accepted

**Context.** FIRMS, OpenAQ and ERA5 all deliver UTC timestamps. Delhi's AQI is reported per local (IST, UTC+5:30) day. Mixing the two causes silent off-by-one-day errors.

**Decision.** `raw.*` tables store `*_ts_utc` (timestamptz). Conversion to IST happens once, when building `clean.*` daily tables, whose date column is always named `date_ist`. The forecast issue time is 18:00 IST.

**Consequences.** One conversion point, which is easy to test (a unit test on the 18:30 UTC day boundary is required in Phase 2). Analysts must use `date_ist` and never `date(ts_utc)` for daily work.
