import { describe, expect, it } from 'vitest'
import {
  addOneDay, hasSessionFilters, isCalendarDate, parseSessionListQuery,
  toSessionListParams, toSessionLocationQuery,
} from '../../src/features/courses/sessions/listQuery'

describe('课表查询参数', () => {
  it('从地址栏读取日期与分页，无效值回落默认', () => {
    expect(parseSessionListQuery({}, 'member')).toEqual({
      page: 1, pageSize: 20, start: '', end: '', status: 'scheduled', coachId: '',
    })
    expect(parseSessionListQuery({ page: '0', pageSize: '30' }, 'coach')).toMatchObject({ page: 1, pageSize: 20 })
    expect(parseSessionListQuery({ page: '3', pageSize: '100', start: '2099-01-05', end: '2099-01-06' }, 'member'))
      .toMatchObject({ page: 3, pageSize: 100, start: '2099-01-05', end: '2099-01-06' })
    // 无效日期回落为空，不部分生效。
    expect(parseSessionListQuery({ start: '2099-02-30', end: '2099-01-06' }, 'member')).toMatchObject({ start: '', end: '' })
    expect(parseSessionListQuery({ start: '2099-1-5', end: '2099-01-06' }, 'member')).toMatchObject({ start: '', end: '' })
  })

  it('日期只带一个或次序颠倒时两个都置空', () => {
    expect(parseSessionListQuery({ start: '2099-01-05' }, 'member')).toMatchObject({ start: '', end: '' })
    expect(parseSessionListQuery({ end: '2099-01-06' }, 'member')).toMatchObject({ start: '', end: '' })
    expect(parseSessionListQuery({ start: '2099-01-06', end: '2099-01-05' }, 'coach')).toMatchObject({ start: '', end: '' })
    expect(parseSessionListQuery({ start: '2099-01-05', end: '2099-01-05' }, 'coach')).toMatchObject({ start: '2099-01-05', end: '2099-01-05' })
  })

  it('起止都是 9999-12-31 时按无效日期处理：单日窗口发不出请求，两个都置空', () => {
    // 结束日期 9999-12-31 无法再加一天，接口只接受 start < end，起止相同就成了发不出去的窗口。
    expect(parseSessionListQuery({ start: '9999-12-31', end: '9999-12-31' }, 'member')).toMatchObject({ start: '', end: '' })
    expect(parseSessionListQuery({ start: '9999-12-31', end: '9999-12-31' }, 'coach')).toMatchObject({ start: '', end: '' })
    // 普通单日范围不受影响：发送时结束日期照常加一天。
    const singleDay = parseSessionListQuery({ start: '2026-12-08', end: '2026-12-08' }, 'member')
    expect(toSessionListParams(singleDay, 'member')).toMatchObject({ start: '2026-12-08', end: '2026-12-09' })
  })

  it('会员忽略地址栏里的 status 与 coachId 无效值；教练未带 status 时默认已排课，all 表示全部', () => {
    expect(parseSessionListQuery({ status: 'completed', coachId: '13' }, 'member'))
      .toMatchObject({ status: 'scheduled', coachId: '13' })
    expect(parseSessionListQuery({ status: 'completed', coachId: '13' }, 'coach'))
      .toMatchObject({ status: 'completed', coachId: '' })
    expect(parseSessionListQuery({ status: 'all' }, 'coach')).toMatchObject({ status: 'all' })
    expect(parseSessionListQuery({}, 'coach')).toMatchObject({ status: 'scheduled' })
    expect(parseSessionListQuery({ status: 'done' }, 'coach')).toMatchObject({ status: 'scheduled' })
    expect(parseSessionListQuery({ coachId: 'abc' }, 'member')).toMatchObject({ coachId: '' })
    expect(parseSessionListQuery({ coachId: '013' }, 'member')).toMatchObject({ coachId: '' })
  })

  it('默认值不写回地址栏', () => {
    const memberDefaults = parseSessionListQuery({}, 'member')
    expect(toSessionLocationQuery(memberDefaults, 'member')).toEqual({})
    expect(toSessionListParams(memberDefaults, 'member')).toEqual({ page: 1, pageSize: 20, status: 'scheduled' })

    const coachDefaults = parseSessionListQuery({}, 'coach')
    expect(toSessionLocationQuery(coachDefaults, 'coach')).toEqual({})
    expect(toSessionListParams(coachDefaults, 'coach')).toEqual({ page: 1, pageSize: 20, status: 'scheduled' })

    const coachAll = parseSessionListQuery({ status: 'all', page: '2', pageSize: '50' }, 'coach')
    expect(toSessionLocationQuery(coachAll, 'coach')).toEqual({ page: '2', pageSize: '50', status: 'all' })
    expect(toSessionListParams(coachAll, 'coach')).toEqual({ page: 2, pageSize: 50 })

    const dated = parseSessionListQuery({ start: '2099-01-05', end: '2099-01-06', coachId: '13' }, 'member')
    expect(toSessionLocationQuery(dated, 'member')).toEqual({ start: '2099-01-05', end: '2099-01-06', coachId: '13' })
  })

  it('发送时结束日期加一天：跨月、跨年、闰日', () => {
    const params = (start: string, end: string) => toSessionListParams(parseSessionListQuery({ start, end }, 'member'), 'member')
    expect(params('2099-01-05', '2099-01-06')).toMatchObject({ start: '2099-01-05', end: '2099-01-07' })
    expect(params('2026-01-31', '2026-01-31')).toMatchObject({ start: '2026-01-31', end: '2026-02-01' })
    expect(params('2026-12-31', '2026-12-31')).toMatchObject({ start: '2026-12-31', end: '2027-01-01' })
    expect(params('2028-02-28', '2028-02-28')).toMatchObject({ start: '2028-02-28', end: '2028-02-29' })
    expect(addOneDay('2099-12-31')).toBe('2100-01-01')
  })

  it('结束日期是 9999-12-31 时原样发送：界面与请求一致，只是最后一天不含在内', () => {
    const params = toSessionListParams(parseSessionListQuery({ start: '9999-12-30', end: '9999-12-31' }, 'member'), 'member')
    expect(params).toEqual({ page: 1, pageSize: 20, status: 'scheduled', start: '9999-12-30', end: '9999-12-31' })
  })

  it('hasSessionFilters：会员页看日期或教练，教练页只看日期', () => {
    expect(hasSessionFilters(parseSessionListQuery({}, 'member'), 'member')).toBe(false)
    expect(hasSessionFilters(parseSessionListQuery({ start: '2099-01-05', end: '2099-01-06' }, 'member'), 'member')).toBe(true)
    expect(hasSessionFilters(parseSessionListQuery({ coachId: '13' }, 'member'), 'member')).toBe(true)
    expect(hasSessionFilters(parseSessionListQuery({ status: 'all' }, 'coach'), 'coach')).toBe(false)
    expect(hasSessionFilters(parseSessionListQuery({ start: '2099-01-05', end: '2099-01-06' }, 'coach'), 'coach')).toBe(true)
  })

  it('isCalendarDate 拒绝非真实日期', () => {
    expect(isCalendarDate('2026-02-28')).toBe(true)
    expect(isCalendarDate('2028-02-29')).toBe(true)
    expect(isCalendarDate('2026-02-30')).toBe(false)
    expect(isCalendarDate('2027-02-29')).toBe(false)
    expect(isCalendarDate('2026-1-1')).toBe(false)
    expect(isCalendarDate('20260101')).toBe(false)
    expect(isCalendarDate('')).toBe(false)
  })
})
