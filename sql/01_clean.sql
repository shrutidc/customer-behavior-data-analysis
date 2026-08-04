-- Cleaning rules applied to the `raw` relation.
-- `raw` is a view over the source parquet in the real pipeline, and a small
-- synthetic fixture in tests/test_clean.py -- which is why nothing here
-- references a file path.

-- Typed + trimmed passthrough. No rows dropped yet; every downstream step and
-- the quality funnel both read from here so the casts are defined exactly once.
--
-- `is_cancellation` and `is_product` arrive already decided, from the source
-- adapter in src/sources.py. They are the only judgements that cannot be shared
-- across datasets -- Online Retail marks a cancellation with a 'C' invoice
-- prefix, Olist with an order_status -- so they are settled per source and
-- everything below this line is common to both.
CREATE OR REPLACE VIEW typed AS
SELECT
    CAST(invoice      AS VARCHAR)   AS invoice,
    CAST(stock_code   AS VARCHAR)   AS stock_code,
    trim(CAST(description AS VARCHAR)) AS description,
    CAST(quantity     AS INTEGER)   AS quantity,
    CAST(invoice_date AS TIMESTAMP) AS invoice_date,
    CAST(price        AS DOUBLE)    AS price,
    CAST(customer_id  AS VARCHAR)   AS customer_id,
    CAST(region       AS VARCHAR)   AS region,
    CAST(is_cancellation AS BOOLEAN) AS is_cancellation,
    CAST(is_product      AS BOOLEAN) AS is_product
FROM raw;

CREATE OR REPLACE VIEW deduped AS SELECT DISTINCT * FROM typed;

-- Sale lines that pass every rule except cancellation matching. Defined once so
-- that the "was this sale cancelled" and "did this cancellation match a sale"
-- questions below are answered against exactly the same set of rows -- if they
-- drift apart, a sale can be voided while its cancellation still counts as a
-- return, which is how return rates end up above 100%.
CREATE OR REPLACE VIEW valid_sales AS
SELECT * FROM deduped
WHERE customer_id IS NOT NULL   -- ~22% of rows; no customer = no customer analytics
  AND NOT is_cancellation
  AND is_product
  AND quantity > 0
  AND price > 0;

-- Cancellations, kept rather than discarded: return rate is itself a customer
-- behaviour signal, and they are needed below to void the original sale.
--
-- is_matched marks a cancellation that reverses a sale in valid_sales. Those
-- pairs net to zero and are removed from both sides. Only unmatched returns --
-- where the item is still counted as sold -- belong in a return rate.
CREATE OR REPLACE TABLE returns AS
SELECT
    c.invoice,
    c.stock_code,
    c.description,
    c.quantity,
    c.invoice_date,
    c.price,
    c.customer_id,
    c.region,
    c.quantity * c.price AS revenue,   -- negative by construction
    EXISTS (
        SELECT 1 FROM valid_sales s
        WHERE s.customer_id   = c.customer_id
          AND s.stock_code    = c.stock_code
          AND s.quantity      = abs(c.quantity)
          AND s.invoice_date <= c.invoice_date
    ) AS is_matched
FROM deduped c
WHERE c.is_cancellation
  AND c.customer_id IS NOT NULL;

-- Clean product sales. This is the table every analysis reads.
CREATE OR REPLACE TABLE transactions AS
SELECT
    invoice,
    stock_code,
    description,
    quantity,
    invoice_date,
    price,
    customer_id,
    region,
    quantity * price AS revenue
FROM valid_sales s
-- Void sales that were later cancelled. The source has no key linking a 'C'
-- invoice back to the original, so this matches on customer + SKU + exact
-- quantity. Without it, revenue is overstated by ~4.3%: two orders alone
-- (invoices 581483 and 541431, together GBP 245,653) were placed and cancelled
-- ~15 minutes later, and their customers score as high-value in RFM on revenue
-- that never existed.
--
-- This predicate is the exact mirror of returns.is_matched above. Change one,
-- change both.
--
-- ponytail: heuristic match, not a true key. It over-voids when a customer
-- legitimately bought the same SKU at the same quantity twice and returned only
-- one, and a single cancellation voids every matching sale line rather than
-- one. Both are rare here and err toward understating revenue, which is the
-- safer direction. Upgrade path if it ever matters: rank candidate sales by
-- time proximity and void only the nearest unmatched one.
WHERE NOT EXISTS (
    SELECT 1 FROM returns r
    WHERE r.customer_id    = s.customer_id
      AND r.stock_code     = s.stock_code
      AND abs(r.quantity)  = s.quantity
      AND r.invoice_date  >= s.invoice_date
);
