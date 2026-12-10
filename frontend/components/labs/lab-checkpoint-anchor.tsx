"use client"
import { useId, useState } from "react"
import { Anchor } from "lucide-react"
import { useT } from "@/lib/i18n/useT"
import { useStore } from "@/lib/store"
import { v2, formatEntityStamp } from "@/lib/theme"
import { muted } from "@/components/labs/lab-checkpoints-style"
import type { CheckpointAnchor } from "@/lib/lab-checkpoints-api"

// Цель нажатия не меньше 24 px (WCAG 2.2, критерий 2.5.8): иначе по строке из мелкого текста трудно попасть пальцем.
const TAP = { minHeight: 28, display: "inline-flex", alignItems: "center" } as const

/** Статус закрепления снимка вне сервера. Наведение показывает подсказку браузера, нажатие или фокус раскрывает ту же фразу
 *  под строкой (на телефоне наведения нет). Ссылка на файл доказательства только в раскрытой подсказке и только у подтвержденных
 *  снимков: обычному человеку он не нужен, специалист найдет. Инструкции проверки на странице нет: она в документации. */
export function LabCheckpointAnchor({ anchor, proofUrl }: { anchor?: CheckpointAnchor | null; proofUrl?: string }) {
  const t = useT()
  const locale = useStore(s => s.locale)
  const [open, setOpen] = useState(false)
  const hintId = useId()
  const state = anchor?.state ?? "none"
  const day = state === "confirmed" && anchor?.at ? (formatEntityStamp(anchor.at, locale)?.day ?? "") : ""
  const label = state === "confirmed" ? t("labCheckpoints.anchor.done", { date: day })
    : state === "pending" ? t("labCheckpoints.anchor.pending") : t("labCheckpoints.anchor.queued")
  const hint = t("labCheckpoints.anchor.hint")
  return (
    <>
      <button type="button" className="lc-link" data-testid="checkpoint-anchor" data-state={state}
        aria-expanded={open} aria-controls={hintId} title={hint} onClick={() => setOpen(o => !o)}
        style={{ ...TAP, color: state === "confirmed" ? v2.teal : v2.t2 }}>
        <Anchor size={12} />{label}
      </button>
      {open && (
        <div id={hintId} style={{ flexBasis: "100%", display: "flex", flexDirection: "column", alignItems: "flex-start", gap: 4 }}>
          <span role="note" style={muted}>{hint}</span>
          {state === "confirmed" && proofUrl && (
            <a className="lc-link" href={proofUrl} download style={TAP}>{t("labCheckpoints.anchor.download")}</a>
          )}
        </div>
      )}
    </>
  )
}
