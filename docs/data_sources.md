# Data sources: licences, usage limits, attribution

Terms were checked on **2026-12-03** against the official pages linked below. Re-check them before any public release or any change in how the project is used (e.g. commercial use). This is a practical summary, not legal advice.

**Project use:** personal, non-commercial portfolio and research. No ads, no subscriptions, no paid product.

| Source | Licence | Usage limits (our pacing) | Attribution required | Redistribution of raw data |
|---|---|---|---|---|
| **NASA FIRMS** (active fires) | NASA data are open, CC0 unless marked otherwise | MAP_KEY: 5,000 transactions / 10 min. DAY_RANGE 1–5 days per request (we pace 1 request/s) | Acknowledge NASA FIRMS and cite the dataset; don't imply NASA endorsement | Allowed |
| **OpenAQ v3** (air quality) | Platform terms + **each provider's own licence** (check CPCB via `/v3/licenses`) | 60 / min and 2,000 / hour per key; repeated overuse can get the key banned (we pace 1 request / 2 s ≈ 1,800/h) | Credit both OpenAQ and the original provider (CPCB) | Only as the provider licence allows; **check before publishing raw extracts** |
| **Open-Meteo** (ERA5 weather) | CC BY 4.0 (upstream ECMWF/Copernicus data have their own licences) | Free non-commercial: < 600 / min, < 5,000 / hour, < 10,000 / day, 300,000 / month (we pace 1 request / 2 s; a full backfill is ~10 calls) | "Weather data by Open-Meteo.com" with a link, wherever the data are shown, plus a licence link and an indication of changes | Allowed with attribution |
| **Open-Meteo forecast API** (live weather, model `ecmwf_ifs`; added 2026-12-10, ADR-010) | CC BY 4.0, same free non-commercial terms as above (checked 2026-12-10 on open-meteo.com/en/terms and /en/pricing) | Same limits as above, shared per IP. A request with more than 10 variables or more than 2 weeks per location counts as several calls. We send one request per daily refresh (12 points, 10 variables, ≤ 2 weeks, so about 12 calls a day). Never cached | As above, plus: live inputs come from archived IFS forecast runs, not ERA5 | Allowed with attribution |
| **Natural Earth** (state outlines) | Public domain | One-time download | Courtesy credit | Allowed |

## Rules that follow from these terms
1. Use only the official APIs with our own registered keys. No scraping, no shared or borrowed keys, and no ways around limits (such as multiple keys or parallel clients).
2. Stay under the limits above (the pacing in `HttpClient`). On repeated failures the CLI's circuit breaker stops the run instead of retrying.
3. No never-ending polling. Backfills are finite; the live refresh (Phase 7) runs at most once a day.
4. Cache raw responses (`data/cache/`) so data is never downloaded twice.
5. Raw data stay local (`data/` and the database are gitignored). Before publishing any **raw or row-level extract** (e.g. `sample_data/`), check each licence. OpenAQ/CPCB rows need their licence confirmed first. Derived results (charts, aggregates, model outputs) may be published with attribution.
6. Don't build a hosted service that substantially duplicates OpenAQ's API. Our API serves only our own derived forecasts and attribution.
7. Keys are personal credentials: they stay in `.env`, are never committed or shared, and are never put in logs (redacted).
8. Commercial use would change the terms (Open-Meteo requires a paid plan; OpenAQ and the providers may differ). Re-check before any such change.

## OpenAQ licence check (2026-12-11)
- Read the licence docs (https://docs.openaq.org/resources/licenses) and called `GET /v3/locations` (Delhi radius) and `GET /v3/licenses/{id}` once each, read-only.
- Licences are attached per location (`licenses` array with attribution and a date range). The docs say nothing about locations with no licence listed. OpenAQ's terms put compliance with each provider's terms on the user and grant no blanket redistribution right.
- Result for the 99 locations in `raw.stations`: **every CPCB and `caaqm` location (the reference monitors we use) has no licence listed.** Only some AirGradient low-cost sensors (CC BY 4.0, id 41) and the US Embassy monitor (US Public Domain, id 33) carry one; neither is in our reference set.
- Decision (ADR-013): **no station-level PM2.5 is published.** The public app shows only the city-wide daily median and model outputs (derived aggregates, published with attribution). Revisit only if CPCB's own terms for this data are confirmed.

## Citation / attribution text (for the README, dashboard and blog)
- NASA FIRMS: "We acknowledge the use of data from NASA's Fire Information for Resource Management System (FIRMS) (https://www.earthdata.nasa.gov/data/tools/firms), part of NASA's Earth Science Data and Information System (ESDIS)." Also cite the VIIRS/MODIS active-fire products used.
- OpenAQ: "Air-quality data from OpenAQ (https://openaq.org), originally provided by the Central Pollution Control Board (CPCB), India."
- Open-Meteo: "Weather data by [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0), based on ECMWF ERA5 reanalysis and, for the most recent days, ECMWF IFS forecasts." Citation: Zippenfenig, P. (2023). *Open-Meteo.com Weather API*. Zenodo. doi:10.5281/ZENODO.7970649
- Natural Earth: "Made with Natural Earth."

## Official pages
- FIRMS API: https://firms.modaps.eosdis.nasa.gov/api/area/ · NASA data policy: https://www.earthdata.nasa.gov/engage/open-data-services-software-policies
- OpenAQ rate limits: https://docs.openaq.org/using-the-api/rate-limits · terms: https://docs.openaq.org/about/terms · licences: https://docs.openaq.org/resources/licenses
- Open-Meteo forecast API docs: https://open-meteo.com/en/docs (`/v1/forecast`, `past_days` 0–92) · terms: https://open-meteo.com/en/terms · licence: https://open-meteo.com/en/licence
