"""Workday paging: untrustworthy totals, the freshness stop, and partial reads."""
import pytest

from scanner.ats import workday
from scanner.http import BoardUnavailable

COMPANY = {"name": "Acme", "ats": "workday", "slug": "https://acme.wd1.myworkdayjobs.com/External"}


def page(start, posted="Posted Today", total=0, size=20):
    return {"total": total, "jobPostings": [
        {"title": f"Engineer {i}", "externalPath": f"/job/Austin/Engineer_{i}",
         "bulletFields": [f"R{i}"], "locationsText": "Austin, TX", "postedOn": posted}
        for i in range(start, start + size)]}


def serve(monkeypatch, pages):
    offsets = []

    def fetch(url, *, method="GET", json_body=None, headers=None):
        offsets.append(json_body["offset"])
        index = json_body["offset"] // 20
        reply = pages[index] if index < len(pages) else {"total": 0, "jobPostings": []}
        if isinstance(reply, Exception):
            raise reply
        return reply
    monkeypatch.setattr(workday, "fetch_json", fetch)
    return offsets


def test_zero_total_on_later_pages_does_not_end_the_read(monkeypatch):
    # Many tenants report the total only on page one and 0 afterwards.
    offsets = serve(monkeypatch, [page(0, total=70), page(20), page(40), page(60, size=10)])
    assert len(workday.fetch(COMPANY)) == 70 and offsets == [0, 20, 40, 60]


def test_capped_total_does_not_end_the_read(monkeypatch):
    serve(monkeypatch, [page(0, total=40), page(20, total=40), page(40, total=40), page(60, size=5)])
    assert len(workday.fetch(COMPANY)) == 65


def test_stops_after_two_pages_outside_the_window(monkeypatch):
    old = "Posted 30+ Days Ago"
    offsets = serve(monkeypatch, [page(0), page(20, old), page(40, old), page(60, old)])
    jobs = workday.fetch(COMPANY)
    # Three pages read, then one look-ahead sample (page 5) finds nothing newer.
    assert offsets == [0, 20, 40, 100] and len(jobs) == 60


def test_pinned_old_first_page_does_not_hide_fresh_jobs(monkeypatch):
    old = "Posted 30+ Days Ago"
    offsets = serve(monkeypatch, [page(0, old), page(20), page(40, old), page(60, old), page(80)])
    jobs = workday.fetch(COMPANY)
    assert offsets[:4] == [0, 20, 40, 60] and len(jobs) == 80


def test_undated_postings_keep_paging(monkeypatch):
    offsets = serve(monkeypatch, [page(0, ""), page(20, ""), page(40, ""), page(60, "", size=3)])
    assert len(workday.fetch(COMPANY)) == 63 and offsets[-1] == 60


def test_later_page_failure_keeps_newest_postings(monkeypatch):
    serve(monkeypatch, [page(0), page(20), BoardUnavailable("http 429", status_code=429)])
    assert len(workday.fetch(COMPANY)) == 40


def test_first_page_failure_is_a_board_error(monkeypatch):
    serve(monkeypatch, [BoardUnavailable("http 422", status_code=422)])
    with pytest.raises(BoardUnavailable):
        workday.fetch(COMPANY)


def test_featured_block_of_old_postings_does_not_hide_the_main_list(monkeypatch):
    # Walmart-style: a fresh first page, eight pages of older featured
    # postings, then the real newest-first list.
    old = "Posted 20 Days Ago"
    pages = [page(0)] + [page(20 * i, old) for i in range(1, 9)] + \
            [page(180), page(200), page(220, "Posted 9 Days Ago"), page(240, "Posted 10 Days Ago"), page(260, "Posted 11 Days Ago")]
    offsets = serve(monkeypatch, pages)
    jobs = workday.fetch(COMPANY)
    titles = {job["title"] for job in jobs}
    assert {"Engineer 180", "Engineer 219"} <= titles          # main list reached
    assert max(offsets) <= 260                                 # and left once stale again


def test_single_list_board_stops_after_one_lookahead(monkeypatch):
    pages = [page(0), page(20, "Posted 8 Days Ago"), page(40, "Posted 9 Days Ago")] + \
            [page(20 * i, "Posted 30+ Days Ago") for i in range(3, 20)]
    offsets = serve(monkeypatch, pages)
    assert len(workday.fetch(COMPANY)) == 60
    # 3 pages read + 3 look-ahead samples, instead of the whole board.
    assert offsets == [0, 20, 40, 100, 160, 240]
