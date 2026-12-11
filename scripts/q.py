"""Run a read-only SQL query and print a compact table (max 50 rows).

Usage: uv run python scripts/q.py "SELECT ..."
"""

import sys

import pandas as pd
from sqlalchemy import text

from aqi.db import get_engine


def main() -> None:
    sql = sys.argv[1]
    with get_engine().connect() as conn:
        conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        df = pd.read_sql(text(sql), conn)
    with pd.option_context("display.width", 200, "display.max_columns", 30):
        print(df.head(50).to_string(index=False))
        if len(df) > 50:
            print(f"... {len(df)} rows total")


if __name__ == "__main__":
    main()
