import json

import pytest

from scanner.ats import jazzhr, phenom
from scanner.companies import dataset_summary, load_companies
from scanner.config import COMPANY_DATASETS
from scanner.http import BoardUnavailable
from scripts.clean_active_catalogs import board_key, name_key


def test_active_catalogs_have_one_company_and_one_board():
    names, boards = set(), set()
    for dataset in dataset_summary():
        # A region catalog (Silicon Valley) is a filtered view over boards
        # that live in the catalogs above, so it repeats them on purpose.
        if COMPANY_DATASETS[dataset['id']].get('overlay'):
            continue
        for row in load_companies(dataset['id']):
            name, board = name_key(row['name']), board_key(row)
            assert name not in names, row
            assert board not in boards, row
            names.add(name)
            boards.add(board)


def page(jobs, total):
    return 'phApp.ddo = ' + json.dumps({'eagerLoadRefineSearch': {'totalHits': total, 'data': {'jobs': jobs}}}) + ';'


def test_phenom_reads_all_pages_and_preserves_posting_date(monkeypatch):
    first = {'jobId': '1', 'title': 'Engineer', 'postedDate': '2026-01-01T12:00:00Z', 'dateCreated': '2026-11-01', 'cityStateCountry': 'Austin, TX, United States'}
    calls = []
    def fetch(url, *, params):
        calls.append(params['from'])
        return page([first if params['from'] == 0 else {**first, 'jobId': '2'}], 2)
    monkeypatch.setattr(phenom, 'fetch_text', fetch)
    jobs = phenom.fetch({'name': 'Example', 'slug': 'https://example.com/us/en/search-results'})
    assert calls == [0, 1]
    assert len(jobs) == 2
    assert jobs[0]['posted_at'] == '2026-01-01T12:00:00+00:00'
    assert jobs[0]['url'].startswith('https://example.com/us/en/job/')


def test_phenom_repeated_page_is_failure_not_truncated_success(monkeypatch):
    monkeypatch.setattr(phenom, 'fetch_text', lambda *a, **k: page([{'jobId': '1', 'title': 'Engineer'}], 10))
    with pytest.raises(BoardUnavailable, match='repeated'):
        phenom.fetch({'name': 'Example', 'slug': 'https://example.com/us/en/search-results'})


def test_jazzhr_listing_and_detail_supply_jd_date_and_location(monkeypatch):
    posting = {'@type': 'JobPosting', 'datePosted': '2026-01-01', 'description': '<p>Three years of experience.</p>', 'jobLocation': {'address': {'addressLocality': 'Irvine', 'addressRegion': 'CA', 'addressCountry': 'US'}}}
    monkeypatch.setattr(jazzhr, 'fetch_text', lambda url: '<a href="/apply/abc123/Engineer">Engineer</a>' if url.endswith('/apply') else '<script type="application/ld+json">' + json.dumps(posting) + '</script>')
    jobs = jazzhr.fetch({'name': 'Example', 'slug': 'https://example.applytojob.com'})
    job = jazzhr.hydrate(jobs[0])
    assert len(jobs) == 1
    assert job['description'] == 'Three years of experience.'
    assert job['posted_at'].startswith('2026-01-01')
    assert job['location'] == 'Irvine, CA, US'
