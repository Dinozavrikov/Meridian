import { EXIT_REMOVE_MS } from "@/lib/feed-motion"
import { describe, it, expect, vi, afterEach, beforeEach } from "vitest"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, render, screen, cleanup } from "@testing-library/react"
import { FeedGroupsView } from "@/components/feed/feed-groups-view"
import type { FeedGroup, FeedGroupsPage } from "@/lib/feed-groups"

const feed = vi.hoisted(() => ({ groupsPublic: vi.fn(), groupsLab: vi.fn() }))
vi.mock("@/lib/api", async () => ({ ...(await vi.importActual<typeof import("@/lib/api")>("@/lib/api")), feedApi: feed }))
vi.mock("@/lib/i18n/useT", () => ({ useT: () => (key: string) => key }))
vi.mock("@/lib/i18n/useTypeRu", () => ({ useTypeRu: () => ({ hypothesis: "H", observation: "O" }) }))
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: unknown) => unknown) => sel({ user: { username: "me" } }) }))
vi.mock("@/lib/use-infinite-scroll-sentinel", () => ({ useInfiniteScrollSentinel: () => ({ current: null }) }))
vi.mock("@/components/feed/feed-group-card", () => ({
  FeedGroupCard: ({ group, isExiting }: { group: FeedGroup; isExiting?: boolean }) => (
    <article data-testid="group" data-key={group.key} data-exiting={String(!!isExiting)}
      data-pinned={String(!!(group.core as { is_personal_core?: boolean }).is_personal_core)}>{group.core.title}</article>
  ),
}))

const mk = (id: number, title = `T${id}`, pinned = false): FeedGroup => ({
  key: `hypothesis:${id}`,
  core: { id, entity_id: id, type: "hypothesis", title, preview: "", author_username: "other", author_display: "other",
          created_at: "2026-11-01T00:00:00Z", is_personal_core: pinned },
  members: [], internal: [], outside: [], activity: "2026-11-01T00:00:00Z", size: 1, topics: [],
})
const pageOf = (groups: FeedGroup[]): FeedGroupsPage => ({
  groups, page: 1, page_size: 20, total: groups.length, total_pages: 1, type_counts: { hypothesis: groups.length }, topics: [],
})
let current: FeedGroupsPage
const tick = async (ms: number) => { await act(async () => { await vi.advanceTimersByTimeAsync(ms) }) }
const cards = () => screen.getAllByTestId("group")
const keys = () => cards().map(c => c.dataset.key)

async function mount(groups: FeedGroup[]) {
  current = pageOf(groups)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={qc}><FeedGroupsView scope={{ type: "public" }} /></QueryClientProvider>)
  await tick(100)
  return async (next: FeedGroup[]) => {
    current = pageOf(next)
    await act(async () => { void qc.invalidateQueries({ queryKey: ["feed"] }) })
    await tick(100)
  }
}

beforeEach(() => {
  localStorage.clear()
  feed.groupsPublic.mockReset().mockImplementation(async () => current)
  vi.spyOn(window, "scrollTo").mockImplementation(() => {})
  vi.useFakeTimers()
})
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks() })

describe("acceptance: feed presence", () => {
  it("new data with the same keys reaches the screen", async () => {
    const answer = await mount([mk(1, "old title")])
    await answer([mk(1, "new title")])
    expect(screen.queryByText("new title")).not.toBeNull()
  })

  it("a changed flag with the same keys reaches the card", async () => {
    const answer = await mount([mk(1)])
    await answer([mk(1, "T1", true)])
    expect(cards()[0].dataset.pinned).toBe("true")
  })

  it("a leaving middle card keeps its place, then disappears", async () => {
    const answer = await mount([mk(1), mk(2), mk(3)])
    await answer([mk(1), mk(3)])
    expect(keys()).toEqual(["hypothesis:1", "hypothesis:2", "hypothesis:3"])
    expect(cards()[1].dataset.exiting).toBe("true")
    await tick(EXIT_REMOVE_MS + 200)
    expect(keys()).toEqual(["hypothesis:1", "hypothesis:3"])
  })

  it("a leaving first card stays first", async () => {
    const answer = await mount([mk(1), mk(2), mk(3)])
    await answer([mk(2), mk(3)])
    expect(keys()).toEqual(["hypothesis:1", "hypothesis:2", "hypothesis:3"])
    expect(cards()[0].dataset.exiting).toBe("true")
  })
})
