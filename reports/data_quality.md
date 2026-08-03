# Data quality

Every number here is produced by `sql/02_quality.sql` and stored in the
`quality_report` table, so it is regenerated on each `make pipeline` rather than
copied by hand. The rules themselves live in `sql/01_clean.sql`.

## The funnel

Starting from 1,067,371 raw rows, 767,349 (71.9%) survive cleaning.

| Rule | Rows | % of raw | Gross revenue involved |
|---|---:|---:|---:|
| Raw rows | 1,067,371 | 100.00% | £19,287,251 |
| Exact duplicate rows | 34,335 | 3.22% | — |
| Missing `customer_id` | 235,151 | 22.03% | £2,565,542 |
| Cancellations (`invoice` starts with `C`) | 19,104 | 1.79% | −£1,462,051 |
| Non-product stock codes | 4,790 | 0.45% | £674,892 |
| Quantity ≤ 0, not a cancellation | 3,393 | 0.32% | £0 |
| Price ≤ 0 | 6,019 | 0.56% | −£158,676 |
| Sales voided by a matching cancellation | 9,228 | 0.86% | £731,340 |
| **Clean transactions kept** | **767,349** | **71.89%** | **£16,337,228** |

Steps are measured independently against the raw file, so they do not sum to the
total dropped — a cancellation is also a negative quantity, and both facts are
worth knowing separately.

## Decisions and why

**Missing `customer_id` — dropped (22% of rows, £2.57M).**
The single largest cut. These are almost certainly real sales, so total revenue
here is not the company's true revenue. But every question in this project is
about *customers*, and a row with no customer cannot be attributed, cohorted or
segmented. Keeping them would mean two different revenue figures floating around
the same dashboard. Documented rather than hidden: if the question were "what
did we sell", not "who bought it", this rule would be wrong.

**Cancellations — separated, not deleted.**
Invoices prefixed `C` carry negative quantities. They are excluded from
`transactions` but kept in a `returns` table, because return rate is a
behavioural signal in its own right.

Each cancellation carries an `is_matched` flag. 6,346 of them (£554,395) reverse
a sale that cleaning then voided — that pair nets to zero and belongs on neither
side of a ratio. The remaining 12,044 (£530,418) are genuine returns against
items still counted as sold, giving a **return rate of 3.25%** of clean revenue.

Getting this wrong is not a rounding error. Counting matched cancellations as
returns put MEDIUM CERAMIC TOP STORAGE JAR at a **2,183% return rate** — 74,494
units returned against 3,412 sold, because the 74,215-unit sale had been voided
out of the denominator.

**Sales later cancelled — voided (this is the one that mattered).**
The source has no key linking a `C` invoice back to the order it cancels.
Dropping the cancellation while keeping the original sale inflates revenue by
everything that was later returned. Two orders make the problem concrete:

| Invoice | Product | Qty | Placed | Cancelled | Value |
|---|---|---:|---|---|---:|
| 581483 / C581484 | PAPER CRAFT, LITTLE BIRDIE | 80,995 | 2011-12-09 09:15 | 09:27 | £168,470 |
| 541431 / C541433 | MEDIUM CERAMIC TOP STORAGE JAR | 74,215 | 2011-01-18 10:01 | 10:17 | £77,184 |

Those two alone are £245,653. Left in, "PAPER CRAFT, LITTLE BIRDIE" ranks as the
3rd highest-revenue product in the catalogue on an order that was reversed 12
minutes later, and customer 16446 scores as a top-value customer on £168,472 of
revenue that never existed. Their real lifetime spend is **£2.90**.

Across the whole dataset this is 9,228 lines and £731,340 — **4.3% of revenue**
before the fix. Matching is a heuristic (customer + SKU + exact quantity, with
the cancellation dated on or after the sale) because no true key exists. It can
over-void when a customer bought the same SKU at the same quantity twice and
returned only one; that errs toward understating revenue, which is the safer
direction for a metric anyone plans against.

**Non-product stock codes — dropped (4,790 rows, £674,892).**
Postage, bank charges, samples, gift vouchers, manual adjustments and test rows.
Matched by format (`^[0-9]{5}`) rather than an enumerated blocklist: real SKUs
are five digits with an optional letter suffix, and a list of exceptions goes
stale the moment someone adds a new fee code.

**Zero and negative prices — dropped (6,019 rows).**
Giveaways, write-offs and adjustment lines. They distort average order value and
price-band analysis while contributing nothing to revenue.

**Exact duplicate rows — deduplicated (34,335 rows, 3.2%).**
Identical on all eight columns including timestamp to the minute. Genuinely
re-ordering the same item within the same minute on the same invoice is not
plausible, so these are treated as an export artefact.

## Known limits

- **Not the company's real revenue.** With 22% of rows unattributed, every figure
  in this project describes the identifiable-customer subset.
- **One market dominates.** The UK is 83.5% of revenue. Country comparisons carry
  a `HAVING count(DISTINCT customer_id) >= 5` filter, without which single-customer
  countries produce meaningless per-customer averages. EIRE is excluded by that
  filter despite £586k of revenue — it has 3 customers.
- **This is a wholesale-leaning business.** Median basket is £300 and 20.9
  distinct items. Consumer-retail intuitions about basket size and repeat rate do
  not transfer.
- **11 customers order from more than one country.** `customer_id` is the
  identity, not `(customer_id, country)` — grouping by both splits those
  customers in two. RFM reports the country of their most recent order, so
  country totals attribute each customer to exactly one market.
- **Some returns have no purchase.** 8 SKUs (367 units) carry unmatched
  cancellations larger than everything sold of that SKU inside the window,
  because the original purchase predates 2009-12-01. Return-rate reporting
  filters to SKUs with 500+ units sold, which excludes all of them.
- **The window ends mid-month.** Data stops 2011-12-09, so December 2011 is a
  partial month and will always look like a decline on a monthly chart.
- **The first cohort is not a real cohort.** December 2009 retains 35–50% in
  later periods against ~20% for every cohort after it. That group is not
  unusually loyal — it is the pre-existing customer base, which by definition
  first *appears* in the first month of the data. Its true first purchase
  happened before the window opens. Read the Dec 2009 row as a ceiling
  artefact, not a benchmark.
