---
title: Forecast lab
---

```js
import {palette, watchCB, getParam, setParam, fmtDay, fmtShort, num, pct, iso, toDate, naqiName} from "./components/theme.js";
import {vizBlock, legend, labelRange} from "./components/ui.js";
const cb = Generators.observe(watchCB);
const fe = FileAttachment("data/forecast_eval.csv").csv({typed: true});
const drivers = FileAttachment("data/drivers_daily.csv").csv({typed: true});
const meta = FileAttachment("data/meta.json").json();
```

# Forecast lab

Every evening at 18:00 IST the model forecasts Delhi's daily PM2.5 for the next 1, 2 and 3 days.
Here you can check how good those forecasts were, against two simple baselines:
**persistence** ("tomorrow equals today") and **climatology** (the typical value for that date).

<p class="note-box small">2018–2021 were used for development (leave-one-season-out
cross-validation). <b>2025 was locked away and evaluated once</b>, at the end. 2026 is an extra
test. Nothing on this page was tuned on 2025 or 2026.</p>

```js
const C = palette(dark, cb);
const MODELS = [
  {key: "lightgbm", label: "LightGBM (model)", color: C.model, symbol: "circle"},
  {key: "persistence", label: "Persistence", color: C.muted, symbol: "square"},
  {key: "climatology", label: "Climatology", color: C.ink, symbol: "triangle"}
];
const mae = (rows, col) => d3.mean(rows, (d) => Math.abs(d[col] - d.y));
const reported = fe.filter((d) => d.in_report);
const skillRows = [
  ...[1, 2, 3].flatMap((h) => ["lightgbm", "persistence"].map((m) => ({test: "2018–21 (cross-validation)", h, model: m, mae: meta.loso_mae[m][h]}))),
  ...[2025, 2026].flatMap((s) => [1, 2, 3].flatMap((h) => MODELS.map(({key}) => ({test: s === 2025 ? "2025 (locked holdout)" : "2026 (extra test)", h, model: key, mae: mae(reported.filter((d) => d.season === s && d.horizon === h), key === "lightgbm" ? "p50" : key)}))))
];
```

## Accuracy against the baselines

```js
display(vizBlock(html`<div>${legend(MODELS.map((m) => ({label: m.label, color: m.color, kind: "dot"})))}${Plot.plot({
  width, height: 250, marginLeft: 170,
  x: {label: "Mean absolute error (µg/m³) — lower is better", grid: true, zero: true},
  y: {label: null, domain: ["2018–21 (cross-validation)", "2025 (locked holdout)", "2026 (extra test)"]},
  fx: {label: null, tickFormat: (h) => `${h} day${h > 1 ? "s" : ""} ahead`},
  marks: [
    Plot.ruleY(["2018–21 (cross-validation)", "2025 (locked holdout)", "2026 (extra test)"], {stroke: C.grid}),
    Plot.dot(skillRows, {x: "mae", y: "test", fx: "h", fill: (d) => MODELS.find((m) => m.key === d.model).color, symbol: (d) => MODELS.find((m) => m.key === d.model).symbol, r: 6, tip: true, title: (d) => `${d.test}, ${d.h} day(s) ahead\n${MODELS.find((m) => m.key === d.model).label}: MAE ${num(d.mae, 1)} µg/m³`})
  ]
})}</div>`, skillRows.map((d) => ({test: d.test, horizon: d.h, model: d.model, mae: +d.mae.toFixed(1)})), {name: "forecast_skill", caption: "Cross-validation rows are the published pooled values (no climatology row stored per fold). 2026 is scored up to 30 Nov, as in the published report."}));
```

```js
const season = view(Inputs.radio([2025, 2026], {label: "Season", value: +getParam("fseason", 2025) === 2026 ? 2026 : 2025, format: (s) => (s === 2025 ? "2025 holdout" : "2026 extra test")}));
const horizon = view(Inputs.radio([1, 2, 3], {label: "Days ahead", value: 1}));
```

```js
setParam("fseason", season);
const sel = fe.filter((d) => d.season === season && d.horizon === horizon).sort((a, b) => a.target_date - b.target_date);
const newDays = sel.filter((d) => !d.in_report).length;
```

## The forecasts, day by day

```js
const fan = Plot.plot({
  width, height: 340, marginLeft: 48,
  x: {type: "utc", label: null}, y: {label: "PM2.5 (µg/m³)", grid: true, zero: true},
  marks: [
    Plot.areaY(sel, {x: "target_date", y1: "p10", y2: "p90", fill: C.model, fillOpacity: 0.18, curve: "step"}),
    Plot.line(sel, {x: "target_date", y: "p50", stroke: C.model, strokeWidth: 2, curve: "step"}),
    Plot.line(sel, {x: "target_date", y: "persistence", stroke: C.muted, strokeWidth: 1.2, strokeDasharray: "3,3", curve: "step"}),
    Plot.dot(sel, {x: "target_date", y: "y", fill: C.ink, r: 2.5}),
    Plot.ruleY([250], {stroke: C.muted, strokeDasharray: "4,3"}),
    Plot.tip(sel, Plot.pointerX({x: "target_date", y: "y", title: (d) => `${fmtDay(d.target_date)} (issued ${fmtShort(d.issue_date)})\nMeasured ${num(d.y)} (${naqiName(d.y)})\nForecast ${num(d.p50)} (80%: ${num(d.p10)}–${num(d.p90)})\nPersistence ${num(d.persistence)}${d.in_report ? "" : "\n(after the published evaluation)"}\nClick to see how this forecast evolved`}))
  ]
});
display(vizBlock(html`<div>${legend([{label: "Measured", color: C.ink, kind: "dot"}, {label: "Forecast (median)", color: C.model}, {label: "80% range", color: C.model, kind: "area"}, {label: "Persistence", color: C.muted}])}${fan}</div>`,
  sel.map((d) => ({issued: iso(d.issue_date), target: iso(d.target_date), measured: d.y, forecast: d.p50, p10: d.p10, p90: d.p90, persistence: d.persistence, climatology: d.climatology, in_published_report: d.in_report})),
  {name: `forecasts_${season}_h${horizon}`, caption: newDays ? `${newDays} day(s) after 30 Nov are newer than the published evaluation and are included here.` : null}));
```

```js
const fixedTarget = Mutable(null);
const clickTarget = (d) => (fixedTarget.value = d);
```

```js
fan.addEventListener("click", () => { if (fan.value) clickTarget(fan.value.target_date); });
```

```js
const target = fixedTarget ?? d3.greatest(sel, (d) => d.y)?.target_date;
const evo = fe.filter((d) => d.season === season && +d.target_date === +target).sort((a, b) => b.horizon - a.horizon);
const yObs = evo[0]?.y;
```

### How one day's forecast changed as it got closer: ${target ? fmtDay(target) : "–"}

<p class="small muted">Click a day in the chart above to choose it (default: the season's worst day).</p>

```js
display(vizBlock(Plot.plot({
  width: Math.min(width, 640), height: 220, marginLeft: 110,
  x: {label: "PM2.5 (µg/m³)", grid: true, zero: true},
  y: {label: null, domain: [3, 2, 1], tickFormat: (h) => `${h} day${h > 1 ? "s" : ""} before`},
  marks: [
    Plot.ruleY(evo, {y: "horizon", x1: "p10", x2: "p90", stroke: C.model, strokeWidth: 6, strokeOpacity: 0.3}),
    Plot.dot(evo, {y: "horizon", x: "p50", fill: C.model, r: 6}),
    Plot.ruleX(yObs != null ? [yObs] : [], {stroke: C.ink, strokeWidth: 2}),
    Plot.text(yObs != null ? [yObs] : [], {x: (d) => d, text: (d) => `measured ${num(d)}`, frameAnchor: "top", dy: -2, dx: 4, textAnchor: "start", fill: C.ink})
  ]
}), evo.map((d) => ({days_before: d.horizon, forecast: d.p50, p10: d.p10, p90: d.p90, measured: d.y})), {name: `evolution_${target ? iso(target) : ""}`}));
```

## Are the ranges honest?

```js
const cov = [1, 2, 3].flatMap((h) => [2025, 2026].map((s) => { const r = reported.filter((d) => d.season === s && d.horizon === h); return {h, s: String(s), coverage: d3.mean(r, (d) => +(d.y >= d.p10 && d.y <= d.p90))}; }));
display(vizBlock(Plot.plot({
  width: Math.min(width, 640), height: 240, marginLeft: 48,
  x: {label: null, domain: ["2025", "2026"]}, fx: {label: null, tickFormat: (h) => `${h} day${h > 1 ? "s" : ""} ahead`},
  y: {label: "Days inside the 80% range", grid: true, domain: [0, 1], tickFormat: "%"},
  marks: [
    Plot.barY(cov, {x: "s", y: "coverage", fx: "h", fill: C.model, rx: 4, insetLeft: 6, insetRight: 6}),
    Plot.ruleY([0.8], {stroke: C.ink, strokeDasharray: "4,3"}),
    Plot.text(cov, {x: "s", y: "coverage", fx: "h", text: (d) => pct(d.coverage), dy: -8, fill: C.ink})
  ]
}), cov.map((d) => ({horizon: d.h, season: d.s, coverage: d.coverage})), {name: "interval_coverage", caption: "An honest 80% range should contain the measured value on about 80% of days (dashed line)."}));
```

## Severe-day alerts: try the threshold

The model gives each day a probability of being "Severe" (over 250 µg/m³). An alert is raised
when it passes a threshold. The published threshold was fixed on the development seasons; move
the slider to see the trade-off between catching Severe days and false alarms.

```js
const thr = view(labelRange(Inputs.range([0.05, 0.95], {label: "Alert when P(Severe) ≥", step: 0.05, value: 0.3})));
```

```js
const r = reported.filter((d) => d.season === season && d.horizon === horizon);
const tp = r.filter((d) => d.p_severe >= thr && d.y > 250).length, fp = r.filter((d) => d.p_severe >= thr && d.y <= 250).length;
const fn = r.filter((d) => d.p_severe < thr && d.y > 250).length, tn = r.filter((d) => d.p_severe < thr && d.y <= 250).length;
const cm = [
  {pred: "Alert", obs: "Severe day", n: tp, label: "caught"}, {pred: "Alert", obs: "Not severe", n: fp, label: "false alarm"},
  {pred: "No alert", obs: "Severe day", n: fn, label: "missed"}, {pred: "No alert", obs: "Not severe", n: tn, label: "correct quiet"}
];
display(html`<div style="display:grid;grid-template-columns:${width > 700 ? "auto 1fr" : "1fr"};gap:1.5rem;align-items:center">
  ${Plot.plot({width: 340, height: 220, marginLeft: 80, x: {label: "Measured", domain: ["Severe day", "Not severe"]}, y: {label: null, domain: ["Alert", "No alert"]},
    color: {type: "linear", range: [dark ? "#1d2633" : "#eef4fc", C.model]},
    marks: [Plot.cell(cm, {x: "obs", y: "pred", fill: "n", inset: 2, rx: 6}), Plot.text(cm, {x: "obs", y: "pred", text: (d) => `${d.n}\n${d.label}`, fill: (d) => (d.n > d3.max(cm, (c) => c.n) / 2 ? "white" : C.ink), fontSize: 13, lineHeight: 1.2})]})}
  <dl class="kv">
    <dt>Severe days</dt><dd>${tp + fn}</dd>
    <dt>Caught (recall)</dt><dd>${tp + fn ? pct(tp / (tp + fn)) : "–"}</dd>
    <dt>Alerts that were right (precision)</dt><dd>${tp + fp ? pct(tp / (tp + fp)) : "–"}</dd>
    <dt>Published alerts on these days</dt><dd>${r.filter((d) => d.alert).length}</dd>
  </dl>
</div>`);
```

## Where the forecasts go wrong

```js
const drv = new Map(drivers.map((d) => [+d.date, d]));
const err = r.map((d) => ({...d, err: d.p50 - d.y, perr: d.persistence - d.y, nw: drv.get(+d.target_date)?.path_nw_share, mix: drv.get(+d.target_date)?.met_blh_night_min})).filter((d) => d.nw != null);
const bin = (v, cuts, labels) => labels[cuts.findIndex((c) => v <= c)] ?? labels.at(-1);
const byNW = d3.rollups(err, (v) => ({model: d3.mean(v, (d) => Math.abs(d.err)), persistence: d3.mean(v, (d) => Math.abs(d.perr)), n: v.length}), (d) => bin(d.nw, [0.33, 0.66], ["mostly not NW", "mixed", "mostly NW"]))
  .flatMap(([k, v]) => [{bin: k, model: "LightGBM", mae: v.model, n: v.n}, {bin: k, model: "Persistence", mae: v.persistence, n: v.n}]);
display(vizBlock(Plot.plot({
  width: Math.min(width, 640), height: 240, marginLeft: 48,
  fx: {label: "Path wind on the target day (share of hours from the north-west)", domain: ["mostly not NW", "mixed", "mostly NW"]},
  x: {axis: null, domain: ["LightGBM", "Persistence"]},
  y: {label: "MAE (µg/m³)", grid: true},
  marks: [
    Plot.barY(byNW, {fx: "bin", x: "model", y: "mae", fill: (d) => (d.model === "LightGBM" ? C.model : C.muted), rx: 3, insetLeft: 4, insetRight: 4, tip: true, title: (d) => `${d.model}: MAE ${num(d.mae, 1)} on ${d.n} days`})
  ]
}), byNW.map((d) => ({wind: d.bin, model: d.model, mae: d.mae, days: d.n})), {name: "errors_by_wind", caption: "Blue: LightGBM. Grey: persistence. Selected season and horizon."}));
```
