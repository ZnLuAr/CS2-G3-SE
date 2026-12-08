import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import { isEntityId } from '../../../shared/api/types'
import type { BookingListParams, BookingStatus } from './api'

export const PAGE_SIZES: readonly number[] = [20, 50, 100]
/** 预约与取消待核实记录的处理页：横幅的「去处理」与本页面板都落在这里。 */
export const BOOKINGS_PATH = '/bookings'

/** 地址栏里的状态值，`all` 表示不筛（不发送）。 */
export type BookingStatusView = BookingStatus | 'all'

/** 预约列表的筛选与分页状态，与地址栏查询参数一一对应。 */
export interface BookingListQuery {
  page: number
  pageSize: number
  status: BookingStatusView
  start: string
  end: string
  /** 会员页固定为空串（服务端强制只看本人）；前台页从地址栏读取。 */
  memberId: string
  /** 课次筛选：前台页从地址栏读取，会员页不用。 */
  sessionId: string
}

function text(query: LocationQuery, key: string): string {
  const value = query[key]
  return typeof value === 'string' ? value : ''
}

/** 匹配 YYYY-MM-DD 且是真实公历日期（与课表列表同一窗口语义）。 */
export function isCalendarDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const year = Number(value.slice(0, 4))
  const month = Number(value.slice(5, 7))
  const day = Number(value.slice(8, 10))
  const parsed = new Date(Date.UTC(year, month - 1, day))
  return parsed.getUTCFullYear() === year && parsed.getUTCMonth() === month - 1 && parsed.getUTCDate() === day
}

/** 纯函数加一天（跨月、跨年、闰日都正确）；输入保证是合法日历日期。 */
export function addOneDay(value: string): string {
  const year = Number(value.slice(0, 4))
  const month = Number(value.slice(5, 7))
  const day = Number(value.slice(8, 10))
  const next = new Date(Date.UTC(year, month - 1, day + 1))
  const pad = (part: number): string => String(part).padStart(2, '0')
  return `${next.getUTCFullYear()}-${pad(next.getUTCMonth() + 1)}-${pad(next.getUTCDate())}`
}

function isValidStatus(value: string): value is BookingStatus {
  return value === 'reserved' || value === 'checked_in' || value === 'completed' || value === 'cancelled' || value === 'no_show'
}

/** 读取地址栏里的日期、状态与编号；无效值回落到默认值，不报错。日期成对、次序正确才一起生效，否则两个都置空。 */
export function parseBookingListQuery(query: LocationQuery, scope: 'member' | 'front'): BookingListQuery {
  const page = Number(text(query, 'page'))
  const size = Number(text(query, 'pageSize'))
  const status = text(query, 'status')
  const start = text(query, 'start')
  const end = text(query, 'end')
  // 起止都是最大日期 9999-12-31 时结束日期无法再加一天，接口只接受 start < end，这样的窗口发不出去，同样按无效处理。
  const datesValid = start !== '' && end !== '' && isCalendarDate(start) && isCalendarDate(end) && start <= end
    && !(start === '9999-12-31' && end === '9999-12-31')
  return {
    page: Number.isInteger(page) && page >= 1 ? page : 1,
    pageSize: PAGE_SIZES.includes(size) ? size : 20,
    status: isValidStatus(status) || status === 'all' ? status as BookingStatusView : 'all',
    start: datesValid ? start : '',
    end: datesValid ? end : '',
    memberId: scope === 'front' && isEntityId(text(query, 'memberId')) ? text(query, 'memberId') : '',
    sessionId: scope === 'front' && isEntityId(text(query, 'sessionId')) ? text(query, 'sessionId') : '',
  }
}

/** 把筛选与分页写回地址栏；默认值不带参数，「全部」不写 status。 */
export function toBookingLocationQuery(query: BookingListQuery, scope: 'member' | 'front'): LocationQueryRaw {
  const result: LocationQueryRaw = {}
  if (query.page !== 1) result.page = String(query.page)
  if (query.pageSize !== 20) result.pageSize = String(query.pageSize)
  if (query.status !== 'all') result.status = query.status
  if (query.start && query.end) {
    result.start = query.start
    result.end = query.end
  }
  if (scope === 'front') {
    if (query.memberId) result.memberId = query.memberId
    if (query.sessionId) result.sessionId = query.sessionId
  }
  return result
}

export function hasBookingFilters(query: BookingListQuery, scope: 'member' | 'front'): boolean {
  const dated = Boolean(query.start && query.end)
  if (scope === 'member') return dated || query.status !== 'all'
  return dated || query.status !== 'all' || Boolean(query.memberId) || Boolean(query.sessionId)
}

/**
 * 转为列表接口参数：日期窗口前含后不含（结束日期加一天），状态「全部」不发送。
 * 结束日期是 9999-12-31 时加一天会溢出，改为原样发送：界面显示的筛选与请求一致，只是最后一天不含在内。
 * 起止都是 9999-12-31 的组合在解析与表单校验处已被拒绝，不会走到这里。
 */
export function toBookingListParams(query: BookingListQuery, scope: 'member' | 'front'): BookingListParams {
  const params: BookingListParams = { page: query.page, pageSize: query.pageSize }
  if (query.status !== 'all') params.status = query.status
  if (query.start && query.end) {
    params.start = query.start
    params.end = query.end === '9999-12-31' ? query.end : addOneDay(query.end)
  }
  if (scope === 'front') {
    if (query.memberId) params.memberId = query.memberId
    if (query.sessionId) params.sessionId = query.sessionId
  }
  return params
}
