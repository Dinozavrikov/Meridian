import { describe, it, expect, vi, beforeEach, afterEach } from "vitest"
import {
  createForkToken,
  ForkEstimator,
  forkLaunchGate,
  forkSummary,
  forkCreateError,
  forkEstimateError,
  forkExceeded,
  forkToggle,
  forkExtra,
  forkRequestBody,
  isFinalForkState,
  forkProgress,
  type ForkEstimate,
  type ForkState,
} from "@/lib/forks"

const ESTIMATE: ForkEstimate = { records: 3, max_records: 10, files: 1, bytes: 50, max_bytes: 1000, fits: true }

beforeEach(() => {
  vi.useFakeTimers()
})

afterEach(() => {
  vi.useRealTimers()
})

describe("createForkToken", () => {
  it("генерирует токен длиной 8-64 символов из допустимого алфавита", () => {
    const t = createForkToken()
    expect(t.length).toBeGreaterThanOrEqual(8)
    expect(t.length).toBeLessThanOrEqual(64)
    expect(/^[A-Za-z0-9]+$/.test(t)).toBe(true)
  })

  it("разные вызовы дают разные токены", () => {
    expect(createForkToken()).not.toBe(createForkToken())
  })

  it("длина 8 и 64 соблюдается", () => {
    expect(createForkToken(8).length).toBe(8)
    expect(createForkToken(64).length).toBe(64)
  })
})

describe("ForkEstimator", () => {
  it("применяет ответ единственного запроса после задержки", async () => {
    const api = vi.fn().mockResolvedValue(ESTIMATE)
    const est = new ForkEstimator(api)
    const p = est.request({ type: "prediction", id: 1, extra: [] })
    expect(api).toHaveBeenCalledTimes(0) // еще не было вызова API, идет задержка
    vi.advanceTimersByTime(400)
    const r = await p
    expect(r).toEqual(ESTIMATE)
    expect(api).toHaveBeenCalledTimes(1)
    expect(api).toHaveBeenCalledWith({ type: "prediction", id: 1, extra: [] })
  })

  it("отбрасывает ответ на устаревший запрос, применяя только последний", async () => {
    const api = vi.fn().mockImplementation(({ id }) => Promise.resolve({ ...ESTIMATE, records: id }))
    const est = new ForkEstimator(api)
    const p1 = est.request({ type: "prediction", id: 1, extra: [] })
    const p2 = est.request({ type: "prediction", id: 2, extra: [] })
    // Первый pending-запрос отменяется сразу: API вызывается только для второго.
    expect(api).toHaveBeenCalledTimes(0)
    vi.advanceTimersByTime(400)
    const r2 = await p2
    expect(r2).toEqual({ ...ESTIMATE, records: 2 })
    const r1 = await p1
    expect(r1).toBe("stale")
    expect(api).toHaveBeenCalledTimes(1)
    expect(api).toHaveBeenCalledWith({ type: "prediction", id: 2, extra: [] })
  })

  it("при ошибке актуального запроса ошибка доходит до вызывающего, устаревший — stale", async () => {
    const api = vi.fn().mockRejectedValue(new Error("network"))
    const est = new ForkEstimator(api)
    const p1 = est.request({ type: "prediction", id: 1, extra: [] })
    const p2 = est.request({ type: "prediction", id: 2, extra: [] })
    vi.advanceTimersByTime(400)
    await expect(p1).resolves.toBe("stale")
    await expect(p2).rejects.toThrow()
    expect(api).toHaveBeenCalledTimes(1)
  })
})

describe("forkLaunchGate", () => {
  it("кнопка недоступна во время пересчета оценки", () => {
    expect(forkLaunchGate(true, null)).toEqual({ disabled: true, reason: "estimating", exceeded: null })
  })

  it("кнопка недоступна, когда не помещается в лимит, с деталями превышения", () => {
    const estimate: ForkEstimate = { records: 15, max_records: 10, files: 2, bytes: 2000, max_bytes: 1000, fits: false }
    const g = forkLaunchGate(false, estimate)
    expect(g.disabled).toBe(true)
    expect(g.reason).toBe("notFit")
    expect(g.exceeded).toEqual({ records: { n: 15, max: 10 }, bytes: { n: 2000, max: 1000 } })
  })

  it("кнопка доступна, когда помещается в лимит и не идет пересчет", () => {
    expect(forkLaunchGate(false, ESTIMATE).disabled).toBe(false)
  })
})

describe("forkCreateError", () => {
  it.each([
    [400, "forks.error400"],
    [404, "forks.error404"],
    [409, "forks.error409"],
    [413, "forks.error413"],
    [429, "forks.error429"],
    [500, "forks.errorGeneric"],
  ])("статус %i -> ключ %s", (status, key) => {
    expect(forkCreateError(status, null).key).toBe(key)
  })
})

describe("forkEstimateError", () => {
  it.each([
    [400, "forks.errorEstimate400"],
    [404, "forks.error404"],
    [413, "forks.error413"],
    [500, "forks.errorGeneric"],
  ])("статус %i -> ключ %s", (status, key) => {
    expect(forkEstimateError(status).key).toBe(key)
  })
})

describe("isFinalForkState", () => {
  it.each([
    ["copying", false],
    ["ready", true],
    ["failed", true],
    ["cancelled", true],
    ["deleted", true],
  ])("статус %s — конечный: %s", (state, final) => {
    expect(isFinalForkState(state as ForkState)).toBe(final)
  })
})

describe("forkProgress", () => {
  it("считает процент по скопированным и пропущенным из всего", () => {
    expect(forkProgress({ total_items: 10, done_items: 4, skipped_items: 1 })).toEqual({ percent: 50, done: 4, total: 10, skipped: 1 })
    expect(forkProgress({ total_items: 0, done_items: 0, skipped_items: 0 })).toEqual({ percent: 0, done: 0, total: 0, skipped: 0 })
  })
})

describe("forkExceeded", () => {
  it("null, когда помещается", () => {
    expect(forkExceeded(ESTIMATE)).toBeNull()
  })

  it("превышение по записям", () => {
    expect(forkExceeded({ ...ESTIMATE, records: 15, max_records: 10, fits: false })).toEqual({ records: { n: 15, max: 10 } })
  })

  it("превышение по байтам", () => {
    expect(forkExceeded({ ...ESTIMATE, bytes: 2000, max_bytes: 1000, fits: false })).toEqual({ bytes: { n: 2000, max: 1000 } })
  })
})

describe("forkSummary", () => {
  it("возвращает ключи форм числа и исходные числа", () => {
    const s = forkSummary({ ...ESTIMATE, records: 2, files: 3, bytes: 250 })
    expect(s.recordsKey).toBe("forks.recordFew")
    expect(s.recordsN).toBe(2)
    expect(s.filesKey).toBe("forks.fileFew")
    expect(s.filesN).toBe(3)
    expect(s.bytes).toBe(250)
    expect(s.fits).toBe(true)
  })
})

describe("forkToggle", () => {
  it("добавляет узел в пустое множество", () => {
    const next = forkToggle(new Set(), { type: "prediction", id: 3 })
    expect([...next]).toEqual(["prediction:3"])
  })

  it("удаляет узел из множества", () => {
    const next = forkToggle(new Set(["prediction:3"]), { type: "prediction", id: 3 })
    expect(next.size).toBe(0)
  })

  it("переключает независимо от порядка ключей", () => {
    const s = new Set(["observation:2"])
    const a = forkToggle(s, { type: "prediction", id: 1 })
    const b = forkToggle(a, { type: "prediction", id: 1 })
    expect(b).toEqual(s)
  })
})

describe("forkExtra", () => {
  it("собирает extra из выбранных узлов, отсортировано", () => {
    const s = new Set(["prediction:10", "observation:2", "hypothesis:1"])
    expect(forkExtra(s)).toEqual([
      { type: "hypothesis", id: 1 },
      { type: "observation", id: 2 },
      { type: "prediction", id: 10 },
    ])
  })

  it("пустое множество -> пустой extra", () => {
    expect(forkExtra(new Set())).toEqual([])
  })
})

describe("forkRequestBody", () => {
  it("собирает тело запроса с корнем и выбранными записями", () => {
    const s = new Set(["prediction:10", "observation:2"])
    expect(forkRequestBody("hypothesis", 7, s)).toEqual({
      type: "hypothesis",
      id: 7,
      extra: [
        { type: "observation", id: 2 },
        { type: "prediction", id: 10 },
      ],
    })
  })
})

