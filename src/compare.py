"""Contrast every built source side by side.

The point of running two datasets through one pipeline is not that the code
executes twice -- it is that the same measurements, computed identically, come
back describing two completely different businesses. This prints that table.

    python -m src.compare      (or: make compare)
"""

import duckdb
import pandas as pd

from .sources import SOURCES

# Each metric is one scalar query against a built database. Everything here
# reads tables the shared SQL produced, so nothing is recomputed per source.
METRICS = {
    "First order": "SELECT strftime(min(invoice_date), '%Y-%m') FROM transactions",
    "Last order": "SELECT strftime(max(invoice_date), '%Y-%m') FROM transactions",
    "Customers": "SELECT format('{:,}', count(DISTINCT customer_id)) FROM transactions",
    "Orders": "SELECT format('{:,}', count(DISTINCT invoice)) FROM transactions",
    "Revenue": "SELECT format('{:,.0f}', sum(revenue)) FROM transactions",
    "Avg order value": "SELECT format('{:,.2f}', sum(revenue) / count(DISTINCT invoice)) FROM transactions",
    "Orders per customer": "SELECT format('{:.2f}', count(DISTINCT invoice) * 1.0 / count(DISTINCT customer_id)) FROM transactions",
    "Repeat rate": """
        WITH per AS (
            SELECT customer_id, count(DISTINCT invoice) n FROM transactions GROUP BY 1
        )
        SELECT format('{:.1f}%', 100.0 * sum(CASE WHEN n > 1 THEN 1 ELSE 0 END) / count(*)) FROM per
    """,
    "Retention, month 1": "SELECT format('{:.1f}%', retention_pct) FROM retention_curve WHERE period_number = 1",
    "Retention, month 12": "SELECT coalesce(format('{:.1f}%', min(retention_pct)), 'n/a') FROM retention_curve WHERE period_number = 12",
    "Customers for 80% of revenue": """
        WITH cr AS (SELECT customer_id, sum(revenue) r FROM transactions GROUP BY 1),
        rk AS (
            SELECT row_number() OVER (ORDER BY r DESC) i,
                   sum(r) OVER (ORDER BY r DESC ROWS UNBOUNDED PRECEDING) run,
                   sum(r) OVER () tot, count(*) OVER () n
            FROM cr
        )
        SELECT format('{:.1f}%', 100.0 * min(i) / any_value(n)) FROM rk WHERE run >= 0.8 * tot
    """,
    "Top segment share of revenue": "SELECT format('{:.1f}%', max(pct_revenue)) FROM rfm_segments",
    "Rows kept after cleaning": "SELECT format('{:.1f}%', pct_of_raw_rows) FROM quality_report WHERE step = 'clean transactions (kept)'",
}


def collect() -> pd.DataFrame:
    built = [s for s in SOURCES.values() if s.database.exists()]
    if not built:
        raise SystemExit("no databases built -- run `make pipeline-all` first")

    table = {}
    for source in built:
        con = duckdb.connect(str(source.database), read_only=True)
        column = {}
        for label, sql in METRICS.items():
            try:
                value = con.execute(sql).fetchone()
                column[label] = value[0] if value and value[0] is not None else "n/a"
            except duckdb.Error:
                column[label] = "n/a"
        # Money is in different currencies; label it rather than implying parity.
        for row in ("Revenue", "Avg order value"):
            if column.get(row) not in (None, "n/a"):
                column[row] = f"{source.currency}{column[row]}"
        table[source.label] = column
        con.close()
    return pd.DataFrame(table)


def main() -> None:
    df = collect()
    pd.set_option("display.max_colwidth", None, "display.width", 200)
    print()
    print(df.to_string())
    print()


if __name__ == "__main__":
    main()
