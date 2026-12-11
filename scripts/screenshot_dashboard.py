"""Screenshots of every dashboard page (PLAN 6.2 Done-when).

uv run python scripts/screenshot_dashboard.py     # needs API (8000) and dashboard (8501) running

Playwright drives the locally installed Microsoft Edge (channel "msedge"; no browser download).
Its temp profile goes to ./tmp inside the project; images go to reports/figures/dashboard_*.png.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URL = os.environ.get("AQI_DASHBOARD_URL", "http://127.0.0.1:8501")
PAGES = ("today", "fires", "season", "whatif", "health", "about")


def main() -> int:
    tmp = ROOT / "tmp" / "edge"
    tmp.mkdir(parents=True, exist_ok=True)
    os.environ["TEMP"] = os.environ["TMP"] = str(tmp)  # Playwright's temp profile stays local
    from playwright.sync_api import sync_playwright

    out = ROOT / "reports" / "figures"
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1900})
        for name in PAGES:
            page.goto(f"{URL}/?page={name}", wait_until="networkidle")
            page.wait_for_selector("[data-testid='stMainBlockContainer'] h2", timeout=30000)
            page.wait_for_function(  # wait until Streamlit has finished running the script
                "!document.querySelector('[data-testid=\"stStatusWidget\"]')", timeout=30000
            )
            page.wait_for_timeout(1500)  # let plotly finish drawing
            png = out / f"dashboard_{name}.png"
            page.screenshot(path=str(png), full_page=True)
            print(f"{png.relative_to(ROOT)}: {png.stat().st_size // 1024} KB")
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
