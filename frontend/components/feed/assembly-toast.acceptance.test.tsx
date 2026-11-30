// Приемка: сообщение после назначения сборки. Настоящие лента и кнопка, подменены сеть и карточка.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { FeedGroupsView } from "@/components/feed/feed-groups-view"
import type { FeedGroup, FeedGroupsPage } from "@/lib/feed-groups"
import type { ToastRequest } from "@/lib/toast"

const h = vi.hoisted(() => ({
  target: 1, size: 3, holder: "hypothesis:1", pages: [[1]] as number[][], filtered: [2],
  toast: vi.fn(), reveal: vi.fn(), groups: vi.fn(), get: vi.fn(), post: vi.fn(), delete: vi.fn(),
}))
vi.mock("@/lib/toast", async () => ({ ...(await vi.importActual<typeof import("@/lib/toast")>("@/lib/toast")), toast: h.toast }))
vi.mock("@/lib/feed-motion", async () => ({ ...(await vi.importActual<typeof import("@/lib/feed-motion")>("@/lib/feed-motion")), revealCard: h.reveal }))
vi.mock("@/lib/api", async () => ({
  ...(await vi.importActual<typeof import("@/lib/api")>("@/lib/api")),
  api: { get: h.get, post: h.post, delete: h.delete }, feedApi: { groupsPublic: h.groups },
}))
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  return {
    useT: () => (key: string, params?: Record<string, unknown>) => Object.entries(params ?? {}).reduce(
      (s, [k, v]) => s.split(`{${k}}`).join(String(v)), (STRINGS as Record<string, string>)[key] ?? key),
  }
})
vi.mock("@/lib/i18n/useTypeRu", () => ({ useTypeRu: () => ({ hypothesis: "H" }) }))
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: unknown) => unknown) => sel({ user: { username: "me" } }) }))
vi.mock("@/lib/use-infinite-scroll-sentinel", () => ({ useInfiniteScrollSentinel: () => ({ current: null }) }))
vi.mock("@/components/feed/feed-group-card", async () => {
  const { PersonalCoreButton } = await import("@/components/feed/PersonalCoreButton")
  return {
    FeedGroupCard: ({ group, onTopic }: { group: FeedGroup; onTopic?: (t: string) => void }) => (
      <article data-group-key={group.key}>
        {group.key === h.holder && (
          <>
            <button data-testid="topic" onClick={() => onTopic?.("alpha")} />
            <PersonalCoreButton entityType="hypothesis" entityId={h.target} isPersonalCore={false} hasLinks variant="full" />
          </>
        )}
      </article>
    ),
  }
})

const mk = (id: number): FeedGroup => ({
  key: `hypothesis:${id}`,
  core: { id, entity_id: id, type: "hypothesis", title: `T${id}`, preview: "", author_username: "o", author_display: "o", created_at: "2026-11-01T00:00:00Z" },
  members: [], internal: [], outside: [], activity: "2026-11-01T00:00:00Z", size: id === 1 ? h.size : 2, topics: [],
})
const feed = async (p?: { page?: number; topic?: string }): Promise<FeedGroupsPage> => {
  const list = p?.topic ? [h.filtered] : h.pages
  const n = p?.page ?? 1
  return { groups: list[n - 1].map(mk), page: n, page_size: 20, total: list.flat().length, total_pages: list.length, type_counts: {}, topics: [] }
}

let freshSize = 5
let loaded = 0   // сколько запросов ушло до клика: первая загрузка не обязана быть одним запросом
const answer = (created: boolean) => h.post.mockImplementation(async () => { h.size = freshSize; return { data: { ok: true, created } } })

beforeEach(() => {
  localStorage.clear()
  h.target = 1; h.size = 3; freshSize = 5; h.holder = "hypothesis:1"; h.pages = [[1]]; h.filtered = [2]
  h.toast.mockReset()
  h.reveal.mockReset().mockResolvedValue(undefined)
  h.groups.mockReset().mockImplementation(feed)
  h.delete.mockReset().mockResolvedValue({ data: { ok: true } })
  h.get.mockReset().mockResolvedValue({ data: {} })
  h.post.mockReset()
  answer(true)
})
afterEach(cleanup)

async function assign() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}><FeedGroupsView scope={{ type: "public" }} /></QueryClientProvider>)
  const button = await screen.findByRole("button", { name: "Собрать вокруг записи" })
  await act(async () => { await new Promise(r => setTimeout(r, 150)) })
  loaded = h.groups.mock.calls.length
  fireEvent.click(button)
  await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1))
}
async function message(): Promise<ToastRequest> {
  await waitFor(() => expect(h.toast).toHaveBeenCalled())
  await act(async () => { await new Promise(r => setTimeout(r, 50)) })
  expect(h.toast).toHaveBeenCalledTimes(1)
  return h.toast.mock.calls[0][0] as ToastRequest
}

describe("acceptance: assembly message", () => {
  it("harness: assigning sends the request and reloads the feed", async () => {
    await assign()
    await waitFor(() => expect(h.groups.mock.calls.length).toBeGreaterThan(loaded))
  })

  it.each([[2, "2 записи"], [5, "5 записей"], [21, "21 запись"]])("counts %i records of the fresh card", async (size, words) => {
    freshSize = size
    await assign()
    const m = await message()
    expect(m.message).toBe(`Сборка готова · ${words}. Видна только вам`)
    expect(m.undo?.label).toBe("Отменить")
  })

  it("undo removes the assignment and reloads the feed", async () => {
    await assign()
    const m = await message()
    const before = h.groups.mock.calls.length
    await act(async () => { await m.undo!.run() })
    expect(h.delete).toHaveBeenCalledWith("/api/v1/personal-cores/hypothesis/1")
    await waitFor(() => expect(h.groups.mock.calls.length).toBeGreaterThan(before))
  })

  it("lets the toast host see a failed undo", async () => {
    h.delete.mockRejectedValue(new Error("boom"))
    await assign()
    const m = await message()
    await act(async () => { await expect(Promise.resolve(m.undo!.run())).rejects.toThrow("boom") })
  })

  it("offers no undo for an assignment that already existed", async () => {
    answer(false)
    await assign()
    expect((await message()).undo).toBeUndefined()
  })

  it("says the assembly is saved when its card cannot be shown", async () => {
    h.target = 9
    await assign()
    const m = await message()
    expect(m.message).toBe("Сборка сохранена. Видна только вам")
    expect(m.undo?.label).toBe("Отменить")
    expect(screen.queryByText("Сборка пока не появилась в ленте")).not.toBeNull()
  })

  it("later page: waits for the card and counts its records", async () => {
    h.pages = [[2], [1]]; h.holder = "hypothesis:2"
    await assign()
    expect((await message()).message).toBe("Сборка готова · 5 записей. Видна только вам")
  })

  it("filtered: does not count a card that the filter hides", async () => {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}><FeedGroupsView scope={{ type: "public" }} /></QueryClientProvider>)
    await screen.findByTestId("topic")
    h.holder = "hypothesis:2"
    fireEvent.click(screen.getByTestId("topic"))
    await waitFor(() => expect(h.groups.mock.calls.some(c => c[0]?.topic === "alpha")).toBe(true))
    fireEvent.click(await screen.findByRole("button", { name: "Собрать вокруг записи" }))
    expect((await message()).message).toBe("Сборка сохранена. Видна только вам")
    expect(screen.queryByText("Сборка скрыта фильтром")).not.toBeNull()
  })

  it("reloads: assigning reloads the feed no more than a plain refresh does", async () => {
    const settle = () => act(async () => { await new Promise(r => setTimeout(r, 150)) })
    await assign()
    const m = await message()
    await settle()
    const assigned = h.groups.mock.calls.length - loaded
    const before = h.groups.mock.calls.length
    await act(async () => { await m.undo!.run() })
    await settle()
    const plain = h.groups.mock.calls.length - before
    expect(plain).toBeGreaterThan(0)
    expect(assigned).toBe(plain)
  })

  it("stays silent when the request fails", async () => {
    h.post.mockRejectedValue(new Error("boom"))
    await assign()
    await screen.findByRole("alert")
    expect(h.toast).not.toHaveBeenCalled()
  })
})
