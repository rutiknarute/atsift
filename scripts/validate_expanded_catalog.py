"""Resume live JOIN board validation, then promote confirmed additional companies.

The source-listed discovery ledger is reproducible with expand_company_catalog.py.
This separate step keeps unavailable/unverified rows out of the scan selector.
No inference runs and no job/application state is changed during validation.

python3 scripts/validate_expanded_catalog.py --workers 16
python3 scripts/validate_expanded_catalog.py --promote-only
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scanner.ats.join import read_board
from scanner.dates import iso
from scripts.expand_company_catalog import FIELDS, existing_keys, name_key, render, write_meta

DISCOVERY = ROOT / "data/companies_discovered.csv"
CATALOG = ROOT / "data/companies_expanded.csv"
AUDIT = ROOT / "data/join_expansion_validation.jsonl"


def read_audit():
    records = {}
    if AUDIT.exists():
        for line in AUDIT.read_text().splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue  # Recover a final interrupted append.
            records[row["slug"]] = row
    return records


def validate(row):
    try:
        tenant, jobs = read_board(row)
        return {"slug": row["slug"], "name": tenant["name"], "status": "live", "company_id": tenant["id"], "verified_at": iso(), "sample_jobs": len(jobs["items"])}
    except Exception as error:
        return {"slug": row["slug"], "status": "unconfirmed", "verified_at": iso(), "error": str(error)[:200]}


def promote(rows, audit):
    boards, names = existing_keys()
    checks_path = ROOT / "data/company_expansion_checks.json"
    checks = json.loads(checks_path.read_text()) if checks_path.exists() else []
    successful = {(row["ats"], row["slug"]): row for row in checks if row["status"] == "live-jobs"}
    result, tenants = [], set()
    for row in rows:
        verification = audit.get(row["slug"]) if row["ats"] == "join" else successful.get((row["ats"], row["slug"]))
        if not verification or verification["status"] not in ("live", "live-jobs"):
            continue

        # A JOIN tenant page can be public and correctly identified while
        # having no listings at all.  Such a tenant is not a useful scan
        # target: promoting it makes the catalog look healthy but guarantees
        # wasted requests and can make a large scan appear to return nothing.
        # ``sample_jobs`` is captured by validate() from the tenant's listing
        # payload, so require positive evidence before promotion.
        if row["ats"] == "join" and int(verification.get("sample_jobs") or 0) < 1:
            continue
        row = dict(row)
        if row["ats"] == "join":
            if verification["company_id"] in tenants:
                continue
            tenants.add(verification["company_id"])
            row["name"] = verification["name"].strip()
        key = (row["ats"], row["slug"].casefold())
        normalized = name_key(row["name"])
        if not normalized or key in boards or normalized in names:
            continue
        boards.add(key)
        names.add(normalized)
        row["verification_status"] = "live-verified"
        row["verified_at"] = verification.get("verified_at") or verification["checked_at"]
        result.append(row)
    result.sort(key=lambda row: (row["ats"], row["name"].casefold()))
    if not result:
        raise ValueError("No additional companies passed live listing validation")
    temporary = CATALOG.with_suffix(".csv.tmp")
    temporary.write_text(render(result), encoding="utf-8")
    temporary.replace(CATALOG)
    summary = {
        "verified_additional_companies": len(result),
        "by_ats": dict(Counter(row["ats"] for row in result)),
        "join_checks": dict(Counter(row["status"] for row in audit.values())),
        "join_live_with_listings": sum(
            row.get("status") == "live" and int(row.get("sample_jobs") or 0) > 0
            for row in audit.values()
        ),
        "unique_live_join_tenants": len({row["company_id"] for row in audit.values() if row["status"] == "live"}),
        "generated_at": iso(),
        "policy": "JOIN tenants must match the requested domain and expose at least one listing in validation; other promoted boards must return real postings. Canonical company names and ATS/slug keys exclude existing catalogs. This establishes listing availability, not current US vacancies or global brand recognition.",
    }
    (ROOT / "data/company_expansion_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    write_meta()
    print(json.dumps(summary, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--promote-only", action="store_true")
    args = parser.parse_args()
    rows = list(csv.DictReader(DISCOVERY.open(encoding="utf-8", newline="")))
    audit = read_audit()
    if not args.promote_only:
        remaining = iter(row for row in rows if row["ats"] == "join" and row["slug"] not in audit)
        workers = max(1, min(args.workers, 32))
        with AUDIT.open("a", encoding="utf-8") as output, ThreadPoolExecutor(max_workers=workers) as pool:
            pending = set()
            while True:
                while len(pending) < workers * 2:
                    row = next(remaining, None)
                    if row is None:
                        break
                    pending.add(pool.submit(validate, row))
                if not pending:
                    break
                completed, pending = wait(pending, return_when=FIRST_COMPLETED)
                for future in completed:
                    result = future.result()
                    audit[result["slug"]] = result
                    output.write(json.dumps(result, ensure_ascii=False) + "\n")
                output.flush()
    promote(rows, audit)


if __name__ == "__main__":
    main()
