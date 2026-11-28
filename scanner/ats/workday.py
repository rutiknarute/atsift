"""
Workday job board adapter.

Workday has no uniform slug — every tenant is its own host, which is why the
Workday catalog stores a full board URL and lives in a separate dataset.

    https://23andme.wd5.myworkdayjobs.com/23
            tenant   host                  board

The public read API sits at a derived path:

    https://<host>/wday/cxs/<tenant>/<board>/jobs   (POST, paged)

Each posting's `externalPath` is relative to the *board*, not to the host, so
the apply URL is <origin>/<board><externalPath> — dropping the board segment
gives a link that 404s.

Dates come back as human text ("Posted 3 Days Ago"), so they need parsing
rather than a timestamp parse.
"""

from __future__ import annotations

import logging
import re
from datetime import timedelta
from urllib.parse import urlparse

from scanner.config import MAX_LOOKBACK_HOURS
from scanner.dates import now_utc, within_window
from scanner.http import BoardUnavailable, fetch_json
from scanner.records import make_job
from scanner.text import strip_html

PAGE_LIMIT = 20
MAX_PAGES = 250
# Consecutive pages with nothing inside the widest scan window before paging
# stops. Two, not one, so pinned postings on page one cannot end a read early.
STALE_PAGES = 2
# Pages sampled beyond a stale run, relative to it, to find a main list that
# starts after a featured block. The longest featured block observed is nine
# pages (Walmart), so the last sample reaches past that.
LOOKAHEAD_PAGES = (3, 6, 10)

logger = logging.getLogger(__name__)

_RELATIVE = re.compile(
    r"(\d+)\s*\+?\s*(day|days|hour|hours|week|weeks|month|months)",
    re.IGNORECASE,
)

# A Workday path may carry a locale prefix: /en-US/BoardName/job/...
_LOCALE = re.compile(r"^[a-z]{2}(-[A-Za-z]{2,4})?$")


def parse_board_url(slug: str) -> tuple[str, str, str] | None:
    """Split a Workday board URL into (host, tenant, board)."""

    text = str(slug or "").strip()

    if not text:
        return None

    if not text.startswith("http"):
        text = f"https://{text}"

    parsed = urlparse(text)
    host = parsed.netloc

    if not host or not any(
        domain in host
        for domain in ("myworkdayjobs.com", "myworkdaysite.com")
    ):
        return None

    segments = [part for part in parsed.path.split("/") if part]

    if "myworkdaysite.com" in host:
        # Workday's newer public form is
        # /en-US/recruiting/<tenant>/<board>/job/..., while its CXS API still
        # uses /wday/cxs/<tenant>/<board>/jobs.
        try:
            recruiting = segments.index("recruiting")
            tenant = segments[recruiting + 1]
            board = segments[recruiting + 2]
        except (ValueError, IndexError):
            return None

        return host, tenant, board

    tenant = host.split(".")[0]

    if not segments:
        return None

    # Paths sometimes carry a locale prefix: /en-US/BoardName
    board = segments[-1]

    return host, tenant, board


def posting_url(
    origin: str,
    board: str,
    raw_path: str,
    tenant: str = "",
) -> str:
    """
    The public URL a candidate can actually open.

    `externalPath` from the CXS API is relative to the *board*, not to the
    host — "/job/Austin-TX/Data-Analyst_JR1". Hung off the bare origin it
    404s, so the board segment has to be put back.

    Normalises through `external_path` first, so a tenant that ever returns a
    path already carrying its board cannot produce "/board/board/job/...".
    """

    path = external_path(raw_path, board)

    if "myworkdaysite.com" in origin:
        prefix = f"/en-US/recruiting/{tenant}/{board}"

        return f"{origin}{prefix}{path}" if path else f"{origin}{prefix}"

    if not path:
        return f"{origin}/{board}"

    return f"{origin}/{board}{path}"


def external_path(path: str, board: str) -> str:
    """
    Recover the API-relative path from a public URL.

    The inverse of `posting_url`. Tolerates a locale prefix, and a URL stored
    before the board segment was included, so old records keep resolving.
    """

    segments = [part for part in str(path or "").split("/") if part]

    if segments and _LOCALE.match(segments[0]):
        segments = segments[1:]

    # Newer myworkdaysite URLs carry
    # /recruiting/<tenant>/<board>/job/... instead of /<board>/job/....
    # The CXS detail endpoint wants only /job/..., just like the classic URL.
    if (
        len(segments) >= 3
        and segments[0].casefold() == "recruiting"
        and segments[2].casefold() == board.casefold()
    ):
        segments = segments[3:]

    if segments and segments[0].casefold() == board.casefold():
        segments = segments[1:]

    if not segments:
        return ""

    return "/" + "/".join(segments)


def parse_posted_on(value) -> object:
    """
    Turn "Posted 3 Days Ago" into a timestamp.

    "Posted Today" and "Posted Yesterday" are common; "30+ Days Ago" is
    treated as exactly 30 days, which is well outside any window we support so
    the imprecision cannot change an answer.
    """

    text = str(value or "").strip().lower()

    if not text:
        return None

    now = now_utc()

    if "today" in text:
        return now

    if "yesterday" in text:
        return now - timedelta(days=1)

    match = _RELATIVE.search(text)

    if not match:
        return None

    amount = int(match.group(1))
    unit = match.group(2).lower()

    if unit.startswith("hour"):
        return now - timedelta(hours=amount)

    if unit.startswith("day"):
        return now - timedelta(days=amount)

    if unit.startswith("week"):
        return now - timedelta(weeks=amount)

    return now - timedelta(days=amount * 30)


def _page(endpoint: str, offset: int) -> dict:
    return fetch_json(
        endpoint,
        method="POST",
        json_body={
            "appliedFacets": {},
            "limit": PAGE_LIMIT,
            "offset": offset,
            "searchText": "",
        },
        headers={"Content-Type": "application/json"},
    )


def _newer_postings_ahead(endpoint: str, page: int, oldest_seen) -> bool:
    """
    Does a later page hold postings newer than the stale page just read?

    Within a block ages only increase, so a newer posting further on means a
    second block (the main list) starts between here and there.
    """

    if oldest_seen is None:
        return False

    for ahead in LOOKAHEAD_PAGES:
        try:
            payload = _page(endpoint, (page + ahead) * PAGE_LIMIT)
        except BoardUnavailable:
            return False
        postings = payload.get("jobPostings") if isinstance(payload, dict) else None
        if not isinstance(postings, list) or not postings:
            return False
        for job in postings:
            posted_at = parse_posted_on(job.get("postedOn")) if isinstance(job, dict) else None
            # A full day newer, so "3 Days Ago" computed a moment later
            # than the page before it cannot look like a new block.
            if posted_at is not None and posted_at - oldest_seen > timedelta(hours=12):
                return True

    return False


def fetch(company: dict) -> list[dict]:
    """
    Read a board newest-first, as far back as the scanner's widest window.

    Workday lists postings newest first, optionally after a "featured" block
    of older postings (also newest first). Paging stops after STALE_PAGES
    consecutive pages hold nothing inside MAX_LOOKBACK_HOURS, but only once a
    look-ahead has shown no newer block further on. That keeps a 5,000-job
    board to a few requests, which matters because Workday rate-limits.

    `total` is only trustworthy on the first page: many tenants report 0 on
    every later page, and it is capped at 2,000. It is never used to stop
    before a short or empty page says the board has ended.
    """

    parsed = parse_board_url(company["slug"])

    if parsed is None:
        raise BoardUnavailable("unparseable workday board url")

    host, tenant, board = parsed
    endpoint = f"https://{host}/wday/cxs/{tenant}/{board}/jobs"
    origin = f"https://{host}"

    records: list[dict] = []
    seen_job_ids: set[str] = set()
    stale_pages = 0
    grace_pages = 0
    looked_ahead = False

    for page in range(MAX_PAGES):
        try:
            payload = _page(endpoint, page * PAGE_LIMIT)
        except BoardUnavailable as error:
            # The first page decides whether the board is readable at all. A
            # later failure (rate limit, paging-depth refusal) must not throw
            # away the newest postings already read.
            if page == 0:
                raise
            logger.warning(
                "Workday %s stopped at page %d: %s", company.get("name"), page, error
            )
            break

        postings = (
            payload.get("jobPostings") if isinstance(payload, dict) else None
        )

        if not isinstance(postings, list) or not postings:
            break

        new_jobs = 0
        fresh = 0
        page_oldest = None

        for job in postings:
            if not isinstance(job, dict):
                continue

            path = str(job.get("externalPath") or "")
            job_id = (
                job.get("bulletFields")
                and job["bulletFields"][0]
                or path
                or job.get("title")
            )

            if not job_id:
                continue

            posted_at = parse_posted_on(job.get("postedOn"))

            # An unparseable date might be fresh, so it keeps paging alive.
            if posted_at is None or within_window(posted_at, MAX_LOOKBACK_HOURS):
                fresh += 1

            if posted_at is not None and (page_oldest is None or posted_at < page_oldest):
                page_oldest = posted_at

            job_key = str(job_id)

            if job_key in seen_job_ids:
                continue

            seen_job_ids.add(job_key)
            new_jobs += 1

            records.append(
                make_job(
                    ats="workday",
                    company=company["name"],
                    company_slug=company["slug"],
                    job_id=job_id,
                    title=str(job.get("title") or "").strip(),
                    url=posting_url(origin, board, path, tenant),
                    location=str(job.get("locationsText") or "").strip(),
                    team="",
                    posted_at=posted_at,
                    description="",
                )
            )

        # A few broken tenants ignore the requested offset and repeat page
        # one forever. Stop as soon as a full response adds nothing new.
        if new_jobs == 0 or len(postings) < PAGE_LIMIT:
            break

        if fresh:
            stale_pages = 0
            grace_pages = 0
        elif grace_pages:
            # Crossing the rest of a featured block towards the main list.
            grace_pages -= 1
            if grace_pages == 0:
                break
        else:
            stale_pages += 1

        if stale_pages >= STALE_PAGES:
            # Stale pages end the read only once the main list has been seen.
            # Large boards open with a "featured" block of older postings
            # (Walmart: about 170) before the newest-first main list begins,
            # so look ahead once before giving up.
            if looked_ahead or not _newer_postings_ahead(endpoint, page, page_oldest):
                break
            looked_ahead = True
            stale_pages = 0
            grace_pages = LOOKAHEAD_PAGES[-1] + 2

    return records


def _detail(job: dict) -> dict | None:
    parsed = parse_board_url(job.get("company_slug", ""))
    if parsed is None:
        return None
    host, tenant, board = parsed
    path = external_path(urlparse(str(job.get("url") or "")).path, board)
    if not path:
        return None
    try:
        payload = fetch_json(f"https://{host}/wday/cxs/{tenant}/{board}{path}")
    except BoardUnavailable:
        return None
    info = payload.get("jobPostingInfo") if isinstance(payload, dict) else None
    return info if isinstance(info, dict) else None


def hydrate(job: dict) -> dict | None:
    """
    Date a posting whose board omits `postedOn` from its list (Zoom).

    Most boards carry the date in the list, and those postings return
    untouched with no request. For the rest, the detail record has the date
    (`startDate`), and its description is kept so it is not fetched twice.
    """

    if job.get("posted_at"):
        return job

    info = _detail(job)
    if info is None:
        return None
    posted = info.get("startDate") or parse_posted_on(info.get("postedOn"))
    if not posted:
        return None
    dated = make_job(
        ats=job.get("ats", "workday"), company=job["company"], company_slug=job["company_slug"],
        job_id=job["job_id"], title=job["title"], url=job["url"], location=job.get("location", ""),
        team=job.get("team", ""), posted_at=posted, description=strip_html(info.get("jobDescription")),
        categories=job.get("categories", []),
    )
    return dated


def fetch_detail(job: dict) -> str:
    """Fetch one posting's description. Empty string on failure."""

    parsed = parse_board_url(job.get("company_slug", ""))

    if parsed is None:
        return ""

    host, tenant, board = parsed
    url = str(job.get("url") or "")
    path = external_path(urlparse(url).path, board)

    if not path:
        return ""

    try:
        payload = fetch_json(f"https://{host}/wday/cxs/{tenant}/{board}{path}")
    except BoardUnavailable:
        return ""

    info = payload.get("jobPostingInfo") if isinstance(payload, dict) else None

    if not isinstance(info, dict):
        return ""

    return strip_html(info.get("jobDescription"))
