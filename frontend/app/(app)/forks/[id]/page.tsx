"use client"
import { useEffect, useState, useCallback, useRef } from "react"
import { useParams, useRouter } from "next/navigation"
import { Header } from "@/components/layout/header"
import { PageShell, PageContent } from "@/components/layout/page-shell"
import { forksApi, Fork } from "@/lib/api"
import { useT } from "@/lib/i18n/useT"
import { isFinalForkState, forkProgress, forkListQueryKey } from "@/lib/forks"
import { useQueryClient } from "@tanstack/react-query"
import { safeEntityHref } from "@/lib/entity-routes"
import { Button } from "@/components/ui/button"
import { PercentBar } from "@/components/ui/percent-bar"
import { RefreshCw, Link as LinkIcon, X, CheckCircle, AlertCircle, Clock } from "lucide-react"

const POLL_INTERVAL_MS = 2000

export default function ForkPage() {
  const t = useT()
  const router = useRouter()
  const { id } = useParams<{ id: string }>()
  const forkId = Number(id)
  const [fork, setFork] = useState<Fork | null>(null)
  const [loading, setLoading] = useState(true)
  const [notFound, setNotFound] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const qc = useQueryClient()

  const stopPolling = useCallback(() => {
    if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null }
  }, [])

  const load = useCallback(async () => {
    if (!id) return
    try {
      const f = await forksApi.get(forkId)
      setFork(f)
      if (isFinalForkState(f.state)) stopPolling()
    } catch (err: any) {
      if (err.response?.status === 404) {
        setNotFound(true)
      } else {
        setError(t("forks.errorGeneric"))
      }
      stopPolling()
    } finally {
      setLoading(false)
    }
  }, [id, forkId, stopPolling, t])

  useEffect(() => {
    load()
    if (!isFinalForkState(fork?.state ?? "copying")) {
      pollRef.current = setInterval(load, POLL_INTERVAL_MS)
    }
    return () => stopPolling()
  }, [load, fork?.state, stopPolling])

  useEffect(() => {
    if (fork?.state === "ready" && pollRef.current) stopPolling()
    if (fork?.state === "ready") {
      const key = forkListQueryKey(fork.source_type)
      if (key) qc.invalidateQueries({ queryKey: key })
    }
  }, [fork?.state, stopPolling, qc])

  if (notFound) {
    return (
      <PageShell>
        <Header         title={t("forks.pageTitle", { id: forkId })} icon={<X size={16} />} />
        <PageContent>
          <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 12, paddingTop: 40, color: "#c0c0d8" }}>
            <AlertCircle size={30} />
            <h2 style={{ fontSize: 18, fontWeight: 600, color: "#e0e0e0", margin: 0 }}>{t("forks.pageNotFound")}</h2>
            <Button onClick={() => router.back()}>{t("actions.cancel")}</Button>
          </div>
        </PageContent>
      </PageShell>
    )
  }

  if (loading || !fork) {
    return (
      <PageShell>
        <Header         title={t("forks.pageTitle", { id: forkId })} icon={<Clock size={16} />} />
        <PageContent>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "center", paddingTop: 40, color: "#9696aa" }}>
            {t("forks.estimateCalculating")}
          </div>
        </PageContent>
      </PageShell>
    )
  }

  const progress = forkProgress(fork)
  const rootLink = fork.root_type && fork.root_id ? safeEntityHref(fork.root_type, fork.root_id) : null

  return (
    <PageShell>
      <Header title={t("forks.pageTitle", { id: fork.id })} icon={<RefreshCw size={16} />} />
      <PageContent>
        <div style={{ display: "flex", flexDirection: "column", gap: 14, paddingTop: 20 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <span style={{ fontSize: 11, color: "#9696aa", textTransform: "uppercase", letterSpacing: "0.1em" }}>
              {fork.state === "copying" ? t("forks.stepCopying") : fork.state}
            </span>
            {fork.state === "ready" && <span style={{ fontSize: 11, color: "#27AE60" }}>готово</span>}
            {fork.state === "failed" && <span style={{ fontSize: 11, color: "#E74C3C" }}>ошибка</span>}
            {fork.state === "cancelled" && <span style={{ fontSize: 11, color: "#9696aa" }}>отменено</span>}
          </div>

          {fork.state === "copying" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <div style={{ fontSize: 13, color: "#c0c0d8" }}>{t("forks.progress", { done: fork.done_items, total: fork.total_items })}</div>
              <PercentBar label="" value={progress.percent} color="#4A90D9" />
              <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
                <Button variant="danger" onClick={async () => {
                  await forksApi.cancel(fork.id)
                  stopPolling()
                  setFork(f => f ? { ...f, state: "cancelled" as const } : null)
                }}>{t("forks.cancel")}</Button>
              </div>
            </div>
          )}

          {fork.state === "ready" && rootLink && (
            <>
              <div style={{ display: "flex", alignItems: "center", gap: 8, color: "#27AE60" }}>
                <CheckCircle size={16} color="#27AE60" />
                <span style={{ fontWeight: 600, color: "#e0e0e0" }}>{t("forks.done")}</span>
              </div>
              <div style={{ fontSize: 13, color: "#c0c0d8", marginTop: 6 }}>{t("forks.doneDesc")}</div>
              <div style={{ marginTop: 14, display: "flex", gap: 8 }}>
                <a href={rootLink} style={{ display: "flex", alignItems: "center", gap: 6, color: "#4A90D9", textDecoration: "underline", fontSize: 13 }}>
                  <LinkIcon size={14} /> {t("forks.openCopy")}
                </a>
              </div>
            </>
          )}

          {fork.state === "failed" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 8, padding: "12px 16px", borderRadius: 8, border: "1px solid #E74C3C33", background: "#E74C3C0d", color: "#E74C3C", fontSize: 13 }}>
              <AlertCircle size={16} />
              <div>{t("forks.pageFailed", { error: fork.error ?? t("forks.errorGeneric") })}</div>
            </div>
          )}

          {fork.state === "cancelled" && (
            <div style={{ fontSize: 13, color: "#c0c0d8" }}>{t("forks.pageCancelled")}</div>
          )}
        </div>
      </PageContent>
    </PageShell>
  )
}
