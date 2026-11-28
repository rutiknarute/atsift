"""IBM's public careers index: bulk pages plus exhaustive ID reconciliation.

Date-sorted v1 pages overlap even on an unchanged index. Reconcile through
v2 (used by IBM's search UI), excluding every document already read, until
zero remain. See docs/ibm-careers.md for field mappings and live evidence.
"""
from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from scanner.dates import parse_timestamp
from scanner.http import BoardUnavailable, fetch_json
from scanner.records import make_job
from scanner.text import strip_html

BASE = "https://www-api.ibm.com/search/api/v1/ibmcom/appid/careers/responseFormat/json"
SEARCH_API = "https://www-api.ibm.com/search/api/v2"
PAGE_LIMIT = 500
RECONCILE_LIMIT = 100  # v2 rejects larger sizes.
MAX_PAGES = 1_000  # Safety limit: raise instead of returning a truncated board.
SOURCE_FIELDS = [
    "title", "url", "raw_body", "effectivedate", "dcdate", "internal_only",
    "field_text_01", "field_keyword_05", "field_keyword_08",
    "field_keyword_17", "field_keyword_18", "field_keyword_19", "field_keyword_21",
]


def _attributes(job: dict) -> dict:
    result = {}
    attributes = job.get("docattributes")
    if isinstance(attributes, list):
        for item in attributes:
            if isinstance(item, dict):
                result.update(item)
    return result


def _text(value) -> str:
    if isinstance(value, list):
        return ", ".join(_text(item) for item in value if item)
    return str(value or "").strip()


def _count(value) -> int:
    try:
        count = int(str(value))
    except (TypeError, ValueError):
        raise BoardUnavailable("IBM returned an invalid result count") from None
    if count < 0:
        raise BoardUnavailable("IBM returned a negative result count")
    return count


def _record(company: dict, source: dict) -> dict | None:
    if _text(source.get("internal_only")).lower() == "true":
        return None
    url = _text(source.get("url"))
    parsed = urlparse(url)
    job_id = _text(source.get("field_text_01")) or (
        parse_qs(parsed.query).get("jobId") or [""]
    )[0]
    title = _text(source.get("title"))
    body = _text(source.get("raw_body"))
    if (not job_id.isdigit() or not title or not body
            or parsed.scheme != "https" or parsed.hostname != "careers.ibm.com"):
        raise BoardUnavailable("IBM posting missing a valid ID, URL, title or full body")
    location = _text(source.get("field_keyword_19"))
    cities = _text(source.get("field_keyword_21"))
    # The compact display uses country codes (DE, CA, CO, IL) that collide
    # with US state abbreviations. Prefer the separate cities/country fields.
    location = ", ".join(city.strip() for city in cities.split(",")
                         if city.strip() and city.strip().casefold() != "no city") or location
    country = _text(source.get("field_keyword_05"))
    if country and country.casefold() not in location.casefold():
        location = ", ".join(part for part in (location, country) if part)
    # Matches JobPosting.datePosted on the detail page. dcdate is often a
    # later refresh and must never make an old role appear freshly posted.
    posted = parse_timestamp(source.get("effectivedate"))
    record = make_job(
        ats="ibm", company=company["name"], company_slug=company["slug"],
        job_id=job_id, title=title, url=url, location=location,
        team=_text(source.get("field_keyword_08")),
        posted_at=posted.isoformat() if posted else None,
        description=strip_html(body),
    )
    record.update(
        posted_at_precision="day",
        source_updated_at=_text(source.get("dcdate")) or None,
        work_arrangement=_text(source.get("field_keyword_17")),
        experience_level=_text(source.get("field_keyword_18")),
    )
    if country:
        record["location_verdict"] = "US" if "united states" in country.casefold() else "NON_US"
    return record


def _read_hybrid(company: dict) -> tuple[list[dict], dict]:
    """Return jobs and coverage evidence; any incomplete read raises."""
    records: dict[str, dict] = {}
    documents: set[str] = set()
    offset = pages = 0
    initial_total = None

    def consume(document_id, source):
        if not isinstance(document_id, str) or not document_id or not isinstance(source, dict):
            raise BoardUnavailable("IBM returned an invalid search document")
        if document_id in documents:
            return
        record = _record(company, source)
        documents.add(document_id)
        if record is not None:
            records.setdefault(record["uid"], record)

    while True:
        if pages >= MAX_PAGES:
            raise BoardUnavailable("IBM bulk pagination exceeded its safety limit")
        payload = fetch_json(BASE, params={
            "scope": "careers2", "rmdt": "ALL", "appid": "careers",
            "sortby": "-dcdate", "fr": offset, "nr": PAGE_LIMIT,
            "query": "", "cc": "us", "lang": "en", "sm": "false",
        })
        try:
            search = payload["resultset"]["searchresults"]
            jobs = search["searchresultlist"]
            total = _count(search["totalresults"])
        except (KeyError, TypeError):
            raise BoardUnavailable("IBM bulk search response shape changed") from None
        if not isinstance(jobs, list):
            raise BoardUnavailable("IBM bulk search did not return a job list")
        if "startindex" in search and _count(search["startindex"]) != offset:
            raise BoardUnavailable("IBM bulk search ignored the requested offset")
        pages += 1
        if initial_total is None:
            initial_total = total
        if not jobs:
            break  # Reconciliation also covers short/empty/changing bulk feeds.
        previous_count = len(documents)
        for job in jobs:
            if not isinstance(job, dict):
                raise BoardUnavailable("IBM returned a malformed bulk posting")
            consume(job.get("id"), {**job, **_attributes(job)})
        offset += len(jobs)  # Honor server page-size clamps.
        if offset >= total or len(documents) == previous_count:
            break

    reconciliation_pages = 0
    while True:
        if reconciliation_pages >= MAX_PAGES:
            raise BoardUnavailable("IBM reconciliation exceeded its safety limit")
        payload = fetch_json(SEARCH_API, method="POST", json_body={
            "appId": "careers", "scopes": ["careers2"],
            "query": {"bool": {"must": [], "must_not": [
                {"ids": {"values": sorted(documents)}}
            ]}} if documents else {"bool": {"must": []}},
            "size": RECONCILE_LIMIT, "from": 0,
            "lang": "zz", "localeSelector": {}, "_source": SOURCE_FIELDS,
        })
        try:
            hits = payload["hits"]
            remaining = _count(hits["total"]["value"])
            exact = hits["total"]["relation"] == "eq"
            batch = hits["hits"]
            failed_shards = _count(payload["_shards"]["failed"])
        except (KeyError, TypeError):
            raise BoardUnavailable("IBM reconciliation response shape changed") from None
        if payload.get("timed_out") is not False or failed_shards or not exact:
            raise BoardUnavailable("IBM could not confirm complete search coverage")
        if not isinstance(batch, list):
            raise BoardUnavailable("IBM reconciliation did not return a job list")
        reconciliation_pages += 1
        if remaining == 0 and not batch:
            break
        if not batch or remaining < len(batch):
            raise BoardUnavailable("IBM reconciliation returned inconsistent counts")
        previous_count = len(documents)
        for hit in batch:
            if not isinstance(hit, dict):
                raise BoardUnavailable("IBM returned a malformed reconciliation posting")
            consume(hit.get("_id"), hit.get("_source"))
        if len(documents) == previous_count:
            raise BoardUnavailable("IBM reconciliation repeated already-read documents")

    return list(records.values()), {
        "initial_total": initial_total, "documents_read": len(documents),
        "unique_jobs": len(records), "bulk_pages": pages,
        "reconciliation_pages": reconciliation_pages, "remaining": 0,
    }


def read_board(company: dict) -> tuple[list[dict], dict]:
    # Keep all strategies behind one adapter so identities and screening agree.
    from scanner.ats.ibm_methods import read_board as read_method
    return read_method(company)


def fetch(company: dict) -> list[dict]:
    return read_board(company)[0]
