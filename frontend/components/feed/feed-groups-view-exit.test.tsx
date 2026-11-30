import { EXIT_REMOVE_MS as EXIT_MS } from "@/lib/feed-motion"
import { describe, it, expect, vi, afterEach, beforeEach } from "vitest"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act as rtlAct, render, screen, cleanup } from "@testing-library/react"
import { FeedGroupsView } from "@/components/feed/feed-groups-view"
import type { FeedGroup, FeedGroupsPage } from "@/lib/feed-groups"
import type { FeedScope } from "@/lib/feed-scope"
import type { FeedGroupsParams } from "@/lib/api"

const api = vi.hoisted(() => ({ groupsPublic: vi.fn(), groupsLab: vi.fn() }))

vi.mock("@/lib/api", async () => ({ ...(await vi.importActual<typeof import("@/lib/api")>("@/lib/api")), feedApi: api }))
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  return {
    useT: () => (key: string, vars?: Record<string, string | number>) =>
      Object.entries(vars ?? {}).reduce((acc, [k, v]) => acc.replaceAll(`{${k}}`, String(v)), (STRINGS as Record<string, string>)[key] ?? key),
  }
})
vi.mock("@/lib/i18n/useTypeRu", () => ({
  useTypeRu: () => ({ hypothesis: "Гипотеза", observation: "Наблюдение", prediction: "Прогноз", question: "Вопрос", task: "Задача", worldview: "Убеждение" }),
}))
vi.mock("@/lib/store", () => ({ useStore: (sel: (s: unknown) => unknown) => sel({ user: { username: "me" } }) }))
vi.mock("@/lib/use-infinite-scroll-sentinel", () => ({ useInfiniteScrollSentinel: () => ({ current: null }) }))
vi.mock("@/components/feed/feed-group-card", async () => {
  const React = await import("react")
  return {
    FeedGroupCard: ({ group, isNew, onTopic, isExiting }: { group: FeedGroup; isNew?: boolean; onTopic?: (topic: string) => void; isExiting?: boolean }) => React.createElement("article",
      { "data-testid": "group", "data-key": group.key, "data-exiting": String(!!isExiting), "data-new": String(!!isNew) },
      React.createElement("span", null, group.core.title),
      React.createElement("button", { "data-testid": `pick-${group.key}`, onClick: () => onTopic?.("alpha") })),
  }
})


const mk = (id: number, activity = "2026-11-01T00:00:00Z", author = "other", title?: string): FeedGroup => ({
  key: `hypothesis:${id}`,
  core: { id, entity_id: id, type: "hypothesis", title: title ?? `H${id}`, preview: "", author_username: author, author_display: author, created_at: activity },
  members: [], internal: [], outside: [], activity, size: 1, topics: [],
})
const pageOf = (groups: FeedGroup[]): FeedGroupsPage => ({
  groups, page: 1, page_size: 20, total: groups.length, total_pages: 1,
  type_counts: { hypothesis: groups.length, observation: 1 }, topics: [{ name: "alpha", count: 2 }],
})

let main: FeedGroupsPage

function mount(scope: FeedScope = { type: "public" }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return { qc, ...render(<QueryClientProvider client={qc}><FeedGroupsView key="k" scope={scope} /></QueryClientProvider>) }
}

// Продвинуть таймеры и flushed-обновления React (таймер выхода вызывает setState вне обработчика события).
const tick = async (ms: number) => { await rtlAct(async () => { await vi.advanceTimersByTimeAsync(ms) }) }

// Новый ответ ленты: подменить «сервер» и сделать повторный запрос, как делает компонент.
// Промежуточные тики в тестах держатся меньше 300 мс, чтобы таймеры выхода не сработали раньше времени.
async function answer(qc: QueryClient, groups: FeedGroup[]) {
  main = pageOf(groups)
  await qc.invalidateQueries({ queryKey: ["feed"] })
  await tick(100)
}

beforeEach(() => {
  localStorage.clear()
  main = pageOf([mk(1)])
  api.groupsPublic.mockReset().mockImplementation(async (p: FeedGroupsParams) => (p.pageSize === 1 ? pageOf([mk(1)]) : main))
  api.groupsLab.mockReset().mockImplementation(async () => main)
  vi.spyOn(window, "scrollTo").mockImplementation(() => {})
  vi.useFakeTimers()
})
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

const keysOf = () => screen.getAllByTestId("group").map(g => g.dataset.key!)
const exitingOf = (key: string) => {
  const el = screen.getAllByTestId("group").find(g => g.dataset.key === key)
  return el ? el.dataset.exiting === "true" : null
}

describe("FeedGroupsView: выход карточек", () => {
  it("нормальный выход: карточка помечается вышедшей и удаляется по истечении таймера", async () => {
    const { qc } = mount()
    await tick(100)
    expect(keysOf()).toEqual(["hypothesis:1"])

    await answer(qc, [mk(2, "2026-11-02T00:00:00Z")])
    expect(keysOf()).toEqual(["hypothesis:1", "hypothesis:2"])
    expect(exitingOf("hypothesis:1")).toBe(true)

    await tick(EXIT_MS + 200)
    expect(keysOf()).toEqual(["hypothesis:2"])
  })

  it("вернувшаяся до истечения таймера карточка восстанавливается с актуальными данными", async () => {
    const { qc } = mount()
    await tick(100)

    await answer(qc, [mk(2, "2026-11-02T00:00:00Z")])
    expect(exitingOf("hypothesis:1")).toBe(true)

    await tick(100)
    await answer(qc, [mk(2, "2026-11-02T00:00:00Z"), mk(1, "2026-11-03T00:00:00Z", "other", "H1-обновлен")])
    expect(exitingOf("hypothesis:1")).toBe(false)
    expect(screen.getByText("H1-обновлен")).not.toBeNull()
    expect(keysOf()).toEqual(["hypothesis:2", "hypothesis:1"])

    await tick(EXIT_MS + 200)
    expect(keysOf()).toEqual(["hypothesis:2", "hypothesis:1"])
  })

  it("у каждой карточки свой таймер: одна не удаляет другую", async () => {
    const { qc } = mount()
    await tick(100)
    await answer(qc, [mk(1), mk(2), mk(3)])

    await answer(qc, [mk(2, "2026-11-02T00:00:00Z")])
    expect(keysOf()).toEqual(["hypothesis:1", "hypothesis:2", "hypothesis:3"])
    expect(exitingOf("hypothesis:1")).toBe(true)
    expect(exitingOf("hypothesis:3")).toBe(true)

    await answer(qc, [mk(2, "2026-11-02T00:00:00Z"), mk(3, "2026-11-02T00:00:00Z", "other", "H3-обновлен")])
    expect(exitingOf("hypothesis:3")).toBe(false)
    expect(screen.getByText("H3-обновлен")).not.toBeNull()
    expect(exitingOf("hypothesis:1")).toBe(true)

    await tick(EXIT_MS + 200)
    expect(keysOf()).toEqual(["hypothesis:2", "hypothesis:3"])
  })

  it("промежуточное обновление того же состава не срывает уже уходящие карточки", async () => {
    const { qc } = mount()
    await tick(100)
    await answer(qc, [mk(1), mk(2), mk(3)])

    await answer(qc, [mk(2, "2026-11-02T00:00:00Z")])
    expect(exitingOf("hypothesis:1")).toBe(true)
    expect(exitingOf("hypothesis:3")).toBe(true)

    await answer(qc, [mk(2, "2026-11-02T00:00:00Z")])
    expect(exitingOf("hypothesis:1")).toBe(true)
    expect(exitingOf("hypothesis:3")).toBe(true)

    await tick(EXIT_MS + 200)
    expect(keysOf()).toEqual(["hypothesis:2"])
  })

  it("пересортировка тех же ключей не вызывает выход и не дублирует карточки", async () => {
    const { qc } = mount()
    await tick(100)
    expect(keysOf()).toEqual(["hypothesis:1"])

    await answer(qc, [mk(1), mk(2, "2026-11-02T00:00:00Z")])
    expect(keysOf()).toEqual(["hypothesis:1", "hypothesis:2"])
    expect(screen.getAllByTestId("group").some(g => g.dataset.exiting === "true")).toBe(false)

    await answer(qc, [mk(2, "2026-11-02T00:00:00Z"), mk(1)])
    expect(keysOf()).toEqual(["hypothesis:2", "hypothesis:1"])
    expect(screen.getAllByTestId("group").some(g => g.dataset.exiting === "true")).toBe(false)
    expect(keysOf().filter(k => k === "hypothesis:1")).toHaveLength(1)
  })

  it("при подгрузке страницы старые карточки не уходят анимированно после прихода новых", async () => {
    const { qc } = mount()
    await tick(100)
    expect(keysOf()).toEqual(["hypothesis:1"])

    // Новый ответ добавляет карточки; useFeedGroups может отдать прежние данные пока грузит следующую страницу.
    await answer(qc, [mk(1), mk(2, "2026-11-02T00:00:00Z")])
    expect(keysOf()).toEqual(["hypothesis:1", "hypothesis:2"])
    expect(screen.getAllByTestId("group").some(g => g.dataset.exiting === "true")).toBe(false)
  })

  it("смена контекста ленты сбрасывает présence сразу, без анимации старой коллекции", async () => {
    const { qc, rerender } = mount()
    await tick(100)
    expect(keysOf()).toEqual(["hypothesis:1"])

    await answer(qc, [mk(2, "2026-11-02T00:00:00Z")])
    expect(exitingOf("hypothesis:1")).toBe(true)

    rerender(<QueryClientProvider client={qc}><FeedGroupsView key="k" scope={{ type: "lab", labId: 7, labName: "Сон" }} /></QueryClientProvider>)
    await tick(100)
    expect(keysOf()).toEqual(["hypothesis:2"])      // новый контекст показывает свой состав сразу
    expect(screen.getAllByTestId("group").some(g => g.dataset.exiting === "true")).toBe(false)
  })

  it("при prefers-reduced-motion карточка удаляется сразу, не удерживая место", async () => {
    const mq = { matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }
    vi.stubGlobal("matchMedia", vi.fn(() => mq))
    const { qc } = mount()
    await tick(100)

    await answer(qc, [mk(2, "2026-11-02T00:00:00Z")])
    expect(keysOf()).toEqual(["hypothesis:2"])      // удалилась сразу, без 300 мс ожидания
    expect(screen.getAllByTestId("group").some(g => g.dataset.exiting === "true")).toBe(false)
  })

  it("вышедшая карточка удаляется по истечении таймера", async () => {
    const mq = { matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }
    vi.stubGlobal("matchMedia", vi.fn(() => mq))
    const { qc } = mount()
    await tick(100)

    await answer(qc, [mk(2, "2026-11-02T00:00:00Z")])
    const card = screen.getAllByTestId("group").find(g => g.dataset.key === "hypothesis:1")!
    expect(card.dataset.exiting).toBe("true")
    await tick(EXIT_MS + 200)
    expect(keysOf()).toEqual(["hypothesis:2"])
  })
})
