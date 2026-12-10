// Real Chromium: the anchor status in a snapshot row at phone and wide widths.
import { describe, it, expect, afterEach, vi } from "vitest"
import { userEvent } from "vitest/browser"
import { render, cleanup } from "@testing-library/react"
import "@/app/globals.css"

vi.hoisted(() => { (globalThis as { process?: unknown }).process ??= { env: { NEXT_PUBLIC_APP_VERSION: "test" } } })
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  const t = (key: string, vars?: Record<string, string | number>) =>
    Object.entries(vars ?? {}).reduce((s, [k, v]) => s.replaceAll(`{${k}}`, String(v)), (STRINGS as Record<string, string>)[key] ?? key)
  return { useT: () => t, useTranslationsLoader: () => {} }
})
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: { locale: string }) => unknown) => sel({ locale: "ru" }) }))

import { LabCheckpointAnchor } from "@/components/labs/lab-checkpoint-anchor"
import { LC_CSS } from "@/components/labs/lab-checkpoints-style"
import { STRINGS } from "@/lib/i18n/strings"

const S = STRINGS as Record<string, string>
// Минимум WCAG 2.2 (критерий 2.5.8) для цели нажатия, пикселей.
const MIN_TARGET = 24

afterEach(() => cleanup())

// Та же раскладка, что у строки с контрольной суммой: гибкая строка с переносом.
function mount(width: number): HTMLElement {
  const { container } = render(
    <div style={{ width, display: "flex", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
      <style>{LC_CSS}</style>
      <LabCheckpointAnchor anchor={{ state: "confirmed", at: "2026-12-10T09:00:00Z", btc_height: 850000 }} proofUrl="/proof" />
    </div>,
  )
  return container.firstElementChild as HTMLElement
}

describe("статус закрепления снимка: раскладка", () => {
  it.each([320, 360, 1400])("ширина %i: нажимается, фраза раскрывается под строкой и не вылезает за границы", async width => {
    const box = mount(width)
    const mark = box.querySelector("button") as HTMLElement
    expect(mark.getBoundingClientRect().height).toBeGreaterThanOrEqual(MIN_TARGET)
    await userEvent.click(mark)
    const note = box.querySelector('[role="note"]') as HTMLElement
    expect(note.textContent).toBe(S["labCheckpoints.anchor.hint"])
    const b = box.getBoundingClientRect()
    const n = note.getBoundingClientRect()
    expect(n.left).toBeGreaterThanOrEqual(b.left - 0.5)
    expect(n.right).toBeLessThanOrEqual(b.right + 0.5)
    expect(box.scrollWidth).toBeLessThanOrEqual(box.clientWidth)
    expect(n.top).toBeGreaterThanOrEqual(mark.getBoundingClientRect().bottom - 0.5) // под строкой, а не сбоку
    const link = box.querySelector("a") as HTMLElement
    expect(link.textContent).toBe(S["labCheckpoints.anchor.download"])
    expect(link.getBoundingClientRect().height).toBeGreaterThanOrEqual(MIN_TARGET)
    expect(link.getBoundingClientRect().right).toBeLessThanOrEqual(b.right + 0.5)
  })
})
