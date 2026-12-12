import { describe, expect, it, vi } from 'vitest'
import type { ApiClient } from '../../src/shared/api/client'
import { ApiError } from '../../src/shared/api/errors'
import type { CourseSessionView } from '../../src/features/courses/sessions/api'
import { bookingErrorText, createReservationsApi, isBookingPage, isBookingView, type BookingView } from '../../src/features/reservations/api'

function session(overrides: Partial<CourseSessionView> = {}): CourseSessionView {
  return {
    id: '9001',
    course: { id: '21', name: '体态评估体验课', description: '第一次来店的建议入口。', kind: 'private', durationMinutes: 60, isActive: true, createdAt: '2026-11-21T06:30:00Z', updatedAt: '2026-11-21T06:30:00Z' },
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
    ...overrides,
  }
}

function booking(overrides: Partial<BookingView> = {}): BookingView {
  return {
    id: '501', memberId: '12', memberName: '顾清言', lessonPackageId: '77', session: session(),
    status: 'reserved', bookedAt: '2026-12-01T10:00:00Z', checkedInAt: null, closedAt: null,
    ...overrides,
  }
}

/** 形状不对的响应体样本：直接覆盖字段，不受 Partial<BookingView> 的类型约束。 */
function badBooking(overrides: Record<string, unknown>): unknown {
  return { ...booking(), ...overrides }
}

describe('预约 API 适配', () => {
  it('isBookingView 判断 2xx 响应体是不是合同形状的预约对象', () => {
    expect(isBookingView(booking())).toBe(true)
    expect(isBookingView(booking({ status: 'no_show', closedAt: '2026-12-01T12:00:00Z' }))).toBe(true)
    const bad = [
      null, '', {}, badBooking({ id: '0501' }), badBooking({ memberId: 12 }), badBooking({ memberName: '' }),
      badBooking({ lessonPackageId: '' }), badBooking({ status: 'pending' }), badBooking({ bookedAt: '' }),
      badBooking({ checkedInAt: 1 }), badBooking({ session: { ...session(), id: '' } }), badBooking({ session: null }),
    ]
    for (const value of bad) expect(isBookingView(value), JSON.stringify(value)).toBe(false)
  })

  it('isBookingPage 逐项校验列表响应体与分页字段', () => {
    const page = { items: [booking()], total: 1, page: 2, pageSize: 50 }
    expect(isBookingPage(page)).toBe(true)
    expect(isBookingPage({ items: [], total: 0, page: 1, pageSize: 20 })).toBe(true)
    const bad = [
      null, {}, { ...page, items: [booking({ id: '0501' })] }, { ...page, total: -1 },
      { ...page, page: 0 }, { ...page, pageSize: '20' }, { ...page, items: 'no' },
    ]
    for (const value of bad) expect(isBookingPage(value), JSON.stringify(value)).toBe(false)
  })

  it('bookingErrorText：满员给去向说明，其余 ApiError 原样展示服务端文案，接口外异常按读取失败给文字', () => {
    const capacity = new ApiError({ message: '课次剩余名额不足', action: 'continue', errorType: 'CapacityExceeded', requestId: null, recordId: null }, 409)
    expect(bookingErrorText(capacity)).toBe('该课次已满。候补功能随后开放。')
    const conflict = new ApiError({ message: '已有预约记录', action: 'continue', errorType: 'InvalidState', requestId: null, recordId: null }, 409)
    expect(bookingErrorText(conflict)).toBe('已有预约记录')
    expect(bookingErrorText(new TypeError('adapter crashed'))).toBe('暂时无法连接服务。请检查网络后重试。')
  })

  it('列表请求把筛选与分页作为查询参数发送到 /bookings，并带上取消信号', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 20 })
    const api = createReservationsApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    await api.listBookings({ page: 2, pageSize: 50, status: 'reserved', memberId: '12', start: '2026-12-01', end: '2026-12-02' }, controller.signal)
    expect(request).toHaveBeenCalledWith({
      method: 'GET', url: '/bookings',
      params: { page: 2, pageSize: 50, status: 'reserved', memberId: '12', start: '2026-12-01', end: '2026-12-02' },
      signal: controller.signal,
    })
  })

  it('详情、按请求编号核实与签到按各自的地址发请求；签到不带请求体', async () => {
    const request = vi.fn().mockResolvedValue(booking())
    const api = createReservationsApi({ request } as unknown as ApiClient)
    await api.getBooking('501')
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/bookings/501' })
    await api.getBookingByRequest('550e8400-e29b-41d4-a716-446655440000')
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/bookings/by-request/550e8400-e29b-41d4-a716-446655440000' })
    await api.checkIn('501')
    expect(request).toHaveBeenCalledWith({ method: 'POST', url: '/bookings/501/check-in' })
    expect(request.mock.calls[2]![0]).not.toHaveProperty('data')
  })

  it('预约与取消命令把请求编号带在请求体里发到 /bookings 与 /bookings/{id}/cancel', async () => {
    const request = vi.fn().mockResolvedValue(booking())
    const api = createReservationsApi({ request } as unknown as ApiClient)
    const input = { memberId: '12', sessionId: '9001', lessonPackageId: '77' }
    await api.book(input, '550e8400-e29b-41d4-a716-446655440000')
    expect(request).toHaveBeenCalledWith({
      method: 'POST', url: '/bookings',
      data: { memberId: '12', sessionId: '9001', lessonPackageId: '77', requestId: '550e8400-e29b-41d4-a716-446655440000' },
    })
    await api.cancelBooking('501', '0b1e8a5e-6f1d-4d2b-9c3a-7e5f1a2b3c4d')
    expect(request).toHaveBeenCalledWith({
      method: 'POST', url: '/bookings/501/cancel', data: { requestId: '0b1e8a5e-6f1d-4d2b-9c3a-7e5f1a2b3c4d' },
    })
  })
})
