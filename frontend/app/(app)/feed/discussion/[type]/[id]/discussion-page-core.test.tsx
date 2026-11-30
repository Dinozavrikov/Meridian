import React from "react"
import { describe, it, expect, vi, afterEach, beforeEach } from "vitest"
import { render, screen, cleanup, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { STRINGS } from "@/lib/i18n/strings"
import { DiscussionClient } from "@/app/(app)/feed/discussion/[type]/[id]/discussion-client"
import type { FeedGroup } from "@/lib/feed-groups"

const h = vi.hoisted(() => ({
  store: { user: null as null | { id: number; username: string } },
  groupEntity: vi.fn(),
  api: { get: vi.fn() },
  comments: vi.fn(), post: vi.fn(), markSeen: vi.fn(),
  apis: {
    obsApi: { delete: vi.fn() }, hypApi: { delete: vi.fn() }, predApi: { delete: vi.fn() },
    wvApi: { delete: vi.fn() }, questionApi: { delete: vi.fn() }, taskApi: { delete: vi.fn() }, trashApi: { restore: vi.fn() },
  },
}))
const S = STRINGS as Record<string, string>

vi.mock("next/navigation", () => ({ useParams: () => ({ type: "hypothesis", id: "7" }) }))
vi.mock("next/link", async () => {
  const React = await import("react")
  return { default: ({ href, children, ...rest }: { href?: string; children?: React.ReactNode; [key: string]: unknown }) => React.createElement("a", { href, ...rest }, children) }
})
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  return {
    useT: () => (key: string, vars?: Record<string, string | number>) =>
      Object.entries(vars ?? {}).reduce((acc, [k, v]) => acc.replaceAll(`{${k}}`, String(v)), (STRINGS as Record<string, string>)[key] ?? key),
  }
})
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: { user: null | { id: number; username: string } }) => unknown) => sel(h.store) }))
vi.mock("@/lib/use-unread", () => ({ useMarkSeen: () => ({ mutate: h.markSeen }) }))
vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<Record<string, unknown>>("@/lib/api")
  return {
    ...actual,
    discussionApi: { comments: h.comments, post: h.post },
    feedApi: { groupEntity: h.groupEntity },
    api: h.api,
    ...h.apis,
  }
})
vi.mock("@/components/layout/header", () => ({ Header: () => null }))
vi.mock("@/components/layout/page-shell", async () => {
  const React = await import("react")
  const P = ({ children }: { children?: React.ReactNode }) => React.createElement("div", null, children)
  return { PageShell: P, PageContent: P }
})
vi.mock("@/components/feed/feed-styles", () => ({ FeedStyles: () => null }))
vi.mock("@/components/feed/repost-quote", () => ({ RepostQuote: () => null }))
vi.mock("@/components/feed/maturation-stepper", () => ({ MaturationStepper: () => null }))
vi.mock("@/components/feed/verify-track", () => ({ VerifyTrack: () => null }))
vi.mock("@/components/feed/repost-modal", async () => {
  const React = await import("react")
  return { RepostModal: (p: { sourceType?: string; sourceId?: number }) => React.createElement("div", { "data-testid": "repost-modal", "data-source": `${p.sourceType}:${p.sourceId}` }) }
})
vi.mock("@/components/ui/avatar", async () => {
  const React = await import("react")
  return { Avatar: (p: { size?: number }) => React.createElement("span", { "data-testid": "avatar", "data-size": String(p.size) }) }
})
vi.mock("@/components/entities/entity-quick-add-menu", () => ({ EntityQuickAddMenu: () => null }))
vi.mock("@/components/entities/link-modal", () => ({ LinkModal: () => null }))
vi.mock("@/components/discussion/courtroom", () => ({ Courtroom: () => null }))
vi.mock("@/components/discussion/sentiment-meter", () => ({ SentimentMeter: () => null }))
vi.mock("@/components/discussion/stance-composer", () => ({ StanceComposer: () => null }))
vi.mock("@/lib/i18n/useTypeRu", () => ({
  useTypeRu: () => ({ hypothesis: "Гипотеза", observation: "Наблюдение", prediction: "Прогноз", question: "Вопрос", task: "Задача", worldview: "Убеждение" }),
}))
vi.mock("@/lib/i18n/useContentT", () => ({
  useContentT: () => ({ ct: (_a: string, _b: number, _c: string, fallback: string) => fallback, ensure: vi.fn() }),
}))
vi.mock("@/lib/i18n/useDynamicT", () => ({ useDynamicTranslate: () => (s: string) => s }))
vi.mock("@/lib/confirm", () => ({ askConfirmText: vi.fn() }))
vi.mock("@/lib/toast", () => ({ toast: vi.fn() }))

const group: FeedGroup = {
  key: "hypothesis:7",
  core: {
    id: 7, type: "hypothesis", entity_id: 7, author_username: "own", author_display: "Автор", author_avatar_url: null,
    visibility: "public", created_at: "2026-11-06T10:00:00Z", title: "Заголовок записи", preview: "<p>текст записи</p>",
    comment_count: 0, note_count: 0, notes: [], status: null, has_links: true,
  },
  members: [
    {
      item: {
        id: 10, type: "observation", entity_id: 10, author_username: "other", author_display: "Другой", author_avatar_url: null,
        visibility: "public", created_at: "2026-11-06T10:00:00Z", title: "Наблюдение 10", preview: "<p>десять</p>",
        comment_count: 0, is_personal_core: true, has_links: true,
      },
      relation: "связано",
    },
    {
      item: {
        id: 11, type: "observation", entity_id: 11, author_username: "other", author_display: "Другая", author_avatar_url: null,
        visibility: "public", created_at: "2026-11-06T10:00:00Z", title: "Наблюдение 11", preview: "<p>одиннадцать</p>",
        comment_count: 0, is_personal_core: false, has_links: true,
      },
      relation: "связано",
    },
  ],
  internal: [], outside: [], activity: "2026-11-06T10:00:00Z", size: 3, topics: [],
}

function renderPage(initialGroup: FeedGroup | null = null) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><DiscussionClient type="hypothesis" id="7" initialGroup={initialGroup} /></QueryClientProvider>)
}

beforeEach(() => {
  h.store.user = null
  h.groupEntity.mockReset().mockResolvedValue(group)
  h.api.get.mockReset()
  h.markSeen.mockReset()
  h.comments.mockReset().mockResolvedValue([])
  for (const api of Object.values(h.apis)) for (const fn of Object.values(api)) (fn as ReturnType<typeof vi.fn>).mockReset()
})
afterEach(cleanup)

describe("страница обсуждения: личное ядро", () => {
  it("пока данные группы не загружены с правами зрителя — нет действий у ядра и участников, текст виден", async () => {
    h.store.user = { id: 1, username: "me" }
    let resolveGroup: (v: FeedGroup) => void = () => {}
    h.groupEntity.mockReturnValue(new Promise<FeedGroup>(r => { resolveGroup = r }))
    renderPage(group)
    // анонимные данные уже в HTML: текст виден, действий нет, пока не пришел ответ с правами зрителя
    expect(screen.getByText("текст записи")).not.toBeNull()
    expect(document.querySelectorAll("button.mf-core-full")).toHaveLength(0)
    expect(screen.queryAllByRole("button", { name: S["personalCore.assign"] })).toHaveLength(0)
    expect(screen.queryAllByRole("button", { name: S["personalCore.remove"] })).toHaveLength(0)
    expect(screen.queryAllByRole("button", { name: S["personalCore.link"] })).toHaveLength(0)

    resolveGroup(group)
    await waitFor(() => expect(screen.getAllByRole("button", { name: S["personalCore.remove"] })).toHaveLength(1))
    expect(screen.getAllByRole("button", { name: S["personalCore.assign"] })).toHaveLength(1)
    expect(screen.getAllByTestId("feed-member")).toHaveLength(2)
    expect(screen.getByText("текст записи")).not.toBeNull()
  })

  it("ошибка запроса группы: действий нет, текст остается видимым", async () => {
    h.store.user = { id: 1, username: "me" }
    h.groupEntity.mockRejectedValue(new Error("500"))
    renderPage(group)
    await waitFor(() => expect(screen.queryAllByRole("button", { name: S["personalCore.assign"] })).toHaveLength(0))
    expect(document.querySelectorAll("button.mf-core-full")).toHaveLength(0)
    expect(screen.queryAllByRole("button", { name: S["personalCore.remove"] })).toHaveLength(0)
    expect(screen.queryAllByRole("button", { name: S["personalCore.link"] })).toHaveLength(0)
    expect(screen.getByText("текст записи")).not.toBeNull()
  })

  it("ровно одна кнопка ядра на странице: назначение, когда запись не ядро", async () => {
    h.store.user = { id: 1, username: "me" }
    h.groupEntity.mockResolvedValue(group)
    h.api.get.mockResolvedValue({ data: { is_personal_core: false } })
    renderPage()
    await screen.findByTestId("feed-group")
    await waitFor(() => expect(screen.getAllByRole("button", { name: S["personalCore.assign"] })).toHaveLength(2))
    // один полноразмерный — в подвале карточки страницы
    expect(document.querySelectorAll("button.mf-core-full")).toHaveLength(1)
    expect(document.querySelector('button.mf-core-full[aria-label="Собрать вокруг записи"]')).not.toBeNull()
    expect(screen.getAllByRole("button", { name: S["personalCore.remove"] })).toHaveLength(1)
    expect(screen.getAllByTestId("feed-member")).toHaveLength(2)
  })

  it("запись уже ядро: кнопка убирает назначение, включая страницу записи", async () => {
    h.store.user = { id: 1, username: "me" }
    h.groupEntity.mockResolvedValue(group)
    h.api.get.mockResolvedValue({ data: { is_personal_core: true } })
    renderPage()
    await screen.findByTestId("feed-group")
    await waitFor(() => expect(screen.getAllByRole("button", { name: S["personalCore.remove"] })).toHaveLength(2))
    expect(document.querySelectorAll("button.mf-core-full")).toHaveLength(1)
    expect(document.querySelector('button.mf-core-full[aria-label="Разобрать сборку"]')).not.toBeNull()
    expect(screen.getAllByRole("button", { name: S["personalCore.assign"] })).toHaveLength(1)
  })
})
