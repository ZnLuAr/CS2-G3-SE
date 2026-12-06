import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import { isEntityId, type EntityId } from '../../shared/api/types'
import type { LogLevel, LogEntryParams } from './api'

export const PAGE_SIZES: readonly number[] = [20, 50, 100]

/** 时间与编号筛选的输入约束；与后端路由的校验范围一致。 */
export const ACTOR_ID_MAX_LENGTH = 19
export const REQUEST_ID_MAX_LENGTH = 64
export const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/

const LEVELS: readonly LogLevel[] = ['INFO', 'WARNING', 'ERROR']

/** 日志页的筛选与分页状态，与地址栏查询参数一一对应；快照标识是页面内存状态，不进地址栏。 */
export interface LogListQuery {
  page: number
  pageSize: number
  start: string
  end: string
  level: LogLevel | undefined
  operation: string
  actorId: string
  requestId: string
}

function text(query: LocationQuery, key: string): string {
  const value = query[key]
  return typeof value === 'string' ? value : ''
}

/** 读取地址栏里的筛选与分页；无效值静默回落到默认值，不报错。 */
export function parseLogQuery(query: LocationQuery): LogListQuery {
  const page = Number(text(query, 'page'))
  const size = Number(text(query, 'pageSize'))
  const level = text(query, 'level')
  const operation = text(query, 'operation').slice(0, 64)
  const actorId = text(query, 'actorId')
  const requestId = text(query, 'requestId').slice(0, REQUEST_ID_MAX_LENGTH)
  const start = text(query, 'start')
  const end = text(query, 'end')
  // 时间窗口成对才有效：单边或有一个不是合法时刻都整组丢弃，避免拿残缺窗口发请求。
  const windowValid = isValidLocalTime(start) && isValidLocalTime(end)
  return {
    page: Number.isInteger(page) && page >= 1 ? page : 1,
    pageSize: PAGE_SIZES.includes(size) ? size : 20,
    start: windowValid ? start : '',
    end: windowValid ? end : '',
    level: LEVELS.includes(level as LogLevel) ? (level as LogLevel) : undefined,
    operation,
    actorId: isEntityId(actorId) ? (actorId as EntityId) : '',
    requestId: UUID_PATTERN.test(requestId) ? requestId : '',
  }
}

/** datetime-local 的值形如 2026-12-06T14:30（或带秒）。 */
function isValidLocalTime(value: string): boolean {
  return /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$/.test(value) && !Number.isNaN(new Date(value).getTime())
}

/** 把筛选与分页写回地址栏；默认值与空筛选不带参数。 */
export function toLogLocationQuery(query: LogListQuery): LocationQueryRaw {
  const result: LocationQueryRaw = {}
  if (query.page !== 1) result.page = String(query.page)
  if (query.pageSize !== 20) result.pageSize = String(query.pageSize)
  if (query.start && query.end) {
    result.start = query.start
    result.end = query.end
  }
  if (query.level) result.level = query.level
  if (query.operation) result.operation = query.operation
  if (query.actorId) result.actorId = query.actorId
  if (query.requestId) result.requestId = query.requestId
  return result
}

export function hasLogFilters(query: LogListQuery): boolean {
  return Boolean(
    (query.start && query.end) || query.level || query.operation || query.actorId || query.requestId,
  )
}

/** 转为条目接口参数：datetime-local 按浏览器时区解析成 UTC ISO 字符串，空筛选项不发送。 */
export function toEntryParams(query: LogListQuery): LogEntryParams {
  return {
    page: query.page,
    pageSize: query.pageSize,
    ...(query.start && query.end
      ? { start: new Date(query.start).toISOString(), end: new Date(query.end).toISOString() }
      : {}),
    level: query.level,
    operation: query.operation || undefined,
    actorId: query.actorId || undefined,
    requestId: query.requestId || undefined,
  }
}

/** 记分牌与「筛选无结果」判断用的筛选摘要；每条一段。 */
export function logFilterSummary(query: LogListQuery): string[] {
  const parts: string[] = []
  if (query.start && query.end) {
    parts.push(`时间 ${formatLocal(query.start)}～${formatLocal(query.end)}`)
  }
  if (query.level) parts.push(`级别 ${query.level}`)
  if (query.operation) parts.push(`操作 ${query.operation}`)
  if (query.actorId) parts.push(`操作者 ${query.actorId}`)
  if (query.requestId) parts.push(`请求 ${query.requestId}`)
  return parts
}

function formatLocal(value: string): string {
  return value.replace('T', ' ')
}
