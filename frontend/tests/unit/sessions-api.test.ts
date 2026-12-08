import { describe, expect, it, vi } from 'vitest'
import type { ApiClient } from '../../src/shared/api/client'
import {
  createCourseSessionApi, isCourseSessionPage, isCourseSessionView, type CourseSessionView,
} from '../../src/features/courses/sessions/api'

const STAMP = '2026-11-21T06:30:00Z'

// 坏值用例要塞进类型之外的字段值（数字编号、空教练、错的枚举），工厂参数用宽松的记录承载。
function session(overrides: Record<string, unknown> = {}): CourseSessionView {
  return {
    id: '9001',
    course: { id: '21', name: '体态评估体验课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: STAMP, updatedAt: STAMP },
    coach: { id: '13', name: '李教练', isActive: true, createdAt: STAMP, updatedAt: STAMP },
    room: { id: '4', name: '私教室 B', location: '2 层东区', isActive: true, createdAt: STAMP, updatedAt: STAMP },
    courseName: '体态评估体验课',
    kind: 'private',
    durationMinutes: 60,
    startsAt: '2099-01-05T02:00:00Z',
    endsAt: '2099-01-05T03:00:00Z',
    capacity: 1,
    occupiedCount: 0,
    availableCount: 1,
    status: 'scheduled',
    createdAt: STAMP,
    updatedAt: STAMP,
    ...overrides,
  } as CourseSessionView
}

describe('课次 API 适配', () => {
  it('isCourseSessionView 接受合同形状，拒绝缺字段与编号不是字符串的值', () => {
    expect(isCourseSessionView(session())).toBe(true)
    expect(isCourseSessionView(session({
      status: 'completed', availableCount: 0, courseName: '力量训练', coach: { id: '5', name: '王教练', isActive: false, createdAt: STAMP, updatedAt: STAMP },
    }))).toBe(true)
    // 坏值故意带上类型外的字段值，用 unknown 数组承载。
    const bad: unknown[] = [
      null, '', {}, session({ id: '012' }), session({ id: 9001 }),
      session({ course: { id: '21', name: '', kind: 'private', description: null, durationMinutes: 60, isActive: true, createdAt: STAMP, updatedAt: STAMP } }),
      session({ coach: null }), session({ room: { id: 'x', name: '场地', location: null, isActive: true, createdAt: STAMP, updatedAt: STAMP } }),
      session({ courseName: '' }), session({ kind: 'group' }), session({ durationMinutes: '60' }),
      session({ startsAt: 123 }), session({ capacity: Number.NaN }),
      session({ status: 'done' }), session({ createdAt: undefined }),
    ]
    for (const value of bad) expect(isCourseSessionView(value), JSON.stringify(value)).toBe(false)
  })

  it('isCourseSessionPage 逐项校验列表项', () => {
    expect(isCourseSessionPage({ items: [session()], total: 1, page: 1, pageSize: 20 })).toBe(true)
    expect(isCourseSessionPage({ items: [], total: 0, page: 1, pageSize: 20 })).toBe(true)
    const bad: unknown[] = [
      null, {}, { items: [session(), { id: '9002' }], total: 2, page: 1, pageSize: 20 },
      { items: [], total: -1, page: 1, pageSize: 20 },
      { items: [], total: 0, page: 1.5, pageSize: 20 },
      { total: 0, page: 1, pageSize: 20 },
    ]
    for (const value of bad) expect(isCourseSessionPage(value), JSON.stringify(value)).toBe(false)
  })

  it('列表请求带筛选与分页参数和中止信号', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 2, pageSize: 50 })
    const api = createCourseSessionApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    await api.listSessions({ page: 2, pageSize: 50, start: '2099-01-05', end: '2099-01-07', status: 'scheduled', coachId: '13' }, controller.signal)
    expect(request).toHaveBeenCalledWith({
      method: 'GET', url: '/sessions',
      params: { page: 2, pageSize: 50, start: '2099-01-05', end: '2099-01-07', status: 'scheduled', coachId: '13' },
      signal: controller.signal,
    })
    await api.listSessions({ page: 1, pageSize: 20 })
    expect(request.mock.calls[1]![0].signal).toBeUndefined()
  })

  it('详情请求用路径编号并带中止信号', async () => {
    const request = vi.fn().mockResolvedValue(session())
    const api = createCourseSessionApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    await api.getSession('9007199254740993', controller.signal)
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/sessions/9007199254740993', signal: controller.signal })
  })
})
