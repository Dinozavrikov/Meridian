import { EXIT_REMOVE_MS } from "@/lib/feed-motion"
import { act, cleanup, renderHook } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { useFeedPresence } from "@/lib/use-feed-presence"
import type { FeedGroup } from "@/lib/feed-groups"

const mk = (id: number, title = `T${id}`): FeedGroup => ({
  key: `hypothesis:${id}`,
  core: { id, entity_id: id, type: "hypothesis", title, preview: "", author_username: "other", author_display: "other",
          created_at: "2026-11-01T00:00:00Z" },
  members: [], internal: [], outside: [], activity: "2026-11-01T00:00:00Z", size: 1, topics: [],
})

function setup(groups: FeedGroup[]) {
  const hook = renderHook((g: FeedGroup[]) => useFeedPresence({ groups: g, contextKey: "a", reduced: false, list: false }),
    { initialProps: groups })
  return {
    send: (g: FeedGroup[]) => hook.rerender(g),
    wait: (ms: number) => act(() => { vi.advanceTimersByTime(ms) }),
    keys: () => hook.result.current.displayGroups.map(g => g.key),
    titles: () => hook.result.current.displayGroups.map(g => g.core.title),
  }
}

beforeEach(() => { vi.useFakeTimers() })
afterEach(() => { cleanup(); vi.useRealTimers() })

describe("feed presence: timers and leaving data", () => {
  it("a leaving card shows its latest data", () => {
    const f = setup([mk(1, "old"), mk(2)])
    f.send([mk(1, "new"), mk(2)])
    f.send([mk(2)])
    expect(f.titles()).toEqual(["new", "T2"])
  })

  it("unrelated rerenders do not restart the countdown", () => {
    const f = setup([mk(1), mk(2)])
    f.send([mk(2)])
    f.wait(EXIT_REMOVE_MS * 0.6)
    f.send([mk(2)])
    f.wait(EXIT_REMOVE_MS * 0.5)
    expect(f.keys()).toEqual(["hypothesis:2"])
  })

  it("a second leaving card does not delay the first", () => {
    const f = setup([mk(1), mk(2), mk(3)])
    f.send([mk(2), mk(3)])
    f.wait(EXIT_REMOVE_MS * 0.6)
    f.send([mk(3)])
    f.wait(EXIT_REMOVE_MS * 0.5)
    expect(f.keys()).toEqual(["hypothesis:2", "hypothesis:3"])
    f.wait(EXIT_REMOVE_MS * 0.6)
    expect(f.keys()).toEqual(["hypothesis:3"])
  })
})
