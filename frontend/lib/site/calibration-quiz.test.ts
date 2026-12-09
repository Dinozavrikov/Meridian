import { describe, expect, it } from "vitest"
import { STRINGS } from "@/lib/i18n/strings"
import { QUIZ, QUIZ_CATEGORIES, QUIZ_CONFIDENCE_STEPS, QUIZ_GAP_THRESHOLD, QUIZ_KEYS, quizCategoryKeys, quizConfidenceKey, quizKeys, quizVerdictKeys, summarize, type QuizAnswer } from "@/lib/site/calibration-quiz"

const S = STRINGS as Record<string, string>
// Буква «е» с двумя точками и длинное тире на сайте не пишем; коды, чтобы сам тест их не содержал.
const FORBIDDEN = /[\u0451\u0401\u2014]/
const answers = (n: number, rightOf: number, confidence: number): QuizAnswer[] =>
  Array.from({ length: n }, (_, i) => ({ truth: true, said: i < rightOf, confidence }))

describe("утверждения теста калибровки", () => {
  it("у каждого есть текст и пояснение, и в тексте нет запрещенных на сайте знаков", () => {
    for (const cat of QUIZ_CATEGORIES) {
      for (const st of QUIZ[cat]) {
        const k = quizKeys(cat, st.id)
        for (const key of [k.text, k.fact]) {
          expect(S[key], key).toBeTruthy()
          expect(S[key], key).not.toMatch(FORBIDDEN)
        }
      }
    }
  })

  it("в каждой теме не меньше восьми утверждений, номера идут подряд, есть и верные, и неверные", () => {
    for (const cat of QUIZ_CATEGORIES) {
      const list = QUIZ[cat]
      expect(list.length, cat).toBeGreaterThanOrEqual(8)
      expect(list.map(s => s.id), cat).toEqual(list.map((_, i) => i + 1))
      expect(list.some(s => s.truth), cat).toBe(true)
      expect(list.some(s => !s.truth), cat).toBe(true)
    }
  })

  it("пояснение начинается с вердикта, который совпадает с ответом в данных", () => {
    for (const cat of QUIZ_CATEGORIES) {
      for (const st of QUIZ[cat]) {
        const fact = S[quizKeys(cat, st.id).fact]
        expect(fact.startsWith(st.truth ? "Верно." : "Неверно."), `${cat}.${st.id}: ${fact.slice(0, 20)}`).toBe(true)
      }
    }
  })

  it("шаги уверенности идут по возрастанию и начинаются с «гадаю»", () => {
    expect(QUIZ_CONFIDENCE_STEPS[0]).toBe(50)
    expect([...QUIZ_CONFIDENCE_STEPS]).toEqual([...QUIZ_CONFIDENCE_STEPS].sort((a, b) => a - b))
  })
})

describe("итог теста калибровки", () => {
  it("без ответов итога нет", () => {
    expect(summarize([])).toBeNull()
  })

  it("считает долю верных и среднюю уверенность", () => {
    const r = summarize([
      { truth: true, said: true, confidence: 90 },
      { truth: false, said: true, confidence: 70 },
      { truth: false, said: false, confidence: 50 },
      { truth: true, said: false, confidence: 70 },
    ])
    expect(r).toMatchObject({ total: 4, correct: 2, accuracy: 50, confidence: 70 })
  })

  it("уверенность выше доли верных: переоценка; ниже: недооценка; рядом: близко к реальности", () => {
    expect(summarize(answers(10, 5, 90))?.verdict).toBe("over")
    expect(summarize(answers(10, 10, 50))?.verdict).toBe("under")
    expect(summarize(answers(10, 7, 70))?.verdict).toBe("fit")
  })

  it("ровно на пороге разрыва это еще «близко к реальности», с обеих сторон", () => {
    expect(QUIZ_GAP_THRESHOLD).toBe(10)
    expect(summarize(answers(10, 6, 70))?.verdict).toBe("fit")   // уверенность 70, верных 60: разрыв ровно 10
    expect(summarize(answers(10, 5, 70))?.verdict).toBe("over")  // верных 50: разрыв 20
    expect(summarize(answers(10, 8, 70))?.verdict).toBe("fit")   // верных 80: разрыв минус 10
    expect(summarize(answers(10, 9, 70))?.verdict).toBe("under") // верных 90: разрыв минус 20
  })
})

describe("строки интерфейса теста", () => {
  it("все ключи имеют текст, и в нем нет запрещенных на сайте знаков", () => {
    const keys: string[] = [...Object.values(QUIZ_KEYS)]
    for (const cat of QUIZ_CATEGORIES) keys.push(...Object.values(quizCategoryKeys(cat)))
    for (const pct of QUIZ_CONFIDENCE_STEPS) keys.push(quizConfidenceKey(pct))
    for (const v of ["over", "under", "fit"] as const) keys.push(...Object.values(quizVerdictKeys(v)))
    for (const key of keys) {
      expect(S[key], key).toBeTruthy()
      expect(S[key], key).not.toMatch(FORBIDDEN)
    }
  })
})
