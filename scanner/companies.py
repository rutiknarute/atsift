"""Loading the verified company catalogs."""

from __future__ import annotations

import csv
from functools import lru_cache

from scanner.ats import SUPPORTED_ATS
from scanner.config import (
    COMPANY_DATASET_PATHS,
    COMPANY_DATASETS,
    DEFAULT_DATASET,
)

# These ATS identifiers are allowed in the official-company catalog. The row's
# source_url remains the first-party careers page even when its public feed is
# backed by a documented vendor such as Workday or Greenhouse.
DIRECT_ATS = frozenset({
    "apple", "asml", "atlassian", "ibm", "microsoft", "google", "tesla",
    "eightfold", "jibe", "avature", "oracle", "workday", "greenhouse",
    "successfactors", "smartrecruiters", "lever", "tiktok", "playstation", "square",
    "amazon", "cbre", "cbre_gws", "dhl", "site_jsonld", "walmart_global_tech", "disney_studios", "cigna_healthcare", "workday_adaptive", "sony_electronics", "splunk",
})

# Multi-tenant platforms aimed at large/enterprise employers. Everything else
# reusable (Ashby, Greenhouse, Lever, Rippling, SmartRecruiters, Workable) is
# "core" — the original six boards this scanner supported first.
ENTERPRISE_ATS = frozenset(
    {"workday", "icims", "oracle", "avature", "successfactors", "jibe"}
)
CORE_ATS = frozenset(
    {"ashby", "greenhouse", "join", "lever", "rippling", "smartrecruiters", "workable"}
)
# Adapters that serve one company's own career site. DIRECT_ATS is wider: it
# also lists the shared platforms an official-careers row is *allowed* to use,
# so it must never decide where a shared-platform board is filed.
DEDICATED_ATS = (frozenset(SUPPORTED_ATS) | DIRECT_ATS) - CORE_ATS - ENTERPRISE_ATS


def resolve_dataset(dataset_id: str | None) -> str:
    key = str(dataset_id or "").strip().lower()

    return key if key in COMPANY_DATASETS else DEFAULT_DATASET


def dataset_for_ats(ats: str | None) -> str:
    """
    Which catalog a company belongs in, decided by its board.

    Three scannable catalogs, split by board type: "core" for the original
    six reusable platforms (Ashby, Greenhouse, Lever, Rippling,
    SmartRecruiters, Workable), "enterprise" for the larger multi-tenant
    platforms (Workday, iCIMS, Oracle, Avature, SuccessFactors, Jibe), and
    "direct" for official company career-site feeds (including the dedicated
    Apple, ASML, IBM, Microsoft, Google, Tesla, and Eightfold-backed portals).
    A board no adapter covers goes to
    "plus" — kept, but knowingly unscannable.

    This is the floor, not the whole rule: `scripts/import_companies.py
    --verify` also parks a row here when the board it names does not answer,
    so "plus" holds boards nothing can read, boards that turned out not to
    exist, and hand-verified extras not yet folded into a scannable catalog.
    The curated priority and imported reference catalogs are selected
    explicitly; neither is an automatic routing target because both
    intentionally overlap the scannable catalogs.
    """

    key = str(ats or "").strip().lower()

    # Shared platforms first: a Greenhouse or Workday board belongs with the
    # other boards of its platform even though official-careers rows may also
    # use those platforms.
    if key in CORE_ATS:
        return "core"

    if key in ENTERPRISE_ATS:
        return "enterprise"

    return "direct" if key in DEDICATED_ATS else "plus"


def interleave_by_provider(companies) -> list[dict]:
    """
    Spread each provider's boards evenly through the scan order.

    Providers are paced separately (see `scanner.http.PROVIDER_LANES`). A
    catalog that lists thousands of one provider's boards back to back would
    park every worker behind that provider's limit while the rest sat idle,
    so a scan would take the sum of the provider times instead of the longest.
    """

    groups: dict[str, list[dict]] = {}

    for company in companies:
        groups.setdefault(str(company.get("ats") or ""), []).append(company)

    ordered = [
        ((index + 0.5) / len(rows), order, index, row)
        for order, rows in enumerate(groups.values())
        for index, row in enumerate(rows)
    ]
    ordered.sort(key=lambda item: item[:3])

    return [row for *_position, row in ordered]


def load_companies(dataset_id: str = DEFAULT_DATASET) -> tuple[dict, ...]:
    """Read a catalog, refreshing automatically after imports or replacement."""
    dataset = resolve_dataset(dataset_id)
    path = COMPANY_DATASET_PATHS[dataset]
    try:
        stat = path.stat()
    except FileNotFoundError:
        return ()
    rows = _read_catalog(str(path), stat.st_mtime_ns, stat.st_size, stat.st_ino)
    method = COMPANY_DATASETS[dataset].get("ibm_method")
    # Selection changes retrieval, not the company slug or job identity.
    return tuple({**row, "ibm_method": method} for row in rows) if method else rows


@lru_cache(maxsize=16)
def _read_catalog(path: str, mtime_ns: int, size: int, inode: int) -> tuple[dict, ...]:
    companies: list[dict] = []
    seen: set[tuple[str, str]] = set()

    with open(path, newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            name = str(row.get("name") or "").strip()
            ats = str(row.get("ats") or "").strip().lower()
            slug = str(row.get("slug") or "").strip()
            source_url = str(row.get("source_url") or "").strip()

            if not name or not ats or not slug:
                continue

            key = (ats, slug.casefold())

            if key in seen:
                continue

            seen.add(key)
            company = {"name": name, "ats": ats, "slug": slug}

            if source_url:
                company["source_url"] = source_url

            companies.append(company)

    return tuple(companies)


def dataset_summary() -> list[dict]:
    summary = []

    for dataset_id, config in COMPANY_DATASETS.items():
        if not config.get("selectable", True):
            continue

        summary.append(
            {
                "id": dataset_id,
                "label": config["label"],
                "count": len(load_companies(dataset_id)),
                **({"description": config["description"]} if config.get("description") else {}),
            }
        )

    return summary
