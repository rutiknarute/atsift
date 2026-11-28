"""BMW Group careers adapter (United States job finder).

bmwgroup.jobs permits crawling (robots.txt disallows nothing and advertises a
sitemap) but only answers real browsers: a plain HTTP client gets robots.txt
and then hangs on every page. So this adapter drives an ordinary headless
Chrome through Playwright, the same way the IBM browser method does. Nothing
is disguised and no challenge is bypassed; if the site ever stops serving an
unmodified browser, the board is reported unavailable.

One request to the job finder's table endpoint returns every US vacancy with
its title, location, BMW entity, job field and exact posting date. The
description lives on each vacancy's own page and is read, in the same browser
session, only for vacancies inside the scanner's widest window.
"""

from __future__ import annotations

import os
import re

from bs4 import BeautifulSoup

from scanner.config import MAX_LOOKBACK_HOURS
from scanner.dates import within_window
from scanner.http import BoardUnavailable, _check_cancelled
from scanner.records import make_job

ORIGIN = "https://www.bmwgroup.jobs"
JOBS_PAGE = f"{ORIGIN}/us/en/jobs.html"
TABLE_PATH = ("/us/en/jobs/_jcr_content/main/layoutcontainer_5337/"
              "jobfinder30.jobfinder_table.content.html")
DETAIL_PATH = "/us/en/jobfinder/job-description-copy.{job_id}.html"
BLOCK = 500
MAX_BLOCKS = 20

_FETCH = "async url => { const r = await fetch(url); return {status: r.status, text: await r.text()}; }"


def _posted(value: str) -> str | None:
    """'20261125' -> '2026-11-25'."""
    text = str(value or "").strip()
    return f"{text[:4]}-{text[4:6]}-{text[6:8]}" if re.fullmatch(r"\d{8}", text) else None


def parse_table(document: str) -> tuple[list[dict], int | None]:
    soup = BeautifulSoup(document, "html.parser")
    table = soup.select_one(".grp-jobfinder__table")
    if table is None:
        raise BoardUnavailable("BMW job finder no longer returns its vacancy table")
    counter = str(table.get("data-counter") or "")
    rows = []
    for wrapper in table.select(".grp-jobfinder__wrapper[data-job-id]"):
        cell = wrapper.select_one(".grp-jobfinder-cell-refno")
        if cell is None:
            continue
        rows.append({
            "job_id": str(wrapper["data-job-id"]).strip(),
            "title": str(cell.get("data-job-title") or "").strip(),
            "location": str(cell.get("data-job-location") or "").strip(),
            "entity": str(cell.get("data-job-legal-entity") or "").strip(),
            "field": str(cell.get("data-job-field") or "").strip(),
            "posted_at": _posted(cell.get("data-posting-date")),
        })
    return rows, int(counter) if counter.isdigit() else None


def parse_description(document: str) -> str:
    soup = BeautifulSoup(document, "html.parser")
    blocks = soup.select(".grp-jobdescription__content")
    text = "\n\n".join(block.get_text("\n", strip=True) for block in blocks)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _browser_get(page, path: str) -> str:
    _check_cancelled()
    result = page.evaluate(_FETCH, path)
    _check_cancelled()
    if result["status"] != 200:
        raise BoardUnavailable(f"BMW careers returned HTTP {result['status']}", status_code=result["status"])
    return result["text"]


def fetch(company: dict) -> list[dict]:
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except ImportError:
        raise BoardUnavailable(
            "BMW careers needs the browser runtime; install requirements.txt (Playwright)"
        ) from None

    records: list[dict] = []
    try:
        with sync_playwright() as runtime:
            # Installed Chrome by default; set IBM_BROWSER_CHANNEL= to use the
            # bundled Chromium (`python -m playwright install chromium`).
            channel = os.getenv("IBM_BROWSER_CHANNEL", "chrome").strip()
            browser = runtime.chromium.launch(headless=True, **({"channel": channel} if channel else {}))
            try:
                page = browser.new_page()
                page.goto(JOBS_PAGE, wait_until="domcontentloaded", timeout=45000)
                rows: dict[str, dict] = {}
                for block in range(MAX_BLOCKS):
                    found, total = parse_table(_browser_get(
                        page, f"{TABLE_PATH}?filterSearch=location_US&rowIndex={block * BLOCK}&blockCount={BLOCK}"))
                    before = len(rows)
                    for row in found:
                        rows.setdefault(row["job_id"], row)
                    if len(rows) == before or (total is not None and len(rows) >= total):
                        break
                for row in rows.values():
                    description = ""
                    if row["posted_at"] and within_window(row["posted_at"], MAX_LOOKBACK_HOURS):
                        try:
                            description = parse_description(
                                _browser_get(page, DETAIL_PATH.format(job_id=row["job_id"])))
                        except BoardUnavailable:
                            description = ""
                    records.append(make_job(
                        ats="bmw",
                        company=company["name"],
                        company_slug=company["slug"],
                        job_id=row["job_id"],
                        title=row["title"],
                        url=ORIGIN + DETAIL_PATH.format(job_id=row["job_id"]),
                        location=row["location"],
                        team=" · ".join(part for part in (row["entity"], row["field"]) if part),
                        posted_at=row["posted_at"],
                        description=description,
                    ))
            finally:
                browser.close()
    except PlaywrightError as error:
        raise BoardUnavailable(f"BMW careers browser read failed: {str(error).splitlines()[0]}") from error

    return records
