"use client"
import { useState } from "react"
import Link from "next/link"
import { useParams } from "next/navigation"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { GitBranch } from "lucide-react"
import { Header } from "@/components/layout/header"
import { PageShell, PageContent } from "@/components/layout/page-shell"
import { ForkUpdatesView, type BulkAction } from "@/components/forks/ForkUpdatesView"
import { forksApi, type ForkNode } from "@/lib/api"
import { forkRootHref } from "@/lib/forks"
import { useT } from "@/lib/i18n/useT"
import { theme } from "@/lib/theme"

function errorKey(e: unknown): string {
  const code = (e as { response?: { data?: { detail?: { code?: string } } } } | null)?.response?.data?.detail?.code
  if (code === "closed") return "forks.updates.closedError"
  if (code === "too_large") return "forks.updates.tooLarge"
  if (code === "not_found") return "forks.updates.gone"
  return "forks.updates.failed"
}

export default function ForkUpdatesPage() {
  const t = useT()
  const qc = useQueryClient()
  const { id } = useParams<{ id: string }>()
  const forkId = Number(id)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const q = useQuery({
    queryKey: ["forks", "updates", forkId],
    queryFn: () => forksApi.updates(forkId),
    enabled: Number.isFinite(forkId),
    retry: false,
  })

  const run = async (action: string, n: ForkNode, call: (id: number, n: ForkNode) => Promise<unknown>) => {
    setBusy(`${action}:${n.type}:${n.id}`); setError(null)
    try {
      await call(forkId, n)
    } catch (e) {
      setError(t(errorKey(e)))
    } finally {
      setBusy(null)
      qc.invalidateQueries({ queryKey: ["forks", "updates", forkId] })
      qc.invalidateQueries({ queryKey: ["forks", "origin"] })
      qc.invalidateQueries({ queryKey: ["notifications"] })
    }
  }

  const calls: Record<BulkAction, (id: number, n: ForkNode) => Promise<unknown>> = {
    accept: forksApi.updateAccept, keep: forksApi.updateKeep, add: forksApi.updateAdd, dismiss: forksApi.updateDismiss,
  }
  // по одному, подряд: добавление опирается на уже добавленные записи; что не прошло, остается в списке
  const runMany = async (action: BulkAction, nodes: ForkNode[]) => {
    setBusy(`${action}:bulk`); setError(null)
    let failed = 0
    let lastKey = "forks.updates.failed"
    for (const n of nodes) {
      try { await calls[action](forkId, n) } catch (e) { failed += 1; lastKey = errorKey(e) }
    }
    if (failed === nodes.length && failed > 0) setError(t(lastKey))
    else if (failed > 0) setError(t("forks.updates.partial", { done: nodes.length - failed, total: nodes.length }))
    setBusy(null)
    qc.invalidateQueries({ queryKey: ["forks", "updates", forkId] })
    qc.invalidateQueries({ queryKey: ["forks", "origin"] })
    qc.invalidateQueries({ queryKey: ["notifications"] })
  }

  const data = q.data
  return (
    <PageShell>
      <Header title={t("forks.updates.title")} icon={<GitBranch size={16} />} />
      <PageContent>
        <div style={{ display: "flex", flexDirection: "column", gap: 14, paddingTop: 20, maxWidth: 760 }}>
          {q.isError && <div role="alert" style={{ color: theme.tx2 }}>{t("forks.pageNotFound")}</div>}
          {q.isLoading && <div style={{ color: theme.tx3 }}>{t("forks.updates.loading")}</div>}
          {data && (
            <>
              <div style={{ display: "flex", gap: 12, alignItems: "baseline", flexWrap: "wrap" }}>
                <span style={{ fontSize: 15, fontWeight: 600, color: theme.tx1, overflowWrap: "anywhere" }}>{data.title}</span>
                <Link href={forkRootHref(data.root_type, data.root_id)} style={{ color: theme.accent, fontSize: 13 }}>{t("forks.updates.back")}</Link>
              </div>
              <ForkUpdatesView
                data={data} busy={busy} error={error}
                onAccept={n => run("accept", n, forksApi.updateAccept)}
                onKeep={n => run("keep", n, forksApi.updateKeep)}
                onAdd={n => run("add", n, forksApi.updateAdd)}
                onDismiss={n => run("dismiss", n, forksApi.updateDismiss)}
                onBulk={runMany}
              />
            </>
          )}
        </div>
      </PageContent>
    </PageShell>
  )
}
