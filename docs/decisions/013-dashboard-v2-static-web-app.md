# ADR-013: Dashboard v2 as a static web app (Observable Framework on GitHub Pages)

- **Date:** 2026-12-11 · **Status:** accepted (Phase 10 decisions made by the user; design
  details in [docs/design/dashboard_v2.md](../design/dashboard_v2.md))

**Context.**
- The Streamlit dashboard (ADR-009, ADR-011) works but is utilitarian: six separate pages, no
  animation, no linked selection between charts, a limited map, and slow reruns on every click.
- The public app must stay static and derived-data-only (ADR-011): no database, no keys, no raw
  source rows, attribution and the "not an official advisory" notice on every page, no user
  tracking.
- The user asked for a full overhaul in visuals, interactivity and the range of analyses.

**Options considered.**
1. Streamlit, heavily customised (pydeck, custom CSS). Lowest risk and all Python, but
   animation, linked views and polish stay limited.
2. A static web app built from the snapshot. Best visuals, animation and speed; adds a Node
   toolchain.
3. Dash. Richer callbacks than Streamlit, but needs a server host.

**Decision.**
1. **Stack: Observable Framework** (`@observablehq/framework`, ISC licence; latest 1.13.4,
   March 2026; Node ≥ 18, the machine has Node 24). Pages are Markdown with JavaScript cells.
   Charts use Observable Plot and D3, maps use deck.gl or plain SVG/canvas from local GeoJSON,
   and tables come from Framework's built-in inputs.
2. **Data flow.** The Python snapshot (ADR-011) stays the single source. A new
   `aqi.snapshot` v2 adds the extra derived exports (Phase 10.2). Framework data loaders, or
   files copied at build time, turn them into compact JSON or Parquet for the browser. The build
   needs no database and no keys.
3. **Hosting: GitHub Pages**, built and deployed by a GitHub Actions workflow on pushes to
   `main`. Streamlit Community Cloud is no longer the public target. The Streamlit app stays as
   the local or operator view (`run.bat`, full mode, model health).
4. **Scope:** all experiences E1–E9 in PLAN Phase 10, built in two steps (10.4 core, 10.5
   rest).
5. **No station-level PM2.5.** The OpenAQ licence check (docs/data_sources.md, 2026-12-11)
   found no licence listed for any CPCB or `caaqm` location, so only the city-wide daily median
   and model outputs are shown.

**Privacy and footprint rules for the new app.**
- No third-party requests from the visitor's browser: no map tile servers, web fonts, CDNs or
  analytics. Base maps come from local Natural Earth GeoJSON; fonts are the system UI font;
  Framework's npm imports are self-hosted at build time.
- Framework's anonymous build telemetry is turned off (`OBSERVABLE_TELEMETRY_DISABLE=true`) in
  the scripts and in CI.
- The npm cache and Framework's cache stay inside the project (`.npmrc` with a project-local
  cache directory; both gitignored).
- Snapshot size budget: about 5 MB; first view should load in about 2 s on a normal
  connection.

**Consequences.**
- A JavaScript code base joins the Python one: a `web/` folder, `package.json` and a lock file,
  linting for JS, and a second CI job.
- Every number shown must still come from the Python pipeline; the web app only presents it.
- `app/public.py` and `app/requirements.txt` are kept until the new site is live, then
  retired in 10.7 (the README and model card are updated in the same step).

**Notes from the build (2026-12-11).**
- Per-state what-if (`whatif_state`) is not offered: only the FRP totals are split by state; the
  other fire inputs (counts by distance, upwind fire load) combine all states, so a per-state
  slider would claim more than the model supports. The
  What-if page says so.
- The per-day drivers (SHAP) come from the attribution nowcast and are in sample; the Day page
  and the model card say this.
- Mermaid was dropped (about 45 MB of build output for one diagram); the methods diagram is
  plain HTML. The built site is about 5 MB.
- Framework 1.13 has no option for `<html lang>` and sets `maximum-scale=1`; a post-build step
  (`web/scripts/postbuild.mjs`) fixes both.
- `app/public.py` is kept until the GitHub Pages site is confirmed live.
