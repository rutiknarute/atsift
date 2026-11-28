"""Fallback parser for first-party career pages publishing JobPosting JSON-LD."""
import json
import re
from html import unescape

from scanner.http import BoardUnavailable, fetch_text
from scanner.records import make_job
from scanner.text import strip_html


def fetch_jsonld_jobs(company: dict, ats: str) -> list[dict]:
    page = fetch_text(company.get("source_url") or company.get("slug") or "")
    records = []
    pattern = r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>'
    for raw in re.findall(pattern, page, re.I | re.S):
        try:
            payload = json.loads(unescape(raw).strip())
        except (TypeError, ValueError):
            continue
        for job in payload if isinstance(payload, list) else [payload]:
            if not isinstance(job, dict) or str(job.get("@type") or "").casefold() != "jobposting":
                continue
            ident = job.get("identifier")
            ident = ident.get("value") if isinstance(ident, dict) else ident
            url = str(job.get("url") or "").strip()
            job_id = str(ident or url).strip()
            if not job_id:
                continue
            records.append(make_job(ats=ats, company=company["name"], company_slug=company["slug"], job_id=job_id, title=str(job.get("title") or "").strip(), url=url, posted_at=job.get("datePosted"), description=strip_html(job.get("description"))))
    if not records:
        raise BoardUnavailable('Career page has no readable JobPosting listings; a dedicated listing adapter is required')
    return records
