"use client"

import { useEffect, useMemo, useState } from "react"
import { CheckCircle2, CircleAlert, CircleDashed, RefreshCw } from "lucide-react"

import { ATS_LABELS } from "@/components/brand"
import { cn } from "@/lib/utils"
import type { BoardHealth, BoardHealthReport } from "@/lib/types"

type Report = BoardHealthReport & { scanner_available?: boolean }
type Tab = "failed" | "empty" | "ok"

const STALE_DAYS = 14

function daysSince(stamp: string | null | undefined): number | null {
  if (!stamp) return null
  const time = new Date(stamp).getTime()

  return Number.isNaN(time) ? null : Math.max(0, (Date.now() - time) / 86_400_000)
}

function ago(stamp: string | null | undefined): string {
  const days = daysSince(stamp)

  if (days === null) return "never"
  if (days < 1 / 24) return "just now"
  if (days < 1) return `${Math.round(days * 24)}h ago`
  if (days < 14) return `${Math.round(days)} day${Math.round(days) === 1 ? "" : "s"} ago`

  return `${Math.round(days / 7)} weeks ago`
}

/*
  One screen for "is the scanner actually reading my boards?". Failing boards
  come first with the reason, then boards that have been empty for a while,
  because those are the two things nobody notices until results go quiet.
*/
export function HealthView() {
  const [report, setReport] = useState<Report | null>(null)
  const [loading, setLoading] = useState(true)
  const [catalog, setCatalog] = useState("all")
  const [tab, setTab] = useState<Tab>("failed")
  const [nonce, setNonce] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    const timer = setTimeout(() => {
      setLoading(true)
      fetch("/api/boards/health", { signal: controller.signal })
        .then((response) => response.json() as Promise<Report>)
        .then((data) => {
          if (!controller.signal.aborted) setReport(data)
        })
        .catch(() => {
          if (!controller.signal.aborted) setReport(null)
        })
        .finally(() => {
          if (!controller.signal.aborted) setLoading(false)
        })
    }, 0)

    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [nonce])

  const boards = useMemo(
    () => (report?.boards ?? []).filter((board) => catalog === "all" || board.dataset === catalog),
    [report, catalog],
  )
  const groups = useMemo(() => {
    const failed = boards
      .filter((board) => board.outcome === "failed")
      .sort((a, b) => (daysSince(b.since) ?? 0) - (daysSince(a.since) ?? 0))
    const empty = boards
      .filter((board) => board.outcome === "empty")
      .sort((a, b) => (daysSince(b.since) ?? 0) - (daysSince(a.since) ?? 0))
    const ok = boards
      .filter((board) => board.outcome === "ok")
      .sort((a, b) => b.jobs - a.jobs)

    return { failed, empty, ok }
  }, [boards])
  const staleEmpty = groups.empty.filter((board) => (daysSince(board.since) ?? 0) >= STALE_DAYS).length
  const shown = groups[tab]
  const catalogs = report?.catalogs ?? []

  return (
    <section className="mx-auto w-full max-w-5xl px-5 py-10">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-display text-3xl font-bold tracking-tight">Board health</h1>
          <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-muted">
            What every board did the last time it was scanned.
            {report?.updated_at ? ` Last updated ${ago(report.updated_at)}.` : ""}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            aria-label="Catalog"
            value={catalog}
            onChange={(event) => setCatalog(event.target.value)}
            className="min-h-10 rounded-lg border border-line bg-surface px-3 text-sm font-medium text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand/25"
          >
            <option value="all">All catalogs</option>
            {catalogs.map((entry) => (
              <option key={entry.id} value={entry.id}>
                {entry.label}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => setNonce((value) => value + 1)}
            className="inline-flex min-h-10 items-center gap-1.5 rounded-lg border border-line bg-surface px-3 text-sm font-medium text-text hover:border-faint focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand"
          >
            <RefreshCw aria-hidden="true" className={cn("size-3.5", loading && "animate-spin")} />
            Refresh
          </button>
        </div>
      </div>

      <dl className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label="Boards checked" value={boards.length} />
        <Stat label="Working" value={groups.ok.length} tone="ok" />
        <Stat label="Failing" value={groups.failed.length} tone={groups.failed.length ? "danger" : undefined} />
        <Stat
          label={`Empty ${STALE_DAYS}+ days`}
          value={staleEmpty}
          note={`${groups.empty.length} empty now`}
        />
      </dl>

      {!loading && boards.length === 0 ? (
        <p className="mt-8 rounded-xl border border-dashed border-line bg-surface px-4 py-10 text-center text-sm text-muted">
          {report?.scanner_available === false
            ? "The scanner is offline, so there is no board history to show."
            : "No scan has recorded board results yet. Run a scan and this page fills in."}
        </p>
      ) : (
        <>
          <div role="tablist" aria-label="Board status" className="mt-8 flex flex-wrap gap-2">
            {(
              [
                ["failed", "Failing", groups.failed.length],
                ["empty", "Empty", groups.empty.length],
                ["ok", "Working", groups.ok.length],
              ] as const
            ).map(([key, label, count]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={tab === key}
                onClick={() => setTab(key)}
                className={cn(
                  "inline-flex min-h-10 items-center gap-2 rounded-lg border px-3.5 text-sm font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand",
                  tab === key
                    ? "border-brand-line bg-brand-soft text-brand-deep"
                    : "border-line bg-surface text-muted hover:border-faint",
                )}
              >
                {label}
                <span className="rounded-md bg-surface px-1.5 py-0.5 text-xs font-medium text-muted">
                  {count.toLocaleString()}
                </span>
              </button>
            ))}
          </div>

          {shown.length === 0 ? (
            <p className="mt-4 rounded-xl border border-line-soft bg-surface px-4 py-6 text-sm text-muted">
              {tab === "failed"
                ? "No board is failing. Every board answered on its last scan."
                : tab === "empty"
                  ? "No board came back empty."
                  : "No board has returned jobs yet."}
            </p>
          ) : (
            <ul className="mt-4 divide-y divide-line-soft rounded-xl border border-line-soft bg-surface">
              {shown.slice(0, 300).map((board) => (
                <BoardRow key={board.key} board={board} />
              ))}
            </ul>
          )}
          {shown.length > 300 && (
            <p className="mt-3 text-xs text-faint">
              Showing the first 300 of {shown.length.toLocaleString()}.
            </p>
          )}
        </>
      )}
    </section>
  )
}

function Stat({
  label,
  value,
  note,
  tone,
}: {
  label: string
  value: number
  note?: string
  tone?: "ok" | "danger"
}) {
  return (
    <div className="rounded-xl border border-line-soft bg-surface px-4 py-3.5">
      <dt className="label">{label}</dt>
      <dd
        className={cn(
          "mt-1.5 font-display text-2xl font-bold",
          tone === "ok" && "text-ok",
          tone === "danger" && "text-danger",
        )}
      >
        {value.toLocaleString()}
      </dd>
      {note && <p className="mt-0.5 text-xs text-faint">{note}</p>}
    </div>
  )
}

function BoardRow({ board }: { board: BoardHealth }) {
  const days = daysSince(board.since)
  const longRunning = days !== null && days >= STALE_DAYS

  return (
    <li className="flex flex-wrap items-start gap-x-4 gap-y-1 px-4 py-3">
      <span className="mt-0.5 shrink-0">
        {board.outcome === "ok" ? (
          <CheckCircle2 aria-hidden="true" className="size-4 text-ok" />
        ) : board.outcome === "failed" ? (
          <CircleAlert aria-hidden="true" className="size-4 text-danger" />
        ) : (
          <CircleDashed aria-hidden="true" className="size-4 text-faint" />
        )}
      </span>
      <div className="min-w-0 flex-1">
        <p className="break-words text-sm font-semibold text-text">
          {board.name}
          <span className="ml-2 text-xs font-normal text-faint">
            {ATS_LABELS[board.ats] ?? board.ats}
          </span>
        </p>
        <p className="mt-0.5 break-words text-sm leading-relaxed text-muted">
          {board.outcome === "failed"
            ? board.error || "Could not be read"
            : board.outcome === "empty"
              ? "Answered with no open jobs"
              : `${board.jobs.toLocaleString()} job${board.jobs === 1 ? "" : "s"} read`}
        </p>
      </div>
      <p className={cn("shrink-0 text-right text-xs leading-relaxed", longRunning && board.outcome !== "ok" ? "font-semibold text-danger" : "text-faint")}>
        {board.outcome === "ok"
          ? `checked ${ago(board.checked_at)}`
          : `${board.outcome === "failed" ? "failing" : "empty"} since ${ago(board.since)}`}
        <br />
        {board.outcome !== "ok" && (
          <span className="font-normal text-faint">
            last had jobs: {board.last_ok_at ? ago(board.last_ok_at) : "never seen"}
          </span>
        )}
      </p>
    </li>
  )
}
