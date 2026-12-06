import { describe, it, expect, vi, beforeEach } from "vitest"
import { render, screen, fireEvent, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query"
import { ForkDialog } from "@/components/forks/ForkDialog"
import { useStore } from "@/lib/store"
import { forksApi } from "@/lib/api"
import { STRINGS } from "@/lib/i18n/strings"

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }))

const S = STRINGS as Record<string, string>
const LEVELS: Record<string, { type: string; id: number; title: string }[]> = {
  "hypothesis:1": [{ type: "observation", id: 5, title: "Плохо спал" }],
  "observation:5": [{ type: "hypothesis", id: 1, title: "Корень" }, { type: "observation", id: 8, title: "Сонливость" }],
}
const ESTIMATE = { records: 2, max_records: 300, files: 0, bytes: 0, max_bytes: 1000, fits: true }
const FORK = { id: 42, state: "ready" as const, source_type: "hypothesis", source_id: 1, root_type: "hypothesis", root_id: 7,
  total_items: 2, done_items: 2, skipped_items: 0, total_bytes: 0, error: null, created_at: "2027-01-01T00:00:00Z", finished_at: null }
const COPYING = { ...FORK, state: "copying" as const, root_type: null, root_id: null, done_items: 0 }
const WAIT = { timeout: 3000 }

const spy = () => ({
  preview: vi.spyOn(forksApi, "preview").mockImplementation(async (type, id) => LEVELS[`${type}:${id}`] ?? []),
  estimate: vi.spyOn(forksApi, "estimate").mockResolvedValue(ESTIMATE),
  create: vi.spyOn(forksApi, "create").mockResolvedValue(FORK as never),
  get: vi.spyOn(forksApi, "get").mockResolvedValue(FORK as never),
})
let api: ReturnType<typeof spy>

function mount(open = true, list?: () => Promise<string[]>) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  function List() {
    const { data } = useQuery({ queryKey: ["hypotheses"], queryFn: list! })
    return <div>{data?.join(",")}</div>
  }
  const tree = (o: boolean) => (
    <QueryClientProvider client={qc}>
      {list && <List />}
      <ForkDialog entityType="hypothesis" entityId={1} sourceTitle="Кофе" open={o} onClose={() => {}} />
    </QueryClientProvider>
  )
  const view = render(tree(open))
  return (o: boolean) => view.rerender(tree(o))
}

const launch = () => screen.getByRole("button", { name: S["forks.launch"] }) as HTMLButtonElement
const ready = () => waitFor(() => expect(launch().disabled).toBe(false), WAIT)

beforeEach(() => { api = spy(); useStore.setState({ user: { id: 1, username: "me" } as never, locale: "ru" }) })

describe("ForkDialog", () => {
  it("гостю не показывается", () => {
    useStore.setState({ user: null })
    mount()
    expect(screen.queryByRole("dialog")).toBeNull()
  })

  it("открывается после закрытого состояния; прямые соседи без галочек, дальние с галочкой", async () => {
    const rerender = mount(false)
    rerender(true)
    await screen.findByText("Плохо спал")
    expect(screen.getByText("Наблюдение")).toBeTruthy()
    expect(screen.queryByRole("checkbox", { name: "Плохо спал" })).toBeNull()
    fireEvent.click(screen.getByRole("button", { name: S["forks.showLinks"].replace("{title}", "Плохо спал") }))
    fireEvent.click(await screen.findByRole("checkbox", { name: "Сонливость" }))
    expect(screen.queryByText("Корень")).toBeNull()
    await waitFor(() => expect(api.estimate).toHaveBeenLastCalledWith(
      { type: "hypothesis", id: 1, extra: [{ type: "observation", id: 8 }], everything: false }), WAIT)
    expect(screen.getByText(/без файлов/)).toBeTruthy()
  })

  it("«выбрать все» уходит в оценку и запуск", async () => {
    mount()
    await ready()
    fireEvent.click(screen.getByRole("checkbox", { name: S["forks.everything"] }))
    expect(launch().disabled).toBe(true)
    await ready()
    expect(api.estimate).toHaveBeenLastCalledWith({ type: "hypothesis", id: 1, extra: [], everything: true })
    fireEvent.click(launch())
    await waitFor(() => expect(api.create).toHaveBeenCalled())
    expect(api.create.mock.calls[0][0]).toMatchObject({ everything: true, extra: [] })
  })

  it("закрытое во время копирования окно не мешает списку обновиться", async () => {
    const list = vi.fn().mockResolvedValueOnce(["старая"]).mockResolvedValue(["старая", "копия"])
    api.create.mockResolvedValue(COPYING as never)
    api.get.mockResolvedValueOnce(COPYING as never)
    const rerender = mount(true, list)
    await screen.findByText("старая")
    await ready()
    fireEvent.click(launch())
    await screen.findByText(S["forks.copyingNote"], { exact: false })
    rerender(false)
    expect(screen.queryByRole("dialog")).toBeNull()
    await screen.findByText("старая,копия", {}, { timeout: 6000 })
  }, 15000)

  it("отказ оценки виден и запуск закрыт", async () => {
    api.estimate.mockRejectedValue({ response: { status: 404 } })
    mount()
    await screen.findByText(S["forks.error404"], {}, WAIT)
    expect(launch().disabled).toBe(true)
  })

  it("после неудачной ветки повтор идет с новым token", async () => {
    api.get.mockResolvedValue({ ...FORK, state: "failed", error: "source_unavailable" } as never)
    mount()
    await ready()
    fireEvent.click(launch())
    fireEvent.click(await screen.findByRole("button", { name: S["forks.retry"] }))
    await ready()
    fireEvent.click(launch())
    await waitFor(() => expect(api.create).toHaveBeenCalledTimes(2))
    expect(api.create.mock.calls[0][0].token).not.toBe(api.create.mock.calls[1][0].token)
  })
})
