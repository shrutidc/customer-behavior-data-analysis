"""Build data/retail.duckdb from the raw parquet.

The transformation logic lives in sql/, not here -- this module only decides
what runs, in what order, against which database. That split is what lets
tests/test_clean.py run the exact same sql/01_clean.sql against a synthetic
fixture instead of the 1M-row file.
"""

import sys

import duckdb

from . import load
from .config import DB_PATH, RAW_PARQUET, SQL_DIR, SQL_STEPS


def run_sql_file(con: duckdb.DuckDBPyConnection, filename: str) -> None:
    """Execute one .sql file from sql/ against an open connection."""
    con.execute((SQL_DIR / filename).read_text())


def build(con: duckdb.DuckDBPyConnection) -> None:
    """Run every SQL step in order. Assumes a `raw` relation already exists."""
    for step in SQL_STEPS:
        print(f"  {step}")
        run_sql_file(con, step)


def main() -> None:
    load.main()
    if not RAW_PARQUET.exists():
        sys.exit(f"missing {RAW_PARQUET} -- run `make data` first")

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH))
    con.execute(f"CREATE OR REPLACE VIEW raw AS SELECT * FROM read_parquet('{RAW_PARQUET}')")
    build(con)

    rows, customers = con.execute(
        "SELECT count(*), count(DISTINCT customer_id) FROM transactions"
    ).fetchone()
    print(f"\nbuilt {DB_PATH}: {rows:,} clean transactions, {customers:,} customers")
    print(con.execute("SELECT * FROM quality_report").df().to_string(index=False))
    con.close()


if __name__ == "__main__":
    main()
