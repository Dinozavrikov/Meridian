import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { useContext } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { FeedGroupsView } from "@/components/feed/feed-groups-view"
import { CoreRevealContext } from "@/lib/feed-reveal"
import type { FeedGroup, FeedGroupsPage } from "@/lib/feed-groups"

const h = vi.hoisted(() => ({ target: "", pages: [] as number[][], reveal: vi.fn(), groups: vi.fn() }))
vi.mock("@/lib/feed-motion", async () => ({ ...(await vi.importActual<typeof import("@/lib/feed-motion")>("@/lib/feed-motion")), revealCard: h.reveal }))
vi.mock("@/lib/api", async () => ({ ...(await vi.importActual<typeof import("@/lib/api")>("@/lib/api")), feedApi: { groupsPublic: h.groups } }))
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  return { useT: () => (key: string) => (STRINGS as Record<string, string>)[key] ?? key }
})
vi.mock("@/lib/i18n/useTypeRu", () => ({ useTypeRu: () => ({ hypothesis: "H" }) }))
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: unknown) => unknown) => sel({ user: { username: "me" } }) }))
vi.mock("@/lib/use-infinite-scroll-sentinel", () => ({ useInfiniteScrollSentinel: () => ({ current: null }) }))
vi.mock("@/components/feed/feed-group-card", () => ({
  FeedGroupCard: function Card({ group, onTopic }: { group: FeedGroup; onTopic?: (t: string) => void }) {
    const reveal = useContext(CoreRevealContext)
    return (
      <article data-group-key={group.key}>
        <button data-testid="assign" onClick={() => { reveal?.begin(h.target); reveal?.done(h.target) }} />
        <button data-testid="refuse" onClick={() => { reveal?.begin(h.target); reveal?.cancel(h.target) }} />
        <button data-testid="topic" onClick={() => onTopic?.("alpha")} />
      </article>
    )
  },
}))

const mk = (id: number): FeedGroup => ({
  key: `hypothesis:${id}`,
  core: { id, entity_id: id, type: "hypothesis", title: `T${id}`, preview: "", author_username: "o", author_display: "o", created_at: "2026-11-01T00:00:00Z" },
  members: [], internal: [], outside: [], activity: "2026-11-01T00:00:00Z", size: 1, topics: [],
})
const page = (ids: number[], n: number, total: number): FeedGroupsPage =>
  ({ groups: ids.map(mk), page: n, page_size: 20, total: 2, total_pages: total, type_counts: {}, topics: [] })

beforeEach(() => {
  localStorage.clear()
  h.reveal.mockReset().mockResolvedValue(undefined)
  h.groups.mockReset().mockImplementation(async (p: { page: number; topic?: string }) =>
    p.topic ? page([1], 1, 1) : page(h.pages[p.page - 1], p.page, h.pages.length))
})
afterEach(cleanup)

async function mount(pages: number[][], target: number) {
  h.pages = pages
  h.target = `hypothesis:${target}`
  render(<QueryClientProvider client={new QueryClient()}><FeedGroupsView scope={{ type: "public" }} /></QueryClientProvider>)
  await screen.findAllByTestId("assign")
}
const press = (id: string) => fireEvent.click(screen.getAllByTestId(id)[0])
const shown = () => h.reveal.mock.calls.map(c => [(c[0] as HTMLElement).dataset.groupKey, c[1].had])

describe("revealing an assigned core", () => {
  it("plays on every assignment and never on its own", async () => {
    await mount([[1, 2]], 2)
    expect(h.reveal).not.toHaveBeenCalled()
    press("assign")
    await waitFor(() => expect(shown()).toEqual([["hypothesis:2", true]]))
    press("assign")
    await waitFor(() => expect(h.reveal).toHaveBeenCalledTimes(2))
  })

  it("loads further pages until the card is found", async () => {
    await mount([[1], [2]], 2)
    press("assign")
    await waitFor(() => expect(shown()).toEqual([["hypothesis:2", false]]))
  })

  it("tells about a filter and shows the card after resetting it", async () => {
    await mount([[1, 2]], 2)
    press("topic")
    await waitFor(() => expect(screen.getAllByTestId("assign")).toHaveLength(1))
    press("assign")
    await screen.findByText("Сборка скрыта фильтром")
    expect(h.reveal).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole("button", { name: "Показать карточку" }))
    await waitFor(() => expect(h.reveal).toHaveBeenCalledTimes(1))
  })

  it("says so when there is no such card, and stays silent after a refusal", async () => {
    await mount([[1]], 99)
    press("refuse")
    expect(screen.queryByRole("status")).toBeNull()
    press("assign")
    await screen.findByText("Сборка пока не появилась в ленте")
    expect(h.reveal).not.toHaveBeenCalled()
  })
})
