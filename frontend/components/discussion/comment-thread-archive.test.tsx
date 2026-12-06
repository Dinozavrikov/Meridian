import { describe, it, expect, vi, afterEach, beforeEach } from "vitest"
import { render, screen, cleanup, fireEvent, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { STRINGS } from "@/lib/i18n/strings"
import { CommentThread } from "@/components/discussion/comment-thread"
import { DiscussionContext } from "@/components/discussion/discussion-context"

const h = vi.hoisted(() => ({ del: vi.fn(), confirm: vi.fn() }))
vi.mock("next/link", async () => {
  const React = await import("react")
  return { default: ({ href, children, ...rest }: any) => React.createElement("a", { href, ...rest }, children) }
})
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  return {
    useT: () => (key: string, vars?: Record<string, string | number>) =>
      Object.entries(vars ?? {}).reduce((a, [k, v]) => a.replaceAll(`{${k}}`, String(v)), (STRINGS as Record<string, string>)[key] ?? key),
  }
})
vi.mock("@/lib/api", () => ({ api: { delete: h.del } }))
vi.mock("@/lib/confirm", () => ({ askConfirm: h.confirm }))
vi.mock("@/lib/i18n/useContentT", () => ({ useTranslatedField: (_a: string, _b: number, _c: string, content: string) => content }))
vi.mock("@/components/ui/avatar", () => ({ Avatar: () => null, avatarHue: () => 200 }))
vi.mock("@/components/discussion/rich-content", async () => {
  const React = await import("react")
  return { RichContent: (p: any) => React.createElement("span", null, p.text) }
})
vi.mock("@/components/discussion/comment-repost-modal", () => ({ CommentRepostModal: () => null }))
afterEach(cleanup)

const base = (id: number, overrides: any = {}) => ({
  id, entity_type: "hypothesis", entity_id: 7, author_id: 1, author_username: `u${id}`, author_display: `U${id}`,
  author_avatar_url: null, content: `text-${id}`, stance: "confirm", created_at: "2026-11-06T10:00:00Z", replies: [], ...overrides,
})

function renderThread(comment: any) {
  const qc = new QueryClient()
  const spy = vi.spyOn(qc, "invalidateQueries")
  render(
    <QueryClientProvider client={qc}>
      <DiscussionContext.Provider value={{ inLab: false }}>
        <CommentThread comment={comment} onReply={() => {}} currentUserId={1} />
      </DiscussionContext.Provider>
    </QueryClientProvider>,
  )
  return spy
}
beforeEach(() => {
  h.del.mockReset().mockResolvedValue({ data: {} })
  h.confirm.mockReset().mockResolvedValue(true)
})

describe("архивные и убранные комментарии", () => {
  it("архивная копия: пометка, текст виден, владельцу — убрать копию, нет репоста и редактирования", async () => {
    const spy = renderThread(base(10, { is_archived: true, author_id: 1 }))
    await waitFor(() => expect(screen.getByText(STRINGS["commentsPanel.archiveCopyLabel"])).toBeTruthy())
    expect(screen.getByText("text-10")).toBeTruthy()
    expect(screen.queryByText(STRINGS["discussion.repost"])).toBeNull()
    expect(screen.queryByText(STRINGS["commentsPanel.deleteAction"])).toBeNull()
    expect(screen.getByText(STRINGS["commentsPanel.removeArchiveCopy"])).toBeTruthy()
  })

  it("архивная копия чужого: не видна репост/редактирование/удаление", () => {
    renderThread(base(10, { is_archived: true, author_id: 2 }))
    expect(screen.queryByText(STRINGS["commentsPanel.removeArchiveCopy"])).toBeNull()
    expect(screen.queryByText(STRINGS["discussion.repost"])).toBeNull()
  })

  it("убранная копия: заглушка без автора и текста, ответы остаются", () => {
    renderThread(base(10, { is_removed: true, replies: [base(11, { author_id: 2 })] }))
    expect(screen.getByText(STRINGS["commentsPanel.commentRemoved"])).toBeTruthy()
    expect(screen.queryByText("U10")).toBeNull()
    expect(screen.queryByText("text-10")).toBeNull()
    expect(screen.getByText("text-11")).toBeTruthy()
  })

  it("убрать архивную копию: DELETE комментария и инвалидация комментариев", async () => {
    const spy = renderThread(base(10, { is_archived: true, author_id: 1 }))
    fireEvent.click(screen.getByText(STRINGS["commentsPanel.removeArchiveCopy"]))
    await waitFor(() => expect(h.confirm).toHaveBeenCalled())
    expect(h.confirm.mock.calls[0][0].title).toBe(STRINGS["discussion.deleteConfirm"])
    await waitFor(() => expect(h.del).toHaveBeenCalledWith("/api/v1/comments/10"))
    expect(spy).toHaveBeenCalledWith({ queryKey: ["comments", "hypothesis", 7] })
  })
})
