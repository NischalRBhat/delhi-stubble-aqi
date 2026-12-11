# How much of Delhi's autumn smog comes from crop fires? An honest look with open data

_A personal, non-commercial research project. Not an official air-quality advisory._

Every October and November, Delhi's air turns hazardous. Daily PM2.5 regularly passes 120 µg/m³
("Very Poor" on India's scale) and sometimes 250 µg/m³ ("Severe"). In the same weeks, farmers in
Punjab and Haryana clear rice stubble by burning it before sowing wheat. The timing makes it
tempting to say the fires cause the smog. But autumn also brings cold, still nights, a shallow
mixing layer and north-westerly winds, and these trap the city's own pollution as well.

I wanted to put numbers on two questions using only open data:

1. **Attribution:** how much of Delhi's season PM2.5 is associated with the fires?
2. **Forecasting:** can bad-air days be predicted 1–3 days ahead well enough to be useful?

Short answers: about a fifth in high-fire years, under a deliberately conservative model; and
forecasting turned out much harder than cross-validation suggested.

## The data

Three open sources, all accessed through their official APIs with my own keys and within their
rate limits:

- **NASA FIRMS:** satellite active-fire detections (VIIRS) over Punjab, Haryana and western Uttar
  Pradesh, with fire radiative power (FRP) as a rough measure of intensity. About 2.2 million
  detections.
- **OpenAQ:** hourly PM2.5 from Delhi's monitoring stations, originally published by CPCB. I
  reduced it to one daily value per day: the median over stations that passed quality checks.
  About 1.9 million hourly values.
- **Open-Meteo:** hourly ERA5 reanalysis weather (wind at two heights, boundary-layer height,
  humidity, temperature, rain) at 12 points between Delhi and the farm districts.

All of it goes into a PostgreSQL database in layers (`raw → clean → features → ml`). Ingestion
is idempotent, so rerunning a day changes nothing, and every quality rule is in code, has a
test, and is counted in a log. One gap matters: OpenAQ has no usable Delhi PM2.5 for 2022–2024.
I left the gap as it is rather than filling it, so the models train on 2018–2021 only.

## Linking fires to Delhi: the wind matters

A fire 300 km away only matters if the air carries its smoke to Delhi. For each day I computed
a **transport-weighted fire load**: fire FRP weighted by how well the winds along the path point
from the fire region towards Delhi, summed over the previous one to three days. This is a proxy,
not a trajectory model. It ignores vertical mixing and chemistry, and I treat it as such.

## Question 1: how much of the PM2.5 is associated with the fires?

The method is a counterfactual. I trained a gradient-boosted model (LightGBM) to "nowcast"
Delhi's daily PM2.5 from weather, calendar effects (including Diwali), fire features and
yesterday's PM2.5. I then asked the model the same question with every fire feature set to its
early-September "no burning" level, before the harvest fires start.
The difference between the two answers is the share **attributable under the model's
assumptions**. Uncertainty bands come from refitting the model with one season left out at a
time.

Before looking at the results I wrote down four checks that the method had to pass:

| Check | What should happen | Result |
|---|---|---|
| **Shuffled-fire placebo** | Shuffle fire data across days; the share should collapse | 1.1% vs 16.1% real: **pass** |
| **Dose-response** | More upwind fire, larger share | Spearman ρ = 0.73: **pass** |
| **Literature** | Worst-10-day share within the published 10–40% range | 21.9%: **pass** |
| **East-wind placebo** | Share ≤ 5% on days when wind blows from the east | 7.3% (vs 17.1% on north-west days): **fail** |

The east-wind check failed on its strict limit, although the share was less than half the
north-west figure. On 43 days with east or south-east winds three days running it fell to 4.5%.
I report the failure as it is.

**Results (share of season-mean PM2.5, with 90% bands):**

| 2018 | 2019 | 2020 | 2021 | 2025 | 2026 |
|---|---|---|---|---|---|
| 19% (17–25) | 10% (8–13) | 23% (14–24) | 21% (14–26) | 8% (5–14) | 18% (12–20) |

In the high-fire years 2018, 2020 and 2021, about a fifth of Delhi's season PM2.5 is associated
with the fires. On the worst days the share rises to roughly 20–27%, around 39–47 µg/m³ a day.
In 2019 and 2025 it was 8–10%.

Two caveats matter more than the headline:

- **This is a lower bound by design.** Because the model also sees yesterday's PM2.5, some smoke
  that arrived earlier is credited to "yesterday's pollution" instead of the fires.
- **A model without that input says 26–50%,** but it failed two of the checks. It credits the
  fires with pollution that builds up anyway as nights get colder. I show it only as an
  unvalidated upper bound.

Rerunning everything with a few more weeks of data moved the shares by up to 3 points, so read
them as ±3 points on top of the bands.

## Question 2: can bad-air days be forecast?

At 18:00 IST each day the forecast model predicts the next three days' PM2.5, using only data
available by then. Cross-validation is **leave-one-season-out** (train on three autumns, test on
the fourth) because random splits would leak information between neighbouring days. Every result
is compared with two simple baselines: **persistence** ("tomorrow equals today") and
**climatology** (the typical value for that date).

On 2018–2021 the model looked good: its mean absolute error was 13–29% lower than persistence.

Then came the real test. I locked the 2025 season away at the start of the project and evaluated
on it **once**, at the end:

| 2025 holdout, MAE (µg/m³) | 1 day ahead | 2 days | 3 days |
|---|---|---|---|
| LightGBM | **32.6** | **38.2** | 40.9 |
| Persistence | 33.3 | 44.1 | 48.1 |
| Climatology | 39.0 | 39.1 | **39.7** |

The gain shrank to 2–15%. At three days ahead, climatology won. The goal I had set beforehand, at
least 15% better than persistence one day ahead, was **not met**. The 80% prediction intervals
covered 84 / 79 / 76% of days, so the uncertainty estimates held up better than the point
forecasts.

In 2026 the model was no better than persistence one day ahead.

### Why the drop?

Satellite fire detections in 2025–26 fell by about 80% compared with 2018–2021, but Delhi's PM2.5
stayed high. The model had learned "many fires upwind → worse air", and that link weakened.
There are two possible explanations, and the data cannot separate them:

- Burning really decreased, and other sources and weather now dominate.
- Burning moved to times or conditions the satellites see less well, such as late afternoon after
  the early-afternoon overpass, or under cloud and haze.

Because there is no PM2.5 data for 2022–2024, the model never saw the transition. A model that is
excellent on 2018–2021 can be only modest on 2025.

## A correction I had to make

While checking the reference data before publishing, I found that the Diwali date for 2026 was
missing from my events table, and 2024's was a day early. Fireworks make Diwali a large one-day
spike, so the date matters. I verified every event date against a source, fixed the table, added
a test so it cannot happen again, and reran the models. The 2026 one-day MAE changed from 23.3 to
23.2, and attribution shares moved by up to 3 points. Both the before and after numbers are in
the project's decision log.

## What I learned

- **Lock a holdout and evaluate on it once.** Without it I would have reported 13–29% improvement
  and believed it.
- **Always show the baselines.** "MAE 32.6" means nothing on its own; "persistence 33.3" puts it
  in context.
- **Write the validity checks down before the results.** It made it impossible to quietly drop
  the check that failed.
- **Attribution is a claim about a model, not about the world.** The honest phrasing is
  "associated with … under model assumptions", with a lower bound and an upper bound that
  disagree, and the reason they disagree.

## Try it

The code is MIT-licensed. A read-only dashboard shows the daily forecast, a fire map, a season
explorer, a what-if view and model health. It runs from a small snapshot of derived outputs, so
no API keys are needed. Raw data are not redistributed.

## Limitations

- Attribution is a statistical association, not a chemical source apportionment. Studies based on
  emission inventories and chemical-transport models answer a different question.
- Wind transport is approximated, without trajectories, vertical mixing or secondary-aerosol
  chemistry.
- Satellites miss small, cloudy and late-afternoon fires.
- Live forecasts use IFS forecast weather instead of ERA5, without bias correction.

Crop-residue burning is shaped by narrow sowing windows and farm economics. This project does not
blame farmers, states or agencies. It tries to measure one contributor to a problem with many
causes, and to say plainly how sure it can be.

## Credits

- We acknowledge the use of data from NASA's Fire Information for Resource Management System
  (FIRMS) (https://www.earthdata.nasa.gov/data/tools/firms), part of NASA's Earth Science Data and
  Information System (ESDIS). Product: VIIRS NOAA-20 375 m active fires.
- Air-quality data from OpenAQ (https://openaq.org), originally provided by the Central Pollution
  Control Board (CPCB), India.
- Weather data by Open-Meteo.com (https://open-meteo.com/, CC BY 4.0), based on ECMWF ERA5
  reanalysis and ECMWF IFS forecasts. Zippenfenig, P. (2023). _Open-Meteo.com Weather API_.
  Zenodo. doi:10.5281/ZENODO.7970649
- Made with Natural Earth.
- None of these providers endorses this project.
