"""
Merge a `name,ats,slug` list into the company catalogs.

Each row is routed by its board — the original six reusable platforms
(Ashby, Greenhouse, Lever, Rippling, SmartRecruiters, Workable) to
`companies_core_ats.csv`, larger enterprise multi-tenant platforms (Workday,
iCIMS, Oracle, Avature, SuccessFactors, Jibe) to
`companies_enterprise_ats.csv`, dedicated company-owned boards to
`companies_direct.csv`, and anything no adapter covers to
`companies_plus.csv` — so an unknown ATS is parked instead of silently
dropped. The hand-curated priority catalog and generated reference catalog are
not import targets. Rows already present under the same ats + slug are skipped,
matching how the catalogs were deduplicated in the first place. An optional
`source_url` column is preserved.

`--verify` extends that to the board itself: a row whose named board does not
answer is parked in "plus" too, rather than being re-homed onto whichever ATS
does answer. A company is filed where the list says it is, or it is filed as
unresolved — never quietly moved. This upholds the catalogs' promise that
every row was live-checked, so prefer it whenever the source is untrusted.

    python3 scripts/import_companies.py incoming.csv [more.csv ...]
    python3 scripts/import_companies.py --verify incoming.csv
    python3 scripts/import_companies.py --dry-run incoming.csv
"""

from __future__ import annotations

import csv
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from scanner.ats import fetch_company  # noqa: E402
from scanner.companies import dataset_for_ats  # noqa: E402
from scanner.config import COMPANY_DATASET_PATHS, MAX_WORKERS  # noqa: E402
from scanner.http import BoardUnavailable  # noqa: E402

FIELDS = ["name", "ats", "slug", "source_url"]


def board_resolves(row: dict) -> bool | None:
    """
    Does this company's named board answer at all?

    The real adapter does the asking, so a slug is checked exactly the way a
    scan would use it. An empty board still counts — a company with no open
    roles today is not a bad row. Only an explicit HTTP 404/410 condemns it. Transport errors and
    other failures return None and defer the import without evicting rows.

    One blind spot worth knowing: SmartRecruiters answers 200 with zero
    postings for any string, so a SmartRecruiters row with no open roles
    passes here without really having been proven.
    """

    try:
        fetch_company(row)
    except BoardUnavailable as error:
        return False if error.status_code in (404, 410) else None
    except Exception:
        # A transport hiccup is not evidence the board is gone; keep the row
        # where the list put it rather than condemning it on a flaky request.
        return None

    return True


def read_catalog(path: Path) -> list[dict]:
    if not path.exists():
        return []

    with open(path, newline="", encoding="utf-8") as handle:
        return [
            {field: str(row.get(field) or "").strip() for field in FIELDS}
            for row in csv.DictReader(handle)
        ]


def write_catalog(path: Path, rows: list[dict]) -> None:
    # The catalogs are grouped by ATS and sorted by name within the group, so
    # a merge stays reviewable as a diff instead of reordering the file.
    rows.sort(key=lambda row: (row["ats"], row["name"].casefold()))

    path.parent.mkdir(parents=True, exist_ok=True)

    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str]) -> int:
    dry_run = "--dry-run" in argv
    verify = "--verify" in argv
    sources = [Path(arg) for arg in argv if not arg.startswith("-")]

    if not sources:
        print(__doc__.strip())
        return 1

    incoming: list[dict] = []

    for source in sources:
        if not source.exists():
            print(f"No such file: {source}")
            return 1

        with open(source, newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                name = str(row.get("name") or "").strip()
                ats = str(row.get("ats") or "").strip().lower()
                slug = str(row.get("slug") or "").strip()

                source_url = str(row.get("source_url") or "").strip()

                if name and ats and slug:
                    incoming.append(
                        {
                            "name": name,
                            "ats": ats,
                            "slug": slug,
                            "source_url": source_url,
                        }
                    )

    catalogs = {
        dataset: read_catalog(path)
        for dataset, path in COMPANY_DATASET_PATHS.items()
    }
    # A slug is only unique per board, and the same company can legitimately
    # sit in two catalogs, so dedup is scoped to the catalog being written.
    seen = {
        dataset: {(row["ats"], row["slug"].casefold()) for row in rows}
        for dataset, rows in catalogs.items()
    }

    added: dict[str, list[dict]] = {dataset: [] for dataset in catalogs}
    unresolved: list[dict] = []
    evicted: list[tuple[str, dict]] = []
    plus_changed = False

    # Repair overlaps already present from older imports before processing new
    # rows.  The hidden ledger must never shadow a currently scannable board.
    scannable_keys = {
        (row["ats"], row["slug"].casefold())
        for dataset in ("core", "enterprise", "direct")
        for row in catalogs[dataset]
    }
    cleaned_plus = [
        row
        for row in catalogs["plus"]
        if (row["ats"], row["slug"].casefold()) not in scannable_keys
    ]
    if len(cleaned_plus) != len(catalogs["plus"]):
        catalogs["plus"] = cleaned_plus
        seen["plus"] = {
            (row["ats"], row["slug"].casefold()) for row in cleaned_plus
        }
        plus_changed = True
    skipped = 0

    resolves: dict[int, bool | None] = {}

    if verify:
        print(f"Verifying {len(incoming)} boards...")

        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            checked = pool.map(board_resolves, incoming)
            resolves = {id(row): ok for row, ok in zip(incoming, checked)}

    for row in incoming:
        dataset = dataset_for_ats(row["ats"])

        # A board that does not answer is parked, not re-homed: the row keeps
        # the ATS the list claimed, so the disagreement stays visible.
        key = (row["ats"], row["slug"].casefold())

        if verify and dataset != "plus" and resolves[id(row)] is None:
            # Timeouts, throttling, malformed responses and server errors are
            # inconclusive. Keep an existing catalog entry; defer new rows.
            print(f"  deferred: {row['name']} — verification inconclusive; retry later")
            skipped += 1
            continue

        if verify and dataset != "plus" and resolves[id(row)] is False:
            # A row already catalogued as scannable but now dead has to leave
            # that catalog, not merely gain a copy in "plus" — otherwise the
            # scan keeps requesting a slug we just proved is gone.
            if key in seen[dataset]:
                catalogs[dataset] = [
                    kept
                    for kept in catalogs[dataset]
                    if (kept["ats"], kept["slug"].casefold()) != key
                ]
                seen[dataset].discard(key)
                evicted.append((dataset, row))

            dataset = "plus"
            unresolved.append(row)

        if key in seen[dataset]:
            if dataset != "plus" and key in seen["plus"]:
                catalogs["plus"] = [
                    kept
                    for kept in catalogs["plus"]
                    if (kept["ats"], kept["slug"].casefold()) != key
                ]
                seen["plus"].discard(key)
                plus_changed = True
            skipped += 1
            continue

        # A board promoted after verification must not remain in the hidden
        # unresolved ledger.  Otherwise metadata and review tools see the same
        # ATS + slug as both scannable and dead.
        if dataset != "plus" and key in seen["plus"]:
            catalogs["plus"] = [
                kept
                for kept in catalogs["plus"]
                if (kept["ats"], kept["slug"].casefold()) != key
            ]
            seen["plus"].discard(key)
            plus_changed = True

        seen[dataset].add(key)
        catalogs[dataset].append(row)
        added[dataset].append(row)

    print(f"Read {len(incoming)} rows from {len(sources)} file(s)")

    for dataset, rows in added.items():
        path = COMPANY_DATASET_PATHS[dataset].relative_to(BASE_DIR)
        boards = sorted({row["ats"] for row in rows})
        detail = f" — {' · '.join(boards)}" if boards else ""

        print(
            f"  {dataset:<8} +{len(rows):<4} "
            f"→ {len(catalogs[dataset]):>6} rows  {path}{detail}"
        )

    print(f"  already present: {skipped}")

    for row in unresolved:
        print(
            f"  unresolved: {row['name']} — no {row['ats']} board at "
            f"{row['slug']!r}, parked in plus"
        )

    for dataset, row in evicted:
        print(f"  evicted from {dataset}: {row['name']} — board is gone")

    if dry_run:
        print("Dry run — nothing written.")
        return 0

    touched = {dataset for dataset, _ in evicted}
    if plus_changed:
        touched.add("plus")

    for dataset, rows in catalogs.items():
        changed = added[dataset] or dataset in touched

        if changed or not COMPANY_DATASET_PATHS[dataset].exists():
            write_catalog(COMPANY_DATASET_PATHS[dataset], rows)

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
