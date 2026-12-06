"use client"
// Диалог подтверждения (см. lib/confirm.ts). Самодостаточный: свой портал и стили, без Modal и ActionDialog.
// Опасное действие: фокус на «Отмене», чтобы случайный Enter ничего не удалил. Esc и клик по фону отменяют.
import { useEffect, useRef, useState } from "react"
import { createPortal } from "react-dom"
import { AlertTriangle, Check, Trash2 } from "lucide-react"
import { v2 } from "@/lib/theme"
import { useT } from "@/lib/i18n/useT"
import { CONFIRM_CSS } from "@/components/ui/confirm-css"
import { setConfirmHandler, type ConfirmRequest } from "@/lib/confirm"

const TONE = { danger: v2.red, warn: v2.amber, default: v2.teal } as const
const ICON = { danger: Trash2, warn: AlertTriangle, default: Check } as const


export function ConfirmHost() {
  const t = useT()
  const [req, setReq] = useState<ConfirmRequest | null>(null)
  const resolveRef = useRef<((v: boolean) => void) | null>(null)
  const queueRef = useRef<Promise<unknown>>(Promise.resolve())
  const cancelRef = useRef<HTMLButtonElement>(null)
  const okRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    setConfirmHandler(r => {
      const run = () => new Promise<boolean>(resolve => { resolveRef.current = resolve; setReq(r) })
      const p = queueRef.current.then(run)
      queueRef.current = p
      return p
    })
    return () => { setConfirmHandler(null); resolveRef.current?.(false); resolveRef.current = null }
  }, [])

  const answer = (v: boolean) => { resolveRef.current?.(v); resolveRef.current = null; setReq(null) }
  const tone = req?.tone ?? "danger"

  useEffect(() => {
    if (!req) return
    ;(tone === "default" ? okRef : cancelRef).current?.focus()
    const h = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); answer(false); return }
      if (e.key === "Tab") {
        const a = cancelRef.current, b = okRef.current
        if (!a || !b) return
        e.preventDefault()
        ;(document.activeElement === a ? b : a).focus()
      }
    }
    document.addEventListener("keydown", h)
    return () => document.removeEventListener("keydown", h)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [req])

  if (!req || typeof document === "undefined") return null
  const color = TONE[tone]
  const Icon = ICON[tone]
  return createPortal(
    <div className="cf-overlay" data-testid="confirm-overlay"
      onMouseDown={e => { if (e.target === e.currentTarget) answer(false) }}>
      <style>{CONFIRM_CSS}</style>
      <div className="cf-card" role="dialog" aria-modal="true" aria-labelledby="cf-title" style={{ ["--cf" as string]: color }}>
        <span aria-hidden style={{ width: 42, height: 42, borderRadius: 12, display: "flex", alignItems: "center", justifyContent: "center",
          background: `${color}1f`, border: `1px solid ${color}40`, marginBottom: 14 }}>
          <Icon size={19} color={color} />
        </span>
        <div id="cf-title" style={{ fontSize: 16.5, fontWeight: 600, color: v2.t1, lineHeight: 1.35 }}>{req.title}</div>
        {req.description && <div style={{ marginTop: 8, fontSize: 13.5, lineHeight: 1.55, color: v2.t3, whiteSpace: "pre-wrap" }}>{req.description}</div>}
        <div className="cf-btns">
          <button ref={cancelRef} type="button" className="cf-btn cf-cancel" onClick={() => answer(false)}>
            {t("actions.cancel")}<span className="cf-kbd" aria-hidden>Esc</span>
          </button>
          <button ref={okRef} type="button" className="cf-btn cf-ok" onClick={() => answer(true)}>
            <Icon size={14} aria-hidden />{req.confirmLabel ?? t("confirm.delete")}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  )
}
