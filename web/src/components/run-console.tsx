"use client"

import {
  Archive,
  ChevronDown,
  Clock,
  Database,
  Loader2,
  Lock,
  RefreshCw,
  Square,
} from "lucide-react"

import { cn, formatWindow } from "@/lib/utils"
import type { ScannerMeta } from "@/lib/types"

interface RunConsoleProps {
  meta: ScannerMeta
  analysisMode: "fast" | "full"
  onAnalysisModeChange: (mode: "fast" | "full") => void
  lookbackHours: number
  onLookbackChange: (hours: number) => void
  dataset: string
  onDatasetChange: (dataset: string) => void
  running: boolean
  starting: boolean
  stopping: boolean
  scannerAvailable: boolean
  /*
    The window the running scan actually locked in, straight from the scanner.
    Local state is what the user picked; this is what is being swept. They
    agree in practice, and when they don't, the scanner is the truth.
  */
  activeLookbackHours?: number | null
  activeDataset?: string | null
  onRun: () => void
  onStop: () => void
}

export function RunConsole({
  meta,
  analysisMode,
  onAnalysisModeChange,
  lookbackHours,
  onLookbackChange,
  dataset,
  onDatasetChange,
  running,
  starting,
  stopping,
  scannerAvailable,
  activeLookbackHours = null,
  activeDataset = null,
  onRun,
  onStop,
}: RunConsoleProps) {
  const controlsDisabled = running || starting

  /*
    Once a sweep is in flight its window is settled: changing the control
    would not change the scan, and a dropdown still listing seven other
    windows invites you to read the wrong one as the one running. So the
    pickers collapse to a single locked value for the duration — the other
    options leave the DOM entirely rather than being greyed out.

    `starting` is included because the scan is already committed by then; the
    scanner just has not reported back yet, so we fall back to the local pick.
  */
  const frozenLookback = controlsDisabled
    ? (activeLookbackHours ?? lookbackHours)
    : null
  const frozenDataset = controlsDisabled ? (activeDataset ?? dataset) : null
  const frozenDatasetLabel = meta.datasets.find(
    (option) => option.id === frozenDataset,
  )?.label
  const selectedDataset = meta.datasets.find(
    (option) => option.id === (frozenDataset ?? dataset),
  )

  return (
    <fieldset className="flex flex-col items-center gap-3">
      <legend className="sr-only">Configure and run a job-board scan</legend>

      <div className="grid w-full max-w-5xl gap-4 text-left sm:grid-cols-[minmax(12rem,0.8fr)_minmax(18rem,1.4fr)_auto] sm:items-end">
        {frozenLookback !== null ? (
          <LockedField
            label="Time window"
            icon={<Clock aria-hidden="true" className="size-4 text-brand" />}
            value={`Scanning last ${formatWindow(frozenLookback)}`}
          />
        ) : (
          <Picker
            label="Time window"
            name="lookback"
            icon={<Clock aria-hidden="true" className="size-4 text-faint" />}
            value={String(lookbackHours)}
            onChange={(value) => onLookbackChange(Number(value))}
            options={meta.lookback_options.map((hours) => ({
              value: String(hours),
              label: `Scan last ${formatWindow(hours)}`,
            }))}
          />
        )}

        {frozenDataset !== null ? (
          <LockedField
            label="Board catalog"
            icon={<Database aria-hidden="true" className="size-4 text-brand" />}
            value={frozenDatasetLabel ?? frozenDataset}
          />
        ) : (
          <Picker
            label="Board catalog"
            name="dataset"
            icon={<Database aria-hidden="true" className="size-4 text-faint" />}
            value={dataset}
            onChange={onDatasetChange}
            options={meta.datasets.map((option) => ({
              value: option.id,
              label: `${option.label} (${option.count.toLocaleString()})`,
            }))}
          />
        )}

        {running ? (
          <button
            type="button"
            onClick={onStop}
            disabled={stopping}
            className={cn(
              "inline-flex min-h-12 items-center justify-center gap-2 rounded-xl border px-6 text-sm font-semibold",
              "border-danger-line bg-danger-bg text-danger transition-colors hover:border-danger hover:bg-danger-bg",
              "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-danger focus-visible:ring-offset-2",
              "disabled:cursor-wait disabled:opacity-60",
            )}
          >
            {stopping ? (
              <Loader2 aria-hidden="true" className="size-4 animate-spin" />
            ) : (
              <Square
                aria-hidden="true"
                className="size-3.5 fill-current"
              />
            )}
            {stopping ? "Stopping…" : "Stop scan"}
          </button>
        ) : scannerAvailable ? (
          <button
            type="button"
            onClick={onRun}
            disabled={starting}
            className={cn(
              "inline-flex min-h-12 items-center justify-center gap-2 rounded-xl px-6 text-sm font-semibold",
              "bg-brand text-brand-ink transition-colors hover:bg-brand-strong",
              "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand focus-visible:ring-offset-2",
              "disabled:cursor-wait disabled:opacity-60",
            )}
          >
            {starting ? (
              <Loader2 aria-hidden="true" className="size-4 animate-spin" />
            ) : (
              <RefreshCw aria-hidden="true" className="size-4" />
            )}
            {starting ? "Starting…" : "Run fresh scan"}
          </button>
        ) : (
          <span className="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl border border-line bg-surface-2 px-5 text-sm font-medium text-muted">
            <Archive aria-hidden="true" className="size-4" />
            Snapshot only
          </span>
        )}
      </div>

      {(frozenDataset ?? dataset) === "ibm" && (
        <p className="max-w-5xl text-sm leading-relaxed text-muted">
          {selectedDataset?.description}{" "}
          Reads IBM’s complete worldwide board, then applies your role, US-location,
          and time filters. IBM reports posting dates by day; use 2–7 days to
          avoid missing same-day roles. Exact hourly posting times are unavailable.
        </p>
      )}

      <div className="grid w-full max-w-5xl gap-2 rounded-xl border border-line-soft bg-surface-2/45 p-3 text-left sm:grid-cols-[auto_minmax(14rem,20rem)_1fr] sm:items-center sm:gap-4">
        <label htmlFor="analysis-mode" className="text-xs font-semibold uppercase tracking-[0.08em] text-muted">
          Screening
        </label>
        <select
          id="analysis-mode"
          value={analysisMode}
          disabled={controlsDisabled}
          onChange={(event) => onAnalysisModeChange(event.target.value as "fast" | "full")}
          className="min-h-11 w-full rounded-lg border border-line bg-surface px-3 text-sm font-medium text-text transition-colors hover:border-faint focus-visible:border-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand/25 disabled:cursor-not-allowed disabled:opacity-60"
        >
          <option value="fast">Fast · posting rules</option>
          <option value="full">Full · local AI analysis</option>
        </select>
        <span className="text-xs leading-relaxed text-muted">
          {analysisMode === "full"
            ? "AI screening"
            : "Posting rules"}
        </span>
      </div>

      {(running || !scannerAvailable) && (
        <p
          aria-live="polite"
          className="flex max-w-2xl items-start justify-center gap-2 text-center text-sm leading-relaxed text-muted"
        >
        <span
          className={cn(
            "mt-[0.45rem] size-1.5 shrink-0 rounded-full",
            running || scannerAvailable ? "bg-brand" : "bg-faint",
          )}
        />
        {running
          ? "Scanning…"
          : scannerAvailable
                ? ""
                : "Scanner offline."}
        </p>
      )}
    </fieldset>
  )
}

/*
  The frozen twin of `Picker`: same shell, no options, no interaction. It is
  not a disabled `select` on purpose — a disabled control still reads as one
  you could open, and it keeps the losing options one keystroke away.
*/
function LockedField({
  label,
  icon,
  value,
}: {
  label: string
  icon: React.ReactNode
  value: string
}) {
  return (
    <div className="block min-w-0">
      <span className="mb-2 block text-xs font-semibold uppercase tracking-[0.08em] text-muted">
        {label}
      </span>
      <span className="relative block">
        <span className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2">
          {icon}
        </span>

        <span
          className={cn(
            "flex min-h-12 w-full items-center truncate rounded-xl",
            "border border-brand-line bg-brand-soft pl-11 pr-10",
            "text-sm font-medium text-brand-deep",
          )}
        >
          {value}
        </span>

        <Lock
          aria-hidden="true"
          className="pointer-events-none absolute right-4 top-1/2 size-3.5 -translate-y-1/2 text-brand"
        />
      </span>
    </div>
  )
}

function Picker({
  label,
  name,
  icon,
  value,
  onChange,
  options,
}: {
  label: string
  name: string
  icon: React.ReactNode
  value: string
  onChange: (value: string) => void
  options: { value: string; label: string }[]
}) {
  return (
    <label className="block min-w-0">
      <span className="mb-2 block text-xs font-semibold uppercase tracking-[0.08em] text-muted">
        {label}
      </span>
      <span className="relative block">
        <span className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2">
          {icon}
        </span>

        <select
          name={name}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          className={cn(
            "min-h-12 w-full appearance-none truncate rounded-xl border border-line bg-surface",
            "pl-11 pr-10 text-sm text-text transition-colors",
            "hover:border-faint",
            "focus-visible:border-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand/25",
          )}
        >
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>

        <ChevronDown
          aria-hidden="true"
          className="pointer-events-none absolute right-4 top-1/2 size-4 -translate-y-1/2 text-faint"
        />
      </span>
    </label>
  )
}

export function RunConsoleSkeleton() {
  return (
    <div className="shimmer mx-auto flex h-[4.5rem] w-full max-w-4xl items-center justify-center rounded-xl border border-line bg-surface">
      <Loader2 aria-hidden="true" className="size-4 animate-spin text-faint" />
      <span className="sr-only">Loading controls</span>
    </div>
  )
}
