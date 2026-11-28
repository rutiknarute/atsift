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


JD = """Job Summary
We are hiring an engineer to build things for customers.
Responsibilities
Build and ship features.
Work with customers.
Minimum Qualifications:
- 2+ years of experience with Python and SQL.
• Bachelor's degree in Computer Science or a related field.
Strong communication skills.
What We Offer
Competitive salary and health insurance.
"""


def test_qualifications_are_the_postings_own_bullets_not_a_placeholder():
    from scanner.analysis import QUALIFICATION_SEPARATOR, fallback_analysis, normalize_analysis
    job = {"title": "Software Engineer", "description": JD}
    for analysis in (fallback_analysis(job), normalize_analysis(fallback_analysis(job), job),
                     normalize_analysis({"qualifications": "One vague line."}, job)):
        assert analysis["qualifications"].split(QUALIFICATION_SEPARATOR) == [
            "2+ years of experience with Python and SQL.",
            "Bachelor's degree in Computer Science or a related field.",
            "Strong communication skills.",
        ]


def test_qualifications_headings_variants_and_missing_section():
    from scanner.analysis import _qualification_points, fallback_analysis
    for heading in ("WHAT WE ARE LOOKING FOR", "What you're great at:", "Who We’re Looking For:",
                    "General qualifications and requirements", "What you'll need (Must-haves)", "Requirements"):
        text = f"About us\nWe build software.\n{heading}\nExperience building web applications.\nKnowledge of SQL databases.\nBenefits\nGreat perks."
        assert _qualification_points(text) == ["Experience building web applications.", "Knowledge of SQL databases."], heading
    # Required sections win over preferred ones, wherever they sit.
    text = "Preferred Qualifications\nA graduate degree in a field.\nRequired Qualifications\nThree years of Java experience."
    assert _qualification_points(text) == ["Three years of Java experience."]
    assert _qualification_points("We are a company. Come work with us on things.") == []
    assert "Review the qualifications" not in fallback_analysis({"description": "Come work with us."})["qualifications"]


def test_skills_list_names_only_what_the_posting_mentions_tech_first():
    from scanner.analysis import _deterministic_skills, normalize_analysis
    text = ("Strong communication skills and teamwork. You will build APIs in Python and Go programming, "
            "with FastAPI, PostgreSQL, Redis, Docker, Kubernetes, Terraform, AWS, GitHub Actions and Airflow. "
            "Experience with R, SQL and Tableau. We are a great place to work and to go far.")
    skills = _deterministic_skills(text)
    assert len(skills) >= 14
    for name in ("Python", "Go", "FastAPI", "PostgreSQL", "Redis", "Docker", "Kubernetes", "Terraform", "AWS",
                 "GitHub Actions", "Airflow", "R", "SQL", "Tableau", "Communication", "Teamwork"):
        assert name in skills, name
    # Technologies come before general skills, whatever the posting's order.
    assert skills.index("Python") < skills.index("Communication")
    # Ordinary words are not skills: no "Rust", "Swift" or "Apache" here.
    assert not {"Rust", "Swift", "Java", "Spark"} & set(skills)
    assert _deterministic_skills("We go the extra mile for our customers and r team.") == []
    # A model's short list is topped up from the posting, not replaced.
    merged = normalize_analysis({"key_tech_skills": ["Mentoring"]}, {"description": text})["key_tech_skills"]
    assert merged[0] == "Mentoring" and "Kubernetes" in merged


def _posting(uid, company, title, location="New York, NY", url=None, description=None, age=5.0, viewed=False):
    return {"uid": uid, "company": company, "title": title, "location": location,
            "url": url or f"https://jobs.example.com/{uid}", "age_hours": age, "viewed": viewed,
            "description": description if description is not None else f"Unique text for {uid}. " * 30}


def test_duplicates_merge_on_same_link_or_identical_text_only():
    from scanner.dedupe import merge_duplicates
    same_text = "We are hiring an engineer to build payment systems. " * 12
    jobs = [
        _posting("a", "Square", "Software Engineer", description=same_text, age=30),
        _posting("b", "Block", "Software Engineer", description=same_text, age=2, viewed=True),   # same job, other name
        _posting("c", "Acme", "Analyst", url="https://jobs.acme.com/job?id=7&utm_source=x"),
        _posting("d", "Acme", "Analyst", url="https://www.jobs.acme.com/job/?id=7"),            # same link
        _posting("e", "IBM", "Developer", url="https://careers.ibm.com/JobDetail?jobId=1"),
        _posting("f", "IBM", "Developer", url="https://careers.ibm.com/JobDetail?jobId=2"),       # different job
        _posting("g", "Walmart", "Software Engineer III", location="Bentonville, AR"),
        _posting("h", "Walmart", "Software Engineer III", location="Bentonville, AR"),            # different team
    ]
    merged = merge_duplicates(jobs)
    assert [job["uid"] for job in merged] == ["b", "c", "e", "f", "g", "h"]
    block = merged[0]
    assert block["duplicate_count"] == 1 and block["also_listed_as"] == ["Square"]
    assert block["duplicate_uids"] == ["a"] and block["viewed"] is True
    assert merged[1]["duplicate_count"] == 1 and merged[1]["also_listed_as"] == []
    assert "duplicate_count" not in merged[2]
    # Too little text to compare is never treated as identical.
    short = [_posting("x", "A", "Engineer", description="Join us."), _posting("y", "B", "Engineer", description="Join us.")]
    assert len(merge_duplicates(short)) == 2


def test_background_scan_keeps_previous_results_until_it_finishes(monkeypatch):
    from scanner import scan, status
    previous = {"uid": "old:1", "title": "Software Engineer", "location": "Austin, TX", "age_hours": 3.0,
                "posted_at": None, "location_verdict": "US", "description": "x"}
    fresh = {"uid": "new:1", "ats": "greenhouse", "title": "Software Engineer", "location": "Austin, TX",
             "age_hours": 1.0, "location_verdict": "US", "description": "Build things.", "posted_at": None}
    saved = []
    monkeypatch.setattr(scan, "load_companies", lambda dataset: ({"name": "Acme", "ats": "greenhouse", "slug": "acme"},))
    monkeypatch.setattr(scan, "_prepare_company", lambda company, hours, categories: [dict(fresh)])
    monkeypatch.setattr(scan, "load_jobs", lambda: {"dataset": "dream", "jobs": [dict(previous)]})
    monkeypatch.setattr(scan, "save_jobs", lambda jobs, **kw: saved.append([job["uid"] for job in jobs]))
    monkeypatch.setattr(scan, "PUBLISH_EVERY_SECONDS", 0)
    scan.run_scan(dataset="dream", analysis_mode="fast", background=True)
    assert saved[0] == ["new:1", "old:1"]        # mid-scan: old results still listed
    assert saved[-1] == ["new:1"]                # finished: only what this scan found
    assert status.snapshot()["background"] is True
    saved.clear()
    scan.run_scan(dataset="dream", analysis_mode="fast")
    assert all(uids == ["new:1"] for uids in saved) and status.snapshot()["background"] is False


@pytest.mark.parametrize("text,expected", [
    ("Must hold an active TS/SCI clearance.", "clearance_required"),
    ("Eligible to obtain and maintain an active US Secret security clearance.", "clearance_required"),
    ("No clearance required for this role.", "not_mentioned"),
    ("US clearance eligibility may be required depending on program.", "not_mentioned"),
    ("Applicants must be a U.S. citizen.", "citizens_only"),
    ("Green card holders only.", "citizens_only"),
    ("ITAR REQUIREMENTS: this role requires access to controlled data.", "citizens_only"),
    ("Hands-on experience applying arms export controls (ITAR/EAR).", "not_mentioned"),
    ("Must be a U.S. citizen or have valid work authorization.", "not_mentioned"),
    ("We hire without regard to citizenship; U.S. citizens and others are welcome.", "not_mentioned"),
    ("This position is not eligible for visa sponsorship.", "no_sponsorship"),
    ("Must be authorized to work in the US without sponsorship now or in the future.", "no_sponsorship"),
    ("We are unable to provide visa sponsorship.", "no_sponsorship"),
    ("Sponsorship is not available.", "no_sponsorship"),
    ("We do sponsor visas!", "sponsorship_available"),
    ("Visa sponsorship is available for this position.", "sponsorship_available"),
    ("OPT and CPT candidates are welcome to apply.", "sponsorship_available"),
    ("Great team and competitive pay.", "not_mentioned"),
])
def test_work_authorization_verdicts(text, expected):
    from scanner.work_authorization import classify
    verdict = classify(text)
    assert verdict["status"] == expected, verdict
    assert bool(verdict["evidence"]) == (expected != "not_mentioned")


def test_work_authorization_ranks_blockers_and_drives_the_card():
    from scanner.analysis import fallback_analysis, normalize_analysis
    from scanner.work_authorization import classify
    # The most disqualifying statement wins, and its own sentence is the evidence.
    verdict = classify("We do sponsor visas. This team requires an active Top Secret clearance. Must be a US citizen.")
    assert verdict["status"] == "clearance_required" and "Top Secret" in verdict["evidence"]
    assert classify("Must be a US citizen. Green card holders may apply.")["detail"] == "US citizenship or a green card"
    closed = {"description": "Build systems. We are unable to sponsor visas for this role."}
    opened = {"description": "Build systems. We do sponsor visas!"}
    silent = {"description": "Build systems with a great team."}
    for analysis in (fallback_analysis(closed), normalize_analysis({"opt_eligible": "YES"}, closed)):
        assert analysis["opt_eligible"] == "NO" and analysis["work_authorization"]["status"] == "no_sponsorship"
        assert "unable to sponsor" in analysis["eligibility"] and "unable to sponsor" in analysis["opt_blocking_line"]
    assert normalize_analysis({"opt_eligible": "NO"}, opened)["opt_eligible"] == "YES"
    quiet = normalize_analysis(fallback_analysis(silent), silent)
    assert quiet["opt_eligible"] == "UNKNOWN" and quiet["work_authorization"]["status"] == "not_mentioned"
    assert quiet["eligibility"] == "The posting does not mention sponsorship or work authorization."


@pytest.mark.parametrize("text", [
    "We do not offer any type of employment-based immigration sponsorship for this position.",
    "The company does not, under any circumstances and for any role at this level, provide visa sponsorship.",
    "Please note that at this time we aren't able to support H-1B sponsorship.",
    "Candidates on OPT cannot be considered for this role.",
    "IMMIGRATION SPONSORSHIP IS NOT AVAILABLE FOR THIS ROLE",
])
def test_a_negated_sponsorship_sentence_is_never_read_as_an_offer(text):
    from scanner.work_authorization import classify
    assert classify(text)["status"] == "no_sponsorship"


def test_a_hedged_offer_is_still_an_offer_and_a_specific_refusal_still_wins():
    from scanner.work_authorization import classify
    hedged = ("Visa sponsorship: We do sponsor visas! However, we aren't able to successfully sponsor visas "
              "for every role and every candidate. But if we make you an offer, we will make every reasonable effort.")
    verdict = classify(hedged)
    assert verdict["status"] == "sponsorship_available" and verdict["evidence"] == "We do sponsor visas!"
    assert classify("We sponsor visas but cannot guarantee sponsorship.")["status"] == "sponsorship_available"
    # A refusal scoped to this posting is not a hedge.
    assert classify("We do sponsor visas! We are not currently able to sponsor visas for fellows.")["status"] == "no_sponsorship"


def test_the_word_opt_is_not_the_visa_status_opt():
    from scanner.work_authorization import classify
    assert classify("If you prefer that your profile not be used, you can opt out at any time.")["status"] == "not_mentioned"
    assert classify("Candidates on OPT cannot be considered for this role.")["status"] == "no_sponsorship"
    assert classify("OPT and CPT candidates are welcome to apply.")["status"] == "sponsorship_available"


@pytest.mark.parametrize("location,expected", [
    ("(CAN) ON LEAMINGTON 03164 WM SUPERCENTER", "NON_US"),      # store number is not a ZIP
    ("(USA) AZ LITCHFIELD PARK 02489 WM ON CAMPUS", "US"),
    ("CA - Toronto, Canada", "NON_US"),                           # not California
    ("Tijuana, Baja California, Mexico", "NON_US"),               # not the state
    ("Albuquerque, New Mexico", "US"),
    ("Atlanta, Georgia", "US"),
    ("Dublin, CA", "US"),
    ("Dublin, Ireland", "NON_US"),
    ("Toronto, Canada; New York, NY", "US"),                      # any US place keeps it
    ("London, United Kingdom · Dublin, Ireland", "NON_US"),
    ("San Francisco · Remote", "US"),
    ("Remote", "AMBIGUOUS"),
    ("IN KA BANGALORE Home Office", "NON_US"),
])
def test_only_us_locations_pass(location, expected):
    from scanner.locations import screen_location
    assert screen_location(location) == expected


@pytest.mark.parametrize("title,years,expected", [
    ("Software Engineer II", None, "mid"),
    ("Software Engineer, Early Career", None, "entry"),
    ("Software Engineer", 1, "entry"),
    ("Software Engineer", 3, "mid"),
    ("Software Engineer", 7, "senior"),
    ("Software Engineer II", 5, "senior"),          # stated experience beats a level number
    ("Senior Software Engineer", 1, "senior"),      # a title that names the level beats the years
    ("Junior Data Engineer", 4, "entry"),
    ("Software Engineer I", None, "entry"),
    ("Backend Engineer III, Data Onboarding", None, "mid"),
    ("Data Engineer IV", None, "senior"),
    ("Associate Developer", None, "entry"),
    ("Summer 2027 Corporate Intern", None, "entry"),
    ("Software Engineer", None, "unknown"),
    ("Platform Engineer, Vision", None, "unknown"),   # the V in Vision is not level 5
])
def test_job_level_from_title_and_experience(title, years, expected):
    from scanner.level import job_level
    verdict = job_level(title, years)
    assert verdict["key"] == expected and verdict["reason"]


def test_level_is_attached_to_every_analysis():
    from scanner.analysis import fallback_analysis, normalize_analysis
    job = {"title": "Software Engineer II", "description": "You have 3+ years of experience building APIs."}
    assert fallback_analysis(job)["level"]["key"] == "mid"
    assert normalize_analysis(fallback_analysis(job), job)["level"] == {
        "key": "mid", "label": "Mid", "reason": "Asks for 3+ years of experience"}


def test_board_health_keeps_streaks_across_scans(monkeypatch):
    from scanner import health
    times = iter(["2026-11-01T00:00:00+00:00", "2026-11-08T00:00:00+00:00", "2026-11-15T00:00:00+00:00"])
    monkeypatch.setattr(health, "iso", lambda: next(times))
    acme = {"name": "Acme", "ats": "greenhouse", "slug": "Acme"}
    dead = {"name": "Gone", "ats": "lever", "slug": "gone"}
    for outcome, jobs in (("empty", 0), ("empty", 0), ("ok", 12)):
        health.begin()
        health.record(acme, outcome, jobs=jobs)
        health.record(dead, "failed", error="board not found (404)")
        health.commit("core")
    boards = {b["key"]: b for b in health.snapshot()["boards"]}
    assert boards["greenhouse:acme"]["outcome"] == "ok" and boards["greenhouse:acme"]["streak"] == 1
    assert boards["greenhouse:acme"]["since"].startswith("2026-11-15") and boards["greenhouse:acme"]["checks"] == 3
    gone = boards["lever:gone"]
    assert gone["outcome"] == "failed" and gone["streak"] == 3 and gone["since"].startswith("2026-11-01")
    assert gone["error"] == "board not found (404)" and gone["last_ok_at"] is None
    # Boards no longer in any catalog drop out, and the catalog shown is today's.
    current = health.snapshot({"greenhouse:acme": "dream"})["boards"]
    assert [(b["key"], b["dataset"]) for b in current] == [("greenhouse:acme", "dream")]


def test_a_scan_records_one_outcome_per_board(monkeypatch):
    from scanner import health, scan
    from scanner.http import BoardUnavailable
    boards = ({"name": "Good", "ats": "greenhouse", "slug": "good"}, {"name": "Empty", "ats": "greenhouse", "slug": "empty"},
              {"name": "Broken", "ats": "greenhouse", "slug": "broken"})

    def fetch(company):
        if company["slug"] == "broken":
            raise BoardUnavailable("http 403", status_code=403)
        return [] if company["slug"] == "empty" else [{"uid": "g:1", "title": "Chef", "location": "Austin, TX"}]
    monkeypatch.setattr(scan, "load_companies", lambda dataset: boards)
    monkeypatch.setattr(scan, "fetch_company", fetch)
    monkeypatch.setattr(scan, "save_jobs", lambda jobs, **kw: None)
    scan.run_scan(dataset="top", analysis_mode="fast")
    seen = {b["name"]: (b["outcome"], b["jobs"], b["error"]) for b in health.snapshot()["boards"]}
    assert seen == {"Good": ("ok", 1, ""), "Empty": ("empty", 0, ""), "Broken": ("failed", 0, "http 403")}


def test_board_health_endpoint_reports_boards_in_current_catalogs(monkeypatch):
    from scanner import health, status, web
    monkeypatch.setattr(web, "SCANNER_API_TOKEN", "")
    monkeypatch.setattr(status, "load_persisted", lambda: None)
    monkeypatch.setattr(web, "dataset_summary", lambda: [{"id": "dream", "label": "Dream", "count": 1}])
    monkeypatch.setattr(web, "load_companies", lambda dataset: ({"name": "Acme", "ats": "greenhouse", "slug": "acme"},))
    health.begin()
    health.record({"name": "Acme", "ats": "greenhouse", "slug": "acme"}, "failed", error="http 403")
    health.record({"name": "Removed Co", "ats": "lever", "slug": "removed"}, "ok", jobs=3)
    health.commit("top")
    body = web.create_app().test_client().get("/api/boards/health").get_json()
    assert [(b["name"], b["dataset"], b["outcome"], b["error"]) for b in body["boards"]] == [("Acme", "dream", "failed", "http 403")]
    assert body["catalogs"] == [{"id": "dream", "label": "Dream", "count": 1}]


@pytest.mark.parametrize("location,expected", [
    ("San Francisco, CA", ["San Francisco"]),
    ("SF, CA", ["San Francisco"]),
    ("US, CA, San Jose", ["San Jose"]),
    ("San José, CA", ["San Jose"]),
    ("USA-CA-Sunnyvale", ["Sunnyvale"]),
    ("Menlo Park", ["Menlo Park"]),
    ("Redwood Shores, CA", ["Redwood City"]),
    ("New York, NY; San Francisco, CA", ["San Francisco"]),
    ("San Francisco · Remote", ["San Francisco"]),
    ("San Francisco, CA; San Jose, CA", ["San Francisco", "San Jose"]),
    ("Sunnyvale, CA or Austin, TX", ["Sunnyvale"]),
    ("South San Francisco, CA", []),          # a different city
    ("San Francisco Bay Area", []),           # a region, not the city
    ("Greater San Francisco Area", []),
    ("San Jose, Costa Rica", []),
    ("San Jose del Cabo, Mexico", []),
    ("Menlo Park, NJ", []),
    ("Sunnyvale, TX", []),
    ("Palo Alto, CA", []),
    ("Mountain View, CA", []),
    ("Remote", []),
    ("California", []),
    ("SFO Airport", []),
    ("", []),
])
def test_silicon_valley_matches_only_the_five_cities(location, expected):
    from scanner.regions import matched_cities
    assert matched_cities(location) == expected


def test_scanning_the_silicon_valley_catalog_keeps_only_jobs_in_its_cities(monkeypatch):
    from scanner import scan
    from scanner.dates import iso
    def job(uid, location):
        return {"uid": uid, "ats": "greenhouse", "title": "Software Engineer", "location": location,
                "posted_at": iso(), "description": "Build things."}
    board = [job("a", "San Francisco, CA"), job("b", "New York, NY"), job("c", "South San Francisco, CA"),
             job("d", "Austin, TX; Sunnyvale, CA"), job("e", "Remote - US")]
    saved = []
    monkeypatch.setattr(scan, "load_companies", lambda dataset: ({"name": "Acme", "ats": "greenhouse", "slug": "acme"},))
    monkeypatch.setattr(scan, "fetch_company", lambda company: [dict(j) for j in board])
    monkeypatch.setattr(scan, "save_jobs", lambda jobs, **kw: saved.append(sorted(j["uid"] for j in jobs)))
    scan.run_scan(dataset="silicon_valley", analysis_mode="fast")
    assert saved[-1] == ["a", "d"]
    scan.run_scan(dataset="dream", analysis_mode="fast")
    assert saved[-1] == ["a", "b", "c", "d", "e"]      # no region filter in any other catalog


def test_an_empty_catalog_cannot_be_scanned(monkeypatch):
    from scanner import status, web
    monkeypatch.setattr(web, "SCANNER_API_TOKEN", "")
    monkeypatch.setattr(status, "load_persisted", lambda: None)
    started = []
    monkeypatch.setattr(web, "start_scan_thread", lambda **kw: started.append(kw) or True)
    monkeypatch.setattr(web, "load_companies", lambda dataset: ())
    client = web.create_app().test_client()
    response = client.post("/api/scan", json={"dataset": "silicon_valley", "analysis_mode": "fast"})
    assert response.status_code == 409 and "no companies" in response.get_json()["error"]
    assert started == []


def test_there_is_no_local_model_left_in_the_scanner(monkeypatch):
    import scanner.analysis, scanner.config, scanner.scan, scanner.store
    for module, names in ((scanner.config, ("USE_OLLAMA_ANALYSIS", "OLLAMA_URL", "OLLAMA_MODEL", "JOB_ANALYSIS_SCHEMA")),
                          (scanner.analysis, ("analyze_job_with_ollama", "get_job_analysis")),
                          (scanner.scan, ("get_job_analysis", "load_analysis_cache")),
                          (scanner.store, ("load_analysis_cache", "save_analysis_cache"))):
        for name in names:
            assert not hasattr(module, name), f"{module.__name__}.{name}"
    from scanner import status, web
    monkeypatch.setattr(web, "SCANNER_API_TOKEN", "")
    monkeypatch.setattr(status, "load_persisted", lambda: None)
    started = []
    monkeypatch.setattr(web, "start_scan_thread", lambda **kw: started.append(kw) or True)
    client = web.create_app().test_client()
    assert client.post("/api/scan", json={"dataset": "dream", "analysis_mode": "full"}).status_code == 400
    assert client.post("/api/scan", json={"dataset": "dream"}).status_code == 200
    assert started[0]["analysis_mode"] == "fast"
    assert client.get("/api/meta").get_json().get("analysis_enabled", False) is False
