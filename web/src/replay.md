---
title: Season replay
---

```js
import {palette, watchCB, getParam, setParam, fmtDay, num, pct, iso, toDate, naqiName, naqiIndex, SEASON_LABEL} from "./components/theme.js";
import {vizBlock, legend, chip, labelRange} from "./components/ui.js";
const cb = Generators.observe(watchCB);
const regions = FileAttachment("data/regions.geojson").json();
const gridPoints = FileAttachment("data/grid_points.json").json();
const weather = FileAttachment("data/weather_daily.csv").csv({typed: true});
const attribution = FileAttachment("data/attribution.csv").csv({typed: true});
const gridFiles = {
  2018: FileAttachment("data/fire_grid_2018.csv"), 2019: FileAttachment("data/fire_grid_2019.csv"),
  2020: FileAttachment("data/fire_grid_2020.csv"), 2021: FileAttachment("data/fire_grid_2021.csv"),
  2025: FileAttachment("data/fire_grid_2025.csv"), 2026: FileAttachment("data/fire_grid_2026.csv")
};
```

# Season replay

Press play to watch a season unfold: satellite fire detections over Punjab and Haryana, the
wind at 100 m along the path to Delhi, and Delhi's PM2.5. Drag the slider to go to any day.

```js
const season = view(Inputs.select([2018, 2019, 2020, 2021, 2025, 2026], {label: "Season", value: +getParam("season", 2021), format: SEASON_LABEL}));
```

```js
setParam("season", season);
const grid = await gridFiles[season].csv({typed: true});
const days = attribution.filter((d) => d.variant === "pm_lags" && d.season === season).sort((a, b) => a.date - b.date);
const dates = days.map((d) => d.date);
const byDayGrid = d3.group(grid, (d) => +d.date);
const wByDay = d3.group(weather.filter((d) => d.date.getUTCFullYear() === season), (d) => +d.date);
const pts = new Map(gridPoints.map((d) => [d.grid_id, d]));
const want = getParam("day");
const startIdx = Math.max(0, want ? dates.findIndex((d) => iso(d) === want) : dates.findIndex((d) => d.getUTCMonth() === 10 && d.getUTCDate() === 1));
```

```js
const dayInput = labelRange(Inputs.range([0, Math.max(0, dates.length - 1)], {step: 1, value: startIdx, label: "Day", format: (i) => (dates[i] ? fmtDay(dates[i]) : "")}));
const dayIdx = view(dayInput);
```

```js
const speedInput = Inputs.radio([1, 2, 4], {label: "Speed", value: 2, format: (x) => `${x}×`});
const speed = view(speedInput);
```

```js
const playBtn = html`<button type="button">▶ Play</button>`;
let timer = null;
const stop = () => { clearInterval(timer); timer = null; playBtn.textContent = "▶ Play"; };
playBtn.onclick = () => {
  if (timer) return stop();
  playBtn.textContent = "❚❚ Pause";
  timer = setInterval(() => {
    const v = (+dayInput.value + 1) % dates.length;
    dayInput.value = v;
    dayInput.dispatchEvent(new Event("input", {bubbles: true}));
    if (v === dates.length - 1) stop();
  }, 900 / speed);
};
invalidation.then(stop);
display(html`<div class="player">${playBtn}<span class="small muted">Tip: use the slider's arrow keys to step one day.</span></div>`);
```

```js
const C = palette(dark, cb);
const day = days[dayIdx];
setParam("day", day ? iso(day.date) : null);
const cells = (day && byDayGrid.get(+day.date)) || [];
const winds = ((day && wByDay.get(+day.date)) || []).map((w) => ({...w, ...pts.get(w.grid_id), speed: Math.hypot(w.u100_mean, w.v100_mean), dir: (Math.atan2(w.u100_mean, w.v100_mean) * 180) / Math.PI}));
const delhi = pts.get("delhi");
// fit the map to these two corners (a MultiPoint avoids polygon winding issues)
const bbox = {type: "MultiPoint", coordinates: [[73.6, 27.8], [79.2, 32.6]]};
const fireTotal = d3.sum(cells, (d) => d.n);
const mapW = Math.min(width, 980) * (width > 900 ? 0.68 : 1);
```

<div style="display:grid;grid-template-columns:${width > 900 ? "2fr 1fr" : "1fr"};gap:1rem;align-items:start">
<div>${mapChart}</div>
<div>${sidePanel}</div>
</div>

```js
const mapChart = vizBlock(html`<div>${legend([{label: "Fire detections per 0.1° cell (scale below)", color: C.fireRamp[3], kind: "dot"}, {label: "Wind at 100 m (arrow = direction it blows to)", color: C.ink}])}${Plot.plot({
  width: mapW, height: mapW * 0.82,
  projection: {type: "mercator", domain: bbox},
  color: {type: "threshold", domain: [2, 4, 8, 16, 32], range: C.fireRamp, legend: true, label: "Detections per cell"},
  marks: [
    Plot.geo(regions, {stroke: C.muted, strokeWidth: 0.7, fill: "none"}),
    Plot.text(regions.features.filter((f) => ["Punjab", "Haryana", "Delhi", "Uttar Pradesh", "Rajasthan"].includes(f.properties.state)), Plot.centroid({text: (f) => f.properties.state, fill: C.muted, fontSize: 11, opacity: 0.8})),
    Plot.dot(cells, {x: "lon", y: "lat", fill: "n", symbol: "square", r: Math.max(2.5, mapW / 190), stroke: null}),
    Plot.vector(winds, {x: "lon", y: "lat", rotate: "dir", length: (d) => Math.min(30, 4 + d.speed * 3), stroke: C.ink, strokeWidth: 1.6, anchor: "start"}),
    Plot.dot([delhi], {x: "lon", y: "lat", r: 9, fill: day ? C.naqi[Math.max(0, naqiIndex(day.pm25_obs))] : C.muted, stroke: C.ink, strokeWidth: 1.5}),
    Plot.text([delhi], {x: "lon", y: "lat", text: () => "Delhi", dy: -16, fontWeight: 700, fill: C.ink}),
    Plot.tip(cells, Plot.pointer({x: "lon", y: "lat", title: (d) => `${d.n} detection${d.n > 1 ? "s" : ""}, FRP ${num(d.frp, 1)} MW\n${d.lat.toFixed(2)}°N ${d.lon.toFixed(2)}°E`})),
    Plot.tip(winds, Plot.pointer({x: "lon", y: "lat", title: (d) => `${d.name}\nWind ${num(d.speed, 1)} m/s at 100 m\nMixing height ${num(d.blh_mean)} m (night min ${num(d.blh_night_min)})\nRain ${num(d.precip_sum, 1)} mm`}))
  ]
})}</div>`, cells.map((d) => ({date: iso(d.date), lat: d.lat, lon: d.lon, detections: d.n, frp_mw: d.frp})), {name: `fires_${day ? iso(day.date) : season}`, caption: "Fire detections: VIIRS NOAA-20 (NASA FIRMS), daily totals per 0.1° cell. Wind: ERA5 daily mean at 12 points (Open-Meteo)."});
```

```js
const dw = winds.find((w) => w.grid_id === "delhi");
const sidePanel = day ? html`<div class="stat">
  <div class="label">${fmtDay(day.date)}</div>
  <div class="value">${num(day.pm25_obs)} <span class="small muted">µg/m³</span></div>
  <div style="margin:0.35rem 0">${chip(naqiName(day.pm25_obs), C)}</div>
  <dl class="kv">
    <dt>Fire part (model)</dt><dd>${num(day.fire_ugm3)} µg/m³ (${pct(day.stubble_share)})</dd>
    <dt>Fire detections</dt><dd>${fireTotal.toLocaleString("en")}</dd>
    <dt>Wind at Delhi</dt><dd>${dw ? `${num(dw.speed, 1)} m/s` : "–"}</dd>
    <dt>Mixing height</dt><dd>${dw ? `${num(dw.blh_mean)} m` : "–"}</dd>
  </dl>
  <p class="small"><a href="./day?day=${iso(day.date)}&season=${season}">Explain this day →</a></p>
</div>` : html`<p>No data for this season.</p>`;
```

```js
display(vizBlock(Plot.plot({
  width, height: 170, marginLeft: 48,
  x: {type: "utc", label: null}, y: {label: "PM2.5", grid: true, ticks: 4},
  marks: [
    Plot.areaY(days, {x: "date", y1: (d) => Math.max(0, d.pm25_pred - d.fire_ugm3), y2: "pm25_pred", fill: C.fire, fillOpacity: 0.8, curve: "step"}),
    Plot.line(days, {x: "date", y: "pm25_obs", stroke: C.ink, strokeWidth: 1.5}),
    Plot.ruleX(day ? [day.date] : [], {stroke: C.model, strokeWidth: 2}),
    Plot.tip(days, Plot.pointerX({x: "date", y: "pm25_obs", title: (d) => `${fmtDay(d.date)}\nMeasured ${num(d.pm25_obs)} µg/m³\nFire part ${num(d.fire_ugm3)}`}))
  ]
}), days.map((d) => ({date: iso(d.date), measured: d.pm25_obs, fire_part: d.fire_ugm3})), {name: `pm25_${season}`, caption: "Black: measured PM2.5. Orange: the model's fire part. Blue line: the day on the map."}));
```
