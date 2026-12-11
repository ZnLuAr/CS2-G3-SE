import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../shared/api/client'
import type { EntityId, Page } from '../../shared/api/types'
import type { OrderKind, SaleOrder, SaleOrderDetail } from './types'

/** 合同 `GET /sale-orders` 的查询参数；未提供的筛选项不带参数，数值与日期范围由调用方先校验。 */
export interface SaleOrderQuery {
  page: number
  pageSize: number
  memberId?: EntityId
  kind?: OrderKind
  operatorId?: EntityId
  /** `YYYY-MM-DD`；成对提供，窗口前含后不含（发送的结束日期是界面区间的后一天）。 */
  start?: string
  end?: string
}

export function createSalesApi(client: ApiClient) {
  return {
    /** 两个读取接口的 signal 都是 TanStack Query 给的中止信号：查询键变化或离开页面时，旧请求不再占着连接。 */
    listSaleOrders: (query: SaleOrderQuery, signal?: AbortSignal) =>
      client.request<Page<SaleOrder>>({ method: 'GET', url: '/sale-orders', params: query, signal }),
    /** 订单详情；订单不存在或会员查询他人订单时服务端统一返回 404。 */
    getSaleOrder: (orderId: EntityId, signal?: AbortSignal) =>
      client.request<SaleOrderDetail>({ method: 'GET', url: `/sale-orders/${orderId}`, signal }),
  }
}

export type SalesApi = ReturnType<typeof createSalesApi>
export const salesApiKey: InjectionKey<SalesApi> = Symbol('salesApi')

export function useSalesApi(): SalesApi {
  const api = inject(salesApiKey)
  if (!api) throw new Error('销售 API 尚未装配')
  return api
}
