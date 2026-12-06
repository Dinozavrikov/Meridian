// Реальный Chromium: метка сборки и раскрытое объяснение при ширине 390 и 1280.
import type { ComponentProps } from "react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, fireEvent, render } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import { page } from "vitest/browser"
import "@/app/globals.css"
import { FeedStyles } from "@/components/feed/feed-styles"
import { FeedGroupCard } from "@/components/feed/feed-group-card"
import type { FeedGroup } from "@/lib/feed-groups"

vi.hoisted(() => { (globalThis as { process?: unknown }).process ??= { env: { NEXT_PUBLIC_APP_VERSION: "test" } } })
vi.mock("next/link", async () => {
  const { createElement } = await import("react")
  return { __esModule: true, default: ({ children, ...p }: ComponentProps<"a">) => createElement("a", p, children) }
})
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  const t = (key: string, vars?: Record<string, string | number>) =>
    Object.entries(vars ?? {}).reduce((s, [k, v]) => s.replaceAll(`{${k}}`, String(v)), (STRINGS as Record<string, string>)[key] ?? key)
  return { useT: () => t, useTranslationsLoader: () => {} }
})
vi.mock("@/lib/api", async () => ({ ...(await vi.importActual<Record<string, unknown>>("@/lib/api")), authApi: { me: () => new Promise(() => {}) } }))
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: unknown) => unknown) => sel({ user: { username: "me", id: 1 } }) }))
vi.mock("@/lib/i18n/useTypeRu", () => ({ useTypeRu: () => ({ hypothesis: "Гипотеза" }) }))
vi.mock("@/lib/i18n/useContentT", () => ({
  useContentT: () => ({ ct: (_a: string, _b: number, _c: string, f: string) => f, ensure: vi.fn() }),
  useTranslatedField: () => "", useListContentTranslation: () => [],
}))
vi.mock("@/lib/i18n/useDynamicT", () => ({ useDynamicTranslate: () => (s: string) => s }))
vi.mock("@/lib/confirm", () => ({ askConfirm: vi.fn(), askConfirmText: vi.fn() }))
vi.mock("@/lib/toast", () => ({ toast: vi.fn() }))
vi.mock("@/components/ui/avatar", () => ({ Avatar: () => null }))
vi.mock("@/components/entities/entity-quick-add-menu", () => ({ EntityQuickAddMenu: () => null }))
vi.mock("@/components/entities/link-modal", () => ({ LinkModal: () => null }))
vi.mock("@/components/feed/repost-modal", () => ({ RepostModal: () => null }))
afterEach(cleanup)

const mine = {
  key: "hypothesis:1",
  core: { id: 1, entity_id: 1, type: "hypothesis", title: "Гипотеза с достаточно длинным названием для переноса", preview: "текст", author_username: "other",
    author_display: "Другой", author_avatar_url: null, visibility: "public", created_at: "2026-11-06T10:00:00Z", comment_count: 0, note_count: 0, notes: [], status: "active", is_personal_core: true, has_links: true },
  members: [], internal: [], outside: [], activity: "2026-11-06T10:00:00Z", size: 1, topics: [], mine: true, has_auto_card: true,
} as unknown as FeedGroup

it.each([390, 1280])("fits the label and the explanation at %i px", async width => {
  await page.viewport(width, 900)
  render(<QueryClientProvider client={new QueryClient()}><div className="mf"><FeedStyles /><FeedGroupCard group={mine} /></div></QueryClientProvider>)
  const card = document.querySelector("article") as HTMLElement
  const mark = card.querySelector<HTMLElement>(".mf-mine")
  expect(mark?.innerText).toContain("Моя сборка")
  expect(mark!.getBoundingClientRect().height).toBeGreaterThanOrEqual(32)
  fireEvent.click(mark!)
  const box = card.getBoundingClientRect()
  const outside = [...card.querySelectorAll<HTMLElement>(".mf-meta *, .mf-assembly, .mf-assembly *, .mf-foot button, .mf-foot a")]
    .filter(el => { const r = el.getBoundingClientRect(); return r.width > 0 && (r.left < box.left - 0.5 || r.right > box.right + 0.5) })
  expect(outside.map(el => `${el.tagName}.${el.getAttribute("class")}`)).toEqual([])
  expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(width)
  for (const p of card.querySelectorAll(".mf-assembly p")) expect(getComputedStyle(p).textTransform).toBe("none")
  const panelBottom = card.querySelector(".mf-assembly")!.getBoundingClientRect().bottom
  expect(card.querySelector(".mf-title")!.getBoundingClientRect().top - panelBottom).toBeGreaterThanOrEqual(12)
  expect(card.querySelectorAll('button[aria-label="Разобрать сборку"]')).toHaveLength(1)
  await page.screenshot({ element: card, path: `../../.pc-shots/assembly-${width}.png` })
})
