---
title: Explain a day
---

```js
import {palette, watchCB, getParam, setParam, fmtDay, fmtShort, num, pct, iso, toDate, addDays, naqiName, naqiIndex, SEASON_LABEL} from "./components/theme.js";
import {vizBlock, legend, chip} from "./components/ui.js";
import {featureName, featureGroup} from "./components/features.js";
const cb = Generators.observe(watchCB);
const shap = FileAttachment("data/shap_daily.csv").csv({typed: true});
const attribution = FileAttachment("data/attribution.csv").csv({typed: true});
const drivers = FileAttachment("data/drivers_daily.csv").csv({typed: true});
const weather = FileAttachment("data/weather_daily.csv").csv({typed: true});
const events = FileAttachment("data/events.csv").csv({typed: true});
const regions = FileAttachment("data/regions.geojson").json();
const gridPoints = FileAttachment("data/grid_points.json").json();
const gridFiles = {
  2018: FileAttachment("data/fire_grid_2018.csv"), 2019: FileAttachment("data/fire_grid_2019.csv"),
  2020: FileAttachment("data/fire_grid_2020.csv"), 2021: FileAttachment("data/fire_grid_2021.csv"),
  2025: FileAttachment("data/fire_grid_2025.csv"), 2026: FileAttachment("data/fire_grid_2026.csv")
};
```

# Why was this day bad?

Pick a day. The model breaks its PM2.5 estimate into **weather**, **recent PM2.5**,
**calendar** and **fires**, shows the fires and winds upwind, and finds similar days.

```js
const att = attribution.filter((d) => d.variant === "pm_lags");
const available = [...new Set(shap.map((d) => iso(d.date)))].sort();
const fallback = available.find((d) => d === "2021-11-05") ?? available.at(-1);
const want = getParam("day", fallback);
const initial = available.includes(want) ? want : available.reduce((a, b) => (Math.abs(toDate(b) - toDate(want)) < Math.abs(toDate(a) - toDate(want)) ? b : a));
```

```js
const picked = view(Inputs.date({label: "Day", value: initial, min: available[0], max: available.at(-1)}));
```

```js
const C = palette(dark, cb);
const dayIso = available.includes(iso(picked)) ? iso(picked) : available.reduce((a, b) => (Math.abs(toDate(b) - picked) < Math.abs(toDate(a) - picked) ? b : a));
const day = toDate(dayIso);
const season = day.getUTCFullYear();
setParam("day", dayIso); setParam("season", season);
const rows = shap.filter((d) => iso(d.date) === dayIso);
const groups = rows.filter((d) => d.kind === "group");
const feats = rows.filter((d) => d.kind === "feature");
const a = att.find((d) => iso(d.date) === dayIso);
const base = rows[0]?.baseline_ugm3, pred = rows[0]?.pred_ugm3;
const ev = events.filter((e) => Math.abs(e.date - day) <= 2 * 864e5);
```

${iso(picked) !== dayIso ? html`<p class="note-box small">No model data for ${fmtDay(picked)}; showing the nearest season day, ${fmtDay(day)}.</p>` : ""}

<div class="hero-stats">
  <div class="stat"><div class="label">Measured PM2.5 · ${fmtDay(day)}</div><div class="value">${num(a?.pm25_obs)} <span class="small muted">µg/m³</span></div><div>${chip(naqiName(a?.pm25_obs), C)}</div></div>
  <div class="stat"><div class="label">Model estimate (same-day nowcast)</div><div class="value model">${num(pred)}</div><div class="label">typical day for the model: ${num(base)} µg/m³</div></div>
  <div class="stat"><div class="label">Fire part</div><div class="value fire">${num(a?.fire_ugm3)} <span class="small muted">µg/m³</span></div><div class="label">${pct(a?.stubble_share)} of the estimate (90% band ${pct(a?.share_lo)}–${pct(a?.share_hi)})</div></div>
</div>

${ev.length ? html`<p class="small">Nearby events: ${ev.map((e) => html`<a href="${e.source_url}" rel="noopener noreferrer">${e.description} (${fmtShort(e.date)})</a> `)}</p>` : ""}

## What pushed PM2.5 up or down

```js
const steps = [{name: "typical day", start: 0, end: base, kind: "total"}];
let cum = base;
for (const g of groups) { steps.push({name: g.name, start: cum, end: cum + g.ugm3, kind: g.ugm3 >= 0 ? "up" : "down", value: g.ugm3}); cum += g.ugm3; }
steps.push({name: "estimate", start: 0, end: pred, kind: "total"});
const color = (d) => (d.kind === "total" ? C.muted : d.name === "fires" ? C.fire : C.model);
display(vizBlock(Plot.plot({
  width: Math.min(width, 820), height: 260, marginLeft: 110, marginRight: 70,
  x: {label: "PM2.5 (µg/m³)", grid: true, nice: true},
  y: {label: null, domain: steps.map((d) => d.name)},
  marks: [
    Plot.barX(steps, {y: "name", x1: "start", x2: "end", fill: color, rx: 4, insetTop: 6, insetBottom: 6}),
    Plot.text(steps, {y: "name", x: (d) => Math.max(d.start, d.end), text: (d) => (d.kind === "total" ? num(d.end) : `${d.value >= 0 ? "+" : "−"}${num(Math.abs(d.value))}`), dx: 6, textAnchor: "start", fill: C.ink, fontWeight: 600}),
    Plot.ruleX([0], {stroke: C.muted})
  ]
}), steps.map(({name, start, end}) => ({step: name, from: start, to: end, change: end - start})), {name: `drivers_${dayIso}`, caption: "Steps are added in this fixed order (calendar, weather, recent PM2.5, fires); they add up exactly to the estimate. TreeSHAP of the what-if nowcast, which was trained on all seasons, so past days are in-sample."}));
```

```js
display(html`<div><h3>Strongest single factors</h3>${vizBlock(Plot.plot({
  width: Math.min(width, 820), height: 40 + feats.length * 32, marginLeft: 260,
  x: {label: "Effect on PM2.5 (%)", grid: true},
  y: {label: null, domain: feats.map((d) => featureName(d.name))},
  marks: [
    Plot.barX(feats, {y: (d) => featureName(d.name), x: "ugm3", fill: (d) => (featureGroup(d.name) === "fires" ? C.fire : C.model), rx: 4, insetTop: 5, insetBottom: 5}),
    Plot.ruleX([0], {stroke: C.muted}),
    Plot.text(feats.filter((d) => d.ugm3 >= 0), {y: (d) => featureName(d.name), x: "ugm3", text: (d) => `+${d.ugm3.toFixed(0)}%`, dx: 6, textAnchor: "start", fill: C.ink}),
    Plot.text(feats.filter((d) => d.ugm3 < 0), {y: (d) => featureName(d.name), x: "ugm3", text: (d) => `−${Math.abs(d.ugm3).toFixed(0)}%`, dx: -6, textAnchor: "end", fill: C.ink})
  ]
}), feats.map((d) => ({factor: featureName(d.name), group: featureGroup(d.name), effect_pct: d.ugm3})), {name: `factors_${dayIso}`, caption: "Each factor's multiplicative effect on (1 + PM2.5), holding the rest as they were. Orange: fire factors."})}</div>`);
```

## Upwind fires and winds

```js
const grid = await gridFiles[season].csv({typed: true});
const win = grid.filter((d) => d.date <= day && d.date >= addDays(day, -2));
const cells = d3.rollups(win, (v) => d3.sum(v, (d) => d.n), (d) => `${d.lat},${d.lon}`).map(([k, n]) => { const [lat, lon] = k.split(",").map(Number); return {lat, lon, n}; });
const pts = new Map(gridPoints.map((d) => [d.grid_id, d]));
const winds = weather.filter((w) => +w.date === +day).map((w) => ({...w, ...pts.get(w.grid_id), speed: Math.hypot(w.u100_mean, w.v100_mean), dir: (Math.atan2(w.u100_mean, w.v100_mean) * 180) / Math.PI}));
// fit the map to these two corners (a MultiPoint avoids polygon winding issues)
const bbox = {type: "MultiPoint", coordinates: [[73.6, 27.8], [79.2, 32.6]]};
const mw = Math.min(width, 640);
display(vizBlock(Plot.plot({
  width: mw, height: mw * 0.82, projection: {type: "mercator", domain: bbox},
  color: {type: "threshold", domain: [2, 4, 8, 16, 32], range: C.fireRamp, legend: true, label: "Detections per cell (3 days)"},
  marks: [
    Plot.geo(regions, {stroke: C.muted, strokeWidth: 0.7}),
    Plot.dot(cells, {x: "lon", y: "lat", fill: "n", symbol: "square", r: Math.max(2.5, mw / 190)}),
    Plot.vector(winds, {x: "lon", y: "lat", rotate: "dir", length: (d) => Math.min(30, 4 + d.speed * 3), stroke: C.ink, strokeWidth: 1.6, anchor: "start"}),
    Plot.dot([pts.get("delhi")], {x: "lon", y: "lat", r: 8, fill: a ? C.naqi[Math.max(0, naqiIndex(a.pm25_obs))] : C.muted, stroke: C.ink}),
    Plot.text([pts.get("delhi")], {x: "lon", y: "lat", text: () => "Delhi", dy: -15, fontWeight: 700, fill: C.ink}),
    Plot.tip(winds, Plot.pointer({x: "lon", y: "lat", title: (d) => `${d.name}: wind ${num(d.speed, 1)} m/s, mixing height ${num(d.blh_mean)} m`}))
  ]
}), cells, {name: `fires_3days_${dayIso}`, caption: `Fire detections on ${fmtShort(addDays(day, -2))}–${fmtShort(day)} (VIIRS NOAA-20) and the day's mean wind at 100 m (ERA5).`}));
```

## Similar days

Days with the most similar fire load, transport and weather, from all seasons. Comparing them
shows how much else matters.

```js
const keys = ["fire_tw24", "path_nw_share", "met_blh_night_min", "met_ws10", "met_rain24", "met_rh"];
const stats = Object.fromEntries(keys.map((k) => [k, [d3.mean(drivers, (d) => d[k]), d3.deviation(drivers, (d) => d[k]) || 1]]));
const z = (d) => keys.map((k) => ((d[k] ?? stats[k][0]) - stats[k][0]) / stats[k][1]);
const me = drivers.find((d) => iso(d.date) === dayIso);
const attBy = new Map(att.map((d) => [iso(d.date), d]));
const similar = me ? drivers.filter((d) => Math.abs(d.date - day) > 7 * 864e5 && attBy.has(iso(d.date)))
  .map((d) => ({d, dist: Math.hypot(...z(d).map((v, i) => v - z(me)[i]))}))
  .sort((x, y) => x.dist - y.dist).slice(0, 6)
  .map(({d}) => ({day: iso(d.date), measured: attBy.get(iso(d.date)).pm25_obs, fire_share: attBy.get(iso(d.date)).stubble_share, upwind_fire_load: d.fire_tw24, nw_wind_share: d.path_nw_share, night_mixing_m: d.met_blh_night_min, rain_mm: d.met_rain24})) : [];
display(Inputs.table(similar, {select: false, format: {day: (v) => html`<a href="./day?day=${v}">${fmtDay(v)}</a>`, measured: (v) => num(v), fire_share: (v) => pct(v), upwind_fire_load: (v) => num(v, 1), nw_wind_share: (v) => pct(v), night_mixing_m: (v) => num(v), rain_mm: (v) => num(v, 1)}}));
```
