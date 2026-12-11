import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../shared/api/client'
import { type EntityId, type Page } from '../../shared/api/types'

export type NotificationKind = 'waitlist_promoted' | 'waitlist_closed'

/** 合同 16.2 `NotificationView` 的 HTTP 表示；时间带时区，按浏览器时区显示。 */
export interface NotificationView {
  id: EntityId
  memberId: EntityId
  sessionId: EntityId | null
  kind: NotificationKind
  title: string
  body: string
  createdAt: string
  readAt: string | null
}

/** 合同 16.2 `NotificationReadResultView`：全部已读的实际更新数与本次操作的已读时刻。 */
export interface NotificationReadResult {
  memberId: EntityId
  updatedCount: number
  readAt: string
}

/** 列表参数；unreadOnly 只在「未读」页签为 true，其余情况不带该键。 */
export interface NotificationListParams {
  page: number
  pageSize: number
  unreadOnly?: true
}

export function createNotificationApi(client: ApiClient) {
  return {
    /** 列表读取的 signal 是 TanStack Query 给的中止信号：查询键变化或离开页面时，旧请求不再占着连接。 */
    listNotifications: (params: NotificationListParams, signal?: AbortSignal) =>
      client.request<Page<NotificationView>>({ method: 'GET', url: '/notifications', params, signal }),
    /** 单条已读命令：幂等，重复标记返回当前结果；不接取消信号，离开页面后结果仍要反映到重取的列表。 */
    markRead: (notificationId: EntityId) =>
      client.request<NotificationView>({ method: 'POST', url: `/notifications/${notificationId}/read` }),
    /** 全部已读命令：返回后端实际更新数（没有未读时为 0）。 */
    markAllRead: () =>
      client.request<NotificationReadResult>({ method: 'POST', url: '/notifications/read-all' }),
  }
}

export type NotificationApi = ReturnType<typeof createNotificationApi>
export const notificationApiKey: InjectionKey<NotificationApi> = Symbol('notificationApi')

export function useNotificationApi(): NotificationApi {
  const api = inject(notificationApiKey)
  if (!api) throw new Error('通知 API 尚未装配')
  return api
}
