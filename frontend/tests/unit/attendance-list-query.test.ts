import { describe, expect, it } from 'vitest'
import {
  DEFAULT_STATUS_VIEW, PAGE_SIZES, clearedAttendanceQuery, hasAttendanceFilters,
  parseAttendanceListQuery, toAttendanceListParams, toAttendanceLocationQuery,
} from '../../src/features/attendance/listQuery'

describe('到课列表地址栏解析', () => {
  it('空地址栏回落到默认值：第 1 页、20 条、状态全部、无日期', () => {
    expect(parseAttendanceListQuery({})).toEqual({ page: 1, pageSize: 20, start: '', end: '', status: 'all' })
    expect(DEFAULT_STATUS_VIEW).toBe('all')
    expect(PAGE_SIZES).toEqual([20, 50, 100])
  })

  it('合法的分页与日期原样读出', () => {
    const query = parseAttendanceListQuery({ page: '2', pageSize: '50', start: '2099-01-05', end: '2099-01-06' })
    expect(query).toEqual({ page: 2, pageSize: 50, start: '2099-01-05', end: '2099-01-06', status: 'all' })
  })

  it('无效值静默回落：页码、条数、日期不成对或次序颠倒、非法状态字面量', () => {
    expect(parseAttendanceListQuery({ page: '0' }).page).toBe(1)
    expect(parseAttendanceListQuery({ page: 'x' }).page).toBe(1)
    expect(parseAttendanceListQuery({ page: '1.5' }).page).toBe(1)
    expect(parseAttendanceListQuery({ pageSize: '101' }).pageSize).toBe(20)
    // 只有一个日期：两个都置空。
    expect(parseAttendanceListQuery({ start: '2099-01-05' })).toMatchObject({ start: '', end: '' })
    // 结束早于开始：两个都置空。
    expect(parseAttendanceListQuery({ start: '2099-01-06', end: '2099-01-05' })).toMatchObject({ start: '', end: '' })
    // 不是真实日历日期（2 月 30 日）。
    expect(parseAttendanceListQuery({ start: '2099-02-30', end: '2099-03-01' })).toMatchObject({ start: '', end: '' })
    // 状态只接受三个课次状态字面量，其余（含 all 之外的自造值）回落「全部」。
    expect(parseAttendanceListQuery({ status: 'nope' }).status).toBe('all')
    expect(parseAttendanceListQuery({ status: 'completed' }).status).toBe('completed')
  })

  it('起止都是 9999-12-31 的单日窗口按无效处理', () => {
    expect(parseAttendanceListQuery({ start: '9999-12-31', end: '9999-12-31' })).toMatchObject({ start: '', end: '' })
  })
})

describe('到课列表地址栏写回', () => {
  it('默认值不带任何参数', () => {
    expect(toAttendanceLocationQuery({ page: 1, pageSize: 20, start: '', end: '', status: 'all' })).toEqual({})
  })

  it('非默认值逐项写出', () => {
    expect(toAttendanceLocationQuery({ page: 3, pageSize: 100, start: '2099-01-05', end: '2099-01-06', status: 'completed' }))
      .toEqual({ page: '3', pageSize: '100', start: '2099-01-05', end: '2099-01-06', status: 'completed' })
  })
})

describe('到课列表筛选判断与参数转换', () => {
  it('有日期或状态不是「全部」才算有筛选', () => {
    expect(hasAttendanceFilters({ page: 1, pageSize: 20, start: '', end: '', status: 'all' })).toBe(false)
    expect(hasAttendanceFilters({ page: 1, pageSize: 20, start: '2099-01-05', end: '2099-01-06', status: 'all' })).toBe(true)
    expect(hasAttendanceFilters({ page: 1, pageSize: 20, start: '', end: '', status: 'scheduled' })).toBe(true)
  })

  it('状态「全部」不发送 status；状态筛选发送字面量', () => {
    expect(toAttendanceListParams({ page: 1, pageSize: 20, start: '', end: '', status: 'all' }))
      .toEqual({ page: 1, pageSize: 20 })
    expect(toAttendanceListParams({ page: 1, pageSize: 20, start: '', end: '', status: 'cancelled' }))
      .toEqual({ page: 1, pageSize: 20, status: 'cancelled' })
  })

  it('日期窗口前含后不含：结束日期加一天；最大日期原样发送', () => {
    expect(toAttendanceListParams({ page: 1, pageSize: 20, start: '2099-01-05', end: '2099-01-06', status: 'all' }))
      .toEqual({ page: 1, pageSize: 20, start: '2099-01-05', end: '2099-01-07' })
    // 跨月加一天。
    expect(toAttendanceListParams({ page: 1, pageSize: 20, start: '2099-02-28', end: '2099-02-28', status: 'all' }))
      .toEqual({ page: 1, pageSize: 20, start: '2099-02-28', end: '2099-03-01' })
    expect(toAttendanceListParams({ page: 1, pageSize: 20, start: '9999-12-30', end: '9999-12-31', status: 'all' }))
      .toEqual({ page: 1, pageSize: 20, start: '9999-12-30', end: '9999-12-31' })
  })

  it('清除筛选后的查询回到全默认', () => {
    expect(clearedAttendanceQuery()).toEqual({ page: 1, pageSize: 20, start: '', end: '', status: 'all' })
  })
})
