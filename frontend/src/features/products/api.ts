import { inject, type InjectionKey } from 'vue'
import { ApiError } from '../../shared/api/errors'
import type { ApiClient } from '../../shared/api/client'
import { isEntityId, type EntityId, type Page } from '../../shared/api/types'

/** 两个产品域在页面与路径里的叫法：健身房卡产品、私教课包产品。 */
export type ProductType = 'gym-card' | 'lesson-package'

/** 生效策略：立即生效从付款当天起算；并入当前有效期接在会员现有期限卡之后。 */
export type StartPolicy = 'immediate' | 'append'

/** 合同 12.3.2 期限卡产品的 HTTP 表示；条款平铺，时间带时区，按浏览器时区显示。 */
export interface DurationGymCardProductView {
  kind: 'duration'
  id: EntityId
  name: string
  price: string
  validDays: number
  startPolicy: StartPolicy
  isSaleEnabled: boolean
  isGiftEnabled: boolean
  createdAt: string
  updatedAt: string
}

/** 次卡产品的 HTTP 表示：没有赠送状态，也没有有效天数与生效策略。 */
export interface VisitGymCardProductView {
  kind: 'visit'
  id: EntityId
  name: string
  price: string
  totalEntries: number
  isSaleEnabled: boolean
  createdAt: string
  updatedAt: string
}

/** 按 kind 收窄的健身房卡产品视图。 */
export type GymCardProductView = DurationGymCardProductView | VisitGymCardProductView

/** 私教课包产品的 HTTP 表示：响应没有 kind 字段，路径前缀已区分两类产品。 */
export interface LessonPackageProductView {
  id: EntityId
  name: string
  price: string
  lessonCredits: number
  /** null 表示长期有效。 */
  validDays: number | null
  isSaleEnabled: boolean
  createdAt: string
  updatedAt: string
}

/** 列表查询参数；未填写的筛选项不带参数。 */
export interface ProductListQuery {
  page?: number
  pageSize?: number
  keyword?: string
  isActive?: boolean
}

function isPositiveInt(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 1
}

/**
 * 判断 2xx 响应体是不是合同形状的期限卡产品视图。HTTP 客户端原样返回响应体，类型只是标注；
 * 写操作的结果在进成功态前先过这一关，空响应体或形状不对的值按结果未知处理。
 */
export function isDurationGymCardProductView(value: unknown): value is DurationGymCardProductView {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return view.kind === 'duration'
    && isEntityId(view.id)
    && typeof view.name === 'string' && view.name.length > 0
    && typeof view.price === 'string' && view.price.length > 0
    && isPositiveInt(view.validDays)
    && (view.startPolicy === 'immediate' || view.startPolicy === 'append')
    && typeof view.isSaleEnabled === 'boolean'
    && typeof view.isGiftEnabled === 'boolean'
    && typeof view.createdAt === 'string'
    && typeof view.updatedAt === 'string'
}

/** 同上，次卡形状：没有 isGiftEnabled、validDays、startPolicy 字段。 */
export function isVisitGymCardProductView(value: unknown): value is VisitGymCardProductView {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return view.kind === 'visit'
    && isEntityId(view.id)
    && typeof view.name === 'string' && view.name.length > 0
    && typeof view.price === 'string' && view.price.length > 0
    && isPositiveInt(view.totalEntries)
    && typeof view.isSaleEnabled === 'boolean'
    && typeof view.createdAt === 'string'
    && typeof view.updatedAt === 'string'
    && !('isGiftEnabled' in view)
    && !('validDays' in view)
    && !('startPolicy' in view)
}

/** 同上，私教课包形状：validDays 可为 null，其余计数是正整数。 */
export function isLessonPackageProductView(value: unknown): value is LessonPackageProductView {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return isEntityId(view.id)
    && typeof view.name === 'string' && view.name.length > 0
    && typeof view.price === 'string' && view.price.length > 0
    && isPositiveInt(view.lessonCredits)
    && (view.validDays === null || isPositiveInt(view.validDays))
    && typeof view.isSaleEnabled === 'boolean'
    && typeof view.createdAt === 'string'
    && typeof view.updatedAt === 'string'
}

/** 按 kind 收窄的健身房卡产品视图守卫。 */
export function isGymCardProductView(value: unknown): value is GymCardProductView {
  return isDurationGymCardProductView(value) || isVisitGymCardProductView(value)
}

function isProductPage<T>(items: readonly unknown[], isItem: (value: unknown) => value is T, value: unknown): value is Page<T> {
  if (!value || typeof value !== 'object') return false
  const page = value as Record<string, unknown>
  return Array.isArray(page.items) && page.items.every(isItem)
    && typeof page.total === 'number' && Number.isInteger(page.total) && page.total >= 0
    && isPositiveInt(page.page)
    && isPositiveInt(page.pageSize)
}

/** 列表响应的形状校验：元素逐个过对应视图的守卫。 */
export function isGymCardProductPage(value: unknown): value is Page<GymCardProductView> {
  return isProductPage([], isGymCardProductView, value)
}

/** 同上，私教课包列表。 */
export function isLessonPackageProductPage(value: unknown): value is Page<LessonPackageProductView> {
  return isProductPage([], isLessonPackageProductView, value)
}

/** 详情查询的 2xx 响应体不是合同形状的产品对象时抛出的错误：查询进入错误态，页面显示加载失败与重试。 */
export function malformedProductView(): ApiError {
  return new ApiError({
    message: '服务返回的产品资料格式不正确。',
    action: 'continue',
    errorType: 'HttpError',
    requestId: null,
    recordId: null,
  }, 502)
}

/** 健身房卡产品的条款输入：创建与修改共用，价格发送前由 validation 补足两位小数。 */
export interface DurationGymCardInput {
  kind: 'duration'
  name: string
  price: string
  validDays: number
  startPolicy: StartPolicy
}

/** 次卡的条款输入。 */
export interface VisitGymCardInput {
  kind: 'visit'
  name: string
  price: string
  totalEntries: number
}

/** 私教课包的条款输入：validDays 为 null 表示长期有效。 */
export interface LessonPackageInput {
  name: string
  price: string
  lessonCredits: number
  validDays: number | null
}

/** 销售与赠送启停的请求体。 */
export interface EnabledInput {
  enabled: boolean
}

/** 判断一条产品视图属于哪个产品域：健身房卡视图带 kind 字段，课包视图没有。 */
export function productTypeOf(view: GymCardProductView | LessonPackageProductView): ProductType {
  return 'kind' in view ? 'gym-card' : 'lesson-package'
}

/** 种类徽标文字：期限卡、次卡、私教课包。 */
export function productKindLabel(view: GymCardProductView | LessonPackageProductView): string {
  if (!('kind' in view)) return '私教课包'
  return view.kind === 'duration' ? '期限卡' : '次卡'
}

/** 条款句式：列表条款列、详情条款行与建档冲突面板的条款摘要共用这一份。 */
export function productTermsText(view: GymCardProductView | LessonPackageProductView): string {
  if (!('kind' in view)) {
    return `${view.lessonCredits} 节 · ${view.validDays === null ? '长期有效' : `有效 ${view.validDays} 天`}`
  }
  return view.kind === 'duration'
    ? `有效 ${view.validDays} 天 · ${view.startPolicy === 'immediate' ? '立即生效' : '并入当前有效期'}`
    : `${view.totalEntries} 次入场`
}

export function createProductsApi(client: ApiClient) {
  return {
    /** 读取接口的 signal 都是 TanStack Query 给的中止信号：查询键变化或离开页面时，旧请求不再占着连接。 */
    listGymCardProducts: (query: ProductListQuery, signal?: AbortSignal) =>
      client.request<Page<GymCardProductView>>({ method: 'GET', url: '/gym-card-products', params: query, signal }),
    listLessonPackageProducts: (query: ProductListQuery, signal?: AbortSignal) =>
      client.request<Page<LessonPackageProductView>>({ method: 'GET', url: '/lesson-package-products', params: query, signal }),
    getGymCardProduct: (productId: EntityId, signal?: AbortSignal) =>
      client.request<GymCardProductView>({ method: 'GET', url: `/gym-card-products/${productId}`, signal }),
    getLessonPackageProduct: (productId: EntityId, signal?: AbortSignal) =>
      client.request<LessonPackageProductView>({ method: 'GET', url: `/lesson-package-products/${productId}`, signal }),
    /** 产品写操作没有请求编号：结果未知时调用方只能按编号或名称重读核实，接口不做任何重试封装。 */
    createGymCardProduct: (input: DurationGymCardInput | VisitGymCardInput) =>
      client.request<GymCardProductView>({ method: 'POST', url: '/gym-card-products', data: input }),
    createLessonPackageProduct: (input: LessonPackageInput) =>
      client.request<LessonPackageProductView>({ method: 'POST', url: '/lesson-package-products', data: input }),
    updateGymCardProduct: (productId: EntityId, input: DurationGymCardInput | VisitGymCardInput) =>
      client.request<GymCardProductView>({ method: 'PUT', url: `/gym-card-products/${productId}`, data: input }),
    updateLessonPackageProduct: (productId: EntityId, input: LessonPackageInput) =>
      client.request<LessonPackageProductView>({ method: 'PUT', url: `/lesson-package-products/${productId}`, data: input }),
    /** 销售与赠送启停：重复设置同一状态后端按当前视图返回，不报错。 */
    setGymCardProductSaleEnabled: (productId: EntityId, input: EnabledInput) =>
      client.request<GymCardProductView>({ method: 'POST', url: `/gym-card-products/${productId}/sale-enabled`, data: input }),
    /** 只有期限卡有赠送开关；次卡或课包调用会被后端以 422 拒绝。 */
    setGymCardProductGiftEnabled: (productId: EntityId, input: EnabledInput) =>
      client.request<DurationGymCardProductView>({ method: 'POST', url: `/gym-card-products/${productId}/gift-enabled`, data: input }),
    setLessonPackageProductSaleEnabled: (productId: EntityId, input: EnabledInput) =>
      client.request<LessonPackageProductView>({ method: 'POST', url: `/lesson-package-products/${productId}/sale-enabled`, data: input }),
  }
}

export type ProductsApi = ReturnType<typeof createProductsApi>
export const productsApiKey: InjectionKey<ProductsApi> = Symbol('productsApi')

export function useProductsApi(): ProductsApi {
  const api = inject(productsApiKey)
  if (!api) throw new Error('产品 API 尚未装配')
  return api
}
