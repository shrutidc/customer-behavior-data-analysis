"""Run sql/05_business_questions.sql and print each result.

Uses DuckDB's own parser to split the file into statements. Splitting on ';'
looks simpler but is wrong -- the semicolons inside the comment prose above
each question would tear the queries apart.
"""

import sys
from pathlib import Path

import duckdb
import pandas as pd

from .config import DB_PATH, SQL_DIR

QUESTIONS = SQL_DIR / "05_business_questions.sql"


def main(path: Path = QUESTIONS) -> None:
    if not DB_PATH.exists():
        sys.exit(f"missing {DB_PATH} -- run `make pipeline` first")

    pd.set_option("display.max_columns", None, "display.width", 200)
    con = duckdb.connect(str(DB_PATH), read_only=True)
    sql = path.read_text()

    for i, statement in enumerate(con.extract_statements(sql), 1):
        print(f"\n{'=' * 70}\nQ{i}\n{'=' * 70}")
        print(con.execute(statement).df().head(25).to_string(index=False))
    con.close()


if __name__ == "__main__":
    main()
