// Real Chromium: the calibration test and the branching example on the whole home page, at phone and desktop width.
import { describe, it, expect, afterEach, vi } from "vitest"
import { page, userEvent } from "vitest/browser"
import { render, cleanup } from "@testing-library/react"
import type { ComponentProps } from "react"
import "@/app/globals.css"

vi.hoisted(() => { (globalThis as { process?: unknown }).process ??= { env: { NEXT_PUBLIC_APP_VERSION: "test" } } })
vi.mock("next/link", async () => {
  const { createElement } = await import("react")
  return { __esModule: true, default: ({ children, ...p }: ComponentProps<"a">) => createElement("a", p, children) }
})
vi.mock("@/lib/i18n/useT", async () => {
  const { STRINGS } = await vi.importActual<typeof import("@/lib/i18n/strings")>("@/lib/i18n/strings")
  const t = (key: string, vars?: Record<string, string | number>) =>
    Object.entries(vars ?? {}).reduce((s, [k, v]) => s.replaceAll(`{${k}}`, String(v)), (STRINGS as Record<string, string>)[key] ?? key)
  return { useT: () => t, useTranslationsLoader: () => {} }
})
vi.mock("@/lib/api", () => ({ authApi: { me: () => new Promise(() => {}) } }))
vi.mock("@/lib/maturity-model", () => ({
  useMaturityModel: () => ({ data: {
    levels: { min: 0, max: 4, base_thresholds: [] },
    prediction: { confidence_floor_pct: 1, confidence_ceil_pct: 99, default_confidence: 50 },
  } }),
  fmtNumber: (n: number) => String(n),
}))

import { HomeContent } from "@/components/site/home-content"
import { STRINGS } from "@/lib/i18n/strings"
import { QUIZ, QUIZ_ID, QUIZ_KEYS as K, quizCategoryKeys } from "@/lib/site/calibration-quiz"
import { FORK_BUTTON_KEYS, FORK_KEYS } from "@/lib/site/home"

const S = STRINGS as Record<string, string>
// Минимальный размер цели для нажатия пальцем, пикселей.
const MIN_TOUCH = 44

afterEach(() => { cleanup(); vi.restoreAllMocks() })

function button(root: ParentNode, match: (text: string) => boolean, label: string): HTMLElement {
  const found = [...root.querySelectorAll("button")].filter(b => match(b.textContent ?? ""))
  expect(found, label).toHaveLength(1)
  return found[0] as HTMLElement
}

async function tap(el: HTMLElement) {
  expect(el.getBoundingClientRect().height, el.textContent ?? "").toBeGreaterThanOrEqual(MIN_TOUCH)
  await userEvent.click(el)
}

function expectInside(root: HTMLElement) {
  for (const el of root.querySelectorAll<HTMLElement>("*")) {
    const r = el.getBoundingClientRect()
    if (r.width === 0 && r.height === 0) continue
    expect(r.right, `sticks out: ${(el.textContent ?? "").slice(0, 40)}`).toBeLessThanOrEqual(window.innerWidth + 1)
    expect(r.left, `sticks out: ${(el.textContent ?? "").slice(0, 40)}`).toBeGreaterThanOrEqual(-1)
  }
}

describe.each([390, 1280])("calibration test at width %i", width => {
  it("goes from the topic to the result with real taps, nothing sticks out, targets are big enough", async () => {
    await page.viewport(width, 900)
    render(<HomeContent />)
    const quiz = document.getElementById(QUIZ_ID) as HTMLElement
    expect(quiz).toBeTruthy()
    quiz.scrollIntoView()
    expectInside(quiz)
    await tap(button(quiz, t => t.includes(S[quizCategoryKeys("body").name]), "topic"))
    for (let i = 0; i < QUIZ.body.length; i++) {
      await tap(button(quiz, t => t === S[K.yes], "yes"))
      const guess = button(quiz, t => t.startsWith("50%"), "guess")
      const column = guess.parentElement as HTMLElement
      const g = guess.getBoundingClientRect()
      const c = column.getBoundingClientRect()
      expect(Math.abs((g.left + g.right) / 2 - (c.left + c.right) / 2), "guess is centered").toBeLessThanOrEqual(2)
      const others = [...quiz.querySelectorAll("button")].filter(x => x !== guess && /^\d+%/.test(x.textContent ?? ""))
      expect(others.length, "four more steps").toBeGreaterThan(0)
      for (const o of others) {
        expect(o.getBoundingClientRect().top, "guess has its own row above the rest").toBeGreaterThanOrEqual(g.bottom - 1)
        expect(getComputedStyle(o).borderColor, "guess stands out by colour").not.toBe(getComputedStyle(guess).borderColor)
      }
      await tap(guess)
      expectInside(quiz)
      await tap(button(quiz, t => t === S[i === QUIZ.body.length - 1 ? K.finish : K.next], "next"))
    }
    expect(quiz.textContent).toContain(S[K.resultTitle])
    expectInside(quiz)
    await tap(button(quiz, t => t === S[K.again], "again"))
    expect(quiz.textContent).toContain(S[K.pick])
  })
})

describe.each([390, 1280])("branching example at width %i", width => {
  it("walks through every step with real taps and the update notice fits", async () => {
    await page.viewport(width, 900)
    render(<HomeContent />)
    const fork = document.getElementById("fork") as HTMLElement
    expect(fork).toBeTruthy()
    fork.scrollIntoView()
    expect(fork.textContent).toContain(S[FORK_KEYS.emptyHint])
    for (let i = 0; i < FORK_BUTTON_KEYS.length - 1; i++) {
      await tap(button(fork, t => t === S[FORK_BUTTON_KEYS[i]], FORK_BUTTON_KEYS[i]))
      expectInside(fork)
    }
    expect(fork.textContent).toContain(S[FORK_KEYS.updateTitle])
    await tap(button(fork, t => t === S[FORK_BUTTON_KEYS[FORK_BUTTON_KEYS.length - 1]], "again"))
    expect(fork.textContent).toContain(S[FORK_KEYS.emptyHint])
  })
})
