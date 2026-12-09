import React from "react"
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest"
import { render, screen, fireEvent, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { NotificationsBell } from "@/components/layout/notifications-bell"
import { api } from "@/lib/api"
import { contradictionApi } from "@/lib/contradiction-api"
import { entityHref } from "@/lib/entity-routes"
import { useStore } from "@/lib/store"
import { STRINGS } from "@/lib/i18n/strings"

vi.mock("@/components/entities/preview-link", () => ({
  PreviewLink: ({ href, children }: { href: string; children: React.ReactNode }) => <a href={href}>{children}</a>,
}))
vi.mock("@/lib/i18n/useDynamicT", () => ({ useDynamicTranslate: () => (s: string) => s }))

const S = STRINGS as Record<string, string>

const COMMENTS = {
  kind: "comments", count: 2,
  items: [{ kind: "comments", key: "observation:7", entity_type: "observation", entity_id: 7, title: "Сон и память",
    count: 2, at: null, payload: { slug: "s", last_content: "Проверьте выборку", last_author: "Анна" } }],
}
const CONTRADICTIONS = {
  kind: "contradictions", count: 1,
  items: [{ kind: "contradictions", key: "cf:5", entity_type: "hypothesis", entity_id: 3, title: "Кофе", count: 1, at: null,
    payload: { feedback_id: 5, source_entity_type: "observation", source_entity_id: 7,
      existing_quote: "Кофе не влияет", new_quote: "Кофе мешает сну", relation: "противоречит", confidence: 80 } }],
}

function serve(count: unknown, groups: unknown[]) {
  vi.spyOn(api, "get").mockImplementation((async (url: string) => ({
    data: url.endsWith("/count") ? count : { groups },
  })) as never)
}

function mount() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={qc}><NotificationsBell /></QueryClientProvider>)
  return screen.getByRole("button", { name: S["notifications.label"] })
}

beforeEach(() => { useStore.setState({ locale: "ru" } as never) })
afterEach(() => { vi.restoreAllMocks() })

describe("колокольчик центра уведомлений", () => {
  it("виден всегда; когда читать нечего, числа нет, а в списке сказано об этом", async () => {
    serve({ total: 0, kinds: {} }, [])
    const bell = mount()
    expect(bell.textContent).toBe("")
    fireEvent.click(bell)
    expect(await screen.findByText(S["notifications.empty"])).toBeTruthy()
  })

  it("показывает общий счетчик и группы по видам с содержимым", async () => {
    serve({ total: 3, kinds: { comments: 2, contradictions: 1 } }, [COMMENTS, CONTRADICTIONS])
    const bell = mount()
    expect(await screen.findByText("3")).toBeTruthy()
    fireEvent.click(bell)
    expect(await screen.findByText(S["notifications.group.comments"])).toBeTruthy()
    expect(screen.getByText(S["contradictionsBell.title"])).toBeTruthy()
    expect(screen.getByText("Сон и память")).toBeTruthy()
    expect(screen.getByText("Анна: Проверьте выборку")).toBeTruthy()
    expect(screen.getByText(/Кофе не влияет/)).toBeTruthy()
    const link = screen.getByText("Сон и память").closest("a")
    expect(link?.getAttribute("href")).toBe(entityHref("observation", 7))
  })

  it("вердикт по противоречию отправляется прямо из списка", async () => {
    serve({ total: 1, kinds: { contradictions: 1 } }, [CONTRADICTIONS])
    const verdict = vi.spyOn(contradictionApi, "setVerdict").mockResolvedValue({})
    fireEvent.click(mount())
    fireEvent.click(await screen.findByRole("button", { name: S["contradictionNudge.accept"] }))
    await waitFor(() => expect(verdict).toHaveBeenCalledWith(5, "accepted"))
  })

  it("вид, которого нет в реестре, рисуется общей строкой, а не ломает список", async () => {
    serve({ total: 1, kinds: { mystery: 1 } }, [{
      kind: "mystery", count: 1,
      items: [{ kind: "mystery", key: "m:1", entity_type: "hypothesis", entity_id: 9, title: "Что-то новое", count: 1, at: null, payload: {} }],
    }])
    fireEvent.click(mount())
    expect(await screen.findByText("Что-то новое")).toBeTruthy()
    expect(screen.getByText(S["notifications.group.other"])).toBeTruthy()
  })

  it("число сто и больше сворачивается в 99+", async () => {
    serve({ total: 150, kinds: { comments: 150 } }, [])
    mount()
    expect(await screen.findByText("99+")).toBeTruthy()
  })
})
