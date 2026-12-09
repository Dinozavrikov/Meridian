import React from "react"
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest"
import { render, screen, fireEvent } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { NotificationsBell } from "@/components/layout/notifications-bell"
import { api } from "@/lib/api"
import { forkRootHref } from "@/lib/forks"
import { useStore } from "@/lib/store"
import { STRINGS } from "@/lib/i18n/strings"

vi.mock("@/lib/i18n/useDynamicT", () => ({ useDynamicTranslate: () => (s: string) => s }))

const S = STRINGS as Record<string, string>

function group(changed: number, added: number, forkId: number | null = 4) {
  return {
    kind: "fork_updates", count: changed + added,
    items: [{ kind: "fork_updates", key: "fork:4", entity_type: "lab", entity_id: 12, title: "Моя ветка", count: changed + added,
      at: null, payload: forkId === null ? { changed, added } : { fork_id: forkId, changed, added } }],
  }
}

function open(changed: number, added: number, forkId: number | null = 4) {
  vi.spyOn(api, "get").mockImplementation((async (url: string) => ({
    data: url.endsWith("/count") ? { total: changed + added, kinds: { fork_updates: changed + added } } : { groups: [group(changed, added, forkId)] },
  })) as never)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={qc}><NotificationsBell /></QueryClientProvider>)
  fireEvent.click(screen.getByRole("button", { name: S["notifications.label"] }))
}

beforeEach(() => { useStore.setState({ locale: "ru" } as never) })
afterEach(() => { vi.restoreAllMocks() })

describe("уведомление об обновлениях в оригинале ветки", () => {
  it("показывает название ветки, изменения и добавления и ведет на страницу слияния", async () => {
    open(2, 1)
    expect(await screen.findByText("Моя ветка")).toBeTruthy()
    expect(screen.getByText("Изменено: 2 · Добавлено: 1")).toBeTruthy()
    expect(screen.getByText(S["notifications.group.fork_updates"])).toBeTruthy()
    expect(screen.getByText("Моя ветка").closest("a")?.getAttribute("href")).toBe("/forks/4/updates")
  })

  it("без номера ветки в пункте ведет на корень ветки", async () => {
    open(1, 0, null)
    expect(await screen.findByText("Моя ветка")).toBeTruthy()
    expect(screen.getByText("Моя ветка").closest("a")?.getAttribute("href")).toBe(forkRootHref("lab", 12))
  })

  it("не пишет про нули", async () => {
    open(3, 0)
    expect(await screen.findByText("Изменено: 3")).toBeTruthy()
    expect(screen.queryByText(/Добавлено/)).toBeNull()
  })
})
