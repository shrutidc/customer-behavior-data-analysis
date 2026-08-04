# Methodology

How the two models in this project are built, and why they are built that way.
Both are pure SQL — [`sql/03_rfm.sql`](../sql/03_rfm.sql) and
[`sql/04_cohort.sql`](../sql/04_cohort.sql) — and both are covered by
[`tests/test_features.py`](../tests/test_features.py).

---

## RFM segmentation

Every customer is scored on three axes, then the three scores are combined into
a named segment.

| Axis | Definition | Better is |
|---|---|---|
| **R**ecency | Days between their last order and the dataset cutoff | lower |
| **F**requency | Count of distinct invoices | higher |
| **M**onetary | Total revenue | higher |

### Frequency counts invoices, not line items

An order for 30 different products is one purchase decision, not 30. Counting
rows would rank a customer who places one enormous order above a customer who
comes back every month — the opposite of what "frequency" is supposed to
capture.

### Scores are percentiles, not fixed thresholds

Each axis is scored from the customer's percentile position, so a score of 5
means "top 20% of this customer base" rather than "crossed a number someone
picked".

The fixed-threshold alternative — `frequency > 10 = loyal` — has two problems.
It bakes this dataset's scale into the logic, so the same SQL silently
misclassifies everyone on a business with a different order cadence or currency.
And it needs re-tuning every time the business grows. Percentiles are relative by
construction, so the segmentation keeps meaning the same thing as the data
changes.

### Why `cume_dist()` and not `NTILE(5)`

`NTILE(5)` is the usual way to do this and it is wrong here.

NTILE guarantees five **equal-sized** buckets. To do that when many customers
share the same value, it has to split that tied group across a bucket boundary —
and it chooses which rows go on which side by whatever order the query engine
happened to produce. Most customers in this dataset have one or two orders, so
those ties are enormous.

The consequences were both real and both bad:

- **Results were not reproducible.** Running the identical query on identical
  data moved `New / Promising` between 312 and 510 customers, and `Champions`
  between 1,438 and 1,536.
- **Identical customers got different segments.** Two customers with the same
  recency, frequency and spend could score (4,4,4) and (3,3,3).

`cume_dist()` returns the same value for tied rows by definition, so equal
behaviour always scores equally and the output is stable. It returns a value in
(0, 1], so `ceil(cume_dist() * 5)` always lands in 1–5.

```sql
CAST(ceil(cume_dist() OVER (ORDER BY recency_days DESC) * 5) AS INTEGER) AS r_score
```

**The trade-off is that buckets are no longer equal-sized.** 19% of customers
land in `Hibernating` and 27% in `Champions`, because the underlying tie
structure says so. That is the honest answer — the equal-sized version was only
equal because it was breaking ties at random.

One visible consequence: `Hibernating`, `Needs Attention` and `New / Promising`
now all average **exactly 1.0 orders**. Every single-order customer scores the
same on frequency, so they separate cleanly on recency instead of being sprayed
across neighbouring buckets. The segmentation reads better as a result.

`test_scoring_is_reproducible` and
`test_customers_with_identical_behaviour_score_identically` pin both properties.
See [Defects](04_defects.md) §6.

### Recency is ranked descending

```sql
CAST(ceil(cume_dist() OVER (ORDER BY recency_days DESC) * 5) AS INTEGER) AS r_score
```

Recency is the one axis where a *smaller* number is better, so it sorts opposite
to the other two. Getting this backwards produces a clean-looking segmentation
in which the "best" customers are the ones who left longest ago — an error that
is very hard to spot downstream, because nothing about the output looks broken.
`test_recency_score_is_inverted` pins it.

### Segment rules

Applied in order; the first match wins.

| Segment | Rule | Meaning |
|---|---|---|
| Champions | R ≥ 4 and F ≥ 4 | Recent, frequent, high value |
| Loyal | R ≥ 3 and F ≥ 3 | Solid, regular |
| New / Promising | R ≥ 4 and F ≤ 2 | Just arrived, not yet a habit |
| Cannot Lose Them | R ≤ 2 and F ≥ 4 | Was excellent, has gone quiet |
| At Risk | R ≤ 2 and F = 3 | Was regular, has gone quiet |
| Hibernating | R ≤ 2 and F ≤ 2 | Tried once, long ago |
| Needs Attention | everything else | Middling on both |

`Cannot Lose Them` and `At Risk` are the pair worth acting on: proven repeat
buyers who stopped. `Hibernating` looks alarming on customer count but is mostly
people who bought once and never returned — a much weaker signal.

### One customer, one row

Grouping is by `customer_id` alone. 11 customers order from more than one
country, and grouping by `(customer_id, country)` splits them into two rows with
half their spend each — see [Defects](04_defects.md). Country is reported from
the customer's most recent order via `arg_max(country, invoice_date)`.

---

## Cohort retention

A customer's **cohort** is the calendar month of their first ever purchase.
`period_number` is months elapsed since then, so period 0 is the cohort's own
month and retention there is always 100%.

Retention at period *n* = customers from that cohort who ordered in month *n*,
divided by the cohort's original size.

### The grid is generated, then activity is joined onto it

The obvious implementation aggregates actual orders by cohort and period. It is
also wrong: a month in which a cohort bought nothing produces **no row at all**,
so the heatmap shows a gap. A gap reads as "no data", when the truth is "0% came
back" — a materially different statement, and the pessimistic months are exactly
the ones that vanish.

So the full cohort × period grid is generated first and activity is `LEFT JOIN`ed
onto it, with `coalesce(..., 0)`. `test_inactive_months_are_zero_filled_not_missing`
pins this.

### Periods are capped at what is observable

```sql
WHERE p.period_number <= date_diff('month', c.cohort_month, (SELECT m FROM last_month))
```

A cohort formed one month before the data ends *cannot* have a month-12
retention figure. Zero-filling it anyway would invent a collapse that is really
just the edge of the extract, and would drag any average computed down the
column. `test_periods_beyond_observable_range_are_excluded` pins it.

This is why the heatmap is a triangle: the blank upper-right is genuinely
unobservable, not missing.

### The average curve is weighted and truncated

`retention_curve` weights by cohort size (`sum(active) / sum(cohort_size)`)
rather than averaging the percentages, so a 20-customer cohort does not carry
the same weight as a 900-customer one.

It also reports only periods observed by **at least 3 cohorts**
(`HAVING count(*) >= 3`). Beyond that point the curve is one or two small
cohorts' noise, and presenting it as a trend would be misleading.

### The first cohort is not a real cohort

December 2009 retains at 35–50% against ~20% for every subsequent cohort. Those
customers are not unusually loyal — they are the **pre-existing customer base**,
which by definition all "first appears" in the first month of any extract. Their
true first purchase predates the window.

Read the top row of the heatmap as an artefact. This is a general property of
cohort analysis on a fixed extract, not a quirk of this dataset.

---

## Where the analysis stops

Deliberately not included, and why:

- **No churn model.** Churn here would need an invented label (a time cutoff),
  and with a plateauing retention curve the "churned" class is poorly defined —
  a customer silent for 6 months is behaving normally, not leaving. A model
  trained on an arbitrary cutoff would mostly learn the cutoff.
- **No CLV projection.** Two years of a strongly seasonal business is thin for
  extrapolating lifetime value, and probabilistic CLV models assume a purchase
  process this data may not satisfy.
- **No market basket analysis.** Genuinely well suited to this dataset — it is
  true basket-level transactional data — and a reasonable next addition.

---

*Results: [Findings](01_findings.md) · Caveats: [Data quality](02_data_quality.md)*
