"""Regenerate the EDA figures (reports/figures/) and print the numbers behind the takeaways.

Usage: uv run python scripts/eda.py
"""

import json

from aqi.eda import run_all

if __name__ == "__main__":
    print(json.dumps(run_all(), indent=1, default=str))
