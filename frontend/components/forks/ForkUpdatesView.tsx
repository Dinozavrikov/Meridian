"use client"
import { useState, type CSSProperties } from "react"
import Link from "next/link"
import { Button } from "@/components/ui/button"
import { DiffField } from "@/components/entities/history-diff"
import { EMPTY_VALUE } from "@/lib/entity-history-view"
import { entityHref, isEntityType } from "@/lib/entity-routes"
import { useT } from "@/lib/i18n/useT"
import { useTypeRu } from "@/lib/i18n/useTypeRu"
import { theme } from "@/lib/theme"
import type { ForkNode, ForkUpdates } from "@/lib/api"

/** Значение поля для сравнения: разметка текста убирается, пустое показывается тире. */
export function plainValue(v: unknown): string {
  if (v === null || v === undefined || v === "") return EMPTY_VALUE
  const s = typeof v === "string" ? v.replace(/<[^>]*>/g, " ").replace(/&nbsp;/g, " ").replace(/\s+/g, " ").trim() : String(v)
  return s || EMPTY_VALUE
}

export type BulkAction = "accept" | "keep" | "add" | "dismiss"

export interface ForkUpdatesViewProps {
  data: ForkUpdates
  /** Ключ выполняемого действия: пока он есть, все кнопки неактивны. */
  busy: string | null
  error: string | null
  onAccept: (n: ForkNode) => void
  onKeep: (n: ForkNode) => void
  onAdd: (n: ForkNode) => void
  onDismiss: (n: ForkNode) => void
  /** Действие над несколькими отмеченными записями сразу. */
  onBulk: (action: BulkAction, nodes: ForkNode[]) => void
}

const card: CSSProperties = {
  border: `1px solid ${theme.accent}40`, borderRadius: 8, padding: "12px 14px", background: `${theme.accent}0d`,
  display: "flex", flexDirection: "column", gap: 10,
}
const sectionTitle: CSSProperties = { fontSize: 12, fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.08em", color: theme.tx3 }

const keyOf = (n: ForkNode) => `${n.type}:${n.id}`

export function ForkUpdatesView({ data, busy, error, onAccept, onKeep, onAdd, onDismiss, onBulk }: ForkUpdatesViewProps) {
  const t = useT()
  const typeRu = useTypeRu()
  const empty = data.changed.length === 0 && data.added.length === 0
  const kind = (type: string) => typeRu[type] ?? type
  const off = busy !== null
  const [picked, setPicked] = useState<Set<string>>(new Set())
  // отмеченное, чего уже нет в списке (решено и обновлено), в расчет не берется
  const sel = (n: ForkNode) => picked.has(keyOf(n))
  const toggle = (n: ForkNode) => setPicked(prev => {
    const next = new Set(prev)
    if (next.has(keyOf(n))) next.delete(keyOf(n)); else next.add(keyOf(n))
    return next
  })
  const setAll = (nodes: ForkNode[], on: boolean) => setPicked(prev => {
    const next = new Set(prev)
    for (const n of nodes) { if (on) next.add(keyOf(n)); else next.delete(keyOf(n)) }
    return next
  })
  const changedNodes: ForkNode[] = data.changed.map(n => ({ type: n.type, id: n.id }))
  const addedNodes: ForkNode[] = data.added.map(n => ({ type: n.type, id: n.id }))
  const pickedChanged = data.changed.filter(n => sel(n))
  const pickedAdded = data.added.filter(n => sel(n))
  const acceptable = pickedChanged.filter(n => !n.closed)
  const nodesOf = (rows: { type: string; id: number }[]): ForkNode[] => rows.map(n => ({ type: n.type, id: n.id }))
  const bulk = (action: BulkAction, nodes: ForkNode[]) => { onBulk(action, nodes); setPicked(new Set()) }
  const toolbar = (nodes: ForkNode[], count: number, buttons: React.ReactNode) => (
    <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
      <button type="button" disabled={off} onClick={() => setAll(nodes, count < nodes.length)}
        style={{ background: "none", border: "none", padding: "4px 0", cursor: "pointer", fontSize: 13, color: theme.accent }}>
        {count < nodes.length ? t("forks.updates.selectAll") : t("forks.updates.selectNone")}
      </button>
      {count > 0 && <span style={{ fontSize: 13, color: theme.tx2 }}>{t("forks.updates.selected", { n: count })}</span>}
      {count > 0 && buttons}
    </div>
  )
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {error && <div role="alert" style={{ color: "#E74C3C", fontSize: 13 }}>{error}</div>}
      {empty && <div style={{ fontSize: 14, color: theme.tx2 }}>{t("forks.updates.empty")}</div>}

      {data.changed.length > 0 && (
        <section style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div style={sectionTitle}>{t("forks.updates.changedTitle")}</div>
          <div style={{ fontSize: 13, color: theme.tx3, lineHeight: 1.5 }}>{t("forks.updates.hint")}</div>
          {toolbar(changedNodes, pickedChanged.length, (
            <>
              <Button variant="primary" disabled={off || acceptable.length === 0} onClick={() => bulk("accept", nodesOf(acceptable))}>{t("forks.updates.acceptSelected")}</Button>
              <Button variant="outline" disabled={off} onClick={() => bulk("keep", nodesOf(pickedChanged))}>{t("forks.updates.keepSelected")}</Button>
            </>
          ))}
          {data.changed.map(n => {
            const node = { type: n.type, id: n.id }
            return (
              <div key={`${n.type}:${n.id}`} style={card}>
                <label style={{ display: "flex", gap: 8, alignItems: "flex-start", fontSize: 14, fontWeight: 600, color: theme.tx1, overflowWrap: "anywhere", cursor: "pointer" }}>
                  <input type="checkbox" checked={sel(node)} disabled={off} onChange={() => toggle(node)}
                    aria-label={t("forks.updates.select", { name: `${kind(n.type)}${n.title ? ` «${n.title}»` : ""}` })} style={{ marginTop: 4 }} />
                  <span>{kind(n.type)}{n.title ? ` «${n.title}»` : ""}</span>
                </label>
                {n.fields.length === 0 && <div style={{ fontSize: 13, color: theme.tx3 }}>{t("forks.updates.noDiff")}</div>}
                {n.fields.map(f => (
                  <DiffField key={f.field} label={t(`forks.updates.field.${f.field}`)} oldText={plainValue(f.mine)} newText={plainValue(f.theirs)} />
                ))}
                {n.closed && <div style={{ fontSize: 13, color: "#F5A623" }}>{t("forks.updates.closedNote")}</div>}
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                  {!n.closed && <Button variant="primary" disabled={off} onClick={() => onAccept(node)}>{t("forks.updates.accept")}</Button>}
                  <Button variant="outline" disabled={off} onClick={() => onKeep(node)}>{t("forks.updates.keep")}</Button>
                  {isEntityType(n.type) && (
                    <Link href={entityHref(n.type, n.copy_id)} style={{ color: theme.accent, fontSize: 13 }}>{t("forks.updates.openCopy")}</Link>
                  )}
                </div>
              </div>
            )
          })}
        </section>
      )}

      {data.added.length > 0 && (
        <section style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div style={sectionTitle}>{t("forks.updates.addedTitle")}</div>
          {toolbar(addedNodes, pickedAdded.length, (
            <>
              <Button variant="primary" disabled={off} onClick={() => bulk("add", nodesOf(pickedAdded))}>{t("forks.updates.addSelected")}</Button>
              <Button variant="outline" disabled={off} onClick={() => bulk("dismiss", nodesOf(pickedAdded))}>{t("forks.updates.dismissSelected")}</Button>
            </>
          ))}
          {data.added.map(n => {
            const node = { type: n.type, id: n.id }
            return (
              <div key={`${n.type}:${n.id}`} style={card}>
                <label style={{ display: "flex", gap: 8, alignItems: "flex-start", fontSize: 14, fontWeight: 600, color: theme.tx1, overflowWrap: "anywhere", cursor: "pointer" }}>
                  <input type="checkbox" checked={sel(node)} disabled={off} onChange={() => toggle(node)}
                    aria-label={t("forks.updates.select", { name: `${kind(n.type)}${n.title ? ` «${n.title}»` : ""}` })} style={{ marginTop: 4 }} />
                  <span>{kind(n.type)}{n.title ? ` «${n.title}»` : ""}</span>
                </label>
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                  <Button variant="primary" disabled={off} onClick={() => onAdd(node)}>{t("forks.updates.add")}</Button>
                  <Button variant="outline" disabled={off} onClick={() => onDismiss(node)}>{t("forks.updates.dismiss")}</Button>
                </div>
              </div>
            )
          })}
        </section>
      )}
    </div>
  )
}
