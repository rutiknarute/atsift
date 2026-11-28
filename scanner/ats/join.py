"""JOIN public company boards; hydrate matching jobs for authoritative dates.

Company identity is checked against the page's tenant domain. Most boards fit
in the embedded first page, so no extra API call is needed. The public API
accepts pageSize=5 (larger common page sizes currently return HTTP 422).
"""
from __future__ import annotations

import json
import re
from urllib.parse import quote

from bs4 import BeautifulSoup

from scanner.http import BoardUnavailable, fetch_json, fetch_text
from scanner.records import make_job
from scanner.text import strip_html
from scanner.ats.icims import _job_posting, _json_location

BASE = "https://join.com"
MAX_PAGES = 1000


def read_board(company: dict) -> tuple[dict, dict]:
    slug = str(company["slug"]).strip()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", slug):
        raise BoardUnavailable("invalid JOIN slug")
    document = fetch_text(f"{BASE}/companies/{quote(slug, safe='')}")
    script = BeautifulSoup(document, "html.parser").find("script", id="__NEXT_DATA__")
    try:
        state = json.loads(script.string)["props"]["pageProps"]["initialState"]
        tenant = state["company"]
        jobs = state["jobs"]
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise BoardUnavailable("JOIN page has no readable company board") from error
    if not isinstance(tenant, dict) or str(tenant.get("domain", "")).casefold() != slug.casefold():
        raise BoardUnavailable("JOIN returned a different company")
    if not tenant.get("id") or not tenant.get("isPublic", True) or not isinstance(jobs, dict) or not isinstance(jobs.get("items"), list):
        raise BoardUnavailable("JOIN board is not public")
    return tenant, jobs


def _records(items: list, company: dict) -> list[dict]:
    records = []
    for item in items:
        if not isinstance(item, dict) or not item.get("id") or not item.get("title"):
            continue
        # Numeric database IDs are not public posting URLs; idParam is.
        url_slug = item.get("idParam")
        if not url_slug:
            continue
        city = item.get("city") or {}
        city = city if isinstance(city, dict) else {}
        country = item.get("country") or {}
        country = country if isinstance(country, dict) else {}
        location = ", ".join(str(value) for value in [city.get("cityName"), city.get("countryName") or country.get("name")] if value)
        if item.get("workplaceType") == "REMOTE":
            location = f"Remote ({location})" if location else "Remote"
        category = item.get("category") or {}
        records.append(make_job(
            ats="join", company=company["name"], company_slug=company["slug"],
            job_id=item["id"], title=str(item["title"]),
            url=f"{BASE}/companies/{quote(company['slug'], safe='')}/jobs/{quote(str(url_slug), safe='')}",
            location=location,
            team=str(category.get("name") or "") if isinstance(category, dict) else "",
            # createdAt is the internal record creation date, not datePosted.
            posted_at=None,
        ))
    return records


def fetch(company: dict) -> list[dict]:
    tenant, payload = read_board(company)
    records = _records(payload["items"], company)
    pages = int((payload.get("pagination") or {}).get("pageCount") or 1)
    if pages > MAX_PAGES:
        raise BoardUnavailable("JOIN pagination exceeds supported limit")
    seen = {record["uid"] for record in records}
    for page in range(2, pages + 1):
        payload = fetch_json(f"{BASE}/api/public/companies/{tenant['id']}/jobs", params={
            "locale": "en-us", "page": page, "pageSize": 5,
            "sort": "+title", "withAggregations": "false",
        })
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise BoardUnavailable("invalid JOIN listing response")
        for record in _records(payload["items"], company):
            if record["uid"] not in seen:
                seen.add(record["uid"])
                records.append(record)
    return records


def hydrate(job: dict) -> dict | None:
    posting = _job_posting(fetch_text(job["url"]))
    posted_at = (
        posting.get("datePosted")
        or posting.get("datePublished")
        or posting.get("validFrom")
    ) if isinstance(posting, dict) else None
    if not posting or not posted_at:
        return None
    return make_job(
        ats="join", company=job["company"], company_slug=job["company_slug"],
        job_id=job["job_id"], title=job["title"], url=job["url"],
        location=_json_location(posting.get("jobLocation")) or job.get("location", ""),
        team=job.get("team", ""), posted_at=posted_at,
        description=strip_html(posting.get("description")),
        salary_context=json.dumps(posting["baseSalary"], ensure_ascii=False) if posting.get("baseSalary") else "",
    )
