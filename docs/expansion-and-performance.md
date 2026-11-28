# Company expansion and scan improvements

> **Update, 2026-11-28:** local AI screening (Ollama, `llama3.2:3b`) was removed. Screening is rule-based only; any mention of Ollama, a local model, "Full" mode or the analysis cache below describes the earlier design.

The selectable catalog now contains **41,001 boards**, up from 26,148:
**13,717 additional verified entries**, with distinct normalized company names
and ATS/slug keys not present in the original catalogs.

The additions include Samsung Electronics, Toyota, Miele, Tencent, Booking
Holdings, Mastercard Foundation, and Sony Interactive Entertainment. Most
additions are smaller employers on JOIN; many are outside the United States.
These are verified company boards, not a claim that all employers are famous
or currently offer eligible US jobs. The scanner still screens each posting's
location and posting date.

## Evidence and reproducibility

- `data/companies_expanded.csv`: retired historical additions; not selectable.
- `data/companies_discovered.csv`: 29,016 source-listed discovery candidates;
  unavailable and unchecked entries remain here, outside the scan selector.
- `data/join_expansion_validation.jsonl`: all 23,352 JOIN checks. 23,226
  returned a public tenant with a matching domain and a unique tenant ID;
  only 13,615 of those also exposed at least one listing and were promoted;
  126 were unconfirmed and were excluded.
- `data/company_expansion_checks.json`: additional live checks across the
  existing adapters, including selected familiar employers. Only boards that
  returned postings were promoted.
- `data/company_expansion_summary.json`: final counts and validation policy.
- `data/company_expansion_provenance.json`: pinned source revision and
  per-file SHA-256 hashes. The source is the MIT-licensed
  [ats-scrapers catalog](https://github.com/kalil0321/ats-scrapers/tree/6b44a1badc9bfbf5cf176f75265cc5729e520e99/ats-companies).
  Its license is preserved in `data/licenses/ats-scrapers-MIT.txt`.

```bash
# Recreate discovery candidates from pinned source files.
python3 scripts/expand_company_catalog.py
# Verify that at least 20,000 candidates are distinct from original catalogs.
python3 scripts/expand_company_catalog.py --check
# Resume JOIN validation; successful checks are retained in the audit.
python3 scripts/validate_expanded_catalog.py --workers 16
# Rebuild the selectable catalog from existing validation evidence only.
python3 scripts/validate_expanded_catalog.py --promote-only
```

The original three catalogs and their consolidation workflow are preserved.
The new catalog is independently rebuildable and is offered as **Expanded
companies**. Catalog reads refresh when a CSV is replaced; no backend restart
is needed for data changes. Code changes still require a backend restart.

## Scan performance

The dashboard defaults to **Fast · posting rules**. This skips model inference
and uses the posting's text for experience, skills, and explicit eligibility
restrictions. Ambiguous locations still require confirmation and are excluded
when rules cannot establish a US location. **Full · local AI analysis** remains
available for model screening and summaries. Existing API clients default to
full mode unless they send `analysis_mode: "fast"`.

```json
{"dataset":"expanded","lookback_hours":24,"analysis_mode":"fast"}
```

Changes to the pipeline:

- 48 board workers by default, configurable from 1 to 128 with
  `SCAN_MAX_WORKERS`; at most twice that number of board tasks are submitted.
- A bounded screening queue applies backpressure instead of retaining an
  unbounded number of job descriptions.
- Sort/copy results when publishing, not after every match. Throttle progress
  writes while keeping the in-memory API current and persisting completion.
- Reject clearly non-US roles before fetching details. JOIN reuses the
  embedded first listing page and fetches authoritative posting dates only
  for matching titles.
- Promote JOIN tenants only when validation found at least one listing. A
  public tenant with zero jobs is not a scan-ready company and stays out of
  the selectable catalog.
- Separate connect/read timeouts (`SCAN_CONNECT_TIMEOUT`, default 5 seconds;
  `SCAN_REQUEST_TIMEOUT`, default 15 seconds). Retry waits are cancellable.
- Repeated 404/410 responses receive a bounded 15-minute cooldown keyed by
  request identity. Live listings are never cached, so fresh jobs are not hidden.
- Failed AI analyses remain failures and can retry on a later scan.
- Stored descriptions are normalized once per file revision instead of on
  every result poll.

### Controlled benchmark

Run `python3 scripts/benchmark_scan.py`. It compares the original committed
pipeline with the working pipeline using identical simulated 5ms board I/O,
2,000 boards, and 8,000 confirmed-US records, with AI disabled in both runs.
All actual JSON writes/fsyncs go to temporary directories; user data is untouched.

| Metric | Original, 24 workers | Updated, 48 workers |
| --- | ---: | ---: |
| Duration | 3.489 seconds | 0.476 seconds |
| Matching records | 8,000 | 8,000 |
| Status writes | 8,083 | 3 |
| Result writes | 3 | 2 |

This run measured **7.33× less elapsed time**. It measures scheduling, sorting,
and persistence overhead under a controlled workload. Live ATS rate limits,
network latency, board size, and optional AI inference determine actual full
scan duration; it is not an internet-wide throughput guarantee.

## Dashboard and reliability

- Search runs across all results, while only 40 cards mount initially; more
  are available with **Show 40 more roles**. Deferred search and memoization
  keep progress updates from repeatedly rendering the entire grid.
- Result polls run sequentially and pause in hidden tabs. Status polls slow
  down when idle and refresh when the page becomes visible.
- Completion details remain visible; historical snapshot data is labeled.
- Catalog counts come from generated metadata rather than stale constants.
- Malformed scan requests return actionable 400 errors. Stopping during
  startup is preserved, and startup or screening errors become visible errors.

Verification: 123 backend tests, frontend lint and production build. Browser
checks are recorded separately after final UI verification.
