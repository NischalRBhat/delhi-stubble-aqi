"""PLAN 6.2 check: every dashboard page renders without errors and loads in under 3 seconds.

uv run python scripts/check_dashboard.py      # needs the API running (AQI_API_URL)

Uses Streamlit's headless AppTest. After one untimed warm-up run (module imports of a fresh
process, reported separately), each page is timed on a cold data cache and again warm.
Exit code 1 if any page errors or a cold load takes 3 s or more.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app" / "dashboard.py"
PAGES = ("today", "fires", "season", "whatif", "health", "about")
LIMIT_S = 3.0


def run_page(page: str) -> tuple[float, list[str]]:
    at = AppTest.from_file(str(APP), default_timeout=30)
    at.query_params["page"] = page
    t = time.perf_counter()
    at.run()
    dt = time.perf_counter() - t
    return dt, [e.value for e in at.error] + [str(x.value) for x in at.exception]


def main() -> int:
    import streamlit as st

    # one-time module imports of a fresh process (plotly, httpx, ...): reported, not timed per page
    first, _ = run_page("about")
    print(f"process warm-up (imports, no API calls): {first:.2f}s")
    ok = True
    for page in PAGES:
        st.cache_data.clear()
        cold, errors = run_page(page)
        warm, _ = run_page(page)
        status = "ok" if not errors and cold < LIMIT_S else "FAIL"
        ok &= status == "ok"
        print(f"{page:7s} cold {cold:5.2f}s  warm {warm:5.2f}s  {status} {errors[:1]}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
