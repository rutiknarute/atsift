"""Amazon Jobs public search adapter, used for the AWS business category."""
from __future__ import annotations

from scanner.config import MAX_LOOKBACK_HOURS
from scanner.dates import within_window
from scanner.http import fetch_json
from scanner.records import make_job
from scanner.text import strip_html

BASE = "https://www.amazon.jobs"
PAGE_SIZE = 100


def fetch(company: dict) -> list[dict]:
    records = []
    for offset in range(0, 100000, PAGE_SIZE):
        # Newest first, so paging can stop at the widest scan window instead
        # of reading all ~9,000 AWS postings on every scan.
        payload = fetch_json(f"{BASE}/en/search.json", params={"base_query": "aws", "offset": offset, "result_limit": PAGE_SIZE, "sort": "recent"})
        jobs = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(jobs, list) or not jobs:
            break
        dates = [job.get("posted_date") for job in jobs if isinstance(job, dict) and job.get("posted_date")]
        if dates and not any(within_window(value, MAX_LOOKBACK_HOURS) for value in dates):
            break
        for job in jobs:
            if not isinstance(job, dict) or job.get("id") is None:
                continue
            records.append(make_job(ats="amazon", company=company["name"], company_slug=company["slug"], job_id=job["id"], title=str(job.get("title") or "").strip(), url=f"{BASE}{job.get('job_path')}" if str(job.get("job_path") or "").startswith("/") else str(job.get("job_path") or ""), location=str(job.get("location") or "").strip(), team=str(job.get("category") or "").strip(), posted_at=job.get("posted_date"), description=strip_html(job.get("description"))))
        if len(jobs) < PAGE_SIZE:
            break
    return records
