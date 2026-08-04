"""Download Online Retail II and convert it to parquet.

The source is a 2-sheet .xlsx (~1.07M rows) which is slow to parse, so this runs
once and caches a parquet. Everything downstream reads the parquet.
"""

import urllib.request
import zipfile

import pandas as pd

from .config import DATA_URL, RAW_DIR, RAW_PARQUET, RAW_XLSX, RAW_ZIP

COLUMN_MAP = {
    "Invoice": "invoice",
    "StockCode": "stock_code",
    "Description": "description",
    "Quantity": "quantity",
    "InvoiceDate": "invoice_date",
    "Price": "price",
    "Customer ID": "customer_id",
    "Country": "country",
}


def download() -> None:
    """Fetch and unzip the raw workbook if it isn't already on disk."""
    if RAW_XLSX.exists():
        return
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    if not RAW_ZIP.exists():
        print(f"downloading {DATA_URL} (~44 MB, UCI is slow)...")
        urllib.request.urlretrieve(DATA_URL, RAW_ZIP)
    with zipfile.ZipFile(RAW_ZIP) as z:
        name = next(n for n in z.namelist() if n.endswith(".xlsx"))
        with z.open(name) as src, open(RAW_XLSX, "wb") as dst:
            dst.write(src.read())
    print(f"wrote {RAW_XLSX}")


def to_parquet() -> None:
    """Concatenate both year sheets into one snake_cased parquet."""
    if RAW_PARQUET.exists():
        return
    print("parsing xlsx (slow, ~1-2 min)...")
    sheets = pd.read_excel(RAW_XLSX, sheet_name=None)
    df = pd.concat(sheets.values(), ignore_index=True)
    df = df.rename(columns=COLUMN_MAP)
    # Excel leaves these as mixed object columns -- some descriptions and stock
    # codes parse as numbers. "string" (not str) keeps nulls as NA rather than
    # turning them into the literal text "nan".
    for col in ("invoice", "stock_code", "description", "country"):
        df[col] = df[col].astype("string")
    df.to_parquet(RAW_PARQUET, index=False)
    print(f"wrote {RAW_PARQUET} ({len(df):,} rows from {len(sheets)} sheets)")


def main() -> None:
    """Ensure the parquet exists; do nothing if it already does.

    Guarding on the parquet rather than on the xlsx matters for anyone cloning
    the repo: the parquet is committed, so they already have everything the
    pipeline reads. Guarding inside download() alone would still fetch and
    unzip 44 MB to produce a workbook nothing goes on to open.
    """
    if RAW_PARQUET.exists():
        return
    download()
    to_parquet()


if __name__ == "__main__":
    main()
