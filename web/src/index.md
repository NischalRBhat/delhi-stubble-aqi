---
title: The story
---

```js
import {palette, watchCB, getParam, setParam, fmtDay, fmtShort, pct, num, iso, toDate, NAQI, naqiName, SEASON_LABEL} from "./components/theme.js";
import {vizBlock, legend, naqiLegend, scrollSteps} from "./components/ui.js";
const cb = Generators.observe(watchCB);
```

```js
const meta = FileAttachment("data/meta.json").json();
const attribution = FileAttachment("data/attribution.csv").csv({typed: true});
const firesState = FileAttachment("data/fires_state_daily.csv").csv({typed: true});
```

```js
const C = palette(dark, cb);
const shares = meta.season_shares.pm_lags;
const high = shares.filter((d) => [2018, 2020, 2021].includes(d.season));
const low = shares.filter((d) => [2019, 2025].includes(d.season));
const range = (a) => `${d3.min(a, (d) => d.share.v)}–${d3.max(a, (d) => d.share.v)}%`;
```

# How much of Delhi's autumn smog comes from crop fires?

Every October and November, Delhi's air turns hazardous. In the same weeks, rice-stubble fires
burn across Punjab and Haryana. This site uses satellite fire detections, air-quality monitors,
weather data and machine learning to separate the two, and to forecast bad-air days 1–3 days
ahead, with honest uncertainty.

<div class="hero-stats">
  <div class="stat"><div class="value fire">${range(high)}</div><div class="label">of season PM2.5 associated with fires in the high-fire years 2018, 2020 and 2021 (a cautious lower bound)</div></div>
  <div class="stat"><div class="value fire">${range(low)}</div><div class="label">in the lower-fire seasons 2019 and 2025</div></div>
  <div class="stat"><div class="value model">2–15%</div><div class="label">forecast improvement over "tomorrow = today" on the locked 2025 holdout (13–29% in cross-validation)</div></div>
</div>

```js
const seasonInput = Inputs.select([2018, 2019, 2020, 2021, 2025, 2026], {label: "Season", value: +getParam("season", 2021), format: SEASON_LABEL});
const season = view(seasonInput);
```

```js
setParam("season", season);
const days = attribution
  .filter((d) => d.variant === "pm_lags" && d.season === season)
  .map((d) => ({...d, rest: Math.max(0, d.pm25_pred - d.fire_ugm3)}))
  .sort((a, b) => a.date - b.date);
const fires = d3.rollups(
  firesState.filter((d) => (d.state === "Punjab" || d.state === "Haryana") && d.date.getUTCFullYear() === season),
  (v) => d3.sum(v, (d) => d.n), (d) => +d.date
).map(([t, n]) => ({date: new Date(t), n})).sort((a, b) => a.date - b.date);
// data-driven story windows: the fire peak = days where the 7-day mean is >= half its maximum
const roll = fires.map((d, i) => ({...d, m: d3.mean(fires.slice(Math.max(0, i - 3), i + 4), (x) => x.n)}));
const maxM = d3.max(roll, (d) => d.m) ?? 0;
const peakDays = roll.filter((d) => d.m >= maxM / 2);
const peakStart = peakDays[0]?.date, peakEnd = peakDays.at(-1)?.date;
const first = days[0]?.date, last = days.at(-1)?.date;
const inRange = (a, b) => days.filter((d) => d.date >= a && d.date <= b);
const before = peakStart ? inRange(first, new Date(+peakStart - 864e5)) : [];
const during = peakStart ? inRange(peakStart, peakEnd) : [];
const after = peakEnd ? inRange(new Date(+peakEnd + 864e5), last) : [];
const share = (a) => d3.sum(a, (d) => d.fire_ugm3) / d3.sum(a, (d) => d.pm25_pred);
const worst = d3.greatest(days, (d) => d.pm25_obs);
const topShare = d3.greatest(days, (d) => d.stubble_share);
const s = shares.find((d) => d.season === season);
const severeDays = days.filter((d) => d.pm25_obs > 250).length;
```

```js
const step = Mutable(0);
const setStep = (i) => (step.value = i);
```

<div class="story" id="story">
<div class="story-steps">
  <div class="story-step active" data-step="0"><div>
    <h3>${SEASON_LABEL(season)}: the whole season</h3>
    <p>Each bar of colour is one day of Delhi's PM2.5 (the city-wide median of the monitors).
    The model splits it into an estimated <b style="color:${C.fire}">fire part</b> and
    <b style="color:${C.model}">everything else</b>: traffic, industry, dust, local burning, and
    the weather that traps them. Dots are what was measured.</p>
    <p>Over the season, about <b>${s ? `${s.share.v}%` : "–"}</b> of PM2.5 is associated with the
    fires (range ${s ? `${s.share.lo}–${s.share.hi}%` : "–"}). ${severeDays} days were "Severe"
    (over 250 µg/m³).</p>
  </div></div>
  <div class="story-step" data-step="1"><div>
    <h3>Before the fire peak</h3>
    <p>${before.length ? `Until ${fmtShort(new Date(+peakStart - 864e5))}` : "Early in the season"},
    fires are still few. PM2.5 starts to rise anyway as nights cool and winds weaken. The fire part
    is about <b>${pct(share(before))}</b>.</p>
  </div></div>
  <div class="story-step" data-step="2"><div>
    <h3>The fire peak</h3>
    <p>From ${peakStart ? fmtShort(peakStart) : "–"} to ${peakEnd ? fmtShort(peakEnd) : "–"},
    satellites detect the most fires in Punjab and Haryana (lower panel). When winds blow from the
    north-west, smoke reaches Delhi. The fire part rises to about <b>${pct(share(during))}</b> of
    PM2.5 in these weeks, and up to <b>${pct(topShare?.stubble_share)}</b> on
    ${topShare ? fmtShort(topShare.date) : "–"}.</p>
  </div></div>
  <div class="story-step" data-step="3"><div>
    <h3>After the fires</h3>
    <p>Fires fade, but the air does not clean up: cold, still nights keep pollution close to the
    ground. The fire part falls to about <b>${pct(share(after))}</b>. The worst measured day was
    ${worst ? `${fmtDay(worst.date)} at ${num(worst.pm25_obs)} µg/m³` : "–"}.</p>
  </div></div>
  <div class="story-step" data-step="4"><div>
    <h3>Season by season</h3>
    <p>High-fire years (2018, 2020, 2021) show about a fifth of season PM2.5 associated with fires.
    In 2019 and 2025 it was lower. In 2025–26 satellites saw about 80% fewer fires than in
    2018–21, yet PM2.5 stayed high.</p>
    <p class="small muted">These are lower bounds: the model also uses yesterday's PM2.5, so smoke
    that arrived earlier is partly credited to "yesterday".</p>
  </div></div>
  <div class="story-step" data-step="5"><div>
    <h3>Can we see it coming?</h3>
    <p>A forecast model predicts PM2.5 1–3 days ahead. It looked strong in cross-validation, but
    on the locked 2025 season its gain over "tomorrow = today" shrank to 2–15%. The
    <a href="./forecasts">Forecast lab</a> shows why, and <a href="./today">Today</a> shows the
    latest forecast.</p>
  </div></div>
</div>
<div class="story-graphic">${storyGraphic}</div>
</div>

```js
{
  const el = document.getElementById("story");
  const stop = scrollSteps(el, setStep);
  invalidation.then(stop);
}
```

```js
const windows = [[first, last], [first, peakStart ? new Date(+peakStart - 864e5) : first], [peakStart, peakEnd], [peakEnd ? new Date(+peakEnd + 864e5) : last, last]];
const storyWidth = Math.min(width, 760);
const storyGraphic = step >= 4 ? seasonBars() : seasonChart(windows[step] ?? windows[0]);

function seasonChart([a, b]) {
  const hl = step > 0 && a && b ? [{a, b}] : [];
  const top = Plot.plot({
    width: storyWidth, height: width < 500 ? 190 : 300, marginLeft: 48,
    x: {type: "utc", label: null},
    y: {label: "PM2.5 (µg/m³)", grid: true, nice: true},
    marks: [
      Plot.rect(hl, {x1: "a", x2: "b", y1: 0, y2: d3.max(days, (d) => Math.max(d.pm25_obs ?? 0, d.pm25_pred)) * 1.05, fill: C.fire, fillOpacity: 0.07}),
      Plot.areaY(days, {x: "date", y: "rest", fill: C.model, fillOpacity: 0.75, curve: "step"}),
      Plot.areaY(days, {x: "date", y1: "rest", y2: (d) => d.rest + d.fire_ugm3, fill: C.fire, fillOpacity: 0.9, curve: "step"}),
      Plot.dot(days, {x: "date", y: "pm25_obs", r: 2, fill: C.ink}),
      Plot.ruleY([250], {stroke: C.muted, strokeDasharray: "4,3"}),
      Plot.text([{y: 250}], {x: days[0]?.date, y: "y", text: () => "Severe (250)", dy: -6, textAnchor: "start", fill: C.muted, fontSize: 10}),
      Plot.tip(days, Plot.pointerX({x: "date", y: "pm25_obs", title: (d) => `${fmtDay(d.date)}\nMeasured: ${num(d.pm25_obs)} µg/m³ (${naqiName(d.pm25_obs)})\nModel: ${num(d.pm25_pred)}\nFire part: ${num(d.fire_ugm3)} (${pct(d.stubble_share)})`}))
    ]
  });
  const bottom = Plot.plot({
    width: storyWidth, height: width < 500 ? 80 : 110, marginLeft: 48,
    x: {type: "utc", label: null, domain: d3.extent(days, (d) => d.date)},
    y: {label: "Fires/day", grid: true, ticks: 3},
    marks: [
      Plot.rect(hl, {x1: "a", x2: "b", y1: 0, y2: d3.max(fires, (d) => d.n) || 1, fill: C.fire, fillOpacity: 0.07}),
      Plot.rectY(fires.filter((d) => d.date >= days[0]?.date && d.date <= days.at(-1)?.date), {x: "date", y: "n", interval: "day", fill: C.fire, inset: 0.5}),
      Plot.tip(fires, Plot.pointerX({x: "date", y: "n", title: (d) => `${fmtDay(d.date)}\n${d.n} fire detections (Punjab + Haryana)`}))
    ]
  });
  return vizBlock(
    html`<div>${legend([{label: "Everything else", color: C.model, kind: "area"}, {label: "Fire part (model)", color: C.fire, kind: "area"}, {label: "Measured PM2.5", color: C.ink, kind: "dot"}])}${top}${bottom}</div>`,
    days.map((d) => ({date: iso(d.date), measured: d.pm25_obs, model: d.pm25_pred, fire_part: d.fire_ugm3, fire_share: d.stubble_share})),
    {name: `season_${season}`, caption: "Satellite fire detections: VIIRS NOAA-20, Punjab and Haryana."}
  );
}

function seasonBars() {
  const rows = shares.map((d) => ({season: String(d.season), share: d.share.v, lo: d.share.lo, hi: d.share.hi}));
  const chart = Plot.plot({
    width: storyWidth, height: width < 500 ? 220 : 320, marginLeft: 48,
    x: {label: null, domain: rows.map((d) => d.season)},
    y: {label: "Fire share of season PM2.5 (%)", grid: true, domain: [0, 30]},
    marks: [
      Plot.barY(rows, {x: "season", y: "share", fill: (d) => (d.season === String(season) ? C.fire : C.model), fillOpacity: (d) => (d.season === String(season) ? 1 : 0.55), rx: 4, insetLeft: 12, insetRight: 12}),
      Plot.ruleX(rows, {x: "season", y1: "lo", y2: "hi", stroke: C.ink, strokeWidth: 1.5}),
      Plot.text(rows, {x: "season", y: "hi", text: (d) => `${d.share}%`, dy: -8, fill: C.ink, fontWeight: 600}),
      Plot.tip(rows, Plot.pointerX({x: "season", y: "share", title: (d) => `${d.season}: ${d.share}% (90% band ${d.lo}–${d.hi}%)`}))
    ]
  });
  return vizBlock(chart, rows, {name: "season_shares", caption: "Lines show the 90% bands from refitting with one season left out. Read them as ±3 points on top (ADR-012)."});
}
```

---

## Explore

- **[Season replay](./replay)**: watch fires, wind and Delhi's PM2.5 move together, day by day.
- **[Explain a day](./day)**: pick any day and see what drove its PM2.5.
- **[Compare seasons](./compare)**: every season side by side.
- **[Forecast lab](./forecasts)**: how good the forecasts really are.
- **[What-if](./what-if)**: what if there were fewer fires?
- **[Weather](./weather)**: wind, mixing height and the lag between fires and smog.
- **[Methods & data](./methods)**: how it works, the validity checks, and downloads.
