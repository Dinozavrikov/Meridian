import { describe, it, expect, vi, beforeEach } from "vitest"
import { render, screen, fireEvent, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { ForkDialog } from "@/components/forks/ForkDialog"
import { useStore } from "@/lib/store"
import { forksApi } from "@/lib/api"
import { STRINGS } from "@/lib/i18n/strings"

const push = vi.hoisted(() => vi.fn())
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }))

const S = STRINGS as Record<string, string>
const LEVELS: Record<string, { type: string; id: number; title: string }[]> = {
  "task:3": [{ type: "hypothesis", id: 4, title: "Гипотеза цели" }],
}
const ESTIMATE = { records: 2, max_records: 300, files: 0, bytes: 0, max_bytes: 1000, fits: true }
const LAB_FORK = { id: 42, state: "ready" as const, source_type: "lab", source_id: 9, root_type: "lab", root_id: 7,
  total_items: 2, done_items: 2, skipped_items: 0, total_bytes: 0, error: null, created_at: "2027-01-01T00:00:00Z", finished_at: null }
const WAIT = { timeout: 3000 }

const spy = () => ({
  preview: vi.spyOn(forksApi, "preview").mockImplementation(async (type, id) => LEVELS[`${type}:${id}`] ?? []),
  estimate: vi.spyOn(forksApi, "estimate").mockResolvedValue(ESTIMATE),
  create: vi.spyOn(forksApi, "create").mockResolvedValue(LAB_FORK as never),
  get: vi.spyOn(forksApi, "get").mockResolvedValue(LAB_FORK as never),
})
let api: ReturnType<typeof spy>

type Over = { entityType?: string; entityId?: number; sourceTitle?: string; labGoal?: { type: string; id: number } | null }
function mount(over: Over = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <ForkDialog entityType="lab" entityId={9} sourceTitle="Сон" labGoal={{ type: "task", id: 3 }} open onClose={() => {}} {...over} />
    </QueryClientProvider>,
  )
}

const launch = () => screen.getByRole("button", { name: S["forks.launch"] }) as HTMLButtonElement
const ready = () => waitFor(() => expect(launch().disabled).toBe(false), WAIT)
const nameInput = () => screen.getByLabelText(S["forks.labName"]) as HTMLInputElement

beforeEach(() => {
  push.mockClear()
  api = spy()
  useStore.setState({ user: { id: 1, username: "me" } as never, locale: "ru" })
})

describe("ForkDialog: лаборатория", () => {
  it("открывается с готовым ответом: вся лаборатория, имя как у оригинала, без выбора записей", async () => {
    mount()
    await ready()
    expect((screen.getByRole("radio", { name: /Вся лаборатория/ }) as HTMLInputElement).checked).toBe(true)
    expect(nameInput().value).toBe("Сон")
    expect(screen.queryByTestId("fork-list")).toBeNull()
    expect(api.preview).not.toHaveBeenCalled()
    expect(api.estimate).toHaveBeenLastCalledWith({ type: "lab", id: 9, extra: [], everything: false, scope: "all" })
  })

  it("правка названия не блокирует кнопку и уходит на сервер без пробелов по краям", async () => {
    mount()
    await ready()
    fireEvent.change(nameInput(), { target: { value: "  Новая  " } })
    expect(launch().disabled).toBe(false)
    fireEvent.click(launch())
    await waitFor(() => expect(api.create).toHaveBeenCalled())
    expect(api.create).toHaveBeenCalledWith(expect.objectContaining({ type: "lab", id: 9, scope: "all", name: "Новая", everything: false }))
  })

  it("режим «часть» ищет соседей цели внутри лаборатории и считает с scope chosen", async () => {
    mount()
    await ready()
    fireEvent.click(screen.getByRole("radio", { name: /Только часть от цели/ }))
    expect(await screen.findByText("Гипотеза цели", {}, WAIT)).toBeTruthy()
    expect(api.preview).toHaveBeenCalledWith("task", 3, 9)
    await ready()
    expect(api.estimate).toHaveBeenLastCalledWith({ type: "lab", id: 9, extra: [], everything: false, scope: "chosen" })
  })

  it("у лаборатории без цели режим «часть» недоступен и объясняет почему", async () => {
    mount({ labGoal: null })
    await ready()
    expect((screen.getByRole("radio", { name: /Только часть от цели/ }) as HTMLInputElement).disabled).toBe(true)
    expect(screen.getByText(S["forks.scopeChosenNoGoal"])).toBeTruthy()
  })

  it("в итоге называет результаты и честно говорит, сколько чужого закрытого не войдет", async () => {
    api.estimate.mockResolvedValue({ ...ESTIMATE, results: 3, closed_by_others: 4 })
    mount()
    expect(await screen.findByText("Итого: 2 записи, 3 результата, без файлов", {}, WAIT)).toBeTruthy()
    expect(screen.getByText(/Не войдет: 4 материала/)).toBeTruthy()
  })

  it("после готовности предлагает открыть лабораторию, а не запись", async () => {
    mount()
    await ready()
    fireEvent.click(launch())
    expect(await screen.findByText(S["forks.labDone"], {}, WAIT)).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: S["forks.openLab"] }))
    expect(push).toHaveBeenCalledWith("/labs/7")
  })

  it("ветка записи не получает ни scope, ни name: сервер ответил бы 400 lab_only", async () => {
    mount({ entityType: "hypothesis", entityId: 1, sourceTitle: "Кофе", labGoal: undefined })
    await ready()
    fireEvent.click(launch())
    await waitFor(() => expect(api.create).toHaveBeenCalled())
    const sent = api.create.mock.calls[0][0] as unknown as Record<string, unknown>
    expect(sent).not.toHaveProperty("scope")
    expect(sent).not.toHaveProperty("name")
    expect(screen.queryByLabelText(S["forks.labName"])).toBeNull()
  })
})
