export type ApplicationEvent = {
  uid: string
  appliedAt: string
  title?: string
  company?: string
  categories?: string[]
}

const HISTORY_KEY = "atsift.application-history"

export function readHistory(): ApplicationEvent[] {
  try {
    const data: unknown = JSON.parse(localStorage.getItem(HISTORY_KEY) ?? "[]")
    if (!Array.isArray(data)) return []
    return data.filter((event): event is ApplicationEvent => event && typeof event.uid === "string" &&
      typeof event.appliedAt === "string" && Number.isFinite(Date.parse(event.appliedAt)) &&
      (event.title === undefined || typeof event.title === "string") &&
      (event.company === undefined || typeof event.company === "string") &&
      (event.categories === undefined || (Array.isArray(event.categories) && event.categories.every((category: unknown) => typeof category === "string"))))
  } catch { return [] }
}

export function recordApplication(uid: string, metadata?: { title?: string; company?: string; categories?: string[] }) {
  try {
    const current = readHistory()
    if (current.some((event) => event.uid === uid)) return
    localStorage.setItem(HISTORY_KEY, JSON.stringify([
      ...current, { uid, appliedAt: new Date().toISOString(), ...metadata },
    ]))
    window.dispatchEvent(new Event("atsift:applications"))
  } catch {
    // Local analytics should never interfere with applying to a job.
  }
}
