"""Microsoft Careers (Eightfold PCSX): paging, window cut-off, 429 waits, details."""
import time

import pytest

from scanner.ats import microsoft
from scanner.ats import fetch_description, needs_detail_fetch
from scanner.companies import dataset_for_ats
from scanner.http import BoardUnavailable

COMPANY = {"name": "Microsoft", "ats": "microsoft", "slug": "microsoft"}
NOW = int(time.time())


class Reply:
    def __init__(self, status, payload=None):
        self.status_code, self._payload = status, payload

    def json(self):
        return self._payload


def position(i, age_hours=1):
    return {"id": 1000 + i, "name": f"Software Engineer {i}", "department": "Engineering",
            "locations": ["United States, Multiple Locations, Multiple Locations",
                          "United States, Washington, Redmond"],
            "postedTs": NOW - age_hours * 3600, "positionUrl": f"/careers/job/{1000 + i}"}


def page(positions, count):
    return Reply(200, {"status": 200, "data": {"positions": positions, "count": count}})


@pytest.fixture
def calls(monkeypatch):
    log = []
    monkeypatch.setattr(microsoft, "MIN_INTERVAL", 0)
    monkeypatch.setattr(microsoft, "RATE_LIMIT_WAITS", (0, 0))
    monkeypatch.setattr(microsoft, "_next_request_at", 0.0)

    def install(replies):
        replies = iter(replies)
        monkeypatch.setattr(microsoft.requests, "get",
                            lambda url, params=None, **kw: log.append((url, params)) or next(replies))
        return log
    return install


def test_reads_us_postings_newest_first_and_stops_at_count(calls):
    log = calls([page([position(i) for i in range(10)], 12), page([position(10), position(11)], 12)])
    jobs = microsoft.fetch(COMPANY)
    assert len(jobs) == 12 and [p["start"] for _, p in log] == [0, 10]
    assert all(p["location"] == "United States" and p["sort_by"] == "timestamp"
               and p["domain"] == "microsoft.com" for _, p in log)
    job = jobs[0]
    assert job["uid"] == "microsoft:microsoft:1000"
    assert job["location"] == "United States; Redmond, Washington, United States"
    assert job["url"] == "https://apply.careers.microsoft.com/careers/job/1000"
    assert job["team"] == "Engineering" and job["posted_at"]


def test_stops_when_whole_page_is_older_than_window(calls):
    log = calls([page([position(i) for i in range(10)], 500),
                 page([position(i, age_hours=200) for i in range(10, 20)], 500)])
    assert len(microsoft.fetch(COMPANY)) == 10
    assert len(log) == 2


def test_waits_out_rate_limit_then_continues(calls):
    log = calls([Reply(429), page([position(1)], 1)])
    assert len(microsoft.fetch(COMPANY)) == 1 and len(log) == 2


def test_persistent_rate_limit_marks_board_unavailable(calls):
    calls([Reply(429)] * 3)
    with pytest.raises(BoardUnavailable, match="rate-limiting"):
        microsoft.fetch(COMPANY)


def test_changed_response_shape_is_not_an_empty_board(calls):
    calls([Reply(200, {"data": {"positions": None}})])
    with pytest.raises(BoardUnavailable):
        microsoft.fetch(COMPANY)


def test_detail_fetch_returns_plain_description(calls):
    log = calls([Reply(200, {"data": {"jobDescription": "<b>Overview</b><p>Build Azure.</p>"}})])
    job = {"ats": "microsoft", "job_id": "1000", "description": ""}
    assert needs_detail_fetch("microsoft")
    text = fetch_description(job)
    assert "Overview" in text and "Build Azure." in text and "<" not in text
    assert log[0][1]["position_id"] == "1000"


def test_microsoft_belongs_to_company_career_sites():
    assert dataset_for_ats("microsoft") == "direct"
