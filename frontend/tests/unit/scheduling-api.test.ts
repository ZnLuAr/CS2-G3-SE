import { describe, expect, it, vi } from 'vitest'
import type { ApiClient } from '../../src/shared/api/client'
import { ApiError } from '../../src/shared/api/errors'
import {
  createSchedulingApi, isCoachOptionPage, isCourseTemplatePage, isRoomOptionPage, isSessionCancelInput, isSessionCreateInput,
  isZonedIsoTime, type CourseTemplateView, type SessionCreateInput,
} from '../../src/features/courses/scheduling/api'

const REQUEST_ID = '550e8400-e29b-41d4-a716-446655440000'
const STAMP = '2026-11-21T06:30:00Z'

// 起止时间输入 2099-01-05 10:00（浏览器时区 UTC+8），提交时换算成 UTC：长度 24，带时区标记。
const INPUT: SessionCreateInput = {
  courseId: '21', coachId: '13', roomId: '4', startsAt: '2099-01-05T02:00:00.000Z', endsAt: '2099-01-05T03:00:00.000Z',
}

function template(overrides: Record<string, unknown> = {}): CourseTemplateView {
  return {
    id: '21', name: '体态评估体验课', description: null, kind: 'private', durationMinutes: 60, isActive: true,
    createdAt: STAMP, updatedAt: STAMP, ...overrides,
  }
}

const coach = () => ({ id: '13', name: '李教练', isActive: true, createdAt: STAMP, updatedAt: STAMP })
const room = () => ({ id: '4', name: '私教室 B', location: '2 层东区', isActive: true, createdAt: STAMP, updatedAt: STAMP })

function apiWith(request: ReturnType<typeof vi.fn>) {
  return { request, api: createSchedulingApi({ request } as unknown as ApiClient) }
}

describe('排课 API 适配', () => {
  it('创建课次：POST /sessions，请求体是输入加请求编号，起止时间是带时区的 ISO 8601 字符串', async () => {
    const request = vi.fn().mockResolvedValue({})
    const { api } = apiWith(request)
    await api.createSession(INPUT, REQUEST_ID)
    expect(request).toHaveBeenCalledWith({ method: 'POST', url: '/sessions', data: { ...INPUT, requestId: REQUEST_ID } })
    const body = request.mock.calls[0]![0].data as Record<string, unknown>
    expect(body.startsAt).toBe('2099-01-05T02:00:00.000Z')
    expect(body.endsAt).toBe('2099-01-05T03:00:00.000Z')
    expect((body.startsAt as string).length).toBeLessThanOrEqual(35)
    expect((body.endsAt as string).length).toBeLessThanOrEqual(35)
  })

  it('候选列表：课程模板、教练、场地都只取启用记录，一页 100 条，带中止信号', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 100 })
    const { api } = apiWith(request)
    const controller = new AbortController()
    await api.listCourseTemplates(controller.signal)
    await api.listCoaches(controller.signal)
    await api.listRooms(controller.signal)
    expect(request.mock.calls.map(call => call[0])).toEqual([
      { method: 'GET', url: '/courses', params: { isActive: true, pageSize: 100 }, signal: controller.signal },
      { method: 'GET', url: '/coaches', params: { isActive: true, pageSize: 100 }, signal: controller.signal },
      { method: 'GET', url: '/rooms', params: { isActive: true, pageSize: 100 }, signal: controller.signal },
    ])
  })

  it('按请求编号核实：GET /sessions/by-request/{请求编号}，路径里就是请求编号', async () => {
    const request = vi.fn().mockResolvedValue({})
    const { api } = apiWith(request)
    await api.getSessionByRequest(REQUEST_ID)
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: `/sessions/by-request/${REQUEST_ID}` })
  })

  it('取消与结束课次：取消的请求体只有请求编号，结束没有请求体；都不接取消信号', async () => {
    const request = vi.fn().mockResolvedValue({})
    const { api } = apiWith(request)
    await api.cancelSession('9001', REQUEST_ID)
    await api.completeSession('9001')
    expect(request.mock.calls.map(call => call[0])).toEqual([
      { method: 'POST', url: '/sessions/9001/cancel', data: { requestId: REQUEST_ID } },
      { method: 'POST', url: '/sessions/9001/complete' },
    ])
  })

  it('已约人数：取课次名单接口第一页的 total，只请求一条；响应不是分页形状时抛读取失败', async () => {
    const request = vi.fn().mockResolvedValue({ items: [{}], total: 3, page: 1, pageSize: 1 })
    const { api } = apiWith(request)
    const controller = new AbortController()
    await expect(api.countSessionBookings('9001', controller.signal)).resolves.toBe(3)
    expect(request).toHaveBeenCalledWith({
      method: 'GET', url: '/sessions/9001/bookings', params: { page: 1, pageSize: 1 }, signal: controller.signal,
    })
    for (const bad of [null, {}, { items: [], total: -1 }, { items: [], total: 1.5 }, { total: 2 }, { items: 'x', total: 2 }]) {
      request.mockResolvedValueOnce(bad)
      const failure = await api.countSessionBookings('9001').catch((error: unknown) => error)
      expect(failure).toBeInstanceOf(ApiError)
      expect((failure as ApiError).payload.errorType).toBe('InvalidResponse')
    }
  })

  it('列表带筛选、分页参数与中止信号；详情用路径编号', async () => {
    const request = vi.fn().mockResolvedValue({})
    const { api } = apiWith(request)
    const controller = new AbortController()
    const params = { page: 2, pageSize: 50, start: '2099-01-05', end: '2099-01-07', status: 'cancelled' as const, coachId: '13', roomId: '4' }
    await api.listSessions(params, controller.signal)
    await api.getSession('9007199254740993', controller.signal)
    expect(request.mock.calls.map(call => call[0])).toEqual([
      { method: 'GET', url: '/sessions', params, signal: controller.signal },
      { method: 'GET', url: '/sessions/9007199254740993', signal: controller.signal },
    ])
  })
})

describe('排课输入与响应体的形状校验', () => {
  it('带时区的 ISO 8601 时间：接受 Z 与时区偏移、可省略秒，长度不超过 35；不带时区或不是时间的不算', () => {
    expect(isZonedIsoTime('2026-12-10T02:00:00.000Z')).toBe(true)
    expect(isZonedIsoTime('2099-01-05T10:00:00+08:00')).toBe(true)
    expect(isZonedIsoTime('2099-01-05T10:00Z')).toBe(true)
    expect(isZonedIsoTime('2099-01-05T10:00:00.123456+08:00')).toBe(true)
    const bad: unknown[] = [
      '2099-01-05T10:00:00', '2099-01-05', '2099-01-05 10:00:00Z', '2099-01-05T10:00:00.0000000000+08:00',
      '2099-01-05T25:00:00Z', 'not a time', 20990105, null, undefined,
    ]
    for (const value of bad) expect(isZonedIsoTime(value), String(value)).toBe(false)
  })

  it('创建课次的输入：三个编号合法、起止都带时区且开始早于结束', () => {
    expect(isSessionCreateInput(INPUT)).toBe(true)
    const bad: unknown[] = [
      null, 'x', { ...INPUT, coachId: 'abc' }, { ...INPUT, roomId: 4 }, { ...INPUT, courseId: '0' },
      { ...INPUT, startsAt: '2099-01-05T10:00:00' }, { ...INPUT, endsAt: '' },
      { ...INPUT, endsAt: '2099-01-05T02:00:00.000Z' }, { ...INPUT, endsAt: '2099-01-04T03:00:00.000Z' },
      { courseId: '21', coachId: '13', roomId: '4' },
    ]
    for (const value of bad) expect(isSessionCreateInput(value), JSON.stringify(value)).toBe(false)
  })

  it('取消课次的输入只看课次编号', () => {
    expect(isSessionCancelInput({ sessionId: '9001' })).toBe(true)
    for (const value of [null, {}, { sessionId: 9001 }, { sessionId: '09001' }, { id: '9001' }]) {
      expect(isSessionCancelInput(value)).toBe(false)
    }
  })

  it('候选分页逐项校验：课程模板要有时长与类型，场地的位置可为空，教练响应里的多余字段不影响', () => {
    expect(isCourseTemplatePage({ items: [template(), template({ id: '22', kind: 'group', durationMinutes: 45 })], total: 2, page: 1, pageSize: 100 })).toBe(true)
    expect(isCourseTemplatePage({ items: [template({ durationMinutes: undefined })], total: 1, page: 1, pageSize: 100 })).toBe(false)
    expect(isCourseTemplatePage({ items: [template({ description: 3 })], total: 1, page: 1, pageSize: 100 })).toBe(false)
    expect(isCoachOptionPage({ items: [{ ...coach(), phone: '13800000000' }], total: 1, page: 1, pageSize: 100 })).toBe(true)
    expect(isCoachOptionPage({ items: [{ ...coach(), name: '' }], total: 1, page: 1, pageSize: 100 })).toBe(false)
    expect(isRoomOptionPage({ items: [room(), { ...room(), id: '5', location: null }], total: 2, page: 1, pageSize: 100 })).toBe(true)
    expect(isRoomOptionPage({ items: [{ ...room(), location: 2 }], total: 1, page: 1, pageSize: 100 })).toBe(false)
    for (const value of [null, {}, { items: [], total: -1, page: 1, pageSize: 100 }, { total: 0, page: 1, pageSize: 100 }]) {
      expect(isCourseTemplatePage(value)).toBe(false)
    }
  })
})
