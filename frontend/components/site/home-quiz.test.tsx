import { describe, expect, it, vi } from "vitest"
import { fireEvent, render, screen } from "@testing-library/react"
import type { ComponentProps } from "react"

vi.mock("next/navigation", () => ({ permanentRedirect: vi.fn(), redirect: vi.fn() }))
vi.mock("next/link", () => ({ default: ({ children, ...p }: ComponentProps<"a">) => <a {...p}>{children}</a> }))

import { HomeQuiz } from "@/components/site/home-quiz"
import { STRINGS } from "@/lib/i18n/strings"
import { QUIZ, QUIZ_KEYS as K, quizCategoryKeys, quizKeys, quizVerdictKeys, type QuizCategory } from "@/lib/site/calibration-quiz"

const S = STRINGS as Record<string, string>
const fill = (key: string, vars: Record<string, string | number>) => Object.entries(vars).reduce((s, [k, v]) => s.replace(`{${k}}`, String(v)), S[key])
const btn = (name: string | RegExp) => screen.getByRole("button", { name })
const pickCategory = (c: QuizCategory) => fireEvent.click(btn(new RegExp(S[quizCategoryKeys(c).name])))

/** Проходит тему: на каждое утверждение отвечает верно или нарочно неверно, с одной и той же уверенностью. */
function play(c: QuizCategory, correct: boolean, pct: number) {
  QUIZ[c].forEach((st, i) => {
    fireEvent.click(btn(S[(st.truth === correct) ? K.yes : K.no]))
    fireEvent.click(btn(new RegExp(`^${pct}%`)))
    fireEvent.click(btn(S[i === QUIZ[c].length - 1 ? K.finish : K.next]))
  })
}

describe("тест калибровки на главной", () => {
  it("сначала только выбор темы: ни утверждений, ни кнопок ответа", () => {
    render(<HomeQuiz />)
    expect(screen.getByText(S[K.pick])).toBeTruthy()
    expect(screen.queryByRole("button", { name: S[K.yes] })).toBeNull()
    expect(screen.queryByText(/Утверждение/)).toBeNull()
  })

  it("уверенность спрашивают только после ответа, а пояснение только после уверенности", () => {
    render(<HomeQuiz />)
    pickCategory("body")
    expect(screen.getByText(S[quizKeys("body", 1).text])).toBeTruthy()
    expect(screen.getByText(fill(K.progress, { n: 1, total: QUIZ.body.length }))).toBeTruthy()
    expect(screen.queryByText(S[K.rate])).toBeNull()
    fireEvent.click(btn(S[K.yes]))
    expect(screen.getByText(S[K.rate])).toBeTruthy()
    expect(screen.queryByText(S[quizKeys("body", 1).fact])).toBeNull()
    fireEvent.click(btn(/^50%/))
    expect(screen.getByText(S[quizKeys("body", 1).fact])).toBeTruthy()
    expect(screen.getByText(S[K.right])).toBeTruthy() // первое утверждение верное, ответ «верно»
  })

  it("после выбора уверенности ответ уже не меняется, а «Дальше» ведет ко второму утверждению", () => {
    render(<HomeQuiz />)
    pickCategory("body")
    fireEvent.click(btn(S[K.no]))
    fireEvent.click(btn(/^70%/))
    expect(screen.getByText(S[K.wrong])).toBeTruthy()
    expect((btn(S[K.yes]) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(btn(S[K.next]))
    expect(screen.getByText(fill(K.progress, { n: 2, total: QUIZ.body.length }))).toBeTruthy()
    expect(screen.getByText(S[quizKeys("body", 2).text])).toBeTruthy()
    expect(screen.queryByText(S[K.rate])).toBeNull() // новое утверждение начинается без выбранных ответов
  })

  it("все верно и уверенность 90: итог 100% верных, разрыв в пределах порога", () => {
    render(<HomeQuiz />)
    pickCategory("space")
    play("space", true, 90)
    expect(screen.getByText(fill(K.resultLine, { confidence: 90, accuracy: 100, correct: 8, total: 8 }))).toBeTruthy()
    expect(screen.getByText(S[quizVerdictKeys("fit").title])).toBeTruthy()
  })

  it("все неверно и уверенность 90: итог 0% верных и вердикт о переоценке", () => {
    render(<HomeQuiz />)
    pickCategory("history")
    play("history", false, 90)
    expect(screen.getByText(fill(K.resultLine, { confidence: 90, accuracy: 0, correct: 0, total: 8 }))).toBeTruthy()
    expect(screen.getByText(S[quizVerdictKeys("over").title])).toBeTruthy()
  })

  it("«Выбрать другую тему» возвращает к выбору и стирает прежние ответы", () => {
    render(<HomeQuiz />)
    pickCategory("body")
    play("body", false, 90)
    fireEvent.click(btn(S[K.again]))
    expect(screen.getByText(S[K.pick])).toBeTruthy()
    pickCategory("body")
    expect(screen.getByText(fill(K.progress, { n: 1, total: QUIZ.body.length }))).toBeTruthy()
  })
})
