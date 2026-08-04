# Reports

Four documents, each answering one question. Read them in order for the whole
story, or jump straight to the one you need.

| | Document | Answers |
|---|---|---|
| 1 | [Findings](01_findings.md) | **What did the data say?** The business results, with numbers. |
| 2 | [Data quality](02_data_quality.md) | **Can I trust those numbers?** Every cleaning rule, what it cost, what it might get wrong. |
| 3 | [Methodology](03_methodology.md) | **How were they calculated?** RFM and cohort retention, and why they are built this way. |
| 4 | [Defects](04_defects.md) | **What went wrong on the way?** Five bugs found during the build, and how each was caught. |

### Which one do you want?

- **Skimming this project for the first time** → [Findings](01_findings.md). It is
  the only one written to be read without any context.
- **Checking whether the analysis is sound** → [Data quality](02_data_quality.md)
  then [Methodology](03_methodology.md). Between them they state every judgement
  call and every known limitation.
- **Interested in how it was built** → [Defects](04_defects.md). Four of the five
  bugs produced output that looked completely plausible, which is the point.

### Where the numbers come from

Nothing here is typed by hand. Every figure traces to a table the pipeline
builds, and the pipeline is rebuilt from the raw file by `make pipeline`:

| Table | Built by | Used in |
|---|---|---|
| `transactions`, `returns` | [`sql/01_clean.sql`](../sql/01_clean.sql) | everything |
| `quality_report` | [`sql/02_quality.sql`](../sql/02_quality.sql) | [Data quality](02_data_quality.md) |
| `rfm`, `rfm_segments` | [`sql/03_rfm.sql`](../sql/03_rfm.sql) | [Findings](01_findings.md), [Methodology](03_methodology.md) |
| `cohort_retention`, `retention_curve` | [`sql/04_cohort.sql`](../sql/04_cohort.sql) | [Findings](01_findings.md), [Methodology](03_methodology.md) |

To regenerate everything and check the figures for yourself:

```bash
make pipeline   # rebuild the tables (2s from the committed parquet)
make sql        # print all 12 business questions
make test       # 27 tests over the cleaning, RFM and cohort logic
```

The exploratory work that produced the cleaning rules in the first place is in
[`notebooks/01_exploration.ipynb`](../notebooks/01_exploration.ipynb).
