"use client"
// Назначения, у которых нет карточки: ждущие связей и те, чьих записей в этой ленте нет.
import { useState } from "react"
import Link from "next/link"
import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { api, feedApi } from "@/lib/api"
import { useT } from "@/lib/i18n/useT"
import { useTypeRu } from "@/lib/i18n/useTypeRu"
import { pluralKey } from "@/lib/i18n/ru-plural"
import { useStore } from "@/lib/store"
import { scopeKey, type FeedScope } from "@/lib/feed-scope"
import { plain, type AssignmentBucket, type AssignmentItem, type AssignmentsPage } from "@/lib/feed-groups"
import { safeEntityHref } from "@/lib/entity-routes"
import { parseEntityDate } from "@/lib/theme"
import { formatFeedTime } from "@/lib/feed-time"

function Row({ item }: { item: AssignmentItem }) {
  const t = useT()
  const typeRu = useTypeRu() as Record<string, string>
  const locale = useStore(s => s.locale) as string | undefined
  const qc = useQueryClient()
  const remove = useMutation({
    mutationFn: () => api.delete(`/api/v1/personal-cores/${item.entity_type}/${item.entity_id}`),
    onSuccess: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["feed"] }),
        qc.invalidateQueries({ queryKey: ["personal-core", item.entity_type, item.entity_id] }),
      ])
    },
  })
  const date = parseEntityDate(item.assigned_at)
  const typeLabel = typeRu[item.entity_type] ?? item.entity_type
  return (
    <li className="mf-asg-row">
      <span className="mf-asg-main">
        {item.accessible ? (
          <Link href={safeEntityHref(item.entity_type, item.entity_id)} className="mf-asg-name">
            {item.title || plain(item.preview) || typeLabel}
          </Link>
        ) : (
          <span className="mf-asg-name">{t("myAssemblies.unavailable")}</span>
        )}
        <span className="mf-asg-meta">
          {typeLabel}{date ? ` · ${t("myAssemblies.assigned", { when: formatFeedTime(date, new Date(), locale) })}` : ""}
        </span>
      </span>
      <button type="button" className="mf-asg-btn" disabled={remove.isPending} onClick={() => remove.mutate()}>
        {t("myAssemblies.remove")}
      </button>
      {remove.isError && <span role="alert" className="mf-core-alert">{t("myAssemblies.removeError")}</span>}
    </li>
  )
}

function AssignmentList({ scope, bucket }: { scope: FeedScope; bucket: AssignmentBucket }) {
  const t = useT()
  // Ключ начинается с "feed": обновления ленты обновляют и списки.
  const q = useInfiniteQuery({
    queryKey: ["feed", "assignments", scopeKey(scope), bucket],
    initialPageParam: 1,
    queryFn: ({ pageParam }): Promise<AssignmentsPage> =>
      feedApi.assignments(scope.type === "public" ? null : scope.labId, bucket, pageParam),
    getNextPageParam: (last: AssignmentsPage) => (last.page < last.total_pages ? last.page + 1 : undefined),
  })
  const items = q.data?.pages.flatMap(p => p.items) ?? []
  return (
    <>
      <ul className="mf-asg-list">
        {items.map(item => <Row key={`${item.entity_type}:${item.entity_id}`} item={item} />)}
      </ul>
      {q.isError && (
        <div role="alert" className="mf-core-alert">
          {t("myAssemblies.loadError")}{" "}
          <button type="button" className="mf-asg-btn" onClick={() => q.refetch()}>{t("myAssemblies.retry")}</button>
        </div>
      )}
      {q.hasNextPage && (
        <button type="button" className="mf-asg-btn" disabled={q.isFetchingNextPage} onClick={() => q.fetchNextPage()}>
          {t("myAssemblies.more")}
        </button>
      )}
    </>
  )
}

export function MyAssemblies({ scope, waiting, outside }: { scope: FeedScope; waiting: number; outside: number }) {
  const t = useT()
  const [open, setOpen] = useState(false)
  if (waiting === 0 && outside === 0) return null
  return (
    <div className="mf-asg">
      {waiting > 0 && (
        <section>
          <h3 className="mf-asg-h">{t("myAssemblies.waitingTitle", { n: waiting })}</h3>
          <p className="mf-asg-hint">{t("myAssemblies.waitingHint")}</p>
          <AssignmentList scope={scope} bucket="waiting" />
        </section>
      )}
      {outside > 0 && (
        <section>
          <button type="button" className="mf-link" aria-expanded={open} onClick={() => setOpen(v => !v)}>
            {t(pluralKey("myAssemblies.outside", outside), { n: outside })}
          </button>
          {open && <AssignmentList scope={scope} bucket="outside" />}
        </section>
      )}
    </div>
  )
}
