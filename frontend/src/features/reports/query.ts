import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import { isEntityId } from '../../shared/api/types'
import type {
  CoachStatsParams, ReportWindowParams, RevenueParams, SessionReportStatus, SessionStatsParams,
} from './api'

export const PAGE_SIZES: readonly number[] = [20, 50, 100]
/** 默认范围：今天往前 6 天到今天，共 7 天。 */
export const DEFAULT_RANGE_DAYS = 7
const DEFAULT_PAGE_SIZE = 20

/** 报表页的筛选与分页状态，与地址栏查询参数一一对应。 */
export interface ReportsQuery {
  /** YYYY-MM-DD，含；默认今天往前 6 天。 */
  from: string
  /** YYYY-MM-DD，含；默认今天。 */
  to: string
  status: SessionReportStatus | undefined
  /** '' 表示未筛选。 */
  coachId: string
  roomId: string
  /** 课次表页码。 */
  page: number
  /** 教练表页码。 */
  coachPage: number
  /** 两张表共用。 */
  pageSize: number
}

/** 浏览器本地日期 → YYYY-MM-DD。 */
export function isoDate(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

/** 纯日期运算：走 UTC 组合再格式化，不受夏令时影响。 */
export function addDays(day: string, days: number): string {
  const [year, month, date] = day.split('-').map(Number)
  if (year === undefined || month === undefined || date === undefined
    || !Number.isInteger(year) || !Number.isInteger(month) || !Number.isInteger(date)) return day
  return isoDate(new Date(Date.UTC(year, month - 1, date + days)))
}

/** 默认统计范围：今天往前 6 天到今天。 */
export function defaultRange(today = new Date()): { from: string; to: string } {
  const to = isoDate(today)
  return { from: addDays(to, -(DEFAULT_RANGE_DAYS - 1)), to }
}

/** 形状是 YYYY-MM-DD 且是真实日历日期。 */
export function isIsoDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  return addDays(value, 0) === value
}

/** 字符串日期先后：都是合法日期时 a 是否早于 b。 */
function isBefore(a: string, b: string): boolean {
  return Date.parse(`${a}T00:00:00Z`) < Date.parse(`${b}T00:00:00Z`)
}

function text(query: LocationQuery, key: string): string {
  const value = query[key]
  return typeof value === 'string' ? value : ''
}

function positiveInt(query: LocationQuery, key: string): number | undefined {
  const value = Number(text(query, key))
  return Number.isInteger(value) && value >= 1 ? value : undefined
}

/** 读取地址栏里的筛选与分页；无效值静默回落到默认值，不报错。 */
export function parseReportsQuery(query: LocationQuery): ReportsQuery {
  const fallback = defaultRange()
  const rawFrom = text(query, 'from')
  const rawTo = text(query, 'to')
  // 范围两个日期要么都合法且先后正确，要么整体回落默认范围。
  const rangeOk = isIsoDate(rawFrom) && isIsoDate(rawTo) && !isBefore(rawTo, rawFrom)
  const status = text(query, 'status')
  const page = positiveInt(query, 'page')
  const coachPage = positiveInt(query, 'coachPage')
  const pageSize = Number(text(query, 'pageSize'))
  return {
    from: rangeOk ? rawFrom : fallback.from,
    to: rangeOk ? rawTo : fallback.to,
    status: status === 'scheduled' || status === 'completed' || status === 'cancelled' ? status : undefined,
    coachId: isEntityId(text(query, 'coachId')) ? text(query, 'coachId') : '',
    roomId: isEntityId(text(query, 'roomId')) ? text(query, 'roomId') : '',
    page: page ?? 1,
    coachPage: coachPage ?? 1,
    pageSize: PAGE_SIZES.includes(pageSize) ? pageSize : DEFAULT_PAGE_SIZE,
  }
}

/** 把筛选与分页写回地址栏；默认值与空值（回落默认范围的写法）不带参数。 */
export function toLocationQuery(query: ReportsQuery): LocationQueryRaw {
  const result: LocationQueryRaw = {}
  const fallback = defaultRange()
  if (query.from && query.from !== fallback.from) result.from = query.from
  if (query.to && query.to !== fallback.to) result.to = query.to
  if (query.status) result.status = query.status
  if (query.coachId) result.coachId = query.coachId
  if (query.roomId) result.roomId = query.roomId
  if (query.page !== 1) result.page = String(query.page)
  if (query.coachPage !== 1) result.coachPage = String(query.coachPage)
  if (query.pageSize !== DEFAULT_PAGE_SIZE) result.pageSize = String(query.pageSize)
  return result
}

/** 页面选的含首尾日期区间 → 接口的前含后不含窗口：end 加一天。 */
export function toWindowParams(from: string, to: string): ReportWindowParams {
  return { start: from, end: addDays(to, 1) }
}

export function toRevenueParams(query: ReportsQuery): RevenueParams {
  return toWindowParams(query.from, query.to)
}

/** 课次统计参数：空筛选项不带键；窗口本页始终带默认范围，所以总是存在。 */
export function toSessionParams(query: ReportsQuery): SessionStatsParams {
  return {
    ...toWindowParams(query.from, query.to),
    coachId: query.coachId || undefined,
    roomId: query.roomId || undefined,
    status: query.status,
    page: query.page,
    pageSize: query.pageSize,
  }
}

export function toCoachParams(query: ReportsQuery): CoachStatsParams {
  return { ...toWindowParams(query.from, query.to), page: query.coachPage, pageSize: query.pageSize }
}

/** 状态、教练编号、场地编号任一生效即视为有筛选。 */
export function hasSessionFilters(query: ReportsQuery): boolean {
  return Boolean(query.status || query.coachId || query.roomId)
}

/** 当前范围是否就是默认的最近 7 天：是则「最近 7 天」按钮不显示。 */
export function isDefaultRange(query: ReportsQuery): boolean {
  const fallback = defaultRange()
  return query.from === fallback.from && query.to === fallback.to
}
