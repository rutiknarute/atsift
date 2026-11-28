"""
One shared session with retry/backoff, plus error classification.

Thousands of companies are swept per scan, so a dead board must fail fast and
quietly rather than stalling the sweep or spamming the log.
"""

from __future__ import annotations

import threading
import time
import hashlib
import json
from collections import OrderedDict
from contextlib import contextmanager

from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from scanner.config import (
    REQUEST_TIMEOUT,
    REQUEST_CONNECT_TIMEOUT,
    RETRY_BACKOFF,
    RETRY_TOTAL,
    USER_AGENT,
)

_local = threading.local()
_missing_lock = threading.Lock()
_missing: OrderedDict[str, tuple[float, int]] = OrderedDict()
MISSING_TTL = 15 * 60

# --- Provider pacing --------------------------------------------------------
#
# Multi-tenant boards share one host (or one provider-wide limit) across
# thousands of companies, and they answer a fast sweep with HTTP 429 for every
# company at once. Each provider therefore gets one shared "lane": a
# concurrency cap, a minimum gap between request starts, and a provider-wide
# pause whenever it says "slow down". A throttled request waits and retries
# instead of marking the company's board as failed.
#
# (hostname suffix, lane, concurrent requests, seconds between starts,
#  extra status codes that mean "throttled" for this provider)
PROVIDER_LANES = (
    # Workday is the current scan bottleneck. Three in-flight requests with a
    # 0.4s launch gap raises throughput while retaining a shared provider lane
    # and the same bounded 429 backoff protection.
    ("myworkdayjobs.com", "workday", 3, 0.4, ()),
    ("myworkdaysite.com", "workday", 3, 0.4, ()),
    # Greenhouse escalates sustained 429s to 403/406 for the whole address; a
    # real board is 200 or 404, never those.
    ("boards-api.greenhouse.io", "greenhouse", 6, 0.1, (403, 406)),
    ("workable.com", "workable", 2, 0.5, ()),
    ("api.smartrecruiters.com", "smartrecruiters", 6, 0.1, ()),
)
# Measured 2026-11-26 from one address: 600 Greenhouse boards at 10 req/s,
# 120 Workable boards at 2 req/s and 300 SmartRecruiters boards at ~7 req/s
# all completed with no throttled response. An unpaced 48-worker sweep
# (~45 req/s to Greenhouse) had 4,426 of 6,426 Greenhouse boards and 2,243 of
# 3,067 Workable boards refused. Higher rates were not tested.
# Pause after the 1st, 2nd, 3rd... consecutive throttled response on a lane.
THROTTLE_COOLDOWNS = (5.0, 15.0, 30.0, 60.0)
# A provider asking for longer than this is left alone until a later scan.
MAX_RETRY_AFTER = 60.0


class _Lane:
    def __init__(self, slots: int | None, interval: float, throttle_codes=()):
        self.slots = threading.BoundedSemaphore(slots) if slots else None
        self.interval = interval
        self.throttle_codes = frozenset((429, *throttle_codes))
        self._lock = threading.Lock()
        self._next_at = 0.0
        self._strikes = 0
        self.requests = 0
        self.throttles = 0

    def reserve(self) -> float:
        """Claim the next start time; returns how long the caller must wait."""
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next_at)
            self._next_at = start + self.interval
            self.requests += 1
            return start - now

    def throttled(self, retry_after: float | None) -> float:
        """Pause the whole lane; returns the pause applied."""
        with self._lock:
            self._strikes = min(self._strikes + 1, len(THROTTLE_COOLDOWNS))
            self.throttles += 1
            pause = max(THROTTLE_COOLDOWNS[self._strikes - 1], retry_after or 0.0)
            self._next_at = max(self._next_at, time.monotonic() + pause)
            return pause

    def succeeded(self) -> None:
        with self._lock:
            self._strikes = 0


_lanes_lock = threading.Lock()
_lanes: dict[str, _Lane] = {}


def _lane_for(url: str) -> _Lane:
    host = (urlparse(url).hostname or "").lower()
    name, slots, interval, codes = host, None, 0.0, ()
    for suffix, lane, lane_slots, lane_interval, lane_codes in PROVIDER_LANES:
        if host == suffix or host.endswith("." + suffix):
            name, slots, interval, codes = lane, lane_slots, lane_interval, lane_codes
            break
    with _lanes_lock:
        found = _lanes.get(name)
        if found is None:
            # Unlisted hosts get an unpaced lane of their own: no cap and no
            # gap, but the same wait-and-retry on HTTP 429.
            found = _lanes[name] = _Lane(slots, interval, codes)
        return found


def _pause(seconds: float) -> None:
    """Sleep, waking immediately if the scan is cancelled."""
    if seconds <= 0:
        return
    event = getattr(_local, "cancel_event", None)
    if event is None:
        time.sleep(seconds)
    elif event.wait(seconds):
        raise ScanCancelled("scan cancelled")


def _retry_after_seconds(response) -> float | None:
    try:
        value = float(response.headers.get("Retry-After", ""))
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


class _PacedSession(requests.Session):
    def request(self, method, url, **kwargs):
        lane = _lane_for(url)
        if lane.slots is not None:
            while not lane.slots.acquire(timeout=0.2):
                _check_cancelled()
        try:
            for attempt in range(len(THROTTLE_COOLDOWNS) + 1):
                _pause(lane.reserve())
                _check_cancelled()
                response = super().request(method, url, **kwargs)
                if response.status_code not in lane.throttle_codes:
                    lane.succeeded()
                    return response
                retry_after = _retry_after_seconds(response)
                if retry_after is not None and retry_after > MAX_RETRY_AFTER:
                    return response
                lane.throttled(retry_after)
                if attempt == len(THROTTLE_COOLDOWNS):
                    return response
                response.close()
            return response
        finally:
            if lane.slots is not None:
                lane.slots.release()


class ScanCancelled(Exception):
    """Cooperative cancellation between requests and during retry waits."""


@contextmanager
def cancellation_scope(event):
    previous = getattr(_local, "cancel_event", None)
    _local.cancel_event = event
    try:
        yield
    finally:
        _local.cancel_event = previous


def _check_cancelled():
    event = getattr(_local, "cancel_event", None)
    if event is not None and event.is_set():
        raise ScanCancelled("scan cancelled")


class _CancellableRetry(Retry):
    def sleep(self, response=None):
        delay = self.get_retry_after(response) if response is not None and self.respect_retry_after_header else None
        delay = delay if delay is not None else self.get_backoff_time()
        # Long Retry-After responses should release a scan worker instead of
        # holding it for hours. Leave the provider alone until a later scan.
        if delay > 30:
            raise BoardUnavailable("provider requested a long retry delay")
        event = getattr(_local, "cancel_event", None)
        if event is None:
            time.sleep(delay)
        elif event.wait(delay):
            raise ScanCancelled("scan cancelled")


def _request_key(url, *, method="GET", params=None, json_body=None, headers=None):
    # The same endpoint may serve different boards/pages by query or body,
    # and an HTML response can differ from an API response at the same URL.
    identity = json.dumps(
        [method.upper(), url, params, json_body, headers],
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _check_missing(key):
    _check_cancelled()
    with _missing_lock:
        expires, code = _missing.get(key, (0, 404))
        if expires > time.monotonic():
            raise BoardUnavailable(
                f"endpoint recently returned {code}", status_code=code
            )
        _missing.pop(key, None)


def _remember_missing(key, status_code):
    with _missing_lock:
        _missing[key] = (time.monotonic() + MISSING_TTL, status_code)
        _missing.move_to_end(key)
        while len(_missing) > 8192:
            _missing.popitem(last=False)



def build_session() -> requests.Session:
    session = _PacedSession()

    retry = _CancellableRetry(
        total=RETRY_TOTAL,
        connect=RETRY_TOTAL,
        read=RETRY_TOTAL,
        status=RETRY_TOTAL,
        backoff_factor=RETRY_BACKOFF,
        # 429 is handled by the provider lane, which pauses the whole provider
        # instead of retrying one request a fraction of a second later.
        status_forcelist=(500, 502, 503, 504),
        allowed_methods=frozenset(["GET", "POST"]),
        raise_on_status=False,
    )

    adapter = HTTPAdapter(
        max_retries=retry,
        pool_connections=32,
        pool_maxsize=32,
    )

    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        }
    )

    return session


def get_session() -> requests.Session:
    """A session per worker thread — requests.Session is not thread-safe."""

    session = getattr(_local, "session", None)

    if session is None:
        session = build_session()
        _local.session = session

    return session


class BoardUnavailable(Exception):
    """The board answered, but not with usable job data."""

    def __init__(self, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def fetch_json(
    url: str,
    *,
    method: str = "GET",
    params: dict | None = None,
    json_body: dict | None = None,
    headers: dict | None = None,
    timeout: int = REQUEST_TIMEOUT,
):
    """
    Fetch and decode JSON, or raise BoardUnavailable.

    A 404 means the board slug is wrong or retired — extremely common across a
    17k catalog, and not worth a retry or a stack trace.
    """

    key = _request_key(
        url, method=method, params=params, json_body=json_body, headers=headers
    )
    _check_missing(key)
    session = get_session()

    try:
        response = session.request(
            method,
            url,
            params=params,
            json=json_body,
            headers=headers,
            timeout=(REQUEST_CONNECT_TIMEOUT, timeout) if isinstance(timeout, (int, float)) else timeout,
        )
    except requests.RequestException as error:
        raise BoardUnavailable(f"request failed: {error}") from error

    _check_cancelled()
    if response.status_code in (404, 410):
        _remember_missing(key, response.status_code)
        raise BoardUnavailable(
            f"board not found ({response.status_code})",
            status_code=response.status_code,
        )

    if response.status_code >= 400:
        raise BoardUnavailable(f"http {response.status_code}", status_code=response.status_code)

    try:
        return response.json()
    except ValueError as error:
        raise BoardUnavailable("response was not JSON") from error


def fetch_text(
    url: str,
    *,
    params: dict | None = None,
    headers: dict | None = None,
    timeout: int = REQUEST_TIMEOUT,
) -> str:
    """Fetch a public HTML page with the same retry/error policy as JSON."""

    key = _request_key(url, params=params, headers=headers)
    _check_missing(key)
    session = get_session()

    try:
        response = session.get(
            url,
            params=params,
            headers=headers,
            timeout=(REQUEST_CONNECT_TIMEOUT, timeout) if isinstance(timeout, (int, float)) else timeout,
        )
    except requests.RequestException as error:
        raise BoardUnavailable(f"request failed: {error}") from error

    _check_cancelled()
    if response.status_code in (404, 410):
        _remember_missing(key, response.status_code)
        raise BoardUnavailable(
            f"board not found ({response.status_code})",
            status_code=response.status_code,
        )

    if response.status_code >= 400:
        raise BoardUnavailable(f"http {response.status_code}", status_code=response.status_code)

    return response.text
