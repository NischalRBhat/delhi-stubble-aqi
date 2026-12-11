// Small UI helpers: chart block with a table view and CSV download, category chip, legend.
import {html} from "npm:htl";
import * as Inputs from "npm:@observablehq/inputs";
import {NAQI} from "./theme.js";

function toCSV(rows) {
  if (!rows.length) return "";
  const cols = Object.keys(rows[0]);
  const esc = (v) => {
    if (v == null) return "";
    if (v instanceof Date) v = v.toISOString().slice(0, 10);
    const s = String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [cols.join(","), ...rows.map((r) => cols.map((c) => esc(r[c])).join(","))].join("\n");
}

// A chart with "Show table" and "Download CSV" controls (every chart has a table view).
export function vizBlock(chart, rows, {name = "data", caption = null, columns = undefined, format = undefined} = {}) {
  const table = Inputs.table(rows, {columns, format, rows: 12, maxWidth: 1200, select: false});
  table.style.display = "none";
  const toggle = html`<button type="button" aria-expanded="false">Show table</button>`;
  toggle.onclick = () => {
    const show = table.style.display === "none";
    table.style.display = show ? "" : "none";
    toggle.textContent = show ? "Hide table" : "Show table";
    toggle.setAttribute("aria-expanded", String(show));
  };
  const dl = html`<button type="button">Download CSV</button>`;
  dl.onclick = () => {
    const blob = new Blob([toCSV(rows)], {type: "text/csv"});
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${name}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  return html`<figure style="max-width:none;margin:0">
    ${chart}
    ${caption ? html`<figcaption>${caption}</figcaption>` : ""}
    <div class="viz-tools">${toggle}${dl}</div>
    ${table}
  </figure>`;
}

export function chip(name, colors) {
  const i = NAQI.findIndex((c) => c.name === name);
  if (i < 0) return html`<span class="chip">${name}</span>`;
  return html`<span class="chip" style="background:${colors.naqi[i]};color:${colors.naqiText[i]}">${name}</span>`;
}

export function naqiLegend(colors) {
  return html`<div class="small" style="display:flex;flex-wrap:wrap;gap:0.35rem;align-items:center">
    <span class="muted">PM2.5 category (µg/m³):</span>
    ${NAQI.map((c, i) => html`<span class="chip" style="background:${colors.naqi[i]};color:${colors.naqiText[i]}">${c.name} ${c.hi === Infinity ? `> ${c.lo}` : `${c.lo}–${c.hi}`}</span>`)}
  </div>`;
}

export function legend(items) {
  // items: [{label, color, kind: "line" | "area" | "dot"}]
  return html`<div class="small" style="display:flex;flex-wrap:wrap;gap:1rem;align-items:center">
    ${items.map(({label, color, kind = "line"}) => {
      const sw = kind === "dot"
        ? html`<svg width="12" height="12" aria-hidden="true"><circle cx="6" cy="6" r="4" fill="${color}"/></svg>`
        : kind === "area"
        ? html`<svg width="16" height="12" aria-hidden="true"><rect width="16" height="12" rx="2" fill="${color}" fill-opacity="0.7"/></svg>`
        : html`<svg width="18" height="12" aria-hidden="true"><line x1="0" x2="18" y1="6" y2="6" stroke="${color}" stroke-width="2.5"/></svg>`;
      return html`<span style="display:inline-flex;gap:0.35rem;align-items:center">${sw}${label}</span>`;
    })}
  </div>`;
}

// Scrollytelling: marks the step nearest the middle of the viewport as active and calls back.
export function scrollSteps(container, onStep) {
  const steps = [...container.querySelectorAll(".story-step")];
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) {
      if (e.isIntersecting) {
        steps.forEach((s) => s.classList.toggle("active", s === e.target));
        onStep(+e.target.dataset.step);
      }
    }
  }, {rootMargin: "-45% 0px -45% 0px"});
  steps.forEach((s) => io.observe(s));
  return () => io.disconnect();
}

// Inputs.range pairs a number box (labelled) with a slider (not labelled); name the slider too.
export function labelRange(input) {
  const label = input.querySelector("label")?.textContent?.trim();
  for (const el of input.querySelectorAll("input[type=range]")) if (label) el.setAttribute("aria-label", label);
  return input;
}
