"use client"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { useStore } from "@/lib/store"
import { useT } from "@/lib/i18n/useT"
import { pluralKey } from "@/lib/i18n/ru-plural"
import { api } from "@/lib/api"
import { toast } from "@/lib/toast"
import { useContext } from "react"
import { CoreRevealContext } from "@/lib/feed-reveal"

export type PersonalCoreContext = "feed" | "page"

/** Ядро и спутник на орбите. У назначенного ядра спутник проворачивается, центр растет (стили ленты). */
export function CoreOrbit() {
  return (
    <svg className="mf-orbit" width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
      <circle cx="10" cy="10" r="7.5" opacity=".7" />
      <circle className="mf-orbit-dot" cx="10" cy="10" r="2.6" fill="currentColor" stroke="none" />
      <g className="mf-orbit-sat"><circle cx="10" cy="2.5" r="2" fill="currentColor" stroke="none" /></g>
    </svg>
  )
}

const LABEL_KEYS = {
  remove: "personalCore.remove",
  assign: "personalCore.assign",
} as const

type PersonalCoreButtonProps = {
  entityType: string
  entityId: number
  isPersonalCore?: boolean
  hasLinks?: boolean
  context?: PersonalCoreContext
  variant?: "compact" | "full"
}

export function PersonalCoreButton({
  entityType,
  entityId,
  isPersonalCore,
  hasLinks,
  context = "feed",
  variant = "compact",
}: PersonalCoreButtonProps) {
  const t = useT()
  const user = useStore(s => s.user)
  const qc = useQueryClient()
  const reveal = useContext(CoreRevealContext)
  const key = `${entityType}:${entityId}`
  const mutation = useMutation({
    mutationFn: async () => {
      if (isPersonalCore) {
        const res = await api.delete(`/api/v1/personal-cores/${entityType}/${entityId}`)
        return res.data
      }
      const res = await api.post("/api/v1/personal-cores", { entity_type: entityType, entity_id: entityId })
      return res.data
    },
    onMutate: () => {
      const assigning = !isPersonalCore
      if (assigning) reveal?.begin(key)
      else reveal?.cancel(key)
      return { assigning }
    },
    onError: () => reveal?.cancel(key),
    onSuccess: async (data, _vars, ctx) => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["feed"] }),
        qc.invalidateQueries({ queryKey: ["personal-core", entityType, entityId] }),
      ])
      if (!ctx?.assigning) return
      // Отмена предлагается, только если назначение создано этим действием.
      const created = (data as { created?: boolean } | undefined)?.created === true
      const undo = created
        ? {
            label: t("assembly.undo"),
            run: async () => {
              await api.delete(`/api/v1/personal-cores/${entityType}/${entityId}`)
              void qc.invalidateQueries({ queryKey: ["feed"] })
              void qc.invalidateQueries({ queryKey: ["personal-core", entityType, entityId] })
              reveal?.cancel(key)
            },
          }
        : undefined
      const announce = (size: number | null) => toast({
        message: size == null ? t("assembly.saved") : t(pluralKey("assembly.ready", size), { n: size }),
        undo,
      })
      if (reveal) reveal.done(key, announce)   // только после свежей ленты
      else announce(null)
    },
  })

  // Нет данных о назначении — не гадаем, ничего не показываем.
  if (!user || isPersonalCore === undefined) return null

  const assigned = isPersonalCore
  const full = variant === "full"
  // Без связей назначение не предлагается (связать предлагает меню в подвале карточки);
  // свое уже сделанное назначение можно убрать всегда.
  const action = assigned ? "remove" : hasLinks === true ? "assign" : null
  const label = action ? t(LABEL_KEYS[action]) : ""
  const icon = <CoreOrbit />
  const hint = assigned ? "personalCore.assignedNoLinks"
    : context === "page" ? "personalCore.noLinksPage" : "personalCore.noLinksFeed"

  return (
    <>
      {hasLinks === false && <span className="mf-core-hint">{t(hint)}</span>}
      {mutation.isError && <div role="alert" className="mf-core-alert">{t("personalCore.error")}</div>}
      {action && (
        <button
          type="button"
          className={`mf-core-btn ${full ? "mf-core-full" : "mf-core-compact"}`}
          data-assigned={assigned}
          disabled={mutation.isPending}
          onClick={() => { if (!mutation.isPending) mutation.mutate() }}
          title={label}
          aria-label={label}>
          {full ? (
            <>{icon}<span className="mf-core-label">{label}</span></>
          ) : (
            <span className="mf-core-pill">
              {assigned && <span className="mf-core-tag">{t("personalCore.badge")}</span>}
              {icon}
            </span>
          )}
        </button>
      )}
    </>
  )
}
