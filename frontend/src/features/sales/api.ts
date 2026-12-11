import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../shared/api/client'
import type { EntityId, Page } from '../../shared/api/types'
import type {
  GymCardProduct, GymCardSaleInput, GymCardSaleResult, LessonPackageProduct, LessonPackageSaleInput,
  LessonPackageSaleResult, OrderKind, SaleOrder, SaleOrderDetail,
} from './types'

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
    /**
     * 售卡命令：请求体按合同载荷键序（会员编号、产品编号、付款方式、请求编号）发送，金额由服务端按产品计算。
     * 同一编号重试时后端返回原结果；命令不接取消信号，离开页面后结果仍要落回待核实记录。
     */
    sellGymCard: (input: GymCardSaleInput, requestId: string) =>
      client.request<GymCardSaleResult>({
        method: 'POST', url: '/sales/gym-cards',
        data: { memberId: input.memberId, gymCardProductId: input.gymCardProductId, method: input.method, requestId },
      }),
    /** 售课包命令：同售卡，可附赠卡；返回里带赠送记录与逐张赠卡。 */
    sellLessonPackage: (input: LessonPackageSaleInput, requestId: string) =>
      client.request<LessonPackageSaleResult>({
        method: 'POST', url: '/sales/lesson-packages',
        data: { memberId: input.memberId, lessonPackageProductId: input.lessonPackageProductId, method: input.method, requestId },
      }),
    /** 按请求编号核实售卡结果（合同 17.5）：查到返回与提交相同的结果，查不到 404，编号被别的操作使用 409。 */
    verifyGymCardSale: (requestId: string) =>
      client.request<GymCardSaleResult>({ method: 'GET', url: `/sales/gym-cards/by-request/${requestId}` }),
    /** 按请求编号核实售课包结果；只读，不重发提交。 */
    verifyLessonPackageSale: (requestId: string) =>
      client.request<LessonPackageSaleResult>({ method: 'GET', url: `/sales/lesson-packages/by-request/${requestId}` }),
    /** 候选的健身房卡产品：只取在售的第一页（100 条），办理页不再翻页。 */
    listGymCardProducts: (signal?: AbortSignal) =>
      client.request<Page<GymCardProduct>>({
        method: 'GET', url: '/gym-card-products', params: { page: 1, pageSize: 100, isActive: true }, signal,
      }),
    /** 候选的私教课包产品：同上，只取在售的第一页。 */
    listLessonPackageProducts: (signal?: AbortSignal) =>
      client.request<Page<LessonPackageProduct>>({
        method: 'GET', url: '/lesson-package-products', params: { page: 1, pageSize: 100, isActive: true }, signal,
      }),
  }
}

export type SalesApi = ReturnType<typeof createSalesApi>
export const salesApiKey: InjectionKey<SalesApi> = Symbol('salesApi')

export function useSalesApi(): SalesApi {
  const api = inject(salesApiKey)
  if (!api) throw new Error('销售 API 尚未装配')
  return api
}
