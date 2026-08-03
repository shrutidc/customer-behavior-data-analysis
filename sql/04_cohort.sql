-- Monthly cohort retention.
--
-- A customer's cohort is the calendar month of their first ever purchase.
-- period_number is months elapsed since that month (0 = the cohort's own month,
-- so retention at period 0 is always 100%).
--
-- Two details that are easy to get wrong and change the answer:
--   1. The grid is generated, then LEFT JOINed to activity. Aggregating activity
--      alone silently omits months where a cohort bought nothing, which reads as
--      "no data" instead of the truth, "0% came back".
--   2. Periods are capped at what is observable. A cohort formed one month
--      before the data ends cannot have a month-12 retention number, and
--      printing 0% there would fake a collapse that is really just missing data.

CREATE OR REPLACE TABLE cohort_retention AS
WITH first_purchase AS (
    SELECT
        customer_id,
        date_trunc('month', min(invoice_date)) AS cohort_month
    FROM transactions
    GROUP BY customer_id
),
cohort_sizes AS (
    SELECT cohort_month, count(*) AS cohort_size
    FROM first_purchase
    GROUP BY cohort_month
),
last_month AS (
    SELECT date_trunc('month', max(invoice_date)) AS m FROM transactions
),
grid AS (
    SELECT c.cohort_month, c.cohort_size, p.period_number
    FROM cohort_sizes c
    CROSS JOIN (SELECT unnest(generate_series(0, 24)) AS period_number) p
    WHERE p.period_number <= date_diff('month', c.cohort_month, (SELECT m FROM last_month))
),
active AS (
    SELECT
        f.cohort_month,
        date_diff('month', f.cohort_month, date_trunc('month', t.invoice_date)) AS period_number,
        count(DISTINCT t.customer_id) AS active_customers
    FROM transactions t
    JOIN first_purchase f USING (customer_id)
    GROUP BY 1, 2
)
SELECT
    g.cohort_month,
    g.period_number,
    g.cohort_size,
    coalesce(a.active_customers, 0) AS active_customers,
    round(100.0 * coalesce(a.active_customers, 0) / g.cohort_size, 2) AS retention_pct
FROM grid g
LEFT JOIN active a USING (cohort_month, period_number)
ORDER BY g.cohort_month, g.period_number;

-- Average retention curve across cohorts, weighted by cohort size.
-- Only periods observed by at least 3 cohorts are reported, so the tail isn't
-- one small cohort's noise presented as a trend.
CREATE OR REPLACE TABLE retention_curve AS
SELECT
    period_number,
    count(*)                                                          AS cohorts_observed,
    sum(cohort_size)                                                  AS customers_at_risk,
    round(100.0 * sum(active_customers) / sum(cohort_size), 2)        AS retention_pct
FROM cohort_retention
GROUP BY period_number
HAVING count(*) >= 3
ORDER BY period_number;
