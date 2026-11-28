# ATSift: key differentiators

> **Update, 2026-11-28:** local AI screening (Ollama, `llama3.2:3b`) was removed. Screening is rule-based only; any mention of Ollama, a local model, "Full" mode or the analysis cache below describes the earlier design.

## The central differentiator

ATSift combines **live, first-party career-board scanning** with **posting-level
US-location and F-1/OPT eligibility screening** in one workflow.

That is the most important thing about the project. It does not merely answer:

> “What jobs match my keywords?”

It tries to answer:

> “Which fresh jobs are realistically worth my time as an F-1/OPT applicant?”

This is an honest positioning statement. Other products provide parts of this
experience: some offer visa-oriented filters, while others aggregate live
employer career sites. ATSift’s strongest advantage is the combination of these
capabilities with direct ATS retrieval, posting freshness, location validation,
and job-description evidence.

## 1. It scans the source instead of depending on a stale job index

ATSift reads public ATS and company-career endpoints directly. The scanner has
adapters for multiple source families, including Greenhouse, Ashby, Workday,
Lever, SmartRecruiters, iCIMS, Eightfold, Jibe, Oracle, SuccessFactors,
Avature, IBM, and first-party career pages.

This matters because the product’s freshness is based on the source posting,
not solely on when a third-party job board indexed it. The system can preserve
the employer’s original posting URL and source-specific metadata.

Honest qualification: other tools also retrieve jobs from employer sites. The
differentiator is the depth of ATS-specific integration combined with the
eligibility pipeline described below.

## 2. Freshness is a core product rule, not just a display filter

The selected timeframe drives the scan itself. The scanner filters postings by
their source posting date during board preparation, before expensive detail
fetching and analysis.

The supported lookback window is bounded to a maximum of seven days, with a
24-hour default. This makes “recent” a data-collection constraint rather than
just a label shown after an old catalog has already been collected.

## 3. It evaluates eligibility at the job level

ATSift does not assume that every job from a company has the same work-
authorization policy. Each posting can be screened using its own location,
description, citizenship language, clearance requirements, sponsorship wording,
and other eligibility evidence.

This is more useful than a company-only label because one employer can have:

- a role open to OPT candidates;
- another role requiring US citizenship;
- another role requiring a security clearance; and
- another role that is remote but restricted to a particular country.

## 4. It separates US-location verification from generic “remote” language

The system treats location as a screening problem, not a simple keyword match.
Structured source fields are preferred. Clearly non-US roles can be rejected
before detail requests. Ambiguous locations require further confirmation, and
unresolved roles are withheld from the publishable US result set.

The frontend repeats defensive location filtering for legacy or packaged data.
This fail-closed behavior is important for an F-1/OPT user because a misleading
“remote” label can waste the entire application effort.

## 5. It exposes the reason a job may be unsuitable

The analysis schema includes an `opt_blocking_line` field. The fallback logic
also searches the posting text for evidence such as:

- no current or future sponsorship;
- inability to sponsor;
- US-citizens-only language;
- permanent-resident-only language; and
- security-clearance requirements.

The result is intended to show the user why a posting may be closed to them,
not merely display a binary red or green label without explanation.

## 6. It uses deterministic rules before AI

ATSift does not ask a language model to decide everything. Cheap and repeatable
logic runs first:

1. title/category matching;
2. seniority exclusions;
3. non-US location rejection;
4. detail hydration only when needed;
5. date-window filtering; and
6. deterministic evidence extraction for experience, skills, salary, and
   blockers.

AI is used where interpretation helps, especially for ambiguous location and
job-description analysis. This reduces cost, improves explainability, and
limits the damage of model mistakes.

## 7. It is built for a high-volume scan without making hosted AI inference the
   operating cost

Bulk analysis uses local Ollama inference, currently defaulting to
`llama3.2:3b`. The analysis cache fingerprints the prompt version, model, and
job fields, so unchanged postings do not need to be analyzed again.

The tradeoff is deliberate: local inference may be slower or less capable than
a large hosted model, but it avoids sending thousands of job descriptions to a
paid API. The interactive Scout uses a separate hosted model because it handles
lower-volume, user-facing conversations where response quality matters more.

## 8. Results appear incrementally while the scan is still running

Board retrieval runs through a bounded worker pool while a single screening
thread consumes ready postings. The dashboard can receive persisted result
updates before the entire catalog has completed.

This changes the experience from:

```text
wait for the entire catalog -> receive one large result dump
```

to:

```text
start scan -> see confirmed jobs arrive -> continue browsing while scanning
```

The queue is bounded so fast board retrieval cannot grow memory without limit.

## 9. It treats incomplete source coverage as a technical failure when needed

Most boards are isolated: one unavailable board is recorded as an error while
the rest of the scan continues. IBM is stricter because its special retrieval
methods attempt complete-board reconciliation. If required coverage cannot be
verified, the IBM-only scan fails rather than publishing a misleading partial
inventory.

This is an important quality distinction: the system does not always interpret
“some rows returned” as “the board was successfully scanned.”

## 10. It has source-specific protections instead of one generic scraper

The adapters and tests account for real source problems, including:

- rate limits and retry-after behavior;
- repeated or truncated pages;
- changed response shapes;
- pages whose first results are old or featured rather than newest;
- unstable posting order;
- missing or unreliable dates;
- transient 404/410 responses;
- public pages that require browser transport; and
- detail pages that disappear between listing and hydration.

The practical advantage is resilience. The scanner is not based on one generic
HTML parser that silently returns an empty result when a provider changes.

## 11. The result record is richer than a title, company, and URL

Each normalized job can carry:

- stable identity;
- ATS/provider;
- company and company slug;
- title and team;
- location and location verdict;
- posting timestamp and current age;
- complete or hydrated description;
- salary context;
- matched role categories;
- required experience and minimum years;
- degree and qualification evidence;
- key technical skills;
- ATS/resume keywords;
- OPT eligibility and blocking line;
- salary and team summary; and
- a practical application tip.

This turns the dashboard into a triage tool rather than a directory of links.

## 12. The Job Scout is constrained to real scanned results

The conversational Scout has one read-only search tool. It searches jobs that
ATSift has already scanned or the packaged snapshot when the scanner is offline.
It cannot trigger a scan, invent a job, or manufacture a URL.

The tool performs deterministic keyword, location, OPT, and experience filters;
the model interprets the user’s natural-language request and explains the
returned matches. This is safer than allowing the model to browse freely and
present unsupported job claims.

## 13. It degrades cleanly when the live scanner is unavailable

The Next.js application health-checks the scanner rather than assuming that a
configured URL is reachable. If the scanner is down, the dashboard can still
show a packaged sample and the Scout can clearly identify snapshot results.

The Run action is unavailable when a live scanner cannot be reached, avoiding a
false promise that a scan has started.

## 14. It preserves application context without requiring an account system

Viewed/applied state is keyed by the stable job UID. Clicking Apply can mark a
posting as viewed so the user can distinguish jobs already opened from jobs
still requiring attention.

This is intentionally lightweight and local. It is useful for a single-user
workflow but is not presented as a multi-user account or CRM system.

## 15. It is designed around the user’s actual decision, not generic search

Most job search products optimize for discovery volume. ATSift optimizes for
reducing wasted applications and wasted reading time.

Its pipeline is therefore ordered around the user’s real decision:

```text
Is it fresh?
    -> Is the role actually US-based?
        -> Does the title fit?
            -> Does the description block OPT/candidacy?
                -> Is it worth opening and applying?
```

That decision-oriented ordering is the project’s product philosophy.

## 16. The most defensible one-line positioning

> ATSift is a live ATS-level job scanner that turns fresh employer postings into
> an eligibility-aware shortlist for F-1/OPT applicants.

## What ATSift should not claim

For honest positioning, avoid saying:

- “No other tool has visa filters.” Some platforms do.
- “No other tool scans employer career sites.” Live career-site aggregation
  already exists.
- “Every result is guaranteed OPT-friendly.” Job descriptions can be vague,
  incomplete, or wrong; ATSift provides screening evidence, not legal advice.
- “Every public job is captured.” Provider outages, challenges, pagination
  changes, and source-specific limitations remain possible.
- “The AI makes the final eligibility decision.” The implementation combines
  deterministic rules, source evidence, and model analysis.

The strongest and most credible claim is the **combination**: live source-level
freshness plus posting-specific US and F-1/OPT triage, delivered with a pipeline
that is transparent about uncertainty and source failure.

## Market context

The market already contains products with overlapping pieces. For example,
F1Work presents itself as a platform for F-1, OPT, and H-1B candidates and
offers visa-oriented filtering. LiveJobHunter and Jobven emphasize fresh jobs
from employer career sites. Apify offers ATS-focused career-site extraction as
a general-purpose scraping product.

Those examples reinforce the honest positioning: ATSift should not claim that
each individual capability is unprecedented. Its opportunity is to combine
source freshness, ATS breadth, job-level geography, explicit blocker evidence,
local analysis, incremental scanning, and a constrained Scout into one focused
F-1/OPT application-triage workflow.

## Final summary

The “crazy good” part of ATSift is not one isolated feature. It is the fact that
the entire system is optimized around one high-value question:

> “Should I spend my limited time applying to this specific posting right now?”

The project answers that question using fresher source data, richer posting
evidence, and immigration-aware screening than a normal keyword job search.
