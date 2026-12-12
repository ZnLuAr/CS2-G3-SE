import { describe, expect, it } from 'vitest'
import {
  addOneDay, hasBookingFilters, isCalendarDate, parseBookingListQuery,
  toBookingListParams, toBookingLocationQuery,
} from '../../src/features/reservations/listQuery'

describe('预约列表查询参数与地址栏互转', () => {
  it('缺省或无效的地址栏参数回落到默认值；会员范围强制不携带编号筛选', () => {
    expect(parseBookingListQuery({}, 'member'))
      .toEqual({ page: 1, pageSize: 20, status: 'all', start: '', end: '', memberId: '', sessionId: '' })
    expect(parseBookingListQuery({ page: '0', pageSize: '30', status: 'pending', memberId: '12', sessionId: '9001' }, 'member'))
      .toEqual({ page: 1, pageSize: 20, status: 'all', start: '', end: '', memberId: '', sessionId: '' })
    // 前台范围接受编号筛选，但编号不合法时同样回落为空。
    expect(parseBookingListQuery({ memberId: '12', sessionId: '0900' }, 'front'))
      .toEqual({ page: 1, pageSize: 20, status: 'all', start: '', end: '', memberId: '12', sessionId: '' })
    expect(parseBookingListQuery({ page: '3', pageSize: '100', status: 'cancelled' }, 'front'))
      .toEqual({ page: 3, pageSize: 100, status: 'cancelled', start: '', end: '', memberId: '', sessionId: '' })
  })

  it('日期要成对、次序正确且是真实公历日期，否则两个都置空；起止都是 9999-12-31 的窗口发不出去，同样拒绝', () => {
    expect(parseBookingListQuery({ start: '2026-12-01', end: '2026-12-31' }, 'member'))
      .toMatchObject({ start: '2026-12-01', end: '2026-12-31' })
    expect(parseBookingListQuery({ start: '2026-12-01' }, 'member')).toMatchObject({ start: '', end: '' })
    expect(parseBookingListQuery({ start: '2026-12-31', end: '2026-12-01' }, 'member')).toMatchObject({ start: '', end: '' })
    expect(parseBookingListQuery({ start: '2026-02-30', end: '2026-03-31' }, 'member')).toMatchObject({ start: '', end: '' })
    expect(parseBookingListQuery({ start: '9999-12-31', end: '9999-12-31' }, 'front')).toMatchObject({ start: '', end: '' })
    // 结束日期是 9999-12-31、开始更早：窗口本身合法。
    expect(parseBookingListQuery({ start: '2099-01-01', end: '9999-12-31' }, 'front'))
      .toMatchObject({ start: '2099-01-01', end: '9999-12-31' })
  })

  it('写回地址栏时省略默认值；编号筛选只有前台范围才写', () => {
    const defaults = parseBookingListQuery({}, 'member')
    expect(toBookingLocationQuery(defaults, 'member')).toEqual({})
    expect(toBookingListParams(defaults, 'member')).toEqual({ page: 1, pageSize: 20 })
    const front = parseBookingListQuery({ page: '2', pageSize: '50', status: 'reserved', memberId: '12', sessionId: '9001', start: '2026-12-01', end: '2026-12-31' }, 'front')
    expect(toBookingLocationQuery(front, 'front')).toEqual({
      page: '2', pageSize: '50', status: 'reserved', memberId: '12', sessionId: '9001', start: '2026-12-01', end: '2026-12-31',
    })
    // 同一组值在会员范围不写编号。
    expect(toBookingLocationQuery(front, 'member')).toEqual({
      page: '2', pageSize: '50', status: 'reserved', start: '2026-12-01', end: '2026-12-31',
    })
  })

  it('转接口参数时结束日期加一天（前含后不含），9999-12-31 原样发送，状态「全部」与空编号不发送', () => {
    const dated = parseBookingListQuery({ start: '2026-12-01', end: '2026-12-31' }, 'member')
    expect(toBookingListParams(dated, 'member')).toEqual({ page: 1, pageSize: 20, start: '2026-12-01', end: '2027-01-01' })
    const maxDay = parseBookingListQuery({ start: '2099-01-01', end: '9999-12-31' }, 'front')
    expect(toBookingListParams(maxDay, 'front')).toEqual({ page: 1, pageSize: 20, start: '2099-01-01', end: '9999-12-31' })
    const front = parseBookingListQuery({ memberId: '12', sessionId: '9001', status: 'checked_in' }, 'front')
    expect(toBookingListParams(front, 'front')).toEqual({ page: 1, pageSize: 20, status: 'checked_in', memberId: '12', sessionId: '9001' })
  })

  it('hasBookingFilters：会员范围看日期与状态，前台范围再看编号', () => {
    const member = parseBookingListQuery({ status: 'completed' }, 'member')
    expect(hasBookingFilters(member, 'member')).toBe(true)
    expect(hasBookingFilters(parseBookingListQuery({}, 'member'), 'member')).toBe(false)
    const idsOnly = parseBookingListQuery({ memberId: '12' }, 'front')
    expect(hasBookingFilters(idsOnly, 'front')).toBe(true)
    expect(hasBookingFilters(idsOnly, 'member')).toBe(false)
  })

  it('isCalendarDate 认真实公历日期，addOneDay 跨月、跨年与闰日都正确', () => {
    expect(isCalendarDate('2026-12-09')).toBe(true)
    expect(isCalendarDate('2026-02-29')).toBe(false)
    expect(isCalendarDate('2028-02-29')).toBe(true)
    expect(isCalendarDate('2026-13-01')).toBe(false)
    expect(isCalendarDate('2026-1-9')).toBe(false)
    expect(addOneDay('2026-12-31')).toBe('2027-01-01')
    expect(addOneDay('2028-02-28')).toBe('2028-02-29')
    expect(addOneDay('2026-02-28')).toBe('2026-03-01')
    expect(addOneDay('2026-04-30')).toBe('2026-05-01')
  })
})
