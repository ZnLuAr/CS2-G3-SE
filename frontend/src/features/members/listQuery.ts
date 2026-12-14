import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import { isEntityId } from '../../shared/api/types'
import type { MemberListParams, MemberStatus } from './api'

export const PAGE_SIZES: readonly number[] = [20, 50, 100]
export const KEYWORD_MAX_LENGTH = 100
export const CREATE_MEMBER_PATH = '/front/members/new'

/** 列表页的筛选与分页状态，与地址栏查询参数一一对应。 */
export interface MemberListQuery {
  page: number
  pageSize: number
  keyword: string
  memberId: string
  status: MemberStatus | undefined
}

function text(query: LocationQuery, key: string): string {
  const value = query[key]
  return typeof value === 'string' ? value : ''
}

/** 读取地址栏里的筛选与分页；无效值回落到默认值，不报错。 */
export function parseListQuery(query: LocationQuery): MemberListQuery {
  const page = Number(text(query, 'page'))
  const size = Number(text(query, 'pageSize'))
  const status = text(query, 'status')
  const memberId = text(query, 'memberId')
  return {
    page: Number.isInteger(page) && page >= 1 ? page : 1,
    pageSize: PAGE_SIZES.includes(size) ? size : 20,
    keyword: text(query, 'keyword').trim().slice(0, KEYWORD_MAX_LENGTH),
    memberId: isEntityId(memberId) ? memberId : '',
    status: status === 'active' || status === 'archived' ? status : undefined,
  }
}

/** 把筛选与分页写回地址栏；默认值不带参数。 */
export function toLocationQuery(query: MemberListQuery): LocationQueryRaw {
  const result: LocationQueryRaw = {}
  if (query.page !== 1) result.page = String(query.page)
  if (query.pageSize !== 20) result.pageSize = String(query.pageSize)
  if (query.keyword) result.keyword = query.keyword
  if (query.memberId) result.memberId = query.memberId
  if (query.status) result.status = query.status
  return result
}

export function hasListFilters(query: MemberListQuery): boolean {
  return Boolean(query.keyword || query.memberId || query.status)
}

/** 转为列表接口参数：空筛选项不发送。 */
export function toListParams(query: MemberListQuery): MemberListParams {
  return {
    page: query.page,
    pageSize: query.pageSize,
    memberId: query.memberId || undefined,
    keyword: query.keyword || undefined,
    status: query.status,
  }
}

export function memberDetailPath(memberId: string): string {
  return `/front/members/${memberId}`
}
