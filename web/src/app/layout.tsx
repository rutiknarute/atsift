import type { Metadata, Viewport } from "next"
import localFont from "next/font/local"

import "./globals.css"

// Bundle fonts so builds do not depend on Google Fonts URLs or availability.
const inter = localFont({
  src: "./fonts/inter-latin.woff2",
  variable: "--font-inter",
  weight: "100 900",
  display: "swap",
})

const interTight = localFont({
  src: "./fonts/inter-tight-latin.woff2",
  variable: "--font-inter-tight",
  weight: "500 800",
  display: "swap",
})

const monoLabel = localFont({
  src: "./fonts/jetbrains-mono-latin.woff2",
  variable: "--font-mono-label",
  weight: "400 500",
  display: "swap",
  adjustFontFallback: false,
})

export const metadata: Metadata = {
  title: "ATSift — fresh roles, on your timeframe",
  description:
    "Sweep verified company job boards for fresh non-senior roles, with US-location and OPT screening.",
}

export const viewport: Viewport = {
  themeColor: "#f5f7fc",
}

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body
        className={`${inter.variable} ${interTight.variable} ${monoLabel.variable}`}
      >
        {children}
      </body>
    </html>
  )
}
