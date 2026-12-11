---
title: Compare seasons
---

```js
import {palette, watchCB, fmtDay, fmtShort, num, pct, iso, seasonAxis, inWindow, naqiName, naqiIndex, NAQI, SEASON_LABEL} from "./components/theme.js";
import {vizBlock, legend, naqiLegend} from "./components/ui.js";
const cb = Generators.observe(watchCB);
const observed = FileAttachment("data/observed.csv").csv({typed: true});
const firesState = FileAttachment("data/fires_state_daily.csv").csv({typed: true});
const meta = FileAttachment("data/meta.json").json();
```

```js
const C = palette(dark, cb);
const SEASONS = meta.seasons;
const obs = observed.filter((d) => d.season && SEASONS.includes(d.season) && d.pm25 != null && inWindow(d.date))
  .map((d) => ({...d, x: seasonAxis(d.date), cat: naqiName(d.pm25), s: String(d.season)}));
```

# Compare seasons

Every season from 15 September to 15 December, side by side. There is no PM2.5 data for
2022–2024 (an OpenAQ gap), so those seasons are missing.

## Every day, every season

```js
const cal = Plot.plot({
  width, height: 60 + SEASONS.length * 34, marginLeft: 100,
  x: {type: "utc", label: null, tickFormat: (d) => fmtShort(d)},
  y: {label: null, domain: SEASONS.map(String), tickFormat: (s) => SEASON_LABEL(+s)},
  color: {...C.naqiScale, legend: false},
  marks: [
    Plot.barX(obs, {x: "x", interval: "day", y: "s", fill: "cat", inset: 0.5}),
    Plot.tip(obs, Plot.pointer({x: "x", y: "s", title: (d) => `${fmtDay(d.date)}\n${num(d.pm25)} µg/m³ · ${d.cat}\nClick to explain this day`}))
  ]
});
cal.addEventListener("click", () => { if (cal.value) location.href = `./day?day=${iso(cal.value.date)}&season=${cal.value.season}`; });
display(vizBlock(html`<div>${naqiLegend(C)}${cal}</div>`, obs.map((d) => ({date: iso(d.date), season: d.season, pm25: d.pm25, category: d.cat})), {name: "calendar", caption: "Daily city-wide median PM2.5 (OpenAQ, originally CPCB). Click a day to explain it."}));
```

## How bad each season was

```js
const grid = d3.range(0, 501, 5);
const kde = (vals, bw = 18) => grid.map((x) => ({x, y: d3.mean(vals, (v) => { const u = (x - v) / bw; return Math.abs(u) <= 1 ? 0.75 * (1 - u * u) / bw : 0; })}));
const ridges = SEASONS.flatMap((s) => { const v = obs.filter((d) => d.season === s).map((d) => d.pm25); return v.length ? kde(v).map((p) => ({...p, s: String(s), median: d3.median(v)})) : []; });
const medians = SEASONS.map((s) => ({s: String(s), median: d3.median(obs.filter((d) => d.season === s), (d) => d.pm25)})).filter((d) => d.median != null);
display(vizBlock(Plot.plot({
  width, height: 60 + SEASONS.length * 55, marginLeft: 100,
  x: {label: "Daily PM2.5 (µg/m³)", grid: true},
  fy: {label: null, domain: SEASONS.map(String), tickFormat: (s) => SEASON_LABEL(+s)},
  y: {axis: null},
  facet: {data: ridges, y: "s"},
  marks: [
    Plot.rect(NAQI.slice(0, 5), {x1: "lo", x2: "hi", y1: 0, y2: d3.max(ridges, (d) => d.y), fill: (d, i) => C.naqi[i], fillOpacity: 0.08, facet: "exclude"}),
    Plot.areaY(ridges, {x: "x", y: "y", fy: "s", fill: C.model, fillOpacity: 0.55, curve: "basis"}),
    Plot.lineY(ridges, {x: "x", y: "y", fy: "s", stroke: C.model, strokeWidth: 1.5, curve: "basis"}),
    Plot.ruleX(medians, {x: "median", fy: "s", stroke: C.ink, strokeWidth: 2}),
    Plot.text(medians, {x: "median", fy: "s", text: (d) => `median ${num(d.median)}`, frameAnchor: "top", dx: 6, textAnchor: "start", fill: C.ink, fontSize: 11})
  ]
}), medians.map((d) => ({season: d.s, median_pm25: d.median})), {name: "season_distributions", caption: "Distribution of daily PM2.5 in each season window; the line marks the median. Background: NAQI categories."}));
```

## When the fires burn

```js
const fires = firesState.filter((d) => (d.state === "Punjab" || d.state === "Haryana") && SEASONS.includes(d.date.getUTCFullYear()))
  .map((d) => ({...d, x: seasonAxis(d.date), s: String(d.date.getUTCFullYear())}));
display(vizBlock(html`<div>${legend([{label: "Punjab", color: C.fire}, {label: "Haryana", color: C.model}])}${Plot.plot({
  width, height: 60 + SEASONS.length * 70, marginLeft: 100,
  x: {type: "utc", label: null, tickFormat: (d) => fmtShort(d)},
  y: {label: "Detections/day", grid: true, ticks: 3},
  fy: {label: null, domain: SEASONS.map(String), tickFormat: (s) => SEASON_LABEL(+s)},
  marks: [
    Plot.lineY(fires, Plot.windowY({k: 7, anchor: "middle"}, {x: "x", y: "n", fy: "s", stroke: (d) => (d.state === "Punjab" ? C.fire : C.model), strokeWidth: 2, z: "state"})),
    Plot.tip(fires, Plot.pointerX({x: "x", y: "n", fy: "s", title: (d) => `${fmtDay(d.date)}: ${d.n} detections in ${d.state}`}))
  ]
})}</div>`, fires.map((d) => ({date: iso(d.date), state: d.state, detections: d.n, frp_mw: d.frp})), {name: "fires_by_state", caption: "7-day mean of daily VIIRS NOAA-20 fire detections (NASA FIRMS)."}));
```

```js
const totals = SEASONS.map((s) => ({s: String(s), n: d3.sum(fires.filter((d) => d.s === String(s)), (d) => d.n)}));
const ref = d3.mean(totals.filter((d) => +d.s <= 2021), (d) => d.n);
display(vizBlock(Plot.plot({
  width: Math.min(width, 640), height: 260, marginLeft: 60,
  x: {label: null, domain: totals.map((d) => d.s)}, y: {label: "Detections in the season window", grid: true},
  marks: [
    Plot.barY(totals, {x: "s", y: "n", fill: C.fire, rx: 4, insetLeft: 10, insetRight: 10}),
    Plot.ruleY([ref], {stroke: C.muted, strokeDasharray: "4,3"}),
    Plot.text(totals, {x: "s", y: "n", text: (d) => `${Math.round(100 * (d.n / ref - 1))}%`, dy: -8, fill: C.ink})
  ]
}), totals.map((d) => ({season: d.s, detections: d.n, vs_2018_21_mean: d.n / ref - 1})), {name: "detections_by_season", caption: "Labels: change against the 2018–2021 average (dashed line)."}));
```

<p class="note-box small">Satellites see fewer fires in 2025–26. Whether burning really fell, or
moved to times and conditions the early-afternoon satellite pass sees less well (late afternoon,
cloud, haze), cannot be told apart from these data.</p>

## Season summary

```js
const shares = new Map(meta.season_shares.pm_lags.map((d) => [d.season, d]));
const summary = SEASONS.map((s) => {
  const v = obs.filter((d) => d.season === s);
  const sh = shares.get(s);
  return {season: SEASON_LABEL(s), days: v.length, mean_pm25: d3.mean(v, (d) => d.pm25), severe_days: v.filter((d) => d.pm25 > 250).length,
    very_poor_or_worse: v.filter((d) => d.pm25 > 120).length, fire_share: sh ? `${sh.share.v}% (${sh.share.lo}–${sh.share.hi})` : "–",
    fire_detections: totals.find((t) => t.s === String(s))?.n};
});
display(Inputs.table(summary, {select: false, format: {mean_pm25: (v) => num(v), fire_detections: (v) => v?.toLocaleString("en")}}));
```
