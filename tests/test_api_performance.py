"""Conditional polling must skip expensive work and invalidate on real changes."""
import json

import pytest

from scanner import web
from scanner.dates import iso


@pytest.fixture
def client(tmp_path, monkeypatch):
    jobs = tmp_path / 'jobs.json'
    viewed = tmp_path / 'viewed.json'
    logos = tmp_path / 'logos.json'
    jobs.write_text(json.dumps({'jobs': [{'uid': 'example', 'title': 'Engineer', 'location': 'Austin, TX', 'location_verdict': 'US', 'description': '2 years of experience', 'posted_at': iso()}]}))
    viewed.write_text('[]')
    logos.write_text('{}')
    monkeypatch.setattr(web, 'JOBS_STORE_PATH', jobs)
    monkeypatch.setattr(web, 'VIEWED_JOBS_PATH', viewed)
    monkeypatch.setattr(web, 'BRANDFETCH_LOGO_CACHE_PATH', logos)
    monkeypatch.setattr(web, 'load_jobs', lambda: json.loads(jobs.read_text()))
    monkeypatch.setattr(web, 'load_viewed', lambda: set(json.loads(viewed.read_text())))
    monkeypatch.setattr(web, 'SCANNER_API_TOKEN', '')
    monkeypatch.setattr(web.status, 'load_persisted', lambda: None)
    monkeypatch.setattr(web, 'prepare_job_logos', lambda jobs: jobs)
    monkeypatch.setattr(web.time, 'time', lambda: 1_800_000_000)
    normalize_cache = web._normalized_store
    normalize_cache.cache_clear()
    yield web.create_app().test_client(), jobs, viewed
    normalize_cache.cache_clear()


def test_unchanged_poll_skips_normalization_and_serialization(client, monkeypatch):
    api, _, _ = client
    first = api.get('/api/jobs')
    assert first.status_code == 200
    monkeypatch.setattr(web, '_normalized_store', lambda signature: pytest.fail('unchanged poll loaded results'))
    unchanged = api.get('/api/jobs', headers={'If-None-Match': first.headers['ETag']})
    assert unchanged.status_code == 304
    assert unchanged.data == b''


def test_apply_store_and_filter_changes_invalidate_etag(client):
    api, jobs, viewed = client
    original = api.get('/api/jobs').headers['ETag']
    viewed.write_text('["example"]')
    applied = api.get('/api/jobs', headers={'If-None-Match': original})
    assert applied.status_code == 200
    assert applied.json['jobs'][0]['viewed'] is True
    etag = applied.headers['ETag']
    assert api.get('/api/jobs?category=software', headers={'If-None-Match': etag}).status_code == 200
    jobs.write_text('{"jobs": []}')
    refreshed = api.get('/api/jobs', headers={'If-None-Match': etag})
    assert refreshed.status_code == 200
    assert refreshed.json['jobs'] == []
