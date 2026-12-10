// Real Chromium: every button and link in a snapshot row can be hit with a finger at phone width.
import { describe, it, expect, afterEach, vi } from "vitest"
import { userEvent } from "vitest/browser"
import { render, cleanup, screen } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import "@/app/globals.css"

vi.hoisted(() => { (globalThis as { process?: unknown }).process ??= { env: { NEXT_PUBLIC_APP_VERSION: "test" } } })
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  const t = (key: string, vars?: Record<string, string | number>) =>
    Object.entries(vars ?? {}).reduce((s, [k, v]) => s.replaceAll(`{${k}}`, String(v)), (STRINGS as Record<string, string>)[key] ?? key)
  return { useT: () => t, useTranslationsLoader: () => {} }
})
vi.mock("@/lib/i18n/useDynamicT", () => ({ useDynamicTranslate: () => (s: string) => s }))
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: { locale: string }) => unknown) => sel({ locale: "ru" }) }))

import { api } from "@/lib/api"
import { LabCheckpointsTab } from "@/components/labs/lab-checkpoints-tab"
import type { Checkpoint } from "@/lib/lab-checkpoints-api"

// Минимум WCAG 2.2 (критерий 2.5.8) для цели нажатия, пикселей.
const MIN_TARGET = 24

const cp = (id: number, over: Partial<Checkpoint> = {}): Checkpoint => ({
  id, lab_id: 5, title: `Снимок ${id}`, created_at: "2026-10-06T10:00:00Z", created_by: 1, created_by_username: "alexey",
  parent_id: null, is_published: false, published_at: null, item_count: 12, blob_bytes: 2048, schema_version: 1,
  tree_hash: "t".repeat(64), commit_hash: "ab12cd34ef56" + "0".repeat(52), ...over,
})

afterEach(() => { cleanup(); vi.restoreAllMocks() })

describe("вкладка «Снимки»: размеры целей нажатия", () => {
  it("кнопки и ссылки в строке снимка достаточно крупные для пальца на телефоне", async () => {
    const items = [
      cp(2, { anchor: { state: "confirmed", at: "2026-12-10T09:00:00Z", btc_height: 850000 } }),
      cp(1),
    ]
    vi.spyOn(api, "get").mockImplementation((async (url: string) =>
      url.endsWith("/storage") ? { data: { used_bytes: 1, budget_bytes: 1000, warn: false } } : { data: items }) as never)
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <div style={{ width: 360 }}><LabCheckpointsTab labId={5} labIsPublic canPublish /></div>
      </QueryClientProvider>,
    )
    const rows = await screen.findAllByTestId("checkpoint-row")
    expect(rows).toHaveLength(2)
    await userEvent.click(screen.getAllByTestId("checkpoint-anchor")[0]) // раскрыть подсказку: в ней ссылка на скачивание
    const small: string[] = []
    for (const row of rows) {
      for (const el of Array.from(row.querySelectorAll("button, a"))) {
        const h = el.getBoundingClientRect().height
        if (h < MIN_TARGET) small.push(`${(el.getAttribute("aria-label") ?? el.textContent ?? "").trim()}: ${Math.round(h)}px`)
      }
    }
    expect(small).toEqual([]) // пустой список = все цели не меньше минимума; иначе тут имена мелких кнопок
  })
})
