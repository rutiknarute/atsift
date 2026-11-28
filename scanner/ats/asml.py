"""ASML careers adapter.

ASML's Sitecore search API now requires a bearer token (the old static key
returns 401), and its Workday board is refused by Cloudflare for this
scanner's client. Its own site, though, publishes a job-posting sitemap that
robots.txt allows (``Allow: /en/careers/``):

    https://www.asml.com/en/job_posting-sitemap.xml

Each entry gives the job URL (title and requisition id in the slug) and a
``lastmod`` equal to the posting date. Location and description come from the
job page's embedded ``jobData`` and are read only for postings that pass the
title filter and are inside the scanner's widest window.
"""

from __future__ import annotations

import json
import re

from scanner.config import MAX_LOOKBACK_HOURS
from scanner.dates import within_window
from scanner.http import BoardUnavailable, fetch_text
from scanner.records import make_job
from scanner.text import strip_html

SITEMAP_URL = "https://www.asml.com/en/job_posting-sitemap.xml"
WIDGET_ID = "asml_job_search"  # catalog identifier, kept from the old adapter

_ENTRY = re.compile(
    r"<loc>\s*(https://www\.asml\.com/en/careers/find-your-job/([^<\s]+?)-+(j\d{6,}))\s*</loc>"
    r"\s*<lastmod>\s*([^<\s]+)\s*</lastmod>",
    re.IGNORECASE,
)
_NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.DOTALL)


def fetch(company: dict) -> list[dict]:
    if str(company.get("slug") or "").strip() != WIDGET_ID:
        raise BoardUnavailable("unrecognized ASML career-site identifier")

    sitemap = fetch_text(SITEMAP_URL, headers={"Accept": "application/xml"})
    records, seen = [], set()
    for url, slug, job_id, lastmod in _ENTRY.findall(sitemap):
        job_id = job_id.upper()
        if job_id in seen:
            continue
        seen.add(job_id)
        records.append(make_job(
            ats="asml", company=company["name"], company_slug=company["slug"], job_id=job_id,
            title=re.sub(r"[-\s]+", " ", slug).strip().title(), url=url, posted_at=lastmod,
        ))
    if not records:
        raise BoardUnavailable("ASML job sitemap lists no postings")
    return records


def hydrate(job: dict) -> dict | None:
    """Fill the real title, location and description from the job page."""
    # Outside every window: the scan will drop it, so skip the page request.
    if not within_window(job.get("posted_at"), MAX_LOOKBACK_HOURS):
        return job
    try:
        document = fetch_text(str(job.get("url") or ""), headers={"Accept": "text/html"})
    except BoardUnavailable:
        return None
    match = _NEXT_DATA.search(document)
    try:
        data = json.loads(match.group(1))["props"]["pageProps"]["jobData"] if match else None
    except (ValueError, KeyError, TypeError):
        data = None
    if not isinstance(data, dict):
        return None
    return make_job(
        ats="asml", company=job["company"], company_slug=job["company_slug"], job_id=job["job_id"],
        title=str(data.get("displayJobTitle") or job["title"]).strip(), url=job["url"],
        location=str(data.get("location") or "").strip(),
        team=re.sub(r"[\[\]']", "", str(data.get("team") or "")).strip(),
        posted_at=data.get("datePosted") or job.get("posted_at"),
        description=strip_html(data.get("descriptionExternal")),
        categories=job.get("categories", []),
    )
