-- Data quality funnel: how many rows and how much gross revenue each cleaning
-- rule removes. Written as a table so the numbers in the README and the
-- Streamlit app are generated, never hand-copied (and never go stale).
--
-- Each step is measured independently against `typed`, so the percentages
-- describe the size of each problem in the raw data. They intentionally do not
-- sum to the total dropped, because rows can violate more than one rule at once
-- (a cancellation is also a negative quantity).

CREATE OR REPLACE TABLE quality_report AS
-- seq only exists to keep the funnel in reading order; a UNION ALL has no
-- inherent ordering and a report that shuffles between runs is a report nobody
-- trusts.
WITH metrics(seq, step, rows, gross_revenue) AS (
    SELECT 1, 'raw rows',                  count(*), sum(quantity * price) FROM typed
    UNION ALL
    SELECT 2, 'exact duplicate rows',      (SELECT count(*) FROM typed) - (SELECT count(*) FROM deduped),
                                           NULL
    UNION ALL
    SELECT 3, 'missing customer_id',       count(*), sum(quantity * price)
      FROM deduped WHERE customer_id IS NULL
    UNION ALL
    SELECT 4, 'cancellations (invoice C*)', count(*), sum(quantity * price)
      FROM deduped WHERE is_cancellation
    UNION ALL
    SELECT 5, 'non-product stock codes',   count(*), sum(quantity * price)
      FROM deduped WHERE NOT is_product AND NOT is_cancellation
    UNION ALL
    SELECT 6, 'quantity <= 0 (not cancelled)', count(*), sum(quantity * price)
      FROM deduped WHERE quantity <= 0 AND NOT is_cancellation
    UNION ALL
    SELECT 7, 'price <= 0',                count(*), sum(quantity * price)
      FROM deduped WHERE price <= 0
    UNION ALL
    -- Sales voided by a later cancellation. Counted on valid_sales -- rows that
    -- already pass every other rule -- so this is the marginal cost of the
    -- heuristic, not overlap with the steps above.
    SELECT 8, 'sales voided by a cancellation', count(*), sum(quantity * price)
      FROM valid_sales s
     WHERE EXISTS (
           SELECT 1 FROM returns r
           WHERE r.customer_id   = s.customer_id
             AND r.stock_code    = s.stock_code
             AND abs(r.quantity) = s.quantity
             AND r.invoice_date >= s.invoice_date
       )
    UNION ALL
    SELECT 9, 'clean transactions (kept)', (SELECT count(*) FROM transactions),
                                           (SELECT sum(revenue) FROM transactions)
)
SELECT
    step,
    rows,
    round(100.0 * rows / (SELECT rows FROM metrics WHERE seq = 1), 2) AS pct_of_raw_rows,
    round(gross_revenue, 2) AS gross_revenue
FROM metrics
ORDER BY seq;
