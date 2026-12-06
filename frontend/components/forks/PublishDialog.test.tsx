import { describe, it, expect, vi, beforeEach } from "vitest"
import { render, screen, fireEvent, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { PublishDialog } from "@/components/forks/PublishDialog"
import { forksApi, type PublicationItem } from "@/lib/api"
import { STRINGS } from "@/lib/i18n/strings"

const S = STRINGS as Record<string, string>
const item = (o: Partial<PublicationItem>): PublicationItem => ({ type: "hypothesis", id: 1, title: "Кофе", visibility: "private", blocked: null, irreversible: false, ...o })
let plan: PublicationItem[]
const go = (n: number) => screen.getByRole("button", { name: S["forks.publish.go"].replace("{n}", String(n)) })

function mount() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={qc}><PublishDialog forkId={3} open onClose={() => {}} /></QueryClientProvider>)
}
beforeEach(() => {
  plan = [item({}), item({ type: "observation", id: 2, title: "Сон", blocked: "in_lab" }), item({ type: "prediction", id: 3, title: "Засну", irreversible: true })]
  vi.spyOn(forksApi, "publication").mockImplementation(async () => plan)
})

describe("PublishDialog", () => {
  it("записи в лаборатории не выбираются и не уходят на сервер, необратимое предупреждено", async () => {
    const pub = vi.spyOn(forksApi, "publish").mockResolvedValue({ published: 2 })
    mount()
    await screen.findByText("Кофе")
    expect((screen.getByRole("checkbox", { name: "Сон" }) as HTMLInputElement).disabled).toBe(true)
    expect(screen.getByText(S["forks.publish.irreversible"])).toBeTruthy()
    fireEvent.click(go(2))
    await waitFor(() => expect(pub).toHaveBeenCalled())
    expect(pub).toHaveBeenCalledWith(3, [{ type: "hypothesis", id: 1 }, { type: "prediction", id: 3 }])
  })

  it("снятая галочка исключает запись", async () => {
    const pub = vi.spyOn(forksApi, "publish").mockResolvedValue({ published: 1 })
    mount()
    fireEvent.click(await screen.findByRole("checkbox", { name: "Засну" }))
    fireEvent.click(go(1))
    await waitFor(() => expect(pub).toHaveBeenCalled())
    expect(pub.mock.calls[0][1]).toEqual([{ type: "hypothesis", id: 1 }])
  })

  it("отказ сервера показан, план перечитан", async () => {
    vi.spyOn(forksApi, "publish").mockRejectedValue({ response: { status: 409, data: { detail: { code: "in_lab" } } } })
    mount()
    await screen.findByText("Кофе")
    fireEvent.click(go(2))
    await screen.findByText(S["forks.publish.inLab"], { selector: "div" })
    expect(forksApi.publication).toHaveBeenCalledTimes(2)
  })
})
