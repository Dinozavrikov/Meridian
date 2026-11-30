import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { PersonalCoreButton } from "@/components/feed/PersonalCoreButton"
import { CoreRevealContext } from "@/lib/feed-reveal"

const http = vi.hoisted(() => ({ post: vi.fn(), delete: vi.fn() }))
vi.mock("@/lib/api", async () => ({ ...(await vi.importActual<typeof import("@/lib/api")>("@/lib/api")), api: http }))
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: unknown) => unknown) => sel({ user: { username: "me" } }) }))
vi.mock("@/lib/i18n/useT", () => ({ useT: () => (key: string) => key }))

const reveal = { begin: vi.fn(), done: vi.fn(), cancel: vi.fn() }
beforeEach(() => {
  vi.clearAllMocks()
  http.post.mockResolvedValue({ data: {} })
  http.delete.mockResolvedValue({ data: {} })
})
afterEach(cleanup)

function click(assigned: boolean) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}>
      <CoreRevealContext.Provider value={reveal}>
        <PersonalCoreButton entityType="observation" entityId={7} isPersonalCore={assigned} hasLinks />
      </CoreRevealContext.Provider>
    </QueryClientProvider>,
  )
  fireEvent.click(screen.getByRole("button"))
}

describe("the button reports assignments to the feed", () => {
  it("announces a successful assignment", async () => {
    click(false)
    await waitFor(() => expect(reveal.done).toHaveBeenCalledWith("observation:7", expect.any(Function)))
    expect(reveal.begin).toHaveBeenCalledWith("observation:7")
  })
  it("withdraws a failed one", async () => {
    http.post.mockRejectedValue(new Error("boom"))
    click(false)
    await waitFor(() => expect(reveal.cancel).toHaveBeenCalledWith("observation:7"))
    expect(reveal.done).not.toHaveBeenCalled()
  })
  it("does not animate a removal", async () => {
    click(true)
    await waitFor(() => expect(http.delete).toHaveBeenCalled())
    await new Promise(r => setTimeout(r, 20))
    expect(reveal.begin).not.toHaveBeenCalled()
    expect(reveal.done).not.toHaveBeenCalled()
  })
})
