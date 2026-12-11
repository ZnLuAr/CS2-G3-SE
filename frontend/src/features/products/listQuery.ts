import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import type { EntityId } from '../../shared/api/types'
import type { ProductListQuery, ProductType } from './api'

export const PAGE_SIZES: readonly number[] = [20, 50, 100]
export const KEYWORD_MAX_LENGTH = 100
export const ADMIN_PRODUCTS_PATH = '/admin/products'
export const ADMIN_PRODUCTS_NEW_PATH = '/admin/products/new'

/** 列表页的筛选、分页与产品类别状态，与地址栏查询参数一一对应。 */
export interface ProductListState {
  page: number
  pageSize: number
  keyword: string
  /** undefined 表示不按销售状态筛选；接口字段 isActive 对应 is_sale_enabled。 */
  isActive: boolean | undefined
  type: ProductType
}

function text(query: LocationQuery, key: string): string {
  const value = query[key]
  return typeof value === 'string' ? value : ''
}

/** 读取地址栏里的筛选与分页；无效值回落到默认值，不报错。类别回落到健身房卡。 */
export function parseListQuery(query: LocationQuery): ProductListState {
  const page = Number(text(query, 'page'))
  const size = Number(text(query, 'pageSize'))
  const isActive = text(query, 'isActive')
  const type = text(query, 'type')
  return {
    page: Number.isInteger(page) && page >= 1 ? page : 1,
    pageSize: PAGE_SIZES.includes(size) ? size : 20,
    keyword: text(query, 'keyword').trim().slice(0, KEYWORD_MAX_LENGTH),
    isActive: isActive === 'true' ? true : isActive === 'false' ? false : undefined,
    type: type === 'lesson-package' ? 'lesson-package' : 'gym-card',
  }
}

/** 把筛选与分页写回地址栏；默认值不带参数。 */
export function toLocationQuery(state: ProductListState): LocationQueryRaw {
  const result: LocationQueryRaw = {}
  if (state.page !== 1) result.page = String(state.page)
  if (state.pageSize !== 20) result.pageSize = String(state.pageSize)
  if (state.keyword) result.keyword = state.keyword
  if (state.isActive !== undefined) result.isActive = state.isActive ? 'true' : 'false'
  if (state.type !== 'gym-card') result.type = state.type
  return result
}

/** 是否带着筛选条件：空库与「查询无结果」按它区分文案。 */
export function hasListFilters(state: ProductListState): boolean {
  return Boolean(state.keyword) || state.isActive !== undefined
}

/** 转为列表接口参数：空筛选项不发送。 */
export function toListParams(state: ProductListState): ProductListQuery {
  return {
    page: state.page,
    pageSize: state.pageSize,
    keyword: state.keyword || undefined,
    isActive: state.isActive,
  }
}

/** 详情与修改路径带类别段：同一条产品只有一个正确前缀，链接一律经这两个助手生成。 */
export function productDetailPath(type: ProductType, productId: EntityId): string {
  return type === 'gym-card' ? `/admin/products/gym-card/${productId}` : `/admin/products/lesson-package/${productId}`
}

export function productEditPath(type: ProductType, productId: EntityId): string {
  return `${productDetailPath(type, productId)}/edit`
}

/** 新建页用 type 查询参数决定初始分段。 */
export function productCreatePath(type: ProductType): string {
  return type === 'gym-card' ? ADMIN_PRODUCTS_NEW_PATH : `${ADMIN_PRODUCTS_NEW_PATH}?type=lesson-package`
}
