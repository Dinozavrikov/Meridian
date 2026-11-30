"use client"
import { useQuery } from "@tanstack/react-query"
import Link from "next/link"
import { ArrowLeft } from "lucide-react"
import { Header } from "@/components/layout/header"
import { PageShell, PageContent } from "@/components/layout/page-shell"
import { feedApi } from "@/lib/api"
import { useT } from "@/lib/i18n/useT"
import { theme } from "@/lib/theme"
import { safeEntityHref } from "@/lib/entity-routes"
import { FeedGroupCard } from "@/components/feed/feed-group-card"
import { api } from "@/lib/api"
import { FeedStyles } from "@/components/feed/feed-styles"
import { DiscussionPanel } from "@/components/discussion/discussion-panel"
import type { FeedGroup } from "@/lib/feed-groups"

/** Страница обсуждения записи: карточка записи целиком (текст, все связи и заметки), под ней обсуждение.
 *  initialGroup: группа, отрисованная на сервере (анонимный запрос, только публичная запись). Она нужна,
 *  чтобы текст записи был в HTML для поисковиков; для человека считается устаревшей и сразу обновляется. */
export function DiscussionClient({ type, id, initialGroup }: { type: string; id: string; initialGroup: FeedGroup | null }) {
  const entityId = Number(id)
  const t = useT()

  const { data: group, isLoading, dataUpdatedAt } = useQuery({
    queryKey: ["feed", "group-entity", type, entityId],   // под префиксом "feed": новый комментарий обновляет и счетчик
    queryFn: () => feedApi.groupEntity(type, entityId),
    retry: false,
    initialData: initialGroup ?? undefined,
    initialDataUpdatedAt: 0,   // серверные данные анонимные: показать сразу, но тут же перезапросить с правами человека
  })
  // initialGroup отрисован анонимно (сервером). Пока не пришел ответ группы с правами зрителя,
  // действия по этим данным ни у ядра, ни у участников не показываются. Текст записи остается видимым.
  const viewerReady = dataUpdatedAt > 0   // серверные начальные данные помечены временем 0
  const owner = group?.core?.author_username as string | undefined
  const { data: pcState } = useQuery({
    queryKey: ["personal-core", type, entityId],
    queryFn: () => api.get(`/api/v1/personal-cores/${type}/${entityId}`).then(r => r.data),
    retry: false,
  })

  return (
    <PageShell>
      <Header titleKey="page.discussion.title" />
      <PageContent>
        <FeedStyles />
        <div style={{ maxWidth: 760, margin: "0 auto", width: "100%" }}>
          <Link href="/feed" style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12.5, color: theme.tx3, marginBottom: 18 }}>
            <ArrowLeft size={13} /> {t("discussion.backToFeed")}
          </Link>

          {isLoading ? (
            <div style={{ height: 140, borderRadius: 14, background: theme.bg1, border: `1px solid ${theme.ln1}`, marginBottom: 22 }} />
          ) : group ? (
            <>
               <FeedGroupCard group={group} full context="page" viewerReady={viewerReady}
                 coreState={pcState ? { isPersonalCore: pcState.is_personal_core, hasLinks: group.core?.has_links } : null} />
               <DiscussionPanel type={type} entityId={entityId} ownerUsername={owner} notesHref={safeEntityHref(type, entityId)} inLab={!!group.core?.lab_id} />
             </>
          ) : (
            <div style={{ fontSize: 13, color: theme.tx4, marginBottom: 22 }}>{t("discussion.notFound")}</div>
          )}
        </div>
      </PageContent>
    </PageShell>
  )
}
