"""Regression coverage for large catalogs, scan scheduling, and API failures."""
import csv
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from scanner import analysis, companies, http, scan, status, web
from scanner.ats import join
from scanner.dates import iso


@pytest.fixture(autouse=True)
def isolate_state(monkeypatch):
    previous = status.snapshot()
    monkeypatch.setattr(status, "_persist", lambda: None)
    status.cancel_event.clear()
    web._normalized_store.cache_clear()
    http._missing.clear()
    yield
    with status._lock:
        status._status.clear()
        status._status.update(previous)
    status.cancel_event.clear()
    http._missing.clear()
    web._normalized_store.cache_clear()


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", float("nan"), None, {}, []])
def test_nonfinite_scan_window_defaults(value):
    assert scan.clamp_lookback(value) == 24


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(web, "SCANNER_API_TOKEN", "")
    monkeypatch.setattr(status, "load_persisted", lambda: None)
    return web.create_app().test_client()


@pytest.mark.parametrize("payload", [[1], "wrong", {"dataset": "missing"}, {"dataset": "plus"}, {"categories": "software"}, {"categories": [{}]}, {"lookback_hours": "NaN"}, {"lookback_hours": 0}, {"lookback_hours": 169}, {"analysis_mode": "broken"}])
def test_bad_scan_request_never_starts(client, monkeypatch, payload):
    monkeypatch.setattr(web, "start_scan_thread", lambda **kwargs: pytest.fail("invalid request started a scan"))
    assert client.post("/api/scan", json=payload).status_code == 400


def test_fast_mode_reaches_backend(client, monkeypatch):
    calls = []
    monkeypatch.setattr(web, "start_scan_thread", lambda **kwargs: calls.append(kwargs) or True)
    assert client.post("/api/scan", json={"analysis_mode": "fast", "dataset": "expanded"}).status_code == 200
    assert calls[0]["analysis_mode"] == "fast"


def test_viewed_invalid_json_returns_400(client):
    assert client.post("/api/jobs/viewed", json=["uid"]).status_code == 400


def test_catalog_refresh_and_case_dedup(tmp_path, monkeypatch):
    path = tmp_path / "catalog.csv"
    path.write_text("name,ats,slug\nOne,greenhouse,One\nDuplicate,GREENHOUSE,one\n")
    monkeypatch.setitem(companies.COMPANY_DATASET_PATHS, "core", path)
    assert len(companies.load_companies("core")) == 1
    next_path = tmp_path / "replacement.csv"
    next_path.write_text("name,ats,slug\nTwo,ashby,Two\n")
    next_path.replace(path)
    assert companies.load_companies("core")[0]["name"] == "Two"


def test_brand_new_posting_sorts_first():
    jobs = [{"uid": str(age), "age_hours": age, "location": "Austin, TX"} for age in [5, 0, 2, None]]
    assert [job["age_hours"] for job in scan._confirmed(jobs)] == [0, 2, 5, None]


def test_non_us_jobs_do_not_fetch_details(monkeypatch):
    monkeypatch.setattr(scan, "fetch_company", lambda company: [{"ats": "join", "title": "Software Engineer", "location": "Berlin, Germany"}])
    monkeypatch.setattr(scan, "hydrate_job", lambda job: pytest.fail("fetched a non-US description"))
    assert scan._scan_company({}, 24, ["software"]) == []


def test_failed_analysis_retries_instead_of_becoming_success(monkeypatch):
    job = {"uid": "one", "description": "Python role in Austin, TX"}
    cache = {"one": {"fingerprint": analysis.analysis_fingerprint(job), "analysis": {"analysis_failed": True}}}
    monkeypatch.setattr(analysis, "USE_OLLAMA_ANALYSIS", True)
    monkeypatch.setattr(analysis, "analyze_job_with_ollama", lambda job: {"analysis_failed": False, "opt_eligible": "UNKNOWN"})
    assert analysis.get_job_analysis(job, cache)["analysis_failed"] is False
    assert analysis.normalize_analysis({"analysis_failed": True}, job)["analysis_failed"] is True


def board_html(slug="acme", items=None, pages=1):
    state = {"company": {"id": 123, "name": "Acme", "domain": slug, "isPublic": True}, "jobs": {"items": items or [], "pagination": {"pageCount": pages}}}
    return '<script id="__NEXT_DATA__" type="application/json">' + json.dumps({"props": {"pageProps": {"initialState": state}}}) + "</script>"


def test_join_checks_identity_even_on_empty_board(monkeypatch):
    monkeypatch.setattr(join, "fetch_text", lambda url: board_html("different-company"))
    with pytest.raises(http.BoardUnavailable, match="different company"):
        join.fetch({"name": "Acme", "slug": "acme"})


def test_join_pagination_and_authoritative_dates(monkeypatch):
    item = {"id": 1, "idParam": "101-engineer", "title": "Software Engineer", "createdAt": "2020-01-01", "city": {"cityName": "Austin", "countryName": "United States"}}
    monkeypatch.setattr(join, "fetch_text", lambda url: board_html(items=[item], pages=2))
    requests = []
    def page(url, *, params):
        requests.append(params)
        return {"items": [item, {**item, "id": 2, "idParam": "102-engineer"}]}
    monkeypatch.setattr(join, "fetch_json", page)
    jobs = join.fetch({"name": "Acme", "slug": "acme"})
    assert len(jobs) == 2 and all(job["posted_at"] is None for job in jobs)
    assert requests == [{"locale": "en-us", "page": 2, "pageSize": 5, "sort": "+title", "withAggregations": "false"}]
    assert jobs[0]["url"].endswith("/101-engineer")
    posted = iso()
    monkeypatch.setattr(join, "fetch_text", lambda url: '<script type="application/ld+json">' + json.dumps({"@type": "JobPosting", "datePosted": posted, "description": "Python required"}) + "</script>")
    assert join.hydrate(jobs[0])["posted_at"] == posted


def test_join_does_not_invent_dates(monkeypatch):
    monkeypatch.setattr(join, "fetch_text", lambda url: '<script type="application/ld+json">{"@type":"JobPosting"}</script>')
    assert join.hydrate({"url": "https://join.com/companies/acme/jobs/101-role"}) is None


def test_join_accepts_published_date_variants(monkeypatch):
    monkeypatch.setattr(
        join,
        "fetch_text",
        lambda url: '<script type="application/ld+json">'
        + json.dumps({
            "@type": "JobPosting",
            "datePublished": iso(),
            "description": "Python required",
        })
        + "</script>",
    )
    job = join.hydrate({
        "url": "https://join.com/companies/acme/jobs/101-role",
        "company": "Acme",
        "company_slug": "acme",
        "job_id": "101",
        "title": "Software Engineer",
        "location": "Austin, TX",
    })
    assert job and job["posted_at"]


def test_cancelled_retry_stops_immediately():
    event = threading.Event()
    event.set()
    with http.cancellation_scope(event), pytest.raises(http.ScanCancelled):
        http.fetch_json("https://example.com/board")
    assert getattr(http._local, "cancel_event", None) is None


def test_missing_endpoint_cooldown_does_not_cache_live_responses(monkeypatch):
    calls = []
    class Response:
        status_code = 404
    class Session:
        def request(self, *args, **kwargs):
            calls.append(args)
            return Response()
    monkeypatch.setattr(http, "get_session", lambda: Session())
    for _ in range(2):
        with pytest.raises(http.BoardUnavailable):
            http.fetch_json("https://example.com/gone")
    assert len(calls) == 1


def setup_scan(monkeypatch, count=100):
    monkeypatch.setattr(scan, "load_companies", lambda dataset: [{"index": n} for n in range(count)])
    monkeypatch.setattr(scan, "load_analysis_cache", lambda: {})
    monkeypatch.setattr(scan, "save_analysis_cache", lambda cache: None)
    monkeypatch.setattr(scan, "save_jobs", lambda jobs, **kwargs: None)
    monkeypatch.setattr(scan, "_prepare_company", lambda company, *args: [{"uid": str(company["index"]), "location": "Austin, TX", "age_hours": 0, "description": "Python"}])


def test_fast_scan_skips_model_and_keeps_confirmed_matches(monkeypatch):
    setup_scan(monkeypatch)
    monkeypatch.setattr(scan, "get_job_analysis", lambda *args: pytest.fail("fast mode used AI"))
    assert scan.run_scan(analysis_mode="fast")["count"] == 100
    assert status.snapshot()["analysis_mode"] == "fast"


def test_scheduler_only_submits_bounded_work_on_cancel(monkeypatch):
    setup_scan(monkeypatch, count=20_000)
    submitted = []
    class CountingPool(ThreadPoolExecutor):
        def submit(self, fn, *args, **kwargs):
            submitted.append(args)
            return super().submit(fn, *args, **kwargs)
    def prepare(company, *args):
        status.request_cancel()
        return []
    monkeypatch.setattr(scan, "MAX_WORKERS", 4)
    monkeypatch.setattr(scan, "ThreadPoolExecutor", CountingPool)
    monkeypatch.setattr(scan, "_prepare_company", prepare)
    assert scan.run_scan(analysis_mode="fast")["cancelled"]
    assert len(submitted) <= 8


def test_screening_write_failure_is_reported_not_deadlocked(monkeypatch):
    setup_scan(monkeypatch, count=500)
    def fail(*args, **kwargs):
        raise OSError("disk full")
    monkeypatch.setattr(scan, "save_jobs", fail)
    with pytest.raises(RuntimeError):
        scan.run_scan(analysis_mode="fast")
    assert status.snapshot()["state"] == "error"


def test_status_updates_are_throttled_but_completion_persists(monkeypatch):
    writes = []
    monkeypatch.setattr(status, "_persist", lambda: writes.append(status.snapshot if False else "write"))
    monkeypatch.setattr(status, "_last_persisted", status.time.monotonic())
    for n in range(2000):
        status.update(matches=n)
    assert writes == []
    status.finish(message="Done")
    assert len(writes) == 1


def test_jobs_normalization_cached_and_viewed_not_shared(client, monkeypatch, tmp_path):
    path = tmp_path / "jobs.json"
    path.write_text("{}")
    monkeypatch.setattr(web, "JOBS_STORE_PATH", path)
    monkeypatch.setattr(web, "prepare_job_logos", lambda jobs: jobs)
    monkeypatch.setattr(web, "load_jobs", lambda: {"jobs": [{"uid": "one", "posted_at": iso(), "location": "Austin, TX"}], "lookback_hours": 24})
    calls = []
    monkeypatch.setattr(web, "normalize_job_analysis", lambda job: calls.append(job["uid"]) or job)
    monkeypatch.setattr(web, "load_viewed", lambda: {"one"})
    assert client.get("/api/jobs").json["jobs"][0]["viewed"]
    monkeypatch.setattr(web, "load_viewed", lambda: set())
    assert not client.get("/api/jobs").json["jobs"][0]["viewed"]
    assert calls == ["one"]


def test_missing_cooldown_is_scoped_to_request_parameters(monkeypatch):
    calls = []
    class Response:
        def __init__(self, code):
            self.status_code = code
        def json(self):
            return {"jobs": []}
    class Session:
        def request(self, method, url, **kwargs):
            calls.append((method, kwargs.get("params")))
            return Response(200 if method == "POST" or kwargs.get("params") else 404)
    monkeypatch.setattr(http, "get_session", lambda: Session())
    with pytest.raises(http.BoardUnavailable):
        http.fetch_json("https://example.com/board")
    assert http.fetch_json("https://example.com/board", params={"company": "live"}) == {"jobs": []}
    assert http.fetch_json("https://example.com/board", method="POST", json_body={"company": "live"}) == {"jobs": []}
    assert len(calls) == 3


def test_importer_does_not_evict_on_transient_failure(monkeypatch):
    from scripts import import_companies
    def fail(row):
        raise http.BoardUnavailable("http 429", status_code=429)
    monkeypatch.setattr(import_companies, "fetch_company", fail)
    assert import_companies.board_resolves({}) is None
    def gone(row):
        raise http.BoardUnavailable("gone", status_code=404)
    monkeypatch.setattr(import_companies, "fetch_company", gone)
    assert import_companies.board_resolves({}) is False


def test_background_startup_failure_is_visible(monkeypatch):
    def fail(dataset):
        raise OSError("catalog unavailable")
    monkeypatch.setattr(scan, "load_companies", fail)
    assert scan.start_scan_thread()
    scan._scan_thread.join(timeout=2)
    assert status.snapshot()["state"] == "error"
    assert "catalog unavailable" in status.snapshot()["error"]


def test_stop_during_startup_is_not_cleared(monkeypatch):
    setup_scan(monkeypatch, count=0)
    entered, release = threading.Event(), threading.Event()
    def load(dataset):
        entered.set()
        assert release.wait(2)
        return []
    monkeypatch.setattr(scan, "load_companies", load)
    assert scan.start_scan_thread()
    assert entered.wait(2)
    status.request_cancel()
    release.set()
    scan._scan_thread.join(timeout=2)
    assert not scan._scan_thread.is_alive()
    assert "stopped" in status.snapshot()["message"].lower()


def test_expanded_catalog_has_only_listing_backed_companies():
    from scripts.expand_company_catalog import existing_keys, name_key
    rows = companies.load_companies("expanded")
    boards, names = existing_keys()
    # Empty JOIN tenants are deliberately excluded; a smaller catalog with
    # positive listing evidence is more useful than a larger dead catalog.
    assert len(rows) >= 10_000
    assert len({name_key(row["name"]) for row in rows}) == len(rows)
    assert not {(row["ats"], row["slug"].casefold()) for row in rows} & boards
    assert not {name_key(row["name"]) for row in rows} & names
    raw = list(csv.DictReader(companies.COMPANY_DATASET_PATHS["expanded"].open()))
    assert all(row["verification_status"] == "live-verified" and row["verified_at"] for row in raw)


def test_ibm_only_selector_and_api_dispatch(client, monkeypatch):
    meta = client.get('/api/meta').get_json()
    # IBM is scanned through Top; its own catalog is hidden from the picker
    # but the scan API still accepts it.
    assert 'ibm' not in {d['id'] for d in meta['datasets']}
    unique = {(c['ats'], c['slug'].casefold()) for d in meta['datasets'] for c in companies.load_companies(d['id'])}
    assert meta['catalog_total'] == len(unique)
    calls = []
    monkeypatch.setattr(web, 'start_scan_thread', lambda **kw: calls.append(kw) or True)
    response = client.post('/api/scan', json={'dataset': 'ibm', 'analysis_mode': 'fast', 'lookback_hours': 96})
    assert response.status_code == 200
    assert calls[0]['dataset'] == 'ibm'


def test_ibm_incomplete_board_marks_scan_failed(monkeypatch):
    dataset = "ibm"
    def unavailable(company):
        raise http.BoardUnavailable('partial index')
    monkeypatch.setattr(scan, 'fetch_company', unavailable)
    monkeypatch.setattr(scan, 'load_analysis_cache', lambda: {})
    monkeypatch.setattr(scan, 'save_jobs', lambda *a, **kw: pytest.fail('published incomplete IBM board'))
    with pytest.raises(RuntimeError, match='complete board could not be verified'):
        scan.run_scan(dataset=dataset, analysis_mode='fast')
    assert status.snapshot()['error']


def test_authoritative_foreign_country_prevents_state_code_false_match(monkeypatch):
    monkeypatch.setattr(scan, 'fetch_company', lambda c: [{
        'title': 'Software Engineer', 'location': 'Markham, CA',
        'location_verdict': 'NON_US', 'posted_at': iso(),
    }])
    assert scan._prepare_company({}, 96, ['software']) == []


def test_stopping_ibm_scan_is_cancellation_not_a_failed_coverage_check(monkeypatch):
    def cancelled(company):
        status.request_cancel()
        raise http.ScanCancelled('stopped')
    monkeypatch.setattr(scan, 'fetch_company', cancelled)
    monkeypatch.setattr(scan, 'load_analysis_cache', lambda: {})
    monkeypatch.setattr(scan, 'save_analysis_cache', lambda *a, **kw: None)
    monkeypatch.setattr(scan, 'save_jobs', lambda *a, **kw: None)
    result = scan.run_scan(dataset='ibm', analysis_mode='fast')
    assert result['cancelled'] is True
    assert status.snapshot()['error'] is None
