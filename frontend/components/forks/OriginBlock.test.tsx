import { describe, it, expect, vi, beforeEach } from "vitest"
import { render, screen, fireEvent, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { OriginBlock, type OriginView } from "@/components/forks/OriginBlock"
import { useStore } from "@/lib/store"
import { forksApi } from "@/lib/api"
import { forkNav } from "@/lib/forks"
import { STRINGS } from "@/lib/i18n/strings"

vi.mock("@/lib/confirm", () => ({ askConfirm: vi.fn(async () => true) }))

const S = STRINGS as Record<string, string>
const BASE: OriginView = { forked_at: "2026-12-06T01:37:00Z", fork_id: 3, from_own: false,
  author: { username: "masha", display_name: "Маша" }, source_author: { username: "masha", display_name: "Маша" },
  source: { type: "hypothesis", id: 5, title: "Кофе мешает сну" }, terms: "cc-by-sa-4.0",
  terms_url: "https://creativecommons.org/licenses/by-sa/4.0/", inherited: null, closed_before_fork: false }

function mount(view: Partial<OriginView>) {
  vi.spyOn(forksApi, "origin").mockResolvedValue({ ...BASE, ...view } as never)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><OriginBlock type="hypothesis" entityId={9} isOwner /></QueryClientProvider>)
}

beforeEach(() => useStore.setState({ locale: "ru" }))

describe("OriginBlock", () => {
  it("чужая запись: название, ссылка и автор", async () => {
    const { container } = mount({})
    const link = await screen.findByRole("link", { name: "Гипотеза «Кофе мешает сну»" })
    expect(link.getAttribute("href")).toBe("/hypotheses?id=5&tab=detail")
    expect(container.textContent).toContain("автор Маша")
    expect(container.textContent).not.toContain("#5")
  })

  it("своя запись названа своей, пустого автора нет", async () => {
    const { container } = mount({ from_own: true, author: null, source_author: null })
    await screen.findByRole("link")
    expect(container.textContent).toContain(S["forks.origin.ofOwn"])
    expect(container.textContent).not.toContain("автор")
  })

  it("скрытый источник: автор есть, названия и ссылки нет", async () => {
    const { container } = mount({ source: null, fork_id: null })
    await waitFor(() => expect(container.textContent).toContain(S["forks.origin.sourceHidden"]))
    expect(container.textContent).toContain("автор Маша")
    expect(screen.queryByRole("link")).toBeNull()
  })

  it("удаление ветки уводит к списку", async () => {
    const del = vi.spyOn(forksApi, "delete").mockResolvedValue({ state: "deleted", deleted: 2, skipped: 0 })
    const go = vi.spyOn(forkNav, "go").mockImplementation(() => {})
    mount({})
    fireEvent.click(await screen.findByRole("button", { name: S["forks.deleteBranch.action"] }))
    await waitFor(() => expect(go).toHaveBeenCalledWith("/hypotheses"))
    expect(del).toHaveBeenCalledWith(3)
  })

  it("повторное открытие страницы не прячет свежую правку оригинала за кешем запросов", async () => {
    vi.spyOn(forksApi, "origin").mockResolvedValue({ ...BASE } as never)
    const empty = { fork_id: 3, root_type: "hypothesis", root_id: 9, title: "", changed: [], added: [], versions: {} }
    const upd = vi.spyOn(forksApi, "updates").mockResolvedValue(empty as never)
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 30_000 } } })  // как в providers.tsx
    const tree = <QueryClientProvider client={qc}><OriginBlock type="hypothesis" entityId={9} isOwner /></QueryClientProvider>
    const first = render(tree)
    await waitFor(() => expect(upd).toHaveBeenCalledTimes(1))
    expect(screen.queryByRole("link", { name: n => n.startsWith(S["forks.origin.updates"]) })).toBeNull()
    first.unmount()
    upd.mockResolvedValue({ ...empty, added: [["observation", 1]] } as never)
    render(tree)
    await waitFor(() => expect(upd).toHaveBeenCalledTimes(2))
    expect(await screen.findByRole("link", { name: n => n.startsWith(S["forks.origin.updates"]) })).toBeTruthy()
    upd.mockRestore()
  })
})
