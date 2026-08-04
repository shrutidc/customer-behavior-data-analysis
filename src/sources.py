"""Source adapters.

Each adapter downloads one dataset and normalises it to the canonical schema
below. Everything downstream -- cleaning, RFM, cohorts, the dashboard -- reads
only that schema and never learns which source it came from. Adding a third
dataset means writing one function here, not touching any SQL.

Canonical schema
----------------
    invoice          VARCHAR    one order / basket
    stock_code       VARCHAR    product identifier
    description      VARCHAR    product name
    quantity         INTEGER    negative on a cancellation
    invoice_date     TIMESTAMP  when the order was placed
    price            DOUBLE     unit price, source currency
    customer_id      VARCHAR    the *person*, stable across their orders
    region           VARCHAR    country (Online Retail) or state (Olist)
    is_cancellation  BOOLEAN    this row reverses a sale
    is_product       BOOLEAN    a real SKU, not postage / fees / adjustments

`region` rather than `country` because the two sources mean different things by
it, and calling a Brazilian state a country would be a lie in a column name.

The two boolean flags are the whole reason this file exists. Deciding what
counts as a cancellation, or as a product rather than a delivery charge, is the
one judgement that cannot be shared between datasets -- Online Retail marks
cancellations with a 'C' invoice prefix, Olist with an order_status. Everything
after that point is genuinely common, and lives in sql/.
"""

import urllib.request
import zipfile
from dataclasses import dataclass
from typing import Callable

import pandas as pd

from .config import RAW_DIR

# --- Online Retail II -------------------------------------------------------

ONLINE_RETAIL_URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"

ONLINE_RETAIL_COLUMNS = {
    "Invoice": "invoice",
    "StockCode": "stock_code",
    "Description": "description",
    "Quantity": "quantity",
    "InvoiceDate": "invoice_date",
    "Price": "price",
    "Customer ID": "customer_id",
    "Country": "region",
}


def load_online_retail() -> pd.DataFrame:
    """UCI Online Retail II: a UK giftware wholesaler, Dec 2009 - Dec 2011."""
    xlsx = RAW_DIR / "online_retail_II.xlsx"
    zip_path = RAW_DIR / "online_retail_II.zip"
    if not xlsx.exists():
        RAW_DIR.mkdir(parents=True, exist_ok=True)
        if not zip_path.exists():
            print(f"downloading {ONLINE_RETAIL_URL} (~44 MB, UCI is slow)...")
            urllib.request.urlretrieve(ONLINE_RETAIL_URL, zip_path)
        with zipfile.ZipFile(zip_path) as z:
            name = next(n for n in z.namelist() if n.endswith(".xlsx"))
            with z.open(name) as src, open(xlsx, "wb") as dst:
                dst.write(src.read())

    print("parsing xlsx (slow, ~1-2 min)...")
    sheets = pd.read_excel(xlsx, sheet_name=None)
    df = pd.concat(sheets.values(), ignore_index=True).rename(columns=ONLINE_RETAIL_COLUMNS)

    # Excel leaves these as mixed object columns -- some descriptions and stock
    # codes parse as numbers. "string" (not str) keeps nulls as NA rather than
    # turning them into the literal text "nan".
    for col in ("invoice", "stock_code", "description", "region"):
        df[col] = df[col].astype("string")
    df["customer_id"] = df["customer_id"].astype("Int64").astype("string")

    # Cancellations are a separate invoice prefixed 'C' carrying negative
    # quantity.
    df["is_cancellation"] = df["invoice"].str.startswith("C").fillna(False)

    # Product SKUs are 5 digits with an optional letter suffix (e.g. 85123A).
    # Everything else is postage, bank charges, samples, gift vouchers, manual
    # adjustments or test rows. Matching by format beats an enumerated
    # blocklist: the list drifts, the format doesn't.
    df["is_product"] = df["stock_code"].str.match(r"^[0-9]{5}").fillna(False)

    return df


# --- Olist ------------------------------------------------------------------

OLIST_BASE = (
    "https://huggingface.co/datasets/miminmoons/"
    "olist-ecommerce-for-delivery-and-review-prediction/resolve/main/data"
)
OLIST_TABLES = ("customers", "orders", "order_items", "products")


def load_olist() -> pd.DataFrame:
    """Olist: a Brazilian marketplace, Sep 2016 - Oct 2018.

    Downloaded from a HuggingFace mirror rather than Kaggle so that cloning the
    repo and running `make pipeline` needs no account or API token.
    """
    frames = {}
    for table in OLIST_TABLES:
        path = RAW_DIR / f"olist_{table}_dataset.csv"
        if not path.exists():
            RAW_DIR.mkdir(parents=True, exist_ok=True)
            print(f"downloading olist_{table}_dataset.csv ...")
            urllib.request.urlretrieve(f"{OLIST_BASE}/olist_{table}_dataset.csv", path)
        frames[table] = pd.read_csv(path)

    items = frames["order_items"].merge(frames["orders"], on="order_id", how="inner")
    items = items.merge(frames["customers"], on="customer_id", how="left")
    items = items.merge(frames["products"], on="product_id", how="left")

    df = pd.DataFrame({
        "invoice": items["order_id"].astype("string"),
        "stock_code": items["product_id"].astype("string"),
        # Olist ships no product names, only a category. Better than a bare hash
        # for any chart that puts a label on a bar.
        "description": items.get("product_category_name", pd.Series(dtype="string")).astype("string"),
        # One row per physical item, so each row is a single unit.
        "quantity": 1,
        "invoice_date": pd.to_datetime(items["order_purchase_timestamp"]),
        "price": items["price"].astype(float),
        # THE TRAP: `customer_id` is regenerated for every order (99,441 of them
        # for 96,096 people), so grouping by it reports every customer as a
        # one-time buyer and flatlines the cohort chart. `customer_unique_id` is
        # the person.
        "customer_id": items["customer_unique_id"].astype("string"),
        # Brazilian state, not a country -- the whole dataset is one country.
        "region": items["customer_state"].astype("string"),
    })

    # Olist has no reversal rows: a cancelled order is simply an order whose
    # status is 'canceled'. Emitting it with a negative quantity lets the shared
    # cleaning treat it the same way it treats a 'C' invoice.
    cancelled = items["order_status"].eq("canceled").to_numpy()
    df["is_cancellation"] = cancelled
    df.loc[cancelled, "quantity"] = -1

    # Every row is a real product; there are no postage or fee SKUs.
    df["is_product"] = True

    return df


# --- registry ---------------------------------------------------------------


@dataclass(frozen=True)
class Source:
    name: str
    label: str
    currency: str
    loader: Callable[[], pd.DataFrame]

    @property
    def parquet(self):
        return RAW_DIR / f"{self.name}.parquet"

    @property
    def database(self):
        return RAW_DIR.parent / f"{self.name}.duckdb"


SOURCES = {
    s.name: s
    for s in (
        Source("online_retail", "Online Retail II (UK wholesaler, 2009-2011)", "£", load_online_retail),
        Source("olist", "Olist (Brazilian marketplace, 2016-2018)", "R$", load_olist),
    )
}

DEFAULT_SOURCE = "online_retail"


def ensure_parquet(source: Source) -> None:
    """Download and normalise the source, unless its parquet already exists."""
    if source.parquet.exists():
        return
    df = source.loader()
    source.parquet.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(source.parquet, index=False)
    print(f"wrote {source.parquet} ({len(df):,} rows)")
