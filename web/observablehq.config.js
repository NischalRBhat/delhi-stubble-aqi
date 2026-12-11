// Dashboard v2 (PLAN Phase 10, ADR-013). Static site built from the derived-data snapshot.
// Visitors' browsers make no third-party requests: npm imports are self-hosted at build time,
// maps use local GeoJSON, fonts are the system UI font, and there is no analytics.

const credits = `Fire data: NASA FIRMS (VIIRS NOAA-20). Air quality: OpenAQ, originally from CPCB.
Weather: <a href="https://open-meteo.com/">Open-Meteo.com</a> (CC BY 4.0), ECMWF ERA5 and IFS.
Made with Natural Earth. None of these providers endorses this project.`;

export default {
  title: "Delhi smog & crop fires",
  root: "src",
  output: "dist",
  style: "style.css",
  globalStylesheets: [],
  search: false,
  toc: false,
  pager: false,
  sidebar: true,
  pages: [
    {name: "Today", path: "/today"},
    {name: "Season replay", path: "/replay"},
    {name: "Explain a day", path: "/day"},
    {name: "Compare seasons", path: "/compare"},
    {name: "Forecast lab", path: "/forecasts"},
    {name: "What-if", path: "/what-if"},
    {name: "Weather", path: "/weather"},
    {name: "Methods & data", path: "/methods"}
  ],
  head: `<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 16 16%22%3E%3Ccircle cx=%228%22 cy=%228%22 r=%227%22 fill=%22%23f47230%22/%3E%3C/svg%3E">
<meta name="description" content="How much of Delhi's autumn PM2.5 is associated with crop fires, and how well can it be forecast? A personal research project with open data.">
<script>
// Theme and colour-blind mode come from the URL (no cookies, no storage).
(() => {
  const q = new URLSearchParams(location.search);
  const t = q.get("theme");
  if (t === "dark" || t === "light") document.documentElement.dataset.theme = t;
  if (q.get("cb") === "1") document.documentElement.dataset.cb = "1";
  const SHARED = ["season", "day", "theme", "cb"];
  // carry the shared selection to internal links
  document.addEventListener("click", (e) => {
    const a = e.target.closest && e.target.closest("a[href]");
    if (!a || a.target || a.origin !== location.origin || a.getAttribute("href").startsWith("#")) return;
    const cur = new URLSearchParams(location.search);
    const url = new URL(a.href);
    for (const k of SHARED) if (cur.has(k) && !url.searchParams.has(k)) url.searchParams.set(k, cur.get(k));
    a.href = url.toString();
  }, true);
  const set = (k, v) => {
    const u = new URL(location.href);
    if (v == null) u.searchParams.delete(k); else u.searchParams.set(k, v);
    history.replaceState(null, "", u);
  };
  window.addEventListener("DOMContentLoaded", () => {
    const root = document.documentElement;
    const tb = document.getElementById("toggle-theme");
    const cbb = document.getElementById("toggle-cb");
    const sync = () => {
      const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
      if (tb) { tb.textContent = dark ? "Light mode" : "Dark mode"; tb.setAttribute("aria-pressed", String(dark)); }
      if (cbb) cbb.setAttribute("aria-pressed", String(root.dataset.cb === "1"));
    };
    tb && tb.addEventListener("click", () => {
      const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
      root.dataset.theme = dark ? "light" : "dark";
      set("theme", root.dataset.theme);
      sync();
    });
    cbb && cbb.addEventListener("click", () => {
      if (root.dataset.cb === "1") { delete root.dataset.cb; set("cb", null); }
      else { root.dataset.cb = "1"; set("cb", "1"); }
      window.dispatchEvent(new CustomEvent("cbchange"));
      sync();
    });
    sync();
  });
})();
</script>`,
  header: `<div class="site-header">
  <a class="site-title" href="./">Delhi smog &amp; crop fires</a>
  <span class="site-notice">Research project · not an official air-quality advisory</span>
  <span class="site-tools">
    <button id="toggle-cb" class="tool" type="button" aria-pressed="false" title="Colour-blind-safe air-quality colours">Colour-blind safe</button>
    <button id="toggle-theme" class="tool" type="button" aria-pressed="false">Dark mode</button>
  </span>
</div>`,
  footer: `<div class="site-footer">
  <p>${credits}</p>
  <p>Fire shares are statistical associations from a model, not a chemical source apportionment.
  Burning is driven by narrow sowing windows and farm economics; this project does not blame farmers,
  states or agencies. Not an official air-quality advisory.
  Code: <a href="https://github.com/NischalRBhat/delhi-stubble-aqi">GitHub</a> (MIT).</p>
</div>`
};
