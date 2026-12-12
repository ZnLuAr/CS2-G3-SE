import { describe, expect, it, vi } from 'vitest'
import type { ApiClient } from '../../src/shared/api/client'
import {
  createNotificationApi, type NotificationView,
} from '../../src/features/notifications/api'
import {
  parseNotificationQuery, toNotificationLocationQuery, toNotificationParams,
} from '../../src/features/notifications/listQuery'

const VIEW: NotificationView = {
  id: '9007199254740993', memberId: '7', sessionId: '31', kind: 'waitlist_promoted',
  title: '候补递补', body: '您候补的课次已有空位。', createdAt: '2026-10-19T02:00:00Z', readAt: null,
}

describe('通知 API 适配', () => {
  it('列表请求把分页与未读筛选作为查询参数发送到 /notifications，unreadOnly 只在未读页签携带', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 20 })
    const api = createNotificationApi({ request } as unknown as ApiClient)
    await api.listNotifications({ page: 2, pageSize: 50 })
    expect(request).toHaveBeenCalledWith({
      method: 'GET', url: '/notifications', params: { page: 2, pageSize: 50 },
    })
    await api.listNotifications({ page: 1, pageSize: 1, unreadOnly: true })
    expect(request).toHaveBeenLastCalledWith({
      method: 'GET', url: '/notifications', params: { page: 1, pageSize: 1, unreadOnly: true },
    })
  })

  it('列表请求带上调用方给的取消信号，缺省时不带', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 20 })
    const api = createNotificationApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    await api.listNotifications({ page: 1, pageSize: 20 }, controller.signal)
    expect(request.mock.calls[0]![0].signal).toBe(controller.signal)
    await api.listNotifications({ page: 1, pageSize: 20 })
    expect(request.mock.calls[1]![0].signal).toBeUndefined()
  })

  it('单条已读 POST 到 /notifications/{id}/read，路径用十进制字符串编号，不接取消信号', async () => {
    const request = vi.fn().mockResolvedValue(VIEW)
    const api = createNotificationApi({ request } as unknown as ApiClient)
    await api.markRead('9007199254740993')
    expect(request).toHaveBeenCalledWith({ method: 'POST', url: '/notifications/9007199254740993/read' })
  })

  it('全部已读 POST 到 /notifications/read-all', async () => {
    const request = vi.fn().mockResolvedValue({ memberId: '7', updatedCount: 3, readAt: '2026-10-19T02:00:00Z' })
    const api = createNotificationApi({ request } as unknown as ApiClient)
    await api.markAllRead()
    expect(request).toHaveBeenCalledWith({ method: 'POST', url: '/notifications/read-all' })
  })
})

describe('页签、分页与地址栏互转', () => {
  it('缺省或无效的地址栏参数静默回落到默认值', () => {
    expect(parseNotificationQuery({})).toEqual({ tab: 'all', page: 1, pageSize: 20 })
    expect(parseNotificationQuery({ tab: 'weird', page: '0', pageSize: '30' }))
      .toEqual({ tab: 'all', page: 1, pageSize: 20 })
    expect(parseNotificationQuery({ tab: ['unread', 'all'], page: 'x' }))
      .toEqual({ tab: 'all', page: 1, pageSize: 20 })
    expect(parseNotificationQuery({ tab: 'unread', page: '3', pageSize: '100' }))
      .toEqual({ tab: 'unread', page: 3, pageSize: 100 })
  })

  it('写回地址栏时省略默认值；转接口参数时未读页签才带 unreadOnly=true', () => {
    const defaults = parseNotificationQuery({})
    expect(toNotificationLocationQuery(defaults)).toEqual({})
    expect(toNotificationParams(defaults)).toEqual({ page: 1, pageSize: 20 })
    const unread = parseNotificationQuery({ tab: 'unread', page: '2', pageSize: '50' })
    expect(toNotificationLocationQuery(unread)).toEqual({ tab: 'unread', page: '2', pageSize: '50' })
    expect(toNotificationParams(unread)).toEqual({ page: 2, pageSize: 50, unreadOnly: true })
  })
})
