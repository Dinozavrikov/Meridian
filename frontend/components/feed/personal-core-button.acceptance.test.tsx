import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { ComponentProps } from "react"
import { PersonalCoreButton } from "@/components/feed/PersonalCoreButton"

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), delete: vi.fn() }))
const session = vi.hoisted(() => ({ user: { username: "me" } as { username: string } | null }))
vi.mock("@/lib/api", async () => ({ ...(await vi.importActual<typeof import("@/lib/api")>("@/lib/api")), api: http }))
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: unknown) => unknown) => sel(session) }))
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  return { useT: () => (key: string) => (STRINGS as Record<string, string>)[key] ?? key }
})

type Props = ComponentProps<typeof PersonalCoreButton>
function mount(over: Partial<Props> = {}) {
  const qc = new QueryClient({ defaultOptions: { mutations: { retry: false } } })
  for (const key of [["feed", "x"], ["personal-core", "observation", 7], ["unrelated"]]) qc.setQueryData(key, 1)
  const view = render(
    <QueryClientProvider client={qc}>
      <PersonalCoreButton entityType="observation" entityId={7} isPersonalCore={false} hasLinks context="feed" {...over} />
    </QueryClientProvider>,
  )
  return { qc, ...view }
}
const button = (name: string) => screen.getByRole("button", { name })

beforeEach(() => {
  session.user = { username: "me" }
  http.post.mockReset().mockResolvedValue({ data: {} })
  http.delete.mockReset().mockResolvedValue({ data: {} })
})
afterEach(cleanup)

describe("acceptance: personal core button", () => {
  it("assigns a record that has links, in both variants", async () => {
    mount({ variant: "compact" })
    fireEvent.click(button("Собрать вокруг записи"))
    await waitFor(() => expect(http.post).toHaveBeenCalledWith("/api/v1/personal-cores", { entity_type: "observation", entity_id: 7 }))
    cleanup()
    mount({ variant: "full" })
    expect(button("Собрать вокруг записи").textContent).toContain("Собрать вокруг записи")
  })

  it("removes an assignment", async () => {
    mount({ isPersonalCore: true })
    fireEvent.click(button("Разобрать сборку"))
    await waitFor(() => expect(http.delete).toHaveBeenCalledWith("/api/v1/personal-cores/observation/7"))
  })

  it("explains missing links instead of offering assignment", () => {
    mount({ hasLinks: false })
    expect(screen.queryByText("В этой ленте связанных записей нет")).not.toBeNull()
    expect(screen.queryByRole("button")).toBeNull()
    cleanup()
    mount({ hasLinks: false, context: "page" })
    expect(screen.queryByText("У этой записи пока нет связанных записей")).not.toBeNull()
  })

  it("keeps a lost-links assignment removable", () => {
    mount({ isPersonalCore: true, hasLinks: false })
    expect(screen.queryByText("Сборка ждет связей: здесь пока не с чем ее собрать")).not.toBeNull()
    expect(screen.queryByRole("button", { name: "Разобрать сборку" })).not.toBeNull()
  })

  it("shows a failed request", async () => {
    http.post.mockRejectedValue(new Error("boom"))
    mount()
    fireEvent.click(button("Собрать вокруг записи"))
    expect((await screen.findByRole("alert")).textContent).toBe("Не получилось изменить сборку. Попробуйте еще раз")
  })

  it("refreshes only the queries that depend on the assignment", async () => {
    const { qc } = mount()
    fireEvent.click(button("Собрать вокруг записи"))
    await waitFor(() => expect(qc.getQueryState(["feed", "x"])?.isInvalidated).toBe(true))
    expect(qc.getQueryState(["personal-core", "observation", 7])?.isInvalidated).toBe(true)
    expect(qc.getQueryState(["unrelated"])?.isInvalidated).toBe(false)
  })

  it("renders nothing for a guest", () => {
    session.user = null
    expect(mount().container.textContent).toBe("")
  })
})
