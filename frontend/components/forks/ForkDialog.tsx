"use client"
import { useCallback, useEffect, useRef, useState } from "react"
import { useRouter } from "next/navigation"
import { useQueryClient } from "@tanstack/react-query"
import { ChevronDown, ChevronRight, GitBranch } from "lucide-react"
import { Modal } from "@/components/ui/modal"
import { CONFIRM_CSS } from "@/components/ui/confirm-css"
import { PercentBar } from "@/components/ui/percent-bar"
import { useT } from "@/lib/i18n/useT"
import { useTypeRu } from "@/lib/i18n/useTypeRu"
import { pluralKey } from "@/lib/i18n/ru-plural"
import { useStore } from "@/lib/store"
import { forksApi, type ForkEstimate, type Fork } from "@/lib/api"
import { safeEntityHref } from "@/lib/entity-routes"
import { formatBytes } from "@/lib/lab-checkpoints-api"
import { v2 } from "@/lib/theme"
import {
  createForkToken, ForkEstimator, forkCreateBody, forkCreateError, forkEstimateError, forkExceeded,
  forkLaunchGate, forkNodeKey, forkProgress, forkRequestBody, forkToggle, watchFork,
  type ForkErrorInfo,
} from "@/lib/forks"

type Node = { type: string; id: number; title: string }
const FIRST_SHOWN = 5

interface Props {
  entityType: string
  entityId: number
  sourceTitle?: string
  open: boolean
  onClose: () => void
}

/** Окно монтируется только открытым: каждое открытие начинается с чистого состояния. */
export function ForkDialog(props: Props) {
  const user = useStore(s => s.user)
  if (!props.open || !user) return null
  return <Session key={`${props.entityType}:${props.entityId}`} {...props} />
}

interface Pick {
  always: Set<string>
  selected: Set<string>
  everything: boolean
  toggle: (node: Node) => void
}

function Row({ node, depth, path, pick }: { node: Node; depth: number; path: Set<string>; pick: Pick }) {
  const t = useT()
  const typeRu = useTypeRu()
  const [children, setChildren] = useState<Node[] | null>(null)
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)
  const key = forkNodeKey(node)
  const below = new Set(path).add(key)
  const fresh = children?.filter(n => !pick.always.has(forkNodeKey(n)) && !below.has(forkNodeKey(n))) ?? []

  const flip = async () => {
    if (children) { setOpen(v => !v); return }
    setBusy(true); setFailed(false)
    try {
      setChildren(await forksApi.preview(node.type, node.id))
      setOpen(true)
    } catch {
      setFailed(true)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <div style={{ display: "flex", alignItems: "center", gap: 8, minHeight: 34, paddingLeft: depth * 20 }}>
        {depth > 0 && (
          <input type="checkbox" aria-label={node.title} disabled={pick.everything}
            checked={pick.everything || pick.selected.has(key)} onChange={() => pick.toggle(node)}
            style={{ width: 16, height: 16, flexShrink: 0, accentColor: v2.teal }} />
        )}
        <span style={{ width: 86, flexShrink: 0, fontSize: 11, color: v2.t3 }}>{typeRu[node.type] ?? node.type}</span>
        <span title={node.title} style={{ flex: 1, minWidth: 0, fontSize: 13, color: v2.t1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{node.title}</span>
        <button type="button" aria-label={t("forks.showLinks", { title: node.title })} aria-expanded={open} disabled={busy} onClick={flip}
          style={{ width: 32, height: 32, flexShrink: 0, display: "flex", alignItems: "center", justifyContent: "center", background: "none", border: "none", cursor: "pointer", color: v2.teal }}>
          {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        </button>
      </div>
      {busy && <div style={{ paddingLeft: (depth + 1) * 20, fontSize: 12, color: v2.t3 }}>{t("forks.loading")}</div>}
      {failed && <div style={{ paddingLeft: (depth + 1) * 20, fontSize: 12, color: v2.red }}>{t("forks.errorGeneric")}</div>}
      {open && fresh.map(child => <Row key={forkNodeKey(child)} node={child} depth={depth + 1} path={below} pick={pick} />)}
      {open && fresh.length === 0 && <div style={{ paddingLeft: (depth + 1) * 20, fontSize: 12, color: v2.t3 }}>{t("forks.noFurther")}</div>}
    </>
  )
}

function Problem({ children }: { children: React.ReactNode }) {
  return <div role="alert" style={{ fontSize: 13, lineHeight: 1.45, color: v2.red }}>{children}</div>
}

function Act({ main, ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { main?: boolean }) {
  return <button type="button" {...p} className={`cf-btn ${main ? "cf-ok" : "cf-cancel"}`} />
}

function Session({ entityType, entityId, sourceTitle, onClose }: Props) {
  const t = useT()
  const typeRu = useTypeRu()
  const router = useRouter()
  const qc = useQueryClient()
  const [base, setBase] = useState<Node[] | null>(null)
  const [baseError, setBaseError] = useState<ForkErrorInfo | null>(null)
  const [showAll, setShowAll] = useState(false)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [everything, setEverything] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [estimate, setEstimate] = useState<ForkEstimate | null>(null)
  const [estimating, setEstimating] = useState(true)
  const [estimateError, setEstimateError] = useState<ForkErrorInfo | null>(null)
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<ForkErrorInfo | null>(null)
  const [fork, setFork] = useState<Fork | null>(null)
  const [estimator] = useState(() => new ForkEstimator(body => forksApi.estimate(body)))
  const token = useRef(createForkToken())
  const alive = useRef(true)

  useEffect(() => {
    alive.current = true
    return () => { alive.current = false }
  }, [])

  const loadBase = useCallback(async () => {
    setBaseError(null)
    try {
      const items = await forksApi.preview(entityType, entityId)
      if (alive.current) setBase(items)
    } catch (e) {
      if (alive.current) setBaseError(forkEstimateError((e as { response?: { status: number } }).response?.status ?? 0))
    }
  }, [entityType, entityId])

  useEffect(() => { loadBase() }, [loadBase])

  useEffect(() => {
    let on = true
    setEstimating(true)
    setEstimateError(null)
    const body = { ...forkRequestBody(entityType, entityId, everything ? new Set<string>() : selected), everything }
    estimator.request(body).then(result => {
      if (!on || result === "stale") return
      setEstimate(result)
      setEstimating(false)
    }).catch(e => {
      if (!on) return
      setEstimate(null)
      setEstimating(false)
      setEstimateError(forkEstimateError(e?.response?.status))
    })
    return () => { on = false; estimator.cancel() }
  }, [entityType, entityId, selected, everything, attempt, estimator])

  const changed = () => { token.current = createForkToken(); setEstimating(true); setCreateError(null) }
  const pick: Pick = {
    always: new Set([forkNodeKey({ type: entityType, id: entityId }), ...(base ?? []).map(forkNodeKey)]),
    selected, everything,
    toggle: node => { changed(); setSelected(s => forkToggle(s, node)) },
  }
  const gate = forkLaunchGate(estimating, estimate)

  const launch = async () => {
    if (creating || gate.disabled) return
    setCreating(true)
    setCreateError(null)
    const body = { ...forkCreateBody(entityType, entityId, token.current, everything ? new Set<string>() : selected), everything }
    let created: Fork
    try {
      created = await forksApi.create(body)
    } catch (e) {
      const r = (e as { response?: { status: number; data?: { detail?: unknown } } }).response
      if (alive.current) { setCreateError(forkCreateError(r?.status ?? 0, r?.data?.detail)); setCreating(false) }
      return
    }
    setFork(created)
    setCreating(false)
    watchFork(created.id, id => forksApi.get(id), f => { if (alive.current) setFork(f) })
      .then(done => { if (done) qc.invalidateQueries() })
  }

  const again = () => { token.current = createForkToken(); setFork(null); setAttempt(a => a + 1) }
  const title = sourceTitle
    ? t("forks.branchOf", { type: typeRu[entityType] ?? entityType, title: sourceTitle })
    : t("forks.dialogTitle")
  const records = (n: number) => t(pluralKey("forks.record", n), { n })
  const over = estimate && !estimate.fits ? forkExceeded(estimate) : null
  const total = estimating ? t("forks.totalCounting")
    : !estimate ? null
    : over?.records ? t("forks.totalRecords", { records: records(estimate.records) })
    : t("forks.total", {
        records: records(estimate.records),
        files: estimate.files === 0 ? t("forks.filesNone")
          : `${t(pluralKey("forks.file", estimate.files), { n: estimate.files })}, ${formatBytes(estimate.bytes)}`,
      })
  const shown = showAll ? base ?? [] : (base ?? []).slice(0, FIRST_SHOWN)
  const hidden = (base?.length ?? 0) - shown.length

  let body: React.ReactNode
  if (!fork) {
    body = (
      <>
        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13, color: v2.t2, cursor: "pointer" }}>
          <input type="checkbox" checked={everything} onChange={e => { changed(); setEverything(e.target.checked) }}
            style={{ width: 16, height: 16, flexShrink: 0, accentColor: v2.teal }} />
          {t("forks.everything")}
        </label>
        {baseError ? (
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Problem>{t(baseError.key, baseError.vars)}</Problem>
            <Act onClick={loadBase}>{t("forks.retry")}</Act>
          </div>
        ) : !base ? (
          <div style={{ fontSize: 13, color: v2.t3 }}>{t("forks.loading")}</div>
        ) : base.length === 0 ? (
          <div style={{ fontSize: 13, color: v2.t3 }}>{t("forks.noExtraRecords")}</div>
        ) : (
          <div>
            <div style={{ fontSize: 12, color: v2.t3, marginBottom: 4 }}>{t("forks.included", { records: records(base.length) })}</div>
            <div data-testid="fork-list" style={{ maxHeight: "38vh", overflowY: "auto", background: v2.surf2, border: `1px solid ${v2.bd}`, borderRadius: 10, padding: "4px 8px" }}>
              {shown.map(node => <Row key={forkNodeKey(node)} node={node} depth={0} path={new Set()} pick={pick} />)}
              {hidden > 0 && <Act onClick={() => setShowAll(true)}>{t("forks.showMore", { n: hidden })}</Act>}
            </div>
          </div>
        )}
        <div aria-live="polite" style={{ display: "flex", flexDirection: "column", gap: 6, borderTop: `1px solid ${v2.bd}`, paddingTop: 12 }}>
          {total && <div style={{ fontSize: 14, fontWeight: 600, color: v2.t1 }}>{total}</div>}
          {over?.records && <Problem>{t("forks.overRecords", { max: over.records.max })}</Problem>}
          {over?.bytes && <Problem>{t("forks.overBytes", { max: formatBytes(over.bytes.max) })}</Problem>}
          {estimateError && (
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Problem>{t(estimateError.key, estimateError.vars)}</Problem>
              <Act onClick={() => setAttempt(a => a + 1)}>{t("forks.retry")}</Act>
            </div>
          )}
          {createError && <Problem>{t(createError.key, createError.vars)}</Problem>}
        </div>
        <div className="cf-btns" style={{ marginTop: 4 }}>
          <Act onClick={onClose}>{t("actions.cancel")}</Act>
          <Act main disabled={gate.disabled || creating} onClick={launch}>{t("forks.launch")}</Act>
        </div>
      </>
    )
  } else if (fork.state === "copying") {
    body = (
      <>
        <div style={{ fontSize: 14, color: v2.t1 }}>{t("forks.progress", { done: fork.done_items, total: fork.total_items })}</div>
        <PercentBar label="" value={forkProgress(fork).percent} color={v2.teal} />
        <div style={{ fontSize: 12, color: v2.t3 }}>
          {t("forks.copyingNote")} <a href={`/forks/${fork.id}`} style={{ color: v2.teal }}>{t("forks.openForkPage")}</a>
        </div>
        <div className="cf-btns" style={{ marginTop: 4 }}>
          <Act onClick={() => { forksApi.cancel(fork.id).catch(() => {}) }}>{t("forks.cancel")}</Act>
          <Act main onClick={onClose}>{t("forks.close")}</Act>
        </div>
      </>
    )
  } else if (fork.state === "ready") {
    body = (
      <>
        <div style={{ fontSize: 15, fontWeight: 600, color: v2.teal }}>{t("forks.done")}</div>
        <div style={{ fontSize: 13, color: v2.t2 }}>{t("forks.doneDesc")}</div>
        <div className="cf-btns" style={{ marginTop: 4 }}>
          <Act onClick={onClose}>{t("forks.close")}</Act>
          {fork.root_type && fork.root_id && (
            <Act main onClick={() => { router.push(safeEntityHref(fork.root_type!, fork.root_id!)); onClose() }}>{t("forks.openCopy")}</Act>
          )}
        </div>
      </>
    )
  } else {
    body = (
      <>
        {fork.state === "failed"
          ? <Problem>{t("forks.pageFailed", { error: fork.error ?? t("forks.errorGeneric") })}</Problem>
          : <div style={{ fontSize: 14, color: v2.t1 }}>{t("forks.pageCancelled")}</div>}
        <div className="cf-btns" style={{ marginTop: 4 }}>
          <Act onClick={onClose}>{t("forks.close")}</Act>
          <Act onClick={again}>{t("forks.retry")}</Act>
        </div>
      </>
    )
  }

  return (
    <Modal open onClose={onClose} title={title} size="md" compact meridian
      icon={<span aria-hidden style={{ width: 38, height: 38, flexShrink: 0, borderRadius: 12, display: "flex", alignItems: "center", justifyContent: "center", background: `${v2.teal}1f`, border: `1px solid ${v2.teal}40` }}><GitBranch size={18} color={v2.teal} /></span>}>
      <div className="fk" style={{ display: "flex", flexDirection: "column", gap: 14, fontFamily: v2.fontSans, ["--cf" as string]: v2.teal }}>
        <style>{CONFIRM_CSS + ".fk .cf-btn:disabled{opacity:.4;cursor:not-allowed;filter:none}"}</style>
        {body}
      </div>
    </Modal>
  )
}
