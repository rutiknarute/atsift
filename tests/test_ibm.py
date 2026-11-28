"""Coverage failures, pagination reconciliation and IBM posting semantics."""
from datetime import datetime, timedelta, timezone

import pytest

from scanner.ats import ibm
from scanner.companies import dataset_summary, load_companies
from scanner.dates import within_window
from scanner.http import BoardUnavailable
from scanner.locations import screen_location

COMPANY = {"name": "IBM", "slug": "ibm", "ats": "ibm"}


def source(job_id, **changes):
    return {
        "title": "Software Engineer", "url": f"https://careers.ibm.com/careers/JobDetail?jobId={job_id}",
        "field_text_01": str(job_id), "effectivedate": "2026-11-16", "dcdate": "2026-11-24",
        "raw_body": "<p>Build software.</p><p>Required: Python and SQL.</p>",
        "field_keyword_19": "Multiple Cities", "field_keyword_21": "Austin,New York,No City",
        "field_keyword_05": "United States", "field_keyword_08": "Software Engineering",
        **changes,
    }


def bulk(ids, total, offset=0):
    return {"resultset": {"searchresults": {
        "totalresults": str(total), "startindex": offset,
        "searchresultlist": [{"id": f"doc-{i}", "docattributes": [{k: v} for k, v in source(i).items()]} for i in ids],
    }}}


def reconcile(ids=(), total=None):
    return {"timed_out": False, "_shards": {"failed": 0}, "hits": {
        "total": {"value": len(ids) if total is None else total, "relation": "eq"},
        "hits": [{"_id": f"doc-{i}", "_source": source(i)} for i in ids],
    }}


def test_overlapping_pages_recover_missing_postings_and_confirm_zero(monkeypatch):
    calls = []
    responses = iter([bulk([1, 2], 4), bulk([2, 3], 4, 2), reconcile([4]), reconcile()])
    def fetch(url, **kwargs):
        calls.append((url, kwargs))
        return next(responses)
    monkeypatch.setattr(ibm, "fetch_json", fetch)
    records, coverage = ibm.read_board(COMPANY)
    assert [r["job_id"] for r in records] == ["1", "2", "3", "4"]
    assert coverage == {"method": "hybrid", "initial_total": 4, "documents_read": 4, "unique_jobs": 4,
                        "bulk_pages": 2, "reconciliation_pages": 2, "remaining": 0}
    assert [c[1]["params"]["fr"] for c in calls[:2]] == [0, 2]
    assert calls[2][1]["json_body"]["query"]["bool"]["must_not"] == [{"ids": {"values": ["doc-1", "doc-2", "doc-3"]}}]
    assert calls[3][1]["json_body"]["query"]["bool"]["must_not"][0]["ids"]["values"][-1] == "doc-4"


def test_empty_bulk_feed_still_checks_actual_board(monkeypatch):
    responses = iter([bulk([], 0), reconcile([1]), reconcile()])
    monkeypatch.setattr(ibm, "fetch_json", lambda *a, **kw: next(responses))
    assert len(ibm.fetch(COMPANY)) == 1


def test_repeated_bulk_pages_use_reconciliation(monkeypatch):
    responses = iter([bulk([1], 3), bulk([1], 3, 1), reconcile([2, 3]), reconcile()])
    monkeypatch.setattr(ibm, "fetch_json", lambda *a, **kw: next(responses))
    assert len(ibm.fetch(COMPANY)) == 3


@pytest.mark.parametrize("bad", [
    {}, {"hits": {}}, reconcile([], total=1),
    {**reconcile(), "timed_out": True},
    {**reconcile(), "_shards": {"failed": 1}},
    {**reconcile(), "hits": {"total": {"value": 10000, "relation": "gte"}, "hits": []}},
    reconcile([1]),  # Exclusion query ignored; never silently return success.
])
def test_incomplete_reconciliation_fails_the_board(monkeypatch, bad):
    responses = iter([bulk([1], 1), bad])
    monkeypatch.setattr(ibm, "fetch_json", lambda *a, **kw: next(responses))
    with pytest.raises(BoardUnavailable):
        ibm.fetch(COMPANY)


@pytest.mark.parametrize("bad", [{}, {"resultset": {}}, bulk([1], 2, 1)])
def test_bad_bulk_shape_or_ignored_offset_is_an_error(monkeypatch, bad):
    monkeypatch.setattr(ibm, "fetch_json", lambda *a, **kw: bad)
    with pytest.raises(BoardUnavailable):
        ibm.fetch(COMPANY)


def test_safety_limit_never_returns_a_truncated_board(monkeypatch):
    monkeypatch.setattr(ibm, "MAX_PAGES", 1)
    monkeypatch.setattr(ibm, "fetch_json", lambda *a, **kw: bulk([1], 2))
    with pytest.raises(BoardUnavailable, match="safety limit"):
        ibm.fetch(COMPANY)


def test_posting_date_country_and_full_description_are_retained():
    record = ibm._record(COMPANY, source(1))
    assert record["uid"] == "ibm:ibm:1"
    assert record["posted_at"] == "2026-11-16T00:00:00+00:00"
    assert record["source_updated_at"] == "2026-11-24"
    assert record["posted_at_precision"] == "day"
    assert record["location"] == "Austin, New York, United States"
    assert screen_location(record["location"]) == "US"
    assert "Required: Python and SQL." in record["description"]
    assert "<p>" not in record["description"]
    assert ibm._record(COMPANY, source(1, internal_only=True)) is None
    assert ibm._record(COMPANY, source(1, effectivedate=""))["posted_at"] is None


def test_non_us_multiple_city_posting_cannot_become_a_us_match():
    record = ibm._record(COMPANY, source(1, field_keyword_05=["India"], field_keyword_21=["Bangalore", "Pune"]))
    assert screen_location(record["location"]) == "NON_US"


@pytest.mark.parametrize("changes", [{"field_text_01": "", "url": ""}, {"title": ""}, {"raw_body": ""}, {"url": "https://other.example/job"}])
def test_incomplete_job_is_not_silently_lost(changes):
    with pytest.raises(BoardUnavailable):
        ibm._record(COMPANY, source(1, **changes))


def test_future_dated_jobs_are_not_fresh():
    future = datetime.now(timezone.utc) + timedelta(days=30)
    assert not within_window(future.isoformat(), 96)


@pytest.mark.parametrize("code,country,city", [
    ("CA", "Canada", "Markham"), ("DE", "Germany", "Ehningen"),
    ("CO", "Colombia", "Bogota"), ("IL", "Israel", "Petach Tikva"),
])
def test_ibm_country_codes_are_not_us_state_codes(code, country, city):
    job = ibm._record(COMPANY, source(1, field_keyword_19=f"{city}, {code}",
                                    field_keyword_05=country, field_keyword_21=city))
    assert job["location"] == f"{city}, {country}"
    assert job["location_verdict"] == "NON_US"
    assert screen_location(job["location"]) == "NON_US"


def test_single_combined_ibm_catalog():
    # IBM is scanned as part of Top, so its own catalog is no longer offered
    # in the picker; it still loads, with every method merged, for the API.
    assert "ibm" not in {d["id"] for d in dataset_summary()}
    assert load_companies("ibm") == ({**COMPANY, "source_url": "https://www.ibm.com/careers/search",
                                      "ibm_method": "combined"},)
    assert any(c["ats"] == "ibm" for c in load_companies("direct"))
