// Метка "Моя сборка" и объяснение на настоящей карточке.
import type { ComponentProps, ReactNode } from "react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { FeedGroupCard } from "@/components/feed/feed-group-card"
import { CoreRevealContext } from "@/lib/feed-reveal"
import type { FeedGroup } from "@/lib/feed-groups"

const h = vi.hoisted(() => ({ toast: vi.fn(), remove: vi.fn() }))
vi.mock("next/link", async () => {
  const { createElement } = await import("react")
  return { default: ({ children, ...p }: ComponentProps<"a">) => createElement("a", p, children) }
})
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  return { useT: () => (key: string) => (STRINGS as Record<string, string>)[key] ?? key }
})
vi.mock("@/lib/i18n/useTypeRu", () => ({ useTypeRu: () => ({ hypothesis: "Гипотеза" }) }))
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: unknown) => unknown) => sel({ user: { username: "me" }, locale: "ru" }) }))
vi.mock("@/lib/i18n/useContentT", () => ({ useContentT: () => ({ ct: (_a: string, _b: number, _c: string, f: string) => f, ensure: vi.fn() }) }))
vi.mock("@/lib/i18n/useDynamicT", () => ({ useDynamicTranslate: () => (s: string) => s }))
vi.mock("@/lib/api", async () => ({ ...(await vi.importActual<typeof import("@/lib/api")>("@/lib/api")), api: { delete: h.remove } }))
vi.mock("@/lib/confirm", () => ({ askConfirmText: vi.fn() }))
vi.mock("@/lib/toast", () => ({ toast: h.toast }))
vi.mock("@/components/ui/avatar", () => ({ Avatar: () => null }))
vi.mock("@/components/entities/entity-quick-add-menu", () => ({ EntityQuickAddMenu: () => null }))
vi.mock("@/components/feed/repost-modal", () => ({ RepostModal: () => null }))

const IN_FEED = "Здесь записи этой ленты, напрямую связанные с центральной."
const ON_PAGE = "Здесь записи, напрямую связанные с центральной."
const COMMON = [
  "Эту группировку видите только вы. Видимость самих записей не изменилась.",
  "Если разобрать сборку, записи и связи между ними сохранятся.",
]
const AUTO = "Карточка вокруг этой записи есть в ленте и без вашей сборки. Состав может отличаться."
const group = (over: Partial<FeedGroup> = {}): FeedGroup => ({
  key: "hypothesis:1",
  core: { id: 1, entity_id: 1, type: "hypothesis", title: "T", preview: "", author_username: "o", author_display: "o", created_at: "2026-11-01T00:00:00Z", is_personal_core: true, has_links: true },
  members: [], internal: [], outside: [], activity: "2026-11-01T00:00:00Z", size: 1, topics: [], mine: true, ...over,
})
const reveal = { begin: vi.fn(), done: vi.fn(), cancel: vi.fn() }
const qc = () => new QueryClient({ defaultOptions: { mutations: { retry: false } } })
function mount(g: FeedGroup = group(), props: Partial<ComponentProps<typeof FeedGroupCard>> = {}) {
  const client = qc()
  const wrap = (node: ReactNode) => (
    <QueryClientProvider client={client}><CoreRevealContext.Provider value={reveal}>{node}</CoreRevealContext.Provider></QueryClientProvider>
  )
  const view = render(wrap(<FeedGroupCard group={g} {...props} />))
  return { ...view, update: (next: FeedGroup) => view.rerender(wrap(<FeedGroupCard group={next} {...props} />)) }
}
const mark = () => screen.getByRole("button", { name: "Моя сборка" })
const panel = () => document.querySelector<HTMLElement>(".mf-assembly")
const lines = () => [...(panel()?.querySelectorAll("p") ?? [])].map(p => p.textContent)
function open() { fireEvent.click(mark()); return within(panel()!).getByRole("button", { name: "Разобрать сборку" }) }

beforeEach(() => { h.toast.mockReset(); h.remove.mockReset().mockResolvedValue({ data: {} }); reveal.cancel.mockReset() })
afterEach(cleanup)

describe("my assembly on the card", () => {
  it("visible label: the words are on screen only for my assembly", () => {
    mount()
    expect(mark().textContent).toContain("Моя сборка")
    cleanup()
    mount(group({ mine: false }))
    expect(screen.queryByRole("button", { name: "Моя сборка" })).toBeNull()
  })

  it("plain sentences: toggles the explanation in order, without a heading", () => {
    mount()
    expect(mark().getAttribute("aria-expanded")).toBe("false")
    fireEvent.click(mark())
    expect(mark().getAttribute("aria-expanded")).toBe("true")
    expect(lines()).toEqual([IN_FEED, ...COMMON])
    expect(panel()!.querySelector("h1,h2,h3,h4,h5,h6")).toBeNull()
    fireEvent.click(mark())
    expect(panel()).toBeNull()
  })

  it("words the record page and the automatic card", () => {
    mount(group(), { full: true, context: "page" })
    fireEvent.click(mark())
    expect(lines()).toEqual([ON_PAGE, ...COMMON])
    cleanup()
    mount(group({ has_auto_card: true }))
    fireEvent.click(mark())
    expect(lines()).toEqual([IN_FEED, ...COMMON, AUTO])
  })

  it("cancels the pending reveal when the assembly is taken apart", async () => {
    mount()
    fireEvent.click(open())
    await waitFor(() => expect(h.remove).toHaveBeenCalledWith("/api/v1/personal-cores/hypothesis/1"))
    expect(reveal.cancel).toHaveBeenCalledWith("hypothesis:1")
  })

  it("locks the action while the request is running", async () => {
    h.remove.mockReturnValue(new Promise(() => {}))
    mount()
    const button = open()
    fireEvent.click(button)
    await waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(true))
    fireEvent.click(button)
    expect(h.remove).toHaveBeenCalledTimes(1)
  })

  it("translated error: never shows the raw server answer", async () => {
    h.remove.mockRejectedValue({ response: { data: { detail: "raw server text" } } })
    mount()
    fireEvent.click(open())
    expect((await screen.findByRole("alert")).textContent).toBe("Не получилось изменить сборку. Попробуйте еще раз")
    expect(h.toast).not.toHaveBeenCalled()
  })

  it("starts closed when the record is assembled again", () => {
    const view = mount()
    fireEvent.click(mark())
    view.update(group({ mine: false }))
    view.update(group())
    expect(mark().getAttribute("aria-expanded")).toBe("false")
  })
})
