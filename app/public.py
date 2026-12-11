"""Public entrypoint (ADR-011): the dashboard in static-snapshot mode, for Streamlit
Community Cloud. Needs only app/requirements.txt (no database, API keys or ML stack).

uv run streamlit run app/public.py
"""

import os
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))  # aqi package without installing its heavy dependencies
os.environ.setdefault("AQI_DATA_DIR", str(ROOT / "sample_data" / "snapshot"))
runpy.run_path(str(ROOT / "app" / "dashboard.py"), run_name="__main__")
