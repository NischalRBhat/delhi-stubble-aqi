---
title: Weather
---

```js
import {palette, watchCB, getParam, setParam, num, pct, iso, SEASON_LABEL} from "./components/theme.js";
import {vizBlock, legend} from "./components/ui.js";
const cb = Generators.observe(watchCB);
const pathWind = FileAttachment("data/path_wind.csv").csv({typed: true});
const drivers = FileAttachment("data/drivers_daily.csv").csv({typed: true});
const observed = FileAttachment("data/observed.csv").csv({typed: true});
```

# Weather: the other half of the story

Smoke from Punjab only reaches Delhi when the wind carries it, and pollution only builds up when
the air cannot mix and disperse. This page looks at the wind, the mixing height and the delay
between fires and Delhi's PM2.5.

```js
const C = palette(dark, cb);
const season = view(Inputs.select([2018, 2019, 2020, 2021, 2025, 2026], {label: "Season", value: +getParam("season", 2021), format: SEASON_LABEL}));
```

## Where the wind comes from (Oct–Nov)

```js
setParam("season", season);
const SECTORS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
const SPEEDS = [{lo: 0, hi: 2, label: "< 2 m/s"}, {lo: 2, hi: 4, label: "2–4 m/s"}, {lo: 4, hi: 6, label: "4–6 m/s"}, {lo: 6, hi: Infinity, label: "≥ 6 m/s"}];
const BLUES = ["#84b9f3", "#519ced", "#2370cd", "#0f4a96"];
const winds = pathWind.filter((d) => d.season === season && [9, 10].includes(d.date.getUTCMonth()))
  .map((d) => { const from = ((Math.atan2(-d.u100, -d.v100) * 180) / Math.PI + 360) % 360; return {...d, from, speed: Math.hypot(d.u100, d.v100), sector: SECTORS[Math.round(from / 45) % 8]}; });
const roseRows = SECTORS.flatMap((s) => SPEEDS.map((b, j) => ({sector: s, band: b.label, j, n: winds.filter((w) => w.sector === s && w.speed >= b.lo && w.speed < b.hi).length})));
```

```js
function rose(rows, size) {
  const r = size / 2 - 30, total = d3.sum(rows, (d) => d.n) || 1;
  const maxStack = d3.max(SECTORS, (s) => d3.sum(rows.filter((d) => d.sector === s), (d) => d.n)) || 1;
  const rad = d3.scaleSqrt().domain([0, maxStack]).range([0, r]);
  const arc = d3.arc().padAngle(0.03).cornerRadius(3);
  const svg = d3.create("svg").attr("width", size).attr("height", size).attr("viewBox", [-size / 2, -size / 2, size, size]).attr("role", "img").attr("aria-label", "Wind rose");
  for (const t of rad.ticks(3).slice(1)) {
    svg.append("circle").attr("r", rad(t)).attr("fill", "none").attr("stroke", C.grid);
    svg.append("text").attr("y", -rad(t)).attr("dy", -2).attr("font-size", 10).attr("fill", C.muted).attr("text-anchor", "middle").text(`${Math.round((100 * t) / total)}%`);
  }
  SECTORS.forEach((s, i) => {
    let acc = 0;
    const a0 = ((i - 0.5) * Math.PI) / 4, a1 = ((i + 0.5) * Math.PI) / 4;
    for (const d of rows.filter((x) => x.sector === s)) {
      if (!d.n) continue;
      svg.append("path").attr("d", arc({innerRadius: rad(acc), outerRadius: rad(acc + d.n), startAngle: a0, endAngle: a1})).attr("fill", BLUES[d.j])
        .append("title").text(`From ${s}, ${d.band}: ${d.n} days (${Math.round((100 * d.n) / total)}%)`);
      acc += d.n;
    }
    const ang = (i * Math.PI) / 4;
    svg.append("text").attr("x", Math.sin(ang) * (r + 16)).attr("y", -Math.cos(ang) * (r + 16)).attr("dy", "0.35em").attr("text-anchor", "middle").attr("font-size", 12).attr("font-weight", s === "NW" ? 700 : 400).attr("fill", C.ink).text(s);
  });
  return svg.node();
}
const nwShare = winds.length ? winds.filter((w) => ["NW", "W", "N"].includes(w.sector)).length / winds.length : null;
display(vizBlock(html`<div style="display:flex;flex-wrap:wrap;gap:2rem;align-items:center">${rose(roseRows, Math.min(width, 380))}<div>
  ${legend(SPEEDS.map((b, j) => ({label: b.label, color: BLUES[j], kind: "area"})))}
  <p>In ${season}, the wind at 100 m along the path to Delhi came from the west, north-west or
  north on <b>${pct(nwShare)}</b> of October–November days. That is the direction from the
  Punjab and Haryana fields to Delhi.</p></div></div>`,
  roseRows.map(({sector, band, n}) => ({from: sector, speed: band, days: n})), {name: `wind_rose_${season}`, caption: "Daily mean path wind at 100 m (ERA5 via Open-Meteo), October and November. Direction is where the wind comes from."}));
```

## Mixing height and PM2.5

At night the layer of air that pollution can mix into can shrink to under 100 m. The lower it
is, the more concentrated the pollution.

```js
const obsBy = new Map(observed.map((d) => [+d.date, d.pm25]));
const mix = drivers.filter((d) => d.met_blh_night_min != null && obsBy.get(+d.date) != null).map((d) => ({blh: d.met_blh_night_min, pm: obsBy.get(+d.date), season: d.date.getUTCFullYear()}));
const cuts = [0, 50, 100, 150, 200, 300, 500, 2000];
const binned = d3.pairs(cuts).map(([a, b]) => { const v = mix.filter((d) => d.blh >= a && d.blh < b).map((d) => d.pm).sort(d3.ascending); return {bin: `${a}–${b === 2000 ? "+" : b} m`, n: v.length, median: d3.quantileSorted(v, 0.5), q1: d3.quantileSorted(v, 0.25), q3: d3.quantileSorted(v, 0.75)}; }).filter((d) => d.n >= 5);
display(vizBlock(Plot.plot({
  width: Math.min(width, 760), height: 280, marginLeft: 48,
  x: {label: "Lowest night-time mixing height", domain: binned.map((d) => d.bin)},
  y: {label: "Daily PM2.5 (µg/m³)", grid: true, zero: true},
  marks: [
    Plot.ruleX(binned, {x: "bin", y1: "q1", y2: "q3", stroke: C.model, strokeWidth: 8, strokeOpacity: 0.35}),
    Plot.dot(binned, {x: "bin", y: "median", fill: C.model, r: 6, tip: true, title: (d) => `${d.bin}: median ${num(d.median)} µg/m³ (middle half ${num(d.q1)}–${num(d.q3)}), ${d.n} days`})
  ]
}), binned, {name: "mixing_height_vs_pm25", caption: "All season days 2018–21 and 2025–26. Dot: median; bar: middle half of days."}));
```

## How long does smoke take to arrive?

```js
const pmBy = new Map(observed.map((d) => [iso(d.date), d.pm25]));
const fireBy = new Map(drivers.map((d) => [iso(d.date), d.fire_tw24]));
const rank = (a) => { const s = a.map((v, i) => [v, i]).sort((x, y) => x[0] - y[0]); const r = new Array(a.length); s.forEach(([, i], k) => (r[i] = k)); return r; };
const spearman = (x, y) => { const rx = rank(x), ry = rank(y), mx = d3.mean(rx), my = d3.mean(ry); let c = 0, vx = 0, vy = 0; rx.forEach((v, k) => { c += (v - mx) * (ry[k] - my); vx += (v - mx) ** 2; vy += (ry[k] - my) ** 2; }); return c / Math.sqrt(vx * vy); };
const lags = d3.range(0, 6).map((L) => {
  const pairs = drivers.filter((d) => [9, 10].includes(d.date.getUTCMonth())).map((d) => {
    const t = new Date(+d.date + L * 864e5);
    return [fireBy.get(iso(d.date)), pmBy.get(iso(t))];
  }).filter(([f, p]) => f != null && p != null);
  return {lag: L, rho: pairs.length > 10 ? spearman(pairs.map((p) => p[0]), pairs.map((p) => p[1])) : null, n: pairs.length};
});
display(vizBlock(Plot.plot({
  width: Math.min(width, 640), height: 240, marginLeft: 48,
  x: {label: "Days between the upwind fire load and Delhi's PM2.5", domain: d3.range(0, 6)},
  y: {label: "Rank correlation", grid: true, domain: [0, 1]},
  marks: [
    Plot.barY(lags, {x: "lag", y: "rho", fill: (d) => (d.rho === d3.max(lags, (l) => l.rho) ? C.fire : C.model), rx: 4, insetLeft: 8, insetRight: 8}),
    Plot.text(lags, {x: "lag", y: "rho", text: (d) => num(d.rho, 2), dy: -8, fill: C.ink})
  ]
}), lags, {name: "fire_pm25_lags", caption: "Spearman correlation over October–November days of all seasons with data. Upwind fire load = fires weighted by wind transport towards Delhi (24 h)."}));
```

<p class="note-box small">Correlation is not causation: fires and PM2.5 both rise through the
season as nights get colder. The attribution model controls for weather and season; this chart
only shows which delay lines up best.</p>
