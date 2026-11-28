"""Controlled before/after scan benchmark, isolated from user stores/network.

Uses the original committed pipeline as a baseline with 24 workers, and the
working pipeline with 48 workers. Both get identical simulated 5ms board I/O
and confirmed-US postings without AI. Includes real atomic/fsync status and
result writes into temporary directories. This measures pipeline overhead,
not internet throughput or model latency.

python3 scripts/benchmark_scan.py --boards 2000 --jobs-per-board 4
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scanner import scan, status
from scanner.jsonio import write_json


def historical_module(path, name):
    content = subprocess.check_output(["git", "show", f"HEAD:{path}"], cwd=ROOT, text=True)
    module = types.ModuleType(name)
    exec(compile(content, path, "exec"), module.__dict__)
    return module


def run(module, state, *, workers, boards, jobs_per_board):
    with tempfile.TemporaryDirectory(prefix="atsift-benchmark-") as folder:
        directory = Path(folder)
        counts = {"status_writes": 0, "job_writes": 0}
        def status_write(path, value):
            counts["status_writes"] += 1
            write_json(directory / "status.json", value)
        def save_jobs(jobs, **kwargs):
            counts["job_writes"] += 1
            write_json(directory / "jobs.json", {"jobs": jobs, **kwargs})
        def prepare(company, *args):
            time.sleep(0.005)
            return [{"uid": f"{company['index']}:{index}", "company": f"Employer {company['index']}", "title": "Software Engineer", "location": "Austin, TX", "description": "", "age_hours": float(index)} for index in range(jobs_per_board)]
        with (
            patch.object(module, "status", state),
            patch.object(module, "MAX_WORKERS", workers),
            patch.object(module, "load_companies", lambda dataset: [{"index": index} for index in range(boards)]),
            patch.object(module, "_prepare_company", prepare),
            patch.object(module, "load_analysis_cache", lambda: {}),
            patch.object(module, "save_analysis_cache", lambda cache: None),
            patch.object(module, "save_jobs", save_jobs),
            patch.object(module, "USE_OLLAMA_ANALYSIS", False),
            patch.object(state, "write_json", status_write),
        ):
            started = time.perf_counter()
            result = module.run_scan()
            seconds = time.perf_counter() - started
        assert result["count"] == boards * jobs_per_board
        return {"seconds": round(seconds, 3), "workers": workers, "matches": result["count"], **counts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--boards", type=int, default=2000)
    parser.add_argument("--jobs-per-board", type=int, default=4)
    args = parser.parse_args()
    previous = historical_module("scanner/scan.py", "baseline_scan")
    previous_status = historical_module("scanner/status.py", "baseline_status")
    baseline = run(previous, previous_status, workers=24, boards=args.boards, jobs_per_board=args.jobs_per_board)
    print("baseline", json.dumps(baseline), flush=True)
    current = run(scan, status, workers=48, boards=args.boards, jobs_per_board=args.jobs_per_board)
    print("current", json.dumps(current), flush=True)
    print("speedup", round(baseline["seconds"] / current["seconds"], 2), flush=True)


if __name__ == "__main__":
    main()
