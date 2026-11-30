import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, cleanup, render, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { DiscussionClient } from "@/app/(app)/feed/discussion/[type]/[id]/discussion-client"
import type { FeedGroup } from "@/lib/feed-groups"

const h = vi.hoisted(() => ({ groupEntity: vi.fn(), get: vi.fn(), ready: [] as boolean[] }))
vi.mock("@/lib/api", async () => ({
  ...(await vi.importActual<typeof import("@/lib/api")>("@/lib/api")),
  feedApi: { groupEntity: h.groupEntity }, api: { get: h.get },
}))
vi.mock("@/lib/i18n/useT", () => ({ useT: () => (key: string) => key }))
vi.mock("@/components/layout/header", () => ({ Header: () => null }))
vi.mock("@/components/layout/page-shell", () => ({
  PageShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  PageContent: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}))
vi.mock("@/components/feed/feed-styles", () => ({ FeedStyles: () => null }))
vi.mock("@/components/discussion/discussion-panel", () => ({ DiscussionPanel: () => null }))
vi.mock("@/components/feed/feed-group-card", () => ({
  FeedGroupCard: ({ viewerReady }: { viewerReady?: boolean }) => { h.ready.push(viewerReady !== false); return null },
}))

const KEY = ["feed", "group-entity", "hypothesis", 7]
const group: FeedGroup = {
  key: "hypothesis:7",
  core: { id: 7, entity_id: 7, type: "hypothesis", title: "T", preview: "", author_username: "a", author_display: "a",
          created_at: "2026-11-01T00:00:00Z" },
  members: [], internal: [], outside: [], activity: "2026-11-01T00:00:00Z", size: 1, topics: [],
}
function deferred() {
  let resolve!: (g: FeedGroup) => void
  let reject!: (e: Error) => void
  const promise = new Promise<FeedGroup>((a, b) => { resolve = a; reject = b })
  return { promise, resolve, reject }
}
function mount() {
  const qc = new QueryClient()
  render(<QueryClientProvider client={qc}><DiscussionClient type="hypothesis" id="7" initialGroup={group} /></QueryClientProvider>)
  return qc
}
const last = () => h.ready[h.ready.length - 1]
const settle = () => act(async () => { await new Promise(r => setTimeout(r, 20)) })

async function loaded() {
  const first = deferred()
  h.groupEntity.mockReturnValueOnce(first.promise)
  const qc = mount()
  await act(async () => { first.resolve({ ...group }) })
  await waitFor(() => expect(last()).toBe(true))
  return qc
}
async function refresh(qc: QueryClient) {
  const next = deferred()
  h.groupEntity.mockReturnValueOnce(next.promise)
  const from = h.ready.length
  await act(async () => { void qc.invalidateQueries({ queryKey: ["feed"] }) })
  await settle()
  return { ...next, since: () => h.ready.slice(from) }
}

beforeEach(() => { h.ready.length = 0; h.groupEntity.mockReset(); h.get.mockReset().mockResolvedValue({ data: {} }) })
afterEach(cleanup)

describe("discussion page: when actions are trustworthy", () => {
  it("hides actions until the first viewer response", async () => {
    h.groupEntity.mockReturnValueOnce(deferred().promise)
    mount()
    await settle()
    expect(h.ready.length).toBeGreaterThan(0)
    expect(h.ready).not.toContain(true)
  })

  it("keeps actions hidden when the first request fails", async () => {
    h.groupEntity.mockRejectedValueOnce(new Error("boom"))
    mount()
    await settle()
    expect(h.ready).not.toContain(true)
  })

  it("keeps actions during a refresh", async () => {
    const qc = await loaded()
    const next = await refresh(qc)
    await act(async () => { next.resolve({ ...group, size: 2 }) })
    await settle()
    expect(qc.getQueryData<FeedGroup>(KEY)?.size).toBe(2)
    expect(next.since().length).toBeGreaterThan(0)
    expect(next.since()).not.toContain(false)
  })

  it("keeps actions after a failed refresh", async () => {
    const qc = await loaded()
    const next = await refresh(qc)
    await act(async () => { next.reject(new Error("boom")) })
    await settle()
    expect(qc.getQueryState(KEY)?.error).toBeInstanceOf(Error)
    expect(next.since()).not.toContain(false)
    expect(last()).toBe(true)
  })
})
