"use client"
import { EXTERNAL_REL } from "@/lib/external-link"
import { useState } from "react"
import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { ChevronDown, ChevronRight, GitBranch, Trash2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { useT } from "@/lib/i18n/useT"
import { useTypeRu } from "@/lib/i18n/useTypeRu"
import { useStore } from "@/lib/store"
import { forksApi } from "@/lib/api"
import { ENTITY_ROUTES, isEntityType } from "@/lib/entity-routes"
import { forkNav, forkRootHref, termsLabel } from "@/lib/forks"
import { formatEntityStampFull, theme } from "@/lib/theme"
import { askConfirm } from "@/lib/confirm"
import { PublishDialog } from "@/components/forks/PublishDialog"

type Person = { username: string; display_name: string | null } | null
export type OriginView = {
  forked_at: string
  fork_id: number | null
  from_own: boolean
  author: Person
  source_author: Person
  source: { type: string; id: number; title: string } | null
  terms: string | null
  terms_url: string | null
  inherited: { status: string | null; maturity: number | null } | null
  closed_before_fork: boolean
}

const nameOf = (p: Person) => (p ? p.display_name || p.username : null)
const count = (v: unknown) => (Array.isArray(v) ? v.length : Number(v))

export interface OriginBlockProps {
  type: string
  entityId: number
  /** Владелец копии: только он может удалить всю ветку. */
  isOwner?: boolean
}

export function OriginBlock({ type, entityId, isOwner = false }: OriginBlockProps) {
  const t = useT()
  const typeRu = useTypeRu()
  const locale = useStore(s => s.locale)
  const { data } = useQuery({
    queryKey: ["forks", "origin", type, entityId],
    queryFn: () => forksApi.origin(type, entityId),
    enabled: !!entityId,
  })
  const [expanded, setExpanded] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [failed, setFailed] = useState(false)
  const [publishing, setPublishing] = useState(false)
  const [result, setResult] = useState<{ deleted: number; skipped: number; lab?: string } | null>(null)
  const origin = data as unknown as OriginView | null | undefined
  const updatesQ = useQuery({
    queryKey: ["forks", "updates", origin?.fork_id],
    queryFn: () => forksApi.updates(origin?.fork_id as number),
    enabled: isOwner && !!origin?.fork_id,
    retry: false,
    staleTime: 0, refetchOnMount: "always",  // общий staleTime 30 с прятал свежую правку оригинала
  })
  const pending = updatesQ.data ? { changed: updatesQ.data.changed.length, added: updatesQ.data.added.length } : null
  if (!origin) return null
  const { source, from_own, fork_id } = origin
  const author = nameOf(origin.author)
  const via = nameOf(origin.source_author)
  const home = type === "lab" ? "/labs" : isEntityType(type) ? ENTITY_ROUTES[type] : "/"

  const remove = async () => {
    const yes = await askConfirm({
      title: t("forks.deleteBranch.confirm"), description: t(type === "lab" ? "forks.deleteBranch.labDescription" : "forks.deleteBranch.description"),
      confirmLabel: t("forks.deleteBranch.confirmLabel"), tone: "danger",
    })
    if (!yes || !fork_id) return
    setDeleting(true); setFailed(false)
    try {
      const res = await forksApi.delete(fork_id)
      const done = { deleted: count(res.deleted), skipped: count(res.skipped), lab: res.lab }
      if (done.skipped > 0 || done.lab === "kept") setResult(done)
      else forkNav.go(home)
    } catch {
      setFailed(true)
    } finally {
      setDeleting(false)
    }
  }

  return (
    <div style={{ border: `1px solid ${theme.accent}40`, borderRadius: 8, padding: "10px 12px", background: `${theme.accent}0d`, display: "flex", flexDirection: "column", gap: 8, fontSize: 13, lineHeight: 1.5, color: theme.tx2 }}>
      <div style={{ display: "flex", gap: 8, alignItems: "flex-start" }}>
        <GitBranch size={15} color={theme.accent} style={{ flexShrink: 0, marginTop: 2 }} />
        <div style={{ minWidth: 0, overflowWrap: "anywhere" }}>
          {t(type === "lab" ? "forks.origin.ofLab" : from_own ? (fork_id ? "forks.origin.ofOwn" : "forks.origin.ofSelf") : "forks.origin.of")}
          {source
            ? <>: <Link href={forkRootHref(source.type, source.id)} style={{ color: theme.accent }}>{source.type === "lab" ? t("forks.typeLab") : typeRu[source.type] ?? source.type} «{source.title}»</Link></>
            : <>, {t("forks.origin.sourceHidden")}</>}
          {!from_own && author && <>, {t("forks.origin.byAuthor", { author })}</>}
        </div>
      </div>
      {fork_id && pending && (pending.changed > 0 || pending.added > 0) && (
        <Link href={`/forks/${fork_id}/updates`} style={{ alignSelf: "flex-start", color: "#F5A623", fontSize: 13 }}>
          {t("forks.origin.updates")}: {[
            pending.changed ? t("notifications.fork.changed", { n: pending.changed }) : "",
            pending.added ? t("notifications.fork.added", { n: pending.added }) : "",
          ].filter(Boolean).join(" · ")}
        </Link>
      )}
      <button type="button" aria-expanded={expanded} onClick={() => setExpanded(v => !v)}
        style={{ alignSelf: "flex-start", display: "flex", alignItems: "center", gap: 4, background: "none", border: "none", padding: "4px 0", cursor: "pointer", fontSize: 12, color: theme.tx3 }}>
        {expanded ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
        {expanded ? t("forks.origin.collapse") : t("forks.origin.expand")}
      </button>
      {expanded && (
        <div style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12 }}>
          <div>{t("forks.origin.created", { date: formatEntityStampFull(origin.forked_at, locale) ?? "" })}</div>
          {via && via !== author && <div>{t("forks.origin.copiedFrom", { name: via })}</div>}
          {origin.inherited?.status && (
            <div>
              {t("forks.origin.inheritedStatus", { status: origin.inherited.status })}
              {origin.inherited.maturity != null && `, ${t("forks.origin.inheritedMaturity", { maturity: origin.inherited.maturity })}`}
            </div>
          )}
          <div>{t("forks.origin.ownCheck")}</div>
          {origin.closed_before_fork && <div>{t("forks.origin.closedBeforeFork")}</div>}
          {origin.terms && (
            <div>
              {t("forks.origin.terms")}{" "}
              {origin.terms_url
                ? <a href={origin.terms_url} target="_blank" rel={EXTERNAL_REL} style={{ color: theme.accent }}>{termsLabel(origin.terms)}</a>
                : termsLabel(origin.terms)}
            </div>
          )}
        </div>
      )}
      {isOwner && fork_id && type !== "lab" && !result && (
        <>
          <Button variant="primary" onClick={() => setPublishing(true)} style={{ alignSelf: "flex-start" }}>{t("forks.publish.open")}</Button>
          <PublishDialog forkId={fork_id} open={publishing} onClose={() => setPublishing(false)} />
        </>
      )}
      {isOwner && fork_id && (result ? (
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <span>{result.lab === "kept" ? t("forks.deleteBranch.labKept", { deleted: result.deleted }) : t("forks.deleteBranch.result", { deleted: result.deleted, skipped: result.skipped })}</span>
          <Button variant="outline" onClick={() => forkNav.go(home)}>{t("forks.deleteBranch.back")}</Button>
        </div>
      ) : (
        <Button variant="danger" disabled={deleting} onClick={remove} style={{ alignSelf: "flex-start" }}>
          <Trash2 size={15} />
          {deleting ? t("forks.deleteBranch.deleting") : t("forks.deleteBranch.action")}
        </Button>
      ))}
      {failed && <div role="alert" style={{ color: "#E74C3C", fontSize: 12 }}>{t("forks.deleteBranch.failed")}</div>}
    </div>
  )
}
