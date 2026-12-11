---
title: What-if
---

```js
import {palette, watchCB, getParam, setParam, fmtDay, num, pct, iso, SEASON_LABEL} from "./components/theme.js";
import {vizBlock, legend, labelRange} from "./components/ui.js";
const cb = Generators.observe(watchCB);
const whatif = FileAttachment("data/whatif.csv").csv({typed: true});
const attribution = FileAttachment("data/attribution.csv").csv({typed: true});
```

# What if there were fewer fires?

Move the slider to reduce every fire input of the model by a percentage, from the actual
detections towards an early-September "no burning" level, and see how Delhi's estimated PM2.5
changes. This is a **model scenario under its assumptions**, not a prediction of what any
policy would achieve.

```js
const season = view(Inputs.select([2018, 2019, 2020, 2021, 2025, 2026], {label: "Season", value: +getParam("season", 2021), format: SEASON_LABEL}));
const reduction = view(labelRange(Inputs.range([0, 100], {label: "Fewer fires (%)", step: 10, value: +getParam("cut", 50)})));
```

```js
setParam("season", season); setParam("cut", reduction);
const C = palette(dark, cb);
const obsBy = new Map(attribution.filter((d) => d.variant === "pm_lags").map((d) => [+d.date, d.pm25_obs]));
const inSeason = (d) => d.date.getUTCFullYear() === season;
const all = whatif.filter(inSeason);
const cur = all.filter((d) => d.reduction_pct === reduction).sort((a, b) => a.date - b.date).map((d) => ({...d, obs: obsBy.get(+d.date)}));
const count = (rows, col, thr) => rows.filter((d) => d[col] > thr).length;
const meanPred = d3.mean(cur, (d) => d.pm25_pred), meanScen = d3.mean(cur, (d) => d.pm25_scenario);
```

<div class="hero-stats">
  <div class="stat"><div class="label">Severe days (> 250), model</div><div class="value">${count(cur, "pm25_pred", 250)} → <span style="color:${C.nofire}">${count(cur, "pm25_scenario", 250)}</span></div><div class="label">with ${reduction}% fewer fires</div></div>
  <div class="stat"><div class="label">Very Poor or worse (> 120), model</div><div class="value">${count(cur, "pm25_pred", 120)} → <span style="color:${C.nofire}">${count(cur, "pm25_scenario", 120)}</span></div><div class="label">days in the season window</div></div>
  <div class="stat"><div class="label">Season mean PM2.5</div><div class="value">${num(meanPred)} → <span style="color:${C.nofire}">${num(meanScen)}</span></div><div class="label">µg/m³ (${pct((meanScen - meanPred) / meanPred)})</div></div>
</div>

```js
display(vizBlock(html`<div>${legend([{label: "Measured", color: C.ink, kind: "dot"}, {label: "Model, actual fires", color: C.model}, {label: `Model, ${reduction}% fewer fires`, color: C.nofire}])}${Plot.plot({
  width, height: 360, marginLeft: 48,
  x: {type: "utc", label: null}, y: {label: "PM2.5 (µg/m³)", grid: true, zero: true},
  marks: [
    Plot.areaY(cur, {x: "date", y1: "pm25_scenario", y2: "pm25_pred", fill: C.fire, fillOpacity: 0.25, curve: "step"}),
    Plot.line(cur, {x: "date", y: "pm25_pred", stroke: C.model, strokeWidth: 2, curve: "step"}),
    Plot.line(cur, {x: "date", y: "pm25_scenario", stroke: C.nofire, strokeWidth: 2, curve: "step"}),
    Plot.dot(cur, {x: "date", y: "obs", fill: C.ink, r: 2}),
    Plot.ruleY([250], {stroke: C.muted, strokeDasharray: "4,3"}),
    Plot.tip(cur, Plot.pointerX({x: "date", y: "pm25_pred", title: (d) => `${fmtDay(d.date)}\nMeasured ${num(d.obs)}\nModel ${num(d.pm25_pred)}\n${reduction}% fewer fires: ${num(d.pm25_scenario)}`}))
  ]
})}</div>`, cur.map((d) => ({date: iso(d.date), measured: d.obs, model: d.pm25_pred, scenario: d.pm25_scenario, reduction_pct: reduction})), {name: `whatif_${season}_${reduction}`, caption: "Orange band: the PM2.5 the scenario removes."}));
```

## The whole range at once

```js
const curve = d3.range(0, 101, 10).map((p) => { const r = all.filter((d) => d.reduction_pct === p); return {p, severe: count(r, "pm25_scenario", 250), verypoor: count(r, "pm25_scenario", 120)}; });
display(vizBlock(Plot.plot({
  width: Math.min(width, 640), height: 260, marginLeft: 48,
  x: {label: "Fewer fires (%)", grid: true}, y: {label: "Days in the season", grid: true, zero: true},
  marks: [
    Plot.line(curve, {x: "p", y: "verypoor", stroke: C.model, strokeWidth: 2, marker: "circle"}),
    Plot.line(curve, {x: "p", y: "severe", stroke: C.fire, strokeWidth: 2, marker: "circle"}),
    Plot.ruleX([reduction], {stroke: C.muted, strokeDasharray: "4,3"}),
    Plot.text(curve.slice(-1), {x: "p", y: "verypoor", text: () => "Very Poor or worse", dy: -10, textAnchor: "end", fill: C.ink}),
    Plot.text(curve.slice(-1), {x: "p", y: "severe", text: () => "Severe", dy: -10, textAnchor: "end", fill: C.ink})
  ]
}), curve.map((d) => ({fewer_fires_pct: d.p, severe_days: d.severe, very_poor_or_worse_days: d.verypoor})), {name: `whatif_curve_${season}`}));
```

<div class="note-box small">

**How to read this.** The scenario model is the validated attribution nowcast, trained on all
seasons, so past days are in-sample. Recent PM2.5 stays as measured, so the effect is
conservative (a lower bound, like the headline shares). Only the fire-intensity totals are split
by state; the other fire inputs (counts by distance, upwind fire load) combine all states, so a
per-state scenario is not offered. Fire reductions are applied to every fire
input in proportion; real-world changes could differ in timing and place.

</div>
