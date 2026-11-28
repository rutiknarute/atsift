# IBM-only scans

One **Board catalog** option, **IBM Combined**, sits at the fifth row. It loads
only IBM from `data/companies_ibm.csv` and runs every IBM retrieval method below
in order, merging their postings by job ID. The scan succeeds when at least one
method verifies a complete read; the others can only add postings it missed.
Per-method counts and failures are recorded in the coverage report, and
cancellation stops the whole run. IBM also remains in the company-owned catalog
(using `hybrid` only). All methods share stable `ibm:ibm:<jobId>` identities and
do not inflate the unique board total.

| Method | Retrieval and coverage check | API independence |
| --- | --- | --- |
| `hybrid` — bulk + coverage check | Original bulk pages, then v2 exclusion queries until no unread documents remain. | Uses v1 and v2 |
| `v2` — search API | Current v2 API alone; every request excludes all documents already read. | Works without v1 |
| `v1` — overlapping bulk pages | v1 alone, 1,000-row pages with 100-row overlap; exact unique-count check and final count probe. Up to three sweeps before failing incomplete coverage. | Works without v2 |
| `countries` — country-by-country | v2 country facets, exhaustive per-country reads, then worldwide reconciliation for missing/new/uncategorized countries. | Works without v1 |
| `browser` — browser search | Opens the public IBM search page in headless Chrome and executes v2 queries through normal browser fetches; same exhaustive exclusion checks. If Playwright or Chrome is missing, this step is skipped and recorded as a method error. | Browser transport, same v2 index |

These are alternate retrieval algorithms/transports over IBM's public careers
index, not independent job inventories. Methods retain the same posting-date,
country and description normalization. Partial failed attempts are discarded.
Because it runs every method, an IBM Combined scan takes roughly as long as all
five together. Each method (plus `auto`, which stops at the first complete
success) can still be run on its own with `scripts/verify_ibm_board.py --method`.

The [method comparison](ibm-method-comparison-2026-11-24.json) records full live
runs with source counts, request counts, elapsed time, a SHA-256 hash of sorted
job IDs, and missing/additional ID counts relative to the `hybrid` method.

### Other routes investigated

| Route | Observed result | Decision |
| --- | --- | --- |
| Public SearchJobs portal, standard HTTP | Empty HTTP 202 challenge, including the Avature hostname. | Cannot provide a reliable HTTP-only full-board method. |
| SearchJobs in a normal browser | Renders nine cards per page and `10+` results; detail pages can render after normal browser loading. | Useful for manual inspection. Not represented as a fast, count-verified full-board scraper. The `browser` method uses the current search API in the browser instead. |
| Root `sitemap.xml` | Contains only a favicon URL. | Does not enumerate jobs. |
| Careers sitemap index | Advertises seven locale sitemaps; child requests returned empty challenges, and the browser-tested English sitemap was empty. | No verified job inventory to expose as a functioning method. |
| Server-fetched www.ibm.com careers search HTML | App shell; jobs arrive via the v2 API. | Plain HTML parsing is not another complete source. |
| Legacy BrassRing/third-party search listings | No current complete public feed established. | No guessed ATS rows or search-engine snippets labeled as complete scans. |

### Browser setup

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

The `browser` method uses installed Google Chrome by default. On a server without Chrome:

```sh
.venv/bin/python -m playwright install chromium
IBM_BROWSER_CHANNEL= .venv/bin/python app.py
```

API-only methods do not import or launch Playwright. Missing browser dependencies
fail with an actionable error; automatic fallback only reaches this method if
earlier paths fail. No challenge bypasses, private endpoints or account sessions
are used.

## Official sources checked on November 24, 2026

- Public board: https://www.ibm.com/careers/search
- Bulk index: https://www-api.ibm.com/search/api/v1/ibmcom/appid/careers/responseFormat/json
- Current search UI API: `POST https://www-api.ibm.com/search/api/v2`,
  with `appId: careers` and `scopes: [careers2]`. Confirmed in the live browser's
  network requests, rather than inferred from the portal's branding.
- Job details and application login: `https://careers.ibm.com/careers/JobDetail?jobId=<ID>`.
  Ordinary HTTP clients can receive an empty 202 challenge; the browser can
  render these pages. The scanner reads the indexed description instead of
  depending on thousands of challenged detail requests.

This integration uses IBM's own public index. It does not depend on an
assumed Workday, BrassRing, Greenhouse, or reusable Avature API. Coverage means
postings in IBM's public `careers2` board, not every separately operated
subsidiary's careers site or internal-only requisition.

## Complete retrieval

1. Read the worldwide index, without title, geography, or date restrictions,
   using bulk pages of 500. `cc=us` is a locale parameter, not a US-only filter.
2. Advance by the actual returned page length and validate the response offset.
3. Track source document IDs independently of job IDs. Deduplicate job records
   by IBM requisition ID.
4. Query the current v2 index with an `ids` exclusion for every document read.
   Fetch up to 100 remaining documents per request (v2's verified maximum).
   Repeat until the API reports an exact remaining count of zero.
5. Reject malformed responses, timed-out or failed-shard searches, ignored
   exclusions, invalid postings, and exhausted safety limits. The IBM-only
   scan reports failure instead of publishing an unverified partial board.
   Shared HTTP retries and cooperative cancellation remain active.

The initial audit returned 5,991 rows but only 5,984 distinct IDs from ordinary
pagination. Tied dates reorder between requests, even on the same index.
Reconciliation recovered the missing documents: the updated adapter read
**5,991 unique postings**, with **zero remaining**, in **28.26 seconds**
(12 bulk requests and 2 reconciliation requests). This is a measured local run,
not a fixed latency guarantee. A second [saved audit](ibm-coverage-2026-11-24.json)
confirmed all 5,991 jobs in 19.04 seconds, including 1,395 US postings, with
no missing titles, links, descriptions, or posting dates. The live board can change during a scan; the
API provides no transactional snapshot.

## Accurate record fields

| Field | Source and behavior |
| --- | --- |
| Job ID / application link | `field_text_01` and IBM's official detail URL |
| Title | `title` |
| Posting date | `effectivedate`, verified against the detail page's JSON-LD `datePosted` |
| Refresh date | `dcdate`, retained separately as `source_updated_at`; never substitutes for posting date |
| Location | Cities from `field_keyword_21`, country from `field_keyword_05`; falls back to `field_keyword_19` |
| US eligibility | Authoritative country takes precedence over city/code heuristics. Germany's `DE`, Canada's `CA`, Colombia's `CO`, and Israel's `IL` are not US state codes. |
| Description | Indexed `raw_body`, including introduction, responsibilities, and qualification sections, converted from HTML to text |
| Team, arrangement, experience level | `field_keyword_08`, `field_keyword_17`, `field_keyword_18` |

For requisition **142887**, the detail page reported `datePosted: 2026-11-16`,
matching `effectivedate`; `dcdate` was November 23. Using the refresh date
would incorrectly label an older role fresh. Missing posting dates remain
unknown and do not pass freshness screening. Future-dated roles are excluded.

IBM reports posting dates **by day**, without a posting hour or timezone.
They are normalized to UTC midnight, with `posted_at_precision: day` retained.
Use 2–7-day windows for useful coverage around day boundaries; exact hourly
freshness cannot be established from this source. The app shows this guidance
when IBM is selected.

The adapter reads the entire worldwide board. Dashboard results then apply
the app's existing role, seniority, US-location, and freshness filters. A small
result count therefore does not mean only that many postings were fetched.
The indexed body does not promise every detail-page boilerplate, salary, or
visa-policy field; absent information must stay unknown during screening.

## Re-run the audit

```sh
.venv/bin/python scripts/verify_ibm_board.py --method hybrid --output /tmp/ibm-coverage.json
.venv/bin/python scripts/verify_ibm_board.py --method all --output /tmp/ibm-method-comparison.json
python3 -m pytest tests/ -q
cd web && npm run build
```

The audit reports source counts, zero-remaining confirmation, elapsed time,
location totals, missing fields, and US role matches per window. It does not
replace the dashboard's current job store. Restart `python3 app.py` after
changing Python source; refresh the dashboard to load the new catalog metadata.
