import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import type { EquipmentListParams, EquipmentStatus } from './api'

export const PAGE_SIZES: readonly number[] = [20, 50, 100]
export const KEYWORD_MAX_LENGTH = 100
export const CREATE_EQUIPMENT_PATH = '/admin/equipment/new'
export const ADMIN_EQUIPMENT_LIST_PATH = '/admin/equipment'

/** 列表页的筛选与分页状态，与地址栏查询参数一一对应。 */
export interface EquipmentListQuery {
  page: number
  pageSize: number
  keyword: string
  status: EquipmentStatus | undefined
}

function text(query: LocationQuery, key: string): string {
  const value = query[key]
  return typeof value === 'string' ? value : ''
}

/** 读取地址栏里的筛选与分页；无效值回落到默认值，不报错。 */
export function parseListQuery(query: LocationQuery): EquipmentListQuery {
  const page = Number(text(query, 'page'))
  const size = Number(text(query, 'pageSize'))
  const status = text(query, 'status')
  return {
    page: Number.isInteger(page) && page >= 1 ? page : 1,
    pageSize: PAGE_SIZES.includes(size) ? size : 20,
    keyword: text(query, 'keyword').trim().slice(0, KEYWORD_MAX_LENGTH),
    status: status === 'available' || status === 'maintenance' || status === 'retired' ? status : undefined,
  }
}

/** 把筛选与分页写回地址栏；默认值不带参数。 */
export function toLocationQuery(query: EquipmentListQuery): LocationQueryRaw {
  const result: LocationQueryRaw = {}
  if (query.page !== 1) result.page = String(query.page)
  if (query.pageSize !== 20) result.pageSize = String(query.pageSize)
  if (query.keyword) result.keyword = query.keyword
  if (query.status) result.status = query.status
  return result
}

export function hasListFilters(query: EquipmentListQuery): boolean {
  return Boolean(query.keyword || query.status)
}

/** 转为列表接口参数：空筛选项不发送。 */
export function toListParams(query: EquipmentListQuery): EquipmentListParams {
  return {
    page: query.page,
    pageSize: query.pageSize,
    keyword: query.keyword || undefined,
    status: query.status,
  }
}

export function equipmentDetailPath(equipmentId: string): string {
  return `/equipment/${equipmentId}`
}

export function equipmentEditPath(equipmentId: string): string {
  return `/admin/equipment/${equipmentId}/edit`
}

export function equipmentFaultReportPath(equipmentId: string): string {
  return `/equipment/${equipmentId}/fault-report`
}
