// Тест калибровки на главной: утверждение, ответ «верно или неверно» и уверенность в ответе.
// Здесь только структура и расчет, тексты лежат в lib/i18n/strings.ts (sitePage.home.quiz.*).

/** Якорь раздела на главной: на него ведет кнопка первого экрана. */
export const QUIZ_ID = "quiz"

export const QUIZ_CATEGORIES = ["body", "space", "history"] as const
export type QuizCategory = (typeof QUIZ_CATEGORIES)[number]

/** Уверенность в ответе, %. 50 означает «гадаю»: при двух вариантах ответа ниже нее быть нечему. */
export const QUIZ_CONFIDENCE_STEPS = [50, 60, 70, 80, 90] as const

/** С какого разрыва между уверенностью и долей верных ответов, в процентных пунктах, говорим о переоценке или недооценке. */
export const QUIZ_GAP_THRESHOLD = 10

export interface QuizStatement { id: number; truth: boolean }

/** Верно ли утверждение. Порядок перемешан нарочно, чтобы ответ не угадывался по чередованию. */
const st = (id: number, truth: boolean): QuizStatement => ({ id, truth })
export const QUIZ: Record<QuizCategory, readonly QuizStatement[]> = {
  body: [st(1, true), st(2, true), st(3, false), st(4, true), st(5, false), st(6, true), st(7, false), st(8, false)],
  space: [st(1, true), st(2, true), st(3, false), st(4, true), st(5, true), st(6, false), st(7, false), st(8, true)],
  history: [st(1, true), st(2, false), st(3, true), st(4, true), st(5, false), st(6, true), st(7, false), st(8, false)],
}

export const quizKeys = (category: QuizCategory, id: number) => ({
  text: `sitePage.home.quiz.${category}.${id}.text`,
  fact: `sitePage.home.quiz.${category}.${id}.fact`,
})

export interface QuizAnswer {
  /** Как на самом деле. */
  truth: boolean
  /** Что ответил человек. */
  said: boolean
  /** Уверенность в ответе, %. */
  confidence: number
}

export type QuizVerdict = "over" | "under" | "fit"

export interface QuizSummary {
  total: number
  correct: number
  /** Доля верных ответов, % (округлено). */
  accuracy: number
  /** Средняя уверенность, % (округлено). */
  confidence: number
  verdict: QuizVerdict
}

export function summarize(answers: readonly QuizAnswer[]): QuizSummary | null {
  if (answers.length === 0) return null
  const correct = answers.filter(a => a.said === a.truth).length
  const accuracy = (correct * 100) / answers.length
  const confidence = answers.reduce((s, a) => s + a.confidence, 0) / answers.length
  const gap = confidence - accuracy
  const verdict: QuizVerdict = gap > QUIZ_GAP_THRESHOLD ? "over" : gap < -QUIZ_GAP_THRESHOLD ? "under" : "fit"
  return { total: answers.length, correct, accuracy: Math.round(accuracy), confidence: Math.round(confidence), verdict }
}

/** Строки интерфейса теста: тексты в lib/i18n/strings.ts. */
export const QUIZ_KEYS = {
  aria: "sitePage.home.quiz.aria",
  pick: "sitePage.home.quiz.pick",
  note: "sitePage.home.quiz.note",
  progress: "sitePage.home.quiz.progress",
  yes: "sitePage.home.quiz.yes",
  no: "sitePage.home.quiz.no",
  rate: "sitePage.home.quiz.rate",
  right: "sitePage.home.quiz.right",
  wrong: "sitePage.home.quiz.wrong",
  next: "sitePage.home.quiz.next",
  finish: "sitePage.home.quiz.finish",
  resultTitle: "sitePage.home.quiz.result.title",
  resultLine: "sitePage.home.quiz.result.line",
  barConfidence: "sitePage.home.quiz.bar.confidence",
  barAccuracy: "sitePage.home.quiz.bar.accuracy",
  caveat: "sitePage.home.quiz.caveat",
  cta: "sitePage.home.quiz.cta",
  again: "sitePage.home.quiz.again",
} as const

export const quizCategoryKeys = (category: QuizCategory) => ({
  name: `sitePage.home.quiz.cat.${category}.name`,
  hint: `sitePage.home.quiz.cat.${category}.hint`,
})
export const quizConfidenceKey = (pct: number) => `sitePage.home.quiz.conf.${pct}`
export const quizVerdictKeys = (verdict: QuizVerdict) => ({
  title: `sitePage.home.quiz.verdict.${verdict}.title`,
  text: `sitePage.home.quiz.verdict.${verdict}.text`,
})
