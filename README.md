# Delhi's autumn smog: how much comes from crop fires, and can we forecast it?

[![ci](https://github.com/NischalRBhat/delhi-stubble-aqi/actions/workflows/ci.yml/badge.svg)](https://github.com/NischalRBhat/delhi-stubble-aqi/actions/workflows/ci.yml)
· **Website:** [nischalrbhat.github.io/delhi-stubble-aqi](https://nischalrbhat.github.io/delhi-stubble-aqi/) · Code: MIT

Every October and November, Delhi's air turns hazardous. In the same weeks, farmers in Punjab
and Haryana burn rice stubble to clear their fields. This project uses open satellite, sensor
and weather data to answer two questions:

1. **How much of Delhi's fine-particle pollution (PM2.5) is associated with those fires?**
2. **Can bad-air days be forecast 1–3 days ahead?**

![The website's story page: fire share of Delhi's PM2.5 through the 2021 season](reports/figures/web_index.png)

| Season replay | Explain a day | Forecast lab |
|---|---|---|
| ![Animated map of fires and wind](reports/figures/web_replay.png) | ![Drivers of one day's PM2.5](reports/figures/web_day.png) | ![Forecast accuracy against baselines](reports/figures/web_forecasts.png) |

> A personal research project, **not an official air-quality advisory**. The fire shares are
> statistical estimates from a model, not a chemical measurement of where the particles came
> from. Burning is driven by narrow sowing windows and farm economics; this project does not
> blame farmers, states or agencies.

## Key findings

**1. In high-fire years, about a fifth of Delhi's autumn PM2.5 is associated with the fires.**

| Season | 2018 | 2019 | 2020 | 2021 | 2025 | 2026 |
|---|---|---|---|---|---|---|
| Share from fires | **19%** | 10% | **23%** | **21%** | 8% | 18% |
| 90% range | 17–25 | 8–13 | 14–24 | 14–26 | 5–14 | 12–20 |

- These are **cautious, lower-bound** estimates; read them as ±3 points on top of the ranges.
- On the worst days the share rises to about 20–27%, roughly 39–47 µg/m³ of PM2.5.
- The method passed 3 of 4 checks that were written down before the results were seen
  ([details](#how-the-fire-share-is-estimated)).

![Fire share by season](reports/figures/attribution_seasons.png)

**2. Forecasting is harder than the first tests suggested.**

- On 2018–2021, the model's errors were **13–29% smaller** than simply assuming "tomorrow will
  be like today".
- On 2025, a season kept locked away until the end and tested once, the improvement shrank to
  **2–15%**. In 2026 there was no improvement one day ahead.
- The likely reason: satellites saw about **80% fewer fires** in 2025–26, yet Delhi's PM2.5
  stayed high. The link the model had learned ("more fires upwind, worse air") weakened.

## Where to look

| If you want… | Open |
|---|---|
| The interactive website | [nischalrbhat.github.io/delhi-stubble-aqi](https://nischalrbhat.github.io/delhi-stubble-aqi/), or locally: `run.bat` → **1** |
| A plain-language write-up | [docs/writeup/blog_post.md](docs/writeup/blog_post.md) |
| Forecast accuracy, all numbers | [reports/results.md](reports/results.md) |
| Fire share by season and method | [reports/attribution.md](reports/attribution.md) |
| The four checks and their results | [reports/attribution_validation.md](reports/attribution_validation.md) |
| Where forecasts go wrong | [reports/error_analysis.md](reports/error_analysis.md) |
| Model summary, limits, monitoring | [docs/model_card.md](docs/model_card.md) |
| Why each design choice was made | [docs/decisions/](docs/decisions/) |
| Full plan and progress log | [docs/PLAN.md](docs/PLAN.md) |

## Terms used here

- **PM2.5:** particles smaller than 2.5 micrometres, measured in µg/m³. On India's scale, a
  daily mean over 120 is "Very Poor" and over 250 is "Severe".
- **MAE (mean absolute error):** the average forecast miss in µg/m³. Lower is better.
- **Persistence:** the simplest forecast, "tomorrow equals today". Any useful model must beat it.
- **Climatology:** the typical value for that date in past years.
- **Holdout:** a season hidden from all model building and tested only once at the end. Here,
  2025.
- **Leave-one-season-out:** train on three autumns, test on the fourth, and repeat. Days next to
  each other are similar, so random splits would give over-optimistic scores.

## The data

| Source | What it provides | Size |
|---|---|---|
| NASA FIRMS | Satellite fire detections and fire intensity (FRP) over Punjab, Haryana and western UP. Models use the VIIRS NOAA-20 satellite ([ADR-012](docs/decisions/012-open-decisions-and-event-correction.md)) | 2.2 M detections |
| OpenAQ v3 (data from CPCB) | Hourly PM2.5 at Delhi stations, reduced to a daily median over stations that pass quality checks | 1.9 M hourly values |
| Open-Meteo (ECMWF ERA5; IFS for the latest days) | Hourly wind, mixing height, humidity, temperature and rain at 12 points from Delhi to the farm districts | 0.9 M hourly rows |
| Natural Earth | State outlines | — |

**Known gap:** there is no city-wide Delhi PM2.5 from mid-October 2022 to January 2025
([ADR-004](docs/decisions/004-accept-openaq-2022-2024-gap.md)). The gap is left empty, never
filled in, so models train on 2018–2021.

## How it works

```mermaid
flowchart LR
  A[FIRMS · OpenAQ · Open-Meteo] -->|paced, cached ingest| B[(PostgreSQL<br/>raw → clean → features → ml)]
  B --> C[Forecast model<br/>1–3 days ahead]
  B --> D[Fire-share model<br/>'what if no burning?']
  C --> E[API]
  D --> E
  E --> F[Dashboard]
  B -->|derived outputs only| G[Static snapshot]
  G --> H[Public dashboard]
  I[Daily refresh] --> B
```

1. **Collect.** Official APIs only, called one at a time within their rate limits. Responses are
   cached, and rerunning a day never creates duplicates.
2. **Clean and check.** Every quality rule is in code, has a test, and its counts are logged.
3. **Build features.** Fire counts and intensity by distance and state; an "upwind fire load"
   that weights fires by whether the wind blows from them towards Delhi; weather and mixing
   height; recent PM2.5. Everything uses only data available by **18:00 IST**, the daily issue
   time, and a test enforces this ([docs/features.md](docs/features.md)).
4. **Forecast.** One LightGBM model per horizon (1, 2, 3 days), with 80% prediction ranges and a
   "Severe day" alert (PM2.5 > 250).
5. **Estimate the fire share.** See the next section.
6. **Refresh daily.** One command runs every step and updates the dashboard data
   ([ADR-010](docs/decisions/010-live-weather-and-refresh.md)).

### How the fire share is estimated

A model estimates each day's PM2.5 from weather, calendar effects (including Diwali), fire
features and yesterday's PM2.5. It is then run again with the fire features set to their
early-September "no burning" level. The difference between the two runs is the share
**attributable to fires under the model's assumptions**
([ADR-008](docs/decisions/008-attribution-model.md)).

Because the model also sees yesterday's PM2.5, smoke that arrived earlier is partly credited
to "yesterday" rather than the fires. That makes the estimate a **lower bound**.

Four checks were fixed before the results:

| Check | Expected | Result |
|---|---|---|
| Shuffle the fire data across days | Share collapses to ≤ 5% | 1.1% vs 16.1%: **pass** |
| More upwind fire → larger share | Rank correlation ≥ 0.3 | 0.73: **pass** |
| Worst-10-day share vs published studies | Within 10–40% | 21.9%: **pass** |
| Days with east winds (from away from the farms) | Share ≤ 5% | 7.3% (vs 17.1% on north-west days): **fail** |

A version without yesterday's PM2.5 gives 26–50%, but it failed two of these checks: it
credits the fires with pollution that builds up anyway as nights get colder. It is shown only
as an unchecked upper bound. Rerunning with a few more weeks of data moved the shares by up to
3 points ([ADR-012](docs/decisions/012-open-decisions-and-event-correction.md)).

### Forecast accuracy in detail

Mean absolute error in µg/m³ (lower is better; best in bold for the 2025 holdout).

| Test | Model | 1 day | 2 days | 3 days |
|---|---|---|---|---|
| 2018–21, leave-one-season-out | LightGBM | 35.1 | 38.8 | 40.7 |
| | Persistence | 40.1 | 53.6 | 57.5 |
| **2025, locked holdout** | LightGBM | **32.6** | **38.2** | 40.9 |
| | Persistence | 33.3 | 44.1 | 48.1 |
| | Climatology | 39.0 | 39.1 | **39.7** |
| 2026, extra test | LightGBM | 23.2 | 35.1 | 40.0 |
| | Persistence | 23.3 | 31.2 | 36.3 |
| | Climatology | 31.1 | 31.4 | 31.7 |

- The 80% prediction ranges contained the actual value on 84 / 79 / 76% of 2025 days.
- One day ahead, the Severe-day alert caught 62% of Severe days, and 53% of its alerts were
  correct.
- The goal set in advance, at least 15% better than persistence one day ahead, was **not met**.

## Limitations

- The fire share is a statistical association, not a chemical source apportionment.
- Smoke transport is approximated from winds, without trajectories, vertical mixing or
  chemistry.
- Satellites miss small, cloudy and late-afternoon fires. The data cannot tell whether burning
  really fell in 2025–26 or became harder for the early-afternoon satellite pass to see.
- With no PM2.5 data for 2022–24, the models never saw the change to fewer detected fires.
- Live forecasts use forecast weather (ECMWF IFS) without bias correction.
- More in [docs/model_card.md](docs/model_card.md), including monitoring and the retraining
  policy.

## How to run

### Quick start (Windows)

1. Install [uv](https://docs.astral.sh/uv/) once.
2. Download or clone this repository.
3. Double-click **`run.bat`**. The first time, it installs the Python packages (a few minutes).
4. Choose **1** for the website (needs [Node.js](https://nodejs.org) 18+; opens at
   http://127.0.0.1:3000) or **2** for the classic dashboard (no Node; http://127.0.0.1:8501).

The menu:

| # | Option | What it does | Needs |
|---|---|---|---|
| 1 | `site` | The website: story, season replay, day explainer, forecast lab, what-if | Node.js |
| 2 | `snapshot` | Classic dashboard from the bundled data | Nothing extra |
| 3 | `full` | API + dashboard on your own database | PostgreSQL and a `.env` file |
| 4 | `refresh` | Today's data update and forecast (after 18:30 IST, about 10 min) | PostgreSQL and a `.env` file |
| 5 | `schedule` | Turn the automatic daily refresh on, check it, or turn it off | PostgreSQL and a `.env` file |
| 6 | `health` | Model and data health report | PostgreSQL |
| 7 | `publish` | Check the website and dashboard before pushing to GitHub | Node.js for the website part |
| 8 | `test` | Code checks and tests | — |
| 9 | `setup` | Install or update the Python packages | — |

Servers run in their own windows; close a window to stop it. You can also pass the option
directly, for example `run.bat site`.

### Keeping it up to date

- **Automatic daily refresh.** Menu option 5 (or
  `scripts\schedule_refresh.ps1 -Register`) adds a Windows Task Scheduler entry that runs the
  refresh every day at 18:45, while you are logged in. It never runs more than once a day.
  Output goes to `logs\scheduled_refresh.log`; `run.bat schedule` shows the last and next run.
- **Public website.** Each refresh also updates `sample_data/snapshot`. Run `run.bat publish`
  to check every page still works, then commit and push those files. GitHub Actions rebuilds
  the website and publishes it with GitHub Pages.

### Command line

**Website** (no database or keys; about 1 MB of derived data in [sample_data/](sample_data/)):

```powershell
uv sync ; npm ci --prefix web
uv run python scripts/export_web_data.py          # snapshot -> web/src/data
$env:OBSERVABLE_TELEMETRY_DISABLE = "true"
npm run dev --prefix web                           # http://127.0.0.1:3000
npm run build --prefix web ; uv run python scripts/check_web.py   # build + render checks
```

**Classic dashboard, snapshot mode:**

```powershell
uv sync
$env:AQI_DATA_DIR = "sample_data/snapshot"; uv run streamlit run app/dashboard.py
# or with Docker:
docker compose up          # http://127.0.0.1:8501
```

<details>
<summary><b>Full mode</b> (your own FIRMS and OpenAQ keys, local PostgreSQL)</summary>

See [.env.example](.env.example) for the settings.

```powershell
uv sync
Copy-Item .env.example .env                        # fill in your values
uv run python scripts/create_db.py ; uv run python scripts/migrate.py
uv run python -m aqi.ingest firms --start 2025-10-01 --end 2025-10-05   # small window first
# ... backfill, then: python -m aqi.clean all, python -m aqi.features, training (docs/PLAN.md)
uv run python scripts/daily_refresh.py             # once a day after 18:30 IST
uv run python scripts/daily_refresh.py --history   # recent refresh runs
uv run uvicorn aqi.api.main:app --port 8000        # API docs at http://127.0.0.1:8000/docs
uv run streamlit run app/dashboard.py              # dashboard via the API
uv run pytest ; uv run ruff check .
```

</details>

<details>
<summary><b>Hosting the website</b> (GitHub Pages, free)</summary>

1. One time: in the repository, **Settings → Pages → Source: GitHub Actions**.
2. Every push to `main` that changes `web/`, `sample_data/snapshot/` or the export script runs
   [.github/workflows/pages.yml](.github/workflows/pages.yml): export the snapshot, build with
   Observable Framework, publish. It can also be started by hand from the Actions tab.
3. The site is fully static. Visitors' browsers load nothing from other servers: no map tiles,
   web fonts or analytics ([ADR-013](docs/decisions/013-dashboard-v2-static-web-app.md)).

The classic Streamlit dashboard can still be hosted on Streamlit Community Cloud with
`app/public.py` and `app/requirements.txt` (ADR-011).

</details>

<details>
<summary><b>Project structure</b></summary>

```
src/aqi/      ingest/ clean/ features/ models/ api/   snapshot.py  static.py
web/          the website (Observable Framework): src/*.md pages, src/components/
app/          dashboard.py (Streamlit)  public.py (static entry point)
scripts/      daily_refresh.py  schedule_refresh.ps1  export_web_data.py  migrate.py  check_*.py
sql/          NNN_*.sql migrations
tests/        pytest (database tests skip automatically without a database)
docs/         PLAN.md  model_card.md  data_dictionary.md  features.md  decisions/  writeup/
reports/      results, attribution, error analysis, figures
sample_data/  static snapshot of derived outputs
```

**Tech:** Python 3.12 (uv), PostgreSQL, SQLAlchemy, LightGBM, SHAP, MLflow, FastAPI,
Streamlit, Plotly, Observable Framework and Plot, D3, Playwright, pytest, ruff, GitHub Actions
and Pages, Docker.

</details>

## Credits and licences

- Code: [MIT](LICENSE). Data stay under their sources' terms
  ([docs/data_sources.md](docs/data_sources.md)). Only derived outputs are published.
- We acknowledge the use of data from NASA's Fire Information for Resource Management System
  (FIRMS) (https://www.earthdata.nasa.gov/data/tools/firms), part of NASA's Earth Science Data
  and Information System (ESDIS). Products: VIIRS NOAA-20 375 m active fires (SP and NRT).
- Air-quality data from OpenAQ (https://openaq.org), originally provided by the Central
  Pollution Control Board (CPCB), India.
- Weather data by [Open-Meteo.com](https://open-meteo.com/)
  ([CC BY 4.0](https://open-meteo.com/en/licence)), based on ECMWF ERA5 reanalysis and, for the
  most recent days, ECMWF IFS forecasts. Zippenfenig, P. (2023). *Open-Meteo.com Weather API*.
  Zenodo. doi:10.5281/ZENODO.7970649
- Made with Natural Earth.
- None of these providers endorses this project.
