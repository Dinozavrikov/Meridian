import { useQuery } from "@tanstack/react-query"
import { api } from "@/lib/api"

export interface NotificationItem {
  kind: string
  key: string
  entity_type: string
  entity_id: number
  title: string
  count: number
  at: string | null
  payload: Record<string, unknown>
}

export interface NotificationGroup {
  kind: string
  count: number
  items: NotificationItem[]
}

export interface NotificationCount {
  total: number
  kinds: Record<string, number>
}

/** Общий счетчик центра: поллинг раз в 30 секунд, как у остальных счетчиков шапки. */
export function useNotificationCount() {
  const { data } = useQuery<NotificationCount>({
    queryKey: ["notifications", "count"],
    queryFn: () => api.get("/api/v1/notifications/count").then(r => r.data),
    refetchInterval: 30_000,
    refetchOnWindowFocus: true,
  })
  return { total: data?.total ?? 0, kinds: data?.kinds ?? {} }
}

/** Список по видам грузится только пока колокольчик открыт. */
export function useNotificationGroups(enabled: boolean) {
  const { data, isLoading } = useQuery<{ groups: NotificationGroup[] }>({
    queryKey: ["notifications", "list"],
    queryFn: () => api.get("/api/v1/notifications").then(r => r.data),
    enabled,
    refetchInterval: enabled ? 30_000 : false,
  })
  return { groups: data?.groups ?? [], isLoading }
}
