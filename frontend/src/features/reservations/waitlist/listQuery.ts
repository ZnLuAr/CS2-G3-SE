import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import { isEntityId } from '../../../shared/api/types'
import type { WaitlistListParams, WaitlistStatus } from './api'

export const PAGE_SIZES: readonly number[] = [20, 50, 100]
/** 加入候补待核实记录的处理页：横幅的「去处理」与本页面板都落在这里。 */
export const WAITLIST_PATH = '/waitlist'

/** 地址栏里的状态值，`all` 表示不筛（不发送）。 */
export type WaitlistStatusView = WaitlistStatus | 'all'

/** 候补列表的筛选与分页状态，与地址栏查询参数一一对应。 */
export interface WaitlistListQuery {
  page: number
  pageSize: number
  status: WaitlistStatusView
  /** 会员筛选：前台页从地址栏读取，会员页固定为空串（服务端强制只看本人）。 */
  memberId: string
  /** 课次筛选：前台页从地址栏读取，会员页不用。 */
  sessionId: string
}

function text(query: LocationQuery, key: string): string {
  const value = query[key]
  return typeof value === 'string' ? value : ''
}

function isValidStatus(value: string): value is WaitlistStatus {
  return value === 'waiting' || value === 'promoted' || value === 'cancelled' || value === 'closed'
}

/** 读取地址栏里的状态、编号与分页；无效值回落到默认值，不报错。 */
export function parseWaitlistListQuery(query: LocationQuery, scope: 'member' | 'front'): WaitlistListQuery {
  const page = Number(text(query, 'page'))
  const size = Number(text(query, 'pageSize'))
  const status = text(query, 'status')
  return {
    page: Number.isInteger(page) && page >= 1 ? page : 1,
    pageSize: PAGE_SIZES.includes(size) ? size : 20,
    status: isValidStatus(status) || status === 'all' ? status as WaitlistStatusView : 'all',
    memberId: scope === 'front' && isEntityId(text(query, 'memberId')) ? text(query, 'memberId') : '',
    sessionId: scope === 'front' && isEntityId(text(query, 'sessionId')) ? text(query, 'sessionId') : '',
  }
}

/** 把筛选与分页写回地址栏；默认值不带参数，「全部」不写 status。 */
export function toWaitlistLocationQuery(query: WaitlistListQuery, scope: 'member' | 'front'): LocationQueryRaw {
  const result: LocationQueryRaw = {}
  if (query.page !== 1) result.page = String(query.page)
  if (query.pageSize !== 20) result.pageSize = String(query.pageSize)
  if (query.status !== 'all') result.status = query.status
  if (scope === 'front') {
    if (query.memberId) result.memberId = query.memberId
    if (query.sessionId) result.sessionId = query.sessionId
  }
  return result
}

export function hasWaitlistFilters(query: WaitlistListQuery, scope: 'member' | 'front'): boolean {
  if (query.status !== 'all') return true
  return scope === 'front' && (Boolean(query.memberId) || Boolean(query.sessionId))
}

/** 转为列表接口参数：状态「全部」不发送；排序由服务端定为加入时刻升序，第一行即队首。 */
export function toWaitlistListParams(query: WaitlistListQuery, scope: 'member' | 'front'): WaitlistListParams {
  const params: WaitlistListParams = { page: query.page, pageSize: query.pageSize }
  if (query.status !== 'all') params.status = query.status
  if (scope === 'front') {
    if (query.memberId) params.memberId = query.memberId
    if (query.sessionId) params.sessionId = query.sessionId
  }
  return params
}
