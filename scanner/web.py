"""
The Flask app and its routes.

Thin by design: parse the request, call into the scanner, shape the response.
"""

from __future__ import annotations

import time
import math
import hmac
import hashlib
from functools import lru_cache, wraps
from pathlib import Path

from flask import Flask, jsonify, request

from scanner import status
from scanner import health as board_history
from scanner.analysis import normalize_job_analysis
from scanner.dedupe import merge_duplicates
from scanner.boolean_search import ALL_CATEGORIES, ROLE_CATEGORY_LABELS
from scanner.companies import dataset_summary, load_companies
from scanner.ats import SUPPORTED_ATS, smartrecruiters
from scanner.config import (
    COMPANY_DATASETS,
    COMPANY_DATASET_PATHS,
    VIEWED_JOBS_PATH,
    BRANDFETCH_LOGO_CACHE_PATH,
    JOBS_STORE_PATH,
    DEFAULT_LOOKBACK_HOURS,
    LOOKBACK_OPTIONS,
    MAX_LOOKBACK_HOURS,
    SCANNER_API_TOKEN,
)
from scanner.scan import clamp_lookback, start_scan_thread

_STARTED_AT = time.time()
_SOURCE_DIR = Path(__file__).resolve().parent


def _source_mtime() -> float:
    """Newest modification time across the scanner package."""
    return _source_mtime_bucket(int(time.monotonic() // 5))


@lru_cache(maxsize=1)
def _source_mtime_bucket(bucket: int) -> float:

    try:
        return max(p.stat().st_mtime for p in _SOURCE_DIR.rglob("*.py"))
    except (OSError, ValueError):
        return 0.0
from scanner.dates import age_hours
from scanner.locations import job_has_confirmed_us_location
from scanner.logos import prepare_job_logos
from scanner.store import load_jobs, load_viewed, mark_viewed


def _file_signature(path) -> tuple:
    try:
        stat = path.stat()
        return (str(path), stat.st_mtime_ns, stat.st_size, stat.st_ino)
    except FileNotFoundError:
        return (str(path), 0, 0, 0)


@lru_cache(maxsize=2)
def _catalog_metadata(signature: tuple) -> dict:
    datasets = dataset_summary()
    return {
        'datasets': datasets,
        'catalog_total': len({
            (company['ats'], company['slug'].casefold())
            for dataset in datasets for company in load_companies(dataset['id'])
        }),
    }


@lru_cache(maxsize=2)
def _normalized_store(signature: tuple) -> dict:
    """Normalize descriptions once per atomic store revision, not every poll."""
    stored = load_jobs()
    raw = stored.get("jobs")
    records = raw if isinstance(raw, list) else []
    records = [normalize_job_analysis(dict(job)) for job in records if isinstance(job, dict)]
    return {**stored, "jobs": records}


def require_token(view):
    """Bearer auth, active only when a token is configured."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        if not SCANNER_API_TOKEN:
            return view(*args, **kwargs)

        header = request.headers.get("Authorization", "")
        supplied = header[7:].strip() if header.startswith("Bearer ") else ""

        if not hmac.compare_digest(supplied, SCANNER_API_TOKEN):
            return jsonify({"error": "unauthorized"}), 401

        return view(*args, **kwargs)

    return wrapper


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 32 * 1024

    status.load_persisted()

    @app.after_request
    def cors(response):
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Headers"] = (
            "Content-Type, Authorization"
        )
        response.headers["Access-Control-Allow-Methods"] = (
            "GET, POST, OPTIONS"
        )

        return response

    @app.route("/api/<path:_any>", methods=["OPTIONS"])
    def preflight(_any):
        return ("", 204)

    @app.get("/api/health")
    def health():
        return jsonify(
            {
                "ok": True,
                "scanning": status.is_running(),
                # Rule-based screening only; there is no model to report.
                "analysis_enabled": False,
                "started_at": _STARTED_AT,
                "source_changed_at": _source_mtime(),
                # True when the code on disk is newer than the process running
                # it. Python imports once, so an edited adapter does nothing
                # until a restart — and the only symptom is wrong output, which
                # is indistinguishable from a bug in the new code. Twice now
                # that has meant silently publishing broken apply links.
                "stale": _source_mtime() > _STARTED_AT,
            }
        )

    @app.get("/api/meta")
    @require_token
    def meta():
        signature = tuple(
            (key, _file_signature(COMPANY_DATASET_PATHS[key]), config['label'], config.get('description'))
            for key, config in COMPANY_DATASETS.items() if config.get('selectable', True)
        )
        return jsonify(
            {
                "categories": [
                    {"id": c, "label": ROLE_CATEGORY_LABELS[c]}
                    for c in ALL_CATEGORIES
                ],
                **_catalog_metadata(signature),
                "adapter_count": len(SUPPORTED_ATS),
                "lookback_options": LOOKBACK_OPTIONS,
                "default_lookback_hours": DEFAULT_LOOKBACK_HOURS,
                "max_lookback_hours": MAX_LOOKBACK_HOURS,
            }
        )

    @app.get("/api/status")
    @require_token
    def scan_status():
        return jsonify(status.snapshot())

    @app.get("/api/jobs")
    @require_token
    def jobs():
        signature = _file_signature(JOBS_STORE_PATH)
        # Store writes, Apply clicks, logo updates and filters invalidate the
        # response immediately. A 30-second age tick refreshes unchanged jobs.
        revision = (signature, _file_signature(VIEWED_JOBS_PATH),
                    _file_signature(BRANDFETCH_LOGO_CACHE_PATH),
                    request.query_string, int(time.time() // 30))
        etag = hashlib.sha256(repr(revision).encode()).hexdigest()
        if request.if_none_match.contains(etag):
            response = app.response_class(status=304)
            response.set_etag(etag)
            response.headers['Cache-Control'] = 'private, no-cache'
            return response
        stored = _normalized_store(signature)
        viewed = load_viewed()
        records = [dict(job) for job in stored.get("jobs", [])]

        # Older stores may contain SmartRecruiters API refs as their job URL.
        # Repair them at read time so users get a clickable public posting
        # immediately, without needing to wait for another full scan.
        for job in records:
            if job.get("ats") == "smartrecruiters":
                job["url"] = smartrecruiters.posting_url(job)

        # Ages in the store reflect scan time. Recompute them at request time
        # so a posting naturally ages out of the selected window. Old stored
        # analyses are also repaired from their retained JD text, so a prompt
        # upgrade fixes current results without waiting for another scan.
        for job in records:
            job["age_hours"] = age_hours(job.get("posted_at"))

        records = [
            job for job in records if job_has_confirmed_us_location(job)
        ]

        # An explicit narrower window filters the stored results without a
        # re-scan. With no query, preserve the window that produced the store.
        requested = request.args.get("lookback_hours")
        effective_window = (
            requested
            if requested is not None
            else stored.get("lookback_hours")
        )

        if effective_window is not None:
            hours = clamp_lookback(effective_window)
            records = [
                job
                for job in records
                if job.get("age_hours") is not None
                and job["age_hours"] <= hours
            ]

        category = request.args.get("category")

        if category:
            records = [
                job for job in records if category in (job.get("categories") or [])
            ]

        for job in records:
            job["viewed"] = job.get("uid") in viewed

        # After the window, category and applied state are settled: one card
        # per job, however many boards or reposts carried it.
        listed = len(records)
        records = merge_duplicates(records)

        prepare_job_logos(records)

        response = jsonify(
            {
                "jobs": records,
                "count": len(records),
                "duplicates_merged": listed - len(records),
                "scanned_at": stored.get("scanned_at"),
                "lookback_hours": stored.get("lookback_hours"),
                "dataset": stored.get("dataset"),
            }
        )
        response.set_etag(etag)
        response.headers['Cache-Control'] = 'private, no-cache'
        return response

    @app.get("/api/boards/health")
    @require_token
    def board_health():
        # Only boards still in a scannable catalog, shown under the catalog
        # they are in today.
        current = {
            board_history.board_key(company): entry["id"]
            for entry in dataset_summary()
            for company in load_companies(entry["id"])
        }
        report = board_history.snapshot(current)
        return jsonify({**report, "catalogs": dataset_summary()})

    @app.post("/api/scan")
    @require_token
    def scan():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "request body must be a JSON object"}), 400
        dataset = payload.get("dataset", "core")
        if not isinstance(dataset, str) or dataset not in COMPANY_DATASETS or dataset == "plus":
            return jsonify({"error": "unknown or unsupported scan catalog"}), 400
        # Kept as a request field so existing clients keep working; rule-based
        # screening is the only mode.
        analysis_mode = payload.get("analysis_mode", "fast")
        if analysis_mode != "fast":
            return jsonify({"error": "analysis_mode must be fast; local AI screening was removed"}), 400
        categories = payload.get("categories")
        if categories is not None and (
            not isinstance(categories, list) or not categories
            or any(not isinstance(item, str) or item not in ALL_CATEGORIES for item in categories)
        ):
            return jsonify({"error": "categories must be a nonempty list of known role categories"}), 400
        try:
            hours = float(payload.get("lookback_hours", DEFAULT_LOOKBACK_HOURS))
        except (TypeError, ValueError):
            hours = math.nan
        if not math.isfinite(hours) or not 0 < hours <= MAX_LOOKBACK_HOURS:
            return jsonify({"error": f"lookback_hours must be between 0 and {MAX_LOOKBACK_HOURS}"}), 400

        # Scanning a catalog with no companies would publish an empty result
        # and wipe the jobs already on screen.
        if not load_companies(dataset):
            return jsonify({"error": "this catalog has no companies yet"}), 409

        started = start_scan_thread(
            lookback_hours=payload.get(
                "lookback_hours", DEFAULT_LOOKBACK_HOURS
            ),
            dataset=payload.get("dataset", "core"),
            categories=payload.get("categories"),
            analysis_mode=analysis_mode,
            background=payload.get("background") is True,
        )

        if not started:
            return jsonify({"error": "a scan is already running"}), 409

        return jsonify({"started": True, "status": status.snapshot()})

    @app.post("/api/scan/stop")
    @require_token
    def stop_scan():
        status.request_cancel()

        return jsonify({"stopping": True})

    @app.post("/api/jobs/viewed")
    @require_token
    def viewed():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "request body must be a JSON object"}), 400
        uid = str(payload.get("uid") or "").strip()

        if not uid or len(uid) > 1000:
            return jsonify({"error": "uid is required"}), 400

        return jsonify({"ok": True, "count": mark_viewed(uid)})

    return app
