import type { LocationQuery, LocationQueryRaw } from 'vue-router'

/** 每页条数选项，与会员列表一致。 */
export const PAGE_SIZES: readonly number[] = [20, 50, 100]

/** 列表页的页签与分页状态，与地址栏查询参数一一对应。 */
export interface NotificationListQuery {
  /** all：全部通知；unread：只看未读（接口带 unreadOnly=true）。 */
  tab: 'all' | 'unread'
  page: number
  pageSize: number
}

function text(query: LocationQuery, key: string): string {
  const value = query[key]
  return typeof value === 'string' ? value : ''
}

/** 读取地址栏里的页签与分页；无效值静默回落到默认值，不报错、不发请求。 */
export function parseNotificationQuery(query: LocationQuery): NotificationListQuery {
  const page = Number(text(query, 'page'))
  const size = Number(text(query, 'pageSize'))
  const tab = text(query, 'tab')
  return {
    tab: tab === 'unread' ? 'unread' : 'all',
    page: Number.isInteger(page) && page >= 1 ? page : 1,
    pageSize: PAGE_SIZES.includes(size) ? size : 20,
  }
}

/** 把页签与分页写回地址栏；默认值不带参数。 */
export function toNotificationLocationQuery(query: NotificationListQuery): LocationQueryRaw {
  const result: LocationQueryRaw = {}
  if (query.tab !== 'all') result.tab = query.tab
  if (query.page !== 1) result.page = String(query.page)
  if (query.pageSize !== 20) result.pageSize = String(query.pageSize)
  return result
}

/** 转为列表接口参数：未读页签才带 unreadOnly=true。 */
export function toNotificationParams(query: NotificationListQuery): { page: number; pageSize: number; unreadOnly?: true } {
  return {
    page: query.page,
    pageSize: query.pageSize,
    ...(query.tab === 'unread' ? { unreadOnly: true as const } : {}),
  }
}
