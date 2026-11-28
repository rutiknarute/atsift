"""Google Careers adapter (also serves Google DeepMind).

Google has no jobs API, but its public results page server-renders each page
of 20 postings as JSON inside an ``AF_initDataCallback`` block, complete with
description, locations and timestamps. robots.txt allows the results path.

    /about/careers/applications/jobs/results/?sort_by=date&location=United States&page=N

Results are newest-first only approximately, so paging stops after two
consecutive pages with nothing inside the scanner's widest window.
"""

from __future__ import annotations

import json
import re

from scanner.config import MAX_LOOKBACK_HOURS
from scanner.dates import within_window
from scanner.http import BoardUnavailable, fetch_text
from scanner.records import make_job
from scanner.text import strip_html

RESULTS_URL = "https://www.google.com/about/careers/applications/jobs/results/"
PAGE_SIZE = 20
MAX_PAGES = 200
STALE_PAGES = 2
# Catalog slug -> the site's `company` filter. "google" means every company.
COMPANY_FILTERS = {"google": None, "deepmind": "DeepMind"}

_DATA = re.compile(
    r"AF_initDataCallback\(\{key: 'ds:1'.*?data:(\[.*?\]), sideChannel", re.DOTALL
)


def _text(value) -> str:
    """Rich-text fields arrive as [null, "<html>"]."""
    if isinstance(value, list) and len(value) > 1 and isinstance(value[1], str):
        return value[1]
    return ""


def _field(row: list, index: int):
    return row[index] if len(row) > index else None


def _page(company_filter: str | None, page: int) -> tuple[list, int | None]:
    params = {"sort_by": "date", "location": "United States", "page": page}
    if company_filter:
        params["company"] = company_filter
    document = fetch_text(RESULTS_URL, params=params, headers={"Accept": "text/html"})
    match = _DATA.search(document)
    if match is None:
        raise BoardUnavailable("Google careers page no longer embeds its job data")
    try:
        data = json.loads(match.group(1))
    except ValueError as error:
        raise BoardUnavailable("Google careers job data is not valid JSON") from error
    if not isinstance(data, list) or not data:
        raise BoardUnavailable("Google careers job data changed shape")
    rows = data[0] if isinstance(data[0], list) else []
    total = data[2] if len(data) > 2 and isinstance(data[2], int) else None
    return rows, total


def fetch(company: dict) -> list[dict]:
    slug = str(company.get("slug") or "").strip().lower()
    if slug not in COMPANY_FILTERS:
        raise BoardUnavailable("unrecognized Google careers identifier")

    records: list[dict] = []
    seen: set[str] = set()
    stale_pages = 0

    for page in range(1, MAX_PAGES + 1):
        rows, total = _page(COMPANY_FILTERS[slug], page)
        if not rows:
            break
        fresh = 0
        for row in rows:
            if not isinstance(row, list) or len(row) < 2 or not row[0]:
                continue
            job_id = str(row[0])
            stamp = _field(row, 12)
            posted = stamp[0] if isinstance(stamp, list) and stamp and isinstance(stamp[0], int) else None
            if posted is None or within_window(posted, MAX_LOOKBACK_HOURS):
                fresh += 1
            if job_id in seen:
                continue
            seen.add(job_id)
            places = _field(row, 9)
            locations = [str(place[0]).strip() for place in places or []
                         if isinstance(place, list) and place and place[0]]
            description = "\n\n".join(
                part for part in (strip_html(_text(_field(row, index))) for index in (10, 3, 4)) if part
            )
            records.append(make_job(
                ats="google",
                company=company["name"],
                company_slug=company["slug"],
                job_id=job_id,
                title=str(row[1] or "").strip(),
                url=f"{RESULTS_URL}{job_id}",
                location="; ".join(locations),
                team=str(_field(row, 7) or "").strip(),
                posted_at=posted,
                description=description,
            ))
        stale_pages = 0 if fresh else stale_pages + 1
        if stale_pages >= STALE_PAGES or len(rows) < PAGE_SIZE:
            break
        if total is not None and page * PAGE_SIZE >= total:
            break

    return records
