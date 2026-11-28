"""Read the public server-rendered Phenom career search and detail data."""
import json
import re
from urllib.parse import urljoin

from scanner.http import BoardUnavailable, fetch_text
from scanner.records import make_job
from scanner.text import strip_html


def _state(page):
    match = re.search(r"phApp\.ddo\s*=\s*", page)
    if not match:
        raise BoardUnavailable("Phenom page is missing its public job data")
    try:
        return json.JSONDecoder().raw_decode(page[match.end():])[0]
    except ValueError as error:
        raise BoardUnavailable("Invalid Phenom job data") from error


def fetch(company):
    base = company['slug'].rstrip('/')
    records, seen = [], set()
    offset = 0
    for _ in range(1000):
        state = _state(fetch_text(base, params={'from': offset, 's': 1, 'size': 10}))
        result = state.get('eagerLoadRefineSearch') or state.get('refineSearch') or {}
        if not result:
            state = _state(fetch_text(base, params={'from': offset, 's': 1, 'size': 10, 'sortBy': 'Most recent'}))
            result = state.get('eagerLoadRefineSearch') or state.get('refineSearch') or {}
        jobs = (result.get('data') or {}).get('jobs')
        total = result.get('totalHits')
        if not isinstance(jobs, list):
            raise BoardUnavailable('Phenom search returned no listing payload')
        if not jobs:
            if isinstance(total, int) and offset < total:
                raise BoardUnavailable('Phenom pagination ended before its advertised total')
            return records
        added = 0
        for job in jobs:
            ident = str(job.get('jobSeqNo') or job.get('jobId') or '')
            if not ident or ident in seen:
                continue
            seen.add(ident)
            added += 1
            url = job.get('jobUrl') or urljoin(base, f"job/{ident}/" + re.sub(r'[^a-zA-Z0-9]+', '-', job.get('title', '')).strip('-'))
            records.append(make_job(
                ats='phenom', company=company['name'], company_slug=company['slug'],
                job_id=ident, title=job.get('title', ''), url=url,
                location=job.get('cityStateCountry') or job.get('location', ''),
                team=job.get('department') or job.get('category', ''),
                posted_at=job.get('postedDate'),
                description=strip_html(job.get('description') or ''),
                salary_context=str(job.get('salary') or job.get('jobPostingSalaryRange') or ''),
            ))
        offset += len(jobs)
        if isinstance(total, int) and offset >= total:
            return records
        if not added:
            raise BoardUnavailable('Phenom repeated a page; refusing incomplete results')
    raise BoardUnavailable('Phenom exceeded pagination safety limit')


def fetch_detail(job):
    state = _state(fetch_text(job['url']))
    detail = ((state.get('jobDetail') or {}).get('data') or {}).get('job') or {}
    return strip_html(detail.get('description') or detail.get('jobDescription') or '')
