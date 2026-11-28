"use client"

import { CheckCircle2, Loader2, X } from "lucide-react"

import { pct } from "@/lib/utils"
import type { ScanStatus } from "@/lib/types"

export function ScanProgress({ status }: { status: ScanStatus }) {
  const running = status.state === "running"

  if (status.state === "idle") return null

  const progress = scanProgress(status)
  const elapsed = elapsedLabel(status.started_at)
  const details = [
    `Boards ${status.companies_done.toLocaleString()} / ${status.companies_total.toLocaleString()}`,
    `Roles ${status.jobs_found.toLocaleString()}`,
    status.analysis_mode === "full"
      ? `Screened ${status.analyzed.toLocaleString()} / ${status.analyzed_total.toLocaleString()}`
      : null,
    status.board_errors
      ? `${status.board_errors.toLocaleString()} board errors`
      : null,
    elapsed ? `Elapsed ${elapsed}` : null,
  ].filter(Boolean).join(" · ")
  const reason = scanReason(status)

  return (
    <section
      className="rise rounded-[var(--radius-card)] border border-line bg-surface p-5 shadow-[0_8px_24px_rgba(8,12,20,0.05)] sm:p-6"
    >
      <div className="flex items-center justify-between gap-4">
          <div className="flex min-w-0 items-start gap-3">
          {status.state === "error" ? (
            <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-danger-bg text-danger">
              <X aria-hidden="true" className="size-4" />
            </span>
          ) : !running ? (
            <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-brand-soft text-brand">
              <CheckCircle2 aria-hidden="true" className="size-4" />
            </span>
          ) : (
            <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-brand-soft text-brand">
              <Loader2 aria-hidden="true" className="size-4 animate-spin" />
            </span>
          )}
            <div className="min-w-0">
              <p aria-live="polite" className="truncate text-sm font-semibold text-text">
                {status.message || "Working…"}
              </p>
            </div>
          </div>
          <span className="shrink-0 font-mono text-sm font-semibold tabular-nums text-brand">
            {progress}%
          </span>
      </div>

      <div className="mt-4">
          <div
            role="progressbar"
            aria-label="Scan progress"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={progress}
            className="h-2 flex-1 overflow-hidden rounded-full bg-line-soft"
            >
            <div
              className="h-full rounded-full bg-brand transition-[width] duration-300 ease-out"
              style={{ width: `${progress}%` }}
            />
          </div>
      </div>

      {running && (
        <div className="mt-3 space-y-1 text-xs text-muted">
          <p>{details}</p>
          <p>{reason}</p>
          {status.board_error_details?.length ? (
            <details className="pt-1">
              <summary className="cursor-pointer text-text">
                Show failed boards
              </summary>
              <ul className="mt-2 max-h-40 space-y-1 overflow-y-auto pl-4">
                {status.board_error_details.map((failure) => (
                  <li key={`${failure.ats}:${failure.company}`}>
                    <span className="font-medium text-text">{failure.company}</span>
                    <span> ({failure.ats}) — {failure.error || "Request failed"}</span>
                  </li>
                ))}
              </ul>
            </details>
          ) : status.board_errors ? (
            <p>Board names will be available on the next scan.</p>
          ) : null}
        </div>
      )}

      {status.error && (
        <p
          role="alert"
          className="mt-4 rounded-lg border border-danger-line bg-danger-bg px-3 py-2 text-xs leading-relaxed text-danger"
        >
          {status.error}
        </p>
      )}
    </section>
  )
}

function elapsedLabel(startedAt: string | null) {
  if (!startedAt) return ""

  const seconds = Math.max(0, Math.floor((Date.now() - Date.parse(startedAt)) / 1000))
  const minutes = Math.floor(seconds / 60)

  return minutes ? `${minutes}m ${seconds % 60}s` : `${seconds}s`
}

function scanReason(status: ScanStatus) {
  if (status.phase === "screening") return "Finishing queued roles…"
  if (status.board_errors) return "Some boards are slow or unavailable; the scan continues with the rest."
  if (status.analysis_mode === "full") return "Local AI is screening each job description."
  return "Waiting for public job boards to respond."
}

/*
  Two things run at once, so the bar weighs both: how much of the catalog has
  been read, and how much of what it produced has been screened. Screening
  trails the sweep, so it is never reported as finished while a posting is
  still waiting for the model.
*/
function scanProgress(status: ScanStatus): number {
  if (status.state === "done") return status.companies_done >= status.companies_total ? 100 : pct(status.companies_done, status.companies_total)
  if (status.phase === "starting") return 2

  const swept = pct(status.companies_done, status.companies_total)
  const screened = status.analyzed_total
    ? pct(status.analyzed, status.analyzed_total)
    : swept

  return Math.min(99, Math.round(swept * 0.7 + screened * 0.3))
}
