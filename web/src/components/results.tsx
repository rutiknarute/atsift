"use client"

import { memo, useDeferredValue, useEffect, useMemo, useRef, useState } from "react"
import { ChevronDown, Search, SearchX } from "lucide-react"

import { JobCard } from "@/components/job-card"
import { ATS_LABELS } from "@/components/brand"
import { cn, formatWindow } from "@/lib/utils"
import type { CategoryId, Job } from "@/lib/types"

type ExperienceKey = "max1" | "max2" | "max3" | "min3"
type LocationKey = "us" | "california" | "new_york" | "seattle"

/*
  Filters on the years a posting actually requires. The three ceilings nest
  rather than partition — a 2-year role matches "0–2 years" and "0–3
  years" both. Checking several bands is an OR: any match includes the job.
*/
const EXPERIENCE_FILTERS: {
  id: ExperienceKey
  label: string
  match: (years: number | null) => boolean
}[] = [
  { id: "max1", label: "0–1 years", match: (years) => years !== null && years <= 1 },
  { id: "max2", label: "0–2 years", match: (years) => years !== null && years <= 2 },
  { id: "max3", label: "0–3 years", match: (years) => years !== null && years <= 3 },
  { id: "min3", label: "3+ years", match: (years) => years !== null && years >= 3 },
]

const LOCATION_FILTERS: {
  id: LocationKey
  label: string
  match: (job: Job) => boolean
}[] = [
  {
    id: "us",
    label: "United States",
    match: (job) =>
      job.location_verdict !== "NON_US" &&
      !/\b(?:india|bangalore|bengaluru|hyderabad|mumbai|new delhi|delhi|gurgaon|gurugram|chennai|pune|noida|kolkata|ahmedabad|chandigarh|kochi|coimbatore|indore|jaipur|lucknow|surat)\b/i.test(
        job.location ?? "",
      ),
  },
  {
    id: "california",
    label: "California",
    match: (job) => /\b(?:california|ca)\b/i.test(job.location ?? ""),
  },
  {
    id: "new_york",
    label: "New York",
    match: (job) => /\b(?:new york|ny)\b/i.test(job.location ?? ""),
  },
  {
    id: "seattle",
    label: "Seattle",
    match: (job) => /\bseattle\b/i.test(job.location ?? ""),
  },
]

type LevelKey = "entry" | "mid" | "senior" | "unknown"

// Read by the scanner from each title and its stated experience.
const LEVEL_FILTERS: { id: LevelKey; label: string }[] = [
  { id: "entry", label: "Entry" },
  { id: "mid", label: "Mid" },
  { id: "senior", label: "Senior" },
  { id: "unknown", label: "Level not stated" },
]

const ROLE_FILTERS: { id: CategoryId; label: string }[] = [
  { id: "software", label: "Software" },
  { id: "new_grad", label: "New Grad" },
  { id: "data_engineer", label: "Data Engineer" },
  { id: "ai_ml", label: "AI / ML" },
  { id: "gtm", label: "GTM" },
]

interface ResultsProps {
  jobs: Job[]
  source: "scanner" | "snapshot"
  lookbackHours: number
  scannedAt: string | null
  loading: boolean
  onApply: (uid: string) => void
}

export const Results = memo(function Results({
  jobs,
  source,
  lookbackHours,
  scannedAt,
  loading,
  onApply,
}: ResultsProps) {
  const [query, setQuery] = useState("")
  const deferredQuery = useDeferredValue(query)
  const [pagination, setPagination] = useState({ key: "", limit: 40 })
  const [roles, setRoles] = useState<Set<CategoryId>>(new Set())
  // Empty set reads as "no filter" rather than "match nothing" for both of
  // these — see `experience.size > 0` and `atsFilter.size > 0` below.
  const [experience, setExperience] = useState<Set<ExperienceKey>>(new Set())
  const [atsFilter, setAtsFilter] = useState<Set<string>>(new Set())
  const [levels, setLevels] = useState<Set<LevelKey>>(new Set())
  const [locations, setLocations] = useState<Set<LocationKey>>(
    new Set(["us"]),
  )

  const counts = useMemo(() => {
    const map = new Map<string, number>()

    for (const job of jobs) {
      for (const category of job.categories ?? []) {
        map.set(category, (map.get(category) ?? 0) + 1)
      }
    }

    return map
  }, [jobs])

  const experienceOptions = useMemo(
    () =>
      EXPERIENCE_FILTERS.map((band) => ({
        ...band,
        count: jobs.filter((job) =>
          band.match(job.analysis?.minimum_years ?? null),
        ).length,
      })),
    [jobs],
  )

  const levelOptions = useMemo(
    () =>
      LEVEL_FILTERS.map((entry) => ({
        ...entry,
        count: jobs.filter((job) => (job.analysis?.level?.key ?? "unknown") === entry.id).length,
      })),
    [jobs],
  )

  const roleOptions = useMemo(
    () =>
      ROLE_FILTERS.map((role) => ({
        ...role,
        count: counts.get(role.id) ?? 0,
      })).filter((role) => role.count > 0),
    [counts],
  )

  const locationOptions = useMemo(
    () =>
      LOCATION_FILTERS.map((filter) => ({
        ...filter,
        count: jobs.filter(filter.match).length,
      })),
    [jobs],
  )

  // Options are built from whatever ATS values are actually present, so the
  // list never offers a platform with zero results to pick from.
  const atsOptions = useMemo(() => {
    const map = new Map<string, number>()

    for (const job of jobs) {
      map.set(job.ats, (map.get(job.ats) ?? 0) + 1)
    }

    return [...map.entries()]
      .map(([id, count]) => ({
        id,
        count,
        label: ATS_LABELS[id] ?? (id || "Unknown ATS"),
      }))
      .sort((a, b) => b.count - a.count || a.label.localeCompare(b.label))
  }, [jobs])

  const filteredJobs = useMemo(() => {
    const needle = deferredQuery.trim().toLowerCase()

    let list = jobs

    const regionalLocations = [...locations].filter((id) => id !== "us")
    if (regionalLocations.length > 0) {
      list = list.filter((job) =>
        LOCATION_FILTERS.some(
          (filter) =>
            regionalLocations.some((id) => id === filter.id) && filter.match(job),
        ),
      )
    } else if (locations.has("us")) {
      list = list.filter((job) => LOCATION_FILTERS[0].match(job))
    }

    if (roles.size > 0) {
      list = list.filter((job) =>
        (job.categories ?? []).some((category) => roles.has(category)),
      )
    }

    if (needle) {
      list = list.filter(
        (job) =>
          job.title.toLowerCase().includes(needle) ||
          job.company.toLowerCase().includes(needle) ||
          (job.location ?? "").toLowerCase().includes(needle) ||
          (job.analysis?.key_tech_skills ?? []).some((skill) =>
            skill.toLowerCase().includes(needle),
          ),
      )
    }

    if (atsFilter.size > 0) {
      list = list.filter((job) => atsFilter.has(job.ats))
    }

    if (levels.size > 0) {
      list = list.filter((job) => levels.has(job.analysis?.level?.key ?? "unknown"))
    }

    if (experience.size > 0) {
      list = list.filter((job) => {
        const years = job.analysis?.minimum_years ?? null

        return EXPERIENCE_FILTERS.some(
          (band) => experience.has(band.id) && band.match(years),
        )
      })
    }

    return [...list].sort((a, b) =>
      (a.age_hours ?? Infinity) - (b.age_hours ?? Infinity),
  )
  }, [jobs, deferredQuery, roles, experience, atsFilter, locations, levels])

  const filterKey = JSON.stringify([deferredQuery, [...roles].sort(), [...experience].sort(), [...atsFilter].sort(), [...locations].sort(), [...levels].sort(), lookbackHours])
  const visibleCount = pagination.key === filterKey ? pagination.limit : 40

  function clearFilters() {
    setQuery("")
    setRoles(new Set())
    setExperience(new Set())
    setAtsFilter(new Set())
    setLevels(new Set())
    setLocations(new Set(["us"]))
  }

  if (loading && jobs.length === 0) {
    return <ResultsSkeleton />
  }

  if (jobs.length === 0) {
    return (
      <section className="rounded-[var(--radius-card)] border border-dashed border-line bg-surface px-6 py-14 text-center">
        <SearchX aria-hidden="true" className="mx-auto size-7 text-faint" />
        <h2 className="mt-4 font-display text-lg font-bold">No roles found</h2>
        <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-muted">
          {source === "scanner"
            ? `Try a wider time window, then run another scan. The current window is ${formatWindow(lookbackHours)}.`
            : "The packaged sample is unavailable. Reconnect the scanner and try again."}
        </p>
      </section>
    )
  }

  return (
    <section aria-labelledby="results-heading" aria-busy={loading || query !== deferredQuery} className="flex flex-col gap-4">
      {source === "snapshot" && (
        <p className="rounded-xl border border-line bg-surface-2 px-4 py-3 text-sm text-muted">
          Packaged sample{scannedAt ? ` from ${new Date(scannedAt).toLocaleDateString()}` : ""}. These are historical postings; the live time window does not apply.
        </p>
      )}
      <h2
        id="results-heading"
        aria-live="polite"
        className="font-display text-2xl font-bold tracking-tight text-text"
      >
        {filteredJobs.length.toLocaleString()} matching{" "}
        {filteredJobs.length === 1 ? "role" : "roles"}
      </h2>

      {/*
        One toolbar, no captions: a search field, a check toggle, and a sort
        dropdown each say what they do through their own placeholder, label, or
        selected value. The captions above them were saying it a second time.
      */}
      <div className="rounded-[var(--radius-card)] border border-line bg-surface p-3 sm:p-4">
        <div className="grid gap-2.5 lg:grid-cols-[minmax(12rem,1fr)_auto_auto_auto_auto] lg:items-center">
          <span className="relative block min-w-0">
            <Search
              aria-hidden="true"
              className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-faint"
            />
            <input
              type="search"
              name="job-search"
              autoComplete="off"
              aria-label="Search roles, companies, and skills"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search roles, companies, skills…"
              className={cn(
                "min-h-11 w-full rounded-xl border border-line bg-surface-2 pl-10 pr-3 text-sm",
                "placeholder:text-faint",
                "focus-visible:border-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand/25",
              )}
            />
          </span>

          <MultiSelectFilter
            options={roleOptions}
            selected={roles}
            onChange={setRoles}
            allLabel="All roles"
            summaryLabel={(count) => count + " roles"}
            groupLabel="Filter by role type"
          />

          <MultiSelectFilter
            options={levelOptions}
            selected={levels}
            onChange={setLevels}
            allLabel="Any level"
            summaryLabel={(n) => `${n} levels`}
            groupLabel="Filter by job level"
          />

          <MultiSelectFilter
            options={experienceOptions}
            selected={experience}
            onChange={setExperience}
            allLabel="Any experience"
            summaryLabel={(n) => `${n} experience filters`}
            groupLabel="Filter by required experience"
          />

          <MultiSelectFilter
            options={locationOptions}
            selected={locations}
            onChange={(next) => {
              const regional = [...next].filter((id) => id !== "us")
              setLocations(
                regional.length > 0 ? new Set(regional) : new Set(["us"]),
              )
            }}
            allLabel="United States"
            summaryLabel={(count) => count + " locations"}
            groupLabel="Filter by location"
          />

          <MultiSelectFilter
            options={atsOptions}
            selected={atsFilter}
            onChange={setAtsFilter}
            allLabel="All ATS"
            summaryLabel={(n) => `${n} ATS selected`}
            groupLabel="Filter by ATS platform"
          />

        </div>

      </div>

      {filteredJobs.length === 0 ? (
        <div className="rounded-xl border border-dashed border-line bg-surface px-4 py-10 text-center">
          <SearchX aria-hidden="true" className="mx-auto size-6 text-faint" />
          <p className="mt-3 text-sm font-semibold">No matching roles</p>
          <p className="mt-1 text-sm text-muted">
            Clear the filters or try a broader search.
          </p>
          <button
            type="button"
            onClick={clearFilters}
            className="mt-4 min-h-11 rounded-xl border border-line bg-surface px-4 text-sm font-semibold transition-colors hover:border-faint focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand focus-visible:ring-offset-2"
          >
            Clear filters
          </button>
        </div>
      ) : (
        <div className="grid items-start gap-4 lg:grid-cols-2">
          {filteredJobs.slice(0, visibleCount).map((job) => (
            <JobCard
              key={job.uid}
              job={job}
              lastSeen={scannedAt}
              onApply={onApply}
            />
          ))}
        </div>
      )}
      {filteredJobs.length > visibleCount && (
        <div className="flex flex-col items-center gap-2 py-3">
          <p className="text-sm text-muted">Showing {visibleCount.toLocaleString()} of {filteredJobs.length.toLocaleString()} matches. Filters search every result.</p>
          <button type="button" onClick={() => setPagination({ key: filterKey, limit: visibleCount + 40 })}
            className="min-h-11 rounded-xl border border-line bg-surface px-5 text-sm font-semibold hover:border-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand">
            Show 40 more roles
          </button>
        </div>
      )}
    </section>
  )
})

/*
  A button that opens a checklist rather than a native <select multiple>: the
  browser control for that requires a modifier click to pick more than one
  option, which nobody discovers on their own. Shared by the experience and
  ATS filters, which differ only in their option list and labels.
*/
function MultiSelectFilter<T extends string>({
  options,
  selected,
  onChange,
  allLabel,
  summaryLabel,
  groupLabel,
}: {
  options: { id: T; label: string; count?: number }[]
  selected: Set<T>
  onChange: (next: Set<T>) => void
  allLabel: string
  summaryLabel: (count: number) => string
  groupLabel: string
}) {
  const [open, setOpen] = useState(false)
  const containerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return

    function onPointerDown(event: MouseEvent) {
      if (!containerRef.current?.contains(event.target as Node)) setOpen(false)
    }

    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false)
    }

    document.addEventListener("mousedown", onPointerDown)
    window.addEventListener("keydown", onKeyDown)

    return () => {
      document.removeEventListener("mousedown", onPointerDown)
      window.removeEventListener("keydown", onKeyDown)
    }
  }, [open])

  function toggle(id: T) {
    const next = new Set(selected)

    if (next.has(id)) next.delete(id)
    else next.add(id)

    onChange(next)
  }

  const active = selected.size > 0
  const summary =
    selected.size === 0
      ? allLabel
      : selected.size === 1
        ? (options.find((option) => selected.has(option.id))?.label ??
          summaryLabel(1))
        : summaryLabel(selected.size)

  if (options.length === 0) return null

  return (
    <div ref={containerRef} className="relative block">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-haspopup="true"
        aria-expanded={open}
        className={cn(
          "flex min-h-11 w-full items-center justify-between gap-2 rounded-xl border px-3.5 text-sm transition-colors lg:w-44",
          "focus-visible:border-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand/25",
          active
            ? "border-brand-line bg-brand-soft font-medium text-brand-deep"
            : "border-line bg-surface-2 text-muted hover:border-faint",
        )}
      >
        <span className="truncate">{summary}</span>
        <ChevronDown
          aria-hidden="true"
          className={cn(
            "size-4 shrink-0",
            active ? "text-brand-deep" : "text-faint",
          )}
        />
      </button>

      {open && (
        <div
          role="group"
          aria-label={groupLabel}
          className="absolute right-0 top-[calc(100%+0.375rem)] z-20 max-h-72 w-56 overflow-y-auto rounded-xl border border-line bg-surface p-1.5 shadow-lg"
        >
          {active && (
            <button
              type="button"
              onClick={() => onChange(new Set())}
              className="mb-1 w-full rounded-lg px-2.5 py-1.5 text-left text-xs font-semibold text-brand hover:bg-brand-soft"
            >
              Clear
            </button>
          )}
          {options.map((option) => (
            <label
              key={option.id}
              className="flex min-h-9 cursor-pointer items-center gap-2.5 rounded-lg px-2.5 text-sm hover:bg-surface-2"
            >
              <input
                type="checkbox"
                checked={selected.has(option.id)}
                onChange={() => toggle(option.id)}
                className="size-4 shrink-0 rounded border-line accent-brand"
              />
              <span className="flex-1 truncate">{option.label}</span>
              {option.count !== undefined && (
                <span className="font-mono text-xs tabular-nums text-faint">
                  {option.count.toLocaleString()}
                </span>
              )}
            </label>
          ))}
        </div>
      )}
    </div>
  )
}

function ResultsSkeleton() {
  return (
    <section aria-label="Loading job results" aria-busy="true">
      <div className="h-7 w-52 animate-pulse rounded-lg bg-line" />
      <div className="mt-4 h-36 animate-pulse rounded-[var(--radius-card)] border border-line bg-surface" />
      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        {[0, 1, 2, 3].map((item) => (
          <div
            key={item}
            className="h-64 animate-pulse rounded-[var(--radius-card)] border border-line bg-surface"
          />
        ))}
      </div>
      <span className="sr-only">Loading roles…</span>
    </section>
  )
}
