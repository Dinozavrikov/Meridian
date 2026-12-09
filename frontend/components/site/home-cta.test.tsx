import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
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
import { HOME_KEYS } from "@/lib/site/home"
import { QUIZ_ID } from "@/lib/site/calibration-quiz"

const S = STRINGS as Record<string, string>

beforeEach(() => { useStore.setState({ user: null, locale: "ru" }) })
afterEach(cleanup)

describe("кнопки первого экрана", () => {
  it("гостю главная кнопка ведет к тесту, и цель ссылки есть на странице", () => {
    const { container } = render(<HomePage />)
    const links = screen.getAllByRole("link", { name: S[HOME_KEYS.ctaQuiz] })
    expect(links).toHaveLength(1)
    expect(links[0].getAttribute("href")).toBe(`#${QUIZ_ID}`)
    expect(links[0].className).toContain("feat-cta--primary")
    expect(container.querySelector(`#${QUIZ_ID}`)).toBeTruthy()
  })

  it("регистрация в первом экране вторая по важности, а песочница осталась доступной", () => {
    render(<HomePage />)
    const hero = screen.getAllByRole("link", { name: S[HOME_KEYS.ctaRegister] })[0]
    expect(hero.className).not.toContain("feat-cta--primary")
    expect(screen.getAllByRole("link", { name: S[HOME_KEYS.ctaSandbox] })).toHaveLength(1)
  })

  it("вошедшему главная кнопка ведет в приложение, а тест остается второй кнопкой рядом", () => {
    useStore.setState({ user: { id: 1, username: "u" } as never })
    const { container } = render(<HomePage />)
    expect(container.querySelector("a.feat-cta--primary")?.getAttribute("href")).toBe("/dashboard")
    const quiz = screen.getByRole("link", { name: S[HOME_KEYS.ctaQuiz] })
    expect(quiz.getAttribute("href")).toBe(`#${QUIZ_ID}`)
    expect(quiz.className).not.toContain("feat-cta--primary")
    expect(screen.queryByRole("link", { name: S[HOME_KEYS.ctaRegister] })).toBeNull()
  })
})
