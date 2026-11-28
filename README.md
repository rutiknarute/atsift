<div align="center">

<img src="web/src/assets/atsift-logo.png" alt="ATSift" width="300">

**Pick a timeframe. Hit run. Get the jobs that are still worth applying to.**

A job-board scanner that sweeps 41,001 public career boards, keeps only the
roles posted inside the window you chose, and tells you before you click
whether the job is actually US-based and whether it will take an F-1/OPT
candidate.

### 🔗 [**atsift.vercel.app**](https://atsift.vercel.app)

<sub>The live link runs in snapshot mode — a packaged sample of 491 real
postings, so you can use the whole interface without a scanner behind it.
[Why](#about-the-deployment).</sub>

</div>

---

## Latest expansion and performance update

The scanner now offers **41,001 boards**, including **13,717 additional verified
company entries with positive listing evidence**. The former **Expanded companies** catalog is retired from the
scan selector because its coverage was not reliable enough for production use.
and familiar employers such as Samsung Electronics, Toyota, Miele, Tencent,
and Booking Holdings. Most added companies are smaller international employers;
US eligibility is still checked per job.

**Fast · posting rules** skips the local AI queue, with **Full · local AI
analysis** available when needed. Bounded scheduling, fewer disk writes, cached
result normalization, and lighter UI rendering reduce scan and browsing overhead.
A controlled 2,000-board/8,000-record benchmark ran **7.33× faster**; actual ATS
response times still determine live scan speed.

See [the expansion evidence, benchmark, and rebuild commands](docs/expansion-and-performance.md).
The project history below describes the earlier 26,148-board implementation.

## Why I built this

I'm on an F-1 visa. That means two questions decide whether an application is
worth my evening, and job boards answer neither of them:

1. **Is this role actually in the US?** "Remote" shows up on a posting that
   turns out to be Remote–Poland.
2. **Will they sponsor, or at least take OPT?** Most postings don't say. The
   ones that do bury it in the last paragraph, or in a checkbox you only reach
   after twenty minutes of filling in your work history.

And there's a third thing nobody tells you: **timing**. A posting that's three
days old has hundreds of applicants ahead of you. Recruiters work the pile
top-down and stop. If you're not early, you're not really applying — you're
just filing.

So my actual routine was: open twenty career pages I'd bookmarked, scroll each
one, open the promising ones in tabs, read the fine print, close most of them.
Forty-five minutes to find maybe two jobs worth the effort. Every single day.
That's the thing I wanted to delete.

## Why not just use LinkedIn

I tried. Here's where the big boards fall down for this specific problem:

| | LinkedIn / Indeed | ATSift |
|---|---|---|
| **How fresh?** | "Past 24 hours" is a filter on a stale index. Reposts and ghost jobs sit at the top. | The window *is* the scan. It reads the boards live and only keeps what was posted inside 1 hour to 7 days. |
| **Where's the job really?** | Whatever the recruiter typed. "Remote" means nothing. | Every posting gets a location screen, and the ambiguous ones go to a model that reads the description. |
| **Will it take OPT?** | Not a filter that exists. You find out at the end of the form. | Citizenship / clearance / green-card / no-sponsorship clauses are pulled out of the text and shown as one red line on the card. |
| **Coverage** | Only what companies chose to syndicate — and plenty don't. | Goes straight to the source: 26,148 boards across 16 live ATS/API adapters. |
| **Seniority noise** | "Entry level" returns roles asking for 8 years. | Senior / staff / principal / lead / manager / director titles are excluded before anything is even read, and the years-of-experience line is extracted so you can filter on it. |

The honest summary: the big boards are a **search engine over an index**.
ATSift is a **crawler over the actual ATS APIs**. That's why it can promise
freshness — there's no index in between to go stale.

## The project, in STAR

**Situation** — Job hunting on an F-1 visa, where being late to a posting and
being ineligible for it are the two ways to waste an evening. Existing boards
solve neither. Manually checking career pages worked but cost about 45 minutes
a day and still missed things, because I could only realistically keep an eye
on twenty or so companies.

**Task** — Build something that answers "what went up recently, is in the US,
and will take me?" across thousands of companies instead of twenty — fast
enough to run before work, and cheap enough that I'd actually keep running it.

**Action** —
- Built a Python scanner with one adapter per ATS/API family (16 of them), reading the
  same public JSON endpoints the companies' own career pages use.
- Assembled and cleaned a catalog of **26,148 boards** — deduplicated by
  ATS + slug and live-checked against each public hiring source. U.S. location
  is evaluated per posting rather than assumed from the company name.
- Wrote a boolean title filter (category keywords AND NOT seniority terms) so
  the expensive steps never see a role I couldn't take anyway.
- Ran per-job screening on a **local Llama 3.2 3B through Ollama**, because
  this is thousands of calls per scan and a hosted API would have made the
  whole idea unaffordable. More on that below.
- Rebuilt the pipeline so each posting runs end-to-end on its own and appears
  the moment it clears, instead of the UI sitting on a spinner until the whole
  catalog finished.
- Added a conversational agent over the results, so I can ask "React roles
  under 2 years that don't block OPT" instead of driving filter dropdowns.

**Result** — A scan of the full Workday catalog — **1,098 boards, 12-hour
window** — completed in **42 minutes**, surfacing **160 postings**, of which
**124** cleared US-location and eligibility screening. The daily 45 minutes of
manual clicking is gone; I read a list instead. And because screening runs
locally, a scan of that size costs **$0 in inference**.

> Workday is the slowest adapter — it's a paged POST API, one request per
> 20 jobs. The token-based boards are considerably quicker per board.

## How a scan actually works

The important design decision is that **every posting runs the whole pipeline
on its own**. Nothing waits for the catalog to finish.

```
fetch board → title match → time window → location screen → fetch JD → LLM → listed
   26,148      keywords,      6–72h        regex, free      only for   only for
   boards      minus senior                                 survivors  survivors
```

Each step only sees what survived the previous one. That ordering is the whole
reason this is affordable: by the time a posting reaches the language model,
thousands of others have already been eliminated for free by string matching.

The first version did this in phases — sweep everything, then screen
everything, then read everything. It worked, but you stared at a progress bar
for the entire scan and got all the results in one dump at the end. Now the
board sweep and the screening overlap: results start appearing seconds in and
the list grows while the scan is still running. Same total work, completely
different to actually use.

## The two-model split

This is the part I'd most want to talk through in an interview.

**Bulk screening runs locally on `llama3.2:3b` via Ollama.** A scan puts
hundreds to thousands of job descriptions through a model. At hosted per-token
prices that's a real bill every single morning, for a tool I built to use
daily. A 3B model running on my own machine is slower per call and not as
sharp — but it's free, it's private, and latency genuinely doesn't matter when
the work is already happening in the background. Analyses are cached by a
fingerprint of prompt version + model + job fields, so re-scans don't re-pay
for work already done.

**The conversational Scout runs on a hosted model** (Llama 3.3 70B via
OpenRouter). Opposite trade: it's one call, you're waiting on it, and quality
is the entire point. Paying per token is completely fine when there's a human
watching the cursor blink.

I also don't trust either model further than I have to. Anything that can be
decided deterministically is: the years-of-experience label and the
eligibility blockers are regex and rules over the posting's own words, layered
on top of the model output rather than taken from it. The model fills gaps; it
doesn't get the final say.

## The AI Job Scout

There's a chat agent in the bottom-right corner. It only ever answers from
roles the current scan actually found — it can't invent a job.

Ask it things like:

- *"Entry-level React roles from the last day"*
- *"Data engineer jobs that don't block OPT"*
- *"AI/ML roles needing under 2 years"*

It answers in plain English and links straight to the posting. It exists
because filter dropdowns are fine when you know exactly what you want, and
useless when what you want is "something like the last one, but less senior".

## What you get per role

Each result card shows what I'd otherwise have to open the posting to learn:

- **Required experience**, condensed — `5+ years`, `1–2 years`, `Not listed` —
  pulled out of the description rather than the title
- **A red one-liner if the posting rules you out**, e.g. *Requires US
  citizenship — closed to F-1/OPT*, or a security-clearance requirement
- **When it was first published**, and how long ago
- **Where it actually is**, after the location screen
- **Q&A and Summary** panels — degree, qualifications, salary if listed, key
  tech, the ATS keywords worth mirroring in your résumé
- **Apply now**, which flips to **Already Applied** with a tick once clicked,
  so you don't open the same job twice next morning

## Stack

**Scanner** — Python 3.13, Flask, `ThreadPoolExecutor` for the board sweep,
a single-consumer queue for screening (the local model is one resource), Ollama
+ `llama3.2:3b`.

**Dashboard** — Next.js 16 (App Router, Turbopack), React 19, TypeScript,
Tailwind CSS v4, Vercel AI SDK for the streaming chat.

**Access** — no login. The dashboard opens directly; anyone who can reach the
URL can browse results, start scans, and use the Scout.

**Tests** — 85 backend tests covering the boolean search, the date window, each
ATS adapter, location screening, experience extraction, and the incremental
publishing behaviour.

## Running it yourself

### 1. The scanner

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
ollama pull llama3.2:3b
python app.py                  # http://127.0.0.1:5057
```

Keep Ollama running while scanning. If the Ollama desktop app is not running,
start its server in another terminal with `ollama serve`.

> Port 5057 and not Flask's usual 5000 on purpose: on macOS, AirPlay Receiver
> binds 5000 and answers `403`, which looks *exactly* like a dead scanner to
> the dashboard's health probe. That one cost me an embarrassing amount of
> debugging.

**Restart the scanner after changing anything under `scanner/`.** Python
imports a module once, so an edited adapter keeps running its old code until
the process comes back — and the only symptom is wrong output, which looks
identical to a bug in the new code. `GET /api/health` reports `stale: true`
when the source on disk is newer than the running process:

```bash
curl -s localhost:5057/api/health | grep -o '"stale":[a-z]*'
```

### 2. The dashboard

```bash
cd web
npm install
npm run dev                    # http://localhost:3000
```

Run the backend and dashboard in separate terminals, then open
`http://localhost:3000`.

`web/.env.local`:

```
SCANNER_API_BASE_URL=http://127.0.0.1:5057
SCANNER_API_TOKEN=<same value as the scanner's>
OPENROUTER_API_KEY=<key>
OPENROUTER_MODEL=meta-llama/llama-3.3-70b-instruct
LOGO_DEV_PUBLISHABLE_KEY=<public Logo.dev key>
```


### Verify the setup

```bash
source .venv/bin/activate
python -m pytest tests/ -q

cd web
npm run lint
npm run build
```

## About the deployment

**Only `web/` is deployed.** The scanner can't go serverless — it's
long-running and stateful, holds a cancel event in memory, streams progress,
and needs Ollama resident on the machine. A serverless function that dies after
60 seconds can't sweep 18,000 boards.

So the live link runs in **snapshot mode**: it serves a packaged sample of 491
real postings from an earlier scan, so you can see and use the whole interface
— filters, cards, eligibility flags, the Scout — without a Python process
behind it. Run a live scan by starting the scanner locally, as above.

If you want to see a scan actually run, there's a
**[second deployment](https://beone-theta.vercel.app/)** whose screening is
wired to a hosted Llama model instead of a local one — no Ollama to keep
resident, so it can scan on demand.

The dashboard decides this with a health probe rather than by whether a URL is
configured, because a URL that merely parses is not a reachable scanner.

## Things I'd do next

- Push the scanner onto a small always-on box so scans can be scheduled instead
  of triggered, with a morning digest.
- Replace the snapshot on the live demo with a read-only feed from that box.
- Add general-purpose Taleo and Comeet adapters.
- Let the Scout act, not just answer: "track this company" and have the next
  scan prioritise it.

## Repo layout

```
├── app.py                  Entry point
├── scanner/
│   ├── boolean_search.py   ← the filter that defines the product
│   ├── ats/                One adapter per board, plus dispatch
│   ├── scan.py             The sweep and the per-posting pipeline
│   ├── analysis.py         Ollama screening, cached by fingerprint
│   ├── locations.py        US screening
│   ├── experience.py       Deterministic experience extraction
│   └── web.py              Flask routes
├── data/                   Company catalogs and the packaged sample
├── tests/                  85 backend tests
└── web/                    Next.js 16 dashboard
```

## API

| Route | |
|---|---|
| `GET /api/health` | Liveness; no token required |
| `GET /api/meta` | Categories, catalogs, timeframe options |
| `GET /api/status` | Live scan progress |
| `GET /api/jobs?lookback_hours=24` | Stored results |
| `POST /api/scan` | `{lookback_hours, dataset, categories}` |
| `POST /api/scan/stop` | Cancel a running scan |

`/api/*` requires `Authorization: Bearer $SCANNER_API_TOKEN` whenever it's set.
Leave it unset only on `127.0.0.1`.

## Data

| File | |
|---|---|
| `data/companies_core_ats.csv` | 19,612 live boards on the original six reusable ATS platforms — Greenhouse 5,753 · Workable 3,477 · Ashby 3,578 · SmartRecruiters 2,369 · Lever 2,262 · Rippling 2,173 |
| `data/companies_enterprise_ats.csv` | 6,797 live boards on larger enterprise multi-tenant platforms — iCIMS 5,682 · Workday 1,103 · Oracle 6 · Jibe 2 · Avature 2 · SuccessFactors 2 |
| `data/companies_direct.csv` | 5 readable company-operated listing feeds — Apple Careers, ASML Careers, IBM Careers, Microsoft Careers (Eightfold PCSX, US postings), and Atlassian's direct listings feed |
| `data/companies_ibm.csv` | IBM-only selector, IBM Combined, which merges every IBM retrieval method into one scan; full-board coverage audit and date semantics in [IBM careers](docs/ibm-careers.md) |
| `data/companies_icims.csv` | 5,682 production iCIMS portal hosts, selected from 5,714 live-verified portals |
| `data/icims_boards_reference.csv` | Rich metadata for all 5,714 live iCIMS portals, including customer/tenant IDs, job sample counts, U.S. evidence, and exclusions |
| `data/icims_discovery_audit.csv` | All 11,739 iCIMS candidates and their accepted/rejected live-validation result |
| `data/companies_priority.csv` | 171 supplied source URLs, deduplicated at runtime to 150 scan targets |
| `data/job_boards_reference.csv` | All 77 rows and 10 source columns from the supplied `job_boards.csv`, including API URLs, methods, statuses, and notes |
| `data/companies_reference.csv` | Scan-ready normalization of those 77 companies; wrapper sites, missing Oracle site numbers, and dead candidate tokens are mapped to verified canonical boards |
| `data/companies_plus.csv` | 277 unresolved or unsupported boards, retained as a hidden review ledger rather than silently dropped |

The four active scan datasets contain 41,001 unique boards and are
deduplicated by ATS + slug. The older `companies.csv`, `companies_rippling.csv`,
`companies_workday.csv`, and `companies_icims.csv` partitions remain rebuild
inputs and provenance; run
`python3 scripts/consolidate_company_datasets.py` after changing one of them.

---

<div align="center">
<sub>Built by <a href="https://github.com/rutiknarute">Rutik Narute</a> — because forty-five minutes a day is a lot of minutes.</sub>
</div>
