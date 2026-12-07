import { describe, it, expect, vi, beforeEach } from "vitest"
import { render, screen } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { OriginBlock } from "@/components/forks/OriginBlock"
import { useStore } from "@/lib/store"
import { forksApi } from "@/lib/api"
import { STRINGS } from "@/lib/i18n/strings"

const S = STRINGS as Record<string, string>
const ORIGIN = {
  forked_at: "2027-01-01T00:00:00Z", fork_id: 4, from_own: false,
  author: { username: "anna", display_name: "Анна" }, source_author: { username: "anna", display_name: "Анна" },
  source: { type: "lab", id: 5, title: "Сон" }, terms: null, terms_url: null, inherited: null, closed_before_fork: false,
}

beforeEach(() => {
  useStore.setState({ user: { id: 1, username: "me" } as never, locale: "ru" })
  vi.spyOn(forksApi, "origin").mockResolvedValue(ORIGIN as never)
})

function mount(isOwner: boolean) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><OriginBlock type="lab" entityId={9} isOwner={isOwner} /></QueryClientProvider>)
}

describe("OriginBlock: лаборатория", () => {
  it("говорит о ветке лаборатории и ведет на страницу исходной лаборатории", async () => {
    mount(true)
    expect(await screen.findByText(new RegExp(S["forks.origin.ofLab"]))).toBeTruthy()
    const link = screen.getByRole("link", { name: /Лаборатория «Сон»/ }) as HTMLAnchorElement
    expect(link.getAttribute("href")).toBe("/labs/5")
  })

  it("владельцу дает удалить ветку, но не «Опубликовать»: в закрытой лаборатории публиковать нечего", async () => {
    mount(true)
    await screen.findByText(new RegExp(S["forks.origin.ofLab"]))
    expect(screen.getByRole("button", { name: new RegExp(S["forks.deleteBranch.action"]) })).toBeTruthy()
    expect(screen.queryByRole("button", { name: S["forks.publish.open"] })).toBeNull()
  })

  it("постороннему не дает ни удалить, ни опубликовать", async () => {
    mount(false)
    await screen.findByText(new RegExp(S["forks.origin.ofLab"]))
    expect(screen.queryByRole("button", { name: new RegExp(S["forks.deleteBranch.action"]) })).toBeNull()
  })
})
