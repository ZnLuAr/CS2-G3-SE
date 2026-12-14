import { describe, expect, it, vi } from 'vitest'
import type { ApiClient } from '../../src/shared/api/client'
import { ApiError } from '../../src/shared/api/errors'
import {
  createWaitlistApi, isWaitlistPage, isWaitlistSummary, isWaitlistView, waitlistErrorText,
  type WaitlistView,
} from '../../src/features/reservations/waitlist/api'
import {
  hasWaitlistFilters, parseWaitlistListQuery, toWaitlistListParams, toWaitlistLocationQuery,
} from '../../src/features/reservations/waitlist/listQuery'

function entry(overrides: Partial<WaitlistView> = {}): WaitlistView {
  return {
    id: '5001', memberId: '12', sessionId: '9001', lessonPackageId: '34',
    status: 'waiting', bookingId: null, joinedAt: '2026-12-08T09:30:00Z', closedAt: null, queuePosition: 2,
    ...overrides,
  }
}

/** 形状不对的响应体样本：直接覆盖字段，不受 Partial<WaitlistView> 的类型约束。 */
function badEntry(overrides: Record<string, unknown>): unknown {
  return { ...entry(), ...overrides }
}

describe('候补 API 适配', () => {
  it('isWaitlistView 判断 2xx 响应体是不是合同形状的候补对象', () => {
    expect(isWaitlistView(entry())).toBe(true)
    expect(isWaitlistView(entry({ status: 'promoted', bookingId: '501', queuePosition: null }))).toBe(true)
    expect(isWaitlistView(entry({ status: 'closed', closedAt: '2026-12-08T11:00:00Z', queuePosition: null }))).toBe(true)
    const bad = [
      null, '', {}, badEntry({ id: '0501' }), badEntry({ memberId: 12 }), badEntry({ sessionId: '' }),
      badEntry({ lessonPackageId: null }), badEntry({ status: 'pending' }), badEntry({ bookingId: 501 }),
      badEntry({ joinedAt: '' }), badEntry({ closedAt: 1 }), badEntry({ queuePosition: 0 }), badEntry({ queuePosition: 1.5 }),
    ]
    for (const value of bad) expect(isWaitlistView(value), JSON.stringify(value)).toBe(false)
  })

  it('isWaitlistPage 逐项校验列表响应体与分页字段', () => {
    const page = { items: [entry()], total: 1, page: 2, pageSize: 50 }
    expect(isWaitlistPage(page)).toBe(true)
    expect(isWaitlistPage({ items: [], total: 0, page: 1, pageSize: 20 })).toBe(true)
    const bad = [
      null, {}, { ...page, items: [entry({ id: '0501' })] }, { ...page, total: -1 },
      { ...page, page: 0 }, { ...page, pageSize: '20' }, { ...page, items: 'no' },
    ]
    for (const value of bad) expect(isWaitlistPage(value), JSON.stringify(value)).toBe(false)
  })

  it('isWaitlistSummary 校验人数汇总：课次编号合法且人数是非负整数', () => {
    expect(isWaitlistSummary({ sessionId: '9001', waitingCount: 3 })).toBe(true)
    expect(isWaitlistSummary({ sessionId: '9001', waitingCount: 0 })).toBe(true)
    const bad = [null, {}, { sessionId: '09001', waitingCount: 3 }, { sessionId: '9001', waitingCount: -1 }, { sessionId: '9001', waitingCount: 1.5 }, { sessionId: '9001', waitingCount: '3' }]
    for (const value of bad) expect(isWaitlistSummary(value), JSON.stringify(value)).toBe(false)
  })

  it('waitlistErrorText：ApiError 原样展示服务端文案，接口外异常按读取失败给文字', () => {
    const conflict = new ApiError({ message: '该课次尚有空位，请直接预约', action: 'continue', errorType: 'InvalidState', requestId: null, recordId: null }, 409)
    expect(waitlistErrorText(conflict)).toBe('该课次尚有空位，请直接预约')
    expect(waitlistErrorText(new TypeError('adapter crashed'))).toBe('暂时无法连接服务。请检查网络后重试。')
  })

  it('列表请求把筛选与分页作为查询参数发送到 /waitlist，并带上取消信号', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 20 })
    const api = createWaitlistApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    await api.listWaitlist({ page: 2, pageSize: 50, status: 'waiting', memberId: '12', sessionId: '9001' }, controller.signal)
    expect(request).toHaveBeenCalledWith({
      method: 'GET', url: '/waitlist',
      params: { page: 2, pageSize: 50, status: 'waiting', memberId: '12', sessionId: '9001' },
      signal: controller.signal,
    })
  })

  it('详情、按请求编号核实与人数汇总按各自的地址发请求', async () => {
    const request = vi.fn()
      .mockResolvedValueOnce(entry())
      .mockResolvedValueOnce(entry({ status: 'promoted', bookingId: '501', queuePosition: null }))
      .mockResolvedValueOnce({ sessionId: '9001', waitingCount: 3 })
    const api = createWaitlistApi({ request } as unknown as ApiClient)
    await api.getWaitlist('5001')
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/waitlist/5001' })
    await api.getWaitlistByRequest('550e8400-e29b-41d4-a716-446655440000')
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/waitlist/by-request/550e8400-e29b-41d4-a716-446655440000' })
    await api.getWaitlistSummary('9001')
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/sessions/9001/waitlist-summary' })
  })

  it('加入命令把请求编号带在请求体里；退出命令不带请求体也不带编号', async () => {
    const request = vi.fn().mockResolvedValue(entry())
    const api = createWaitlistApi({ request } as unknown as ApiClient)
    await api.joinWaitlist({ memberId: '12', sessionId: '9001', lessonPackageId: '34' }, '550e8400-e29b-41d4-a716-446655440000')
    expect(request).toHaveBeenCalledWith({
      method: 'POST', url: '/waitlist',
      data: { memberId: '12', sessionId: '9001', lessonPackageId: '34', requestId: '550e8400-e29b-41d4-a716-446655440000' },
    })
    await api.leaveWaitlist('5001')
    expect(request).toHaveBeenCalledWith({ method: 'POST', url: '/waitlist/5001/leave' })
    expect(request.mock.calls[1]![0]).not.toHaveProperty('data')
  })
})

describe('候补列表的地址栏解析与参数转换', () => {
  const query = (value: Record<string, string>) => value

  it('会员范围忽略地址栏里的会员与课次编号；前台范围读取合法编号', () => {
    const shared = query({ page: '2', pageSize: '50', status: 'waiting', memberId: '12', sessionId: '9001' })
    expect(parseWaitlistListQuery(shared, 'member')).toMatchObject({ page: 2, pageSize: 50, status: 'waiting', memberId: '', sessionId: '' })
    expect(parseWaitlistListQuery(shared, 'front')).toMatchObject({ page: 2, pageSize: 50, status: 'waiting', memberId: '12', sessionId: '9001' })
  })

  it('无效值回落默认：页码、页大小与状态；写回地址栏时默认值不带参数', () => {
    const parsed = parseWaitlistListQuery(query({ page: '0', pageSize: '10', status: 'pending', memberId: '05012' }), 'front')
    expect(parsed).toMatchObject({ page: 1, pageSize: 20, status: 'all', memberId: '', sessionId: '' })
    expect(toWaitlistLocationQuery(parsed, 'front')).toEqual({})
    const front = parseWaitlistListQuery(query({ page: '3', status: 'cancelled', memberId: '12' }), 'front')
    expect(toWaitlistLocationQuery(front, 'front')).toEqual({ page: '3', status: 'cancelled', memberId: '12' })
    expect(toWaitlistLocationQuery(front, 'member')).toEqual({ page: '3', status: 'cancelled' })
  })

  it('转列表参数：状态「全部」不发送，会员范围的编号筛选不发送', () => {
    const front = parseWaitlistListQuery(query({ status: 'cancelled', memberId: '12', sessionId: '9001' }), 'front')
    expect(toWaitlistListParams(front, 'front')).toEqual({ page: 1, pageSize: 20, status: 'cancelled', memberId: '12', sessionId: '9001' })
    expect(toWaitlistListParams(front, 'member')).toEqual({ page: 1, pageSize: 20, status: 'cancelled' })
    expect(hasWaitlistFilters(parseWaitlistListQuery(query({}), 'front'), 'front')).toBe(false)
    expect(hasWaitlistFilters(parseWaitlistListQuery(query({ memberId: '12' }), 'front'), 'front')).toBe(true)
    expect(hasWaitlistFilters(parseWaitlistListQuery(query({ memberId: '12' }), 'member'), 'member')).toBe(false)
  })
})
