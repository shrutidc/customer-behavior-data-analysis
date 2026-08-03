"""Paths and constants. Everything else imports from here."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
SQL_DIR = ROOT / "sql"
REPORTS_DIR = ROOT / "reports"

RAW_ZIP = RAW_DIR / "online_retail_II.zip"
RAW_XLSX = RAW_DIR / "online_retail_II.xlsx"
RAW_PARQUET = RAW_DIR / "online_retail_II.parquet"
DB_PATH = DATA_DIR / "retail.duckdb"

DATA_URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"

# Run in filename order. Each file is idempotent (CREATE OR REPLACE), so the
# pipeline can be re-run at any point without dropping the database first.
SQL_STEPS = (
    "01_clean.sql",
    "02_quality.sql",
    "03_rfm.sql",
    "04_cohort.sql",
)
