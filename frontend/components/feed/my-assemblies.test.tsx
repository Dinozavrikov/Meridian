// Фильтр "Мои сборки" в настоящей ленте.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import type { ComponentProps } from "react"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { FeedGroupsView } from "@/components/feed/feed-groups-view"
import type { FeedGroup, FeedGroupsPage } from "@/lib/feed-groups"

type Counts = { mine: number; waiting: number; outside: number }
const h = vi.hoisted(() => ({
  user: { username: "me" } as { username: string } | null,
  counts: { mine: 1, waiting: 1, outside: 2 } as { mine: number; waiting: number; outside: number },
  groups: vi.fn(), lists: vi.fn(), remove: vi.fn(),
}))
vi.mock("next/link", async () => {
  const { createElement } = await import("react")
  return { default: ({ children, ...p }: ComponentProps<"a">) => createElement("a", p, children) }
})
vi.mock("@/lib/api", async () => ({
  ...(await vi.importActual<typeof import("@/lib/api")>("@/lib/api")),
  api: { delete: h.remove }, feedApi: { groupsPublic: h.groups, assignments: h.lists },
}))
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  return {
    useT: () => (key: string, params?: Record<string, unknown>) => Object.entries(params ?? {}).reduce(
      (s, [k, v]) => s.split(`{${k}}`).join(String(v)), (STRINGS as Record<string, string>)[key] ?? key),
  }
})
vi.mock("@/lib/i18n/useTypeRu", () => ({ useTypeRu: () => ({ observation: "Наблюдение" }) }))
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: unknown) => unknown) => sel({ user: h.user, locale: "ru" }) }))
vi.mock("@/lib/use-infinite-scroll-sentinel", () => ({ useInfiniteScrollSentinel: () => ({ current: null }) }))
vi.mock("@/components/feed/feed-group-card", () => ({
  FeedGroupCard: ({ group }: { group: FeedGroup }) => <article data-group-key={group.key}>{group.key}</article>,
}))

const mk = (id: number): FeedGroup => ({
  key: `observation:${id}`,
  core: { id, entity_id: id, type: "observation", title: `T${id}`, preview: "", author_username: "o", author_display: "o", created_at: "2026-11-01T00:00:00Z" },
  members: [], internal: [], outside: [], activity: "2026-11-01T00:00:00Z", size: 1, topics: [],
})
const feed = async (p?: { mine?: boolean }): Promise<FeedGroupsPage> => {
  const c: Counts = h.counts
  const ids = p?.mine ? (c.mine ? [1] : []) : [1, 2]
  return { groups: ids.map(mk), page: 1, page_size: 20, total: p?.mine ? c.mine : 5, total_pages: 1, type_counts: {}, topics: [],
    mine_count: c.mine, waiting_count: c.waiting, outside_count: c.outside }
}
const row = (id: number, over: Record<string, unknown> = {}) => ({
  entity_type: "observation", entity_id: id, assigned_at: "2026-11-20T10:00:00Z", accessible: true, title: `Запись ${id}`, preview: "", ...over,
})
const listPage = (items: unknown[], page = 1, total_pages = 1) => ({ items, page, total_pages, total: items.length })

beforeEach(() => {
  localStorage.clear()
  h.user = { username: "me" }
  h.counts = { mine: 1, waiting: 1, outside: 2 }
  h.groups.mockReset().mockImplementation(feed)
  h.lists.mockReset().mockImplementation(async (_lab: number | null, bucket: string) => listPage(
    bucket === "waiting" ? [row(10)] : [row(20), row(21, { accessible: false, title: null, preview: null })]))
  h.remove.mockReset().mockResolvedValue({ data: {} })
})
afterEach(cleanup)

const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}><FeedGroupsView scope={{ type: "public" }} /></QueryClientProvider>)
const toggle = () => screen.findByTestId("filter-mine")
const outsideLine = () => screen.findByRole("button", { name: "Еще 2 назначения вне этой ленты" })
async function open() { mount(); fireEvent.click(await toggle()) }

describe("my assemblies filter", () => {
  it("harness: draws the feed and offers nothing to a guest", async () => {
    h.user = null
    mount()
    await screen.findByText("observation:2")
    expect(screen.queryByTestId("filter-mine")).toBeNull()
  })

  it("stays hidden for a viewer without assignments", async () => {
    h.counts = { mine: 0, waiting: 0, outside: 0 }
    mount()
    await screen.findByText("observation:2")
    expect(screen.queryByTestId("filter-mine")).toBeNull()
  })

  it("toggle: asks the server and keeps the unfiltered total", async () => {
    mount()
    expect((await toggle()).textContent).toBe("Мои сборки1")
    fireEvent.click(await toggle())
    await waitFor(() => expect(h.groups.mock.calls.some(c => c[0]?.mine === true)).toBe(true))
    await waitFor(() => expect(screen.queryByText("observation:2")).toBeNull())
    expect((await toggle()).getAttribute("aria-pressed")).toBe("true")
    expect(screen.getByTestId("filter-all").textContent).toContain("5")
    fireEvent.click(await toggle())
    await screen.findByText("observation:2")
    expect(screen.queryByText("Ждут связей · 1")).toBeNull()
  })

  it("pending: keeps the counts while another selection is loading", async () => {
    mount()
    await toggle()
    h.groups.mockImplementation(() => new Promise(() => {}))
    fireEvent.click(await toggle())
    await waitFor(() => expect(h.groups.mock.calls.some(c => c[0]?.mine === true)).toBe(true))
    await waitFor(() => expect(screen.queryByText("observation:2")).toBeNull())
    expect((await toggle()).textContent).toBe("Мои сборки1")
  })

  it("lists: shows waiting records and loads the outside list only on request", async () => {
    await open()
    await screen.findByText("Ждут связей · 1")
    await screen.findByRole("link", { name: "Запись 10" })
    const line = await outsideLine()
    expect(line.getAttribute("aria-expanded")).toBe("false")
    expect(h.lists.mock.calls.map(c => c[1])).toEqual(["waiting"])
    fireEvent.click(line)
    await screen.findByRole("link", { name: "Запись 20" })
    expect(line.getAttribute("aria-expanded")).toBe("true")
  })

  it("unavailable: names neither the record nor the reason", async () => {
    await open()
    fireEvent.click(await outsideLine())
    const hidden = (await screen.findByText("Запись недоступна")).closest("li")!
    expect(hidden.querySelector("a")).toBeNull()
    expect(hidden.textContent).toContain("Наблюдение")
    expect(hidden.textContent).toContain("Назначено:")
    expect(hidden.querySelector("button")?.textContent).toBe("Снять назначение")
  })

  it("removal: removes the assignment and refreshes the counts", async () => {
    await open()
    await screen.findByRole("link", { name: "Запись 10" })
    h.remove.mockImplementation(async () => { h.counts = { mine: 0, waiting: 0, outside: 0 }; return { data: {} } })
    fireEvent.click(screen.getByRole("button", { name: "Снять назначение" }))
    await waitFor(() => expect(h.remove).toHaveBeenCalledWith("/api/v1/personal-cores/observation/10"))
    await waitFor(() => expect(screen.queryByText("Ждут связей · 1")).toBeNull())
    expect(screen.queryByTestId("filter-mine")).not.toBeNull()   // включенный фильтр можно выключить
    await screen.findByText("Готовых сборок в этой ленте пока нет")
  })

  it("removal error: is translated", async () => {
    h.remove.mockRejectedValue({ response: { data: { detail: "raw" } } })
    await open()
    await screen.findByRole("link", { name: "Запись 10" })
    fireEvent.click(screen.getByRole("button", { name: "Снять назначение" }))
    expect((await screen.findByRole("alert")).textContent).toBe("Не получилось снять назначение. Попробуйте еще раз")
  })

  it("pages: loads the next portion on request", async () => {
    h.counts = { mine: 1, waiting: 2, outside: 0 }
    h.lists.mockImplementation(async (_lab: number | null, _bucket: string, page: number) => listPage([row(page === 1 ? 10 : 11)], page, 2))
    await open()
    await screen.findByRole("link", { name: "Запись 10" })
    fireEvent.click(screen.getByRole("button", { name: "Показать еще" }))
    await screen.findByRole("link", { name: "Запись 11" })
    expect(screen.queryByRole("button", { name: "Показать еще" })).toBeNull()
  })
})
