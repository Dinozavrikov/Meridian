"use client"
import React from "react"
import Link from "next/link"
import { Check, X } from "lucide-react"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { useT } from "@/lib/i18n/useT"
import { useDynamicTranslate } from "@/lib/i18n/useDynamicT"
import { contradictionApi } from "@/lib/contradiction-api"
import { entityHref, type EntityType } from "@/lib/entity-routes"
import { PreviewLink } from "@/components/entities/preview-link"
import { forkRootHref } from "@/lib/forks"
import { v2 } from "@/lib/theme"
import type { NotificationGroup, NotificationItem } from "@/lib/use-notifications"

/**
 * Единый реестр видов уведомлений на клиенте: как рисуется пункт и что под группой.
 * Новый вид добавляется записью сюда и провайдером на сервере (backend/docs/NOTIFICATIONS.md).
 * Вид, которого здесь нет, рисуется общей строкой-ссылкой.
 */
export interface RowProps { item: NotificationItem; onClose: () => void }
export interface FooterProps { group: NotificationGroup; shown: number; onClose: () => void }
export interface KindView {
  titleKey: string
  Row: React.ComponentType<RowProps>
  Footer?: React.ComponentType<FooterProps>
}

const rowBox: React.CSSProperties = {
  display: "flex", flexDirection: "column", gap: 4, padding: "10px 12px", borderRadius: 8,
  background: v2.surf2, border: `1px solid ${v2.bd}`, textDecoration: "none",
}

export function GenericRow({ item, onClose }: RowProps) {
  return (
    <Link href={entityHref(item.entity_type as EntityType, item.entity_id)} onClick={onClose} style={rowBox}>
      <span style={{ fontSize: 12, color: v2.t1 }}>{item.title}</span>
    </Link>
  )
}

function CommentsRow({ item, onClose }: RowProps) {
  const p = item.payload as { last_author?: string; last_content?: string }
  return (
    <Link href={entityHref(item.entity_type as EntityType, item.entity_id)} onClick={onClose} style={rowBox}>
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <span style={{ fontSize: 12, color: v2.t1, fontWeight: 600, flex: 1, minWidth: 0 }}>{item.title}</span>
        <span style={{ fontSize: 11, color: v2.amber, fontWeight: 600 }}>{item.count}</span>
      </div>
      {p.last_content && (
        <span style={{ fontSize: 12, color: v2.t3, lineHeight: 1.4 }}>
          {p.last_author ? `${p.last_author}: ` : ""}{p.last_content}
        </span>
      )}
    </Link>
  )
}

interface ContradictionPayload {
  feedback_id: number
  source_entity_type: EntityType
  source_entity_id: number
  existing_quote: string
  new_quote: string
  relation: string
  confidence: number
}

function ContradictionRow({ item }: RowProps) {
  const t = useT()
  const qc = useQueryClient()
  const p = item.payload as unknown as ContradictionPayload
  const dt = useDynamicTranslate([p.relation])
  const setVerdict = useMutation({
    mutationFn: (verdict: "accepted" | "rejected") => contradictionApi.setVerdict(p.feedback_id, verdict),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["notifications"] })
      qc.invalidateQueries({ queryKey: ["contradictions-pending"] })
    },
  })
  const btn: React.CSSProperties = {
    display: "flex", alignItems: "center", gap: 4, fontSize: 11, padding: "4px 8px", borderRadius: 6,
    border: `1px solid ${v2.bd}`, background: "transparent", color: v2.t3, cursor: "pointer",
  }
  return (
    <div style={{ ...rowBox, gap: 6, background: "#F5A62310", border: "1px solid #F5A62330" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <span style={{ fontSize: 10, color: "#F5A623", fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.04em" }}>
          {dt(p.relation)}
        </span>
        <span style={{ fontSize: 10, color: v2.t3, marginLeft: "auto" }}>{p.confidence}%</span>
      </div>
      <PreviewLink type={p.source_entity_type} id={p.source_entity_id} href={entityHref(p.source_entity_type, p.source_entity_id)} style={{ textDecoration: "none", display: "block" }}>
        <div style={{ fontSize: 12, color: v2.t2, lineHeight: 1.4 }}>«{p.new_quote}»</div>
      </PreviewLink>
      <PreviewLink type={item.entity_type as EntityType} id={item.entity_id} href={entityHref(item.entity_type as EntityType, item.entity_id)} style={{ textDecoration: "none", display: "block" }}>
        <div style={{ fontSize: 12, color: v2.t2, lineHeight: 1.4 }}>«{p.existing_quote}»</div>
      </PreviewLink>
      <div style={{ display: "flex", gap: 6 }}>
        <button onClick={() => setVerdict.mutate("accepted")} style={btn}>
          <Check size={11} /> {t("contradictionNudge.accept")}
        </button>
        <button onClick={() => setVerdict.mutate("rejected")} style={btn}>
          <X size={11} /> {t("contradictionNudge.reject")}
        </button>
      </div>
    </div>
  )
}

function ContradictionsFooter({ group, shown, onClose }: FooterProps) {
  const t = useT()
  if (group.count <= shown) return null
  return (
    <Link href="/contradictions" onClick={onClose} style={{ textDecoration: "none" }}>
      <div style={{ fontSize: 12, color: "#F5A623", textAlign: "center", padding: "6px 0" }}>
        {t("contradictionsBell.showAll")}
      </div>
    </Link>
  )
}

function ForkUpdatesRow({ item, onClose }: RowProps) {
  const t = useT()
  const p = item.payload as { changed?: number; added?: number; fork_id?: number }
  const parts = [
    p.changed ? t("notifications.fork.changed", { n: p.changed }) : "",
    p.added ? t("notifications.fork.added", { n: p.added }) : "",
  ].filter(Boolean)
  return (
    <Link href={p.fork_id ? `/forks/${p.fork_id}/updates` : forkRootHref(item.entity_type, item.entity_id)} onClick={onClose} style={rowBox}>
      <span style={{ fontSize: 12, color: v2.t1, fontWeight: 600 }}>{item.title}</span>
      <span style={{ fontSize: 12, color: v2.t3 }}>{parts.join(" · ")}</span>
    </Link>
  )
}

export const KIND_VIEWS: Record<string, KindView> = {
  comments: { titleKey: "notifications.group.comments", Row: CommentsRow },
  contradictions: { titleKey: "contradictionsBell.title", Row: ContradictionRow, Footer: ContradictionsFooter },
  fork_updates: { titleKey: "notifications.group.fork_updates", Row: ForkUpdatesRow },
}
