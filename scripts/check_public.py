"""ADR-011 check: every dashboard page renders in static-snapshot mode (app/public.py) with
only app/requirements.txt installed; the heavy stack (DB driver, ML, API) must not be needed.

python scripts/check_public.py      # in the Docker image, or any env with app/requirements.txt
Exit code 1 on any page error.
"""

import sys
from pathlib import Path

from streamlit.testing.v1 import AppTest

PAGES = ("today", "fires", "season", "whatif", "health", "about")
APP = Path(__file__).resolve().parents[1] / "app" / "public.py"


def main() -> int:
    bad = 0
    for page in PAGES:
        at = AppTest.from_file(str(APP), default_timeout=60)
        at.query_params["page"] = page
        at.run()
        errs = [e.value for e in at.exception] + [e.value for e in at.error]
        print(f"{page:7s} {'ok' if not errs else errs[:1]}")
        bad += bool(errs)
    heavy = [
        m
        for m in sys.modules
        if m.split(".")[0] in {"lightgbm", "sqlalchemy", "psycopg", "mlflow", "fastapi", "shap"}
    ]
    if heavy:
        print("heavy modules imported:", sorted({m.split(".")[0] for m in heavy}))
        bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
