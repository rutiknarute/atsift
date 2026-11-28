"""Provider lanes: shared pacing, wait-and-retry on throttling, scan ordering."""
import threading

import pytest
import requests

from scanner import http
from scanner.companies import interleave_by_provider


class Reply:
    def __init__(self, status, retry_after=None):
        self.status_code = status
        self.headers = {} if retry_after is None else {"Retry-After": str(retry_after)}

    def close(self):
        pass


@pytest.fixture
def wire(monkeypatch):
    """Fake the network and the clock; returns (send, pauses)."""
    pauses = []
    monkeypatch.setattr(http, "_lanes", {})
    monkeypatch.setattr(http, "_pause", lambda seconds: pauses.append(round(seconds, 2)))

    def send(replies):
        replies = iter(replies)
        calls = []
        monkeypatch.setattr(requests.Session, "request",
                            lambda self, method, url, **kw: calls.append(url) or next(replies))
        return calls
    return send, pauses


def test_providers_share_one_lane_across_companies():
    assert http._lane_for("https://acme.wd1.myworkdayjobs.com/x") is http._lane_for("https://other.wd5.myworkdayjobs.com/y")
    assert http._lane_for("https://www.workable.com/api/a") is http._lane_for("https://apply.workable.com/api/b")
    assert http._lane_for("https://boards-api.greenhouse.io/v1/boards/a/jobs").slots is not None
    # An unlisted host is unpaced and separate from every other host.
    solo = http._lane_for("https://careers.example.com/jobs")
    assert solo.slots is None and solo.interval == 0
    assert solo is not http._lane_for("https://jobs.example.org/")


def test_throttled_request_waits_and_retries_instead_of_failing(wire):
    send, pauses = wire
    calls = send([Reply(429), Reply(429), Reply(200)])
    response = http._PacedSession().request("GET", "https://www.workable.com/api/accounts/acme")
    assert response.status_code == 200 and len(calls) == 3
    # Second and third attempts wait out the escalating provider cool-down.
    assert pauses[1] == pytest.approx(5.0, abs=0.2) and pauses[2] == pytest.approx(15.0, abs=0.2)


def test_persistent_throttling_returns_the_429_after_bounded_retries(wire):
    send, _pauses = wire
    calls = send([Reply(429)] * 10)
    response = http._PacedSession().request("GET", "https://www.workable.com/api/accounts/acme")
    assert response.status_code == 429 and len(calls) == len(http.THROTTLE_COOLDOWNS) + 1


def test_long_retry_after_is_not_waited_out(wire):
    send, _pauses = wire
    calls = send([Reply(429, retry_after=3600), Reply(200)])
    response = http._PacedSession().request("GET", "https://api.smartrecruiters.com/v1/companies/a/postings")
    assert response.status_code == 429 and len(calls) == 1


def test_greenhouse_block_codes_count_as_throttling_but_404_does_not(wire):
    send, _pauses = wire
    calls = send([Reply(403), Reply(200)])
    assert http._PacedSession().request("GET", "https://boards-api.greenhouse.io/v1/boards/a/jobs").status_code == 200
    assert len(calls) == 2
    calls = send([Reply(404), Reply(200)])
    assert http._PacedSession().request("GET", "https://boards-api.greenhouse.io/v1/boards/b/jobs").status_code == 404
    # A 403 from a company's own site is a real answer, not provider throttling.
    calls = send([Reply(403), Reply(200)])
    assert http._PacedSession().request("GET", "https://careers.example.com/jobs").status_code == 403


def test_success_resets_the_cooldown_escalation():
    lane = http._Lane(2, 1.0)
    assert [lane.throttled(None), lane.throttled(None)] == [5.0, 15.0]
    lane.succeeded()
    assert lane.throttled(None) == 5.0
    # A provider's own Retry-After wins when it asks for longer.
    assert lane.throttled(40) == 40


def test_cancelled_scan_does_not_wait_for_a_lane(monkeypatch):
    monkeypatch.setattr(http, "_lanes", {})
    event = threading.Event()
    event.set()
    with http.cancellation_scope(event), pytest.raises(http.ScanCancelled):
        http._PacedSession().request("GET", "https://www.workable.com/api/accounts/a")


def test_scan_order_spreads_each_provider_evenly():
    companies = [{"ats": "workable", "slug": f"w{i}"} for i in range(6)] + \
                [{"ats": "greenhouse", "slug": f"g{i}"} for i in range(6)] + \
                [{"ats": "lever", "slug": "l0"}]
    ordered = interleave_by_provider(companies)
    assert sorted(c["slug"] for c in ordered) == sorted(c["slug"] for c in companies)
    assert [c["slug"] for c in ordered if c["ats"] == "workable"] == [f"w{i}" for i in range(6)]
    # No provider runs more than two in a row once interleaved.
    assert max(len(run) for run in "".join(c["ats"][0] for c in ordered).replace("l", "|").replace("wg", "w|g").replace("gw", "g|w").split("|")) <= 2
