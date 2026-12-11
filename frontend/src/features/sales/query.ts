import { keepPreviousData } from '@tanstack/vue-query'
import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import type { MaybeRefOrGetter } from 'vue'
import { isEntityId, type EntityId } from '../../shared/api/types'
import type { SaleOrderQuery } from './api'

export const PAGE_SIZES: readonly number[] = [20, 50, 100]

/** 列表页的入口模式：员工入口开放会员与操作者筛选，会员入口由服务端自动只查本人。 */
export type SaleOrderListMode = 'employee' | 'member'

/** 地址栏里的种类分段值，`all` 表示不筛（不发送）。 */
export type OrderKindView = 'all' | 'gym_card' | 'lesson_package'

/** 列表页的筛选与分页状态，与地址栏查询参数一一对应。 */
export interface SaleOrderListQuery {
  page: number
  pageSize: number
  memberId: string
  kind: OrderKindView
  operatorId: string
  start: string
  end: string
}

/** 列表查询键里的参数形态：接口参数之外带上入口模式；mode 只进查询键，不进请求参数。 */
export interface SaleOrderListParams extends SaleOrderQuery {
  mode: SaleOrderListMode
}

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

/** 读取地址栏里的筛选与分页；无效值回落到默认值，不报错。
 *  日期不完整、倒序或起止都是 9999-12-31（窗口发不出去，结束日期无法再加一天）时两个都置空；
 *  会员态忽略地址栏里的会员与操作者编号：服务端自动只查本人。 */
export function parseSaleOrderListQuery(query: LocationQuery, mode: SaleOrderListMode): SaleOrderListQuery {
  const page = Number(text(query, 'page'))
  const size = Number(text(query, 'pageSize'))
  const memberId = text(query, 'memberId')
  const kind = text(query, 'kind')
  const operatorId = text(query, 'operatorId')
  const start = text(query, 'start')
  const end = text(query, 'end')
  const datesValid = start !== '' && end !== '' && isCalendarDate(start) && isCalendarDate(end) && start <= end
    && !(start === '9999-12-31' && end === '9999-12-31')
  return {
    page: Number.isInteger(page) && page >= 1 ? page : 1,
    pageSize: PAGE_SIZES.includes(size) ? size : 20,
    memberId: mode === 'employee' && isEntityId(memberId) ? memberId : '',
    kind: kind === 'gym_card' || kind === 'lesson_package' ? kind : 'all',
    operatorId: mode === 'employee' && isEntityId(operatorId) ? operatorId : '',
    start: datesValid ? start : '',
    end: datesValid ? end : '',
  }
}

/** 把筛选与分页写回地址栏；默认值不带参数。地址栏里存用户填的原值（含首尾的自然日区间）。 */
export function toSaleOrderLocationQuery(query: SaleOrderListQuery, mode: SaleOrderListMode): LocationQueryRaw {
  const result: LocationQueryRaw = {}
  if (query.page !== 1) result.page = String(query.page)
  if (query.pageSize !== 20) result.pageSize = String(query.pageSize)
  if (mode === 'employee' && query.memberId) result.memberId = query.memberId
  if (query.kind === 'gym_card' || query.kind === 'lesson_package') result.kind = query.kind
  if (mode === 'employee' && query.operatorId) result.operatorId = query.operatorId
  if (query.start && query.end) {
    result.start = query.start
    result.end = query.end
  }
  return result
}

export function hasSaleOrderFilters(query: SaleOrderListQuery, mode: SaleOrderListMode): boolean {
  const scope = mode === 'employee' ? Boolean(query.memberId || query.operatorId) : false
  return scope || query.kind !== 'all' || Boolean(query.start && query.end)
}

/** 转为列表接口参数：日期窗口前含后不含（结束日期加一天），「全部」不带 kind，空筛选项不发送。
 *  结束日期是最大日期 9999-12-31 时加一天会溢出，改为原样发送：界面显示的筛选与请求一致，只是最后一天不含在内。 */
export function toSaleOrderListParams(query: SaleOrderListQuery, mode: SaleOrderListMode): SaleOrderQuery {
  const params: SaleOrderQuery = { page: query.page, pageSize: query.pageSize }
  if (mode === 'employee' && query.memberId) params.memberId = query.memberId
  if (query.kind !== 'all') params.kind = query.kind
  if (mode === 'employee' && query.operatorId) params.operatorId = query.operatorId
  if (query.start && query.end) {
    params.start = query.start
    params.end = query.end === '9999-12-31' ? query.end : addOneDay(query.end)
  }
  return params
}

/** 发给接口的参数：去掉只进查询键的 mode。 */
export function toSaleOrderRequestParams(params: SaleOrderListParams): SaleOrderQuery {
  const { mode: _mode, ...query } = params
  return query
}

/** 列表查询键：账号 + 规范化后的查询参数（含入口模式）；参数以响应式值传入时由查询库自行解包，地址栏变化触发重新查询。 */
export function saleOrderListKey(owner: string, params: MaybeRefOrGetter<SaleOrderListParams>): unknown[] {
  return ['saleOrders', owner, params]
}

/** 详情查询键：账号 + 订单编号；编号以响应式值传入时由查询库自行解包，路由参数变化会触发重新查询。 */
export function saleOrderDetailKey(owner: string, orderId: MaybeRefOrGetter<EntityId | undefined>): unknown[] {
  return ['saleOrder', owner, orderId]
}

/** 列表页的分页占位：翻页或改条件期间保留上一页数据，不闪空。 */
export const saleOrderListPlaceholder = keepPreviousData

/** 详情路径按入口分：员工从订单查询进详情，会员从我的订单进详情。 */
export function orderDetailPath(orderId: string, mode: SaleOrderListMode): string {
  return mode === 'member' ? `/orders/${orderId}` : `/front/orders/${orderId}`
}

/** 销售定论（提交成功或核实成功）后要失效的查询键：按各查询页实际使用的键名取前缀。
 *  订单列表与详情是本功能的键；卡、课包、健身资格与会员详情是权益查询单元的键，
 *  在本分支上可能还没有查询在用，失效没有副作用。 */
export function saleDeskInvalidateKeys(owner: string): unknown[][] {
  return [
    ['saleOrders', owner],
    ['saleOrder', owner],
    ['gym-cards', owner],
    ['lesson-packages', owner],
    ['gym-membership', owner],
    ['member', owner],
  ]
}
