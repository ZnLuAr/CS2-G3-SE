import { describe, expect, it, vi } from 'vitest'
import {
  BOOKING_STATUS_LABELS, createAttendanceApi, invalidAttendanceResponse, isBookingPage,
  isBookingView, isConsumptionView, type BookingStatus,
} from '../../src/features/attendance/api'
import type { ApiClient } from '../../src/shared/api/client'
import type { CourseSessionView } from '../../src/features/courses/sessions/api'
import { ApiError } from '../../src/shared/api/errors'

// 模拟课次：守卫只查形状，字段全部给合法值。
function session(): CourseSessionView {
  return {
    id: '9001',
    course: { id: '21', name: '体态评估体验课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: '2026-11-21T06:30:00Z', updatedAt: '2026-11-21T06:30:00Z' },
    coach: { id: '13', name: '李教练', isActive: true, createdAt: '2026-10-01T02:00:00Z', updatedAt: '2026-10-01T02:00:00Z' },
    room: { id: '4', name: '私教室 B', location: '2 层东区', isActive: true, createdAt: '2026-10-01T02:00:00Z', updatedAt: '2026-10-01T02:00:00Z' },
    courseName: '体态评估体验课',
    kind: 'private',
    durationMinutes: 60,
    startsAt: '2099-01-05T02:00:00Z',
    endsAt: '2099-01-05T03:00:00Z',
    capacity: 1,
    occupiedCount: 0,
    availableCount: 1,
    status: 'scheduled',
    createdAt: '2026-11-21T06:30:00Z',
    updatedAt: '2026-11-21T06:30:00Z',
  }
}

function booking(status: BookingStatus = 'reserved', overrides: Record<string, unknown> = {}) {
  return {
    id: '8001',
    memberId: '12',
    memberName: '测试会员',
    lessonPackageId: '55',
    session: session(),
    status,
    bookedAt: '2026-11-21T06:30:00Z',
    checkedInAt: null,
    closedAt: null,
    ...overrides,
  }
}

function client(capture: { config?: unknown }): ApiClient {
  return {
    request: vi.fn(async (config: never) => {
      capture.config = config
      return booking() as never
    }),
    cancelRequests: vi.fn(),
  } as unknown as ApiClient
}

describe('到课 API 适配', () => {
  it('listSessionBookings 发 GET 到 /sessions/{id}/bookings 并带分页与 signal', async () => {
    const capture: { config?: unknown } = {}
    const api = createAttendanceApi(client(capture))
    const signal = new AbortController().signal
    await api.listSessionBookings('9001', { page: 2, pageSize: 50 }, signal)
    expect(capture.config).toMatchObject({ method: 'GET', url: '/sessions/9001/bookings', params: { page: 2, pageSize: 50 }, signal })
  })

  it('四个写操作不带 signal，路径与请求体正确', async () => {
    const capture: { config?: unknown } = {}
    const api = createAttendanceApi(client(capture))
    await api.checkIn('8001')
    expect(capture.config).toMatchObject({ method: 'POST', url: '/bookings/8001/check-in' })
    expect(capture.config).not.toHaveProperty('signal')
    await api.correctAttendance('8001', false)
    expect(capture.config).toMatchObject({ method: 'POST', url: '/bookings/8001/attendance', data: { present: false } })
    await api.completeLesson('8001')
    expect(capture.config).toMatchObject({ method: 'POST', url: '/bookings/8001/complete' })
    await api.markNoShow('8001')
    expect(capture.config).toMatchObject({ method: 'POST', url: '/bookings/8001/no-show' })
  })

  it('isBookingView 接受合法形状，拒绝坏形状', () => {
    expect(isBookingView(booking())).toBe(true)
    expect(isBookingView(booking('checked_in', { checkedInAt: '2026-11-21T07:00:00Z' }))).toBe(true)
    // status 非法字面量。
    expect(isBookingView(booking('finished' as never))).toBe(false)
    // 时间不是字符串。
    expect(isBookingView(booking('reserved', { bookedAt: 123 }))).toBe(false)
    // memberName 空串。
    expect(isBookingView(booking('reserved', { memberName: '' }))).toBe(false)
    // 编号不是规范十进制。
    expect(isBookingView(booking('reserved', { id: '01' }))).toBe(false)
    // session 守卫不过。
    expect(isBookingView(booking('reserved', { session: { id: '9001' } }))).toBe(false)
    // 非对象。
    expect(isBookingView(null)).toBe(false)
  })

  it('isBookingPage 校验分页整数与逐项守卫', () => {
    expect(isBookingPage({ items: [booking()], total: 1, page: 1, pageSize: 20 })).toBe(true)
    expect(isBookingPage({ items: [], total: 0, page: 1, pageSize: 20 })).toBe(true)
    expect(isBookingPage({ items: [booking()], total: -1, page: 1, pageSize: 20 })).toBe(false)
    expect(isBookingPage({ items: [booking()], total: 1, page: 0, pageSize: 20 })).toBe(false)
    expect(isBookingPage({ items: [booking()], total: 1, page: 1, pageSize: 20.5 })).toBe(false)
    expect(isBookingPage({ items: [{ id: '8001' }], total: 1, page: 1, pageSize: 20 })).toBe(false)
    expect(isBookingPage({ items: 'no' })).toBe(false)
  })

  it('isConsumptionView 校验消课记录形状，lessonsUsed 必须为正整数', () => {
    const valid = { id: '3001', bookingId: '8001', lessonPackageId: '55', lessonsUsed: 1, completedAt: '2026-11-21T07:00:00Z', operatorId: '3' }
    expect(isConsumptionView(valid)).toBe(true)
    expect(isConsumptionView({ ...valid, lessonsUsed: 0 })).toBe(false)
    expect(isConsumptionView({ ...valid, lessonsUsed: 1.5 })).toBe(false)
    expect(isConsumptionView({ ...valid, bookingId: 'x' })).toBe(false)
    expect(isConsumptionView({ ...valid, completedAt: null })).toBe(false)
    expect(isConsumptionView(null)).toBe(false)
  })

  it('invalidAttendanceResponse 产出 InvalidResponse 的 ApiError', () => {
    const error = invalidAttendanceResponse()
    expect(error).toBeInstanceOf(ApiError)
    expect(error.payload.message).toBe('到课数据格式不正确，请稍后重试。')
    expect(error.payload.action).toBe('continue')
    expect(error.payload.errorType).toBe('InvalidResponse')
    expect(error.status).toBe(200)
  })

  it('状态中文名表覆盖五个状态', () => {
    expect(BOOKING_STATUS_LABELS).toEqual({
      reserved: '已预约', checked_in: '已签到', completed: '已完成', cancelled: '已取消', no_show: '缺席',
    })
  })
})
