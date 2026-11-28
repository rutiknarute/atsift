"""Independent retrieval strategies for the same IBM public careers index."""
from __future__ import annotations

import logging
import os
import time
from contextlib import contextmanager

from scanner.ats import ibm
from scanner.http import BoardUnavailable, _check_cancelled

METHODS = ("hybrid", "v2", "v1", "countries", "browser", "auto", "combined")
COMBINED_METHODS = ("hybrid", "v2", "v1", "countries", "browser")
V1_PAGE_LIMIT = 1_000  # IBM clamps larger requests to 1,000.
V1_OVERLAP = 100
V1_MAX_PASSES = 3


class _Collection:
    def __init__(self, company):
        self.company = company
        self.documents = set()
        self.records = {}
        self.requests = 0
        self.initial_total = None

    def consume(self, document_id, source):
        if not isinstance(document_id, str) or not document_id or not isinstance(source, dict):
            raise BoardUnavailable("IBM returned an invalid search document")
        if document_id in self.documents:
            return
        record = ibm._record(self.company, source)
        self.documents.add(document_id)
        if record is not None:
            self.records.setdefault(record["uid"], record)

    def result(self, **details):
        return list(self.records.values()), {
            "initial_total": self.initial_total, "documents_read": len(self.documents),
            "unique_jobs": len(self.records), "api_requests": self.requests,
            "remaining": 0, **details,
        }


def _v2_page(collection, *, filters=(), request=None, aggs=None):
    query = {"must": list(filters)}
    if collection.documents:
        query["must_not"] = [{"ids": {"values": sorted(collection.documents)}}]
    body = {
        "appId": "careers", "scopes": ["careers2"], "query": {"bool": query},
        "size": 1 if aggs else ibm.RECONCILE_LIMIT, "from": 0,
        "lang": "zz", "localeSelector": {}, "_source": ibm.SOURCE_FIELDS,
    }
    if aggs:
        body["aggs"] = aggs
    payload = (request or ibm.fetch_json)(ibm.SEARCH_API, method="POST", json_body=body)
    collection.requests += 1
    try:
        hits = payload["hits"]
        total = ibm._count(hits["total"]["value"])
        batch = hits["hits"]
        complete = (payload["timed_out"] is False and ibm._count(payload["_shards"]["failed"]) == 0
                    and hits["total"]["relation"] == "eq")
    except (KeyError, TypeError):
        raise BoardUnavailable("IBM v2 search response shape changed") from None
    if not complete or not isinstance(batch, list) or total < len(batch) or (total and not batch):
        raise BoardUnavailable("IBM v2 could not confirm complete search coverage")
    if collection.initial_total is None:
        collection.initial_total = total
    return batch, total, payload


def _drain_v2(collection, *, filters=(), request=None):
    for _ in range(ibm.MAX_PAGES):
        batch, total, _payload = _v2_page(collection, filters=filters, request=request)
        if total == 0:
            return
        previous = len(collection.documents)
        for hit in batch:
            if not isinstance(hit, dict):
                raise BoardUnavailable("IBM v2 returned an invalid posting")
            collection.consume(hit.get("_id"), hit.get("_source"))
        if len(collection.documents) == previous:
            raise BoardUnavailable("IBM v2 ignored document exclusions")
    raise BoardUnavailable("IBM v2 exceeded its pagination safety limit")


def _read_v2(company, *, request=None):
    collection = _Collection(company)
    _drain_v2(collection, request=request)
    return collection.result()


def _read_countries(company):
    collection = _Collection(company)
    _batch, _total, payload = _v2_page(collection, aggs={
        "countries": {"terms": {"field": "field_keyword_05", "size": 1000}},
    })
    try:
        countries = payload["aggregations"]["countries"]
        buckets = countries["buckets"]
        exhaustive = (ibm._count(countries["sum_other_doc_count"]) == 0
                      and ibm._count(countries["doc_count_error_upper_bound"]) == 0)
    except (KeyError, TypeError):
        raise BoardUnavailable("IBM country facets response shape changed") from None
    if not exhaustive or not isinstance(buckets, list):
        raise BoardUnavailable("IBM country facets are incomplete")
    for bucket in buckets:
        if not isinstance(bucket, dict) or not isinstance(bucket.get("key"), str) or not bucket["key"]:
            raise BoardUnavailable("IBM returned an invalid country facet")
        _drain_v2(collection, filters=[{"term": {"field_keyword_05": bucket["key"]}}])
    # Include postings with no country, new countries, and anything added while
    # partitions were read. Never mistake the sum of facet counts for coverage.
    _drain_v2(collection)
    return collection.result(country_partitions=len(buckets))


def _bulk_page(collection, offset, size):
    payload = ibm.fetch_json(ibm.BASE, params={
        "scope": "careers2", "rmdt": "ALL", "appid": "careers", "sortby": "-dcdate",
        "fr": offset, "nr": size, "query": "", "cc": "us", "lang": "en", "sm": "false",
    })
    collection.requests += 1
    try:
        search = payload["resultset"]["searchresults"]
        total = ibm._count(search["totalresults"])
        batch = search["searchresultlist"]
    except (KeyError, TypeError):
        raise BoardUnavailable("IBM v1 search response shape changed") from None
    if not isinstance(batch, list):
        raise BoardUnavailable("IBM v1 returned an invalid posting list")
    if "startindex" in search and ibm._count(search["startindex"]) != offset:
        raise BoardUnavailable("IBM v1 ignored the requested offset")
    if total < len(batch) or (total and not batch):
        raise BoardUnavailable("IBM v1 returned inconsistent result counts")
    if collection.initial_total is None:
        collection.initial_total = total
    return batch, total


def _read_v1(company):
    collection = _Collection(company)
    for pass_index in range(V1_MAX_PASSES):
        offset = 0
        for _ in range(ibm.MAX_PAGES):
            batch, total = _bulk_page(collection, offset, V1_PAGE_LIMIT)
            for job in batch:
                if not isinstance(job, dict):
                    raise BoardUnavailable("IBM v1 returned a malformed posting")
                collection.consume(job.get("id"), {**job, **ibm._attributes(job)})
            if offset + len(batch) >= total:
                break
            # Overlap protects page boundaries from equal-date reordering.
            offset += max(1, len(batch) - min(V1_OVERLAP, len(batch) // 2))
        else:
            raise BoardUnavailable("IBM v1 exceeded its pagination safety limit")
        _probe, current_total = _bulk_page(collection, 0, 1)
        if len(collection.documents) == total == current_total:
            return collection.result(overlap_passes=pass_index + 1, count_checked=True)
    raise BoardUnavailable("IBM v1 could not reconcile its unique document count; retry or choose another method")


@contextmanager
def _browser_request():
    """Use normal Chrome page fetches; no challenge bypass or browser cookies exported."""
    try:
        from playwright.sync_api import sync_playwright, Error as PlaywrightError
    except ImportError:
        raise BoardUnavailable("IBM browser method needs Playwright; install requirements.txt and run with that Python") from None
    try:
        with sync_playwright() as runtime:
            # Prefer installed Chrome. On servers without Chrome, install the
            # matching Chromium with `python -m playwright install chromium`.
            channel = os.getenv("IBM_BROWSER_CHANNEL", "chrome").strip()
            browser = runtime.chromium.launch(headless=True, **({"channel": channel} if channel else {}))
            try:
                page = browser.new_page()
                page.goto("https://www.ibm.com/careers/search", wait_until="domcontentloaded", timeout=45000)

                def request(url, *, method="POST", json_body=None):
                    _check_cancelled()
                    for attempt in range(3):
                        response = page.evaluate("""async ({url, method, body}) => {
                            const r = await fetch(url, {method,
                                headers: {'Content-Type': 'application/json'},
                                body: JSON.stringify(body), signal: AbortSignal.timeout(20000)});
                            return {status: r.status, text: await r.text()};
                        }""", {"url": url, "method": method, "body": json_body})
                        _check_cancelled()
                        if response["status"] in (429, 500, 502, 503, 504) and attempt < 2:
                            # Same cancellation-aware wait as shared HTTP.
                            from scanner.http import _local
                            event = getattr(_local, "cancel_event", None)
                            if event is not None:
                                event.wait(0.4 * (attempt + 1))
                            else:
                                time.sleep(0.4 * (attempt + 1))
                            _check_cancelled()
                            continue
                        if response["status"] != 200:
                            raise BoardUnavailable(f"IBM browser search returned HTTP {response['status']}")
                        import json
                        try:
                            return json.loads(response["text"])
                        except ValueError:
                            raise BoardUnavailable("IBM browser search returned invalid JSON") from None
                    raise BoardUnavailable("IBM browser retries exhausted")
                yield request
            finally:
                browser.close()
    except PlaywrightError as error:
        raise BoardUnavailable(f"IBM browser method unavailable: {str(error).splitlines()[0]}") from error


def _read_browser(company):
    with _browser_request() as request:
        return _read_v2(company, request=request)


def _read_auto(company):
    errors = []
    for method in ("hybrid", "v1", "v2", "countries", "browser"):
        try:
            jobs, coverage = read_board({**company, "ibm_method": method})
            return jobs, {**coverage, "requested_method": "auto", "fallback_errors": errors}
        except BoardUnavailable as error:
            errors.append({"method": method, "error": str(error)})
            logging.getLogger(__name__).warning("IBM %s failed; trying next method: %s", method, error)
    raise BoardUnavailable("All IBM methods failed: " + "; ".join(f"{e['method']}: {e['error']}" for e in errors))


def _read_combined(company):
    """Run every IBM retrieval method and union their postings.

    Each method verifies its own complete read, so one success is enough for
    coverage; the others only add postings it may have missed.
    """
    records, runs, errors = {}, {}, []
    for method in COMBINED_METHODS:
        try:
            jobs, coverage = read_board({**company, "ibm_method": method})
        except BoardUnavailable as error:
            errors.append({"method": method, "error": str(error)})
            logging.getLogger(__name__).warning("IBM combined: %s failed: %s", method, error)
            continue
        before = len(records)
        for job in jobs:
            records.setdefault(job["uid"], job)
        runs[method] = {"unique_jobs": len(jobs), "added": len(records) - before,
                        "initial_total": coverage.get("initial_total")}
    if not runs:
        raise BoardUnavailable("All combined IBM methods failed: " + "; ".join(
            f"{e['method']}: {e['error']}" for e in errors))
    return list(records.values()), {
        "method": "combined", "unique_jobs": len(records), "remaining": 0,
        "initial_total": max((r["initial_total"] or 0) for r in runs.values()) or None,
        "methods": runs, "method_errors": errors,
    }


def read_board(company):
    method = str(company.get("ibm_method") or "hybrid")
    readers = {"combined": _read_combined, "hybrid": ibm._read_hybrid, "v2": _read_v2, "v1": _read_v1,
               "countries": _read_countries, "browser": _read_browser, "auto": _read_auto}
    if method not in readers:
        raise BoardUnavailable(f"Unknown IBM scan method: {method}")
    jobs, coverage = readers[method](company)
    for job in jobs:
        job["scan_method"] = coverage.get("method", method)
    return jobs, {"method": method, **coverage}
