"""Microsoft Careers adapter (Eightfold PCSX).

Microsoft's careers site (``apply.careers.microsoft.com``) runs on Eightfold's
PCSX platform. The old ``gcsservices.careers.microsoft.com`` search API no
longer resolves. The public search endpoint the site itself uses,
``/api/pcsx/search``, is explicitly allowed by the host's robots.txt and needs
no session or token:

- ``domain=microsoft.com`` selects the tenant.
- ``location=United States`` restricts to US postings, like the Apple board.
- ``sort_by=timestamp`` returns newest first, with ``postedTs`` in epoch
  seconds. Pages are a fixed 10 postings; ``start`` is the offset.

The list carries no description, so ``fetch_detail`` reads
``/api/pcsx/position_details`` only for postings that already survived the
title and time filters.

The host rate-limits aggressively (HTTP 429 after a few quick requests), so
every request goes through one process-wide throttle and waits out 429s
itself instead of using the shared session's fast retries.
"""

from __future__ import annotations

import threading
import time

import requests

from scanner.config import MAX_LOOKBACK_HOURS, REQUEST_CONNECT_TIMEOUT, REQUEST_TIMEOUT, USER_AGENT
from scanner.dates import within_window
from scanner.http import BoardUnavailable, ScanCancelled, _check_cancelled, _local
from scanner.records import make_job
from scanner.text import strip_html

BASE = "https://apply.careers.microsoft.com"
SEARCH_URL = f"{BASE}/api/pcsx/search"
DETAIL_URL = f"{BASE}/api/pcsx/position_details"
DOMAIN = "microsoft.com"
LOCATION = "United States"
PAGE_SIZE = 10  # Fixed by the API; larger page sizes are not honoured.
MAX_PAGES = 400  # ~4,000 US postings, well above the observed ~1,300.

MIN_INTERVAL = 6.0  # Seconds between any two requests to the host.
RATE_LIMIT_WAITS = (15.0, 30.0, 45.0)

_throttle_lock = threading.Lock()
_next_request_at = 0.0


def _wait(seconds: float) -> None:
    """Sleep, but wake immediately if the scan is cancelled."""
    if seconds <= 0:
        return
    event = getattr(_local, "cancel_event", None)
    if event is None:
        time.sleep(seconds)
    elif event.wait(seconds):
        raise ScanCancelled("scan cancelled")


def _reserve_slot() -> None:
    global _next_request_at
    with _throttle_lock:
        now = time.monotonic()
        start = max(now, _next_request_at)
        _next_request_at = start + MIN_INTERVAL
    _wait(start - now)


def _get(url: str, params: dict) -> dict:
    for attempt in range(len(RATE_LIMIT_WAITS) + 1):
        _check_cancelled()
        _reserve_slot()
        try:
            response = requests.get(
                url,
                params=params,
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                timeout=(REQUEST_CONNECT_TIMEOUT, REQUEST_TIMEOUT),
            )
        except requests.RequestException as error:
            raise BoardUnavailable(f"Microsoft request failed: {error}") from error
        _check_cancelled()

        if response.status_code == 429:
            if attempt < len(RATE_LIMIT_WAITS):
                _wait(RATE_LIMIT_WAITS[attempt])
                continue
            break
        if response.status_code >= 400:
            raise BoardUnavailable(
                f"Microsoft careers http {response.status_code}",
                status_code=response.status_code,
            )
        try:
            payload = response.json()
        except ValueError as error:
            raise BoardUnavailable("Microsoft careers response was not JSON") from error
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, dict):
            raise BoardUnavailable("Microsoft careers response shape changed")
        return data

    raise BoardUnavailable("Microsoft careers kept rate-limiting; try again later", status_code=429)


def _location(locations) -> str:
    """'United States, Washington, Redmond' -> 'Redmond, Washington, United States'."""
    formatted: list[str] = []
    for raw in locations if isinstance(locations, list) else []:
        parts = [p.strip() for p in str(raw or "").split(",") if p.strip()]
        parts = [p for p in parts if p.casefold() != "multiple locations"]
        text = ", ".join(reversed(parts))
        if text and text not in formatted:
            formatted.append(text)
    return "; ".join(formatted)


def _url(position: dict) -> str:
    public = str(position.get("publicUrl") or "").strip()
    if public:
        return public
    path = str(position.get("positionUrl") or f"/careers/job/{position.get('id')}")
    return f"{BASE}{path}" if path.startswith("/") else path


def fetch(company: dict) -> list[dict]:
    records: list[dict] = []
    seen: set[str] = set()

    for page in range(MAX_PAGES):
        data = _get(SEARCH_URL, {
            "domain": DOMAIN, "query": "", "location": LOCATION,
            "start": page * PAGE_SIZE, "sort_by": "timestamp",
        })
        positions = data.get("positions")
        if not isinstance(positions, list):
            raise BoardUnavailable("Microsoft careers returned an invalid position list")
        if not positions:
            break

        # Newest first: once a whole page is older than the 7-day ceiling,
        # later pages cannot contribute to any scan window.
        stamps = [p.get("postedTs") for p in positions if isinstance(p, dict)]
        if stamps and not any(within_window(s, MAX_LOOKBACK_HOURS) for s in stamps if s):
            break

        for position in positions:
            if not isinstance(position, dict) or position.get("id") is None:
                continue
            job_id = str(position["id"])
            if job_id in seen:
                continue
            seen.add(job_id)
            records.append(make_job(
                ats="microsoft",
                company=company["name"],
                company_slug=company["slug"],
                job_id=job_id,
                title=str(position.get("name") or "").strip(),
                url=_url(position),
                location=_location(position.get("locations")),
                team=str(position.get("department") or "").strip(),
                posted_at=position.get("postedTs"),
            ))

        count = data.get("count")
        if len(positions) < PAGE_SIZE or (isinstance(count, int) and (page + 1) * PAGE_SIZE >= count):
            break
    else:
        raise BoardUnavailable("Microsoft careers exceeded its pagination safety limit")

    return records


def fetch_detail(job: dict) -> str:
    """Full job description, fetched only for postings that passed the filters."""
    try:
        data = _get(DETAIL_URL, {"position_id": job.get("job_id"), "domain": DOMAIN, "hl": "en"})
    except BoardUnavailable:
        return str(job.get("description") or "")
    return strip_html(data.get("jobDescription")) or str(job.get("description") or "")
