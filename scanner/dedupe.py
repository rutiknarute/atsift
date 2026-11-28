"""Merge postings that are the same job listed more than once.

Three things make one job appear twice:

- the same board catalogued under two company names (Square and Block share
  one Greenhouse board), which gives different ids for the same URL;
- a company reposting a role, which gives a new id and date for the same
  title and location;
- one posting syndicated to two boards of the same employer.

Postings are grouped when they share a URL, or a title + location + identical
description (whatever company name each copy carries). Title and location
alone never merge: large employers post many distinct openings under one title. Each group collapses to its
most recently posted member, which records how many copies it replaced and
which other company names carried it, so nothing is hidden silently.
"""

from __future__ import annotations

import hashlib
import re
from urllib.parse import urlsplit

_NON_WORD = re.compile(r"[^a-z0-9]+")
# Tracking parameters and trailing slashes are not part of a posting's identity.
_COMPANY_NOISE = re.compile(
    r"\b(?:inc|llc|ltd|corp|corporation|co|company|group|holdings|technologies|the)\b"
)
MIN_DESCRIPTION_CHARS = 300


def _key(value) -> str:
    return _NON_WORD.sub(" ", str(value or "").casefold()).strip()


def _company_key(value) -> str:
    return " ".join(_COMPANY_NOISE.sub(" ", _key(value)).split())


# Query parameters that say where a click came from, not which job it is.
_TRACKING = re.compile(r"^(?:utm_\w+|gh_src|source|src|ref|referrer|lever-source|trk|trackingid)$", re.IGNORECASE)


def _url_key(value) -> str:
    parts = urlsplit(str(value or "").strip())
    if not parts.netloc:
        return ""
    host = parts.netloc.casefold().removeprefix("www.")
    # The query stays: many boards identify the job there (IBM: ?jobId=147101).
    query = "&".join(sorted(
        pair for pair in parts.query.split("&")
        if pair and not _TRACKING.match(pair.split("=", 1)[0])
    ))
    return f"{host}{parts.path.rstrip('/').casefold()}?{query.casefold()}"


def _description_key(value) -> str:
    text = _key(value)
    if len(text) < MIN_DESCRIPTION_CHARS:
        return ""
    return hashlib.sha1(text[:4000].encode()).hexdigest()


def _signatures(job: dict) -> list[tuple]:
    title, location = _key(job.get("title")), _key(job.get("location"))
    signatures = []
    url = _url_key(job.get("url"))
    if url:
        signatures.append(("url", url))
    # Title and location alone are not enough: a large employer posts many
    # different openings as "Software Engineer III, Bentonville". The
    # description has to be identical too.
    description = _description_key(job.get("description"))
    if title and description:
        signatures.append(("text", title, location, description))
    return signatures


def _freshness(job: dict) -> tuple:
    # Newest posting wins; among equals, the one with a description, then the
    # one the user already applied to so that state is never lost.
    age = job.get("age_hours")
    return (
        age if isinstance(age, (int, float)) else float("inf"),
        0 if job.get("description") else 1,
        0 if job.get("viewed") else 1,
    )


def merge_duplicates(jobs: list[dict]) -> list[dict]:
    """Collapse duplicate postings, keeping the input order of the survivors."""

    parent = list(range(len(jobs)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    first_with: dict[tuple, int] = {}
    for index, job in enumerate(jobs):
        for signature in _signatures(job):
            other = first_with.setdefault(signature, index)
            if other != index:
                parent[find(index)] = find(other)

    groups: dict[int, list[int]] = {}
    for index in range(len(jobs)):
        groups.setdefault(find(index), []).append(index)

    merged = []
    for members in groups.values():
        winner_index = min(members, key=lambda index: (_freshness(jobs[index]), index))
        if len(members) == 1:
            merged.append((winner_index, jobs[winner_index]))
            continue
        winner = dict(jobs[winner_index])
        others = [jobs[index] for index in members if index != winner_index]
        winner["duplicate_count"] = len(others)
        winner["also_listed_as"] = sorted({
            str(other.get("company") or "").strip()
            for other in others
            if _company_key(other.get("company")) != _company_key(winner.get("company"))
            and str(other.get("company") or "").strip()
        })
        winner["duplicate_uids"] = [other.get("uid") for other in others if other.get("uid")]
        # Applied to any copy means applied to the job.
        winner["viewed"] = bool(winner.get("viewed")) or any(other.get("viewed") for other in others)
        merged.append((winner_index, winner))

    merged.sort(key=lambda item: item[0])
    return [job for _index, job in merged]
