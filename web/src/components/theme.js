// Colour roles and shared helpers (design spec §5; palettes validated 2026-12-11).

export const SERIES = {
  light: {model: "#257de0", fire: "#f47230", nofire: "#00b894", ink: "#191919", muted: "#666666", grid: "#e7e7e7"},
  dark: {model: "#338ced", fire: "#e76624", nofire: "#00a888", ink: "#efefef", muted: "#9c9c9c", grid: "#303030"}
};

export const FIRE_RAMP = {
  light: ["#f0986f", "#e67339", "#cb5a1a", "#af4000", "#942600", "#7a0000"],
  dark: ["#9b3500", "#b24b0a", "#ca602a", "#e27641", "#e99671", "#ffad86"]
};

// Indian NAQI categories for 24-h PM2.5 (µg/m³). Colour is never used alone: every use
// carries the category name (label, legend or tooltip).
export const NAQI = [
  {name: "Good", lo: 0, hi: 30},
  {name: "Satisfactory", lo: 30, hi: 60},
  {name: "Moderate", lo: 60, hi: 90},
  {name: "Poor", lo: 90, hi: 120},
  {name: "Very Poor", lo: 120, hi: 250},
  {name: "Severe", lo: 250, hi: Infinity}
];
const NAQI_COLORS = {
  light: ["#3a9e3f", "#9bc23c", "#e6c200", "#f08c1a", "#d93a2b", "#8c1c1c"],
  dark: ["#3a9e3f", "#9bc23c", "#e6c200", "#f08c1a", "#d93a2b", "#a33030"]
};
// colour-blind-safe alternative: one violet hue, light -> dark (passes the ordinal checks)
const NAQI_CB = {
  light: ["#c2a8f1", "#a986e5", "#8e6ac7", "#734fa9", "#5a358c", "#421a71"],
  dark: ["#674698", "#7b5aae", "#906fc5", "#a584dc", "#b7a0e3", "#ceb6fa"]
};
// text colour that reads on each category fill
const NAQI_TEXT = {
  light: ["#fff", "#0b0b0b", "#0b0b0b", "#0b0b0b", "#fff", "#fff"],
  dark: ["#fff", "#0b0b0b", "#0b0b0b", "#0b0b0b", "#fff", "#fff"]
};
const NAQI_CB_TEXT = {
  light: ["#0b0b0b", "#0b0b0b", "#fff", "#fff", "#fff", "#fff"],
  dark: ["#fff", "#fff", "#0b0b0b", "#0b0b0b", "#0b0b0b", "#0b0b0b"]
};

export function palette(dark, cb) {
  const m = dark ? "dark" : "light";
  const naqi = (cb ? NAQI_CB : NAQI_COLORS)[m];
  const naqiText = (cb ? NAQI_CB_TEXT : NAQI_TEXT)[m];
  return {
    ...SERIES[m],
    fireRamp: FIRE_RAMP[m],
    naqi,
    naqiText,
    naqiScale: {type: "ordinal", domain: NAQI.map((d) => d.name), range: naqi}
  };
}

export function naqiIndex(pm) {
  if (pm == null || Number.isNaN(pm)) return -1;
  return NAQI.findIndex((c) => pm <= c.hi);
}
export function naqiName(pm) {
  const i = naqiIndex(pm);
  return i < 0 ? "No data" : NAQI[i].name;
}

// colour-blind mode is set from the header button; pages observe it with
// const cb = Generators.observe(watchCB);
export function watchCB(notify) {
  const read = () => notify(document.documentElement.dataset.cb === "1");
  read();
  window.addEventListener("cbchange", read);
  return () => window.removeEventListener("cbchange", read);
}

// shared selection in the URL (?season=2021&day=2021-11-05)
export function getParam(name, fallback = null) {
  const v = new URLSearchParams(location.search).get(name);
  return v == null || v === "" ? fallback : v;
}
export function setParam(name, value) {
  const u = new URL(location.href);
  if (value == null || value === "") u.searchParams.delete(name);
  else u.searchParams.set(name, value);
  history.replaceState(null, "", u);
}

export const SEASON_LABEL = (s) => `${s}${s >= 2025 ? (s === 2025 ? " (holdout)" : " (extra test)") : ""}`;

// Dates are UTC midnights throughout (d3.autoType and Plot both use UTC), so a day never
// shifts with the visitor's time zone.
export const toDate = (s) => (s instanceof Date ? s : new Date(`${String(s).slice(0, 10)}T00:00:00Z`));
export const iso = (d) => toDate(d).toISOString().slice(0, 10);
const fmt = (opts) => (d) => toDate(d).toLocaleDateString("en-GB", {timeZone: "UTC", ...opts});
export const fmtDay = fmt({day: "numeric", month: "short", year: "numeric"});
export const fmtShort = fmt({day: "numeric", month: "short"});
export const pct = (x, digits = 0) => (x == null || Number.isNaN(x) ? "–" : `${(100 * x).toFixed(digits)}%`);
export const num = (x, digits = 0) => (x == null || Number.isNaN(x) ? "–" : x.toFixed(digits));

// map a date onto a common "day of season" axis (all seasons in 2000, a leap year) for overlays
export const seasonAxis = (d) => {
  const x = toDate(d);
  return new Date(Date.UTC(2000, x.getUTCMonth(), x.getUTCDate()));
};

// the season windows (15 Sep - 15 Dec)
export const inWindow = (d) => {
  const x = toDate(d);
  const m = x.getUTCMonth() + 1, day = x.getUTCDate();
  return (m === 9 && day >= 15) || m === 10 || m === 11 || (m === 12 && day <= 15);
};

export const addDays = (d, n) => new Date(toDate(d).getTime() + n * 864e5);
