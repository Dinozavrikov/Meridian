"use client"
import { useEffect, useRef, useState } from "react"
import { Bell } from "lucide-react"
import { useT } from "@/lib/i18n/useT"
import { useNotificationCount, useNotificationGroups } from "@/lib/use-notifications"
import { GenericRow, KIND_VIEWS } from "./notification-kinds"
import { v2 } from "@/lib/theme"

const VISIBLE_PER_GROUP = 5

/**
 * Единый колокольчик в шапке: комментарии, найденные противоречия и все, что добавится позже.
 * Иконка видна всегда (скрытый колокольчик не найти): приглушенная, пока нечего читать.
 * Сообщения остаются отдельным бейджем в меню: это чат, а не уведомление.
 */
export function NotificationsBell() {
  const t = useT()
  const { total } = useNotificationCount()
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  const { groups, isLoading } = useNotificationGroups(open)

  useEffect(() => {
    const onClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false) }
    document.addEventListener("mousedown", onClick)
    document.addEventListener("keydown", onKey)
    return () => {
      document.removeEventListener("mousedown", onClick)
      document.removeEventListener("keydown", onKey)
    }
  }, [])

  const has = total > 0
  const close = () => setOpen(false)

  return (
    <div ref={ref} style={{ position: "relative", flexShrink: 0 }}>
      <button
        onClick={() => setOpen(v => !v)}
        aria-label={t("notifications.label")}
        aria-expanded={open}
        style={{
          display: "flex", alignItems: "center", gap: 6, padding: "6px 9px", borderRadius: 8, cursor: "pointer",
          background: has ? (open ? "#F5A623" : "#F5A62312") : "transparent",
          border: `1px solid ${has ? "#F5A62330" : v2.bd2}`,
          color: has ? (open ? "#0b0d14" : "#F5A623") : v2.t3, transition: "all 0.12s",
        }}
      >
        <Bell size={14} />
        {has && <span style={{ fontSize: 12, fontWeight: 600 }}>{total > 99 ? "99+" : total}</span>}
      </button>

      {open && (
        <div style={{
          position: "absolute", top: "calc(100% + 8px)", right: 0, width: 380, maxWidth: "calc(100vw - 24px)",
          maxHeight: 480, overflowY: "auto", background: v2.surf, border: `1px solid ${v2.bd}`, borderRadius: 10,
          boxShadow: "0 8px 24px rgba(0,0,0,0.35)", zIndex: 50, padding: 10,
          display: "flex", flexDirection: "column", gap: 12,
        }}>
          {!isLoading && groups.length === 0 && (
            <div style={{ fontSize: 12, color: v2.t3, textAlign: "center", padding: "14px 0" }}>
              {t("notifications.empty")}
            </div>
          )}
          {groups.map(g => {
            const view = KIND_VIEWS[g.kind]
            const Row = view?.Row ?? GenericRow
            const Footer = view?.Footer
            const shown = g.items.slice(0, VISIBLE_PER_GROUP)
            return (
              <div key={g.kind} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                <div style={{ fontSize: 12, color: v2.t3, fontWeight: 600, padding: "2px 4px" }}>
                  {t(view?.titleKey ?? "notifications.group.other")}
                </div>
                {shown.map(item => <Row key={item.key} item={item} onClose={close} />)}
                {Footer && <Footer group={g} shown={shown.length} onClose={close} />}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
