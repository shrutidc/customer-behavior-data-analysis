"""Tests for the RFM and cohort SQL.

Cohort retention is the piece most worth testing: the period-number arithmetic
and the zero-fill are both easy to get subtly wrong in a way that still produces
a plausible-looking heatmap. These fixtures are small enough that the expected
retention percentages are worked out by hand in the comments.
"""

import duckdb
import pytest

from src.pipeline import run_sql_file


def make_transactions(con, rows):
    """rows: (customer_id, 'YYYY-MM-DD', revenue)"""
    con.execute("""
        CREATE TABLE transactions (
            invoice VARCHAR, stock_code VARCHAR, description VARCHAR,
            quantity INTEGER, invoice_date TIMESTAMP, price DOUBLE,
            customer_id BIGINT, country VARCHAR, revenue DOUBLE
        )
    """)
    for i, (cust, date, revenue) in enumerate(rows):
        con.execute(
            "INSERT INTO transactions VALUES (?, '00001', 'ITEM', 1, ?, ?, ?, 'UK', ?)",
            [f"INV{i:04d}", date, revenue, cust, revenue],
        )


# customer 1: Jan, Feb, Mar   customer 2: Jan only   customer 3: Feb, Apr
COHORT_ROWS = [
    (1, "2011-01-10", 10.0),
    (1, "2011-02-10", 10.0),
    (1, "2011-03-10", 10.0),
    (2, "2011-01-15", 10.0),
    (3, "2011-02-20", 10.0),
    (3, "2011-04-20", 10.0),
]


@pytest.fixture
def cohort_con():
    con = duckdb.connect(":memory:")
    make_transactions(con, COHORT_ROWS)
    run_sql_file(con, "04_cohort.sql")
    yield con
    con.close()


def retention(con, cohort, period):
    row = con.execute(
        "SELECT retention_pct FROM cohort_retention "
        "WHERE cohort_month = ? AND period_number = ?",
        [f"{cohort}-01", period],
    ).fetchone()
    return None if row is None else row[0]


def test_period_zero_is_always_full_retention(cohort_con):
    rows = cohort_con.execute(
        "SELECT retention_pct FROM cohort_retention WHERE period_number = 0"
    ).fetchall()
    assert rows and all(r[0] == 100.0 for r in rows)


def test_cohort_size_counts_first_purchase_month(cohort_con):
    # Jan cohort = customers 1 and 2; Feb cohort = customer 3 only.
    assert cohort_con.execute(
        "SELECT cohort_size FROM cohort_retention WHERE cohort_month = '2011-01-01' AND period_number = 0"
    ).fetchone()[0] == 2
    assert cohort_con.execute(
        "SELECT cohort_size FROM cohort_retention WHERE cohort_month = '2011-02-01' AND period_number = 0"
    ).fetchone()[0] == 1


def test_retention_values(cohort_con):
    # Jan cohort (2 customers): only customer 1 returns in Feb and Mar, nobody in Apr.
    assert retention(cohort_con, "2011-01", 1) == 50.0
    assert retention(cohort_con, "2011-01", 2) == 50.0
    assert retention(cohort_con, "2011-01", 3) == 0.0
    # Feb cohort (1 customer): skips Mar, returns in Apr.
    assert retention(cohort_con, "2011-02", 1) == 0.0
    assert retention(cohort_con, "2011-02", 2) == 100.0


def test_inactive_months_are_zero_filled_not_missing(cohort_con):
    """A cohort that bought nothing in a month must show 0%, not vanish."""
    assert retention(cohort_con, "2011-02", 1) is not None


def test_periods_beyond_observable_range_are_excluded(cohort_con):
    """The Feb cohort cannot have a month-3 number when data ends in April."""
    assert retention(cohort_con, "2011-02", 3) is None
    assert retention(cohort_con, "2011-01", 4) is None


# --- RFM -------------------------------------------------------------------

# 10 customers, one order each, spend and recency both increasing with id.
# Customer 10 is the most recent and highest spending, customer 1 the oldest
# and lowest -- so quintiles must run in opposite directions for R vs M.
RFM_ROWS = [(c, f"2011-{c:02d}-01", c * 100.0) for c in range(1, 11)]


@pytest.fixture
def rfm_con():
    con = duckdb.connect(":memory:")
    make_transactions(con, RFM_ROWS)
    run_sql_file(con, "03_rfm.sql")
    yield con
    con.close()


def test_one_row_per_customer(rfm_con):
    assert rfm_con.execute("SELECT count(*) FROM rfm").fetchone()[0] == 10


def test_customer_ordering_from_two_countries_stays_one_row():
    """Grouping by (customer_id, country) splits such a customer into two rows
    with half their spend each -- customer 12417 landed in both 'Champions' and
    'Hibernating'. One customer must be exactly one row, scored on total spend.
    """
    con = duckdb.connect(":memory:")
    con.execute("""
        CREATE TABLE transactions (
            invoice VARCHAR, stock_code VARCHAR, description VARCHAR,
            quantity INTEGER, invoice_date TIMESTAMP, price DOUBLE,
            customer_id BIGINT, country VARCHAR, revenue DOUBLE
        )
    """)
    # One customer, two orders, two countries. Plus a second customer so NTILE
    # has more than one row to rank.
    con.execute("""
        INSERT INTO transactions VALUES
            ('A1', '00001', 'ITEM', 1, '2011-01-01', 100.0, 1, 'Spain',   100.0),
            ('A2', '00001', 'ITEM', 1, '2011-06-01', 100.0, 1, 'Belgium', 100.0),
            ('B1', '00001', 'ITEM', 1, '2011-02-01',  50.0, 2, 'France',   50.0)
    """)
    run_sql_file(con, "03_rfm.sql")

    rows, monetary, country = con.execute(
        "SELECT count(*), sum(monetary), any_value(country) FROM rfm WHERE customer_id = 1"
    ).fetchone()
    assert rows == 1
    assert monetary == pytest.approx(200.0)   # full spend, not split
    assert country == "Belgium"               # country of the most recent order
    con.close()


def test_recency_score_is_inverted(rfm_con):
    """Most recent customer scores 5, least recent scores 1."""
    assert rfm_con.execute("SELECT r_score FROM rfm WHERE customer_id = 10").fetchone()[0] == 5
    assert rfm_con.execute("SELECT r_score FROM rfm WHERE customer_id = 1").fetchone()[0] == 1


def test_monetary_score_follows_spend(rfm_con):
    assert rfm_con.execute("SELECT m_score FROM rfm WHERE customer_id = 10").fetchone()[0] == 5
    assert rfm_con.execute("SELECT m_score FROM rfm WHERE customer_id = 1").fetchone()[0] == 1


def test_monetary_totals_match_source(rfm_con):
    assert rfm_con.execute("SELECT sum(monetary) FROM rfm").fetchone()[0] == pytest.approx(5500.0)


def test_every_customer_gets_a_segment(rfm_con):
    assert rfm_con.execute("SELECT count(*) FROM rfm WHERE segment IS NULL").fetchone()[0] == 0


# --- determinism ------------------------------------------------------------

# 40 customers over only 4 distinct frequency values, so most of them tie. NTILE
# has to split those tied groups to make five equal buckets and picks the split
# by row order; cume_dist gives ties the same score and is stable.
TIED_ROWS = [
    (c, f"2011-0{(c % 9) + 1}-01", 100.0 * ((c % 4) + 1))
    for c in range(1, 41)
]


def build_rfm(rows):
    con = duckdb.connect(":memory:")
    make_transactions(con, rows)
    run_sql_file(con, "03_rfm.sql")
    out = con.execute(
        "SELECT customer_id, r_score, f_score, m_score, segment FROM rfm ORDER BY customer_id"
    ).fetchall()
    con.close()
    return out


def test_scoring_is_reproducible():
    """Identical input must give identical segments, every time.

    NTILE(5) did not: rerunning the real pipeline moved 'New / Promising'
    between 312 and 510 customers because tied rows landed in whichever bucket
    the engine's row order put them in.
    """
    first = build_rfm(TIED_ROWS)
    for _ in range(4):
        assert build_rfm(TIED_ROWS) == first


def test_customers_with_identical_behaviour_score_identically():
    """Two customers with the same recency, frequency and spend must not end up
    in different segments -- the failure mode that made the split arbitrary."""
    rows = [
        (1, "2011-06-01", 500.0),
        (2, "2011-06-01", 500.0),   # identical to customer 1
        (3, "2011-01-01", 100.0),
        (4, "2011-03-01", 300.0),
        (5, "2011-09-01", 900.0),
    ]
    scores = {c: (r, f, m, seg) for c, r, f, m, seg in build_rfm(rows)}
    assert scores[1] == scores[2]


def test_segment_rollup_shares_sum_to_100(rfm_con):
    pct_customers, pct_revenue = rfm_con.execute(
        "SELECT sum(pct_customers), sum(pct_revenue) FROM rfm_segments"
    ).fetchone()
    assert pct_customers == pytest.approx(100.0, abs=0.1)
    assert pct_revenue == pytest.approx(100.0, abs=0.1)
