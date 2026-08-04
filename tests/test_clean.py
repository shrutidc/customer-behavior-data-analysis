"""Tests for the cleaning rules in sql/01_clean.sql.

Every row in the fixture below exists to trip exactly one rule, so a failure
names the rule that broke. These run against an in-memory DuckDB with a
synthetic `raw` table -- the same SQL the real pipeline runs, no downloads.
"""

import duckdb
import pytest

from src.pipeline import run_sql_file

FIXTURE = """
CREATE TABLE raw (
    invoice      VARCHAR,
    stock_code   VARCHAR,
    description  VARCHAR,
    quantity     INTEGER,
    invoice_date TIMESTAMP,
    price        DOUBLE,
    customer_id  VARCHAR,
    region       VARCHAR,
    is_cancellation BOOLEAN,
    is_product      BOOLEAN
);
INSERT INTO raw VALUES
    -- customer 17850 buys 85123A, then cancels it below -> must be voided
    ('536365', '85123A', ' WHITE HANGING HEART ', 6, '2010-12-01 08:26:00', 2.55, '17850', 'UK', False, True),
    -- survives; leading/trailing spaces must be trimmed
    ('536365', '71053',  ' WHITE METAL LANTERN ', 6, '2010-12-01 08:26:00', 3.39, '17850', 'UK', False, True),
    -- survives: same SKU and quantity as the cancellation, different customer
    ('536366', '85123A', 'WHITE HANGING HEART',   6, '2010-12-02 09:00:00', 2.55, '17851', 'UK', False, True),
    -- exact duplicate of the 71053 line
    ('536365', '71053',  ' WHITE METAL LANTERN ', 6, '2010-12-01 08:26:00', 3.39, '17850', 'UK', False, True),
    -- no customer_id
    ('536367', '22633',  'HAND WARMER UNION JACK',3, '2010-12-03 09:00:00', 1.85, NULL, 'UK', False, True),
    -- cancellation of the first row
    ('C536368','85123A', 'WHITE HANGING HEART',  -6, '2010-12-04 09:00:00', 2.55, '17850', 'UK', True, True),
    -- non-product stock codes
    ('536369', 'POST',   'POSTAGE',               1, '2010-12-05 09:00:00', 18.0, '17852', 'France', False, False),
    ('536370', 'BANK CHARGES', 'Bank Charges',    1, '2010-12-05 09:00:00', 15.0, '17853', 'UK', False, False),
    ('536371', 'gift_0001_20', 'Gift Voucher',    1, '2010-12-05 09:00:00', 20.0, '17854', 'UK', False, False),
    -- negative quantity that is NOT a cancellation (manual write-off)
    ('536372', '22633',  'HAND WARMER UNION JACK',-2,'2010-12-06 09:00:00', 1.85, '17855', 'UK', False, True),
    -- zero price giveaway
    ('536373', '22633',  'HAND WARMER UNION JACK', 5,'2010-12-07 09:00:00', 0.0,  '17856', 'UK', False, True);
"""


@pytest.fixture
def con():
    con = duckdb.connect(":memory:")
    con.execute(FIXTURE)
    run_sql_file(con, "01_clean.sql")
    yield con
    con.close()


def test_keeps_only_valid_product_sales(con):
    # 3 rows pass the basic rules, but the 85123A sale is voided by the
    # matching cancellation below, leaving 2.
    assert con.execute("SELECT count(*) FROM transactions").fetchone()[0] == 2


def test_voids_sales_matched_by_a_later_cancellation(con):
    """Customer 17850 bought 6x 85123A and cancelled 6x 85123A -- net zero.

    Keeping the sale while dropping the cancellation is what overstates revenue
    by ~4.3% on the real dataset.
    """
    assert con.execute(
        "SELECT count(*) FROM transactions WHERE customer_id = '17850' AND stock_code = '85123A'"
    ).fetchone()[0] == 0


def test_does_not_void_unrelated_sales(con):
    """The cancellation must not take out a different customer's identical SKU."""
    assert con.execute(
        "SELECT count(*) FROM transactions WHERE customer_id = '17851'"
    ).fetchone()[0] == 1


def test_drops_exact_duplicates(con):
    """A duplicated line must be counted once, not twice."""
    n = con.execute(
        "SELECT count(*) FROM transactions WHERE invoice = '536365' AND stock_code = '71053'"
    ).fetchone()[0]
    assert n == 1


def test_drops_rows_without_customer_id(con):
    assert con.execute("SELECT count(*) FROM transactions WHERE customer_id IS NULL").fetchone()[0] == 0


def test_excludes_cancellations_from_transactions(con):
    assert con.execute(
        "SELECT count(*) FROM transactions WHERE starts_with(invoice, 'C')"
    ).fetchone()[0] == 0


def test_cancellations_are_kept_in_returns(con):
    """Returns are excluded from sales but not discarded -- return rate is a metric."""
    invoice, revenue = con.execute("SELECT invoice, revenue FROM returns").fetchone()
    assert invoice == "C536368"
    assert revenue < 0


def test_matched_returns_are_flagged(con):
    """A cancellation that voided a sale must be flagged, not counted as a return.

    Its sale is gone from `transactions`, so counting it in a return rate puts a
    numerator over a denominator that no longer contains it -- that produced a
    2,183% return rate for MEDIUM CERAMIC TOP STORAGE JAR.
    """
    assert con.execute(
        "SELECT is_matched FROM returns WHERE invoice = 'C536368'"
    ).fetchone()[0] is True


def test_matched_returns_never_enter_the_return_numerator(con):
    """No return may outweigh its own SKU's sales *because of the void rule*.

    Scope matters: on the real dataset 8 long-tail SKUs still exceed 100%, because
    their sale happened before the data window opens and there is nothing in-window
    to divide by. That is a property of a 2-year extract, not a bug -- Q9's
    `units_sold >= 500` threshold exists to keep those out of the report. What this
    test pins is the part we control: a cancellation whose sale we deliberately
    voided must not then be counted as a return against the sales that remain.
    """
    over = con.execute("""
        WITH sold AS (
            SELECT stock_code, sum(quantity) AS units FROM transactions GROUP BY stock_code
        ),
        returned AS (
            SELECT stock_code, sum(abs(quantity)) AS units
            FROM returns WHERE NOT is_matched GROUP BY stock_code
        )
        SELECT count(*) FROM sold s JOIN returned r USING (stock_code)
        WHERE r.units > s.units
    """).fetchone()[0]
    assert over == 0


@pytest.mark.parametrize("code", ["POST", "BANK CHARGES", "gift_0001_20"])
def test_drops_non_product_stock_codes(con, code):
    assert con.execute(
        "SELECT count(*) FROM transactions WHERE stock_code = ?", [code]
    ).fetchone()[0] == 0


def test_drops_non_positive_quantity_and_price(con):
    assert con.execute(
        "SELECT count(*) FROM transactions WHERE quantity <= 0 OR price <= 0"
    ).fetchone()[0] == 0


def test_revenue_is_quantity_times_price(con):
    mismatches = con.execute(
        "SELECT count(*) FROM transactions WHERE abs(revenue - quantity * price) > 1e-9"
    ).fetchone()[0]
    assert mismatches == 0


def test_description_is_trimmed(con):
    desc = con.execute(
        "SELECT description FROM transactions WHERE stock_code = '71053'"
    ).fetchone()[0]
    assert desc == "WHITE METAL LANTERN"
