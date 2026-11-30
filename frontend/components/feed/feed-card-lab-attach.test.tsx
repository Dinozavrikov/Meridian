// Лента лаборатории и страница записи лаборатории передают лабораторию в меню добавления, только если зритель
// в ней состоит. Общая лента лабораторию не передает.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, render, screen } from "@testing-library/react"
import type { ReactElement } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { FeedGroupCard } from "@/components/feed/feed-group-card"
import { FeedGroupsView } from "@/components/feed/feed-groups-view"
import type { FeedGroup } from "@/lib/feed-groups"
import type { FeedScope } from "@/lib/feed-scope"

const h = vi.hoisted(() => ({ labs: [] as { id: number }[], loading: false, groups: [] as unknown[] }))
vi.mock("@/lib/use-my-labs", () => ({ useMyLabs: () => ({ data: h.loading ? [] : h.labs, isLoading: h.loading }) }))
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: unknown) => unknown) => sel({ user: { username: "me" }, locale: "ru" }) }))
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  return { useT: () => (key: string) => (STRINGS as Record<string, string>)[key] ?? key }
})
vi.mock("@/lib/i18n/useTypeRu", () => ({ useTypeRu: () => ({ observation: "O" }) }))
vi.mock("@/lib/i18n/useContentT", () => ({ useContentT: () => ({ ct: (_a: string, _b: number, _c: string, f: string) => f, ensure: () => {} }) }))
vi.mock("@/lib/i18n/useDynamicT", () => ({ useDynamicTranslate: () => (s: string) => s, useDynamicT: () => (s: string) => s }))
vi.mock("@/components/entities/entity-quick-add-menu", () => ({
  EntityQuickAddMenu: (p: { labId?: number | null }) => <div data-testid="menu" data-lab={p.labId ?? "none"} />,
}))
vi.mock("@/components/feed/maturation-stepper", () => ({ MaturationStepper: () => null }))
vi.mock("@/components/feed/verify-track", () => ({ VerifyTrack: () => null }))
vi.mock("@/components/feed/feed-group-filters", () => ({ FeedGroupFilters: () => null }))
vi.mock("@/lib/use-infinite-scroll-sentinel", () => ({ useInfiniteScrollSentinel: () => ({ current: null }) }))
vi.mock("@/lib/use-feed-groups", () => ({
  useFeedGroups: () => ({
    groups: h.groups, isLoading: false, isSuccess: true, isError: false, hasNew: false, hasNextPage: false,
    isFetchingNextPage: false, isFetchNextPageError: false, fetchNextPage: () => {}, refresh: () => {}, refetch: () => {},
    typeCounts: {}, topics: [], allTotal: 1, total: 1, assemblies: { mine: 0, waiting: 0, outside: 0 },
  }),
}))

const group = (visibility: string, labId: number | null): FeedGroup => ({
  key: "observation:1",
  core: { id: 1, entity_id: 1, type: "observation", title: "T", preview: "", author_username: "other", author_display: "other",
          created_at: "2026-11-01T00:00:00Z", visibility, lab_id: labId, is_personal_core: false, has_links: false },
  members: [], internal: [], outside: [], activity: "2026-11-01T00:00:00Z", size: 1, topics: [],
})
const wrap = (node: ReactElement) => {
  const qc = new QueryClient()
  const tree = (n: ReactElement) => <QueryClientProvider client={qc}>{n}</QueryClientProvider>
  const view = render(tree(node))
  return (n: ReactElement) => view.rerender(tree(n))
}
const lab = () => screen.getByTestId("menu").dataset.lab
const feed = (scope: FeedScope, g: FeedGroup) => { h.groups = [g]; wrap(<FeedGroupsView scope={scope} />) }
const labScope: FeedScope = { type: "lab", labId: 5, labName: "L" }

beforeEach(() => { h.labs = [{ id: 5 }]; h.loading = false })
afterEach(cleanup)

describe("lab of a record created from a feed card", () => {
  it("attaches to the lab in the lab feed for a member", () => {
    feed(labScope, group("lab", 5))
    expect(lab()).toBe("5")
  })
  it("attaches nothing in the lab feed for an outsider", () => {
    h.labs = [{ id: 8 }]
    feed(labScope, group("public", 5))
    expect(lab()).toBe("none")
  })
  it("attaches nothing in the public feed, even for a member", () => {
    feed({ type: "public" }, group("public", 5))
    expect(lab()).toBe("none")
  })
  it("attaches to the lab on the discussion page of a lab record", () => {
    wrap(<FeedGroupCard group={group("lab", 5)} full context="page" />)
    expect(lab()).toBe("5")
  })
  it("attaches nothing for a private record or a record outside labs", () => {
    wrap(<FeedGroupCard group={group("private", 5)} full context="page" />)
    expect(lab()).toBe("none")
    cleanup()
    wrap(<FeedGroupCard group={group("public", null)} full context="page" />)
    expect(lab()).toBe("none")
  })
  it("waits for membership before offering the menu", () => {
    h.loading = true
    const node = () => <FeedGroupCard group={group("lab", 5)} full context="page" />
    const update = wrap(node())
    expect(screen.queryByTestId("menu")).toBeNull()
    h.loading = false
    update(node())
    expect(lab()).toBe("5")
  })
})
