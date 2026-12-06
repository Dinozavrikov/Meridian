"use client"
import { useState } from "react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { GitBranch } from "lucide-react"
import { Modal } from "@/components/ui/modal"
import { CONFIRM_CSS } from "@/components/ui/confirm-css"
import { useT } from "@/lib/i18n/useT"
import { useTypeRu } from "@/lib/i18n/useTypeRu"
import { forksApi, type PublicationItem } from "@/lib/api"
import { v2 } from "@/lib/theme"

const pickable = (i: PublicationItem) => !i.blocked && i.visibility !== "public"
const code = (e: unknown) => (e as { response?: { data?: { detail?: { code?: string } } } })?.response?.data?.detail?.code

export function PublishDialog({ forkId, open, onClose }: { forkId: number; open: boolean; onClose: () => void }) {
  if (!open) return null
  return <Inner forkId={forkId} onClose={onClose} />
}

function Inner({ forkId, onClose }: { forkId: number; onClose: () => void }) {
  const t = useT()
  const typeRu = useTypeRu()
  const qc = useQueryClient()
  const { data: items, isError, refetch } = useQuery({ queryKey: ["forks", "publication", forkId], queryFn: () => forksApi.publication(forkId), gcTime: 0 })
  const [off, setOff] = useState<Set<string>>(new Set())
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const key = (i: PublicationItem) => `${i.type}:${i.id}`
  const chosen = (items ?? []).filter(i => pickable(i) && !off.has(key(i)))

  const send = async () => {
    setBusy(true); setProblem(null)
    try {
      await forksApi.publish(forkId, chosen.map(i => ({ type: i.type, id: i.id })))
      await qc.invalidateQueries()
      onClose()
    } catch (e) {
      const c = code(e)
      setProblem(t(c === "in_lab" ? "forks.publish.inLab" : "forks.publish.failed"))
      if (c) await refetch()
    } finally { setBusy(false) }
  }

  const why = (i: PublicationItem) => i.blocked === "in_lab" ? t("forks.publish.inLab") : i.visibility === "public" ? t("forks.publish.already") : null
  return (
    <Modal open onClose={onClose} title={t("forks.publish.title")} size="md" compact meridian
      icon={<span aria-hidden style={{ width: 38, height: 38, flexShrink: 0, borderRadius: 12, display: "flex", alignItems: "center", justifyContent: "center", background: `${v2.teal}1f`, border: `1px solid ${v2.teal}40` }}><GitBranch size={18} color={v2.teal} /></span>}>
      <div className="fk" style={{ display: "flex", flexDirection: "column", gap: 14, fontFamily: v2.fontSans, ["--cf" as string]: v2.teal }}>
        <style>{CONFIRM_CSS + ".fk .cf-btn:disabled{opacity:.4;cursor:not-allowed;filter:none}"}</style>
        {isError ? <div role="alert" style={{ color: v2.red, fontSize: 13 }}>{t("forks.publish.failed")}</div>
          : !items ? <div style={{ fontSize: 13, color: v2.t3 }}>{t("forks.loading")}</div>
          : <div style={{ maxHeight: "42vh", overflowY: "auto", background: v2.surf2, border: `1px solid ${v2.bd}`, borderRadius: 10, padding: "4px 8px" }}>
              {items.map(i => (
                <label key={key(i)} style={{ display: "flex", alignItems: "flex-start", gap: 8, padding: "8px 0", opacity: pickable(i) ? 1 : 0.6 }}>
                  <input type="checkbox" aria-label={i.title} disabled={!pickable(i)} checked={pickable(i) && !off.has(key(i))}
                    onChange={() => setOff(s => { const n = new Set(s); n.has(key(i)) ? n.delete(key(i)) : n.add(key(i)); return n })}
                    style={{ width: 16, height: 16, marginTop: 2, flexShrink: 0, accentColor: v2.teal }} />
                  <span style={{ minWidth: 0, fontSize: 13, color: v2.t1, overflowWrap: "anywhere" }}>
                    <span style={{ color: v2.t3, fontSize: 11 }}>{typeRu[i.type] ?? i.type}</span> {i.title}
                    {why(i) && <span style={{ display: "block", fontSize: 12, color: v2.t3 }}>{why(i)}</span>}
                    {pickable(i) && i.irreversible && <span style={{ display: "block", fontSize: 12, color: v2.amber }}>{t("forks.publish.irreversible")}</span>}
                  </span>
                </label>
              ))}
            </div>}
        {items && <div style={{ fontSize: 12, color: v2.t3 }}>{t("forks.publish.final")}</div>}
        {problem && <div role="alert" style={{ fontSize: 13, color: v2.red }}>{problem}</div>}
        <div className="cf-btns" style={{ marginTop: 4 }}>
          <button type="button" className="cf-btn cf-cancel" onClick={onClose}>{t("actions.cancel")}</button>
          <button type="button" className="cf-btn cf-ok" disabled={busy || chosen.length === 0} onClick={send}>{t("forks.publish.go", { n: chosen.length })}</button>
        </div>
      </div>
    </Modal>
  )
}
