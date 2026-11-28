"""Read every board in a catalog once and report which ones actually work.

Read-only by default: it calls the same adapters a scan does, at the same
provider pacing, but never touches the job store or the scan status.

    python scripts/audit_boards.py top2
    python scripts/audit_boards.py core --report data/board_audit_core.json
    python scripts/audit_boards.py core --from-report data/board_audit_core.json --retire-dead

Each board lands in one bucket:

    ok        read, with at least one posting
    empty     read, zero postings (a real empty board, or a token the ATS
              accepts but does not know: SmartRecruiters answers both the same)
    dead      the ATS says the board does not exist (HTTP 404/410)
    failed    anything else: blocked, throttled, layout changed, bad address

`--retire-dead` re-checks every dead board a second time and moves the ones
that are still dead out of the catalog into data/companies_retired.csv, with
the reason and date, so nothing is lost and a scan stops spending requests
and error rows on them.
"""

from __future__ import annotations

import argparse
import collections
import csv
import io
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scanner import http  # noqa: E402
from scanner.ats import fetch_company  # noqa: E402
from scanner.companies import interleave_by_provider, load_companies  # noqa: E402
from scanner.config import COMPANY_DATASET_PATHS, DATA_DIR, MAX_LOOKBACK_HOURS, MAX_WORKERS  # noqa: E402
from scanner.dates import within_window  # noqa: E402

RETIRED_PATH = DATA_DIR / "companies_retired.csv"
RETIRED_FIELDS = ["name", "ats", "slug", "source_url", "retired_from", "reason", "checked_at"]
DEAD_STATUSES = (404, 410)


def check(company: dict) -> dict:
    row = {key: company.get(key, "") for key in ("name", "ats", "slug", "source_url")}
    started = time.monotonic()
    try:
        jobs = fetch_company(company)
    except Exception as error:  # noqa: BLE001 - every failure is a result here
        status = getattr(error, "status_code", None)
        return {**row, "bucket": "dead" if status in DEAD_STATUSES else "failed",
                "error": f"{type(error).__name__}: {str(error)[:200]}", "status": status,
                "seconds": round(time.monotonic() - started, 1)}
    return {**row, "bucket": "ok" if jobs else "empty", "jobs": len(jobs),
            "in_window": sum(bool(j.get("posted_at")) and within_window(j["posted_at"], MAX_LOOKBACK_HOURS) for j in jobs),
            "undated": sum(not j.get("posted_at") for j in jobs),
            "seconds": round(time.monotonic() - started, 1)}


def audit(companies: list[dict], workers: int) -> list[dict]:
    results, started = [], time.monotonic()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(check, company) for company in companies]
        for done, future in enumerate(as_completed(futures), 1):
            results.append(future.result())
            if done % 500 == 0:
                print(f"  {done}/{len(companies)} boards, {time.monotonic() - started:.0f}s", file=sys.stderr, flush=True)
    return results


def summarize(dataset: str, results: list[dict]) -> None:
    buckets = collections.Counter(r["bucket"] for r in results)
    print(f"{dataset}: {len(results)} boards | ok {buckets['ok']} | empty {buckets['empty']} "
          f"| dead {buckets['dead']} | failed {buckets['failed']} | postings {sum(r.get('jobs', 0) for r in results)}")
    by_ats = collections.defaultdict(collections.Counter)
    for r in results:
        by_ats[r["ats"]][r["bucket"]] += 1
    for ats, counts in sorted(by_ats.items(), key=lambda item: -sum(item[1].values())):
        print(f"  {ats:18s} {sum(counts.values()):6d}  " + "  ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    lanes = {name: (lane.requests, lane.throttles) for name, lane in http._lanes.items() if lane.slots is not None}
    if lanes:
        print("  provider lanes (requests, throttled responses):", lanes)
    reasons = collections.Counter((r["ats"], r["error"][:80]) for r in results if r["bucket"] == "failed")
    for (ats, reason), count in reasons.most_common(15):
        print(f"  failed {count:5d}  {ats:16s} {reason}")


def retire_dead(dataset: str, results: list[dict], workers: int) -> int:
    dead = [r for r in results if r["bucket"] == "dead"]
    if not dead:
        print("No dead boards to retire.")
        return 0
    print(f"Re-checking {len(dead)} dead boards before retiring them…", file=sys.stderr)
    # Fresh process state: the 404 cache from the first pass must not answer.
    http._missing.clear()
    confirmed = {(r["ats"], r["slug"]) for r in audit([dict(r) for r in dead], workers) if r["bucket"] == "dead"}
    path = COMPANY_DATASET_PATHS[dataset]
    text = path.read_text(encoding="utf-8")
    reader = csv.DictReader(io.StringIO(text))
    fields, kept, retired = reader.fieldnames, [], []
    for row in reader:
        key = (str(row.get("ats") or "").strip().lower(), str(row.get("slug") or "").strip())
        (retired if key in confirmed else kept).append(row)
    if not retired:
        print("No board was still dead on the second check.")
        return 0
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(kept)
    path.write_text(out.getvalue(), encoding="utf-8")
    new_file = not RETIRED_PATH.exists()
    with RETIRED_PATH.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=RETIRED_FIELDS, lineterminator="\n", extrasaction="ignore")
        if new_file:
            writer.writeheader()
        checked = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for row in retired:
            writer.writerow({**row, "retired_from": dataset, "checked_at": checked,
                             "reason": "ATS reports the board does not exist (404/410), confirmed on two reads"})
    print(f"Retired {len(retired)} dead boards from {path.name} into {RETIRED_PATH.name}; {len(kept)} remain.")
    return len(retired)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dataset", choices=sorted(COMPANY_DATASET_PATHS))
    parser.add_argument("--workers", type=int, default=MAX_WORKERS)
    parser.add_argument("--report", type=Path, help="write per-board results as JSON")
    parser.add_argument("--from-report", type=Path, help="reuse a previous --report instead of reading every board again")
    parser.add_argument("--retire-dead", action="store_true", help="move boards confirmed dead on a second read to companies_retired.csv")
    args = parser.parse_args()

    if args.from_report:
        results = json.loads(args.from_report.read_text())
    else:
        results = audit(interleave_by_provider(load_companies(args.dataset)), args.workers)
        if args.report:
            args.report.write_text(json.dumps(results, indent=1))
    summarize(args.dataset, results)
    if args.retire_dead:
        retire_dead(args.dataset, results, args.workers)


if __name__ == "__main__":
    main()
