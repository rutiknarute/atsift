"use client"

import { useId, useState } from "react"
import {
  ArrowUpRight,
  Banknote,
  Building2,
  CheckCircle2,
  ChevronDown,
  CircleAlert,
  CircleHelp,
  GraduationCap,
  Lightbulb,
  ListChecks,
  MapPin,
  ShieldCheck,
  Users,
} from "lucide-react"

import { AtsBadge, LogoTile } from "@/components/brand"
import { ApplyButton } from "@/components/ui/apply-button"
import { detectBlocker } from "@/lib/eligibility"
import { experienceLabel } from "@/lib/experience"
import { cn, formatAge, formatPostedAt } from "@/lib/utils"
import type { Job } from "@/lib/types"

type Panel = "qa" | "summary" | null

interface JobCardProps {
  job: Job
  lastSeen: string | null
  onApply: (uid: string) => void
}

export function JobCard({ job, lastSeen, onApply }: JobCardProps) {
  const [panel, setPanel] = useState<Panel>(null)
  const panelId = useId()

  const analysis = job.analysis
  // `viewed` is what the scanner persists; opening the posting from the apply
  // button is the only thing that sets it, so it reads as "applied" here.
  const applied = Boolean(job.viewed)
  const detailsAvailable = Boolean(analysis)
  const blocked = analysis?.opt_eligible === "NO"
  // Read from the posting's own wording, not from the model's verdict.
  const blocker = detectBlocker(job)
  const authorization = analysis?.work_authorization
  const level = analysis?.level
  const experience = experienceLabel(analysis)
  const experienceValue = experience === "Not listed" ? "—" : experience

  function toggle(next: Exclude<Panel, null>) {
    setPanel((current) => (current === next ? null : next))
  }

  return (
    <article className="flex min-w-0 flex-col rounded-[var(--radius-card)] border border-line bg-surface p-4 shadow-[0_1px_2px_rgba(8,12,20,0.05)] transition-shadow hover:shadow-[0_2px_10px_rgba(8,12,20,0.09)] sm:p-5">
      <div className="flex items-start gap-3">
        <LogoTile
          key={`${job.logo_url ?? ""}|${job.logo_fallback_url ?? ""}`}
          sources={[job.logo_url, job.logo_fallback_url]}
          label={job.company}
          className="size-12"
          placeholder={
            <Building2 aria-hidden="true" className="size-4 text-faint" />
          }
        />

        <div className="min-w-0 flex-1">
          <h3 className="text-balance font-display text-lg font-bold leading-tight tracking-tight">
            <a
              href={job.url}
              target="_blank"
              rel="noopener noreferrer"
              className="rounded-sm decoration-1 underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand focus-visible:ring-offset-2"
            >
              {job.title}
              <ArrowUpRight
                aria-hidden="true"
                className="ml-1 inline size-3.5 text-faint"
              />
            </a>
          </h3>
          <p className="mt-0.5 break-words text-sm font-semibold text-brand">
            {job.company}
            {level && level.key !== "unknown" && (
              <span
                title={level.reason}
                className={cn(
                  "ml-2 inline-flex translate-y-[-1px] items-center rounded-md border px-1.5 py-0.5 text-[11px] font-semibold",
                  level.key === "entry" && "border-ok-line bg-ok-bg text-ok",
                  level.key === "mid" && "border-brand-line bg-brand-soft text-brand-deep",
                  level.key === "senior" && "border-line bg-surface-2 text-muted",
                )}
              >
                {level.label}
              </span>
            )}
          </p>
          {(job.duplicate_count ?? 0) > 0 && (
            <p className="mt-0.5 break-words text-xs text-faint">
              {(job.also_listed_as ?? []).length > 0
                ? `Also listed as ${(job.also_listed_as ?? []).join(", ")}`
                : `${job.duplicate_count} identical ${job.duplicate_count === 1 ? "posting" : "postings"} merged`}
            </p>
          )}
          <p className="mt-1 flex items-start gap-1.5 text-sm leading-snug text-faint">
            <MapPin aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
            <span className="break-words">{job.location || "—"}</span>
          </p>
        </div>

        <AtsBadge ats={job.ats} logoUrl={job.ats_logo_url} />
      </div>

      <dl className="mt-4 grid grid-cols-2 gap-2.5 sm:grid-cols-3">
        <Tile>
          <dt className="label">Experience</dt>
          <dd className="mt-2 flex min-h-[3.25rem] flex-col justify-between gap-2">
            <span className="break-words font-display text-base font-bold leading-tight">
              {experienceValue}
            </span>
          </dd>
        </Tile>

        <Tile>
          <dt className="label">First published</dt>
          <dd className="mt-2 font-display text-base font-bold">
            {formatPostedAt(job.posted_at, job.posted_at_precision)}
          </dd>
        </Tile>

        <Tile className="col-span-2 sm:col-span-1">
          <dt className="label">Last checked</dt>
          <dd className="mt-2 font-display text-base font-bold">
            {lastSeen ? formatAge(hoursSince(lastSeen)) : "This sample"}
          </dd>
        </Tile>
      </dl>

      {/*
        One work-authorization badge per card, read from the posting's own
        wording by the scanner. Older saved results that predate that verdict
        fall back to the in-browser blocker check.
      */}
      {authorization ? (
        <AuthorizationBadge verdict={authorization} />
      ) : blocker ? (
        <p className="mt-3.5 flex items-start gap-2 break-words rounded-lg border border-danger-line bg-danger-bg px-3 py-2 text-sm font-medium leading-snug text-danger">
          <CircleAlert
            aria-hidden="true"
            className="mt-0.5 size-4 shrink-0"
          />
          {blocker.message}
        </p>
      ) : (
        detailsAvailable &&
        analysis && (
          <div className="mt-3.5 flex flex-wrap gap-2">
            {blocked ? (
              <Pill
                tone="danger"
                icon={<CircleAlert aria-hidden="true" className="size-3.5" />}
              >
                OPT: NO
              </Pill>
            ) : analysis.opt_eligible === "YES" ? (
              <Pill
                tone="brand"
                icon={<CheckCircle2 aria-hidden="true" className="size-3.5" />}
              >
                OPT: YES
              </Pill>
            ) : null}
          </div>
        )
      )}

      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 pt-1">
        {detailsAvailable && (
          <div className="flex gap-2">
            <Toggle
              active={panel === "qa"}
              controls={`${panelId}-qa`}
              onClick={() => toggle("qa")}
            >
              Q&amp;A
            </Toggle>
            <Toggle
              active={panel === "summary"}
              controls={`${panelId}-summary`}
              onClick={() => toggle("summary")}
            >
              Summary
            </Toggle>
          </div>
        )}

        <ApplyButton uid={job.uid} url={job.url} applied={applied} onApply={onApply} />
      </div>

      {detailsAvailable && analysis && panel === "qa" && (
        <div
          id={`${panelId}-qa`}
          className="rise mt-4 border-t border-line-soft pt-4"
        >
          {/* Experience already sits in the card header; no need to repeat it. */}
          <dl className="grid grid-cols-2 gap-2.5">
            <Fact
              icon={<Banknote aria-hidden="true" className="size-4" />}
              label="Salary"
              value={salaryLabel(analysis.salary)}
            />
            <Fact
              icon={<Users aria-hidden="true" className="size-4" />}
              label="Team"
              value={analysis.team}
            />
          </dl>

          <dl className="mt-4 divide-y divide-line-soft rounded-xl border border-line-soft">
            <Row
              icon={<GraduationCap aria-hidden="true" className="size-4" />}
              label="Degree"
              value={analysis.degree}
            />
            <Row
              icon={<ListChecks aria-hidden="true" className="size-4" />}
              label="Qualifications"
              value={analysis.qualifications}
            />
            <Row
              icon={<ShieldCheck aria-hidden="true" className="size-4" />}
              label="Work authorization"
              value={
                authorization && authorization.status !== "not_mentioned"
                  ? `${authorization.detail || authorization.label} — “${authorization.evidence}”`
                  : analysis.eligibility
              }
            />
          </dl>

          {(analysis.key_tech_skills ?? []).length > 0 && (
            <ChipRow
              label="Key tech and skills"
              items={analysis.key_tech_skills}
            />
          )}

          {(analysis.ats_keywords ?? []).length > 0 && (
            <ChipRow
              label="Top ATS keywords"
              items={analysis.ats_keywords}
              outline
            />
          )}

          {analysis.tip && (
            <p className="mt-4 flex gap-2.5 break-words rounded-xl border border-brand-line bg-brand-soft px-4 py-3 text-sm leading-relaxed text-brand-deep">
              <Lightbulb aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
              <span>
                <span className="font-semibold">Tip. </span>
                {analysis.tip}
              </span>
            </p>
          )}
        </div>
      )}

      {detailsAvailable && analysis && panel === "summary" && (
        <div
          id={`${panelId}-summary`}
          className="rise mt-4 border-t border-line-soft pt-4"
        >
          <dl className="grid gap-x-8 gap-y-2.5 sm:grid-cols-2">
            <SummaryRow label="Job ID" value={job.job_id} />
            <SummaryRow
              label="Team"
              value={job.team || analysis.team}
            />
            <SummaryRow label="Title" value={job.title} />
            <SummaryRow label="Company" value={job.company} />
            <SummaryRow label="Location" value={job.location} />
            <SummaryRow label="Source" value={job.ats} />
          </dl>

          {(job.category_labels ?? []).length > 0 && (
            <div className="mt-3.5 flex flex-wrap gap-1.5">
              {job.category_labels.map((label) => (
                <span
                  key={label}
                  className="rounded-md border border-line bg-surface-2 px-2 py-0.5 text-[11px] text-muted"
                >
                  {label}
                </span>
              ))}
            </div>
          )}
        </div>
      )}
    </article>
  )
}

function hoursSince(stamp: string): number | null {
  const time = new Date(stamp).getTime()

  if (Number.isNaN(time)) return null

  return Math.max(0, (Date.now() - time) / 3_600_000)
}

function Tile({
  children,
  className,
}: {
  children: React.ReactNode
  className?: string
}) {
  return (
    <div
      className={cn(
        "min-w-0 rounded-xl border border-line bg-surface px-3.5 py-3",
        className,
      )}
    >
      {children}
    </div>
  )
}

function Pill({
  tone,
  icon,
  children,
}: {
  tone: "brand" | "danger"
  icon: React.ReactNode
  children: React.ReactNode
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold",
        tone === "brand" && "border-brand-line bg-brand-soft text-brand-deep",
        tone === "danger" && "border-danger-line bg-danger-bg text-danger",
      )}
    >
      {icon}
      {children}
    </span>
  )
}

type Authorization = NonNullable<NonNullable<Job["analysis"]>["work_authorization"]>

const AUTHORIZATION_STYLE: Record<
  Authorization["status"],
  { tone: string; icon: React.ReactNode; note: string }
> = {
  clearance_required: {
    tone: "border-danger-line bg-danger-bg text-danger",
    icon: <ShieldCheck aria-hidden="true" className="size-4 shrink-0" />,
    note: "Closed to candidates who need sponsorship",
  },
  citizens_only: {
    tone: "border-danger-line bg-danger-bg text-danger",
    icon: <CircleAlert aria-hidden="true" className="size-4 shrink-0" />,
    note: "Closed to candidates who need sponsorship",
  },
  no_sponsorship: {
    tone: "border-danger-line bg-danger-bg text-danger",
    icon: <CircleAlert aria-hidden="true" className="size-4 shrink-0" />,
    note: "The employer will not sponsor a visa",
  },
  sponsorship_available: {
    tone: "border-ok-line bg-ok-bg text-ok",
    icon: <CheckCircle2 aria-hidden="true" className="size-4 shrink-0" />,
    note: "The posting says the employer sponsors",
  },
  not_mentioned: {
    tone: "border-line bg-surface-2 text-muted",
    icon: <CircleHelp aria-hidden="true" className="size-4 shrink-0" />,
    note: "The posting says nothing either way",
  },
}

/*
  The verdict in two or three words, then the sentence it was read from. A
  badge with no evidence would ask the reader to trust a guess.
*/
function AuthorizationBadge({ verdict }: { verdict: Authorization }) {
  const style = AUTHORIZATION_STYLE[verdict.status] ?? AUTHORIZATION_STYLE.not_mentioned

  return (
    <div className={cn("mt-3.5 rounded-lg border px-3 py-2", style.tone)}>
      <p className="flex items-center gap-2 text-sm font-semibold leading-snug">
        {style.icon}
        {verdict.status === "citizens_only" && verdict.detail
          ? `${verdict.detail} required`
          : verdict.label}
      </p>
      <p className="mt-1 break-words pl-6 text-xs leading-relaxed opacity-90">
        {verdict.evidence ? `“${verdict.evidence}”` : style.note}
      </p>
    </div>
  )
}

function Toggle({
  active,
  controls,
  onClick,
  children,
}: {
  active: boolean
  controls: string
  onClick: () => void
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-expanded={active}
      aria-controls={controls}
      className={cn(
        "inline-flex min-h-11 items-center gap-1.5 rounded-xl border px-4 text-sm font-medium transition-colors",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand focus-visible:ring-offset-2",
        active
          ? "border-brand-line bg-brand-soft text-brand-deep"
          : "border-line bg-surface text-text hover:border-faint",
      )}
    >
      {children}
      <ChevronDown
        aria-hidden="true"
        className={cn(
          "size-3.5 transition-transform duration-200",
          active && "rotate-180",
        )}
      />
    </button>
  )
}

/*
  A headline fact: what gets read first on any posting. The value gets
  its own line and weight, so a long salary sentence never wraps inside a
  narrow side column.
*/
function Fact({
  icon,
  label,
  value,
}: {
  icon: React.ReactNode
  label: string
  value?: string
}) {
  const text = value?.trim()

  return (
    <div className="min-w-0 rounded-xl border border-line-soft bg-surface-2/60 px-3.5 py-3">
      <dt className="flex items-center gap-1.5 text-xs font-medium text-faint">
        <span className="text-brand">{icon}</span>
        {label}
      </dt>
      <dd
        className={cn(
          "mt-1 break-words text-[0.9375rem] font-semibold leading-snug",
          text ? "text-text" : "font-normal text-faint",
        )}
      >
        {text || "Not listed"}
      </dd>
    </div>
  )
}

/*
  Label on its own line above the text. Inline "Label: long sentence" made
  every row start at a different place and was hard to scan, and cards are
  too narrow for a side-by-side label column.
*/
function Row({
  icon,
  label,
  value,
}: {
  icon: React.ReactNode
  label: string
  value: string
}) {
  const text = value?.trim()
  // The scanner joins a posting's qualification bullets with " • ".
  const points = (text ?? "")
    .split(" • ")
    .map((point) => point.trim())
    .filter(Boolean)

  return (
    <div className="px-4 py-3">
      <dt className="mb-1 flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.06em] text-faint">
        <span className="text-faint">{icon}</span>
        {label}
      </dt>
      <dd
        className={cn(
          "break-words text-sm leading-relaxed",
          text ? "text-text" : "text-faint",
        )}
      >
        {points.length > 1 ? (
          <ul className="space-y-1.5">
            {points.map((point) => (
              <li key={point} className="flex gap-2">
                <span
                  aria-hidden="true"
                  className="mt-[0.55rem] size-1.5 shrink-0 rounded-full bg-brand"
                />
                <span>{point}</span>
              </li>
            ))}
          </ul>
        ) : (
          text || "Not listed"
        )}
      </dd>
    </div>
  )
}

/*
  "base salary range for this role is $130,000 - $160,000" -> "$130,000 – $160,000".
  Anything without a recognisable amount is shown as written.
*/
function salaryLabel(value?: string): string {
  const text = value?.trim() ?? ""
  const amounts = text.match(/[$€£]\s?\d[\d,]*(?:\.\d+)?\s?[kK]?/g)

  if (!amounts) return text

  const unit = /\b(?:per|an|\/)\s?(?:hour|hr)\b/i.test(text)
    ? " / hour"
    : /\b(?:per|a|\/)\s?(?:year|yr|annum)\b|annual/i.test(text)
      ? " / year"
      : ""
  const clean = amounts.slice(0, 2).map((amount) => amount.replace(/\s/g, ""))

  return `${clean.join(" – ")}${unit}`
}

function SummaryRow({ label, value }: { label: string; value?: string }) {
  return (
    <div className="min-w-0 break-words text-sm leading-relaxed">
      <dt className="inline text-faint">{label}: </dt>
      <dd className="inline font-medium text-text">
        {value?.trim() || "—"}
      </dd>
    </div>
  )
}

function ChipRow({
  label,
  items,
  outline = false,
}: {
  label: string
  items: string[]
  outline?: boolean
}) {
  return (
    <div className="mt-4">
      <span className="label">{label}</span>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {items.map((item) => (
          <span
            key={item}
            className={cn(
              "max-w-full break-words rounded-md px-2 py-1 text-[11px]",
              outline
                ? "border border-line text-muted"
                : "bg-surface-2 text-muted",
            )}
          >
            {item}
          </span>
        ))}
      </div>
    </div>
  )
}
