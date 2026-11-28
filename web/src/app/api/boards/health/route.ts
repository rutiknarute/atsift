import { NextResponse } from "next/server"

import { fetchScanner, scannerAvailable } from "@/server/scanner-client"
import type { BoardHealthReport } from "@/lib/types"

const EMPTY: BoardHealthReport = { updated_at: null, boards: [], catalogs: [] }

export async function GET() {
  if (!(await scannerAvailable())) {
    return NextResponse.json({ ...EMPTY, scanner_available: false })
  }

  try {
    const data = await fetchScanner<BoardHealthReport>("/api/boards/health")

    return NextResponse.json({ ...data, scanner_available: true })
  } catch {
    return NextResponse.json({ ...EMPTY, scanner_available: false })
  }
}
