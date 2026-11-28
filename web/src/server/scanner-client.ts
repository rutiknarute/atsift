import "server-only"

/*
  The one place that talks to the Flask scanner.

  Availability is decided by an actual health probe, never by whether a URL is
  configured — a URL that merely parses is not a reachable scanner.
*/

const HEALTH_TTL_MS = 10_000

let healthCache: { ok: boolean; at: number } | null = null
let healthPending: Promise<boolean> | null = null

export function scannerBaseUrl(): string | null {
  const raw = process.env.SCANNER_API_BASE_URL?.trim()

  if (!raw) return null

  try {
    return new URL(raw).origin
  } catch {
    return null
  }
}

function authHeaders(): Record<string, string> {
  const token = process.env.SCANNER_API_TOKEN?.trim()

  return token ? { Authorization: `Bearer ${token}` } : {}
}

export async function fetchScanner<T>(
  path: string,
  init: RequestInit = {},
  timeoutMs = 20_000,
): Promise<T> {
  const response = await fetchScannerResponse(path, init, timeoutMs)
  if (!response.ok) throw new Error(`Scanner responded ${response.status}`)
  return (await response.json()) as T
}

export async function fetchScannerResponse(
  path: string,
  init: RequestInit = {},
  timeoutMs = 20_000,
): Promise<Response> {
  const base = scannerBaseUrl()

  if (!base) throw new Error("No scanner configured.")

  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)

  try {
    const response = await fetch(`${base}${path}`, {
      ...init,
      cache: "no-store",
      signal: controller.signal,
      headers: {
        "Content-Type": "application/json",
        ...authHeaders(),
        ...(init.headers ?? {}),
      },
    })

    return response
  } finally {
    clearTimeout(timer)
  }
}

export async function scannerAvailable(): Promise<boolean> {
  const base = scannerBaseUrl()

  if (!base) return false

  const now = Date.now()

  if (healthCache && now - healthCache.at < HEALTH_TTL_MS) {
    return healthCache.ok
  }

  // Initial meta, status and jobs requests share the same health probe.
  healthPending ??= probeHealth(base).finally(() => { healthPending = null })
  return healthPending
}

async function probeHealth(base: string): Promise<boolean> {

  let ok = false
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), 2_500)

  try {
    const response = await fetch(`${base}/api/health`, {
      cache: "no-store",
      signal: controller.signal,
    })

    ok = response.ok
  } catch {
    ok = false
  } finally {
    clearTimeout(timer)
  }

  healthCache = { ok, at: Date.now() }

  return ok
}
