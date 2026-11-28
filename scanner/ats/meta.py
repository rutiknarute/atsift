"""Meta Careers adapter.

Meta has no listing API a plain client can read. It does publish a sitemap
of every open role (``/jobsearch/sitemap.xml``), and each role page carries a
schema.org JobPosting with title, locations, posting date and description.

The sitemap has no titles and its ``lastmod`` is the generation time, so a
role's details can only come from its own page (about 1 MB). To keep that
affordable every page is read once and cached on disk; later scans read only
roles that are new since the last one, and roles that left the sitemap are
dropped from the cache.
"""

from __future__ import annotations

import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from html import unescape

from scanner.config import DATA_DIR
from scanner.http import BoardUnavailable, ScanCancelled, _local, cancellation_scope, fetch_text
from scanner.jsonio import read_json, write_json
from scanner.records import make_job
from scanner.text import strip_html

SITEMAP_URL = "https://www.metacareers.com/jobsearch/sitemap.xml"
CACHE_PATH = DATA_DIR / "meta_jobs_cache.json"
WORKERS = 4
# Persist progress this often so a cancelled first run is not wasted.
SAVE_EVERY = 100

_JOB_URL = re.compile(r"<loc>\s*(https://www\.metacareers\.com/profile/job_details/(\d+)/?)\s*</loc>")
_LD_JSON = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
_cache_lock = threading.Lock()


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
        if not isinstance(place, dict):
            continue
        address = place.get("address") if isinstance(place.get("address"), dict) else {}
        name = str(place.get("name") or "").strip() or ", ".join(
            str(address[key]) for key in ("addressLocality", "addressRegion") if address.get(key))
        country = address.get("addressCountry")
        country = country.get("name") if isinstance(country, dict) else country
        if country and str(country) not in name:
            name = f"{name}, {country}" if name else str(country)
        if name and name not in names:
            names.append(name)
    return "; ".join(names)


def _read_role(url: str) -> dict | None:
    """One role's cacheable details, or None if the page has no posting."""
    posting = _posting(fetch_text(url, headers={"Accept": "text/html"}))
    if posting is None:
        return None
    return {
        "title": str(posting.get("title") or "").strip(),
        "location": _locations(posting),
        "posted_at": posting.get("datePosted"),
        "description": strip_html(posting.get("description")),
    }


def fetch(company: dict) -> list[dict]:
    sitemap = fetch_text(SITEMAP_URL, headers={"Accept": "application/xml"})
    urls = {job_id: url for url, job_id in _JOB_URL.findall(sitemap)}
    if not urls:
        raise BoardUnavailable("Meta careers sitemap lists no job pages")

    stored = read_json(CACHE_PATH, {})
    cache = {job_id: role for job_id, role in (stored if isinstance(stored, dict) else {}).items()
             if job_id in urls and isinstance(role, dict)}
    missing = [job_id for job_id in urls if job_id not in cache]
    event = getattr(_local, "cancel_event", None)
    done = 0

    def read(job_id):
        with cancellation_scope(event):
            try:
                return job_id, _read_role(urls[job_id])
            except BoardUnavailable:
                return job_id, None

    try:
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            for job_id, role in pool.map(read, missing):
                if role and role["title"]:
                    cache[job_id] = role
                done += 1
                if done % SAVE_EVERY == 0:
                    with _cache_lock:
                        write_json(CACHE_PATH, cache)
    except ScanCancelled:
        with _cache_lock:
            write_json(CACHE_PATH, cache)
        raise
    if missing or len(cache) != len(stored if isinstance(stored, dict) else {}):
        with _cache_lock:
            write_json(CACHE_PATH, cache)

    if not cache:
        raise BoardUnavailable("Meta job pages no longer carry a readable JobPosting")

    return [
        make_job(ats="meta", company=company["name"], company_slug=company["slug"], job_id=job_id,
                 title=role["title"], url=urls[job_id], location=role.get("location", ""),
                 posted_at=role.get("posted_at"), description=role.get("description", ""))
        for job_id, role in cache.items()
    ]
