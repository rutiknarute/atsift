import { NextResponse } from "next/server"

import { fetchScannerResponse, scannerAvailable } from "@/server/scanner-client"
import type { Job, JobsResponse } from "@/lib/types"
import { withLogos } from "@/server/job-logo"

function hasConfirmedUsLocation(job: Job) {
  // Keep the product-level India exclusion effective for packaged or legacy
  // records that do not yet carry a scanner location verdict.
  if (/\b(?:india|bangalore|bengaluru|hyderabad|mumbai|new delhi|delhi|gurgaon|gurugram|chennai|pune|noida|kolkata|ahmedabad|chandigarh|kochi|coimbatore|indore|jaipur|lucknow|surat)\b/i.test(job.location ?? "")) return false
  if (!job.location_verdict) return true
  if (job.location_verdict === "US") return true
  if (job.location_verdict === "NON_US") return false

  return job.analysis?.us_location_eligible === "YES"
}

export async function GET(request: Request) {
  const { searchParams } = new URL(request.url)
  const query = searchParams.toString()

  if (await scannerAvailable()) {
    try {
      const response = await fetchScannerResponse(
        `/api/jobs${query ? `?${query}` : ""}`,
        { headers: request.headers.has("If-None-Match") ? { "If-None-Match": request.headers.get("If-None-Match")! } : {} },
      )
      const headers: Record<string, string> = { "Cache-Control": "private, no-cache" }
      const etag = response.headers.get("ETag")
      if (etag) headers.ETag = etag
      if (response.status === 304) return new Response(null, { status: 304, headers })
      if (!response.ok) throw new Error(`Scanner responded ${response.status}`)
      const data = await response.json() as JobsResponse
      const jobs = (data.jobs ?? [])
        .filter(hasConfirmedUsLocation)
        .map(withLogos)

      return NextResponse.json({
        ...data,
        jobs,
        count: jobs.length,
        source: "scanner",
      }, { headers })
    } catch {
      // Fall through to the packaged snapshot.
    }
  }

  const hours = Number(searchParams.get("lookback_hours")) || null
  const { snapshotJobs } = await import("@/server/public-data")
  const jobs = snapshotJobs()

  return NextResponse.json({
    jobs,
    count: jobs.length,
    scanned_at: null,
    lookback_hours: hours,
    dataset: "core",
    source: "snapshot",
  } satisfies JobsResponse & { source: string })
}
