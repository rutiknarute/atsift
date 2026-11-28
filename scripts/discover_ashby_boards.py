"""Discover and verify additional Ashby boards from a pinned public catalog.

The source is only a candidate list. A row is promoted only when the same
scanner adapter returns at least one usable public posting. Empty boards and
inconclusive network failures remain in the audit and are never added to the
scan catalog.

    python3 scripts/discover_ashby_boards.py
    python3 scripts/discover_ashby_boards.py --promote
"""
from __future__ import annotations

import argparse
import csv
import io
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE_URL = "https://raw.githubusercontent.com/kalil0321/ats-scrapers/6b44a1badc9bfbf5cf176f75265cc5729e520e99/ats-companies/ashby.csv"
AUDIT_PATH = ROOT / "data/ashby_discovery_audit.csv"
VERIFIED_PATH = ROOT / "data/ashby_verified_new.csv"

PLACEHOLDER_NAMES = {"company name", "jobs"}
FIELDS = ["name", "ats", "slug", "source_url"]


def source_rows() -> list[dict]:
    payload = urllib.request.urlopen(SOURCE_URL, timeout=30).read().decode("utf-8")
    return [
        {
            "name": str(row.get("name") or "").strip(),
            "ats": "ashby",
            "slug": str(row.get("slug") or "").strip(),
            "source_url": str(row.get("url") or "").strip(),
        }
        for row in csv.DictReader(io.StringIO(payload))
    ]


def existing_keys() -> set[tuple[str, str]]:
    from scanner.companies import load_companies

    return {
        (row["ats"], row["slug"].casefold())
        for dataset in ("core", "expanded", "enterprise", "direct")
        for row in load_companies(dataset)
    }


def usable_jobs(row: dict) -> tuple[str, int, str]:
    from scanner.ats import fetch_company

    try:
        jobs = fetch_company(row)
        usable = [
            job
            for job in jobs
            if isinstance(job, dict)
            and job.get("uid")
            and job.get("title")
            and job.get("url")
        ]
        return ("live-jobs" if usable else "empty", len(usable), "")
    except Exception as error:
        return ("error", 0, f"{type(error).__name__}: {error}"[:240])


def candidates() -> list[dict]:
    keys = existing_keys()
    result = []
    seen = set()
    for row in source_rows():
        key = ("ashby", row["slug"].casefold())
        if (
            not row["name"]
            or not row["slug"]
            or not row["source_url"]
            or row["name"].casefold() in PLACEHOLDER_NAMES
            or key in keys
            or key in seen
        ):
            continue
        seen.add(key)
        result.append(row)
    return result


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(output.getvalue(), encoding="utf-8")


def previous_audit() -> dict[str, dict]:
    if not AUDIT_PATH.exists():
        return {}
    with AUDIT_PATH.open(encoding="utf-8", newline="") as handle:
        return {
            row["slug"].casefold(): row
            for row in csv.DictReader(handle)
            if row.get("slug")
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=32)
    parser.add_argument("--promote", action="store_true")
    args = parser.parse_args()

    rows = candidates()
    audit_by_slug = previous_audit()
    with ThreadPoolExecutor(max_workers=max(1, min(args.workers, 64))) as pool:
        futures = {pool.submit(usable_jobs, row): row for row in rows}
        for future in as_completed(futures):
            row = futures[future]
            status, count, error = future.result()
            audit_by_slug[row["slug"].casefold()] = {
                **row,
                "status": status,
                "jobs": count,
                "checked_at": datetime.now(timezone.utc).isoformat(),
                "error": error,
            }

    audit = sorted(audit_by_slug.values(), key=lambda row: row["slug"].casefold())
    verified = [
        {key: row[key] for key in FIELDS}
        for row in audit
        if row.get("status") == "live-jobs"
    ]

    verified.sort(key=lambda row: row["name"].casefold())
    write_csv(AUDIT_PATH, audit, FIELDS + ["status", "jobs", "checked_at", "error"])
    write_csv(VERIFIED_PATH, verified, FIELDS)

    if args.promote and verified:
        from scripts import import_companies

        import_companies.main([str(VERIFIED_PATH)])

    from collections import Counter

    print({"candidates": len(rows), "verification": dict(Counter(row["status"] for row in audit)), "verified": len(verified)})


if __name__ == "__main__":
    main()
