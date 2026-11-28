# Duplicate entries removed

Removed 4,436 duplicate rows from selectable catalogs. Hidden import files remain provenance; every removed entry is recoverable from catalog-cleanup.json.

Current catalogs: Core ATS: 19,090, Enterprise ATS: 3,812, Top: 134, Top 2: 38.

IBM Jobs was hidden because IBM remains in Top.

| Removed company | Removed from | Retained company | Present in |
|---|---|---|---|
| The Walt Disney Studios | Top | The Walt Disney Company | Top |
| Cigna Healthcare | Top | The Cigna Group | Top |
| Workday Adaptive Planning | Top | Workday | Top |
| John Deere | Top 2 | John Deere | Top |
| Kaiser Permanente | Top 2 | Kaiser Permanente | Top |
| Costco Wholesale | Top 2 | Costco Wholesale | Top |
| Starbucks | Top 2 | Starbucks | Top |
| Comcast | Top 2 | Comcast | Top |
| AT&T | Top 2 | AT&T | Top |
| Target | Top 2 | Target | Top |
| Cardinal Health | Top 2 | Cardinal Health | Top |
| ADP | Top 2 | ADP | Top |
| Nike | Top 2 | Nike | Top |
| Siemens Healthineers | Top 2 | Siemens Healthineers | Top |
| The Home Depot | Top 2 | The Home Depot | Top |
| Honeywell | Top 2 | Honeywell | Top |
| CBRE | Top 2 | CBRE | Top |
| Stryker | Top 2 | Stryker | Top |
| GE HealthCare | Top 2 | GE HealthCare | Top |
| Merck | Top 2 | Merck | Top |
| Siemens | Top 2 | Siemens | Top |
| American Express | Top 2 | American Express | Top |
| Philips | Top 2 | Philips | Top |
| Lenovo | Top 2 | Lenovo | Top |
| Delta Air Lines | Top 2 | Delta Air Lines | Top |
| S&P Global | Top 2 | S&P Global | Top |
| Elastic | Top 2 | Elastic | Top |
| Siemens Energy | Top 2 | Siemens Energy | Top |
| Workday | Top 2 | Workday | Top |
| Toyota North America | Top 2 | Toyota North America | Top |
| American Airlines | Top 2 | American Airlines | Top |
| Kimberly-Clark | Top 2 | Kimberly-Clark | Top |
| United Airlines | Top 2 | United Airlines | Top |
| Samsung Electronics | Top 2 | Samsung Electronics | Top |
| The Estée Lauder Companies Inc. | Top 2 | The Estée Lauder Companies Inc. | Top |
| Syneos Health | Top 2 | Syneos Health | Top |
| Zoom | Top 2 | Zoom | Top |
| Alaska Airlines | Top 2 | Alaska Airlines | Top |
| Samsung Semiconductor | Top 2 | Samsung Semiconductor | Top |
| MongoDB | Top 2 | MongoDB | Top |
| The Cigna Group | Top 2 | The Cigna Group | Top |
| Hyundai AutoEver America | Top 2 | Hyundai AutoEver America | Top |
| Nissan Motor Corporation | Top 2 | Nissan Motor Corporation | Top |
| Zscaler | Top 2 | Zscaler | Top |
| Airbus | Top 2 | Airbus | Top |
| Cigna Healthcare | Top 2 | The Cigna Group | Top |
| CBRE Global Workplace Solutions (GWS) | Top 2 | CBRE Global Workplace Solutions (GWS) | Top |
| Samsung Research America | Top 2 | Samsung Research America | Top |
| Workday Adaptive Planning | Top 2 | Workday | Top |
| American Honda Motor Company, Inc. | Top 2 | American Honda Motor Company, Inc. | Top |
| Southwest Airlines | Top 2 | Southwest Airlines | Top |
| Sony Interactive Entertainment | Top 2 | Sony Interactive Entertainment | Top |
| Sony Pictures Entertainment | Top 2 | Sony Pictures Entertainment | Top |
| Sony | Top 2 | Sony | Top |
| Sony Music Entertainment | Top 2 | Sony Music Entertainment | Top |
| Morgan Stanley | Top 2 | Morgan Stanley | Top |
| Electronic Arts | Top 2 | Electronic Arts | Top |
| NBCUniversal Telemundo Enterprises | Top 2 | NBCUniversal | Top 2 |
| Fox Corporation | Top 2 | Fox Corporation | Top 2 |

Bulk-catalog removals: 2,984 Enterprise ATS rows and 1,393 Core ATS rows. See catalog-cleanup.json for the full board-by-board ledger.

## Review of 2026-11-26

Removed because the board no longer exists:

| Removed company | Removed from | Reason |
|---|---|---|
| HashiCorp | Top | Greenhouse board `hashicorp` returns 404; the company was acquired by IBM, which is already in Top. Previous row: `HashiCorp,greenhouse,hashicorp,https://www.hashicorp.com/en/careers` |

Removed from the bulk catalogs because the same board is now owned by a curated row:

| Removed row | Removed from | Retained company | Present in |
|---|---|---|---|
| `Dell,oracle,https://enterpriseplatform.dell.com/hcmUI/CandidateExperience/en/sites/careers` | Enterprise ATS | Dell Technologies | Top |
| `Ouryahoo,workday,https://ouryahoo.wd5.myworkdayjobs.com/careers` | Enterprise ATS | Yahoo | Top 2 |
| `The Nielsen Company,smartrecruiters,thenielsencompany` | Core ATS | Nielsen | Top 2 |
| `PlayStation Global,greenhouse,sonyinteractiveentertainmentglobal` | Core ATS | Sony Interactive Entertainment | Top |

## Unreadable boards removed from Top, 2026-11-26

These companies cannot be read without defeating bot protection, ignoring the site's stated rules, or guessing posting dates. Restore a row by adding it back to `data/companies_top.csv`.

| Company | Previous row | Why it cannot be read |
|---|---|---|
| Tesla | `Tesla,tesla,tesla,https://www.tesla.com/careers/search` | Akamai returns 'Access Denied' (HTTP 403) to every non-browser client, including its API |
| TikTok | `TikTok,tiktok,tiktok,https://lifeattiktok.com/search/?language=en` | lifeattiktok.com robots.txt is 'Disallow: /' for all agents |
| CBRE Global Workplace Solutions (GWS) | `CBRE Global Workplace Solutions (GWS),cbre_gws,cbre_gws,https://www.cbre.com/about/careers` | same site and challenge as CBRE |
| CBRE | `CBRE,cbre,cbre,https://www.cbre.com/about/careers` | AWS WAF browser challenge (HTTP 202) on careers.cbre.com, including robots.txt |
| Electronic Arts | `Electronic Arts,site_jsonld,ea,https://www.ea.com/careers` | jobs.ea.com lists roles but publishes no posting date on the list, the detail page or its feed, so freshness cannot be determined |
| Delta Air Lines | `Delta Air Lines,avature,https://delta.avature.net/en_US/careers,https://www.delta.com/us/en/careers/overview` | AWS WAF browser challenge (HTTP 202) on every page of delta.avature.net |

Goldman Sachs moved from Top to Dream (same Oracle board, `LateralHiring`).

Removed on request, 2026-11-26: `Domino's,smartrecruiters,dominos,` from Core ATS.

## Core ATS audit, 2026-11-26

A paced read of all 19,088 Core boards (`scripts/audit_boards.py core`): 13,645 returned postings, 4,460 were real boards with no openings, 981 were reported missing by their ATS, 2 failed on a network error.

- 980 boards the ATS reported missing (HTTP 404/410) on two separate reads were moved to `data/companies_retired.csv` (Greenhouse 388, Ashby 233, Rippling 167, Lever 123, Workable 24, plus names containing commas).
- 28 SmartRecruiters tokens that return zero postings and have no public careers page were moved to the same file.

Boards with zero openings but a valid board were kept. To restore a row, move it back from `companies_retired.csv`.

## Removed from Dream, 2026-11-27: no board of their own

| Company | Previous row | Where its jobs are now |
|---|---|---|
| VMware | `VMware,smartrecruiters,Vmware2,https://careers.smartrecruiters.com/Vmware2` | VMware's own SmartRecruiters board is dead (newest posting 2015). VMware is part of Broadcom, whose Workday board is already in the catalog as Broadcom. |
| Hulu | `Hulu,site_jsonld,https://join.disneycareers.com/global/en/hulu,https://join.disneycareers.com/global/en/hulu` | Hulu has no board of its own. Its roles are posted on Disney's careers site with no Hulu label or working keyword filter; Disney is already in the catalog as The Walt Disney Company. |
| Juniper Networks | `Juniper Networks,site_jsonld,https://jobs.juniper.net/careers,https://www.juniper.net/us/en/company/careers.html` | jobs.juniper.net now redirects to careers.hpe.com; Juniper roles are posted on HPE's board, already in the catalog as Hewlett Packard Enterprise. |
