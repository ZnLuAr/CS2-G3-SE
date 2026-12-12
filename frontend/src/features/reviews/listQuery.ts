import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import { isEntityId } from '../../shared/api/types'
import type { ReviewListParams } from './api'

export const PAGE_SIZES: readonly number[] = [20, 50, 100]

/** 列表页的筛选与分页状态，与地址栏查询参数一一对应；memberId/coachId 只有管理员页使用。 */
export interface ReviewListQuery {
  page: number
  pageSize: number
  memberId: string
  coachId: string
}

function text(query: LocationQuery, key: string): string {
  const value = query[key]
  return typeof value === 'string' ? value : ''
}

/** 读取地址栏里的筛选与分页；无效值回落到默认值，不报错。 */
export function parseListQuery(query: LocationQuery): ReviewListQuery {
  const page = Number(text(query, 'page'))
  const size = Number(text(query, 'pageSize'))
  const memberId = text(query, 'memberId')
  const coachId = text(query, 'coachId')
  return {
    page: Number.isInteger(page) && page >= 1 ? page : 1,
    pageSize: PAGE_SIZES.includes(size) ? size : 20,
    memberId: isEntityId(memberId) ? memberId : '',
    coachId: isEntityId(coachId) ? coachId : '',
  }
}

/** 把筛选与分页写回地址栏；默认值不带参数。 */
export function toLocationQuery(query: ReviewListQuery): LocationQueryRaw {
  const result: LocationQueryRaw = {}
  if (query.page !== 1) result.page = String(query.page)
  if (query.pageSize !== 20) result.pageSize = String(query.pageSize)
  if (query.memberId) result.memberId = query.memberId
  if (query.coachId) result.coachId = query.coachId
  return result
}

export function hasListFilters(query: ReviewListQuery): boolean {
  return Boolean(query.memberId || query.coachId)
}

/** 转为列表接口参数：空筛选项不发送。 */
export function toListParams(query: ReviewListQuery): ReviewListParams {
  return {
    page: query.page,
    pageSize: query.pageSize,
    memberId: query.memberId || undefined,
    coachId: query.coachId || undefined,
  }
}
