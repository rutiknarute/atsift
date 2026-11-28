"""
The sweep.

Each posting is carried all the way through on its own:

    fetch board  →  boolean search  →  time window  →  location  →  JD  →  LLM

and is listed the moment it clears. Nothing waits for the whole catalog. The
order still matters for cost — each step only sees what survived the last — but
it is a pipeline per posting, not a phase across all of them, so the first
results land seconds into a scan instead of after every board has been read.

Boards are read by a worker pool while a single screening thread drains the
queue behind them: the local model can only look at one posting at a time, so
fetching and screening overlap rather than queue up.

The chosen timeframe is applied here, at the source — not as a filter over
results afterwards. The window the user picked and the window the results were
drawn from are the same window, always.
"""

from __future__ import annotations

import math
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from queue import Full, Queue

from scanner import status
from scanner.analysis import fallback_analysis
from scanner.ats import (
    fetch_company,
    fetch_description,
    hydrate_job,
    needs_detail_fetch,
    needs_hydration,
)
from scanner import health
from scanner.boolean_search import ALL_CATEGORIES, title_categories
from scanner.companies import interleave_by_provider, load_companies, resolve_dataset
from scanner.config import (
    COMPANY_DATASETS,
    DEFAULT_LOOKBACK_HOURS,
    MAX_LOOKBACK_HOURS,
    MAX_WORKERS,
)
from scanner.dates import within_window
from scanner.http import BoardUnavailable, cancellation_scope
from scanner.regions import in_region
from scanner.locations import job_has_confirmed_us_location, screen_location
from scanner.store import (
    load_jobs,
    save_jobs,
)

_scan_lock = threading.Lock()
_scan_thread: threading.Thread | None = None

# Screening runs one posting at a time. Publishing on this cadence lets the
# dashboard fill in as the model works, instead of rewriting the store for
# every single posting.
PUBLISH_EVERY_SECONDS = 3.0

_DONE = object()


def clamp_lookback(value) -> float:
    try:
        hours = float(value)
    except (TypeError, ValueError):
        return float(DEFAULT_LOOKBACK_HOURS)

    if not math.isfinite(hours) or hours <= 0:
        return float(DEFAULT_LOOKBACK_HOURS)

    return float(min(hours, MAX_LOOKBACK_HOURS))


def _scan_company(company: dict, lookback_hours: float, categories: list[str]):
    """Fetch one board and keep only what passes search + window."""

    try:
        jobs = fetch_company(company)
    except BoardUnavailable as error:
        status.record_board_error(company, error)
        health.record(company, "failed", error=str(error))
        return []
    except Exception as error:
        # One malformed board must never take down the sweep.
        status.record_board_error(company, error)
        health.record(company, "failed", error=str(error))
        return []

    health.record(company, "ok" if jobs else "empty", jobs=len(jobs))

    if jobs:
        status.bump("boards_with_jobs")

    kept = []
    region_cities = company.get("region_cities")

    for job in jobs:
        if status.cancelled():
            break
        matched = title_categories(job.get("title"), categories)

        if not matched:
            continue

        status.bump("title_matches")

        # Avoid detail requests for roles already known to be outside the US.
        if (job.get("location_verdict") or screen_location(job.get("location"))) == "NON_US":
            status.bump("non_us_jobs")
            continue

        if needs_hydration(job.get("ats")):
            try:
                job = hydrate_job(job)
            except Exception:
                # A posting removed between the list and detail requests must
                # not discard the rest of its company board.
                continue

            if not isinstance(job, dict):
                continue

        # A region catalog keeps only postings in its cities. Checked after
        # hydration, because some boards only state the location on the
        # posting's own page.
        if region_cities and not in_region(job.get("location"), region_cities):
            continue

        if not within_window(job.get("posted_at"), lookback_hours):
            continue

        status.bump("date_matches")

        job["categories"] = matched
        kept.append(job)

    return kept


def _prepare_company(
    company: dict,
    lookback_hours: float,
    categories: list[str],
) -> list[dict]:
    """
    One board, taken as far as it can go without the model.

    Location screening and the JD fetch happen here, inside the worker pool,
    so a posting reaches the screening queue ready to be read — and so the
    slow part of a board's work overlaps with every other board's.
    """

    ready = []

    for job in _scan_company(company, lookback_hours, categories):
        verdict = job.get("location_verdict") or screen_location(job.get("location"))

        if verdict == "NON_US":
            continue

        job["location_verdict"] = verdict

        if needs_detail_fetch(job.get("ats")) and not job.get("description"):
            try:
                job["description"] = fetch_description(job) or ""
            except Exception:
                job["description"] = ""

        ready.append(job)

    return ready


def _prepare_cancellable(company, lookback_hours, categories):
    with cancellation_scope(status.cancel_event):
        return _prepare_company(company, lookback_hours, categories)


def run_scan(
    *,
    lookback_hours: float = DEFAULT_LOOKBACK_HOURS,
    dataset: str = "core",
    categories: list[str] | None = None,
    analysis_mode: str = "fast",
    background: bool = False,
    _preserve_cancel: bool = False,
) -> dict:
    """
    Run one full sweep. Returns the result summary.

    ``background`` is the refresh that starts by itself when the dashboard
    opens. While it runs, postings from the previous scan of the same catalog
    stay published alongside the new ones, so the list the user is reading
    never empties; the finished scan then replaces them with what it found.
    """

    lookback_hours = clamp_lookback(lookback_hours)
    dataset = resolve_dataset(dataset)
    wanted = [c for c in (categories or ALL_CATEGORIES) if c in ALL_CATEGORIES]
    wanted = wanted or list(ALL_CATEGORIES)

    companies = interleave_by_provider(load_companies(dataset))
    region_cities = COMPANY_DATASETS.get(dataset, {}).get("region_cities")
    if region_cities:
        companies = [{**company, "region_cities": region_cities} for company in companies]

    status.start(
        lookback_hours=lookback_hours,
        dataset=dataset,
        companies_total=len(companies),
        reset_cancel=not _preserve_cancel,
    )

    health.begin()
    # Screening is rule-based only; "fast" is the one mode there is.
    status.update(analysis_mode="fast", background=bool(background))
    previous: list[dict] = []
    if background:
        stored = load_jobs()
        if stored.get("dataset") == dataset and isinstance(stored.get("jobs"), list):
            previous = [job for job in stored["jobs"] if isinstance(job, dict) and job.get("uid")]
    listed: list[dict] = []
    queue: Queue = Queue(maxsize=max(64, MAX_WORKERS * 4))
    listed_lock = threading.Lock()

    def screen_queued() -> None:
        """
        Read, screen and list one posting at a time.

        A single thread, because the local model is a single resource. It runs
        for the whole scan, so screening a posting overlaps with fetching the
        boards that come after it.
        """

        published_at = 0.0

        while True:
            job = queue.get()

            if job is _DONE:
                return

            # On cancel, keep draining so the producer never blocks on a full
            # queue, but stop spending the model on work nobody asked for.
            if status.cancelled():
                continue

            if job.get("description"):
                job["analysis"] = fallback_analysis(job)

            # A US-only product cannot list an unresolved location.
            if not job_has_confirmed_us_location(job):
                continue

            with listed_lock:
                listed.append(job)
                match_count = len(listed)

            status.update(matches=match_count)

            now = time.monotonic()

            if now - published_at >= PUBLISH_EVERY_SECONDS:
                published_at = now
                with listed_lock:
                    fresh_uids = {item.get("uid") for item in listed}
                    snapshot = sorted(
                        listed + [item for item in previous if item["uid"] not in fresh_uids],
                        key=_age_key,
                    )
                save_jobs(
                    snapshot,
                    lookback_hours=lookback_hours,
                    dataset=dataset,
                )

    screening_errors: list[Exception] = []

    def guarded_screen():
        try:
            screen_queued()
        except Exception as error:
            screening_errors.append(error)
            status.request_cancel()

    screener = threading.Thread(
        target=guarded_screen,
        daemon=True,
        name="job-screening",
    )
    screener.start()

    try:
        seen: set = set()

        try:
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
                remaining = iter(companies)
                futures = set()

                def fill_workers():
                    while len(futures) < MAX_WORKERS * 2 and not status.cancelled():
                        company = next(remaining, None)
                        if company is None:
                            break
                        futures.add(pool.submit(_prepare_cancellable, company, lookback_hours, wanted))

                fill_workers()
                while futures and not status.cancelled():
                    completed, futures = wait(futures, timeout=0.2, return_when=FIRST_COMPLETED)
                    for future in completed:
                        status.bump("companies_done")
                        try:
                            found = future.result() or []
                        except Exception:
                            found = []
                        for job in found:
                            uid = job.get("uid")
                            if not uid or uid in seen or status.cancelled():
                                continue
                            seen.add(uid)
                            status.bump("jobs_found")
                            while not status.cancelled():
                                if not screener.is_alive():
                                    raise RuntimeError("Job screening stopped unexpectedly")
                                try:
                                    queue.put(job, timeout=0.2)
                                    break
                                except Full:
                                    continue
                    fill_workers()
                for future in futures:
                    future.cancel()
        finally:
            if not status.cancelled():
                status.update(phase="screening", message="Boards checked. Finishing queued job screening…")
            # Always release the screening thread, even on cancel or failure,
            # and let it finish the postings already queued.
            while screener.is_alive():
                try:
                    queue.put(_DONE, timeout=0.2)
                    break
                except Full:
                    continue
            screener.join()

        if screening_errors:
            raise RuntimeError(f"Job screening failed: {screening_errors[0]}") from screening_errors[0]
        if (dataset == "ibm" or dataset.startswith("ibm_")) and not status.cancelled() and status.snapshot().get("board_errors"):
            raise RuntimeError("IBM's complete board could not be verified. Retry the scan.")

        with listed_lock:
            final = _confirmed(list(listed))

        save_jobs(final, lookback_hours=lookback_hours, dataset=dataset)
        # A stopped scan still learned about the boards it reached.
        health.commit(dataset)

        status.update(matches=len(final))
        cancelled = status.cancelled()
        status.finish(
            message=(
                f"Scan stopped. Kept {len(final)} confirmed roles."
                if cancelled
                else f"Found {len(final)} matching roles."
            )
        )

        return _summary(
            final,
            lookback_hours,
            dataset,
            cancelled=cancelled,
        )

    except Exception as error:
        status.finish(message="Scan failed.", error=str(error))
        raise


def _age_key(job: dict) -> float:
    age = job.get("age_hours")
    return age if age is not None else math.inf


def _confirmed(
    matches: list[dict],
    *,
    pending: set | None = None,
) -> list[dict]:
    """
    The publishable view of a scan: analysed, US-confirmed, freshest first.

    ``pending`` holds the uids still queued for the model. Those are withheld
    rather than given a fallback record, so a posting appears once its own JD
    has actually been read — never as a placeholder that changes verdict a
    moment later.
    """

    queued = pending or set()
    ready = [
        job for job in matches if job.get("uid") not in queued
    ]

    # Every posting with a description carries the rule-based review.
    for job in ready:
        if (
            job.get("description")
            and not isinstance(job.get("analysis"), dict)
        ):
            job["analysis"] = fallback_analysis(job)

    # A US-only product cannot return unresolved ambiguous locations.
    # Structured US locations survive without analysis; ambiguous ones
    # require an explicit YES from the model.
    confirmed = [
        job for job in ready if job_has_confirmed_us_location(job)
    ]
    confirmed.sort(key=_age_key)

    return confirmed


def _summary(jobs, lookback_hours, dataset, *, cancelled: bool = False) -> dict:
    summary = {
        "count": len(jobs),
        "lookback_hours": lookback_hours,
        "dataset": dataset,
        "cancelled": cancelled,
    }
    summary.update({
        key: status.snapshot().get(key, 0)
        for key in (
            "boards_with_jobs",
            "board_errors",
            "title_matches",
            "non_us_jobs",
            "date_matches",
        )
    })
    return summary


def start_scan_thread(**kwargs) -> bool:
    """Start a scan in the background. False when one is already running."""

    global _scan_thread

    with _scan_lock:
        if _scan_thread is not None and _scan_thread.is_alive():
            return False

        # Mark it running here, synchronously. The caller gets the status back
        # in the same response, and a UI that polls immediately never sees a
        # stale "idle" for a scan that has in fact started.
        status.cancel_event.clear()
        status.update(
            state="running",
            phase="starting",
            message="Starting scan…",
            error=None,
            finished_at=None,
        )

        def target():
            try:
                run_scan(**kwargs, _preserve_cancel=True)
            except Exception as error:
                status.finish(message="Scan failed.", error=str(error))

        _scan_thread = threading.Thread(
            target=target,
            name="scan",
            daemon=True,
        )
        try:
            _scan_thread.start()
        except RuntimeError as error:
            status.finish(message="Could not start scan.", error=str(error))
            raise

        return True
