"""Google, Meta, sitemap-based sites, Eightfold legacy and SuccessFactors unified search."""
import json
import time

import pytest

from scanner.ats import bmw, deel, eightfold, google, meta, sitemap_jobs, successfactors
from scanner.http import BoardUnavailable

NOW = int(time.time())


def google_page(rows, total):
    return "<script>AF_initDataCallback({key: 'ds:1', hash: '1', data:" + json.dumps([rows, None, total, 20]) + ", sideChannel: {}});</script>"


def google_row(i, age_hours=1):
    row = [None] * 21
    row[0], row[1], row[7] = str(1000 + i), f"Software Engineer {i}", "Google"
    row[9] = [["New York, NY, USA", ["New York, NY, USA"], "New York", None, "NY", "US"]]
    row[10], row[3], row[4] = [None, "<p>About the job</p>"], [None, "<ul><li>Build</li></ul>"], [None, "<p>BS degree</p>"]
    row[12] = [NOW - age_hours * 3600, 0]
    return row


def test_google_reads_embedded_pages_and_stops_outside_window(monkeypatch):
    pages = {1: [google_row(i) for i in range(20)], 2: [google_row(i, 400) for i in range(20, 40)],
             3: [google_row(i, 400) for i in range(40, 60)], 4: [google_row(i) for i in range(60, 80)]}
    calls = []
    monkeypatch.setattr(google, "fetch_text", lambda url, params, headers: calls.append(params) or google_page(pages[params["page"]], 500))
    jobs = google.fetch({"name": "Google", "slug": "google"})
    assert [c["page"] for c in calls] == [1, 2, 3] and len(jobs) == 60
    assert all(c["location"] == "United States" and "company" not in c for c in calls)
    job = jobs[0]
    assert job["uid"] == "google:google:1000" and job["location"] == "New York, NY, USA"
    assert job["url"].endswith("/jobs/results/1000") and job["posted_at"]
    assert "About the job" in job["description"] and "BS degree" in job["description"]


def test_google_deepmind_uses_company_filter_and_unknown_slug_fails(monkeypatch):
    calls = []
    monkeypatch.setattr(google, "fetch_text", lambda url, params, headers: calls.append(params) or google_page([google_row(1)], 1))
    assert len(google.fetch({"name": "Google DeepMind", "slug": "deepmind"})) == 1
    assert calls[0]["company"] == "DeepMind"
    with pytest.raises(BoardUnavailable):
        google.fetch({"name": "X", "slug": "other"})


def test_google_changed_page_is_an_error_not_an_empty_board(monkeypatch):
    monkeypatch.setattr(google, "fetch_text", lambda *a, **k: "<html>no data</html>")
    with pytest.raises(BoardUnavailable, match="no longer embeds"):
        google.fetch({"name": "Google", "slug": "google"})


def sitemap(*urls):
    return '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(f"<url><loc>{u}</loc></url>" for u in urls) + "</urlset>"


def test_sitemap_reads_sap_adp_and_radancy_job_urls(monkeypatch):
    fetched = []
    docs = {
        "https://jobs.sap.com/en/jobs/sitemap.xml": sitemap("https://jobs.sap.com/en/jobs/744/senior-developer/", "https://jobs.sap.com/en/about/"),
        "https://jobs.adp.com/sitemap.xml": sitemap("https://jobs.adp.com/en/jobs/277/sales-rep/", "https://jobs.adp.com/es-es/jobs/277/sales-rep/"),
        "https://jobs.example.org/sitemap.xml": sitemap("https://jobs.example.org/job/austin/staff-nurse/641/8800"),
    }
    monkeypatch.setattr(sitemap_jobs, "fetch_text", lambda url: fetched.append(url) or docs[url])
    sap = sitemap_jobs.fetch({"name": "SAP", "slug": "https://jobs.sap.com/en/jobs/sitemap.xml"})
    adp = sitemap_jobs.fetch({"name": "ADP", "slug": "https://jobs.adp.com"})
    rad = sitemap_jobs.fetch({"name": "Example", "slug": "https://jobs.example.org"})
    assert [(j["job_id"], j["title"]) for j in sap] == [("744", "senior developer")]
    assert [(j["job_id"], j["url"]) for j in adp] == [("277", "https://jobs.adp.com/en/jobs/277/sales-rep/")]
    assert [(j["job_id"], j["title"]) for j in rad] == [("8800", "staff nurse")]
    assert sap[0]["company_slug"] == "https://jobs.sap.com/en/jobs/sitemap.xml"


def test_eightfold_domain_and_legacy_api(monkeypatch):
    assert eightfold._domain("https://careers.qualcomm.com") == "qualcomm.com"
    assert eightfold._domain("https://starbucks.eightfold.ai") == "starbucks.com"
    assert eightfold._domain("https://explore.jobs.netflix.net") == "netflix.com"
    calls = []

    def fetch(url, params):
        calls.append(url.rsplit("/api/", 1)[1])
        if "pcsx" in url:
            raise BoardUnavailable("http 403", status_code=403)
        return {"count": 1, "positions": [{"id": 7, "name": "Engineer", "t_create": NOW - 3600,
                                           "location": "Los Gatos,California", "job_description": "<p>Build</p>",
                                           "canonicalPositionUrl": "https://explore.jobs.netflix.net/careers/job/7"}]}
    monkeypatch.setattr(eightfold, "fetch_json", fetch)
    jobs = eightfold.fetch({"name": "Netflix", "slug": "https://explore.jobs.netflix.net"})
    assert calls == ["pcsx/search", "apply/v2/jobs"]
    assert len(jobs) == 1 and jobs[0]["posted_at"] and jobs[0]["description"] == "Build"


def test_successfactors_unified_search_collects_across_unstable_pages(monkeypatch):
    def item(i):
        return {"response": {"id": str(i), "unifiedStandardTitle": f"Engineer {i}", "unifiedUrlTitle": f"Engineer-{i}",
                             "unifiedStandardStart": "11/17/26", "jobLocationShort": ["Fort Worth, TX, USA "]}}
    sweeps = iter([[[item(1), item(2)], [item(2)], []], [[item(3), item(1)], []]])
    state = {"pages": None}

    def fetch_json(url, *, method, json_body, headers):
        if json_body["pageNumber"] == 0:
            state["pages"] = next(sweeps)
        return {"totalJobs": 3, "jobSearchResult": state["pages"][json_body["pageNumber"]]}
    monkeypatch.setattr(successfactors, "fetch_text", lambda *a, **k: "<html>Tech Ops &amp; Maintenance</html>")
    monkeypatch.setattr(successfactors, "fetch_json", fetch_json)
    jobs = successfactors.fetch({"name": "American Airlines", "slug": "https://jobs.aa.com"})
    assert sorted(j["job_id"] for j in jobs) == ["1", "2", "3"]
    assert jobs[0]["posted_at"].startswith("2026-11-17")
    assert jobs[0]["url"] == "https://jobs.aa.com/job/Engineer-1/1-en_US/"


def test_successfactors_site_that_left_the_platform_is_an_error(monkeypatch):
    def refuse(*a, **k):
        raise BoardUnavailable("http 404", status_code=404)
    monkeypatch.setattr(successfactors, "fetch_text", lambda *a, **k: "<html>new site</html>")
    monkeypatch.setattr(successfactors, "fetch_json", refuse)
    with pytest.raises(BoardUnavailable, match="no longer serves"):
        successfactors.fetch({"name": "SAP", "slug": "https://jobs.sap.com"})


def test_meta_reads_each_role_once_and_caches_it(monkeypatch, tmp_path):
    posting = {"@type": "JobPosting", "title": "Software Engineer", "datePosted": "2026-11-20T10:00:00-08:00",
               "description": "<p>Build things</p>",
               "jobLocation": [{"@type": "Place", "name": "Menlo Park, CA", "address": {"addressCountry": {"name": "US"}}}]}
    page = '<script type="application/ld+json">' + json.dumps(posting) + "</script>"
    smap = "".join(f"<url><loc>https://www.metacareers.com/profile/job_details/{i}/</loc></url>" for i in (11, 12))
    fetched = []
    monkeypatch.setattr(meta, "CACHE_PATH", tmp_path / "meta.json")
    monkeypatch.setattr(meta, "fetch_text", lambda url, headers=None: fetched.append(url) or (smap if "sitemap" in url else page))
    first = meta.fetch({"name": "Meta", "slug": "meta"})
    assert len(first) == 2 and len(fetched) == 3
    assert first[0]["title"] == "Software Engineer" and first[0]["location"] == "Menlo Park, CA, US"
    assert first[0]["description"] == "Build things" and first[0]["posted_at"]
    fetched.clear()
    assert len(meta.fetch({"name": "Meta", "slug": "meta"})) == 2
    assert fetched == [meta.SITEMAP_URL]


def test_bmw_table_rows_and_description_parse():
    table = """<div class="grp-jobfinder__table" data-counter="2">
      <div class="grp-jobfinder__wrapper" data-job-id="199178"><a href="/us/en/jobfinder/job-description-copy.199178.html">
        <div class="grp-jobfinder-cell-refno" data-job-title="Regional Physical Security Specialist"
             data-job-location="Woodcliff Lake, NJ" data-job-legal-entity="BMW Of North America LLC."
             data-job-field="Corporate Security" data-posting-date="20261125">199178</div></a></div>
      <div class="grp-jobfinder__wrapper" data-job-id="2"><div class="grp-jobfinder-cell-refno"
             data-job-title="Intern" data-job-location="Greer, SC" data-posting-date="">2</div></div></div>"""
    rows, total = bmw.parse_table(table)
    assert total == 2 and [r["job_id"] for r in rows] == ["199178", "2"]
    assert rows[0] == {"job_id": "199178", "title": "Regional Physical Security Specialist",
                       "location": "Woodcliff Lake, NJ", "entity": "BMW Of North America LLC.",
                       "field": "Corporate Security", "posted_at": "2026-11-25"}
    assert rows[1]["posted_at"] is None
    page = '<div class="grp-jobdescription__content"><p>What awaits you?</p><ul><li>Protect sites</li></ul></div>'
    assert bmw.parse_description(page) == "What awaits you?\nProtect sites"
    with pytest.raises(BoardUnavailable, match="vacancy table"):
        bmw.parse_table("<html>blocked</html>")


def test_deel_reads_each_job_page_from_the_org_sitemap(monkeypatch):
    posting = {"@type": "JobPosting", "title": "Engineer ", "datePosted": "2026-11-20T10:00:00Z", "description": "<p>Build</p>",
               "jobLocation": [{"@type": "Place", "address": {"addressLocality": "New York", "addressCountry": "US"}}]}
    uid = "87bd8299-48ef-4c79-9005-0347ecf8b054"
    smap = f"<url><loc>https://jobs.deel.com/klarna</loc></url><url><loc>https://jobs.deel.com/klarna/job-details/{uid}/overview</loc></url>"
    page = '<script type="application/ld+json">{"@type":"BreadcrumbList"}</script><script type="application/ld+json">' + json.dumps(posting) + "</script>"
    monkeypatch.setattr(deel, "fetch_text", lambda url, headers=None: smap if url.endswith("sitemap.xml") else page)
    jobs = deel.fetch({"name": "Klarna", "slug": "klarna"})
    assert len(jobs) == 1 and jobs[0]["uid"] == f"deel:klarna:{uid}"
    assert jobs[0]["title"] == "Engineer" and jobs[0]["location"] == "New York, US"
    assert jobs[0]["description"] == "Build" and jobs[0]["posted_at"]
    with pytest.raises(BoardUnavailable):
        deel.fetch({"name": "X", "slug": "bad/slug"})


def test_workday_alias_adapters_fetch_descriptions():
    from scanner.ats import needs_detail_fetch
    for alias in ("walmart_global_tech", "sony_electronics", "cigna_healthcare", "workday_adaptive"):
        assert needs_detail_fetch(alias), alias
