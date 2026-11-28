"""Board health: what each board did on its last scan, and for how long.

Every scan records one outcome per board it read:

    ok      the board answered with at least one posting
    empty   the board answered with none
    failed  the board could not be read (with the reason)

Outcomes are kept per board across scans in data/board_health.json, so the
dashboard can show which boards work, which fail and why, and which have been
empty or failing for weeks, without anyone having to notice an error first.
A board keeps the date its current streak began: "empty since 3 November"
needs the history, not just the last scan.
"""

from __future__ import annotations

import threading

from scanner.config import DATA_DIR
from scanner.dates import iso
from scanner.jsonio import read_json, write_json

HEALTH_PATH = DATA_DIR / "board_health.json"
_lock = threading.Lock()
_pending: dict[str, dict] = {}


def board_key(company: dict) -> str:
    return f"{str(company.get('ats') or '').lower()}:{str(company.get('slug') or '').strip().casefold()}"


def begin() -> None:
    """Start collecting a new scan's outcomes."""
    with _lock:
        _pending.clear()


def record(company: dict, outcome: str, *, jobs: int = 0, error: str = "") -> None:
    """Note one board's result for the scan in progress."""
    with _lock:
        _pending[board_key(company)] = {
            "name": str(company.get("name") or company.get("slug") or "Unknown"),
            "ats": str(company.get("ats") or ""),
            "slug": str(company.get("slug") or ""),
            "outcome": outcome,
            "jobs": int(jobs),
            "error": str(error)[:240],
        }


def commit(dataset: str) -> None:
    """Fold the finished scan's outcomes into the stored history."""
    with _lock:
        results = dict(_pending)
        _pending.clear()
        if not results:
            return
        stored = read_json(HEALTH_PATH, {})
        boards = stored.get("boards") if isinstance(stored, dict) else None
        boards = boards if isinstance(boards, dict) else {}
        now = iso()
        for key, result in results.items():
            previous = boards.get(key) if isinstance(boards.get(key), dict) else {}
            same_streak = previous.get("outcome") == result["outcome"]
            boards[key] = {
                "name": result["name"],
                "ats": result["ats"],
                "slug": result["slug"],
                "dataset": dataset,
                "outcome": result["outcome"],
                "jobs": result["jobs"],
                "error": result["error"],
                "checked_at": now,
                # When the current run of identical outcomes began.
                "since": previous.get("since", now) if same_streak else now,
                "streak": (int(previous.get("streak") or 0) + 1) if same_streak else 1,
                "checks": int(previous.get("checks") or 0) + 1,
                "last_ok_at": now if result["outcome"] == "ok" else previous.get("last_ok_at"),
            }
        write_json(HEALTH_PATH, {"updated_at": now, "boards": boards})


def snapshot(current_boards: dict[str, str] | None = None) -> dict:
    """
    The stored history, optionally limited to boards still in a catalog.

    ``current_boards`` maps board key -> catalog id for every board that is
    scannable today; boards removed from the catalogs since their last scan
    are left out, and the catalog shown is the one the board is in now.
    """
    stored = read_json(HEALTH_PATH, {})
    boards = stored.get("boards") if isinstance(stored, dict) else None
    rows = []
    for key, board in (boards if isinstance(boards, dict) else {}).items():
        if not isinstance(board, dict):
            continue
        if current_boards is not None:
            if key not in current_boards:
                continue
            board = {**board, "dataset": current_boards[key]}
        rows.append({"key": key, **board})
    return {"updated_at": stored.get("updated_at") if isinstance(stored, dict) else None, "boards": rows}
