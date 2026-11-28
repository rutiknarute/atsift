"""Public JazzHR hosted career pages, with detail dates from JobPosting schema."""
import json
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup

from scanner.http import BoardUnavailable, fetch_text
from scanner.records import make_job
from scanner.text import strip_html


def fetch(company):
    base = company['slug'].rstrip('/')
    soup = BeautifulSoup(fetch_text(base + '/apply'), 'html.parser')
    records, seen = [], set()
    for link in soup.select('a[href*="/apply/"]'):
        url = urljoin(base, link.get('href', ''))
        parts = urlparse(url).path.strip('/').split('/')
        if len(parts) < 3 or parts[0] != 'apply' or not link.get_text(strip=True):
            continue
        ident = parts[1]
        if ident in seen:
            continue
        seen.add(ident)
        records.append(make_job(ats='jazzhr', company=company['name'], company_slug=base,
                                job_id=ident, title=link.get_text(' ', strip=True), url=url))
    if not records:
        raise BoardUnavailable('JazzHR page has no readable job links')
    return records


def hydrate(job):
    soup = BeautifulSoup(fetch_text(job['url']), 'html.parser')
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            value = json.loads(script.string or script.get_text())
        except ValueError:
            continue
        for posting in value if isinstance(value, list) else [value]:
            if not isinstance(posting, dict) or posting.get('@type') != 'JobPosting':
                continue
            places = posting.get('jobLocation') or []
            places = places if isinstance(places, list) else [places]
            locations = []
            for place in places:
                address = place.get('address') or {}
                locations.append(', '.join(str(address[k]) for k in ('addressLocality', 'addressRegion', 'addressCountry') if address.get(k)))
            return {**job, 'description': strip_html(posting.get('description')),
                    'location': ' · '.join(locations),
                    **{k: v for k, v in make_job(ats=job['ats'], company=job['company'], company_slug=job['company_slug'], job_id=job['job_id'], title=job['title'], url=job['url'], posted_at=posting.get('datePosted')).items() if k in ('posted_at', 'age_hours')}}
    raise BoardUnavailable('JazzHR detail has no JobPosting metadata')
