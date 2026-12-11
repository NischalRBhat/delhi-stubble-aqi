# CAMS benchmark (PLAN 4.9)

**Status: not available for the LOSO seasons (2018–2021).** Checked on 2026-12-07.

- **Open-Meteo Air Quality API** (official docs, https://open-meteo.com/en/docs/air-quality-api).
  For Delhi, only the *CAMS Global Atmospheric Composition Forecasts* domain applies. It is 0.4°
  (~45 km), 3-hourly, variable `pm2_5`, and is available **from August 2022 onwards**. The
  European reanalysis does not cover India. Our test seasons are 2018–2021, so no CAMS forecast
  exists for them through this source.
- **CAMS global reanalysis (EAC4, Copernicus ADS).** It covers 2003 onwards, but it is a
  *reanalysis*: it assimilates satellite aerosol observations up to and after the target day. It
  is not a forecast issued at 18:00 on day T, so comparing our 1–3-day forecasts with it would not
  be fair. It would also need a new data source and an ADS account.

**Possible later comparison.** Archived CAMS global forecasts exist for the 2025 holdout and the
2026 extra test season. A same-days MAE comparison could run with the single final evaluation
(4.11). It would add a new endpoint, so it needs the user's approval and a `docs/data_sources.md`
entry (terms, attribution: "CAMS ENSEMBLE data provider" + Open-Meteo) before any call. The
comparison would also need a defined issue time: the CAMS run available by 18:00 IST on T, taking
the daily mean of T+h in IST.
