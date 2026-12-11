---
title: Methods & data
---

```js
import {palette, watchCB, num, pct, iso} from "./components/theme.js";
import {vizBlock, legend} from "./components/ui.js";
const cb = Generators.observe(watchCB);
const checks = FileAttachment("data/checks.json").json();
const attribution = FileAttachment("data/attribution.csv").csv({typed: true});
const pathWind = FileAttachment("data/path_wind.csv").csv({typed: true});
const drivers = FileAttachment("data/drivers_daily.csv").csv({typed: true});
const meta = FileAttachment("data/meta.json").json();
```

# Methods & data

## How it works

<div class="pipeline" role="img" aria-label="Pipeline: NASA FIRMS fires, OpenAQ PM2.5 and Open-Meteo weather come in through official APIs, paced and cached, into PostgreSQL (raw, clean, features). A forecast model (1 to 3 days ahead) and a fire-share model use it. Both write a derived snapshot, which feeds this site.">
  <div class="pl-box">NASA FIRMS fires<br>OpenAQ PM2.5<br>Open-Meteo weather</div>
  <div class="pl-arrow">official APIs,<br>paced, cached →</div>
  <div class="pl-box pl-db">PostgreSQL<br>raw → clean → features</div>
  <div class="pl-arrow">→</div>
  <div class="pl-stack">
    <div class="pl-box">Forecast model<br>1–3 days ahead</div>
    <div class="pl-box">Fire-share model<br>"what if no burning?"</div>
  </div>
  <div class="pl-arrow">→</div>
  <div class="pl-box">Derived snapshot</div>
  <div class="pl-arrow">→</div>
  <div class="pl-box">This site</div>
</div>

1. **Data.** Satellite fire detections (VIIRS on NOAA-20) over Punjab, Haryana and western Uttar
   Pradesh; hourly PM2.5 from Delhi's monitors, reduced to a city-wide daily median; hourly
   weather (ERA5) at 12 points between the farm districts and Delhi.
2. **Features.** Fire counts and intensity by distance and state; an "upwind fire load" that
   weights fires by how well the wind points from them to Delhi; mixing height, wind, humidity,
   rain; recent PM2.5. Only data available by 18:00 IST on the issue day are used.
3. **Forecast.** One gradient-boosted model (LightGBM) per horizon, with 80% prediction ranges
   and a Severe-day probability. Validated leave-one-season-out on 2018–2021; 2025 locked away
   and tested once; 2026 an extra test. Always compared with persistence and climatology.
4. **Fire share.** A same-day model estimates PM2.5 from weather, calendar, fires and yesterday's
   PM2.5, then again with the fire inputs at their early-September "no burning" level. The
   difference is the fire part **under the model's assumptions**. Using yesterday's PM2.5 makes
   it a lower bound. A version without it gives 26–50% but failed two checks, so it is shown
   only as an unvalidated upper bound.

## The four checks, written down before the results

```js
const C = palette(dark, cb);
display(Inputs.table(checks.map((c) => ({check: c.check, rule: c.criterion, result: c.pm_lags.result, verdict: c.pm_lags.verdict, "upper-bound model": `${c.main.result} (${c.main.verdict})`})), {select: false, maxWidth: 1200, format: {verdict: (v) => html`<b style="color:${v === "pass" ? (dark ? "#53c556" : "#006c10") : (dark ? "#eb6263" : "#c03031")}">${v === "pass" ? "✓ pass" : "✗ fail"}</b>`}}));
```

```js
const att = attribution.filter((d) => d.variant === "pm_lags");
const pw = new Map(pathWind.map((d) => [iso(d.date), d]));
const SECT = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
const bySector = d3.rollups(att.map((d) => { const w = pw.get(iso(d.date)); if (!w) return null; const from = ((Math.atan2(-w.u100, -w.v100) * 180) / Math.PI + 360) % 360; return {...d, sector: SECT[Math.round(from / 45) % 8]}; }).filter(Boolean),
  (v) => ({share: d3.mean(v, (d) => d.stubble_share), n: v.length}), (d) => d.sector).map(([sector, v]) => ({sector, ...v}));
const fireBy = new Map(drivers.map((d) => [iso(d.date), d.fire_tw24]));
const dose = att.map((d) => ({fire: fireBy.get(iso(d.date)), share: d.stubble_share})).filter((d) => d.fire != null);
```

<div class="grid grid-cols-2">
<div>

### Placebo: wind from the wrong side

```js
display(vizBlock(Plot.plot({
  width: Math.min(width / (width > 700 ? 2 : 1) - 20, 520), height: 240, marginLeft: 44,
  x: {label: "Path wind from", domain: SECT}, y: {label: "Mean daily fire share", grid: true, tickFormat: "%"},
  marks: [Plot.barY(bySector, {x: "sector", y: "share", fill: (d) => (["E", "SE"].includes(d.sector) ? C.model : C.fire), rx: 3, insetLeft: 3, insetRight: 3, tip: true, title: (d) => `From ${d.sector}: ${pct(d.share, 1)} on ${d.n} days`})]
}), bySector, {name: "placebo_wind", caption: "Smoke cannot blow from the east (blue), so the share should be near zero there. It is lower but not ≤ 5%: this check failed on its strict limit."}));
```

</div>
<div>

### More upwind fire, larger share

```js
display(vizBlock(Plot.plot({
  width: Math.min(width / (width > 700 ? 2 : 1) - 20, 520), height: 240, marginLeft: 44,
  x: {label: "Upwind fire load (24 h)", type: "symlog", grid: true}, y: {label: "Daily fire share", grid: true, tickFormat: "%"},
  marks: [Plot.dot(dose, {x: "fire", y: "share", r: 2.5, fill: C.fire, fillOpacity: 0.5})]
}), dose, {name: "dose_response", caption: "Each dot is a season day. The rank correlation is the dose-response check (passed)."}));
```

</div>
</div>

## Limitations

- The fire share is a statistical association, not a chemical source apportionment. Studies
  with emission inventories and chemical-transport models answer a different question.
- Smoke transport is approximated from winds, without trajectories, vertical mixing or
  chemistry.
- Satellites miss small, cloudy and late-afternoon fires.
- There is no PM2.5 data for 2022–2024, so the models never saw the change to fewer detected
  fires.
- Live forecasts use forecast weather (ECMWF IFS) without bias correction.
- Station-level data are not shown: their licence is not listed in OpenAQ, so only city-wide
  values and model outputs are published.

## Download the derived data

All files are derived outputs (aggregates and model results), never raw source rows.

```js
const files = [
  ["Daily PM2.5, city-wide median", FileAttachment("data/observed.csv")],
  ["Daily fire share (both models)", FileAttachment("data/attribution.csv")],
  ["Forecasts and baselines, 2025–26", FileAttachment("data/forecast_eval.csv")],
  ["All model forecasts", FileAttachment("data/predictions.csv")],
  ["Live forecast log", FileAttachment("data/forecast_log.csv")],
  ["What-if scenarios", FileAttachment("data/whatif.csv")],
  ["Daily drivers (SHAP)", FileAttachment("data/shap_daily.csv")],
  ["Fire detections by state and day", FileAttachment("data/fires_state_daily.csv")],
  ["Daily weather at 12 points", FileAttachment("data/weather_daily.csv")],
  ["Selected daily features", FileAttachment("data/drivers_daily.csv")],
  ["Reference events with sources", FileAttachment("data/events.csv")]
];
display(html`<ul>${files.map(([label, f]) => html`<li><a href="${f.href}" download="${f.name}">${label}</a> <span class="small muted">(${f.name})</span></li>`)}</ul>`);
```

<p class="small muted">Snapshot ${meta.created_at.slice(0, 10)}, code ${meta.git_sha}. More in the
<a href="https://github.com/NischalRBhat/delhi-stubble-aqi">repository</a>: README, model card,
reports and decision records.</p>

## Credits and licences

- We acknowledge the use of data from NASA's Fire Information for Resource Management System
  (FIRMS) (https://www.earthdata.nasa.gov/data/tools/firms), part of NASA's Earth Science Data
  and Information System (ESDIS). Product: VIIRS NOAA-20 375 m active fires.
- Air-quality data from OpenAQ (https://openaq.org), originally provided by the Central
  Pollution Control Board (CPCB), India.
- Weather data by [Open-Meteo.com](https://open-meteo.com/) ([CC BY 4.0](https://open-meteo.com/en/licence)),
  based on ECMWF ERA5 reanalysis and ECMWF IFS forecasts. Zippenfenig, P. (2023).
  *Open-Meteo.com Weather API*. Zenodo. doi:10.5281/ZENODO.7970649
- Made with Natural Earth.
- None of these providers endorses this project. Code: MIT.
