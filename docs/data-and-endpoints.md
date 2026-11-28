> **Retired catalog:** `companies_expanded.csv` contains historical expansion

> **Update, 2026-11-28:** local AI screening (Ollama, `llama3.2:3b`) was removed. Screening is rule-based only; any mention of Ollama, a local model, "Full" mode or the analysis cache below describes the earlier design.

> entries with positive listing evidence, for a total of 41,001 selectable boards and 17 adapters. JOIN uses
> `https://join.com/companies/{slug}` and its public company-jobs endpoint;
> matching jobs are hydrated from JobPosting JSON-LD. The older catalog details
> below remain the rebuild specification for the original three partitions.
> See [expansion evidence and commands](expansion-and-performance.md).

# Preserved data + ATS endpoints

Reference for the rebuild. The adapters themselves were deleted; these are the
facts they encoded.

IBM also has a dedicated fifth scan selector backed by `data/companies_ibm.csv`.
It overlaps the direct catalog intentionally and does not inflate unique board counts.
See [IBM careers](ibm-careers.md) for verified endpoints, full-board reconciliation,
and posting-date precision.

## Company catalogs

Scan catalogs are `name,ats,slug` (plus optional `source_url`) with a header
row. The rich reference ledger deliberately retains its original ten-column
schema.

| File | Rows | Contents |
|---|---|---|
| `data/companies_core_ats.csv` | 19,612 | the original six reusable ATS platforms: greenhouse 5,753 · workable 3,477 · ashby 3,578 · smartrecruiters 2,369 · lever 2,262 · rippling 2,173 |
| `data/companies_enterprise_ats.csv` | 6,797 | larger enterprise multi-tenant platforms: icims 5,682 · workday 1,103 · oracle 6 · jibe 2 · avature 2 · successfactors 2 |
| `data/companies_direct.csv` | 5 | readable company-operated listing feeds only: Apple Careers, ASML Careers, IBM Careers, Microsoft Careers, and Atlassian's direct listings feed |
| `data/companies_icims.csv` | 5,682 | production iCIMS portal hosts selected from 5,714 live-verified portals; retired, test, and migrated portals are excluded from active scanning |
| `data/icims_boards_reference.csv` | 5,714 | rich live-board ledger: employer name, portal and final URLs, iCIMS customer/organization/tenant IDs, company key, job sample count, first-page U.S. evidence, and production eligibility |
| `data/icims_discovery_audit.csv` | 11,739 | every archive/recent-crawl candidate with live acceptance, HTTP result, iCIMS identifiers, and error reason |
| `data/companies_priority.csv` | 171 source rows / 150 unique boards | supplied career URLs with source provenance; runtime deduplication prevents repeated boards from being scanned twice |
| `data/job_boards_reference.csv` | 77 | verbatim rich source ledger: company, discovered ATS, token/site, host, board/API URLs, HTTP method, status, and notes |
| `data/companies_reference.csv` | 77 | scan-ready normalization of every rich-reference row across greenhouse 47 · ashby 16 · workday 7 · oracle 3 · lever 2 · avature 1 · jibe 1 |
| `data/companies_plus.csv` | 277 | hidden review ledger, mostly boards that don't resolve or cannot supply trustworthy freshness data (greenhouse 135 · unknown 56 · ashby 54 · workday 10 · lever 9 · comeet 4 · eightfold 3 · avature 2 · custom 1 · radancy 1 · rippling 1 · taleo 1) |
| `data/companies.csv` · `data/companies_rippling.csv` · `data/companies_workday.csv` · `data/companies_icims.csv` | 26,148 combined | verified source partitions retained for provenance and repeatable consolidation, not separately selectable scan datasets |
| `data/all_companies.csv` | — | earlier unverified superset, pre-dedup |

`companies_core_ats.csv`, `companies_enterprise_ats.csv`, and
`companies_direct.csv` are the authoritative active scan catalogs. Their
26,148-board union exactly matches the deduplicated union of the four
verified source partitions. The Rippling source partition additionally
requires a distinct public company name, a live v2 jobs payload, and a
canonical public board URL. Don't re-derive active catalogs from
`all_companies.csv`; rebuild them with
`scripts/consolidate_company_datasets.py`. `companies_plus.csv` is not held to
the same verification bar and is not offered in the scan selector.

Which catalog a company lands in is decided by its board, not by hand —
`scanner.companies.dataset_for_ats` is the single rule. The original six
reusable platforms — Ashby, Greenhouse, Lever, Rippling, SmartRecruiters, and
Workable — use `companies_core_ats.csv`. Larger enterprise multi-tenant
platforms — Workday, iCIMS, Oracle, Avature, SuccessFactors, and Jibe — use
`companies_enterprise_ats.csv`. Dedicated Apple, ASML, IBM, and Microsoft adapters plus
Atlassian's direct listings feed use `companies_direct.csv`. A branded career
page backed by Workday, Oracle, Eightfold, or another vendor stays with that
vendor; an unreadable first-party portal stays in `companies_plus.csv` rather
than inflating the selectable company-owned catalog.
`scripts/import_companies.py` applies the same rule when merging a new list.
Run that importer with `--verify` and a row whose named board does not answer
is parked in `companies_plus.csv`, keeping the ATS the source claimed: a
company is filed where the list said it was or filed as unresolved, never
quietly moved onto whichever board happens to reply.

`companies_priority.csv` is intentionally different: it preserves every
submitted source URL in a fourth `source_url` column. The scanner still
deduplicates by ATS + slug, so repeated URLs and multiple career/detail links
for the same board remain provenance without scanning that board twice.
Custom career pages are mapped to the public source they actually use. The
specialized mappings include AMD → Jibe, Atlassian → its consolidated direct
feed, IBM → IBM scoped search, Apple → Apple Careers, SAP → SuccessFactors,
Lenovo → Avature, and Dell/JPMorgan Chase/Goldman Sachs → Oracle Recruiting,
and custom pages such as Brex, Datadog, HubSpot, Wiz, Zipline, and Databricks
→ their verified Greenhouse tokens.

`job_boards_reference.csv` is also preserved rather than treated as a list of
literal production slugs. Several rows are discovery hints: CareerPuck,
Phenom, and Radancy are wrappers around canonical ATS sources; Oracle requires
the real `CX_*` site number; and the candidate DigitalOcean, Guild, TRM Labs,
and Zipline Greenhouse tokens return 404. HubSpot's candidate token answers
with an empty board. `scripts/normalize_job_boards.py` applies the verified
replacements and generates `companies_reference.csv`, which is available as a
standalone 77-board dataset in the scanner.

`slug` meaning differs by ATS:

- **greenhouse / ashby / lever / rippling / smartrecruiters / workable** — a board token,
  e.g. `0g`, substituted into the endpoint below.
- **icims** — the public portal host, e.g. `careers-acme.icims.com`.
- **avature / jibe / oracle / successfactors / workday** — a full board or API URL. For
  example, Jibe stores `https://careers.amd.com` and Workday stores
  `https://23andme.wd5.myworkdayjobs.com/23`. Workday tenants have no uniform
  short token, but they still belong to the consolidated external ATS dataset.
- **apple / asml / atlassian / ibm / microsoft** — fixed identifiers or endpoints for dedicated public APIs.

## Endpoints

```
Greenhouse       https://boards-api.greenhouse.io/
Ashby            https://api.ashbyhq.com/
Lever            https://api.lever.co/v0/postings      (EU: https://api.eu.lever.co/v0/postings)
SmartRecruiters  https://api.smartrecruiters.com/v1/companies/
Workable         https://www.workable.com/api/accounts/
Rippling         https://ats.rippling.com/api/v2/board/
Workday          per-tenant board URL from the slug column
Jibe             {career-site origin}/api/jobs
iCIMS            https://{portal}.icims.com/jobs/search?in_iframe=1
Atlassian        https://www.atlassian.com/endpoint/careers/listings
IBM              https://www-api.ibm.com/search/api/v1/ibmcom/appid/careers/
Apple            https://jobs.apple.com/api/v1/search
ASML             https://discover-euc1.sitecorecloud.io/discover/v2/126200477
Microsoft        https://apply.careers.microsoft.com/api/pcsx/search
SuccessFactors   {career-site origin}/search/
Avature          {portal root}/SearchJobs
Oracle Recruiting {site API origin}/hcmRestApi/resources/latest/recruitingCEJobRequisitions
```

All are public, unauthenticated job-board APIs. Lever has a separate EU host.
Ashby boards that disable the posting API fall back to their server-rendered
public board and job pages; this is required for Whatnot and retains the full
description, locations, teams, compensation, and JSON-LD posting date.
Rippling's list payload omits posting dates and descriptions, so the scanner
hydrates only titles that pass the Boolean search. This preserves accurate
freshness filtering without multiplying detail requests across every role on
all 2,173 boards. `scripts/discover_rippling_companies.py` rebuilds the
Rippling catalog from public indexes and refuses to write fewer than 2,000
distinct live companies. SAP's SuccessFactors list likewise needs selective
detail hydration for `datePosted` and the full description. Avature portals
that omit dates from search results are hydrated from schema.org job data
before freshness filtering. Apple requires a
short-lived CSRF token before its public search request; the adapter reuses
the same HTTP session and stops once its newest-first results exceed the
scanner's 7-day ceiling. ASML's company-operated Sitecore widget already
returns canonical URLs, descriptions, locations, and exact posting dates, so
its direct adapter can stop at the same ceiling without detail calls.
Microsoft Careers runs on Eightfold PCSX (the old `gcsservices` search API is
gone). The public `/api/pcsx/search` endpoint, which robots.txt explicitly
allows, needs no session or token; the adapter requests `domain=microsoft.com`,
`location=United States`, `sort_by=timestamp` in fixed 10-posting pages and
stops at the 7-day ceiling. Descriptions come from `/api/pcsx/position_details`
only for postings that pass the title and time filters. The host rate-limits
hard, so all Microsoft requests share one process-wide throttle (one request
per 6 s) and wait out HTTP 429s (15/30/45 s) before reporting the board
unavailable. A live run read 180 postings from the last four days in about
3.5 minutes; the 7-day ceiling roughly doubles that.

iCIMS discovery uses archived public search/intro URLs as candidates, then
requires a live 200 response carrying iCIMS customer, organization, or tenant
headers. `scripts/discover_icims_companies.py` refuses to write fewer than
5,000 production portals, preserves all rejected candidates in an audit, and
marks first-page U.S. evidence separately. List cards provide titles and
locations; only title matches are hydrated from JobPosting JSON-LD for the
authoritative posting date, full description, structured location, category,
compensation, and canonical URL.

## Other preserved data

| File | What it is |
|---|---|
| `data/analysis_cache.json` (1.7 MB) | LLM analyses keyed by fingerprint. Keep it — every hit is inference not re-paid. |
| `data/jobs-snapshot.json` (978 KB) | Packaged snapshot of scanned jobs; let the UI render before any scan runs. |
| `data/viewed_jobs.json` | Viewed-job UIDs, format `ats:company:job-id`. |
| `data/brandfetch_logo_cache.json` | Resolved company logo URLs (Brandfetch, logo.dev fallback). |

## Cache fingerprinting

`analysis_cache.json` is keyed by a SHA-256 of:

```
ANALYSIS_PROMPT_VERSION | OLLAMA_MODEL | title | location | team |
salary_context | description[:8000]
```

Both the prompt version and the model are in the key, so changing either
invalidates cleanly rather than serving analyses from a different prompt. Keep
this scheme or the cache is worthless.

## Credentials

`.env` (scanner) and `.env.local.web` (frontend) are preserved with real keys —
both are gitignored, keep them that way.

```
LOGO_DEV_PUBLISHABLE_KEY, BRANDFETCH_SECRET_API_KEY, SCANNER_API_TOKEN
OPENROUTER_API_KEY, OPENROUTER_MODEL
```
