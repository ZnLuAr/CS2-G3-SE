import { describe, expect, it, vi } from 'vitest'
import type { ApiClient } from '../../src/shared/api/client'
import { ApiError } from '../../src/shared/api/errors'
import { createEntryApi, isEntryView, type EntryView } from '../../src/features/sales/entries/api'

const STAMP = '2026-12-10T01:30:00Z'

function durationEntry(overrides: Partial<EntryView> = {}): EntryView {
  return {
    id: '60', memberId: '12', businessDate: '2026-12-10', enteredAt: STAMP, operatorId: '3',
    authorization: {
      kind: 'duration_gym_card', entryId: '60', memberId: '12',
      businessDate: '2026-12-10', gymCardId: '31', authorizedAt: STAMP,
    },
    ...overrides,
  }
}

function visitEntry(overrides: Partial<EntryView> = {}): EntryView {
  return {
    id: '61', memberId: '12', businessDate: '2026-12-10', enteredAt: STAMP, operatorId: '3',
    authorization: {
      kind: 'visit_gym_card', entryId: '61', memberId: '12',
      businessDate: '2026-12-10', gymCardId: '32', remainingEntries: 26, authorizedAt: STAMP,
    },
    ...overrides,
  }
}

function bookingEntry(overrides: Partial<EntryView> = {}): EntryView {
  return {
    id: '62', memberId: '12', businessDate: '2026-12-10', enteredAt: STAMP, operatorId: '3',
    authorization: {
      kind: 'booking', entryId: '62', memberId: '12',
      businessDate: '2026-12-10', bookingId: '71', authorizedAt: STAMP,
    },
    ...overrides,
  }
}

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId: null }, status)
}

describe('入场响应形状守卫', () => {
  it('授权三形都通过：期限卡无剩余次数、次卡带扣减后余额、预约带预约编号', () => {
    expect(isEntryView(durationEntry())).toBe(true)
    expect(isEntryView(visitEntry())).toBe(true)
    expect(isEntryView(bookingEntry())).toBe(true)
  })

  it('顶层字段或授权判别键不合法时不通过', () => {
    expect(isEntryView(null)).toBe(false)
    expect(isEntryView({})).toBe(false)
    // 编号必须是业务编号字符串，业务日期必须是纯日期，时间戳必须非空。
    expect(isEntryView(durationEntry({ id: '060' }))).toBe(false)
    expect(isEntryView(durationEntry({ operatorId: 3 as unknown as EntryView['operatorId'] }))).toBe(false)
    expect(isEntryView(durationEntry({ businessDate: '2026-12-10T00:00:00Z' }))).toBe(false)
    expect(isEntryView(durationEntry({ enteredAt: '' }))).toBe(false)
    expect(isEntryView({ ...durationEntry(), authorization: null })).toBe(false)
    const unknownKind = { ...durationEntry().authorization, kind: 'voucher' }
    expect(isEntryView(durationEntry({ authorization: unknownKind as unknown as EntryView['authorization'] }))).toBe(false)
  })

  it('各授权形自己的字段不合法时不通过', () => {
    // 期限卡：卡编号非法。
    expect(isEntryView(durationEntry({
      authorization: { ...durationEntry().authorization, gymCardId: 'x' } as unknown as EntryView['authorization'],
    }))).toBe(false)
    // 次卡：扣减后余额必须是有限数字。
    expect(isEntryView(visitEntry({
      authorization: { ...visitEntry().authorization, remainingEntries: Number.NaN } as unknown as EntryView['authorization'],
    }))).toBe(false)
    // 预约：缺预约编号（只有健身卡编号）不通过。
    const asCard = { ...bookingEntry().authorization, gymCardId: '31' } as Record<string, unknown>
    delete asCard.bookingId
    expect(isEntryView(bookingEntry({ authorization: asCard as unknown as EntryView['authorization'] }))).toBe(false)
  })
})

describe('入场 API 适配', () => {
  it('登记 POST 把请求编号、会员与来源一起发到 /entries', async () => {
    const request = vi.fn().mockResolvedValue(visitEntry())
    const api = createEntryApi({ request } as unknown as ApiClient)
    await api.registerEntry(
      { memberId: '12', source: { kind: 'visit_gym_card', gymCardId: '32' } },
      '550e8400-e29b-41d4-a716-446655440000',
    )
    expect(request).toHaveBeenCalledWith({
      method: 'POST', url: '/entries',
      data: {
        requestId: '550e8400-e29b-41d4-a716-446655440000',
        memberId: '12',
        source: { kind: 'visit_gym_card', gymCardId: '32' },
      },
    })
  })

  it('今日记录 GET /entries/today 带会员参数与取消信号；404 转成 null，其余失败照常抛出', async () => {
    const request = vi.fn().mockResolvedValue(visitEntry())
    const api = createEntryApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    const view = await api.getTodayEntry('12', controller.signal)
    expect(view).toEqual(visitEntry())
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/entries/today', params: { memberId: '12' }, signal: controller.signal })

    const missing = createEntryApi({ request: vi.fn().mockRejectedValue(failure(404, '该会员今日尚无入场记录')) } as unknown as ApiClient)
    expect(await missing.getTodayEntry('12')).toBeNull()

    const forbidden = createEntryApi({ request: vi.fn().mockRejectedValue(failure(403, '教练不能查询门禁记录')) } as unknown as ApiClient)
    await expect(forbidden.getTodayEntry('12')).rejects.toThrow('教练不能查询门禁记录')
  })

  it('按请求编号核实 GET /entries/by-request/{requestId}，透传取消信号', async () => {
    const request = vi.fn().mockResolvedValue(visitEntry())
    const api = createEntryApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    await api.getEntryByRequest('0b1e8a5e-6f1d-4d2b-9c3a-7e5f1a2b3c4d', controller.signal)
    expect(request).toHaveBeenCalledWith({
      method: 'GET', url: '/entries/by-request/0b1e8a5e-6f1d-4d2b-9c3a-7e5f1a2b3c4d', signal: controller.signal,
    })
  })
})
