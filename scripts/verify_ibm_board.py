"""Live, read-only IBM coverage audit; does not replace dashboard results.

    python3 scripts/verify_ibm_board.py --output /tmp/ibm-coverage.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scanner.ats.ibm import read_board
from scanner.boolean_search import title_categories
from scanner.companies import load_companies
from scanner.dates import within_window
from scanner.locations import screen_location


def audit(method):
    started = time.monotonic()
    jobs, coverage = read_board({**load_companies("ibm")[0], "ibm_method": method})
    ids = {job["uid"] for job in jobs}
    report = {
        "method": method,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "source": "https://www.ibm.com/careers/search",
        "coverage": coverage,
        "elapsed_seconds": round(time.monotonic() - started, 2),
        "locations": dict(Counter(job.get("location_verdict") or screen_location(job["location"]) for job in jobs)),
        "missing_posting_dates": sum(not job["posted_at"] for job in jobs),
        "missing_descriptions": sum(not job["description"] for job in jobs),
        "job_id_sha256": hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest(),
        "us_role_matches_by_window": {
            str(hours): sum((job.get("location_verdict") or screen_location(job["location"])) == "US"
                            and bool(title_categories(job["title"]))
                            and within_window(job["posted_at"], hours) for job in jobs)
            for hours in [24, 48, 96]
        },
        "date_precision": "day (UTC midnight normalization; no exact posting hour)",
    }
    return report, ids


def main():
    from scanner.ats.ibm_methods import METHODS
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", choices=(*METHODS, "all"), default="hybrid")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    results = []
    baseline = None
    failed = False
    for method in METHODS if args.method == "all" else [args.method]:
        print(f"Auditing IBM {method}…", file=sys.stderr, flush=True)
        try:
            report, ids = audit(method)
            if baseline is None:
                baseline = ids
            report["comparison"] = {
                "missing_from_first_method": len(baseline - ids),
                "additional_to_first_method": len(ids - baseline),
                "same_job_ids": ids == baseline,
            }
            print(f"{method}: {len(ids)} jobs in {report['elapsed_seconds']} seconds", file=sys.stderr, flush=True)
        except Exception as error:
            report = {"method": method, "error": str(error)}
            failed = True
            print(f"{method}: FAILED {error}", file=sys.stderr, flush=True)
        results.append(report)
        if args.output:
            args.output.write_text(json.dumps(results if args.method == "all" else report, indent=2) + "\n")
    print(json.dumps(results if args.method == "all" else results[0], indent=2))
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
