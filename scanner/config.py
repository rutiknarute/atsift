"""Settings, tunables and paths for the scanner."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")
load_dotenv(BASE_DIR / ".env.local", override=True)

DATA_DIR = BASE_DIR / "data"

# --- Company catalogs -------------------------------------------------------
#
# The primary catalogs are split by board type: the original six
# reusable platforms, the larger enterprise multi-tenant platforms, and
# readable official company career-site feeds. Curated submissions, imported
# references, and unresolved rows remain available as hidden provenance
# ledgers. Dream holds the user's selected companies, including IBM's
# combined retrieval adapter.

COMPANY_DATASETS = {
    "core": {
        "filename": "companies_core_ats.csv",
        "label": "Core ATS",
        "selectable": True,
    },
    "enterprise": {
        "filename": "companies_enterprise_ats.csv",
        "label": "Enterprise ATS",
        "selectable": True,
    },
    "direct": {
        "filename": "companies_direct.csv",
        "label": "Official Careers",
        "description": "First-party career pages and their verified public listing feeds for the requested employer set.",
        "selectable": False,
    },
    "official_expanded": {
        "filename": "companies_official_expanded.csv",
        "label": "Official Careers · All",
        "description": "The broader official-careers catalog retained from the earlier employer batches.",
        "selectable": False,
    },
    "top": {
        "filename": "companies_top.csv",
        "label": "Top",
        "description": "Merged official-careers catalog containing the canonical and broader retained company feeds.",
        "selectable": True,
    },
    "top2": {
        "filename": "companies_top2.csv",
        "label": "Top 2",
        "description": "Verified official-careers feeds from the latest employer batch.",
        "selectable": True,
    },
    "dream": {
        "filename": "companies_dream.csv",
        "label": "Dream",
        "description": "The user's selected companies: big tech, finance, trading firms and AI labs.",
        "selectable": True,
    },
    # A region catalog: its boards also appear in the catalogs above, and a
    # scan of it keeps only postings located in `region_cities`.
    "silicon_valley": {
        "filename": "companies_silicon_valley.csv",
        "label": "Silicon Valley",
        "description": "Companies hiring in San Francisco, San Jose, Menlo Park, Redwood City or Sunnyvale. Only jobs in those five cities are kept.",
        "region_cities": ("San Francisco", "San Jose", "Menlo Park", "Redwood City", "Sunnyvale"),
        "overlay": True,
        "selectable": True,
    },
    "expanded": {
        "filename": "companies_expanded.csv",
        "label": "Expanded companies · retired/untrusted provenance",
        "description": "Retained on disk for audit history only; intentionally excluded from the scan catalog.",
        "selectable": False,
    },
    "ibm": {
        "filename": "companies_ibm.csv",
        "label": "IBM Jobs",
        "description": "Runs every IBM retrieval method and merges every posting any of them found.",
        "ibm_method": "combined",
        "selectable": False,
    },
    "priority": {
        "filename": "companies_priority.csv",
        "label": "Curated submitted URLs · 13 live ATS types",
        "selectable": False,
    },
    "reference": {
        "filename": "companies_reference.csv",
        "label": "Imported job_boards.csv · 77 boards",
        "selectable": False,
    },
    "plus": {
        "filename": "companies_plus.csv",
        "label": "Unresolved holding catalog",
        "selectable": False,
    },
}

DEFAULT_DATASET = "core"

COMPANY_DATASET_PATHS = {
    dataset_id: DATA_DIR / str(config["filename"])
    for dataset_id, config in COMPANY_DATASETS.items()
}

# --- Stores -----------------------------------------------------------------

JOBS_STORE_PATH = DATA_DIR / "jobs_store.json"
VIEWED_JOBS_PATH = DATA_DIR / "viewed_jobs.json"
SCAN_STATUS_PATH = DATA_DIR / "scan_status.json"
BRANDFETCH_LOGO_CACHE_PATH = DATA_DIR / "brandfetch_logo_cache.json"

# --- Timeframe --------------------------------------------------------------
#
# The window the user picks drives the scan AND the results. These are the
# options the UI offers; MAX_LOOKBACK_HOURS is the hard ceiling because
# freshness is the whole point of the product.
#
# The 1/2/4-hour windows exist for the "first 10 applicants" case: a sweep run
# on a schedule wants to see only what landed since the last one, and a 6-hour
# floor re-screens hours of postings that were already read.

LOOKBACK_OPTIONS = [1, 2, 4, 6, 12, 24, 48, 72, 96, 120, 144, 168]
DEFAULT_LOOKBACK_HOURS = 24
MAX_LOOKBACK_HOURS = 168  # 7 days

# --- Concurrency and HTTP ---------------------------------------------------

def _bounded_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        value = default
    return max(minimum, min(value, maximum))


MAX_WORKERS = _bounded_int("SCAN_MAX_WORKERS", 48, 1, 128)
REQUEST_TIMEOUT = _bounded_int("SCAN_REQUEST_TIMEOUT", 15, 1, 120)
REQUEST_CONNECT_TIMEOUT = _bounded_int("SCAN_CONNECT_TIMEOUT", 5, 1, 30)
RETRY_TOTAL = 2
RETRY_BACKOFF = 0.4
USER_AGENT = "ATSift/2.0 (+job board scanner)"

# --- Screening --------------------------------------------------------------
#
# Screening is rule-based only: every posting is read by the deterministic
# reviewer in scanner/analysis.py. There is no local model to install or run.

# The reviewer reads at most this much of a long description.
MAX_DESCRIPTION_CHARS = 8_000

# --- Server -----------------------------------------------------------------

# Not Flask's usual 5000: macOS AirPlay Receiver binds that port and answers
# 403, which the dashboard's health probe cannot tell apart from a scanner
# that is simply down.
PORT = int(os.getenv("SCANNER_PORT", "5057"))
SCANNER_API_TOKEN = os.getenv("SCANNER_API_TOKEN", "").strip()

LOGO_DEV_PUBLISHABLE_KEY = os.getenv("LOGO_DEV_PUBLISHABLE_KEY", "").strip()
LOGO_DEV_SECRET_KEY = os.getenv("LOGO_DEV_SECRET_KEY", "").strip()
BRANDFETCH_CLIENT_ID = os.getenv("BRANDFETCH_CLIENT_ID", "").strip()
BRANDFETCH_SECRET_API_KEY = os.getenv("BRANDFETCH_SECRET_API_KEY", "").strip()
