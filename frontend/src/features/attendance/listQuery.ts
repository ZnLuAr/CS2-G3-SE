import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import { addOneDay, isCalendarDate } from '../courses/sessions/listQuery'

export const PAGE_SIZES: readonly number[] = [20, 50, 100]

/** 到课列表的状态视图：地址栏里的分段值，`all` 表示不筛（不发送）。 */
export type AttendanceStatusView = 'all' | 'scheduled' | 'completed' | 'cancelled'

/** 到课列表的筛选与分页状态，与地址栏查询参数一一对应。 */
export interface AttendanceListQuery {
  page: number
  pageSize: number
  start: string
  end: string
  status: AttendanceStatusView
}

/**
 * 到课列表的默认状态视图是「全部」：到课处理多发生在下课后的课次，
 * 与课表页默认「已排课」不同（地址栏不带参数）。
 */
export const DEFAULT_STATUS_VIEW = 'all' as const

function text(query: LocationQuery, key: string): string {
  const value = query[key]
  return typeof value === 'string' ? value : ''
}

/** 读取地址栏里的日期、状态与分页；无效值回落到默认值，不报错。起止都是 9999-12-31 时单日窗口发不出合法请求，同样按无效处理。 */
export function parseAttendanceListQuery(query: LocationQuery): AttendanceListQuery {
  const page = Number(text(query, 'page'))
  const size = Number(text(query, 'pageSize'))
  const start = text(query, 'start')
  const end = text(query, 'end')
  const status = text(query, 'status')
  // 日期成对、次序正确且不是 9999-12-31 单日窗口才一起生效，否则两个都置空：
  // 起止都是最大日期时结束日期无法再加一天，接口只接受 start < end，这样的窗口发不出去。
  const datesValid = start !== '' && end !== '' && isCalendarDate(start) && isCalendarDate(end) && start <= end
    && !(start === '9999-12-31' && end === '9999-12-31')
  return {
    page: Number.isInteger(page) && page >= 1 ? page : 1,
    pageSize: PAGE_SIZES.includes(size) ? size : 20,
    start: datesValid ? start : '',
    end: datesValid ? end : '',
    status: status === 'scheduled' || status === 'completed' || status === 'cancelled' ? status : DEFAULT_STATUS_VIEW,
  }
}

/** 把筛选与分页写回地址栏；默认值不带参数，「全部」不写 status。 */
export function toAttendanceLocationQuery(query: AttendanceListQuery): LocationQueryRaw {
  const result: LocationQueryRaw = {}
  if (query.page !== 1) result.page = String(query.page)
  if (query.pageSize !== 20) result.pageSize = String(query.pageSize)
  if (query.start && query.end) {
    result.start = query.start
    result.end = query.end
  }
  if (query.status !== DEFAULT_STATUS_VIEW) result.status = query.status
  return result
}

/** 有日期窗口或状态不是「全部」时显示「清除筛选」。 */
export function hasAttendanceFilters(query: AttendanceListQuery): boolean {
  return Boolean(query.start && query.end) || query.status !== DEFAULT_STATUS_VIEW
}

/**
 * 转为列表接口参数：日期窗口前含后不含（结束日期加一天），「全部」不发送状态。
 * 结束日期是最大日期 9999-12-31 时加一天会溢出，改为原样发送：界面显示的筛选与请求一致，只是最后一天不含在内。
 * 起止都是 9999-12-31 的单日窗口在解析与表单校验处已被拒绝，不会带着这个组合走到这里。
 */
export function toAttendanceListParams(query: AttendanceListQuery) {
  const params: { page: number; pageSize: number; start?: string; end?: string; status?: 'scheduled' | 'completed' | 'cancelled' } = {
    page: query.page,
    pageSize: query.pageSize,
  }
  if (query.start && query.end) {
    params.start = query.start
    params.end = query.end === '9999-12-31' ? query.end : addOneDay(query.end)
  }
  if (query.status !== 'all') params.status = query.status
  return params
}

/** 清除筛选后的地址栏：全部回到默认值，不携带任何参数。 */
export function clearedAttendanceQuery(): AttendanceListQuery {
  return { page: 1, pageSize: 20, start: '', end: '', status: DEFAULT_STATUS_VIEW }
}
