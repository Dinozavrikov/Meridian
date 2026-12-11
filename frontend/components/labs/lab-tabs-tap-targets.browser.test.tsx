// Real Chromium: every button and link in the lab tabs (members / files) must be
// hittable with a finger at phone width (WCAG 2.2, критерий 2.5.8 — минимум 24 px).
import { describe, it, expect, afterEach, vi } from "vitest"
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
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: { locale: string }) => unknown) => sel({ locale: "ru" }) }))

import { api } from "@/lib/api"
import { LabMembersTab } from "@/components/labs/lab-members-tab"
import { LabFilesTab } from "@/components/labs/lab-files-tab"

const MIN_TARGET = 24

const member = (over: Record<string, unknown> = {}) => ({
  user_id: 10, username: "alexey", display_name: "Алексей", role: "member", score_pct: null, n_closed: 0, avatar_url: null, ...over,
})

const file = (over: Record<string, unknown> = {}) => ({
  id: 1, name: "отчет.pdf", kind: "attachment", file_kind: "document", mime_type: "application/pdf",
  size_bytes: 1234, created_at: "2026-12-10T10:00:00Z", entity_type: "hypothesis", entity_id: 7,
  entity_title: "Гипотеза про рынок", uploader_id: 3, uploader_username: "alexey",
  download_url: "/api/uploads/attachments/x.pdf", url: null, thumb_url: null, ...over,
})

afterEach(() => { cleanup(); vi.restoreAllMocks() })

describe("вкладки лаборатории: размеры целей нажатия", () => {
  it("кнопки и ссылки во вкладках участников и файлов достаточно крупные для пальца на телефоне", async () => {
    vi.spyOn(api, "get").mockImplementation((async (url: string) => {
      if (url.endsWith("/members")) return { data: [member({ role: "member" }), member({ user_id: 11, role: "admin" })] }
      if (url.endsWith("/files")) return { data: { items: [
        file({ kind: "image", file_kind: "image", mime_type: "image/png", download_url: null, url: "/api/uploads/entity_images/a.png", thumb_url: "/api/uploads/entity_images/a-thumb.png" }),
        file({ kind: "attachment" }),
      ], count: 2, truncated: false, total_bytes: 1234 } }
      return { data: null }
    }) as never)

    const { container } = render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <div style={{ width: 360 }}>
          <LabMembersTab labId={5} isOwner />
          <LabFilesTab labId={5} />
        </div>
      </QueryClientProvider>,
    )

    await screen.findAllByText("Алексей")
    await screen.findAllByText("отчет.pdf")

    const small: string[] = []
    for (const el of Array.from(container.querySelectorAll("button, a"))) {
      const r = el.getBoundingClientRect()
      if (r.height < MIN_TARGET || r.width < MIN_TARGET) {
        const label = (el.getAttribute("aria-label") ?? el.textContent ?? "").trim().replace(/\s+/g, " ")
        small.push(`${label}: h=${Math.round(r.height)}px w=${Math.round(r.width)}px`)
      }
    }
    expect(small).toEqual([])
  })
})
