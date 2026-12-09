"use client"
import { useState, type CSSProperties } from "react"
import { useT } from "@/lib/i18n/useT"
import { v2 } from "@/lib/theme"
import { SECTION_KEYS } from "@/lib/site/home"
import {
  QUIZ, QUIZ_CATEGORIES, QUIZ_ID, QUIZ_CONFIDENCE_STEPS, QUIZ_KEYS as K, quizCategoryKeys, quizConfidenceKey, quizKeys, quizVerdictKeys, summarize,
  type QuizAnswer, type QuizCategory,
} from "@/lib/site/calibration-quiz"
import { HomeSection, cardStyle, h3Style, pStyle } from "@/components/site/home-section"
import { HomeCta } from "@/components/site/home-cta"

const choice = (on: boolean, tone: string, disabled = false): CSSProperties => ({
  minHeight: 48, padding: "10px 18px", borderRadius: 12, cursor: disabled ? "default" : "pointer", fontSize: 15, fontWeight: on ? 600 : 500,
  color: on ? tone : v2.t1, background: on ? `${tone}14` : "rgba(255,255,255,0.04)", border: `1px solid ${on ? `${tone}77` : v2.bd2}`,
  opacity: disabled && !on ? 0.55 : 1, fontFamily: "inherit",
})
/** Первый шаг шкалы уверенности (при ответе верно/неверно это подбрасывание монеты) выделен отдельной кнопкой «Гадаю»; остальные идут рядом. */
const [guess, ...sure] = QUIZ_CONFIDENCE_STEPS
const tint = (index: number) => (8 + index * 5).toString(16).padStart(2, "0")  // заливка нарастает с уверенностью: шкала читается без текста

const textButton: CSSProperties = { background: "none", border: "none", padding: "0 4px", minHeight: 44, display: "inline-flex", alignItems: "center", cursor: "pointer", fontSize: 13, color: v2.teal, fontFamily: "inherit" }

function Bar({ label, value, color }: { label: string; value: number; color: string }) {
  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 10, marginBottom: 6, fontSize: 14, color: v2.t2 }}>
        <span>{label}</span>
        <strong style={{ color: v2.t1 }}>{value}%</strong>
      </div>
      <div aria-hidden style={{ height: 10, borderRadius: 999, background: "rgba(255,255,255,0.08)", overflow: "hidden" }}>
        <div style={{ width: `${value}%`, height: "100%", borderRadius: 999, background: color }} />
      </div>
    </div>
  )
}

/** Тест калибровки на главной: все считается в браузере, ничего не отправляется и не сохраняется. */
export function HomeQuiz() {
  const t = useT()
  const [cat, setCat] = useState<QuizCategory | null>(null)
  const [index, setIndex] = useState(0)
  const [said, setSaid] = useState<boolean | null>(null)
  const [confidence, setConfidence] = useState<number | null>(null)
  const [answers, setAnswers] = useState<QuizAnswer[]>([])

  const list = cat ? QUIZ[cat] : []
  const finished = cat !== null && index >= list.length
  const current = cat && !finished ? list[index] : null
  const stepButton = (pct: (typeof QUIZ_CONFIDENCE_STEPS)[number], wide: boolean) => {
    const on = confidence === pct
    const locked = confidence !== null
    const tone = pct === guess ? v2.amber : v2.teal
    const rest: CSSProperties = on || locked ? {} : { background: `${tone}${tint(QUIZ_CONFIDENCE_STEPS.indexOf(pct))}`, border: `1px solid ${tone}55` }
    return (
      <button key={pct} type="button" aria-pressed={on} disabled={locked} onClick={() => setConfidence(pct)}
        style={{ ...choice(on, tone, locked), ...rest, display: "flex", flexDirection: "column", alignItems: "center", gap: 2,
          padding: wide ? "12px 18px" : "8px 6px", width: wide ? "min(100%, 280px)" : undefined }}>
        <span style={{ fontSize: 16, fontWeight: 600 }}>{pct}%</span>
        <span style={{ fontSize: 12, fontWeight: 400, color: v2.t3 }}>{t(quizConfidenceKey(pct))}</span>
      </button>
    )
  }
  const reset = () => { setCat(null); setIndex(0); setSaid(null); setConfidence(null); setAnswers([]) }
  const next = () => {
    if (!current || said === null || confidence === null) return
    setAnswers(prev => [...prev, { truth: current.truth, said, confidence }])
    setIndex(i => i + 1)
    setSaid(null)
    setConfidence(null)
  }

  return (
    <HomeSection id={QUIZ_ID} title={t(SECTION_KEYS.quiz.title)} lead={t(SECTION_KEYS.quiz.lead)}>
      <div role="group" aria-label={t(K.aria)} style={{ ...cardStyle, maxWidth: 760, display: "flex", flexDirection: "column", gap: 16 }}>
        {cat === null && (
          <>
            <h3 style={{ ...h3Style, margin: 0 }}>{t(K.pick)}</h3>
            <div style={{ display: "grid", gap: 10, gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 200px), 1fr))" }}>
              {QUIZ_CATEGORIES.map(c => {
                const k = quizCategoryKeys(c)
                return (
                  <button key={c} type="button" onClick={() => setCat(c)}
                    style={{ ...choice(false, v2.teal), textAlign: "left", display: "flex", flexDirection: "column", gap: 2, padding: "12px 16px" }}>
                    <span style={{ fontSize: 16, fontWeight: 600 }}>{t(k.name)}</span>
                    <span style={{ fontSize: 13, color: v2.t3, fontWeight: 400 }}>{t(k.hint)}</span>
                  </button>
                )
              })}
            </div>
            <p style={{ ...pStyle, fontSize: 13, color: v2.t3 }}>{t(K.note)}</p>
          </>
        )}

        {cat !== null && current && (
          <>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
              <span style={{ fontSize: 13, color: v2.t3 }}>{t(K.progress, { n: index + 1, total: list.length })}</span>
              <button type="button" onClick={reset} style={textButton}>{t(K.again)}</button>
            </div>
            <p style={{ margin: 0, fontSize: 20, lineHeight: 1.45, fontWeight: 600, color: v2.t1, overflowWrap: "anywhere" }}>
              {t(quizKeys(cat, current.id).text)}
            </p>
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
              <button type="button" aria-pressed={said === true} disabled={confidence !== null} onClick={() => setSaid(true)}
                style={{ ...choice(said === true, v2.teal, confidence !== null), flex: "1 1 140px" }}>{t(K.yes)}</button>
              <button type="button" aria-pressed={said === false} disabled={confidence !== null} onClick={() => setSaid(false)}
                style={{ ...choice(said === false, v2.teal, confidence !== null), flex: "1 1 140px" }}>{t(K.no)}</button>
            </div>

            {said !== null && (
              <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                <p style={{ ...pStyle, fontWeight: 600, color: v2.t1 }}>{t(K.rate)}</p>
                <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 8 }}>
                  {stepButton(guess, true)}
                  <div style={{ display: "grid", gap: 8, width: "100%", gridTemplateColumns: "repeat(auto-fit, minmax(110px, 1fr))" }}>
                    {sure.map(pct => stepButton(pct, false))}
                  </div>
                </div>
              </div>
            )}

            {said !== null && confidence !== null && (
              <div role="status" style={{ display: "flex", flexDirection: "column", gap: 8, borderTop: `1px solid ${v2.bd}`, paddingTop: 14 }}>
                <span style={{ fontSize: 13, fontWeight: 600, color: said === current.truth ? v2.teal : v2.amber }}>
                  {t(said === current.truth ? K.right : K.wrong)}
                </span>
                <p style={pStyle}>{t(quizKeys(cat, current.id).fact)}</p>
                <div>
                  <button type="button" onClick={next} style={{ ...choice(true, v2.teal), minWidth: 160 }}>
                    {t(index + 1 >= list.length ? K.finish : K.next)}
                  </button>
                </div>
              </div>
            )}
          </>
        )}

        {finished && (() => {
          const r = summarize(answers)
          if (!r) return null
          const verdict = quizVerdictKeys(r.verdict)
          return (
            <>
              <h3 style={{ ...h3Style, margin: 0 }}>{t(K.resultTitle)}</h3>
              <p style={{ ...pStyle, color: v2.t1 }}>{t(K.resultLine, { confidence: r.confidence, accuracy: r.accuracy, correct: r.correct, total: r.total })}</p>
              <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                <Bar label={t(K.barConfidence)} value={r.confidence} color={v2.violet} />
                <Bar label={t(K.barAccuracy)} value={r.accuracy} color={v2.teal} />
              </div>
              <div role="status" style={{ borderTop: `1px solid ${v2.bd}`, paddingTop: 14, display: "flex", flexDirection: "column", gap: 6 }}>
                <strong style={{ fontSize: 16, color: v2.t1 }}>{t(verdict.title)}</strong>
                <p style={pStyle}>{t(verdict.text)}</p>
                <p style={{ ...pStyle, fontSize: 13, color: v2.t3 }}>{t(K.caveat)}</p>
              </div>
              <p style={{ ...pStyle, color: v2.t1 }}>{t(K.cta)}</p>
              <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
                <HomeCta />
                <button type="button" onClick={reset} style={textButton}>{t(K.again)}</button>
              </div>
            </>
          )
        })()}
      </div>
    </HomeSection>
  )
}
