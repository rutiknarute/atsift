"""Public Eightfold/PCSX career-site search adapter."""
from __future__ import annotations

from urllib.parse import urlparse

from scanner.config import MAX_LOOKBACK_HOURS
from scanner.dates import within_window
from scanner.http import BoardUnavailable, fetch_json
from scanner.text import strip_html
from scanner.records import make_job

PAGE_SIZE = 10
MAX_PAGES = 400
# Career-site hosts whose Eightfold tenant domain is not their own
# registrable domain.
_DOMAINS = {"explore.jobs.netflix.net": "netflix.com"}


def _domain(base: str) -> str:
    """
    The tenant domain Eightfold expects in `domain=`.

    It is the company's own domain, not the career-site host:
    careers.qualcomm.com -> qualcomm.com, jobs.nvidia.com -> nvidia.com.
    Passing the full host returns 404 for every request.
    """

    host = (urlparse(base).hostname or "").lower()

    if host in _DOMAINS:
        return _DOMAINS[host]

    # Tenants without a custom career domain: starbucks.eightfold.ai.
    if host.endswith(".eightfold.ai"):
        return host.split(".")[0] + ".com"

    return ".".join(host.split(".")[-2:])


def _positions(payload) -> tuple[list | None, dict]:
    """(positions, envelope) from either API shape."""
    if not isinstance(payload, dict):
        return None, {}
    data = payload.get("data")
    if isinstance(data, dict) and isinstance(data.get("positions"), list):
        return data["positions"], data
    positions = payload.get("positions")
    return (positions if isinstance(positions, list) else None), payload


def _search(base: str, domain: str, start: int, legacy: bool):
    if legacy:
        # Tenants without PCSX ("PCSX is not enabled for this user") still
        # serve the older list API; `sort_by=new` makes it newest-first.
        return fetch_json(f"{base}/api/apply/v2/jobs", params={
            "domain": domain, "start": start, "num": PAGE_SIZE, "sort_by": "new"})
    return fetch_json(f"{base}/api/pcsx/search", params={
        "domain": domain, "query": "", "location": "", "start": start, "sort_by": "timestamp"})


def _posted(position: dict):
    # PCSX: postedTs. Legacy: t_create. Both are epoch seconds.
    return (position.get("postedTs") or position.get("t_create")
            or position.get("creationTs") or position.get("postedDate"))


def fetch(company: dict) -> list[dict]:
    base = str(company.get("slug") or "").strip().rstrip("/")
    if not base.startswith("http"):
        raise BoardUnavailable("unparseable Eightfold career-site URL")
    domain = _domain(base)
    records, seen = [], set()

    # Decide once, on the first page, which API this tenant serves.
    legacy = False
    try:
        positions, data = _positions(_search(base, domain, 0, legacy))
    except BoardUnavailable:
        positions = None
    if positions is None:
        legacy = True
        positions, data = _positions(_search(base, domain, 0, legacy))
        if positions is None:
            raise BoardUnavailable("Eightfold search returned no position list")

    for page in range(MAX_PAGES):
        if page:
            positions, data = _positions(_search(base, domain, page * PAGE_SIZE, legacy))
        if not positions:
            break
        # Newest first: stop once a whole page is dated outside the widest
        # window. A page with no dates at all proves nothing, so keep going.
        stamps = [_posted(p) for p in positions if isinstance(p, dict) and _posted(p)]
        if stamps and not any(within_window(v, MAX_LOOKBACK_HOURS) for v in stamps):
            break
        for position in positions:
            if not isinstance(position, dict) or position.get("id") is None:
                continue
            job_id = str(position["id"])
            if job_id in seen:
                continue
            seen.add(job_id)
            public = str(position.get("publicUrl") or position.get("canonicalPositionUrl") or position.get("positionUrl") or "").strip()
            if public.startswith("/"):
                public = f"{base}{public}"
            locations = position.get("locations")
            location = "; ".join(str(x).strip() for x in locations if str(x).strip()) if isinstance(locations, list) else str(position.get("location") or "").strip()
            records.append(make_job(ats="eightfold", company=company["name"], company_slug=company["slug"], job_id=job_id, title=str(position.get("name") or position.get("title") or "").strip(), url=public, location=location, team=str(position.get("department") or "").strip(), posted_at=_posted(position), description=strip_html(str(position.get("jobDescription") or position.get("job_description") or position.get("description") or ""))))
        count = data.get("count") if isinstance(data, dict) else None
        if len(positions) < PAGE_SIZE or isinstance(count, int) and (page + 1) * PAGE_SIZE >= count:
            break
    return records


def fetch_detail(job: dict) -> str:
    base = str(job.get("company_slug") or "").rstrip("/")
    if not base.startswith("http"):
        return ""
    domain = _domain(base)
    try:
        payload = fetch_json(
            f"{base}/api/pcsx/position_details",
            params={"domain": domain, "position_id": job.get("job_id")},
        )
    except BoardUnavailable:
        return str(job.get("description") or "")
    data = payload.get("data") if isinstance(payload, dict) else None
    return strip_html(str((data or {}).get("jobDescription") or "")) if isinstance(data, dict) else str(job.get("description") or "")
