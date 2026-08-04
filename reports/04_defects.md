# Defects

Six bugs found while building this project. Five of the six produced output that
looked entirely reasonable — which is the reason this document exists.

Every one is now covered by a test, and each test was checked to **fail against
the old code** before being kept. A regression test that passes both before and
after proves nothing.

---

## 1. Cancelled sales inflated revenue by 4.3%

**Symptom** — none. Every figure looked plausible.

Cancellations are separate invoices prefixed `C` carrying negative quantities.
The first cleaning pass dropped them, which is correct, but *kept the original
sale they reversed*. Revenue therefore included every order that was later
cancelled.

Two orders make it concrete:

| Invoice | Product | Qty | Placed | Cancelled | Value |
|---|---|---:|---|---|---:|
| 581483 / C581484 | PAPER CRAFT, LITTLE BIRDIE | 80,995 | 2011-12-09 09:15 | 09:27 | £168,470 |
| 541431 / C541433 | MEDIUM CERAMIC TOP STORAGE JAR | 74,215 | 2011-01-18 10:01 | 10:17 | £77,184 |

Both were reversed within about 15 minutes. Left in, "PAPER CRAFT, LITTLE
BIRDIE" ranked as the **3rd highest-revenue product in the catalogue**, and
customer 16446 scored as a top-value customer on £168,472 that never existed.
Their real lifetime spend is **£2.90**.

Across the dataset: 9,228 lines, £731,340, **4.3% of revenue**.

**Found by** looking at the largest orders individually instead of trusting the
aggregate — the outlier check in
[`notebooks/01_exploration.ipynb`](../notebooks/01_exploration.ipynb) §5.

**Fix** — the source has no key linking a cancellation to its original order, so
[`sql/01_clean.sql`](../sql/01_clean.sql) matches on customer + SKU + exact
quantity with the cancellation dated on or after the sale, and voids the sale.
The heuristic and its failure mode are documented at the rule.

---

## 2. The fix broke the return rate — 2,183% for one product

**Symptom** — a return rate above 100%, which is impossible.

Fixing defect 1 removed voided sales from `transactions`, but their
cancellations were still sitting in `returns`. Any ratio of the two now had a
numerator containing items its denominator had deliberately excluded.

MEDIUM CERAMIC TOP STORAGE JAR: 74,494 units returned against 3,412 sold —
**2,183%**.

This is the most instructive bug of the six. The fix for defect 1 was correct
in isolation and still broke a different, previously-correct metric, because the
two shared an assumption that was no longer true.

**Found by** an invariant check written after the fix, not by the fix's own
tests — which all passed.

**Fix** — one shared `valid_sales` view now defines the sale set, and both the
"void this sale" predicate and the `returns.is_matched` flag read from it, as
exact mirrors of each other. Only *unmatched* returns — where the item is still
counted as sold — enter a return rate. Matched pairs net to zero and appear on
neither side. Highest rate reported is now 63.9%.

---

## 3. RFM double-counted 11 customers

**Symptom** — none in aggregate. The segment table summed to 100%.

`sql/03_rfm.sql` grouped by `(customer_id, country)`. 11 customers order from
more than one country, so each was split into two rows with part of their spend
in each — then scored and segmented independently.

Customer 12417 was simultaneously **`Champions` and `Hibernating`**:

| customer_id | country | frequency | monetary | segment |
|---|---|---:|---:|---|
| 12417 | Belgium | 18 | £5,452 | Champions |
| 12417 | Spain | 2 | £526 | Hibernating |

`rfm` had 5,849 rows for 5,838 customers. Small enough to never notice, and it
corrupted the identity the whole model rests on.

**Found by** asserting `count(*) = count(DISTINCT customer_id)` — an invariant
worth checking on any table whose grain is supposed to be one row per entity.

**Fix** — group by `customer_id` alone; report country from the most recent
order with `arg_max(country, invoice_date)`.

---

## 4. `make sql` silently did nothing

**Symptom** — no output, and **exit code 0**.

The `sql` target shares a name with the `sql/` directory. Make saw a directory
of that name, decided the target was already up to date, and ran nothing —
successfully. `data` and `app` were already in `.PHONY`; `sql` had been missed.

A documented command in the README did no work and reported success.

**Found by** running the documented commands in a fresh clone. It was invisible
during development because the underlying script had always been run directly as
`python -m src.run_queries`.

**Fix** — add `sql` to `.PHONY`, and verify every target resolves to a real
command.

---

## 5. A fresh clone downloaded 44 MB for nothing

**Symptom** — a slow first run, and nothing else.

`download()` guarded on the `.xlsx` workbook. A fresh clone has the committed
parquet and *no* workbook — so `make pipeline` dutifully fetched and unzipped
44 MB to produce a file that nothing downstream ever opens, because
`to_parquet()` then returned immediately.

**Found by** cloning the pushed repo and timing `make pipeline`.

**Fix** — guard on the artefact the pipeline actually reads. Fresh-clone
pipeline went from a multi-minute download to **2 seconds**.

---

## 6. The segmentation was non-deterministic

**Symptom** — none, unless you ran it twice.

`sql/03_rfm.sql` scored each axis with `NTILE(5)`. NTILE guarantees five
equal-sized buckets, so where many customers share a value it splits that tied
group across a boundary and decides which rows go where by whatever order the
engine produced. Most customers here have one or two orders, so the ties are
enormous.

Running the identical query on identical data four times:

| Segment | run 1 | run 2 | run 3 | run 4 |
|---|---:|---:|---:|---:|
| Champions | 1,530 | 1,536 | 1,438 | 1,450 |
| New / Promising | 312 | 313 | 451 | 510 |
| Cannot Lose Them | 326 | 290 | 309 | 423 |
| At Risk | 408 | 418 | 442 | 511 |

Every published segment figure was one roll of the dice, and `New / Promising`
varied by 63% between runs. Worse, two customers with **identical** recency,
frequency and spend could score (4,4,4) and (3,3,3) — landing in different
segments for no reason at all.

**Found by** reading segment counts off the dashboard treemap and noticing they
disagreed with the numbers in these reports. Both were "correct"; they were just
different runs.

**Fix** — score with `cume_dist()` instead, which gives tied rows the same value
by definition. Deterministic across runs, and equal behaviour now scores equally.
Buckets are no longer equal-sized, which is the honest outcome. See
[Methodology](03_methodology.md).

---

## What generalises

- **Plausible output is not correct output.** Only defect 2 announced itself; the
  other five had to be gone looking for.
- **A fix can break a metric it never touched.** Defect 1's fix silently
  invalidated the return rate. Invariant checks caught what unit tests did not.
- **Check the grain.** `count(*) = count(DISTINCT id)` would have caught defect 3
  the moment the table was written.
- **Test the documented interface, not the code underneath.** Defects 4 and 5
  were only reachable by running the published commands in a clean clone.
- **A test that never failed proves nothing.** Each test here was run against the
  broken version first.
- **Run it twice.** Defect 6 was invisible to every single-run check, including
  a full test suite. Any query with ties and a bucketing function should be
  suspected of non-determinism until proven otherwise.
