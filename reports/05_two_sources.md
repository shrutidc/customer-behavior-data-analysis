# Two sources, one pipeline

Every SQL step in this project — cleaning, the quality funnel, RFM, cohort
retention — runs unchanged over two unrelated datasets. Nothing below was
recomputed or hand-adjusted per source; `make compare` regenerates this table.

|                              | Online Retail II (UK wholesaler) | Olist (Brazilian marketplace) |
|------------------------------|---------------------------------|-------------------------------|
| Window                       | 2009-12 → 2011-12               | 2016-09 → 2018-09             |
| Customers                    | 5,838                           | 94,987                        |
| Orders                       | 36,267                          | 98,203                        |
| Revenue                      | £16,337,228                     | R$12,659,088                  |
| Avg order value              | £450.47                         | R$128.91                      |
| Orders per customer          | 6.21                            | 1.03                          |
| **Repeat rate**              | **72.4%**                       | **3.0%**                      |
| Retention, month 1           | 22.9%                           | 0.5%                          |
| Retention, month 12          | 22.4%                           | 0.1%                          |
| Customers for 80% of revenue | 23.8%                           | 45.1%                         |
| Top segment share of revenue | 71.2%                           | 41.0%                         |
| Rows kept after cleaning     | 71.9%                           | 90.5%                         |

## What the contrast says

**These are opposite businesses, and the same three metrics say so.** The UK
wholesaler is a reorder business: 6.2 orders per customer, 72% of them come
back, and a fifth are still active a year later. Olist is a marketplace where
customers arrive, buy one thing at a tenth of the order value, and effectively
never return — 0.1% retention at month 12 is indistinguishable from zero.

**Concentration inverts for a reason.** 23.8% of the wholesaler's customers
carry 80% of revenue; Olist needs 45.1%. That is not Olist being healthier — it
is the arithmetic of a base where almost everyone bought exactly once, so
spend cannot concentrate in a loyal core because there is no loyal core.

**RFM degrades into a recency split, and its labels stop meaning anything.**
Seven segments for Online Retail, **three** for Olist — and all three average
one order:

| Olist segment | Customers | Avg orders | Avg days since last order |
|---|---:|---:|---:|
| Champions | 38,084 | 1.04 | 97 |
| Loyal | 19,005 | 1.04 | 227 |
| Cannot Lose Them | 37,898 | 1.03 | 402 |

Only 2,887 of 94,987 customers ever placed a second order, so the frequency
axis has essentially no variance and the monetary axis tracks a single
purchase. What survives is recency, and the three "segments" are just recent,
middling and old.

**This is the honest limit of the method, and it is worth stating plainly: on
this dataset the segment names are wrong.** A customer with 1.04 orders is not
a Champion, and `Cannot Lose Them` describes people who bought once, 13 months
ago. The rules fire correctly; the vocabulary they were designed for assumes a
repeat-purchase business that Olist is not.

The useful conclusion is not "Olist has 38,084 Champions" — it is that RFM is
the wrong instrument here. A marketplace with a 3% repeat rate should be
measured on acquisition cost and first-order economics, not on loyalty tiers
borrowed from retention analytics.

**Retention analysis needs a business that has retention.** The cohort heatmap
for Olist is a near-empty triangle. It is worth looking at precisely because it
shows what the method returns when there is nothing to find — a useful
calibration for anyone who has only ever seen cohort charts on data chosen to
make them look good.

## What this demonstrates about the pipeline

Adding Olist required writing **one function** in
[`src/sources.py`](../src/sources.py) and **no SQL changes at all**.

That is only possible because the two judgements that genuinely cannot be
shared — what counts as a cancellation, and what counts as a product rather
than a delivery fee — are settled per source and handed to the shared SQL as
two boolean columns:

| | Online Retail II | Olist |
|---|---|---|
| Cancellation | invoice prefixed `C`, negative quantity | `order_status = 'canceled'` |
| Product | stock code matches `^[0-9]{5}` | every row (no fee SKUs) |
| Customer identity | `Customer ID` | `customer_unique_id`, **not** `customer_id` |
| Region means | country | Brazilian state |

Everything after that line is common, which is why `region` is called `region`
and not `country`: the two sources mean different things by it, and naming a
Brazilian state a country would be a lie in a column name.

### The trap Olist sets

`customer_id` in Olist is **regenerated for every order** — 99,441 of them for
96,096 actual people. Grouping by it reports every customer as a one-time
buyer, flatlines the cohort chart at 0% and makes the RFM frequency axis
constant. The real person is `customer_unique_id`.

This is the same class of mistake as [defect 3](04_defects.md#3-rfm-double-counted-11-customers)
in the other dataset: getting the customer *grain* wrong while every total still
foots correctly.

---

*Regenerate with `make pipeline-all && make compare`.*
