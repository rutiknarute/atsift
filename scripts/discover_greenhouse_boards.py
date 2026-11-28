"""Discover additional Greenhouse companies; verify every addition live.

Run with --promote to merge verified additions into the core catalog and its
rebuild input. Historical URLs are candidates, never evidence of availability.
Repeated runs retain the audit and recheck candidates before promotion.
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
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scanner.ats import greenhouse
from scanner.companies import load_companies
from scanner.dates import iso, parse_timestamp
from scanner.locations import screen_location
from scripts.expand_company_catalog import write_meta

DATA = ROOT / "data"
FIELDS = ["name", "ats", "slug", "source_url"]
AUDIT = DATA / "greenhouse_discovery_audit.json"
SOURCES = (
    ("kalil0321/ats-scrapers", "ats-companies/greenhouse.csv"),
    ("datascry/openroles", "data/tenants/greenhouse.json"),
)
PLACEHOLDER = re.compile(r"(^|[\s_-])(test|testing|demo|sandbox|example|internal)([\s_-]|$)", re.I)


def name_key(name):
    return re.sub(r"[^\w]", "", name.casefold())


def write_csv(path, rows):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows({k: row.get(k, "") for k in FIELDS} for row in rows)
    temporary = path.with_suffix(".csv.tmp")
    temporary.write_text(buf.getvalue(), encoding="utf-8")
    temporary.replace(path)


def discover(archives=False):
    candidates, sources = {}, []
    for repo, path in SOURCES:
        response = requests.get(f"https://api.github.com/repos/{repo}/commits/HEAD", timeout=30)
        response.raise_for_status()
        commit = response.json()["sha"]
        url = f"https://raw.githubusercontent.com/{repo}/{commit}/{path}"
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        rows = response.json() if path.endswith(".json") else list(csv.DictReader(io.StringIO(response.text)))
        sources.append({"url": url, "sha256": hashlib.sha256(response.content).hexdigest(), "rows": len(rows)})
        for row in rows:
            slug = str(row.get("slug") or "").strip()
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", slug):
                candidates.setdefault(slug.casefold(), {"slug": slug, "discovered_from": url})
    # Retain candidate provenance from the existing discovery ledger.
    with (DATA / "companies_discovered.csv").open() as handle:
        for row in csv.DictReader(handle):
            if row.get("ats") == "greenhouse":
                candidates.setdefault(row["slug"].casefold(), {"slug": row["slug"], "discovered_from": row.get("catalog_source", "local discovery ledger")})
    if archives:
        for host in ("boards.greenhouse.io", "job-boards.greenhouse.io"):
            url = (f"https://web.archive.org/cdx/search/cdx?url={host}/*&output=json"
                   "&fl=original&collapse=urlkey&filter=statuscode:200&filter=mimetype:text/html&limit=100000")
            try:
                response = requests.get(url, timeout=45)
                response.raise_for_status()
                urls = response.json()
            except (requests.RequestException, ValueError) as error:
                sources.append({"url": url, "error": str(error)[:240]})
                print(f"Archive unavailable: {host}: {error}", flush=True)
                continue
            sources.append({"url": response.url, "rows": len(urls) - 1,
                            "sha256": hashlib.sha256(response.content).hexdigest()})
            for entry in urls[1:]:
                slug = urlparse(entry[0]).path.strip("/").split("/")[0]
                if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", slug):
                    candidates.setdefault(slug.casefold(), {"slug": slug, "discovered_from": entry[0]})
    return candidates, sources


def check(candidate):
    result = {**candidate, "checked_at": iso(), "status": "unconfirmed"}
    slug = candidate["slug"]
    try:
        # The board endpoint supplies the employer's own display name.
        meta = greenhouse.fetch_json(f"{greenhouse.BASE}/{slug}")
        name = str(meta.get("name") or "").strip()
        result["name"] = name
        if not name or PLACEHOLDER.search(name) or PLACEHOLDER.search(slug):
            return {**result, "status": "excluded-name"}
        company = {"name": name, "ats": "greenhouse", "slug": slug,
                   "source_url": f"https://job-boards.greenhouse.io/{slug}"}
        jobs = greenhouse.fetch(company)
        usable = [j for j in jobs if j.get("title") and j.get("job_id")
                  and urlparse(j.get("url", "")).scheme == "https"
                  and parse_timestamp(j.get("posted_at")) and j.get("description")]
        result.update(jobs=len(jobs), usable_jobs=len(usable),
                      us_jobs=sum(screen_location(j.get("location")) == "US" for j in usable),
                      sample_urls=[j["url"] for j in usable[:3]],
                      status="verified" if usable else "empty-or-unusable")
    except Exception as error:
        result.update(error=str(error)[:240])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--promote", action="store_true")
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--archives", action="store_true")
    parser.add_argument("--unseen-only", action="store_true", help="Skip candidates already recorded in the audit")
    args = parser.parse_args()
    active = [r for ds in ("core", "enterprise", "direct", "expanded", "priority", "reference") for r in load_companies(ds)]
    keys = {r["slug"].casefold() for r in active if r["ats"] == "greenhouse"}
    names = {name_key(r["name"]) for r in active}
    candidates, sources = discover(args.archives)
    pending = [r for key, r in candidates.items() if key not in keys]
    historical = json.loads(AUDIT.read_text()) if AUDIT.exists() else {}
    audit = {r["slug"].casefold(): r for r in historical.get("checks", [])}
    if args.unseen_only:
        pending = [r for r in pending if r["slug"].casefold() not in audit]
    print(f"Discovered {len(candidates)} unique candidates; verifying {len(pending)} missing boards", flush=True)
    sources = historical.get("sources", []) + sources
    current = []
    def persist():
        temporary = AUDIT.with_suffix(".json.tmp")
        temporary.write_text(json.dumps({"sources": sources, "checks": sorted(audit.values(), key=lambda r: r["slug"])}, indent=2) + "\n")
        temporary.replace(AUDIT)
    with ThreadPoolExecutor(max_workers=max(1, min(args.workers, 32))) as pool:
        futures = [pool.submit(check, row) for row in pending]
        for future in as_completed(futures):
            row = future.result()
            current.append(row)
            audit[row["slug"].casefold()] = row
            if len(current) % 100 == 0:
                persist()
                print(f"Checked {len(current)}/{len(pending)}: {dict(Counter(r['status'] for r in current))}", flush=True)
    accepted = []
    for row in sorted(current, key=lambda r: r["slug"]):
        if row["status"] != "verified":
            continue
        key = name_key(row["name"])
        if key in names:
            row["status"] = "duplicate-company-name"
            continue
        names.add(key)
        accepted.append({"name": row["name"], "ats": "greenhouse", "slug": row["slug"],
                         "source_url": f"https://job-boards.greenhouse.io/{row['slug']}"})
    persist()
    # A run-specific export prevents later runs erasing prior additions.
    stamp = iso().replace(":", "-")
    export = DATA / f"greenhouse_verified_{stamp}.csv"
    write_csv(export, accepted)
    if args.promote and accepted:
        for filename in ("companies_core_ats.csv", "companies.csv"):
            path = DATA / filename
            with path.open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            seen = {(r["ats"], r["slug"].casefold()) for r in rows}
            rows.extend(r for r in accepted if (r["ats"], r["slug"].casefold()) not in seen)
            write_csv(path, sorted(rows, key=lambda r: (r["ats"], r["name"].casefold())))
        # Only remove unresolved entries matching these verified additions.
        path = DATA / "companies_plus.csv"
        with path.open() as handle:
            rows = list(csv.DictReader(handle))
        promoted = {r["slug"].casefold() for r in accepted}
        write_csv(path, [r for r in rows if not (r["ats"] == "greenhouse" and r["slug"].casefold() in promoted)])
        write_meta()
    print(json.dumps({"checked": len(current), "statuses": dict(Counter(r["status"] for r in current)),
                      "added": len(accepted) if args.promote else 0, "export": str(export)}, indent=2), flush=True)


if __name__ == "__main__":
    main()
