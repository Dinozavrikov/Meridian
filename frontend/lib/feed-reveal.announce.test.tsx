// Каждое назначение получает ровно одно сообщение: с размером найденной карточки или без него.
import { act, cleanup, renderHook } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { useCoreReveal } from "@/lib/feed-reveal"

vi.mock("@/lib/feed-motion", async () => ({
  ...(await vi.importActual<typeof import("@/lib/feed-motion")>("@/lib/feed-motion")), revealCard: vi.fn(async () => {}),
}))
afterEach(cleanup)

type Props = Parameters<typeof useCoreReveal>[0]
function setup(over: Partial<Props> = {}) {
  const root = document.createElement("section")
  const base: Props = {
    rootRef: { current: root }, keys: [], loading: false, list: false, filtered: false, reduced: true,
    hasNextPage: true, fetchingNextPage: false, pageError: false, fetchNextPage: vi.fn(), sizeOf: () => undefined, ...over,
  }
  const view = renderHook((p: Props) => useCoreReveal(p), { initialProps: base })
  const api = () => view.result.current.api
  const addCard = (key: string) => {
    const el = document.createElement("article"); el.dataset.groupKey = key; root.append(el)
  }
  return { view, base, api, addCard }
}
async function assign(api: ReturnType<typeof setup>["api"], key: string, say: (n: number | null) => void) {
  await act(async () => { api().begin(key) })
  await act(async () => { api().done(key, say) })
}

describe("assembly announcement", () => {
  it("is immediate in list mode", async () => {
    const s = setup({ list: true }); const say = vi.fn()
    await assign(s.api, "a:1", say)
    expect(say.mock.calls).toEqual([[null]])
  })

  it("is given to a search replaced by a newer assignment", async () => {
    const s = setup(); const first = vi.fn(), second = vi.fn()
    await assign(s.api, "a:1", first)
    expect(first).not.toHaveBeenCalled()
    await act(async () => { s.api().begin("b:2") })
    expect(first.mock.calls).toEqual([[null]])
    await act(async () => { s.api().done("b:2", second) })
    expect(second).not.toHaveBeenCalled()
    expect(first).toHaveBeenCalledTimes(1)
  })

  it("is given when a newer assignment starts before the older response", async () => {
    const s = setup(); const first = vi.fn()
    await act(async () => { s.api().begin("a:1"); s.api().begin("b:2") })
    await act(async () => { s.api().done("a:1", first) })
    expect(first.mock.calls).toEqual([[null]])
  })

  it("is given once when the feed is left during the search", async () => {
    const s = setup(); const say = vi.fn()
    await assign(s.api, "a:1", say)
    s.view.unmount()
    expect(say.mock.calls).toEqual([[null]])
  })

  it("is given when the response arrives after leaving the feed", async () => {
    const s = setup(); const say = vi.fn()
    await act(async () => { s.api().begin("a:1") })
    const api = s.api()
    s.view.unmount()
    api.done("a:1", say)
    expect(say.mock.calls).toEqual([[null]])
  })

  it("is dropped when the assignment is cancelled", async () => {
    const s = setup(); const say = vi.fn(), late = vi.fn()
    await assign(s.api, "a:1", say)
    await act(async () => { s.api().cancel("a:1") })
    await act(async () => { s.api().done("a:1", late) })
    s.view.unmount()
    expect(say).not.toHaveBeenCalled()
    expect(late).not.toHaveBeenCalled()
  })

  it("carries the size of the found card, once", async () => {
    const s = setup({ keys: ["a:1"], sizeOf: () => 7 }); const say = vi.fn()
    s.addCard("a:1")
    await assign(s.api, "a:1", say)
    await act(async () => { s.view.rerender({ ...s.base }) })
    s.view.unmount()
    expect(say.mock.calls).toEqual([[7]])
  })

  it("is not repeated when the card appears after a page error", async () => {
    const s = setup({ pageError: true, sizeOf: () => 7 }); const say = vi.fn()
    await assign(s.api, "a:1", say)
    expect(say.mock.calls).toEqual([[null]])
    s.addCard("a:1")
    await act(async () => { s.view.rerender({ ...s.base, pageError: false, keys: ["a:1"] }) })
    expect(say).toHaveBeenCalledTimes(1)
  })
})
