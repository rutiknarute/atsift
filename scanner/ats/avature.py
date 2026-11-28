"""Avature career-portal adapter.

Avature exposes server-rendered result and detail pages rather than a public
JSON feed. The catalog stores the portal root, for example:

    https://jobs.lenovo.com/en_US/careers

Result cards carry a stable requisition number and an explicit posted date.
Descriptions stay on the detail page and are fetched only after a posting has
passed the scanner's title and freshness filters.
"""

from __future__ import annotations

import json
import re
from html import unescape
from urllib.parse import urljoin
from bs4 import BeautifulSoup

from scanner.config import MAX_LOOKBACK_HOURS
from scanner.dates import within_window
from scanner.http import BoardUnavailable, fetch_text
from scanner.records import make_job
from scanner.text import strip_html

PAGE_LIMIT = 10
MAX_PAGES = 250


def _base_url(value: str) -> str:
    base = str(value or "").strip().rstrip("/")

    if not base.startswith("http"):
        raise BoardUnavailable("unparseable Avature portal URL")

    return re.sub(r"/(?:SearchJobs|JobDetail)(?:/.*)?$", "", base)


def _articles(page: str) -> list[str]:
    return re.findall(
        r'<article\b[^>]*class="[^"]*\barticle--result\b[^"]*"[^>]*>'
        r"(.*?)</article>",
        page,
        flags=re.IGNORECASE | re.DOTALL,
    )


def _first(pattern: str, text: str) -> str:
    match = re.search(pattern, text, flags=re.IGNORECASE | re.DOTALL)

    return strip_html(match.group(1)) if match else ""


def fetch(company: dict) -> list[dict]:
    base = _base_url(company["slug"])
    # Portals name their search page differently; a slug may end with it.
    search_path = 'SearchJobs'
    for name in ('Jobs', 'OpenRoles', 'SearchJobs'):
        if base.endswith('/' + name):
            search_path, base = name, base[: -len(name) - 1]
            break
    records: list[dict] = []
    seen: set[str] = set()
    offset = 0
    stale_probes = 0

    for _page_number in range(MAX_PAGES):
        page = fetch_text(
            f"{base}/{search_path}",
            params={
                "jobRecordsPerPage": PAGE_LIMIT,
                "jobOffset": offset,
                "folderRecordsPerPage": PAGE_LIMIT,
                "folderOffset": offset,
            },
        )
        articles = _articles(page)

        if not articles:
            if not records:
                raise BoardUnavailable('Avature page has no readable result cards (possibly blocked or changed)')
            break

        new_jobs = 0

        for article in articles:
            link = re.search(
                r'<a\b[^>]*href="([^"]*?/(?:JobDetail|FolderDetail)/[^"]+)"[^>]*>'
                r"(.*?)</a>",
                article,
                flags=re.IGNORECASE | re.DOTALL,
            )

            if not link:
                continue

            url = urljoin(base + "/", link.group(1))
            title = strip_html(link.group(2))
            subtitle = _first(
                r'<div\b[^>]*class="[^"]*article__header__text__subtitle'
                r'[^"]*"[^>]*>(.*?)</div>',
                article,
            )
            req = re.search(r"Req\s*#:\s*([^\s]+)", subtitle, re.I)
            posted = re.search(
                r"Posted\s+(\d{1,2}-[A-Za-z]{3}-\d{4})",
                subtitle,
                re.I,
            )
            location = re.split(r"\s+Req\s*#:", subtitle, maxsplit=1)[0]
            team = _first(
                r'<span\b[^>]*class="[^"]*\bparagraph\b[^"]*"[^>]*>'
                r"(.*?)</span>",
                article,
            )
            job_id = req.group(1) if req else url.rstrip("/").rsplit("/", 1)[-1]

            if not job_id or job_id in seen:
                continue

            seen.add(job_id)
            new_jobs += 1
            records.append(
                make_job(
                    ats="avature",
                    company=company["name"],
                    company_slug=company["slug"],
                    job_id=job_id,
                    title=title,
                    url=url,
                    location=location.strip(),
                    team=team,
                    posted_at=posted.group(1) if posted else None,
                    description="",
                )
            )

        if new_jobs == 0:
            break

        dates = [
            record.get("posted_at")
            for record in records[-new_jobs:]
            if record.get("posted_at")
        ]

        if dates and not any(
            within_window(value, MAX_LOOKBACK_HOURS) for value in dates
        ):
            break

        # Some portals (Siemens) cap the page at a handful of rows, carry no
        # date in the list and hold thousands of postings, so a full read can
        # never finish. Their list is newest-first, so date one posting per
        # page from its detail page and stop once that is outside the widest
        # window twice in a row. The dated copy replaces the list row, so the
        # request is not repeated later.
        if not dates and len(articles) < PAGE_LIMIT:
            probe = hydrate(records[-1])
            if probe is not None:
                records[-1] = probe
                fresh = within_window(probe.get("posted_at"), MAX_LOOKBACK_HOURS)
                stale_probes = 0 if fresh else stale_probes + 1
                if stale_probes >= 2:
                    break

        offset += len(articles)

    else:
        raise BoardUnavailable('Avature exceeded its pagination safety limit; results would be incomplete')
    return records


def fetch_detail(job: dict) -> str:
    """Read the named description section from an Avature detail page."""

    existing = str(job.get("description") or "").strip()

    if existing:
        return existing

    try:
        page = fetch_text(str(job.get("url") or ""))
    except BoardUnavailable:
        return ""

    schema = _schema_job(page)
    return _description_from_page(page, schema)


def _description_from_page(page: str, schema: dict) -> str:
    description = strip_html(schema.get("description"))

    if description:
        return description

    rich_fields = BeautifulSoup(page, 'html.parser').select(
        '.article__content__view .field--rich-text .article__content__view__field__value'
    )
    if rich_fields:
        return '\n\n'.join(field.get_text('\n', strip=True) for field in rich_fields)

    # Portals that put the description in an unlabelled field (Siemens): the
    # long field values are the description; the short ones are metadata.
    long_fields = [
        text for field in BeautifulSoup(page, 'html.parser').select('.article__content__view__field__value')
        if len(text := field.get_text('\n', strip=True)) >= 400
    ]
    if long_fields:
        return '\n\n'.join(long_fields)

    for article in re.findall(
        r"<article\b[^>]*>(.*?)</article>",
        page,
        flags=re.IGNORECASE | re.DOTALL,
    ):
        if not any(label in strip_html(article).casefold() for label in (
            'description and requirements', 'a snapshot of your day', 'what you bring',
        )):
            continue

        content = re.search(
            r'<div\b[^>]*class="[^"]*\barticle__content\b[^"]*"[^>]*>'
            r"(.*)",
            article,
            flags=re.IGNORECASE | re.DOTALL,
        )

        text = strip_html(content.group(1) if content else article)

        return re.sub(r"\n +", "\n", text)

    return ""


def _schema_job(document: str) -> dict:
    """Return the first schema.org JobPosting embedded by Avature."""

    scripts = re.findall(
        r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>'
        r"(.*?)</script>",
        str(document or ""),
        flags=re.IGNORECASE | re.DOTALL,
    )

    for raw in scripts:
        try:
            payload = json.loads(unescape(raw).strip())
        except (TypeError, ValueError):
            continue

        candidates = payload if isinstance(payload, list) else [payload]

        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue

            kind = candidate.get("@type")
            kinds = kind if isinstance(kind, list) else [kind]

            if any(str(value).casefold() == "jobposting" for value in kinds):
                return candidate

    return {}


_DETAIL_DATE = re.compile(r"\d{1,2}-[A-Za-z]{3}-\d{4}")


def _detail_fields(page: str) -> dict[str, str]:
    """Label -> value for the labelled fields on an Avature detail page."""
    fields: dict[str, str] = {}
    for field in BeautifulSoup(page, 'html.parser').select('.article__content__view__field'):
        label = field.select_one('.article__content__view__field__label')
        value = field.select_one('.article__content__view__field__value')
        if label is None or value is None:
            continue
        items = [item.get_text(' ', strip=True) for item in value.select('li')]
        text = ' · '.join(i for i in items if i) or value.get_text(' ', strip=True)
        fields.setdefault(label.get_text(' ', strip=True).casefold(), text)
    return fields


def hydrate(job: dict) -> dict | None:
    """Hydrate list rows whose Avature portal omits the posting date."""

    if job.get("posted_at"):
        return job

    try:
        page = fetch_text(str(job.get("url") or ""))
    except BoardUnavailable:
        return None

    schema = _schema_job(page)
    fields = _detail_fields(page)
    # Portals without schema.org data still print "Posted since 27-Nov-2026".
    posted = schema.get("datePosted") or next(
        (fields[label] for label in ("posted since", "posted", "date posted", "posting date")
         if _DETAIL_DATE.fullmatch(fields.get(label, ""))),
        None,
    )

    if not posted:
        return None

    places = schema.get('jobLocation') or []
    places = places if isinstance(places, list) else [places]
    locations = []
    for place in places:
        address = place.get('address') or {}
        locations.append(', '.join(str(address[k]) for k in ('addressLocality', 'addressRegion', 'addressCountry') if address.get(k)))
    if not locations:
        locations = [value for label in ("location(s)", "locations", "location")
                     if (value := fields.get(label))]
    return make_job(
        ats="avature",
        company=job["company"],
        company_slug=job["company_slug"],
        job_id=job["job_id"],
        title=job["title"],
        url=job["url"],
        location=' · '.join(locations) or job.get("location", ""),
        team=job.get("team", ""),
        posted_at=posted,
        description=_description_from_page(page, schema),
        salary_context=job.get("salary_context", ""),
        categories=job.get("categories", []),
    )
