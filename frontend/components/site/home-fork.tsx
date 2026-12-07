"use client"
import { useState } from "react"
import { GitBranch } from "lucide-react"
import { useT } from "@/lib/i18n/useT"
import { TYPE_COLORS } from "@/lib/utils"
import { v2 } from "@/lib/theme"
import {
  FORK_EXAMPLE_IDS, FORK_KEYS, SECTION_KEYS, forkExampleKeys, type ForkExampleId,
} from "@/lib/site/home"
import { HomeSection, cardStyle, h3Style, pStyle } from "@/components/site/home-section"

function Line({ color, text, strong }: { color: string; text: string; strong?: boolean }) {
  return (
    <div style={{ display: "flex", gap: 10, alignItems: "flex-start", marginTop: 12 }}>
      <span aria-hidden style={{ width: 8, height: 8, borderRadius: "50%", background: color, marginTop: 7, flexShrink: 0 }} />
      <p style={{ ...pStyle, color: strong ? v2.t1 : v2.t2, fontWeight: strong ? 600 : 400, fontSize: strong ? 15 : 14 }}>{text}</p>
    </div>
  )
}

/** Главная: как чужая проверенная работа становится отправной точкой. Примеры придуманные, подписаны как пример. */
export function HomeFork() {
  const t = useT()
  const [id, setId] = useState<ForkExampleId>(FORK_EXAMPLE_IDS[0])
  const k = forkExampleKeys(id)
  return (
    <HomeSection id="fork" title={t(SECTION_KEYS.fork.title)} lead={t(SECTION_KEYS.fork.lead)}>
      <div role="group" aria-label={t(FORK_KEYS.aria)} style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 16 }}>
        {FORK_EXAMPLE_IDS.map(x => {
          const on = x === id
          return (
            <button key={x} type="button" aria-pressed={on} onClick={() => setId(x)}
              style={{
                minHeight: 40, padding: "8px 16px", borderRadius: 999, cursor: "pointer", fontSize: 14, fontWeight: on ? 600 : 400,
                color: on ? v2.teal : v2.t2, background: on ? `${v2.teal}14` : "transparent", border: `1px solid ${on ? `${v2.teal}66` : v2.bd2}`,
              }}>
              {t(forkExampleKeys(x).tab)}
            </button>
          )
        })}
      </div>
      <div data-testid="home-fork" style={{ display: "grid", gap: 16, gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 320px), 1fr))" }}>
        <article style={cardStyle}>
          <header style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10 }}>
            <h3 style={{ ...h3Style, margin: 0 }}>{t(FORK_KEYS.authorLabel)}</h3>
            <span style={{ fontSize: 11, padding: "2px 9px", borderRadius: 999, color: v2.amber, border: `1px solid ${v2.amber}55` }}>{t(FORK_KEYS.badge)}</span>
          </header>
          <Line color={TYPE_COLORS.hypothesis} text={t(k.idea)} strong />
          <Line color={TYPE_COLORS.prediction} text={t(k.forecast)} />
          <Line color={v2.amber} text={t(k.result)} />
        </article>
        <article style={{ ...cardStyle, borderColor: `${v2.teal}55` }}>
          <header style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <GitBranch size={16} color={v2.teal} aria-hidden />
            <h3 style={{ ...h3Style, margin: 0 }}>{t(FORK_KEYS.youLabel)}</h3>
          </header>
          <Line color={v2.teal} text={t(FORK_KEYS.copyStep)} />
          <Line color={TYPE_COLORS.hypothesis} text={t(k.yourIdea)} strong />
          <Line color={TYPE_COLORS.prediction} text={t(k.yourForecast)} />
          <Line color={v2.teal} text={t(k.gain)} />
        </article>
      </div>
      <p style={{ margin: "16px 0 0", maxWidth: 720, fontSize: 13, lineHeight: 1.6, color: v2.t3 }}>{t(FORK_KEYS.footer)}</p>
    </HomeSection>
  )
}
