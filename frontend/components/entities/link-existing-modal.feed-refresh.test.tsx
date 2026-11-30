import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { LinkExistingModal } from "@/components/entities/link-existing-modal"

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), announce: vi.fn() }))
vi.mock("@/lib/api", async () => ({ ...(await vi.importActual<typeof import("@/lib/api")>("@/lib/api")), api: { get: h.get, post: h.post } }))
vi.mock("@/lib/link-undo", () => ({ announceLinkChange: h.announce }))
vi.mock("@/lib/i18n/useT", () => ({ useT: () => (key: string) => key }))
vi.mock("@/lib/i18n/useTypeRu", () => ({ useTypeRu: () => ({ observation: "O" }) }))
vi.mock("@/lib/i18n/useContentT", () => ({ useContentT: () => ({ ct: (_a: string, _b: number, _c: string, f: string) => f, ensure: () => {} }) }))

beforeEach(() => {
  h.get.mockReset().mockResolvedValue({ data: [{ id: 9, type: "observation", title: "Target", is_own: true }] })
  h.post.mockReset().mockResolvedValue({ data: {} })
  h.announce.mockReset()
})
afterEach(cleanup)

async function link() {
  const qc = new QueryClient({ defaultOptions: { mutations: { retry: false } } })
  qc.setQueryData(["feed", "x"], 1)
  render(
    <QueryClientProvider client={qc}>
      <LinkExistingModal entityType="observation" entityId={1} onlyType="observation" linkTypes={[]}
        defaultLinkType="related" onClose={() => {}} />
    </QueryClientProvider>,
  )
  fireEvent.change(screen.getByPlaceholderText("relations.searchPlaceholder"), { target: { value: "T" } })
  fireEvent.click(await screen.findByText("Target"))
  await act(async () => { await new Promise(r => setTimeout(r, 20)) })
  return qc
}
const stale = (qc: QueryClient) => qc.getQueryState(["feed", "x"])?.isInvalidated

describe("linking refreshes the feed", () => {
  it("after a successful link", async () => {
    const qc = await link()
    await waitFor(() => expect(stale(qc)).toBe(true))
  })

  it("after undoing the link", async () => {
    const qc = await link()
    qc.setQueryData(["feed", "x"], 2)
    expect(stale(qc)).toBe(false)
    await act(async () => { h.announce.mock.calls[0][0].onUndone() })
    expect(stale(qc)).toBe(true)
  })

  it("not after a failed link", async () => {
    h.post.mockRejectedValue(new Error("boom"))
    const qc = await link()
    expect(h.post).toHaveBeenCalled()
    expect(stale(qc)).toBe(false)
  })
})
