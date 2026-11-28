"""Rebuild the additional company catalog from a pinned, MIT-licensed source.

No guessed slugs. Excludes existing boards and normalized company names,
plus recognizable test/demo placeholders. Source-listed is deliberately
separate from locally live-verified. --verify-sample checks a deterministic,
ATS-stratified sample and records the result without claiming full validation.

python3 scripts/expand_company_catalog.py
python3 scripts/expand_company_catalog.py --verify-sample 120
python3 scripts/expand_company_catalog.py --check
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scanner.ats import fetch_company
from scanner.ats.join import read_board
from scanner.companies import dataset_summary

COMMIT = "6b44a1badc9bfbf5cf176f75265cc5729e520e99"
REPOSITORY = "https://github.com/kalil0321/ats-scrapers"
RAW = f"https://raw.githubusercontent.com/kalil0321/ats-scrapers/{COMMIT}"
# These exact source formats are supported by the installed adapters.
PLATFORMS = ("greenhouse", "ashby", "lever", "workable", "smartrecruiters", "rippling", "workday", "join_com")
FIELDS = ["name", "ats", "slug", "source_url", "catalog_source", "source_commit", "verification_status", "verified_at"]
DESTINATION = ROOT / "data/companies_discovered.csv"
PLACEHOLDER = re.compile(r"(^|[\s_-])(test|testing|demo|sandbox|placeholder|example)([\s_-]|$)", re.I)


def name_key(value: str) -> str:
    return re.sub(r"[^\w]", "", value.casefold())


def existing_keys():
    boards, names = set(), set()
    for path in (ROOT / "data").glob("companies*.csv"):
        if path == DESTINATION or path.name == "companies_expanded.csv":
            continue
        for row in csv.DictReader(path.open(encoding="utf-8-sig", newline="")):
            boards.add((row["ats"].casefold(), row["slug"].casefold()))
            names.add(name_key(row["name"]))
    return boards, names


def read_source(platform):
    url = f"{RAW}/ats-companies/{platform}.csv"
    response = requests.get(url, timeout=(5, 60))
    response.raise_for_status()
    return platform, url, response.content, list(csv.DictReader(io.StringIO(response.text)))


def merge(sources, boards, names):
    rows = []
    for platform, url, content, source in sources:
        for row in source:
            name = str(row.get("name") or "").strip()
            board_url = str(row.get("url") or "").strip()
            slug = board_url.rstrip("/") if platform == "workday" else str(row.get("slug") or "").strip()
            ats = "join" if platform == "join_com" else platform
            key = (ats, slug.casefold())
            normalized = name_key(name)
            if not name or not slug or not board_url.startswith("https://") or not normalized:
                continue
            if key in boards or normalized in names or PLACEHOLDER.search(name) or PLACEHOLDER.search(slug) or "<" in name or ">" in name:
                continue
            if ats != "workday" and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._~-]*", slug):
                continue
            boards.add(key)
            names.add(normalized)
            rows.append(dict(zip(FIELDS, [name, ats, slug, board_url, url, COMMIT, "source-listed", ""])))
    return sorted(rows, key=lambda row: (row["ats"], row["name"].casefold()))


def render(rows):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def verify(row):
    result = {"name": row["name"], "ats": row["ats"], "slug": row["slug"], "source_url": row["source_url"], "checked_at": datetime.now(timezone.utc).isoformat()}
    try:
        if row["ats"] == "join":
            tenant, jobs = read_board(row)
            result.update(status="live", live_name=tenant["name"], jobs_in_sample=len(jobs["items"]))
        else:
            jobs = fetch_company(row)
            # An empty response from some ATSs also occurs for unknown tokens.
            result.update(status="live-jobs" if jobs else "empty-unconfirmed", jobs_in_sample=len(jobs))
    except Exception as error:
        result.update(status="unconfirmed", error=str(error)[:240])
    return result


def write_meta():
    from scanner.ats import SUPPORTED_ATS
    from scanner.companies import load_companies
    datasets = dataset_summary()
    total = len({(row["ats"], row["slug"].casefold()) for dataset in datasets for row in load_companies(dataset["id"])})
    payload = {"datasets": datasets, "catalog_total": total, "adapter_count": len(SUPPORTED_ATS)}
    (ROOT / "web/src/server/catalog-meta.json").write_text(json.dumps(payload, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minimum", type=int, default=20_000)
    parser.add_argument("--verify-sample", type=int, default=0)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    boards, names = existing_keys()
    if args.check:
        rows = list(csv.DictReader(DESTINATION.open(encoding="utf-8", newline="")))
    else:
        with ThreadPoolExecutor(max_workers=8) as pool:
            sources = list(pool.map(read_source, PLATFORMS))
        rows = merge(sources, set(boards), set(names))
        if len(rows) < args.minimum:
            raise ValueError(f"Only {len(rows):,} additional companies; refusing to replace catalog")
        DESTINATION.write_text(render(rows), encoding="utf-8")
        provenance = {
            "repository": REPOSITORY, "commit": COMMIT, "license": "MIT",
            "imported_at": datetime.now(timezone.utc).isoformat(),
            "additional_companies": len(rows), "by_ats": dict(Counter(row["ats"] for row in rows)),
            "verification": "Source-listed, not a claim that every board was independently live-checked. See company_expansion_checks.json for local checks.",
            "sources": [{"url": url, "sha256": hashlib.sha256(content).hexdigest(), "rows": len(source)} for _, url, content, source in sources],
        }
        (ROOT / "data/company_expansion_provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")
        license_response = requests.get(f"{RAW}/LICENSE", timeout=(5, 30))
        license_response.raise_for_status()
        license_path = ROOT / "data/licenses/ats-scrapers-MIT.txt"
        license_path.parent.mkdir(exist_ok=True)
        license_path.write_text(license_response.text)
    keys = {(r["ats"], r["slug"].casefold()) for r in rows}
    normalized = {name_key(r["name"]) for r in rows}
    assert len(rows) >= args.minimum
    assert len(keys) == len(normalized) == len(rows)
    assert not keys & boards and not normalized & names
    if args.verify_sample:
        # Round-robin across ATSs; each ATS is sampled throughout its alphabet.
        groups = [[r for r in rows if r["ats"] == ats] for ats in sorted({r["ats"] for r in rows})]
        sample = []
        per_group = max(1, args.verify_sample // len(groups))
        for group in groups:
            sample.extend(group[i * len(group) // min(per_group, len(group))] for i in range(min(per_group, len(group))))
        with ThreadPoolExecutor(max_workers=12) as pool:
            checks = list(pool.map(verify, sample))
        (ROOT / "data/company_expansion_checks.json").write_text(json.dumps(checks, indent=2, ensure_ascii=False) + "\n")
        print("Live sample:", dict(Counter(row["status"] for row in checks)))
    write_meta()
    print(f"{len(rows):,} additional unique company names/boards; zero overlap with existing catalogs")
    print(dict(Counter(row["ats"] for row in rows)))


if __name__ == "__main__":
    main()
