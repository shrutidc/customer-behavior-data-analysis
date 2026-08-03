-- ============================================================================
-- Business questions
--
-- Run against data/retail.duckdb after `make pipeline`:
--     duckdb data/retail.duckdb < sql/05_business_questions.sql
--
-- Reads the `transactions`, `returns` and `rfm` tables built by the pipeline.
-- Nothing here mutates state, so queries can be run individually in any order.
-- ============================================================================


-- Q1. How do revenue and order volume move month to month, and is average order
--     value drifting or holding steady?
SELECT
    date_trunc('month', invoice_date)          AS month,
    count(DISTINCT invoice)                    AS orders,
    count(DISTINCT customer_id)                AS active_customers,
    round(sum(revenue), 2)                     AS revenue,
    round(sum(revenue) / count(DISTINCT invoice), 2) AS avg_order_value
FROM transactions
GROUP BY month
ORDER BY month;


-- Q2. Which products lead on revenue versus on units sold? A product high on
--     units but low on revenue is a traffic driver; the reverse is a margin
--     product. The gap between the two rankings is the interesting part.
WITH product AS (
    SELECT
        stock_code,
        mode(description)        AS description,   -- 595 SKUs carry >1 description; mode is stable across runs
        sum(quantity)            AS units,
        round(sum(revenue), 2)   AS revenue
    FROM transactions
    GROUP BY stock_code
)
SELECT
    description,
    units,
    revenue,
    RANK() OVER (ORDER BY revenue DESC) AS revenue_rank,
    RANK() OVER (ORDER BY units DESC)   AS units_rank,
    RANK() OVER (ORDER BY units DESC) - RANK() OVER (ORDER BY revenue DESC) AS rank_gap
FROM product
ORDER BY revenue DESC
LIMIT 15;


-- Q3. Revenue concentration: what share of customers generates 80% of revenue?
--     Running total over customers ordered by spend, then find where the
--     cumulative share crosses 80%.
WITH customer_revenue AS (
    SELECT customer_id, sum(revenue) AS revenue
    FROM transactions
    GROUP BY customer_id
),
ranked AS (
    SELECT
        customer_id,
        revenue,
        row_number() OVER (ORDER BY revenue DESC)                       AS customer_rank,
        sum(revenue) OVER (ORDER BY revenue DESC
                           ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS running_revenue,
        sum(revenue) OVER ()                                            AS total_revenue,
        count(*)     OVER ()                                            AS total_customers
    FROM customer_revenue
)
-- WHERE + LIMIT 1, not QUALIFY with a second window function: QUALIFY evaluates
-- every window predicate over the same unfiltered partition, so a row_number()
-- there would rank the whole table rather than the rows that cleared 80%.
SELECT
    customer_rank                                     AS customers_needed,
    round(100.0 * customer_rank / total_customers, 2) AS pct_of_customers,
    round(100.0 * running_revenue / total_revenue, 2) AS pct_of_revenue
FROM ranked
WHERE running_revenue >= 0.8 * total_revenue
ORDER BY customer_rank
LIMIT 1;


-- Q4. Which countries are worth attention outside the home market? Ranked by
--     revenue with average order value, so small-but-valuable markets surface.
SELECT
    country,
    count(DISTINCT customer_id)                      AS customers,
    count(DISTINCT invoice)                          AS orders,
    round(sum(revenue), 2)                           AS revenue,
    round(sum(revenue) / count(DISTINCT invoice), 2) AS avg_order_value,
    round(sum(revenue) / count(DISTINCT customer_id), 2) AS revenue_per_customer
FROM transactions
GROUP BY country
HAVING count(DISTINCT customer_id) >= 5   -- drop one-customer countries; the ratios are meaningless
ORDER BY revenue DESC;


-- Q5. How much of each month's revenue comes from customers acquired that month
--     versus customers who already existed? A business leaning on new-customer
--     revenue every month has a retention problem.
WITH first_purchase AS (
    SELECT customer_id, date_trunc('month', min(invoice_date)) AS cohort_month
    FROM transactions
    GROUP BY customer_id
)
SELECT
    date_trunc('month', t.invoice_date) AS month,
    round(sum(CASE WHEN date_trunc('month', t.invoice_date) = f.cohort_month
                   THEN t.revenue ELSE 0 END), 2) AS new_customer_revenue,
    round(sum(CASE WHEN date_trunc('month', t.invoice_date) > f.cohort_month
                   THEN t.revenue ELSE 0 END), 2) AS returning_customer_revenue,
    round(100.0 * sum(CASE WHEN date_trunc('month', t.invoice_date) > f.cohort_month
                           THEN t.revenue ELSE 0 END) / sum(t.revenue), 2) AS pct_from_returning
FROM transactions t
JOIN first_purchase f USING (customer_id)
GROUP BY month
ORDER BY month;


-- Q6. What share of customers ever place a second order, and how long do they
--     take to do it? The median gap sets the window for any win-back campaign.
WITH orders AS (
    SELECT DISTINCT customer_id, invoice, date_trunc('day', invoice_date) AS order_date
    FROM transactions
),
sequenced AS (
    SELECT
        customer_id,
        order_date,
        row_number() OVER (PARTITION BY customer_id ORDER BY order_date) AS order_no,
        LEAD(order_date) OVER (PARTITION BY customer_id ORDER BY order_date) AS next_order_date
    FROM orders
)
SELECT
    count(DISTINCT customer_id)                                       AS total_customers,
    count(DISTINCT CASE WHEN order_no = 2 THEN customer_id END)       AS repeat_customers,
    round(100.0 * count(DISTINCT CASE WHEN order_no = 2 THEN customer_id END)
                / count(DISTINCT customer_id), 2)                     AS repeat_rate_pct,
    median(CASE WHEN order_no = 1 THEN date_diff('day', order_date, next_order_date) END)
                                                                      AS median_days_to_2nd_order
FROM sequenced;


-- Q7. What does a typical basket look like? Averages hide the shape here, so
--     report percentiles alongside the mean.
WITH baskets AS (
    SELECT
        invoice,
        count(DISTINCT stock_code) AS distinct_items,
        sum(quantity)              AS units,
        sum(revenue)               AS basket_value
    FROM transactions
    GROUP BY invoice
)
SELECT
    round(avg(basket_value), 2)                                    AS mean_basket_value,
    round(quantile_cont(basket_value, 0.25), 2)                    AS p25,
    round(quantile_cont(basket_value, 0.50), 2)                    AS median,
    round(quantile_cont(basket_value, 0.75), 2)                    AS p75,
    round(quantile_cont(basket_value, 0.95), 2)                    AS p95,
    round(avg(distinct_items), 2)                                  AS mean_distinct_items,
    round(avg(units), 2)                                           AS mean_units
FROM baskets;


-- Q8. Top 3 products in each of the largest markets. RANK inside a partition,
--     filtered with QUALIFY so no extra subquery is needed.
WITH top_countries AS (
    SELECT country
    FROM transactions
    GROUP BY country
    ORDER BY sum(revenue) DESC
    LIMIT 6
),
country_product AS (
    SELECT
        t.country,
        mode(t.description)      AS description,
        sum(t.revenue)           AS revenue
    FROM transactions t
    JOIN top_countries c USING (country)
    GROUP BY t.country, t.stock_code
)
SELECT
    country,
    description,
    round(revenue, 2) AS revenue,
    RANK() OVER (PARTITION BY country ORDER BY revenue DESC) AS rank_in_country
FROM country_product
QUALIFY rank_in_country <= 3
ORDER BY country, rank_in_country;


-- Q9. Which products get returned most, relative to how much they sell? Raw
--     return counts just re-rank the bestsellers; the ratio is the signal.
--
--     Only unmatched returns count. A cancellation that reversed a sale had
--     that sale voided during cleaning, so counting it here would put a return
--     in the numerator whose sale is no longer in the denominator -- MEDIUM
--     CERAMIC TOP STORAGE JAR came out at a 2,183% return rate that way.
WITH sold AS (
    SELECT stock_code, mode(description) AS description, sum(quantity) AS units_sold
    FROM transactions
    GROUP BY stock_code
),
returned AS (
    SELECT stock_code, sum(abs(quantity)) AS units_returned
    FROM returns
    WHERE NOT is_matched
    GROUP BY stock_code
)
SELECT
    s.description,
    s.units_sold,
    coalesce(r.units_returned, 0) AS units_returned,
    round(100.0 * coalesce(r.units_returned, 0) / s.units_sold, 2) AS return_rate_pct
FROM sold s
LEFT JOIN returned r USING (stock_code)
-- Threshold is load-bearing, not cosmetic. 8 long-tail SKUs have unmatched
-- returns exceeding their in-window sales entirely -- the purchase predates
-- 2009-12-01, so there is nothing here to divide by. All 8 sold under 100
-- units, so this cutoff excludes them; the highest rate reported is ~64%.
WHERE s.units_sold >= 500
ORDER BY return_rate_pct DESC
LIMIT 15;


-- Q10. When do customers actually order? Day of week and hour of day, which is
--      what any send-time or staffing decision hangs on.
SELECT
    dayname(invoice_date)                            AS day_of_week,
    extract(hour FROM invoice_date)                  AS hour_of_day,
    count(DISTINCT invoice)                          AS orders,
    round(sum(revenue), 2)                           AS revenue
FROM transactions
GROUP BY day_of_week, hour_of_day, dayofweek(invoice_date)
ORDER BY dayofweek(invoice_date), hour_of_day;


-- Q11. Where does revenue sit across price points? Cheap-and-many versus
--      expensive-and-few is a merchandising question, not a pricing one.
SELECT
    CASE
        WHEN price <  1  THEN 'a. under 1'
        WHEN price <  3  THEN 'b. 1 - 3'
        WHEN price <  5  THEN 'c. 3 - 5'
        WHEN price < 10  THEN 'd. 5 - 10'
        WHEN price < 20  THEN 'e. 10 - 20'
        ELSE                  'f. 20+'
    END                                              AS price_band,
    count(*)                                         AS line_items,
    sum(quantity)                                    AS units,
    round(sum(revenue), 2)                           AS revenue,
    round(100.0 * sum(revenue) / sum(sum(revenue)) OVER (), 2) AS pct_of_revenue
FROM transactions
GROUP BY price_band
ORDER BY price_band;


-- Q12. How do the RFM segments differ in behaviour, and where is revenue at
--      risk? Joins the segmentation back to raw behaviour as a sanity check --
--      if 'Champions' don't have the highest order counts, the scoring is wrong.
SELECT
    segment,
    count(*)                                    AS customers,
    round(avg(recency_days), 1)                 AS avg_days_since_last_order,
    round(avg(frequency), 2)                    AS avg_orders,
    round(avg(avg_order_value), 2)              AS avg_order_value,
    round(sum(monetary), 2)                     AS revenue,
    round(100.0 * sum(monetary) / sum(sum(monetary)) OVER (), 2) AS pct_of_revenue
FROM rfm
GROUP BY segment
ORDER BY revenue DESC;
