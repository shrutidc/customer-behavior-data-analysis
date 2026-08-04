# Findings

Analysis of 767,349 transactions from a UK online giftware retailer, December
2009 to December 2011.

**5,838 customers · 36,267 orders · £16.3M revenue · £450 average order value**

Confidence in these numbers depends on the cleaning decisions in
[Data quality](02_data_quality.md); the two most important are that 22% of raw
rows have no customer attached and are excluded, and that sales later cancelled
are voided rather than counted.

---

## 1. A quarter of the customers bring in seven-tenths of the revenue

The top **23.8%** of customers by spend account for 80% of revenue. Splitting the
base by RFM score sharpens it further — `Champions`, at 27% of the customers,
are **71% of revenue**.

| Segment | Customers | % of customers | % of revenue | Avg orders | Days since last order |
|---|---:|---:|---:|---:|---:|
| Champions | 1,576 | 27.0% | 71.2% | 14.7 | 21 |
| Loyal | 1,449 | 24.8% | 15.2% | 4.7 | 79 |
| Cannot Lose Them | 444 | 7.6% | 6.7% | 6.9 | 351 |
| At Risk | 755 | 12.9% | 3.6% | 2.3 | 400 |
| Hibernating | 1,130 | 19.4% | 2.3% | 1.0 | 474 |
| Needs Attention | 246 | 4.2% | 0.6% | 1.0 | 106 |
| New / Promising | 238 | 4.1% | 0.5% | 1.0 | 31 |

Read the two lapsed segments together. `Cannot Lose Them` and `At Risk` are
**1,199 customers — 20.5% of the base — carrying 10.3% of revenue**, and both
have gone roughly a year without ordering. That is the most concentrated
recoverable value in the dataset.

The contrast with `Hibernating` is the point: those 1,130 customers average
**exactly 1.0 orders**. They are people who tried once and never came back,
worth 2.3% of revenue between them. The lapsed segments are proven repeat
buyers — 2.3 and 6.9 orders on average — who stopped. Same effort, very
different odds.

## 2. Retention does not decay — it plateaus

22.9% of a cohort comes back in month 1. The number then stops falling:

| Months since first purchase | 1 | 3 | 6 | 12 | 18 |
|---|---:|---:|---:|---:|---:|
| Retained | 22.9% | 24.6% | 21.8% | 22.4% | 19.5% |

This is the most diagnostic result in the project. A consumer retail curve decays
steadily toward zero as people drift away. A curve that drops once and then holds
flat for eighteen months describes a **stable base on a reorder cycle** — the
signature of wholesale buyers restocking, not consumers being slowly lost.

The practical consequence: the leak is at the *first* step, not across the
lifetime. Customers who reach a second order tend to keep ordering. So the
question worth investing in is "why do 28% of buyers never place a second
order", not "how do we stop long-term churn" — the long term is not where the
loss is happening.

Two caveats on the cohort table, both in [Data quality](02_data_quality.md): the
December 2009 cohort is not a real cohort (it is the pre-existing base appearing
for the first time), and later cohorts have fewer observable periods.

## 3. The business runs on customers it already has

An average of **86%** of monthly revenue comes from customers acquired in an
earlier month. Newly acquired customers contribute the remaining ~14%.

**72.4%** of customers place a second order, and the median gap between first and
second order is **57 days**. That number is directly actionable: it is the
natural window for a reactivation trigger, and a customer silent much past ~60
days is behaving unlike the norm.

## 4. Growth is seasonal, and the peak is not December

| | Revenue |
|---|---:|
| November 2011 (peak) | £1.12M |
| November 2010 (peak) | £1.12M |
| February 2011 (floor) | £0.44M |

Revenue climbs from September, peaks in November at roughly **2.5× the
off-season floor**, then drops sharply. Both years repeat the pattern almost
exactly.

The peak lands in November rather than December because this is a supplier being
stocked *for* Christmas, not a shop selling *at* Christmas — its customers buy
early enough to have goods on their own shelves in time. Any capacity, stock or
cash-flow planning has to be built around an autumn peak.

(December 2011 shows as the lowest month at £343k, but the data stops on the
9th. It is a partial month, not a collapse.)

## 5. One market, and a few disproportionately valuable ones

| Country | Revenue | Customers | Revenue per customer |
|---|---:|---:|---:|
| United Kingdom | £13.64M | 5,325 | £2,562 |
| Netherlands | £543k | 22 | **£24,668** |
| Germany | £379k | 107 | £3,544 |
| France | £294k | 93 | £3,162 |
| Australia | £167k | 15 | **£11,111** |
| Switzerland | £92k | 22 | £4,195 |

The UK is 83.5% of revenue, so nothing here threatens it. The interesting column
is the last one: Netherlands and Australia customers are worth **4–10× a UK
customer** each. On 22 and 15 customers respectively those averages are fragile,
but they suggest a small number of high-volume international accounts rather than
a broad export business — worth confirming before drawing any conclusion.

Countries with fewer than 5 customers are excluded throughout; see
[Data quality](02_data_quality.md) for why, and which market that hides.

## 6. Revenue comes from cheap items sold in bulk

| Price band | % of revenue |
|---|---:|
| £1–£3 | 48.5% |
| £3–£5 | 18.2% |
| £5–£10 | 14.5% |
| under £1 | 13.1% |
| £10–£20 | 5.0% |
| £20+ | 0.8% |

Items under £5 are **79.8% of revenue**, and anything over £10 is essentially a
rounding error. Combined with a median basket of £300 across 20.9
distinct items, this is unambiguously a bulk business — the typical order is
many cheap lines, not a few expensive ones.

Best sellers by revenue:

| Product | Units | Revenue |
|---|---:|---:|
| REGENCY CAKESTAND 3 TIER | 22,913 | £263,712 |
| WHITE HANGING HEART T-LIGHT HOLDER | 86,556 | £233,640 |
| JUMBO BAG RED RETROSPOT | 87,828 | £158,385 |
| ASSORTED COLOUR BIRD ORNAMENT | 77,688 | £123,519 |
| PARTY BUNTING | 23,123 | £101,820 |

The cakestand is the exception that proves the rule: it reaches the top on a
quarter of the units of the bag below it, because it is priced far higher. Any
report ranking products by units alone would miss it entirely — which is why
question 2 in [`sql/05_business_questions.sql`](../sql/05_business_questions.sql)
ranks both ways and reports the gap.

---

## What this points to

1. **Fix first-to-second-order conversion.** The retention plateau says the
   lifetime is healthy once it starts. 27.6% of customers never start it.
2. **Work the 1,199 lapsed repeat buyers** (`At Risk` + `Cannot Lose Them`)
   before the 1,130 `Hibernating` one-time buyers. Similar headcount, 10.3% of
   revenue versus 2.3%, against people who have already demonstrated they
   reorder.
3. **Use the 57-day median** as the reactivation trigger rather than a round
   number like 90 days.
4. **Plan capacity for a November peak**, not a December one.

Each of these follows from a number above and could be checked against a longer
extract. None of them requires data this project does not have.

---

*Method: [Methodology](03_methodology.md) · Caveats: [Data quality](02_data_quality.md) · All 12 queries: `make sql`*
