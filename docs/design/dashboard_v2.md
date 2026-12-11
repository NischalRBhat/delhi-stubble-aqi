# Dashboard v2: design spec (PLAN Phase 10, ADR-013)

A static web app that tells the story of Delhi's autumn PM2.5 and the crop fires, and lets a
visitor explore any season, any day and the forecasts. Built with Observable Framework from the
derived-data snapshot; hosted on GitHub Pages.

## 1. Audience and principles

- **Audience:** curious public readers, recruiters and reviewers, and data people who want to
  check the work. Assume no air-quality background.
- **Principles:**
  - Story first, then exploration: the landing page explains; every other page lets you dig.
  - Every number comes from the Python pipeline. The browser only filters and draws.
  - Uncertainty is always visible (bands, ranges), and baselines are always shown.
  - Neutral wording: "associated with", "under model assumptions". The app is not an official
    advisory, and says so on every page.
  - Accessible by default: labels, table views, keyboard use, colour-blind-safe option.
  - No tracking and no third-party requests.

## 2. Site map

| Page | Path | Experiences |
|---|---|---|
| The story | `/` | E1 story, with links into each page |
| Today | `/today` | E8 forecast and live track record |
| Season replay | `/replay` | E2 animated map |
| Day explainer | `/day` | E3 "why was this day bad?" |
| Compare seasons | `/compare` | E4 calendar, ridgelines, fire timing |
| Forecast lab | `/forecasts` | E5 skill, fan charts, reliability, alerts |
| What-if | `/what-if` | E6 fire-reduction scenarios |
| Weather | `/weather` | E7 wind rose, mixing height, lags |
| Methods and data | `/methods` | E9 pipeline, validity checks, downloads, credits |

## 3. Shared interaction model

- **One selected day and one selected season**, shared by every page and kept in the URL
  (`?season=2021&day=2021-11-05`). Any view can be shared as a link.
- Clicking a day anywhere (a calendar cell, a point on a line, a bar) selects it, and a
  "Explain this day →" link opens `/day` for it.
- Hover gives a tooltip on every mark; line and area charts get a crosshair.
- Filters sit in one row above the charts on each page: season, then page-specific controls.
- Event annotations (Diwali, the 2020 lockdown, odd-even days, the 2022–24 data gap) can be
  shown or hidden with one toggle. They come from `ref.events` with their source links.
- Every chart has a "Table" toggle that shows its data as a table, plus a CSV download of the
  derived data behind it.

## 4. Pages (wireframes)

### 4.1 The story (`/`)

```
┌────────────────────────────────────────────────────────────────────┐
│ Delhi's autumn smog and the crop fires        [light/dark] [CB-safe]│
│ Not an official air-quality advisory.                               │
├────────────────────────────────────────────────────────────────────┤
│  ~1/5        19–23%            2–15%                                │
│  of season   share in high-    forecast gain on the locked          │
│  PM2.5       fire years        2025 holdout                         │
├──────────────────────────────┬─────────────────────────────────────┤
│ Scroll steps (left)          │ Sticky chart (right)                │
│ 1. Oct: fires start …        │ Season 2021: daily PM2.5 as a       │
│ 2. Winds turn north-west …   │ stacked area: rest (blue) + fire    │
│ 3. Fire share peaks …        │ part (orange), observed as dots,    │
│ 4. Nov: cold, still nights … │ NAQI bands behind; step highlights  │
│ 5. The forecast challenge …  │ the matching days                   │
└──────────────────────────────┴─────────────────────────────────────┘
│ Explore: [Replay a season] [Explain a day] [Forecast lab] …         │
```

### 4.2 Today (`/today`)

- Three day cards (tomorrow, +2, +3): median PM2.5, the 80% range, the NAQI category as a
  label and colour, and the probability of a Severe day.
- Fan chart: the last 14 observed days plus the 3-day forecast with its bands.
- Live track record: the last 7 to 30 live forecasts against what happened, with the rolling
  error compared with persistence.
- Data freshness: when each source was last updated.

### 4.3 Season replay (`/replay`)

```
┌───────────────────────────────────────────────┬───────────────────┐
│ Map: Punjab, Haryana, Delhi (local GeoJSON)   │ Day: 2021-11-05   │
│  fire cells as hexbins (orange ramp),         │ PM2.5 ### (cat.) │
│  wind arrows along the path, Delhi marker     │ Fire part ##%    │
│  coloured by NAQI                             │ Fires today ##### │
├───────────────────────────────────────────────┴───────────────────┤
│ ▶ ❚❚  speed [1×]   ───────●──────────────── timeline (Oct–Nov)     │
│ PM2.5 strip with the fire part shaded; the playhead is synced     │
└────────────────────────────────────────────────────────────────────┘
```

### 4.4 Day explainer (`/day`)

- Header: date, observed PM2.5 with NAQI label, nowcast, fire part and its range.
- Waterfall of the top drivers (SHAP), from the season baseline to that day's estimate, grouped
  into weather, fire, persistence and calendar.
- Small map of upwind fires for the day and the two days before, with wind arrows.
- Weather strip: wind, mixing height, humidity, rain.
- "Similar days" list: days with a similar fire load and weather, for comparison.

### 4.5 Compare seasons (`/compare`)

- Calendar heatmap: rows are seasons, columns are days from 1 October to 30 November, cells in
  NAQI colours with labels in the tooltip.
- Ridgelines of daily PM2.5 per season, with the median marked.
- Fire timing: detections per day by state, per season (small multiples), and the 2025–26
  detection drop with its caveat about satellite overpass timing.
- Season summary table: mean PM2.5, Severe days, fire share, fire detections.

### 4.6 Forecast lab (`/forecasts`)

- Skill vs persistence and climatology by season and horizon (dot plot with the zero line).
- Fan chart of issued forecasts for a chosen season.
- Forecast evolution: for a chosen target day, how the forecast moved from 3 days to 1 day
  ahead.
- Interval reliability: nominal 80% against actual coverage, by horizon.
- Severe-day alerts: a threshold slider driving a live confusion matrix, precision and recall.
- Errors by weather situation (wind direction, mixing height bins).

### 4.7 What-if (`/what-if`)

- A slider for fire reduction (0–100%). (Per-state sliders were dropped: see ADR-013, notes.)
- The scenario curve against reality and the no-fire curve, for the chosen season.
- Counters: Severe and Very Poor days avoided, change in the season mean, with ranges.
- A plain note that this is a model scenario, not a prediction of policy outcomes.

### 4.8 Weather (`/weather`)

- Wind rose by season (path wind at 100 m).
- Mixing height against PM2.5 (binned, with medians).
- Lag analysis: correlation between upwind fire load and Delhi PM2.5 at lags of 0 to 5 days.

### 4.9 Methods and data (`/methods`)

- Pipeline diagram; how the forecast and the fire share are made, in plain words.
- The four validity checks as small charts, with pass/fail marked.
- Limitations.
- Downloads of the derived data (CSV), credits and licences, links to the repo and reports.

## 5. Visual design

### 5.1 Colour roles (all validated, light and dark)

Validated with the data-viz palette validator on 2026-12-11.

| Role | Light | Dark | Notes |
|---|---|---|---|
| Model / forecast / "rest of PM2.5" | `#257de0` | `#338ced` | series 1 |
| Fire / fire part / smoke | `#f47230` | `#e76624` | series 2 |
| No-fire counterfactual / scenario | `#00b894` | `#00a888` | series 3 |
| Observed values | primary ink `#191919` | `#efefef` | dots or a thin line, never a series colour |

- The three series colours pass all-pairs checks in both modes (worst normal-vision ΔE 23.0
  light, 19.4 dark). In light mode orange and aqua sit below 3:1 contrast, so these charts
  always carry direct labels or the table view.
- More than three series on one chart (for example six seasons) use highlight-one-plus-grey or
  small multiples, never eight colours on one plot.

**Fire intensity ramp** (ordinal bins, one hue; passes monotone lightness, step gaps, light-end
contrast and single-hue checks):

| | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|
| Light | `#f0986f` | `#e67339` | `#cb5a1a` | `#af4000` | `#942600` | `#7a0000` |
| Dark | `#9b3500` | `#b24b0a` | `#ca602a` | `#e27641` | `#e99671` | `#ffad86` |

**Air-quality categories (NAQI, PM2.5 24-h, µg/m³):** Good 0–30, Satisfactory 31–60, Moderate
61–90, Poor 91–120, Very Poor 121–250, Severe > 250.
- Default: the familiar green-to-maroon convention (`#3a9e3f`, `#9bc23c`, `#e6c200`, `#f08c1a`,
  `#d93a2b`, `#8c1c1c`; dark mode uses `#a33030` for Severe). This scale **fails** colour-blind
  separation (Satisfactory vs Moderate, ΔE 3.1 protan), so it is a status scale: every use
  carries the category name as text (label, legend entry or tooltip) and has a table view.
- **Colour-blind-safe mode** (a header toggle, remembered in the URL, not in cookies) switches
  it to a one-hue violet ramp that passes the ordinal checks:
  light `#c2a8f1 #a986e5 #8e6ac7 #734fa9 #5a358c #421a71`,
  dark `#674698 #7b5aae #906fc5 #a584dc #b7a0e3 #ceb6fa`.

**Chrome:** chart surface `#ffffff` / `#191919`; page `#f9f9f9` / `#0b0b0b`; secondary ink
`#666666` / `#9c9c9c`; gridlines `#e7e7e7` / `#303030`.

### 5.2 Marks and type

- 2 px lines, markers of at least 8 px, a 2 px surface gap between stacked fills, bands as
  low-opacity fills of the series colour.
- One y-axis per chart; two measures with different units get two charts.
- Selective direct labels (series ends, the selected day), not a number on every point.
- System UI font everywhere; tabular figures only in tables and on axes.
- Light and dark modes follow the system setting, with a manual toggle.

## 6. Data for the browser (snapshot v2, step 10.2)

Existing: `observed`, `predictions`, `attribution`, `fire_grid`, `path_wind`, `whatif`,
`monitoring`, `meta`.

New derived exports:

| Export | Content | Used by |
|---|---|---|
| `shap_daily` | Top drivers per day (feature group, contribution in µg/m³), attribution nowcast | E3 |
| `weather_daily` | Daily wind, mixing height, humidity, temperature, rain at the 12 grid points (from ERA5 via Open-Meteo, CC BY) | E2, E3, E7 |
| `fires_state_daily` | Fire detections and FRP per state per day | E4, E6 |
| ~~`whatif_state`~~ | Not built: most fire inputs combine all states (ADR-013, notes) | — |
| `forecast_log` | Live forecasts as issued, with scores once observed | E5, E8 |
| `skill` | Precomputed skill, coverage and alert tables by season and horizon | E5 |
| `checks` | Validity-check summaries and their small-chart data | E9 |
| `events` | `ref.events` with source URLs | all |
| `geo` | Simplified state outlines and the grid points (Natural Earth) | maps |

All of these are aggregates or model outputs. None holds raw source rows or station-level
PM2.5 (ADR-013).

## 7. Quality bar

- Each page: renders without errors, has a table view for each chart, works with keyboard
  only, and fits a 375 px wide phone screen without horizontal scrolling.
- Automated checks in CI: build, page render tests with a headless browser, screenshots at
  desktop and phone widths, a link check, a snapshot size check and a check that no page makes
  third-party requests.
- First view loads in about 2 s; the snapshot stays under about 5 MB.

## 8. Build order

1. 10.2 snapshot v2 exports with tests.
2. 10.3 app shell: layout, theme toggle, colour-blind toggle, URL state, chart helpers,
   notices and credits.
3. 10.4 core pages: story, today, replay, day explainer, forecast lab.
4. 10.5 compare, what-if, weather, methods.
5. 10.6 quality checks in CI. 10.7 deploy to GitHub Pages and update the README.
