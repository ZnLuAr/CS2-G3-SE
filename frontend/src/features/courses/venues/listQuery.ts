import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import type { RoomListParams } from './api'

export const PAGE_SIZES: readonly number[] = [20, 50, 100]
export const KEYWORD_MAX_LENGTH = 100

/** 列表页的筛选与分页状态，与地址栏查询参数一一对应。 */
export interface RoomListQuery {
  page: number
  pageSize: number
  keyword: string
  isActive: boolean | undefined
}

function text(query: LocationQuery, key: string): string {
  const value = query[key]
  return typeof value === 'string' ? value : ''
}

/** 读取地址栏里的筛选与分页；无效值回落到默认值，不报错。 */
export function parseListQuery(query: LocationQuery): RoomListQuery {
  const page = Number(text(query, 'page'))
  const size = Number(text(query, 'pageSize'))
  const active = text(query, 'isActive')
  return {
    page: Number.isInteger(page) && page >= 1 ? page : 1,
    pageSize: PAGE_SIZES.includes(size) ? size : 20,
    keyword: text(query, 'keyword').trim().slice(0, KEYWORD_MAX_LENGTH),
    isActive: active === 'true' ? true : active === 'false' ? false : undefined,
  }
}

/** 把筛选与分页写回地址栏；默认值不带参数。 */
export function toLocationQuery(query: RoomListQuery): LocationQueryRaw {
  const result: LocationQueryRaw = {}
  if (query.page !== 1) result.page = String(query.page)
  if (query.pageSize !== 20) result.pageSize = String(query.pageSize)
  if (query.keyword) result.keyword = query.keyword
  if (query.isActive !== undefined) result.isActive = String(query.isActive)
  return result
}

export function hasListFilters(query: RoomListQuery): boolean {
  return Boolean(query.keyword || query.isActive !== undefined)
}

/** 转为列表接口参数：空筛选项不发送。 */
export function toListParams(query: RoomListQuery): RoomListParams {
  return {
    page: query.page,
    pageSize: query.pageSize,
    keyword: query.keyword || undefined,
    isActive: query.isActive,
  }
}
