"""Deel ATS job boards (jobs.deel.com/<org>).

robots.txt allows crawling and advertises a per-organisation sitemap. The
sitemap lists job pages by opaque ID with no title, so every page is read;
each carries a schema.org JobPosting with title, locations, posting date and
description. Boards are small (Klarna: about 80 roles), so this is one
request per role per scan.
"""

from __future__ import annotations

import json
import re
from html import unescape

from scanner.http import BoardUnavailable, fetch_text
from scanner.records import make_job
from scanner.text import strip_html

BASE = "https://jobs.deel.com"
MAX_JOBS = 1000

_JOB_URL = re.compile(r"<loc>\s*(https://jobs\.deel\.com/[^<\s]+/job-details/([0-9a-f-]{36})/overview)\s*</loc>")
_LD_JSON = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)


def _posting(document: str) -> dict | None:
    for raw in _LD_JSON.findall(document):
        try:
            value = json.loads(unescape(raw).strip())
        except ValueError:
            continue
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                return item
    return None


def _locations(posting: dict) -> str:
    places = posting.get("jobLocation") or []
    places = places if isinstance(places, list) else [places]
    names = []
    for place in places:
        address = place.get("address") if isinstance(place, dict) else None
        if not isinstance(address, dict):
            continue
        country = address.get("addressCountry")
        country = country.get("name") if isinstance(country, dict) else country
        name = ", ".join(str(part) for part in (
            address.get("addressLocality"), address.get("addressRegion"), country) if part)
        if name and name not in names:
            names.append(name)
    if not names and str(posting.get("jobLocationType") or "").upper() == "TELECOMMUTE":
        names.append("Remote")
    return "; ".join(names)


def fetch(company: dict) -> list[dict]:
    org = str(company.get("slug") or "").strip().strip("/")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", org):
        raise BoardUnavailable("unparseable Deel organisation slug")
    sitemap = fetch_text(f"{BASE}/{org}/sitemap.xml", headers={"Accept": "application/xml"})
    pages = dict((job_id, url) for url, job_id in _JOB_URL.findall(sitemap))
    if len(pages) > MAX_JOBS:
        raise BoardUnavailable("Deel board exceeds the per-scan page limit")

    records = []
    for job_id, url in pages.items():
        try:
            posting = _posting(fetch_text(url, headers={"Accept": "text/html"}))
        except BoardUnavailable:
            continue
        if posting is None:
            continue
        records.append(make_job(
            ats="deel", company=company["name"], company_slug=company["slug"], job_id=job_id,
            title=str(posting.get("title") or "").strip(), url=url, location=_locations(posting),
            posted_at=posting.get("datePosted"), description=strip_html(posting.get("description")),
        ))
    if pages and not records:
        raise BoardUnavailable("Deel job pages no longer carry a readable JobPosting")
    return records
