import { useLayoutEffect } from "react"
import { cleanup, renderHook } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { useFeedPresence } from "@/lib/use-feed-presence"
import type { FeedGroup } from "@/lib/feed-groups"

type Props = Parameters<typeof useFeedPresence>[0]
type Commit = { keys: string[]; titles: unknown[]; exiting: string[] }

const mk = (id: number, title = `T${id}`): FeedGroup => ({
  key: `hypothesis:${id}`,
  core: { id, entity_id: id, type: "hypothesis", title, preview: "", author_username: "other", author_display: "other",
          created_at: "2026-11-01T00:00:00Z" },
  members: [], internal: [], outside: [], activity: "2026-11-01T00:00:00Z", size: 1, topics: [],
})
const props = (groups: FeedGroup[], over: Partial<Props> = {}): Props =>
  ({ groups, contextKey: "a", reduced: false, list: false, ...over })

// useLayoutEffect видит ровно то, что зафиксировано в каждом рендере, до обычных эффектов.
function setup(initial: Props) {
  const commits: Commit[] = []
  const hook = renderHook((p: Props) => {
    const result = useFeedPresence(p)
    useLayoutEffect(() => {
      commits.push({
        keys: result.displayGroups.map(g => g.key),
        titles: result.displayGroups.map(g => g.core.title),
        exiting: [...result.exiting],
      })
    })
    return result
  }, { initialProps: initial })
  return (next: Props) => {
    commits.length = 0
    hook.rerender(next)
    expect(commits.length).toBeGreaterThan(0)
    return commits
  }
}

beforeEach(() => { vi.useFakeTimers() })
afterEach(() => { cleanup(); vi.useRealTimers() })

describe("acceptance: every committed render", () => {
  it("shows fresh data", () => {
    const change = setup(props([mk(1, "old")]))
    for (const c of change(props([mk(1, "new")]))) expect(c.titles).toEqual(["new"])
  })

  it("keeps a leaving card in place and already marked", () => {
    const change = setup(props([mk(1), mk(2), mk(3)]))
    for (const c of change(props([mk(1), mk(3)]))) {
      expect(c.keys).toEqual(["hypothesis:1", "hypothesis:2", "hypothesis:3"])
      expect(c.exiting).toEqual(["hypothesis:2"])
    }
  })

  it("never shows the old collection after a context change", () => {
    const change = setup(props([mk(1)]))
    for (const c of change(props([mk(2)], { contextKey: "b" }))) {
      expect(c.keys).toEqual(["hypothesis:2"])
      expect(c.exiting).toEqual([])
    }
  })

  it("shows the server response directly in list mode", () => {
    const change = setup(props([mk(1)], { list: true }))
    for (const c of change(props([mk(2)], { list: true }))) expect(c.keys).toEqual(["hypothesis:2"])
  })
})
