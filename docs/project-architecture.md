# ATSift: end-to-end project documentation

> **Update, 2026-11-28:** local AI screening (Ollama, `llama3.2:3b`) was removed. Screening is rule-based only; any mention of Ollama, a local model, "Full" mode or the analysis cache below describes the earlier design.

This document describes the implementation currently present in the working
tree. It is based on the source code, configuration, tests, data files, and
existing project notes. Statements marked **verified** are directly supported
by code or checked-in artifacts; historical measurements and external service
behavior are reported only where the repository records them.

## 1. Purpose and product boundary

ATSift is a freshness-oriented job-board scanner and dashboard for finding
recent roles that may be relevant to an F-1/OPT job seeker. A user chooses a
lookback window, a company/board catalog, role categories, and optionally an
analysis mode. The scanner reads public career-board feeds, filters postings,
checks location, optionally analyzes the job description, and publishes
confirmed results. The web dashboard displays those results and provides a
read-only conversational Job Scout over the current result set.

The implemented product boundary is:

- It retrieves public listings from configured company/ATS sources.
- It normalizes heterogeneous source records into one job shape.
- It applies deterministic title, date, and location rules before expensive
  work.
- It uses local Ollama analysis in full mode, with deterministic fallback and
  caching.
- It persists results, viewed-job state, scan status, and analysis cache as
  local JSON files.
- It exposes a Flask HTTP API consumed by a Next.js application.
- It falls back to a packaged snapshot when the scanner is unavailable.
- It does not implement accounts, application submission, employer outreach,
  or a database-backed multi-user service in the current tree.

The README describes the deployed dashboard as snapshot-capable and the code
confirms this: the Next.js routes use the live scanner when a health probe
succeeds and otherwise read `web/src/server/jobs-snapshot.json` through
`public-data.ts`.

## 2. System architecture

```text
Public ATS/company endpoints
        |
        v
Python adapter registry (`scanner/ats/`)
        |
        v
Normalized job records (`scanner.records`)
        |
        +--> title/category filter
        +--> location pre-screen
        +--> date-window filter
        +--> optional detail/JD hydration
        +--> local analysis or deterministic fallback
        +--> confirmed-US publication
        v
Local JSON stores (`data/`)
        |
        v
Flask scanner API (`app.py`, `scanner.web`)
        |
        v
Next.js server routes (`web/src/app/api`)
        |
        +--> live dashboard UI
        +--> hosted-model Job Scout
        +--> packaged snapshot fallback
```

The scanner is a stateful, long-running process. It owns the scan thread,
cancellation event, provider pacing, local model calls, and JSON stores. The
dashboard is a separate Next.js process. Its server-side scanner client uses a
health probe, a short timeout, optional bearer authentication, and a 10-second
availability cache.

## 3. Runtime components and technology choices

### Backend/scanner

- Python 3.13 is stated by the README; the code uses modern type annotations.
- Flask serves the scanner API.
- `requests` and `urllib3` provide HTTP access and retry-related behavior.
- Beautiful Soup parses HTML career pages.
- Playwright is used by browser-dependent integrations, notably IBM’s browser
  retrieval path and BMW-related retrieval logic.
- `ThreadPoolExecutor` performs bounded concurrent board preparation.
- A single screening thread serializes local Ollama work because the local
  model is treated as one shared resource.
- `python-dotenv` loads `.env` and `.env.local` settings.
- JSON files are the persistence layer; there is no ORM or relational database.

### Frontend

`web/package.json` identifies Next.js 16, React 19, TypeScript, Tailwind CSS
v4, `lucide-react`, `zod`, Vercel AI SDK, and the OpenRouter provider. The app
uses the App Router. Next.js server routes hide scanner and OpenRouter access
from the browser and provide the snapshot fallback.

### Why the split exists

Per-posting screening can involve hundreds or thousands of descriptions, so
the scanner defaults to local Ollama (`llama3.2:3b`) and caches results. The
interactive Scout is a smaller-volume conversational task and uses the
hosted OpenRouter model configured by `OPENROUTER_MODEL`, defaulting in code to
`meta-llama/llama-3.3-70b-instruct`. These are separate workloads with
different latency, cost, and quality requirements.

## 4. Configuration and environment

`scanner/config.py` loads `.env`, then `.env.local` with override enabled.
Important settings are:

| Setting | Current behavior |
|---|---|
| `SCANNER_PORT` | Defaults to `5057`. |
| `SCANNER_API_TOKEN` | Optional bearer token for scanner API routes. |
| `SCAN_MAX_WORKERS` | Board worker count, clamped to 1–128; default 48. |
| `SCAN_REQUEST_TIMEOUT` | Read timeout, default 15 seconds. |
| `SCAN_CONNECT_TIMEOUT` | Connect timeout, default 5 seconds. |
| `OLLAMA_URL` | Defaults to local Ollama `/api/chat`. |
| `OLLAMA_MODEL` | Defaults to `llama3.2:3b`. |
| `USE_OLLAMA_ANALYSIS` | Enabled unless exactly `0`. |
| `MAX_ANALYSIS_PER_SCAN` | Zero means uncapped; positive values bound development scans. |
| `SCANNER_API_BASE_URL` | Next.js server-side scanner origin. |
| `OPENROUTER_API_KEY` | Required for the Job Scout. |
| `OPENROUTER_MODEL` | Read by the frontend agent configuration when supplied. |
| `LOGO_DEV_PUBLISHABLE_KEY` | Optional logo provider configuration. |

The scanner deliberately uses port 5057 rather than Flask’s usual 5000, as
documented in the source, because macOS AirPlay Receiver can occupy port 5000.

## 5. Catalogs and company data

`scanner/config.py` defines the dataset registry. Each dataset maps to a CSV
under `data/` and may be selectable or provenance-only. The main selectable
families are:

- `core`: reusable/core ATS boards.
- `enterprise`: larger enterprise ATS platforms.
- `top` and `top2`: official-careers catalogs.
- `dream`: selected named employers, including an IBM-capable row.

Other files are retained for audit, import, historical, or repair purposes:
`direct`, `official_expanded`, `expanded`, `ibm`, `priority`, `reference`, and
`plus`. The API rejects `plus` as a scan target. The configuration marks
`expanded` as retired/untrusted provenance, although README and historical
notes describe earlier expansion work; consumers should treat the current
configuration as authoritative.

Catalog loading, provider interleaving, case-insensitive deduplication, and
dataset summaries live in `scanner/companies.py`. Catalog metadata is cached
by file signatures, so replacing a CSV can refresh catalog information without
restarting the backend. Python source changes do require a restart; `/api/health`
reports a `stale` flag when source files are newer than the running process.

The checked-in data includes discovery and validation ledgers for Greenhouse,
Ashby, iCIMS, Rippling, JOIN, and other sources. These are evidence/provenance
artifacts, not all active scan inputs. The scripts that create or repair them
are described in section 11.

## 6. Adapter architecture

`scanner/ats/__init__.py` is the dispatch layer. It maps the `ats` field from a
company row to an adapter module, exposes `SUPPORTED_ATS`, and standardizes
three operations:

1. `fetch_company(company)` obtains listing records.
2. `fetch_description(job)` obtains a detail description when needed.
3. `hydrate_job(job)` completes partially populated records when the adapter
   supports hydration.

The adapter modules currently present cover these source families or named
integrations: Amazon, Apple, Ashby, ASML, Atlassian, Avature, BMW, Deel,
Disney Studios, Eightfold, Google, Greenhouse, IBM, iCIMS, JazzHR, Jibe, JOIN,
Lever, Meta, Microsoft, Oracle, Phenom, PlayStation, Rippling, site JSON-LD,
sitemaps, SmartRecruiters, Sony Electronics, Splunk, Square, SuccessFactors,
Tesla, TikTok, Walmart Global Tech, Workable, and Workday. Alias modules reuse
an adapter where the protocol is shared.

Adapters are intentionally not identical. Depending on the source, an adapter
may read JSON APIs, paginated POST endpoints, embedded JSON-LD, HTML, XML
sitemaps, company pages, or browser-mediated public APIs. Each adapter returns
the normalized record through `scanner.records.make_job` or equivalent logic.

Provider-specific safeguards include pagination validation, date preservation,
rate-limit pacing, bounded retries, endpoint cooldowns, malformed-response
failure handling, and detail hydration only after cheaper filters pass. IBM has
additional method-specific coverage reconciliation documented in
`docs/ibm-careers.md`.

## 7. Normalized job record and identity

`scanner.records.make_job` establishes the shared record fields:

```text
uid, ats, company, company_slug, job_id, title, url, location, team,
posted_at, age_hours, description, salary_context, categories,
category_labels
```

The stable identity is `ats:company_slug:job_id`. It is used for deduplication,
viewed tracking, and result merging. `dedupe_jobs` preserves first occurrence
order. The frontend extends the record with optional `location_verdict`,
`analysis`, `viewed`, and logo URLs.

## 8. Scan workflow and business logic

The main implementation is `scanner.scan.run_scan`.

### Request validation and setup

`POST /api/scan` accepts a JSON object containing `dataset`,
`lookback_hours`, `categories`, and `analysis_mode` (`fast` or `full`). The API
rejects malformed bodies, unknown catalogs, invalid categories, non-finite
windows, and windows outside 0–168 hours. The scan acquires a process-local
scan lock through `start_scan_thread`; a second simultaneous scan returns 409.

The chosen window is clamped/validated against a one-to-seven-day product
horizon. If categories are omitted or invalid after internal filtering, the
scanner uses all known categories. Companies are interleaved by provider to
spread requests rather than hitting one source family in a burst.

### Board preparation

Up to `MAX_WORKERS` worker threads prepare boards. At most twice that number of
board tasks are submitted at a time, which bounds outstanding work. Each board:

1. Calls its adapter.
2. Records a board error without aborting unrelated boards when the adapter is
   unavailable or malformed.
3. Applies title/category matching.
4. Rejects known non-US locations before detail requests.
5. Hydrates records if the adapter requires it.
6. Applies the authoritative posting-date window.
7. Screens location and fetches the description when required.
8. Places ready records on a bounded queue.

The title filter is deterministic and implemented in `boolean_search.py`.
Categories are positive keyword groups, while seniority terms exclude roles
such as senior, staff, principal, lead, manager, and director according to the
current rule set. The exact category terms should be read from that module;
this document does not reproduce them as a substitute for source code.

### Screening and publication

A single screening thread consumes the queue. This creates backpressure and
keeps local model calls serialized while board retrieval continues in parallel.
For each queued posting:

- Full mode calls `get_job_analysis` when a description exists.
- Fast mode skips Ollama and uses `fallback_analysis`.
- Model errors also use deterministic fallback, leaving a JD-backed record.
- Records without a confirmed US location are withheld.
- Confirmed records are added to the in-memory list and periodically written
  to the job store, approximately every three seconds.

The scan therefore publishes incrementally rather than waiting for every board.
At completion it saves the analysis cache and a final sorted result set. Jobs
sort by age, freshest first. Cancellation drains the queue without spending
additional model work, finishes queued mechanics safely, and reports a
cancelled completion rather than an ordinary failure.

### Location eligibility

`scanner.locations` combines structured location evidence, explicit country
and state/city rules, and analysis for genuinely ambiguous locations. The
publishable invariant is enforced twice: in the scanner and again in the API
read path. A known non-US role is rejected early; an ambiguous role must obtain
an explicit positive analysis result. The frontend adds a defensive India and
major-Indian-city exclusion for legacy or packaged records without a verdict.

### Analysis and derived fields

`scanner.analysis` sends a bounded, HTML-stripped description to Ollama with a
JSON schema requiring location, OPT eligibility, blocker line, degree,
qualifications, eligibility, skills, experience, ATS keywords, tip, salary,
and team. Long descriptions are sampled from the head, requirement excerpts,
and tail so qualification evidence is not lost to prefix truncation.

The analysis fingerprint includes prompt version, model, title, location, team,
salary context, and description. The JSON cache avoids repeated inference for
unchanged inputs. Deterministic post-processing extracts or repairs salary,
skills, experience, and eligibility evidence from source text. The experience
helpers in `scanner.experience` reconcile model output with regex/text evidence
and expose normalized minimum years to the UI and Scout.

## 9. Persistence and API contract

The local store is implemented in `scanner/store.py` and writes atomically via
`scanner.jsonio`.

- `data/jobs_store.json`: current result set, scan time, window, dataset, count.
- `data/viewed_jobs.json`: stable UIDs marked as opened/applied in the UI.
- `data/analysis_cache.json`: fingerprinted analysis results.
- `data/scan_status.json`: persisted status used to restore status visibility.
- logo cache files: provider-specific logo lookup state.

The Flask API routes are:

| Route | Behavior |
|---|---|
| `GET /api/health` | Liveness, running state, model, source timestamps, stale flag; not token-protected. |
| `GET /api/meta` | Categories, datasets, catalog total, adapter count, lookback settings. |
| `GET /api/status` | Current scan counters, phase, errors, timestamps, and analysis mode. |
| `GET /api/jobs` | Normalized, confirmed, optionally narrowed/category-filtered results with ETag. |
| `POST /api/scan` | Starts one background scan. |
| `POST /api/scan/stop` | Requests cooperative cancellation. |
| `POST /api/jobs/viewed` | Persists a viewed UID. |

When `SCANNER_API_TOKEN` is set, all routes except health require
`Authorization: Bearer ...`. CORS is permissive (`*`) in the Flask app; actual
deployment exposure therefore depends on network placement and token use.

`GET /api/jobs` recomputes ages at read time, repairs legacy SmartRecruiters
URLs, normalizes cached analyses by store revision, applies confirmed-location
filtering, applies an optional narrower lookback, adds viewed state and logos,
and returns an ETag. Unchanged polls can receive 304.

## 10. Next.js dashboard and fallback behavior

The dashboard entry point is `web/src/app/page.tsx`; UI components include scan
controls, progress, result cards, analytics, application state, and the Job
Scout launcher. The Next.js server routes are thin adapters:

- `/api/meta` returns live metadata or local fallback metadata.
- `/api/status` returns live status or an idle unavailable state.
- `/api/jobs` returns live jobs filtered defensively or packaged snapshot jobs.
- `/api/scan` forwards scan requests and reports scanner unavailability.
- `/api/scan/stop` forwards stop requests.
- `/api/jobs/viewed` forwards viewed state changes.
- `/api/chat` streams the Job Scout response.

`scanner-client.ts` derives a safe origin from `SCANNER_API_BASE_URL`, adds the
optional bearer token, aborts long calls, and shares health probes. The result
is that a deployed frontend can remain browsable without a scanner process,
while scan actions are unavailable instead of falsely advertised.

## 11. Job Scout behavior

`web/src/lib/job-agent.ts` creates a `ToolLoopAgent` with exactly one read-only
tool, `searchJobs`. The tool retrieves already scanned jobs from the live
scanner or snapshot, tokenizes requested keywords/location, scores title hits
more heavily than general text hits, filters by location, OPT eligibility, and
maximum stated experience, then returns at most ten compact job cards.

The model is instructed to call the tool before job answers, never invent a
role or URL, clearly disclose snapshot results, and avoid repeating full job
lists because the UI renders the returned cards. The agent cannot trigger a
scan or mutate job state. URL validation accepts only HTTP(S) links.

## 12. Catalog/discovery and maintenance scripts

The `scripts/` directory contains operational tooling rather than application
runtime code:

- `audit_boards.py`: concurrently checks catalog boards and can retire dead rows.
- `benchmark_scan.py`: compares pipeline scheduling/persistence behavior under
  a controlled simulated workload.
- `clean_active_catalogs.py`, `normalize_job_boards.py`, and
  `consolidate_company_datasets.py`: normalize, deduplicate, and merge CSV
  catalogs.
- `import_companies.py`: validates/imports incoming catalog rows.
- `discover_greenhouse_boards.py`, `discover_ashby_boards.py`,
  `discover_icims_companies.py`, and `discover_rippling_companies.py`: discover
  and audit public tenants/boards.
- `expand_company_catalog.py` and `validate_expanded_catalog.py`: build and
  promote expansion candidates only with evidence.
- `verify_ibm_board.py`: runs IBM coverage audits and writes reports.
- `migrate_snapshot.py`: converts stored records into the packaged web snapshot.

The checked-in `docs/` notes provide additional source-specific evidence for
IBM, requested official career sites, expansion/performance, board repairs,
and boolean-search semantics.

## 13. Tests and quality controls

Tests cover the scanner core, catalog repairs, provider pacing, Workday paging,
IBM retrieval and reconciliation, Microsoft behavior, official adapters,
Greenhouse discovery, incremental publishing, API performance/ETags, analysis
fallbacks, cancellation, location correctness, experience extraction, and
catalog identity. The test names show deliberate failure-mode coverage such
as malformed responses, incomplete pagination, stale/foreign locations,
rate-limit handling, cancellation during retries, and failed analysis retry.

The README states 85 backend tests, but the exact current count should be
obtained by running pytest in this working tree; this document does not infer
the count from historical prose.

## 14. Technical challenges addressed

The implementation addresses several nontrivial constraints:

1. **Heterogeneous sources:** adapters isolate source-specific protocols behind
   one normalized record interface.
2. **Freshness:** date filtering is applied during board preparation, not only
   as a final UI filter.
3. **Scale and latency:** board concurrency overlaps network work with one
   serialized local model consumer; queue bounds prevent unlimited memory use.
4. **Unreliable pagination:** adapters and tests detect truncated, repeated,
   reordered, or incomplete pages instead of silently treating them as empty.
5. **Ambiguous geography:** structured evidence and fail-closed publication
   prevent unresolved roles from appearing as US results.
6. **Model cost and repeatability:** local inference plus fingerprint caching
   avoids repeated hosted inference for bulk jobs.
7. **Partial failures:** one board can fail without killing a scan, while IBM’s
   special scan fails when its required complete-coverage invariant is unmet.
8. **Live UX:** results and counters are persisted incrementally, cancellation
   is cooperative, and ETags reduce repeated serialization work.
9. **Deployment mismatch:** the frontend health-probes the backend and falls
   back to a packaged snapshot instead of assuming localhost is reachable.
10. **Legacy data:** read-time normalization repairs old analysis and
    SmartRecruiters URL shapes without requiring an immediate rescan.

## 15. Known limitations and boundaries visible in code

- Persistence is local JSON and process-local; it is not a concurrent,
  multi-user database design.
- The scanner requires a persistent process and, for full analysis, a running
  Ollama service/model.
- Public ATS endpoints can change, throttle, challenge, or disappear; adapter
  safeguards report failures but cannot guarantee source availability.
- Fast mode intentionally omits model inference and therefore has less semantic
  coverage for ambiguous descriptions.
- The snapshot is packaged data, not a live feed; the Scout explicitly marks
  snapshot results as such.
- The current working tree is dirty and contains deleted historical auth files
  plus many modified/new catalog and adapter files. This documentation describes
  the files present now and does not claim that the working tree equals the last
  commit.
- No deployment manifest, CI workflow, database migration system, or production
  observability stack is visible in the enumerated repository files. Their
  absence is reported as an observation, not proof that none exists outside
  this repository.

## 16. Local execution path

The repository README gives the intended local sequence:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
ollama pull llama3.2:3b
python app.py
```

Then, in a second terminal:

```bash
cd web
npm install
npm run dev
```

The scanner listens on `127.0.0.1:5057` by default and the Next.js app on its
development default. The frontend must receive `SCANNER_API_BASE_URL` and,
when configured, the matching scanner token. A full analysis scan also needs
Ollama reachable at the configured URL; a fast scan can bypass model calls.

## 17. Source map for future maintenance

Start with these files when changing behavior:

- Scan orchestration: `scanner/scan.py`
- HTTP/API contract: `scanner/web.py`
- Settings and dataset registry: `scanner/config.py`
- Company loading: `scanner/companies.py`
- Adapter dispatch: `scanner/ats/__init__.py`
- Shared record identity: `scanner/records.py`
- Title rules: `scanner/boolean_search.py`
- Dates: `scanner/dates.py`
- Geography: `scanner/locations.py`
- LLM/fallback analysis: `scanner/analysis.py`
- Persistent state: `scanner/store.py`, `scanner/status.py`, `scanner/jsonio.py`
- Frontend scanner bridge: `web/src/server/scanner-client.ts`
- Snapshot fallback: `web/src/server/public-data.ts`
- Scout: `web/src/lib/job-agent.ts`
- Shared frontend types: `web/src/lib/types.ts`
- Route handlers: `web/src/app/api/*/route.ts`

When changing an adapter, restart the scanner process. When changing catalog
CSV files, the catalog signature logic can refresh metadata without a backend
restart, but a new scan is required for new postings to enter the result store.
