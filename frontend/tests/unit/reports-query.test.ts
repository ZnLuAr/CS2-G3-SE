import { describe, expect, it } from 'vitest'
import {
  addDays, defaultRange, hasSessionFilters, isDefaultRange, isIsoDate, parseReportsQuery,
  toLocationQuery, toSessionParams, toWindowParams, type ReportsQuery,
} from '../../src/features/reports/query'

// 默认范围跟着「今天」走，测试里从 defaultRange 派生期望值，不写死日期。
const BASE: ReportsQuery = {
  ...defaultRange(new Date()), status: undefined, coachId: '', roomId: '', page: 1, coachPage: 1, pageSize: 20,
}

describe('日期换算', () => {
  it('defaultRange 固定时区下今天往前 6 天到今天', () => {
    const range = defaultRange(new Date(2026, 11, 6))
    expect(range).toEqual({ from: '2026-11-30', to: '2026-12-06' })
  })

  it('addDays 跨月与跨年都正确，且不改变原日期', () => {
    expect(addDays('2026-12-06', 1)).toBe('2026-12-07')
    expect(addDays('2026-11-30', 1)).toBe('2026-12-01')
    expect(addDays('2026-12-31', 1)).toBe('2027-01-01')
    expect(addDays('2026-12-06', -6)).toBe('2026-11-30')
    expect(addDays('2028-02-28', 1)).toBe('2028-02-29')
  })

  it('isIsoDate 拒绝 2 月 30 日与非日历日期', () => {
    expect(isIsoDate('2026-02-30')).toBe(false)
    expect(isIsoDate('2026-13-01')).toBe(false)
    expect(isIsoDate('20261101')).toBe(false)
    expect(isIsoDate('2026-1-1')).toBe(false)
    expect(isIsoDate('2026-12-06')).toBe(true)
  })
})

describe('parseReportsQuery', () => {
  it('默认范围不读地址栏参数', () => {
    expect(parseReportsQuery({})).toEqual(BASE)
  })

  it('非法值静默回落：坏日期、from 大于 to、坏状态、坏编号、坏页码与每页条数', () => {
    expect(parseReportsQuery({ from: '2026-02-30', to: '2026-12-06' })).toEqual(BASE)
    expect(parseReportsQuery({ from: '2026-12-06', to: '2026-11-30' })).toEqual(BASE)
    expect(parseReportsQuery({ status: 'bogus', coachId: '01', roomId: '0', page: '0', coachPage: 'x', pageSize: '33' })).toEqual(BASE)
  })

  it('合法值原样读取', () => {
    expect(parseReportsQuery({
      from: '2026-01-01', to: '2026-01-31', status: 'completed', coachId: '7', roomId: '3',
      page: '2', coachPage: '3', pageSize: '50',
    })).toEqual({
      from: '2026-01-01', to: '2026-01-31', status: 'completed', coachId: '7', roomId: '3',
      page: 2, coachPage: 3, pageSize: 50,
    })
  })
})

describe('toLocationQuery', () => {
  it('默认值不带参数', () => {
    expect(toLocationQuery(BASE)).toEqual({})
  })

  it('非默认值全部写回', () => {
    expect(toLocationQuery({
      ...BASE, from: '2026-01-01', to: '2026-01-31', status: 'completed', coachId: '7', roomId: '3',
      page: 2, coachPage: 3, pageSize: 50,
    })).toEqual({
      from: '2026-01-01', to: '2026-01-31', status: 'completed', coachId: '7', roomId: '3',
      page: '2', coachPage: '3', pageSize: '50',
    })
  })
})

describe('接口参数换算', () => {
  it('toWindowParams 页面含首尾 → 接口前含后不含：end 加一天', () => {
    expect(toWindowParams('2026-11-30', '2026-12-06')).toEqual({ start: '2026-11-30', end: '2026-12-07' })
  })

  it('toSessionParams 空筛选项不带键，分页原样', () => {
    expect(toSessionParams(BASE)).toEqual({
      start: BASE.from, end: addDays(BASE.to, 1), page: 1, pageSize: 20,
    })
    expect(toSessionParams({ ...BASE, status: 'completed', coachId: '7', roomId: '3', page: 2, pageSize: 50 })).toEqual({
      start: BASE.from, end: addDays(BASE.to, 1), coachId: '7', roomId: '3', status: 'completed', page: 2, pageSize: 50,
    })
  })

  it('hasSessionFilters 状态、教练编号、场地编号任一生效', () => {
    expect(hasSessionFilters(BASE)).toBe(false)
    expect(hasSessionFilters({ ...BASE, status: 'cancelled' })).toBe(true)
    expect(hasSessionFilters({ ...BASE, coachId: '7' })).toBe(true)
    expect(hasSessionFilters({ ...BASE, roomId: '3' })).toBe(true)
  })

  it('isDefaultRange 只在当前范围等于默认范围时为真', () => {
    expect(isDefaultRange(parseReportsQuery({}))).toBe(true)
    expect(isDefaultRange({ ...BASE, from: '2026-01-01' })).toBe(false)
  })
})
