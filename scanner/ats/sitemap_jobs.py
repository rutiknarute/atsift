"""Official job sitemaps; publication dates come only from detail schema.

Sitemap lastmod is deliberately ignored because edits change that value.
"""
import json
import re
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlparse, unquote

from bs4 import BeautifulSoup
from scanner.http import BoardUnavailable, fetch_text
from scanner.records import make_job
from scanner.text import strip_html


# Job-detail URL shapes, each yielding (job id, title slug).
#   Radancy/TalentBrew: /job/<city>/<title>/<site>/<id>
#   SAP, ADP:           /en/jobs/<id>/<title>/   (English pages only, so the
#                       same posting in other languages is not listed twice)
_JOB_PATHS = (
    (re.compile(r'/job/[^/]+/([^/]+)/\d+/(\d+)$'), 2, 1),
    (re.compile(r'/en/jobs/(\d+)/([^/]+)/?$'), 1, 2),
)


def _job_path(path):
    for pattern, ident_group, title_group in _JOB_PATHS:
        match = pattern.match(path)
        if match:
            return match.group(ident_group), match.group(title_group)
    return None


def fetch(company):
    # The slug is the career-site origin, or the job sitemap itself when the
    # site's root sitemap index mixes languages (SAP).
    slug = company['slug'].rstrip('/')
    start = slug if slug.endswith('.xml') else slug + '/sitemap.xml'
    base = '{0.scheme}://{0.netloc}'.format(urlparse(start))
    pending, visited, jobs, seen = [start], set(), [], set()
    while pending:
        url = pending.pop()
        if url in visited:
            continue
        visited.add(url)
        if len(visited) > 200:
            raise BoardUnavailable('Job sitemap exceeded its safety limit')
        text = fetch_text(url).lstrip('\ufeffï»¿')
        try:
            root = ET.fromstring(text.encode('utf-8'))
        except ET.ParseError as error:
            raise BoardUnavailable('Invalid job sitemap XML') from error
        for loc in root.iter():
            if not loc.tag.endswith('}loc') or not loc.text:
                continue
            target = loc.text.strip()
            if urlparse(target).hostname != urlparse(base).hostname:
                continue
            if root.tag.endswith('sitemapindex'):
                pending.append(target)
                continue
            found = _job_path(urlparse(target).path)
            if not found or found[0] in seen:
                continue
            ident, title = found
            seen.add(ident)
            jobs.append(make_job(ats='sitemap_jobs', company=company['name'], company_slug=company['slug'],
                                 job_id=ident, title=unquote(title).replace('-', ' '), url=target))
    if not jobs:
        raise BoardUnavailable('Official sitemap contains no supported job URLs')
    return jobs


def hydrate(job):
    soup = BeautifulSoup(fetch_text(job['url']), 'html.parser')
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            value = json.loads(script.get_text())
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
            return make_job(ats='sitemap_jobs', company=job['company'], company_slug=job['company_slug'], job_id=job['job_id'],
                            title=posting.get('title') or job['title'], url=job['url'], location=' · '.join(locations),
                            posted_at=posting.get('datePosted'), description=strip_html(posting.get('description')),
                            salary_context=json.dumps(posting.get('baseSalary') or {}))
    raise BoardUnavailable('Job detail contains no JobPosting schema')
