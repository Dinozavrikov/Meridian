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
 *  под строкой (на телефоне наведения нет). Никаких инструкций на странице: проверка описана в документации для специалистов. */
export function LabCheckpointAnchor({ anchor }: { anchor?: CheckpointAnchor | null }) {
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
      {open && <div id={hintId} role="note" style={{ ...muted, flexBasis: "100%" }}>{hint}</div>}
    </>
  )
}
