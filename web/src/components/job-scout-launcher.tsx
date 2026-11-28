"use client"

import { useState } from "react"
import dynamic from "next/dynamic"
import { Sparkles } from "lucide-react"
import type { ComponentProps } from "react"
import type { JobScout } from "@/components/job-scout"

const Scout = dynamic(() => import("@/components/job-scout").then((module) => module.JobScout), { ssr: false })

export function JobScoutLauncher(props: ComponentProps<typeof JobScout>) {
  const [loaded, setLoaded] = useState(false)
  if (loaded) return <Scout {...props} initiallyOpen />

  return (
    <button type="button" onClick={() => setLoaded(true)} aria-label="Open AI Job Scout"
      className="fixed bottom-5 right-5 z-50 grid size-14 place-items-center rounded-full bg-brand text-brand-ink shadow-lg hover:bg-brand-strong focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand">
      <Sparkles aria-hidden="true" className="size-5" />
    </button>
  )
}
