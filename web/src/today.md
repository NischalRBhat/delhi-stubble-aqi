---
title: Today
---

```js
import {palette, watchCB, fmtDay, fmtShort, num, pct, iso, addDays, naqiName, NAQI} from "./components/theme.js";
import {vizBlock, legend, chip, naqiLegend} from "./components/ui.js";
const cb = Generators.observe(watchCB);
const predictions = FileAttachment("data/predictions.csv").csv({typed: true});
const observed = FileAttachment("data/observed.csv").csv({typed: true});
const flog = FileAttachment("data/forecast_log.csv").csv({typed: true});
const monitoring = FileAttachment("data/monitoring.json").json();
```

```js
const C = palette(dark, cb);
const lastIssue = d3.max(predictions, (d) => d.issue_date);
const latest = predictions.filter((d) => +d.issue_date === +lastIssue).sort((a, b) => a.horizon - b.horizon);
const lastObs = d3.max(observed.filter((d) => d.pm25 != null), (d) => d.date);
// one row per calendar day, so the line breaks where a day has no data
const obsBy = new Map(observed.map((d) => [+d.date, d.pm25]));
const recent = d3.utcDays(addDays(lastObs, -20), addDays(lastObs, 1)).map((t) => ({date: t, pm25: obsBy.get(+t) ?? null}));
```

# Today's forecast

Forecast issued on **${fmtDay(lastIssue)}** at 18:00 IST, for the next three days. The latest
measured day is **${fmtDay(lastObs)}**. This is a research forecast, **not an official
air-quality advisory**.

<div class="day-cards">${latest.map((d) => html`<div class="stat">
  <div class="label">${["Tomorrow", "In 2 days", "In 3 days"][d.horizon - 1]} · ${fmtShort(d.target_date)}</div>
  <div class="value">${num(d.p50)} <span class="small muted">µg/m³</span></div>
  <div style="margin:0.35rem 0">${chip(naqiName(d.p50), C)}</div>
  <div class="label">80% range ${num(d.p10)}–${num(d.p90)} µg/m³<br>
  Chance of a Severe day (> 250): <b>${pct(d.p_severe)}</b>${d.alert ? html` · <b>alert</b>` : ""}</div>
</div>`)}</div>

```js
const fan = Plot.plot({
  width, height: 340, marginLeft: 48,
  x: {type: "utc", label: null},
  y: {label: "PM2.5 (µg/m³)", grid: true, nice: true, zero: true},
  marks: [
    Plot.rect(NAQI.slice(0, 5), {x1: () => recent[0]?.date, x2: () => latest.at(-1)?.target_date, y1: "lo", y2: "hi", fill: (d, i) => C.naqi[i], fillOpacity: 0.08}),
    Plot.areaY(latest, {x: "target_date", y1: "p10", y2: "p90", fill: C.model, fillOpacity: 0.2}),
    Plot.line(latest, {x: "target_date", y: "p50", stroke: C.model, strokeWidth: 2, marker: "circle"}),
    Plot.line(recent, {x: "date", y: "pm25", stroke: C.ink, strokeWidth: 1.5}),
    Plot.dot(recent, {x: "date", y: "pm25", fill: C.ink, r: 2.5}),
    Plot.tip(recent, Plot.pointerX({x: "date", y: "pm25", title: (d) => `${fmtDay(d.date)}\nMeasured ${num(d.pm25)} µg/m³ (${naqiName(d.pm25)})`})),
    Plot.tip(latest, Plot.pointerX({x: "target_date", y: "p50", title: (d) => `${fmtDay(d.target_date)} (${d.horizon} day${d.horizon > 1 ? "s" : ""} ahead)\nForecast ${num(d.p50)} µg/m³ (${naqiName(d.p50)})\n80% range ${num(d.p10)}–${num(d.p90)}`}))
  ]
});
display(vizBlock(html`<div>${legend([{label: "Measured (last 3 weeks)", color: C.ink}, {label: "Forecast (median)", color: C.model}, {label: "80% range", color: C.model, kind: "area"}])}${fan}${naqiLegend(C)}</div>`,
  [...recent.map((d) => ({date: iso(d.date), kind: "measured", pm25: d.pm25})), ...latest.map((d) => ({date: iso(d.target_date), kind: `forecast h${d.horizon}`, pm25: d.p50, p10: d.p10, p90: d.p90}))],
  {name: "today_forecast", caption: "Background bands: NAQI categories for 24-hour PM2.5."}));
```

## Live track record

Forecasts made by the daily refresh are logged as issued and never changed afterwards. Once the
measured value arrives, each one is scored here.

```js
const scored = flog.filter((d) => d.is_live).map((d) => ({...d, measured: obsBy.get(+d.target_date) ?? null}));
const done = scored.filter((d) => d.measured != null);
```

```js
display(done.length
  ? vizBlock(Plot.plot({
      width, height: 260, marginLeft: 48,
      x: {type: "utc", label: null}, y: {label: "PM2.5 (µg/m³)", grid: true},
      color: {legend: true, domain: [1, 2, 3], range: [C.model, C.fire, C.nofire], tickFormat: (h) => `${h} day${h > 1 ? "s" : ""} ahead`},
      marks: [
        Plot.ruleX(done, {x: (d) => new Date(+d.target_date + (d.horizon - 2) * 5 * 3600e3), y1: "p10", y2: "p90", stroke: "horizon", strokeOpacity: 0.5}),
        Plot.dot(done, {x: (d) => new Date(+d.target_date + (d.horizon - 2) * 5 * 3600e3), y: "p50", fill: "horizon", r: 4}),
        Plot.dot(done, {x: "target_date", y: "measured", stroke: C.ink, r: 6, strokeWidth: 1.5}),
        Plot.tip(done, Plot.pointer({x: "target_date", y: "p50", title: (d) => `${fmtDay(d.target_date)}, ${d.horizon} day(s) ahead\nForecast ${num(d.p50)} (${num(d.p10)}–${num(d.p90)})\nMeasured ${num(d.measured)}`}))
      ]}),
    done.map((d) => ({issued: iso(d.issue_date), target: iso(d.target_date), horizon: d.horizon, forecast: d.p50, p10: d.p10, p90: d.p90, measured: d.measured})),
    {name: "live_track_record", caption: "Open circles: measured value. Dots and lines: forecast median and 80% range."})
  : html`<p class="note-box">${scored.length} live forecasts have been issued so far (since ${scored.length ? fmtDay(d3.min(scored, (d) => d.issue_date)) : "–"}). None has a measured value yet; they are scored automatically once the data arrive.</p>`);
```

## Data freshness

```js
display(Inputs.table(monitoring.freshness.map((d) => ({source: d.name.replace("_", " "), "latest data": d.latest_label, "age (hours)": d.age_hours, status: d.stale ? "stale" : "fresh"})), {select: false, maxWidth: 700}));
```

<p class="small muted">Snapshot made ${fmtDay(new Date(monitoring.generated_at))}. The forecast uses
weather forecasts (ECMWF IFS via Open-Meteo) for the days ahead.</p>
