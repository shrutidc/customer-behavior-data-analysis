"""Paths and constants. Everything else imports from here."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
SQL_DIR = ROOT / "sql"
REPORTS_DIR = ROOT / "reports"

# Run in filename order. Each file is idempotent (CREATE OR REPLACE), so the
# pipeline can be re-run at any point without dropping the database first.
#
# Every step here is source-agnostic: it reads the canonical schema described in
# src/sources.py and never learns which dataset produced it.
SQL_STEPS = (
    "01_clean.sql",
    "02_quality.sql",
    "03_rfm.sql",
    "04_cohort.sql",
)
