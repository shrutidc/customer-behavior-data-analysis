-- RFM segmentation.
--
-- Recency  = days between a customer's last order and the dataset's cutoff
-- Frequency= distinct invoices (not line items -- one basket is one purchase)
-- Monetary = total revenue
--
-- Scores are quintiles via NTILE(5), not fixed thresholds. Fixed thresholds
-- ("frequency > 10 = loyal") bake this dataset's scale into the logic and break
-- on any other business; quintiles are relative to the customer base, so the
-- same SQL is meaningful on a different catalogue or currency.

CREATE OR REPLACE TABLE rfm AS
WITH cutoff AS (
    -- +1 day so the most recent customer scores recency = 1, not 0.
    SELECT max(invoice_date) + INTERVAL 1 DAY AS as_of FROM transactions
),
base AS (
    SELECT
        customer_id,
        -- Group by customer only. 11 customers order from more than one country,
        -- and grouping by (customer_id, country) splits them into two rows with
        -- half their spend each -- customer 12417 landed in both 'Champions'
        -- and 'Hibernating'. Country is reported from the most recent order so
        -- one customer is always exactly one row.
        arg_max(country, invoice_date)                       AS country,
        date_diff('day', max(invoice_date), (SELECT as_of FROM cutoff)) AS recency_days,
        count(DISTINCT invoice)                              AS frequency,
        round(sum(revenue), 2)                               AS monetary,
        round(sum(revenue) / count(DISTINCT invoice), 2)     AS avg_order_value,
        min(invoice_date)                                    AS first_purchase,
        max(invoice_date)                                    AS last_purchase
    FROM transactions
    GROUP BY customer_id
),
scored AS (
    SELECT
        *,
        -- DESC on recency: the largest gap since last order lands in tile 1 (worst),
        -- the smallest gap in tile 5 (best). Flipping this is the classic RFM bug.
        NTILE(5) OVER (ORDER BY recency_days DESC) AS r_score,
        NTILE(5) OVER (ORDER BY frequency ASC)     AS f_score,
        NTILE(5) OVER (ORDER BY monetary ASC)      AS m_score
    FROM base
)
SELECT
    *,
    concat(r_score, f_score, m_score) AS rfm_cell,
    CASE
        WHEN r_score >= 4 AND f_score >= 4 THEN 'Champions'
        WHEN r_score >= 3 AND f_score >= 3 THEN 'Loyal'
        WHEN r_score >= 4 AND f_score <= 2 THEN 'New / Promising'
        WHEN r_score <= 2 AND f_score >= 4 THEN 'Cannot Lose Them'
        WHEN r_score <= 2 AND f_score  = 3 THEN 'At Risk'
        WHEN r_score <= 2 AND f_score <= 2 THEN 'Hibernating'
        ELSE 'Needs Attention'
    END AS segment
FROM scored;

-- Segment rollup: size, revenue and share. This is the table the dashboard's
-- headline chart reads.
CREATE OR REPLACE TABLE rfm_segments AS
SELECT
    segment,
    count(*)                                                     AS customers,
    round(100.0 * count(*) / sum(count(*)) OVER (), 2)           AS pct_customers,
    round(sum(monetary), 2)                                      AS revenue,
    round(100.0 * sum(monetary) / sum(sum(monetary)) OVER (), 2) AS pct_revenue,
    round(avg(monetary), 2)                                      AS avg_customer_value,
    round(avg(frequency), 2)                                     AS avg_orders,
    round(avg(recency_days), 1)                                  AS avg_recency_days
FROM rfm
GROUP BY segment
ORDER BY revenue DESC;
