import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import type { ComponentProps } from "react"

vi.mock("next/navigation", () => ({ permanentRedirect: vi.fn(), redirect: vi.fn() }))
vi.mock("next/link", () => ({ default: ({ children, ...p }: ComponentProps<"a">) => <a {...p}>{children}</a> }))
vi.mock("@/lib/maturity-model", async () => ({
  ...(await vi.importActual<typeof import("@/lib/maturity-model")>("@/lib/maturity-model")),
  useMaturityModel: () => ({ data: undefined }),
}))

import HomePage from "@/app/(site)/page"
import { STRINGS } from "@/lib/i18n/strings"
import { useStore } from "@/lib/store"
import { DATA_KEYS, FORK_EXAMPLE_IDS, FORK_KEYS, forkExampleKeys } from "@/lib/site/home"

const S = STRINGS as Record<string, string>
const forkKeys = Object.keys(S).filter(k => k.startsWith("sitePage.home.fork."))

beforeEach(() => { useStore.setState({ user: null, locale: "ru" }) })
afterEach(cleanup)

describe("ветвление на главной", () => {
  it("блок стоит после практики и перед расчетами, у него свой заголовок", () => {
    render(<HomePage />)
    const h2 = (key: string) => screen.getByRole("heading", { level: 2, name: S[key] })
    const steps = h2("sitePage.home.steps.title")
    const fork = h2("sitePage.home.fork.title")
    const computes = h2("sitePage.home.computes.title")
    expect(steps.compareDocumentPosition(fork) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(fork.compareDocumentPosition(computes) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it("справа сначала пусто, а кнопка ведет по шагам: копия, свой прогноз, обновление, сначала", () => {
    render(<HomePage />)
    const [first] = FORK_EXAMPLE_IDS.map(forkExampleKeys)
    const box = () => screen.getByTestId("home-fork").textContent ?? ""
    const press = (key: string) => fireEvent.click(screen.getByRole("button", { name: S[key] }))
    expect(box()).toContain(S[first.idea])
    expect(box()).toContain(S[FORK_KEYS.emptyHint])
    expect(box()).not.toContain(S[first.yourForecast])
    press(FORK_KEYS.btnFork)
    expect(box()).toContain(S[FORK_KEYS.copyStep])
    expect(box()).not.toContain(S[FORK_KEYS.emptyHint])
    expect(box()).not.toContain(S[first.yourForecast])
    press(FORK_KEYS.btnOwn)
    expect(box()).toContain(S[first.yourForecast])
    expect(box()).toContain(S[first.gain])
    expect(box()).not.toContain(S[FORK_KEYS.updateTitle])
    press(FORK_KEYS.btnUpdate)
    expect(box()).toContain(S[FORK_KEYS.updateTitle])
    expect(box()).toContain(S[first.update])
    expect(box()).toContain(S[FORK_KEYS.updateHint])
    press(FORK_KEYS.btnAgain)
    expect(box()).toContain(S[FORK_KEYS.emptyHint])
    expect(box()).not.toContain(S[first.update])
    expect(screen.getByRole("button", { name: S[FORK_KEYS.btnFork] })).toBeTruthy()
  })

  it("вкладка переключает пример, показывает чужую проверку и возвращает правую карточку в начало", () => {
    render(<HomePage />)
    const [first, second] = FORK_EXAMPLE_IDS.map(forkExampleKeys)
    const box = () => screen.getByTestId("home-fork").textContent ?? ""
    fireEvent.click(screen.getByRole("button", { name: S[FORK_KEYS.btnFork] }))
    fireEvent.click(screen.getByRole("button", { name: S[FORK_KEYS.btnOwn] }))
    expect(box()).toContain(S[first.yourForecast])
    const tab = screen.getByRole("button", { name: S[second.tab] })
    expect(tab.getAttribute("aria-pressed")).toBe("false")
    fireEvent.click(tab)
    expect(tab.getAttribute("aria-pressed")).toBe("true")
    expect(box()).toContain(S[second.idea])
    expect(box()).toContain(S[second.result])
    expect(box()).not.toContain(S[first.idea])
    expect(box()).not.toContain(S[first.yourForecast])
    expect(box()).toContain(S[FORK_KEYS.emptyHint])
  })

  it("оба примера помечены как пример и честно говорят, что чужой результат только справка", () => {
    render(<HomePage />)
    expect(S[FORK_KEYS.footer]).toMatch(/справк/)
    expect(S[FORK_KEYS.footer]).toMatch(/калибровк/)
    const card = screen.getByTestId("home-fork").querySelector("article")!
    expect(card.textContent).toContain(S[FORK_KEYS.badge])
  })

  it("каждая строка блока зарегистрирована в данных главной, без запретной буквы и без «не Х, а У»", () => {
    expect(forkKeys.length).toBeGreaterThan(0)
    for (const k of forkKeys) {
      expect(DATA_KEYS, k).toContain(k)
      expect(S[k], k).not.toMatch(/[\u0451\u0401]/)
      expect(S[k], k).not.toMatch(/(^|[ ,;—])не [^,.;]{1,40}, а /i)
    }
  })
})
