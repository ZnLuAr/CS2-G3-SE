import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import { isEntityId } from '../../../shared/api/types'
import type { CourseSessionListParams, SessionStatus } from './api'

export const PAGE_SIZES: readonly number[] = [20, 50, 100]

/** 教练课表的状态视图：地址栏里的分段值，`all` 表示不筛（不发送）。 */
export type SessionStatusView = SessionStatus | 'all'

/** 会员或教练课表的筛选与分页状态，与地址栏查询参数一一对应。 */
export interface SessionListQuery {
  page: number
  pageSize: number
  start: string
  end: string
  status: SessionStatusView
  coachId: string
}

/** 教练课表的默认状态视图是「已排课」：首页落在还没结束的课次上，地址栏不带参数。 */
export const DEFAULT_STATUS_VIEW: SessionStatusView = 'scheduled'

function text(query: LocationQuery, key: string): string {
  const value = query[key]
  return typeof value === 'string' ? value : ''
}

/** 匹配 YYYY-MM-DD 且是真实公历日期。 */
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

/** 读取地址栏里的日期、状态、教练与分页；无效值回落到默认值，不报错。起止都是 9999-12-31 时单日窗口发不出合法请求，同样按无效处理。 */
export function parseSessionListQuery(query: LocationQuery, role: 'member' | 'coach'): SessionListQuery {
  const page = Number(text(query, 'page'))
  const size = Number(text(query, 'pageSize'))
  const start = text(query, 'start')
  const end = text(query, 'end')
  const status = text(query, 'status')
  const coachId = text(query, 'coachId')
  // 日期成对、次序正确且不是 9999-12-31 单日窗口才一起生效，否则两个都置空：
  // 起止都是最大日期时结束日期无法再加一天，接口只接受 start < end，这样的窗口发不出去。
  const datesValid = start !== '' && end !== '' && isCalendarDate(start) && isCalendarDate(end) && start <= end
    && !(start === '9999-12-31' && end === '9999-12-31')
  // 会员一律不带状态；教练的 scheduled 与没带都表示已排课，其他值按已排课。
  const statusView: SessionStatusView = role === 'member' ? 'scheduled'
    : status === 'completed' || status === 'cancelled' || status === 'all' ? status
      : DEFAULT_STATUS_VIEW
  return {
    page: Number.isInteger(page) && page >= 1 ? page : 1,
    pageSize: PAGE_SIZES.includes(size) ? size : 20,
    start: datesValid ? start : '',
    end: datesValid ? end : '',
    status: statusView,
    // 教练页忽略地址栏里的 coachId：按可见范围教练只能看本人课表。
    coachId: role === 'member' && isEntityId(coachId) ? coachId : '',
  }
}

/** 把筛选与分页写回地址栏；默认值不带参数，「全部」写 status=all。 */
export function toSessionLocationQuery(query: SessionListQuery, role: 'member' | 'coach'): LocationQueryRaw {
  const result: LocationQueryRaw = {}
  if (query.page !== 1) result.page = String(query.page)
  if (query.pageSize !== 20) result.pageSize = String(query.pageSize)
  if (query.start && query.end) {
    result.start = query.start
    result.end = query.end
  }
  if (role === 'coach' && query.status !== DEFAULT_STATUS_VIEW) result.status = query.status
  if (role === 'member' && query.coachId) result.coachId = query.coachId
  return result
}

/** 会员页看日期或教练；教练页的状态是视图选择，不算筛选条件。 */
export function hasSessionFilters(query: SessionListQuery, role: 'member' | 'coach'): boolean {
  return Boolean(query.start && query.end) || (role === 'member' && Boolean(query.coachId))
}

/**
 * 转为列表接口参数：日期窗口前含后不含（结束日期加一天），已排课发送 scheduled，「全部」不带。
 * 结束日期是最大日期 9999-12-31 时加一天会溢出，改为原样发送：界面显示的筛选与请求一致，只是最后一天不含在内。
 * 起止都是 9999-12-31 的单日窗口在解析与表单校验处已被拒绝，不会带着这个组合走到这里。
 */
export function toSessionListParams(query: SessionListQuery, role: 'member' | 'coach'): CourseSessionListParams {
  const params: CourseSessionListParams = { page: query.page, pageSize: query.pageSize }
  if (query.start && query.end) {
    params.start = query.start
    params.end = query.end === '9999-12-31' ? query.end : addOneDay(query.end)
  }
  if (query.status !== 'all') params.status = query.status
  if (role === 'member' && query.coachId) params.coachId = query.coachId
  return params
}

export function sessionDetailPath(sessionId: string): string {
  return `/sessions/${sessionId}`
}
