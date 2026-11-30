import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, render, screen } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { FeedGroupCard } from "@/components/feed/feed-group-card"
import type { FeedGroup } from "@/lib/feed-groups"

const h = vi.hoisted(() => ({ user: null as null | { username: string } }))
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: unknown) => unknown) => sel({ user: h.user, locale: "ru" }) }))
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  return { useT: () => (key: string) => (STRINGS as Record<string, string>)[key] ?? key }
})
vi.mock("@/lib/i18n/useTypeRu", () => ({ useTypeRu: () => ({ observation: "O" }) }))
vi.mock("@/lib/i18n/useContentT", () => ({ useContentT: () => ({ ct: (_a: string, _b: number, _c: string, f: string) => f, ensure: () => {} }) }))
vi.mock("@/lib/i18n/useDynamicT", () => ({ useDynamicTranslate: () => (s: string) => s, useDynamicT: () => (s: string) => s }))
vi.mock("@/components/feed/maturation-stepper", () => ({ MaturationStepper: () => null }))
vi.mock("@/components/feed/verify-track", () => ({ VerifyTrack: () => null }))
vi.mock("@/components/entities/entity-quick-add-menu", () => ({
  EntityQuickAddMenu: (p: { triggerLabel?: string; defaultMode?: string }) =>
    <div data-testid="menu" data-label={p.triggerLabel ?? ""} data-mode={p.defaultMode ?? ""} />,
}))

const TYPES = ["observation", "hypothesis", "prediction", "worldview", "question", "task"]
const lone = (hasLinks: boolean, type = "observation"): FeedGroup => ({
  key: `${type}:1`,
  core: { id: 1, entity_id: 1, type, title: "T", preview: "", author_username: "me", author_display: "me",
          created_at: "2026-11-01T00:00:00Z", visibility: "public", is_personal_core: false, has_links: hasLinks },
  members: [], internal: [], outside: [], activity: "2026-11-01T00:00:00Z", size: 1, topics: [],
})
const card = (qc: QueryClient, group: FeedGroup) => <QueryClientProvider client={qc}><FeedGroupCard group={group} /></QueryClientProvider>
const menu = (hasLinks: boolean, type?: string) => {
  render(card(new QueryClient(), lone(hasLinks, type)))
  const el = screen.getByTestId("menu")
  return [el.dataset.label, el.dataset.mode]
}
beforeEach(() => { h.user = { username: "me" } })
afterEach(cleanup)

describe("lone record in the feed", () => {
  it("offers linking existing records", () => {
    expect(menu(false)).toEqual(["Связать", "link"])
    expect(screen.queryByText("В этой ленте связанных записей нет")).not.toBeNull()
  })
  it.each(TYPES)("offers linking for a lone %s", type => { expect(menu(false, type)).toEqual(["Связать", "link"]) })
  it("gives a linked task the same menu as other records", () => { expect(menu(true, "task")).toEqual(["", "create"]) })
  // Окна создания живут внутри меню: пересоздание оборвало бы их второй шаг.
  it("keeps the task menu mounted after the first link", () => {
    const qc = new QueryClient()
    const view = render(card(qc, lone(false, "task")))
    const before = screen.getByTestId("menu")
    view.rerender(card(qc, lone(true, "task")))
    expect(screen.getByTestId("menu")).toBe(before)
    expect(before.dataset.mode).toBe("create")
  })
  it("keeps the usual menu when the record has links", () => { expect(menu(true)).toEqual(["", "create"]) })
  it("does not offer linking to a guest", () => { h.user = null; expect(menu(false)).toEqual(["", "create"]) })
})
