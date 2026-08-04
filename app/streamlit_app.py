"""Streamlit dashboard.

Builds its own in-memory database from the committed parquet at startup (see
get_connection). The modelling -- cleaning rules, RFM scoring, cohort
construction -- all happens in sql/ and is read here as finished tables;
the queries written inline below are presentation aggregates (monthly totals,
top-N lists) that exist only to feed a chart. The rule: nothing here should
define a business metric that sql/ doesn't already define.

Run with `make app`.
"""

import sys
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import streamlit as st

# Streamlit puts the script's own directory on sys.path, not the repo root, so
# `src` is not importable without this.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pipeline import build  # noqa: E402
from src.sources import DEFAULT_SOURCE, SOURCES  # noqa: E402

st.set_page_config(page_title="Customer Behavior Analysis", layout="wide")

# --- Theme ------------------------------------------------------------------
# One palette for every chart on every tab, anchored on the primaryColor in
# .streamlit/config.toml so the charts and the Streamlit chrome agree.
#
# Set through px.defaults rather than per figure. That is the whole point: a
# chart added later inherits the palette automatically and *cannot* be off
# theme, which is how the previous version drifted into a Pastel treemap next
# to a red/blue bar chart next to a "Blues" heatmap.

PRIMARY = "#2563eb"

# Categorical: distinct in hue and in lightness, so the series stay separable
# in greyscale and for the most common colour-vision deficiencies.
CATEGORICAL = [
    PRIMARY,    # blue
    "#0d9488",  # teal
    "#f59e0b",  # amber
    "#e11d48",  # rose
    "#7c3aed",  # violet
    "#65a30d",  # lime
    "#64748b",  # slate
]

# Sequential: a single-hue ramp to PRIMARY, for heatmaps and any
# magnitude-encoded colour.
SEQUENTIAL = [
    "#f8fafc", "#e0ecfe", "#c7dcfd", "#9dc3fb",
    "#6ea6f8", "#4285f0", PRIMARY, "#1d4ed8",
]

px.defaults.template = "plotly_white"
px.defaults.color_discrete_sequence = CATEGORICAL
px.defaults.color_continuous_scale = SEQUENTIAL


@st.cache_resource
def get_connection(source_name: str):
    """Build the analysis tables in memory from the committed parquet (~0.7s).

    Deliberately not opening the on-disk database. Two reasons: DuckDB allows a
    single writer, so holding that file would block `make pipeline` while the
    dashboard is running; and deploying needs only the small parquet in the repo
    rather than a database binary. Same SQL either way -- this calls the
    pipeline's own build(), so the dashboard cannot drift from the pipeline.

    Cached per source, so switching datasets rebuilds once and then stays warm.
    """
    source = SOURCES[source_name]
    if not source.parquet.exists():
        st.error(f"No data for {source.label}. Run `make pipeline-all` first.")
        st.stop()
    con = duckdb.connect(":memory:")
    con.execute(f"CREATE VIEW raw AS SELECT * FROM read_parquet('{source.parquet}')")
    build(con)
    return con


@st.cache_data
def q(sql: str, source_name: str) -> pd.DataFrame:
    return get_connection(source_name).execute(sql).df()


st.title("Customer Behavior Analysis")

# Two datasets, one pipeline. Switching here re-runs the identical SQL over a
# completely different business -- which is the point of the comparison.
source_name = st.selectbox(
    "Dataset",
    options=list(SOURCES),
    index=list(SOURCES).index(DEFAULT_SOURCE),
    format_func=lambda n: SOURCES[n].label,
)
SOURCE = SOURCES[source_name]
CCY = SOURCE.currency
st.caption(f"{SOURCE.label} · built with DuckDB + Streamlit")

overview, rfm_tab, cohort_tab, quality_tab = st.tabs(
    ["Overview", "RFM Segments", "Cohort Retention", "Data Quality"]
)

# --- Overview ---------------------------------------------------------------
with overview:
    kpi = q("""
        SELECT
            count(DISTINCT customer_id) AS customers,
            count(DISTINCT invoice)     AS orders,
            sum(revenue)                AS revenue,
            sum(revenue) / count(DISTINCT invoice) AS aov,
            count(DISTINCT invoice) * 1.0 / count(DISTINCT customer_id) AS orders_per_customer
        FROM transactions
    """, source_name).iloc[0]

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Customers", f"{kpi.customers:,.0f}")
    c2.metric("Orders", f"{kpi.orders:,.0f}")
    c3.metric("Revenue", f"{CCY}{kpi.revenue / 1e6:,.1f}M")   # full figure truncates in a 5-column row
    c4.metric("Avg order value", f"{CCY}{kpi.aov:,.2f}")
    c5.metric("Orders / customer", f"{kpi.orders_per_customer:,.2f}")

    monthly = q("""
        SELECT date_trunc('month', invoice_date) AS month,
               sum(revenue) AS revenue,
               count(DISTINCT invoice) AS orders,
               count(DISTINCT customer_id) AS active_customers
        FROM transactions GROUP BY month ORDER BY month
    """, source_name)
    st.plotly_chart(
        px.line(monthly, x="month", y="revenue", markers=True, title="Monthly revenue"),
        width="stretch",
    )

    left, right = st.columns(2)
    split = q("""
        WITH first_purchase AS (
            SELECT customer_id, date_trunc('month', min(invoice_date)) AS cohort_month
            FROM transactions GROUP BY customer_id
        )
        SELECT date_trunc('month', t.invoice_date) AS month,
               sum(CASE WHEN date_trunc('month', t.invoice_date) = f.cohort_month
                        THEN t.revenue ELSE 0 END) AS new_customers,
               sum(CASE WHEN date_trunc('month', t.invoice_date) > f.cohort_month
                        THEN t.revenue ELSE 0 END) AS returning_customers
        FROM transactions t JOIN first_purchase f USING (customer_id)
        GROUP BY month ORDER BY month
    """, source_name)
    left.plotly_chart(
        px.area(
            split.melt(id_vars="month", var_name="source", value_name="revenue"),
            x="month", y="revenue", color="source",
            title="Revenue: newly acquired vs returning customers",
        ),
        width="stretch",
    )

    regions = q("""
        SELECT region, sum(revenue) AS revenue, count(DISTINCT customer_id) AS customers
        FROM transactions GROUP BY region
        HAVING count(DISTINCT customer_id) >= 5
        ORDER BY revenue DESC LIMIT 10
    """, source_name)
    right.plotly_chart(
        px.bar(regions, x="revenue", y="region", orientation="h",
               title="Top markets by revenue")
        .update_yaxes(categoryorder="total ascending"),
        width="stretch",
    )

    st.subheader("Top products")
    st.dataframe(
        q("""
            SELECT mode(description) AS product,
                   sum(quantity) AS units,
                   round(sum(revenue), 2) AS revenue
            FROM transactions GROUP BY stock_code
            ORDER BY revenue DESC LIMIT 20
        """, source_name),
        width="stretch", hide_index=True,
    )

# --- RFM --------------------------------------------------------------------
with rfm_tab:
    segments = q("SELECT * FROM rfm_segments", source_name)

    st.markdown(
        "Customers scored 1–5 on **R**ecency, **F**requency and **M**onetary value "
        "using percentiles, then grouped into segments."
    )

    # RFM's segment names assume a business people come back to. Where almost
    # nobody does, frequency and monetary carry no signal, the scoring collapses
    # to a recency split, and the labels actively mislead -- calling a customer
    # with 1.04 orders a "Champion" is wrong. Detected from the data rather than
    # hardcoded per source, so a third dataset gets the same guard for free.
    if segments.avg_orders.max() < 1.5:
        st.warning(
            f"**These labels do not mean what they normally mean.** Every segment here "
            f"averages ~{segments.avg_orders.mean():.1f} orders, so frequency and monetary "
            "value carry almost no signal and the scoring has collapsed into a pure "
            "recency split — recent, middling, old. A customer with one order is not a "
            "*Champion*, and *Cannot Lose Them* here describes people who bought once, "
            "over a year ago.\n\n"
            "RFM is the wrong instrument for a business with this little repeat purchase. "
            "It belongs on acquisition cost and first-order economics instead. "
            "See `reports/05_two_sources.md`."
        )

    left, right = st.columns(2)
    left.plotly_chart(
        # Discrete colour per segment, not a continuous scale. With a continuous
        # scale the implicit root tile takes its colour from the colour axis,
        # which paints a near-black frame around the whole treemap and ignores
        # root_color. Average customer value moves to the hover, so nothing is
        # lost -- the colourbar it needed was the least readable part anyway.
        px.treemap(segments, path=["segment"], values="customers",
                   color="segment",
                   custom_data=["pct_customers", "avg_customer_value", "revenue"],
                   title="Segment size (share of customers)")
        .update_traces(
            root_color="white",
            texttemplate="<b>%{label}</b><br>%{value:,} customers",
            hovertemplate=(
                "<b>%{label}</b><br>"
                "%{value:,} customers (%{customdata[0]:.1f}%)<br>"
                "Avg value " + CCY + "%{customdata[1]:,.0f}<br>"
                "Revenue " + CCY + "%{customdata[2]:,.0f}"
                "<extra></extra>"
            ),
        )
        .update_layout(showlegend=False),
        width="stretch",
    )
    right.plotly_chart(
        px.bar(segments.melt(id_vars="segment", value_vars=["pct_customers", "pct_revenue"],
                             var_name="measure", value_name="pct"),
               x="pct", y="segment", color="measure", barmode="group", orientation="h",
               title="Share of customers vs share of revenue")
        .update_yaxes(categoryorder="total ascending"),
        width="stretch",
    )

    st.dataframe(segments, width="stretch", hide_index=True)

    st.subheader("Revenue concentration")
    pareto = q("""
        WITH customer_revenue AS (
            SELECT customer_id, sum(revenue) AS revenue FROM transactions GROUP BY customer_id
        )
        SELECT
            round(100.0 * row_number() OVER (ORDER BY revenue DESC) / count(*) OVER (), 2) AS pct_customers,
            round(100.0 * sum(revenue) OVER (ORDER BY revenue DESC
                    ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
                  / sum(revenue) OVER (), 2) AS pct_revenue
        FROM customer_revenue
    """, source_name)
    fig = px.line(pareto, x="pct_customers", y="pct_revenue",
                  title="Cumulative revenue by customer percentile",
                  labels={"pct_customers": "% of customers (highest spend first)",
                          "pct_revenue": "% of revenue"})
    fig.add_shape(type="line", x0=0, y0=0, x1=100, y1=100,
                  line=dict(dash="dot", color="#94a3b8"))
    st.plotly_chart(fig, width="stretch")

    st.subheader("Customer explorer")
    chosen = st.multiselect("Filter by segment", segments.segment.tolist())
    where = ""
    if chosen:
        names = ", ".join(f"'{s}'" for s in chosen)
        where = f"WHERE segment IN ({names})"
    st.dataframe(
        q(f"""
            SELECT customer_id, region, segment, rfm_cell, recency_days,
                   frequency, monetary, avg_order_value
            FROM rfm {where} ORDER BY monetary DESC LIMIT 500
        """, source_name),
        width="stretch", hide_index=True,
    )

# --- Cohorts ----------------------------------------------------------------
with cohort_tab:
    st.markdown(
        "Each row is the month a group of customers first bought. Moving right "
        "shows what share of that group came back N months later. Blank cells "
        "are periods the data doesn't cover yet, not zero retention."
    )

    cohort = q("SELECT * FROM cohort_retention", source_name)
    pivot = cohort.pivot(index="cohort_month", columns="period_number", values="retention_pct")
    pivot.index = pd.to_datetime(pivot.index).strftime("%Y-%m")

    # A grid of zeros is a real result, but it reads as a broken chart unless it
    # is named. Say what it means before the reader concludes the query failed.
    after_first = cohort[cohort.period_number > 0].retention_pct
    if len(after_first) and after_first.mean() < 5:
        st.warning(
            f"**Almost nobody comes back.** Retention after the first month averages "
            f"{after_first.mean():.1f}%, so this grid is very nearly all zeros — that is "
            "the finding, not a failed query. A marketplace people use once behaves "
            "exactly like this, and it is worth seeing what a cohort table looks like "
            "when there is genuinely nothing to retain."
        )

    st.plotly_chart(
        px.imshow(pivot, text_auto=".0f", aspect="auto",
                  labels=dict(x="Months since first purchase", y="Cohort", color="% retained"),
                  title="Cohort retention (%)"),
        width="stretch",
    )

    left, right = st.columns(2)
    curve = q("SELECT * FROM retention_curve", source_name)
    left.plotly_chart(
        px.line(curve, x="period_number", y="retention_pct", markers=True,
                title="Average retention curve (cohort-size weighted)",
                labels={"period_number": "Months since first purchase",
                        "retention_pct": "% retained"}),
        width="stretch",
    )
    sizes = cohort[cohort.period_number == 0][["cohort_month", "cohort_size"]]
    right.plotly_chart(
        px.bar(sizes, x="cohort_month", y="cohort_size", title="New customers acquired per month"),
        width="stretch",
    )

# --- Data quality -----------------------------------------------------------
with quality_tab:
    st.markdown(
        "Rows removed by each cleaning rule, measured against the raw file. "
        "Steps are counted independently, so they don't sum to the total dropped "
        "— a cancellation is also a negative quantity."
    )
    st.dataframe(q("SELECT * FROM quality_report", source_name), width="stretch", hide_index=True)
    st.markdown("Full write-up: `reports/02_data_quality.md`. Rules: `sql/01_clean.sql`.")

    st.subheader("Returns kept for analysis")
    st.dataframe(
        q("""
            SELECT date_trunc('month', invoice_date) AS month,
                   count(DISTINCT invoice) AS return_invoices,
                   round(sum(revenue), 2) AS returned_value
            FROM returns GROUP BY month ORDER BY month
        """, source_name),
        width="stretch", hide_index=True,
    )
