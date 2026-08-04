"""Build one DuckDB database per source.

The transformation logic lives in sql/, not here -- this module only decides
what runs, in what order, against which database. That split is what lets
tests/ run the exact same sql/01_clean.sql against a synthetic fixture instead
of the real file, and what lets two different datasets share every SQL step.

    python -m src.pipeline                  # the default source
    python -m src.pipeline --source olist
    python -m src.pipeline --all            # every registered source
"""

import argparse

import duckdb

from .config import SQL_DIR, SQL_STEPS
from .sources import DEFAULT_SOURCE, SOURCES, Source, ensure_parquet


def run_sql_file(con: duckdb.DuckDBPyConnection, filename: str) -> None:
    """Execute one .sql file from sql/ against an open connection."""
    con.execute((SQL_DIR / filename).read_text())


def build(con: duckdb.DuckDBPyConnection) -> None:
    """Run every SQL step in order. Assumes a `raw` relation already exists."""
    for step in SQL_STEPS:
        run_sql_file(con, step)


def build_source(source: Source, verbose: bool = True) -> None:
    """Download if needed, then build source.database from source.parquet."""
    ensure_parquet(source)
    source.database.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(source.database))
    con.execute(
        f"CREATE OR REPLACE VIEW raw AS SELECT * FROM read_parquet('{source.parquet}')"
    )
    build(con)

    if verbose:
        rows, customers = con.execute(
            "SELECT count(*), count(DISTINCT customer_id) FROM transactions"
        ).fetchone()
        print(f"{source.name}: {rows:,} clean transactions, {customers:,} customers "
              f"-> {source.database.name}")
    con.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=sorted(SOURCES), default=DEFAULT_SOURCE)
    parser.add_argument("--all", action="store_true", help="build every source")
    args = parser.parse_args()

    targets = list(SOURCES.values()) if args.all else [SOURCES[args.source]]
    for source in targets:
        build_source(source)


if __name__ == "__main__":
    main()
