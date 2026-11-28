# Requested company career feeds

The selectable **Official company career sites** catalog now contains the 25
requested employers, plus the existing ASML entry. Each row keeps the official
career URL in `source_url` and the public listing host/tenant in `slug` when
the board requires one.

| Company | Listing method | Official source |
| --- | --- | --- |
| AMD | Jibe JSON (`/api/jobs`) | [AMD jobs](https://careers.amd.com/careers-home/jobs/) |
| Google | First-party JobPosting JSON-LD fallback | [Google Careers](https://careers.google.com/jobs/results/) |
| Adobe | Avature portal | [Adobe jobs](https://careers.adobe.com/us/en/search-results) |
| Oracle | Oracle Candidate Experience API | [Oracle jobs](https://careers.oracle.com/en/sites/jobsearch) |
| Meta | Eightfold PCSX search | [Meta jobs](https://www.metacareers.com/jobs) |
| Microsoft | Eightfold PCSX search | [Microsoft jobs](https://apply.careers.microsoft.com/careers?domain=microsoft.com) |
| NVIDIA | Eightfold PCSX search | [NVIDIA jobs](https://jobs.nvidia.com/) |
| Tesla | First-party JobPosting JSON-LD fallback | [Tesla jobs](https://www.tesla.com/careers/search) |
| Qualcomm | Eightfold PCSX search | [Qualcomm careers](https://careers.qualcomm.com/careers) |
| Intel | Workday CXS API | [Intel jobs](https://jobs.intel.com/en/) |
| Uber | Oracle Candidate Experience API | [Uber careers](https://www.uber.com/us/en/careers/) |
| Cloudflare | Greenhouse board API | [Cloudflare jobs](https://job-boards.greenhouse.io/cloudflare) |
| Cisco | Workday CXS API | [Cisco jobs](https://jobs.cisco.com/jobs/SearchJobs/) |
| Salesforce | Workday CXS API | [Salesforce jobs](https://careers.salesforce.com/en/jobs/) |
| Databricks | Greenhouse board API | [Databricks jobs](https://www.databricks.com/company/careers/open-positions) |
| SAP | SuccessFactors search/detail pages | [SAP jobs](https://jobs.sap.com/en/jobs/) |
| Palantir | Lever postings API | [Palantir roles](https://www.palantir.com/careers/open-roles/) |
| Apple | Apple public careers API | [Apple jobs](https://jobs.apple.com/en-us/search) |
| ServiceNow | SmartRecruiters API | [ServiceNow jobs](https://careers.servicenow.com/jobs/) |
| Airbnb | Greenhouse board API | [Airbnb positions](https://careers.airbnb.com/positions/) |
| PayPal | Workday CXS API | [PayPal jobs](https://paypal.wd1.myworkdayjobs.com/jobs) |
| Lyft | Greenhouse board API | [Lyft careers](https://www.lyft.com/careers) |
| Stripe | Greenhouse board API | [Stripe jobs](https://stripe.com/jobs/search) |
| Atlassian | Atlassian consolidated JSON feed | [Atlassian jobs](https://www.atlassian.com/company/careers/all-jobs) |
| IBM | IBM hybrid v1/v2 API (plus selectable methods) | [IBM careers](https://www.ibm.com/careers/search) |

Google and Tesla do not publish a stable documented bulk API. Their adapters
therefore consume JobPosting JSON-LD exposed by the official search page; if
either site removes that markup, the scan fails closed instead of silently
claiming complete coverage. IBM remains the only company with separate method
selectors and the hybrid coverage reconciliation described in
[`ibm-careers.md`](ibm-careers.md).

NVIDIA's official page identifies Eightfold as its powered-by platform, but it
has intermittently returned “Failed to load positions.” The Eightfold adapter
now retries the PCSX endpoint and falls back to Eightfold's legacy public list
endpoint, then hydrates descriptions through the public position-details route.
ASML's adapter uses the official Sitecore Discover feed and paginates until the
board's reported total, matching the official page's current 600+ global
results ([ASML job search](https://www.asml.com/en/careers/find-your-job)).

## Additional requested employers

The second requested batch is also in the same catalog: Capital One, Visa,
Intuit, Hewlett Packard Enterprise, Palo Alto Networks, Autodesk, TikTok,
Motorola Solutions, Pinterest, Sony Interactive Entertainment, Square, Snap
Inc., Google DeepMind, Lenovo, Dropbox, Block, Sony, Sony Pictures
Entertainment, LinkedIn, Dell Technologies, HashiCorp, and Coinbase. Their
sources are the official Workday, SmartRecruiters, Avature, Greenhouse,
first-party JSON-LD, or PlayStation career feeds recorded in
`data/companies_direct.csv`.

The third batch is now included as well: Samsung Semiconductor, Samsung
Electronics, Samsung Research America, CBRE GWS, CBRE, Walmart,
Deloitte, EY, AWS, JPMorganChase, Bank of America, T-Mobile, Wells Fargo,
Citi, AT&T, Morgan Stanley, Goldman Sachs, Medtronic, Ford, Accenture,
CrowdStrike, Netflix, General Motors, Scale AI, Applied Materials, Datadog,
Pfizer, Johnson & Johnson, Anthropic, Broadcom, Disney, Waymo, Electronic
Arts, Fortinet, Plaid, Asana, Spotify, UnitedHealth Group, Walmart Global
Tech, SAS, Cohere Health, Disney Studios, DHL, GitHub, and VMware.

The fourth batch is included too: John Deere, Kaiser Permanente, Costco
Wholesale, Starbucks, Comcast, Target, Cardinal Health, ADP, Nike, Siemens
Healthineers, The Home Depot, Honeywell, Stryker, GE HealthCare, Merck,
Siemens, American Express, Philips, Delta Air Lines, S&P Global, Elastic,
Siemens Energy, Workday, Toyota North America, American Airlines,
Kimberly-Clark, Syneos Health, Zoom, Alaska Airlines, MongoDB, The Cigna
Group, Hyundai AutoEver America, Nissan Motor Corporation, Zscaler, Airbus,
Cigna Healthcare, Workday Adaptive Planning, American Honda Motor Company,
The Estée Lauder Companies, and Southwest Airlines. Existing rows for AT&T,
CBRE, Lenovo, Samsung Electronics, Samsung Semiconductor, Samsung Research
America, and CBRE GWS remain deduplicated and active.

The selectable catalog is now merged into the single **Top** dataset. It
combines the canonical and broader retained official-careers rows; the two
source files remain hidden provenance files rather than separate selectors.
