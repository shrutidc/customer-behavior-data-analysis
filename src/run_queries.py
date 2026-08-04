"""Run sql/05_business_questions.sql against a built source and print results.

Uses DuckDB's own parser to split the file into statements. Splitting on ';'
looks simpler but is wrong -- the semicolons inside the comment prose above
each question would tear the queries apart.

    python -m src.run_queries                   # the default source
    python -m src.run_queries --source olist
"""

import argparse

import duckdb
import pandas as pd

from .config import SQL_DIR
from .sources import DEFAULT_SOURCE, SOURCES

QUESTIONS = SQL_DIR / "05_business_questions.sql"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=sorted(SOURCES), default=DEFAULT_SOURCE)
    args = parser.parse_args()

    source = SOURCES[args.source]
    if not source.database.exists():
        raise SystemExit(f"missing {source.database} -- run `make pipeline` first")

    pd.set_option("display.max_columns", None, "display.width", 200)
    con = duckdb.connect(str(source.database), read_only=True)
    print(f"\n{source.label}")

    for i, statement in enumerate(con.extract_statements(QUESTIONS.read_text()), 1):
        print(f"\n{'=' * 70}\nQ{i}\n{'=' * 70}")
        print(con.execute(statement).df().head(25).to_string(index=False))
    con.close()


if __name__ == "__main__":
    main()
