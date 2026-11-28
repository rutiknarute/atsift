"""Build a region catalog from evidence: boards that list jobs in its cities.

    python scripts/build_region_catalog.py silicon_valley

A company is included only if its own live job board, read now, lists at
least one posting located in one of the region's cities. Nothing is taken
from headquarters lists or guessed. Every included board is written with the
evidence that put it there (how many postings, in which cities, with sample
location strings) to data/<region>_evidence.json, so any row can be checked.

Every board in the scannable catalogs is read once, at the normal provider
pacing. Workday boards are asked directly for each city instead of being read
in full: a full read stops at the 7-day window, which would miss a company
whose Bay Area openings are older than that.

Progress is saved as it goes; re-running resumes where it stopped.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scanner import http  # noqa: E402
from scanner.ats import fetch_company, workday  # noqa: E402
from scanner.companies import interleave_by_provider, load_companies  # noqa: E402
from scanner.config import COMPANY_DATASETS, DATA_DIR, MAX_WORKERS  # noqa: E402
from scanner.regions import matched_cities  # noqa: E402

SOURCE_CATALOGS = ("top", "dream", "top2", "enterprise", "core")
WORKDAY_ATS = {"workday", "walmart_global_tech", "sony_electronics", "cigna_healthcare", "workday_adaptive"}
SAVE_EVERY = 250
# Workers per provider: a little above what its request lane allows, so the
# lane, not the pool, sets the pace.
PROVIDER_WORKERS = {"workable": 4, "greenhouse": 10, "smartrecruiters": 10, "workday": 4}
DEFAULT_PROVIDER_WORKERS = 12


def _evidence(locations: list[str], cities) -> dict | None:
    counts: dict[str, int] = {}
    samples: list[str] = []
    for location in locations:
        found = matched_cities(location, cities)
        if not found:
            continue
        for city in found:
            counts[city] = counts.get(city, 0) + 1
        if location not in samples and len(samples) < 3:
            samples.append(location)
    if not counts:
        return None
    return {"postings": sum(1 for location in locations if matched_cities(location, cities)),
            "cities": counts, "sample_locations": samples}


def _workday_locations(company: dict, cities) -> list[str]:
    """Ask a Workday board for each city by name; return the locations found."""
    parsed = workday.parse_board_url(company["slug"])
    if parsed is None:
        raise http.BoardUnavailable("unparseable workday board url")
    host, tenant, board = parsed
    endpoint = f"https://{host}/wday/cxs/{tenant}/{board}/jobs"
    locations: list[str] = []
    for city in cities:
        payload = http.fetch_json(
            endpoint, method="POST", headers={"Content-Type": "application/json"},
            json_body={"appliedFacets": {}, "limit": workday.PAGE_LIMIT, "offset": 0, "searchText": city},
        )
        for job in (payload.get("jobPostings") if isinstance(payload, dict) else None) or []:
            if isinstance(job, dict) and job.get("locationsText"):
                locations.append(str(job["locationsText"]))
    return locations


def check(company: dict, cities) -> dict:
    row = {key: company.get(key, "") for key in ("name", "ats", "slug", "source_url")}
    try:
        if company["ats"] in WORKDAY_ATS:
            locations = _workday_locations(company, cities)
        else:
            locations = [str(job.get("location") or "") for job in fetch_company(company)]
    except Exception as error:  # noqa: BLE001 - every failure is a result here
        return {**row, "status": "failed", "error": f"{type(error).__name__}: {str(error)[:160]}"}
    evidence = _evidence(locations, cities)
    located = sum(bool(location.strip()) for location in locations)
    return {**row, "status": "match" if evidence else "no_match", "postings_read": len(locations),
            "postings_with_location": located, **(evidence or {})}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("region", choices=[key for key, value in COMPANY_DATASETS.items() if value.get("region_cities")])
    parser.add_argument("--workers", type=int, default=MAX_WORKERS)
    parser.add_argument("--catalogs", nargs="*", default=list(SOURCE_CATALOGS))
    parser.add_argument("--retry-failed", action="store_true", help="read again the boards that failed last time")
    parser.add_argument("--skip-workday", action="store_true",
                        help="leave Workday boards for a later run (they are slow and often throttled)")
    parser.add_argument("--only-workday", action="store_true", help="read only the Workday boards")
    parser.add_argument("--write-only", action="store_true", help="write the catalog from saved evidence; read nothing")
    args = parser.parse_args()

    cities = COMPANY_DATASETS[args.region]["region_cities"]
    evidence_path = DATA_DIR / f"{args.region}_evidence.json"
    stored = json.loads(evidence_path.read_text()) if evidence_path.exists() else {}
    results: dict[str, dict] = stored.get("boards", {}) if isinstance(stored, dict) else {}

    companies, seen = [], set()
    for catalog in args.catalogs:
        for company in load_companies(catalog):
            key = f"{company['ats']}:{company['slug'].casefold()}"
            if key in seen:
                continue
            seen.add(key)
            done = results.get(key)
            if done and not (args.retry_failed and done.get("status") == "failed"):
                continue
            is_workday = company["ats"] in WORKDAY_ATS
            if args.write_only or (args.skip_workday and is_workday) or (args.only_workday and not is_workday):
                continue
            companies.append({**company, "_key": key, "_catalog": catalog})
    companies = interleave_by_provider(companies)
    print(f"{len(seen)} boards in {args.catalogs}; {len(companies)} still to read", file=sys.stderr, flush=True)

    def write_catalog() -> list[dict]:
        """The catalog as the evidence stands now: usable before the run ends."""
        found = sorted(
            (r for key, r in results.items() if key in seen and r.get("status") == "match"),
            key=lambda r: (-r["postings"], r["name"].casefold()),
        )
        out = io.StringIO(newline="")
        writer = csv.DictWriter(out, fieldnames=["name", "ats", "slug", "source_url"],
                                lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(found)
        (DATA_DIR / COMPANY_DATASETS[args.region]["filename"]).write_text(out.getvalue())
        return found

    def save() -> None:
        evidence_path.write_text(json.dumps({
            "region": args.region, "cities": list(cities),
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "boards": results,
        }, indent=1))
        write_catalog()

    if args.only_workday:
        # Workday refuses in bursts. Fail a board quickly and move on; a later
        # --retry-failed run picks it up, instead of every board waiting out
        # minute-long cool-downs.
        http.THROTTLE_COOLDOWNS = (5.0,)

    # One pool per provider. With a single shared pool, a provider that is
    # being throttled ends up holding every worker (each waits for that
    # provider's two request slots) and the boards of every other provider
    # sit unread. Separate pools let a slow provider slow only itself.
    by_provider: dict[str, list[dict]] = {}
    for company in companies:
        by_provider.setdefault(company["ats"], []).append(company)
    started = time.monotonic()
    lock = threading.Lock()
    progress = {"done": 0}

    def read_provider(provider: str, boards: list[dict]) -> None:
        workers = PROVIDER_WORKERS.get(provider, DEFAULT_PROVIDER_WORKERS)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(check, company, cities): company for company in boards}
            for future in as_completed(futures):
                company = futures[future]
                with lock:
                    results[company["_key"]] = {
                        **future.result(), "catalog": company["_catalog"],
                        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
                    progress["done"] += 1
                    if progress["done"] % SAVE_EVERY == 0:
                        save()
                        matches = sum(r.get("status") == "match" for r in results.values())
                        print(f"  {progress['done']}/{len(companies)} read, {matches} matches so far, "
                              f"{time.monotonic() - started:.0f}s", file=sys.stderr, flush=True)

    threads = [threading.Thread(target=read_provider, args=item, name=f"provider-{item[0]}")
               for item in by_provider.items()]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    save()

    current = {key: result for key, result in results.items() if key in seen}
    matches = write_catalog()

    failed = [r for r in current.values() if r.get("status") == "failed"]
    blind = [r for r in current.values() if r.get("status") == "no_match" and r.get("postings_read") and not r.get("postings_with_location")]
    unread = len(seen) - len(current)
    print(f"{args.region}: {len(current)} of {len(seen)} boards read ({unread} not read yet) | {len(matches)} with jobs in {', '.join(cities)} "
          f"| {len(failed)} failed | {len(blind)} list no location (could not be judged)")
    by_city: dict[str, int] = {}
    for match in matches:
        for city in match["cities"]:
            by_city[city] = by_city.get(city, 0) + 1
    print("  companies per city:", by_city)


if __name__ == "__main__":
    main()
