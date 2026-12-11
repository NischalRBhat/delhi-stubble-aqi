"""Render checks for the static web app (PLAN 10.6, ADR-013).

uv run python scripts/check_web.py [--dist web/dist] [--screenshots]

Serves the built site on 127.0.0.1, opens every page with headless Microsoft Edge (Playwright,
channel "msedge"; no browser download) at desktop and phone widths, and fails on:
* JavaScript errors or console errors,
* Framework cells that render an error,
* any request to a host other than 127.0.0.1 (the site must make no third-party requests),
* horizontal scrolling at phone width,
* a page weight over PAGE_BUDGET_KB (bytes fetched for the first view; about 2 s at 10 Mbit/s),
* basic accessibility faults: no `lang` on <html>, not exactly one <h1>, form controls or
  buttons without an accessible name, images without alt text.
With --screenshots, desktop images go to reports/figures/web_<page>.png.
Edge's temporary profile stays in ./tmp.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import os
import sys
import threading
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
PAGES = ("index", "today", "replay", "day", "compare", "forecasts", "what-if", "weather", "methods")
VIEWPORTS = {"desktop": (1280, 900), "phone": (375, 800)}
PAGE_BUDGET_KB = 2500

_WEIGHT_JS = """() => performance.getEntriesByType('navigation')
  .concat(performance.getEntriesByType('resource'))
  .reduce((s, e) => s + (e.transferSize || e.encodedBodySize || 0), 0)"""

_A11Y_JS = """() => {
  const out = [];
  if (!document.documentElement.lang) out.push('no lang on <html>');
  const h1 = document.querySelectorAll('main h1, #observablehq-main h1').length;
  if (h1 !== 1) out.push(h1 + ' <h1> elements');
  const named = (el) => (el.getAttribute('aria-label') || el.getAttribute('title') ||
    (el.labels && el.labels.length && el.labels[0].textContent.trim()) ||
    (el.getAttribute('aria-labelledby') &&
      document.getElementById(el.getAttribute('aria-labelledby'))) ||
    (el.tagName === 'BUTTON' && el.textContent.trim()));
  for (const el of document.querySelectorAll('input:not([type=hidden]), select, textarea, button'))
    if (!named(el)) out.push('unnamed ' + el.tagName.toLowerCase() + ' ' + (el.name || ''));
  for (const img of document.querySelectorAll('img:not([alt])')) out.push('img without alt');
  return [...new Set(out)].slice(0, 5);
}"""


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:  # keep the output short
        pass

    def send_head(self):  # serve /page as /page.html, like GitHub Pages
        path = self.translate_path(self.path)
        if not os.path.exists(path) and os.path.exists(path + ".html"):
            self.path = self.path.split("?")[0] + ".html"
        return super().send_head()


def serve(dist: Path) -> tuple[http.server.ThreadingHTTPServer, int]:
    handler = functools.partial(_Quiet, directory=str(dist))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def check_page(ctx, url: str, vp: str, screenshot: Path | None = None) -> list[str]:
    """Open one page and return its problems (empty list = fine)."""
    page = ctx.new_page()
    errors: list[str] = []
    outside: list[str] = []
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    page.on("console", lambda m: errors.append(f"console: {m.text}") if m.type == "error" else None)
    page.on(
        "request",
        lambda r: (
            outside.append(r.url)
            if urlparse(r.url).hostname not in ("127.0.0.1", None)
            and not r.url.startswith(("data:", "blob:"))
            else None
        ),
    )
    page.goto(url, wait_until="networkidle")
    page.wait_for_timeout(1500)
    cell_errors = page.locator(".observablehq--error").count()
    overflow = page.evaluate(
        "document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )
    weight_kb = page.evaluate(_WEIGHT_JS) / 1024
    a11y = page.evaluate(_A11Y_JS)
    problems = list(errors)
    if weight_kb > PAGE_BUDGET_KB:
        problems.append(f"page weight {weight_kb:.0f} KB > {PAGE_BUDGET_KB} KB")
    if a11y:
        problems.append(f"accessibility: {a11y}")
    if cell_errors:
        texts = page.locator(".observablehq--error").all_inner_texts()[:3]
        problems.append(f"{cell_errors} cell error(s): {texts}")
    if outside:
        problems.append(f"third-party requests: {sorted(set(outside))[:5]}")
    if vp == "phone" and overflow > 2:
        problems.append(f"horizontal scroll of {overflow}px at phone width")
    if screenshot:
        page.screenshot(path=str(screenshot), full_page=False)
    page.close()
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dist", type=Path, default=ROOT / "web" / "dist")
    ap.add_argument("--screenshots", action="store_true")
    a = ap.parse_args(argv)
    if not (a.dist / "index.html").exists():
        print(f"no build at {a.dist}; run the web build first")
        return 1
    tmp = ROOT / "tmp" / "edge"
    tmp.mkdir(parents=True, exist_ok=True)
    os.environ["TEMP"] = os.environ["TMP"] = str(tmp)
    from playwright.sync_api import sync_playwright

    srv, port = serve(a.dist)
    base = f"http://127.0.0.1:{port}"
    failures = 0
    with sync_playwright() as p:
        # local: the installed Edge; CI sets WEB_CHECK_CHANNEL="" to use Playwright's Chromium
        channel = os.environ.get("WEB_CHECK_CHANNEL", "msedge") or None
        browser = p.chromium.launch(channel=channel, headless=True)
        for vp, (w, h) in VIEWPORTS.items():
            ctx = browser.new_context(viewport={"width": w, "height": h})
            for page_name in PAGES:
                url = f"{base}/{'' if page_name == 'index' else page_name}"
                shot = (
                    ROOT / "reports" / "figures" / f"web_{page_name}.png"
                    if a.screenshots and vp == "desktop"
                    else None
                )
                problems = check_page(ctx, url, vp, shot)
                status = "ok"
                if problems:  # a real error reproduces; a one-off timing race does not
                    first = problems
                    problems = check_page(ctx, url, vp, shot)
                    status = "FAIL" if problems else f"ok (passed on retry; first try: {first})"
                print(f"{vp:7} {page_name:10} {status}" + (f" {problems}" if problems else ""))
                failures += bool(problems)
            ctx.close()
        browser.close()
    srv.shutdown()
    print(f"{failures} page view(s) with problems")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
