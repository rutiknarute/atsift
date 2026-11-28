# Career board repairs

Live verification: November 25, 2026 (America/Los_Angeles).

All companies below now live in **Top**. Their duplicate Top 2 entries were removed.

| Company | Retained feed / change | Verification |
|---|---|---|
| The Home Depot | Workday `CareerDepot` | Listing API returned 957 jobs |
| Kimberly-Clark | Workday `GLOBAL` | Listing API returned 137 jobs |
| GE HealthCare | Workday `gehc.wd5` / `GEHC_ExternalSite` | Listing API returned 1,101 jobs |
| Merck | Workday `msd.wd5` / `SearchJobs` | Listing API returned 827 jobs |
| Toyota North America | Workday `toyota.wd503` / `TMNA` | Listing API returned 143 jobs |
| American Express | Oracle `egug` / `CX_1` | Two listing pages returned 200 jobs |
| John Deere | SuccessFactors `jobs.deere.com` | Two listing pages returned 50 jobs; detail date and 4,815-character JD verified |
| United Airlines | Official Phenom search | Full pagination returned 140 jobs; 5,785-character JD verified |
| Hyundai AutoEver America | Official JazzHR board | 82 listings; detail date, location and full JD verified |
| Kaiser Permanente | Official job sitemap + detail schema | 2,871 job URLs; detail date and 8,242-character JD verified |
| American Honda | Official Phenom search | Full pagination returned 320 jobs; 6,454-character JD verified |
| Estée Lauder | Eightfold, corrected API domain `elcompanies.com` | 220 jobs within adapter horizon; 6,279-character JD verified |
| Siemens Energy | Official Avature `Jobs` / `FolderDetail` | 2,020 listings; detail country and 3,971-character JD verified |
| Sony Pictures Entertainment | Existing Workday, shared request pacing | Listing API returned 84 jobs |
| Genesys | Existing Workday, shared request pacing | Listing API returned 194 jobs |
| Philips | Existing Workday, shared request pacing | Listing API returned 771 jobs |
| Nissan Motor Corporation | Existing Workday, shared request pacing | Listing API returned 372 jobs |
| Siemens | Official Avature search | Result cards verified; complete pagination still requires verification |
| Siemens Healthineers | Official Phenom search | Search contains 943 jobs; intermittent empty pagination payloads prevent a complete verified scan |
| ADP | Official current site | Job pages return HTTP 403 browser challenges; existing Workday mapping remains unresolved |
| Delta Air Lines | Official Avature portal | Portal returns HTTP 202 challenge page; extraction remains blocked |
| American Airlines | Official SuccessFactors portal | Search returns a maintenance notice without job rows; extraction remains blocked |

Listing API samples verify endpoint availability and response shape. They do not establish full pagination for every Workday board. Full pagination and detail checks are stated separately above. Counts are snapshots and will change.

Workday requests now share a concurrency limit of two and request spacing. Existing retries honor provider backoff; a final HTTP 429 adds a shared cooldown. Provider throttling can still occur.

The parsers reject missing listing payloads, repeated Phenom pages and pagination safety-limit exhaustion instead of reporting incomplete responses as successful empty boards. Original posting dates come from the source job metadata; sitemap `lastmod` is ignored.

## Review of 2026-11-26

Each row below was read through the scanner's own adapter after the change.

| Company | Catalog | What was wrong | Now |
|---|---|---|---|
| Google, Google DeepMind | Top | Placeholder adapter looked for JSON-LD on the landing page | Dedicated adapter reads the results page's embedded job data (US filter, newest first); 440 and 80 postings |
| Meta | Top | Filed as Eightfold; Meta does not use it | `meta` adapter: job sitemap plus each role's JSON-LD, cached in `data/meta_jobs_cache.json`; 1,378 postings. First read about 6.5 minutes, later reads seconds |
| SAP | Top | SAP left the SuccessFactors layout | `sitemap_jobs` on `https://jobs.sap.com/en/jobs/sitemap.xml`; 1,096 postings, dated from each page's JSON-LD |
| ADP | Top | Workday tenant `adp.wd5` does not exist (HTTP 422) | `sitemap_jobs` on `https://jobs.adp.com`; 836 postings |
| ASML | Top | Sitecore search key was rotated (HTTP 401) and now needs a bearer token | Workday `asml.wd3` / `ASMLEXT1`, the board ASML's own pages link to; 843 postings |
| American Airlines | Top | Adapter mistook the "Tech Ops & Maintenance" menu for a maintenance notice; the site renders results from a JSON endpoint | SuccessFactors unified search (`/services/recruiting/v1/jobs`); 71 postings with dates |
| Airbus | Top | Workday rate limit (HTTP 429) during an unpaced scan | Unchanged address; provider pacing and wait-and-retry |
| Adobe, Dell, Ford, Honeywell, Costco, Starbucks, Netflix, UnitedHealth Group, DHL, Sony Interactive Entertainment | Top | Wrong platform or address | Workday, Oracle, Oracle, Oracle, Jibe, Eightfold, Eightfold (legacy API), sitemap, Phenom, Greenhouse |
| NVIDIA, Qualcomm | Top / Dream | Eightfold adapter sent the career-site host as the tenant domain | Adapter sends the company domain |
| Logitech, Mastercard, Yahoo, Nielsen, Rivian, Ericsson, Spectrum, Nokia | Top 2 | Tokens the ATS accepted but did not know (empty "success"), or wrong platform | Workday, Workday, Workday, SmartRecruiters, Jibe, Eightfold, sitemap, Oracle |
| Goldman Sachs | Dream | Was in Top | Moved to Dream, same Oracle board; 200 postings |

Not readable, and removed from Top (see `catalog-removals.md`): Tesla, Delta Air Lines, CBRE, CBRE GWS, TikTok, Electronic Arts.

Still open in Top 2: Volvo Group (HTTP 403 to the scanner), Bloomberg (Avature lists roles but publishes no dates; row still points at an empty SmartRecruiters token), WTW and Airtable (correct board not found).

### Scanner changes behind these

- **Workday paging.** `total` is 0 on later pages for many tenants and capped at 2,000; the old loop stopped after two pages (40 postings). Paging now ignores later totals, stops after two consecutive pages outside the 7-day window, and keeps the pages already read if a later page fails.
- **Provider lanes** (`scanner/http.py`). Workday, Greenhouse, Workable and SmartRecruiters each share a concurrency cap and request spacing, and an HTTP 429 pauses the whole provider and retries (5/15/30/60 s) instead of failing the board. Scans interleave companies by provider so one slow provider does not starve the rest.
- **`scripts/audit_boards.py <catalog>`** reads every board once and reports ok / empty / dead / failed without touching the job store.

