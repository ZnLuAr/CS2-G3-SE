import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../../shared/api/client'
import { isEntityId, type EntityId, type Page } from '../../../shared/api/types'
import { ApiError } from '../../../shared/api/errors'

export type GymCardKind = 'duration' | 'visit'
export type GymCardStatus = 'active' | 'void'
export type EntitlementOriginKind = 'purchase' | 'gift'
/** `immediate` 立即生效；`append` 在现有权益到期后顺延生效。 */
export type GymCardStartPolicy = 'immediate' | 'append'
export type LessonPackageStatus = 'active' | 'void'

/** 购买的健身卡：订单与订单明细编号；HTTP 层为来源联合补了判别键 `originKind`。 */
export interface PurchasedGymCardOrigin {
  originKind: 'purchase'
  saleOrderId: EntityId
  saleItemId: EntityId
}

/** 赠送的健身卡：赠卡编号、触发订单与明细、命中的赠卡规则版本。 */
export interface GiftedGymCardOrigin {
  originKind: 'gift'
  giftGrantId: EntityId
  triggerSaleOrderId: EntityId
  triggerSaleItemId: EntityId
  giftRuleId: EntityId
}

export type GymCardOrigin = PurchasedGymCardOrigin | GiftedGymCardOrigin

/** 期限卡：按 `validFrom`～`validUntil` 的日历窗口生效。 */
export interface DurationGymCardView {
  kind: 'duration'
  id: EntityId
  memberId: EntityId
  productId: EntityId
  name: string
  validDays: number
  startPolicy: GymCardStartPolicy
  validFrom: string
  validUntil: string
  status: GymCardStatus
  origin: GymCardOrigin
  createdAt: string
  updatedAt: string
}

/** 次卡：按剩余入场次数消费；来源只有购买（没有赠送次卡）。 */
export interface VisitGymCardView {
  kind: 'visit'
  id: EntityId
  memberId: EntityId
  productId: EntityId
  name: string
  totalEntries: number
  remainingEntries: number
  status: GymCardStatus
  origin: PurchasedGymCardOrigin
  createdAt: string
  updatedAt: string
}

export type GymCardView = DurationGymCardView | VisitGymCardView

/** 课包：`availableLessons` 由服务端算好（剩余减占用），前端不重复算术。 */
export interface LessonPackageView {
  id: EntityId
  memberId: EntityId
  productId: EntityId
  saleOrderId: EntityId
  saleItemId: EntityId
  name: string
  totalLessons: number
  remainingLessons: number
  reservedLessons: number
  availableLessons: number
  validFrom: string
  validUntil: string | null
  status: LessonPackageStatus
  createdAt: string
  updatedAt: string
}

/** 会员健身资格：业务日期、是否普通会员与可作为入场来源的卡编号（字符串数组）。 */
export interface GymMembershipView {
  memberId: EntityId
  businessDate: string
  isMember: boolean
  eligibleCardIds: EntityId[]
}

/** 健身卡列表的筛选与分页；未填写的条件不带参数（`all` 视图不发送）。 */
export interface GymCardListParams {
  page: number
  pageSize: number
  memberId?: EntityId
  kind?: GymCardKind
  status?: GymCardStatus
  originKind?: EntitlementOriginKind
  validOn?: string
  expiresBefore?: string
}

/** 课包列表的筛选与分页；`availableLessonsAtMost` 供「只剩几节」类查询，本单元页面未使用。 */
export interface LessonPackageListParams {
  page: number
  pageSize: number
  memberId?: EntityId
  status?: LessonPackageStatus
  validOn?: string
  expiresBefore?: string
  availableLessonsAtMost?: number
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

function isIsoString(value: unknown): value is string {
  return typeof value === 'string' && value.length > 0
}

/** 纯日期（YYYY-MM-DD）；日期时间字段带时区，用宽松的 ISO 字符串校验。 */
function isCalendarDateString(value: unknown): value is string {
  return typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)
}

function isPurchaseOrigin(value: unknown): value is PurchasedGymCardOrigin {
  if (!value || typeof value !== 'object') return false
  const { saleOrderId, saleItemId } = value as Record<string, unknown>
  return isEntityId(saleOrderId) && isEntityId(saleItemId)
}

function isGiftOrigin(value: unknown): value is GiftedGymCardOrigin {
  if (!value || typeof value !== 'object') return false
  const { giftGrantId, triggerSaleOrderId, triggerSaleItemId, giftRuleId } = value as Record<string, unknown>
  return isEntityId(giftGrantId) && isEntityId(triggerSaleOrderId) && isEntityId(triggerSaleItemId) && isEntityId(giftRuleId)
}

/** 来源联合按判别键 `originKind` 分派；次卡的来源只有购买形。 */
function isGymCardOrigin(value: unknown, allowGift: boolean): value is GymCardOrigin {
  if (!value || typeof value !== 'object') return false
  const { originKind } = value as Record<string, unknown>
  if (originKind === 'purchase') return isPurchaseOrigin(value)
  if (originKind === 'gift') return allowGift && isGiftOrigin(value)
  return false
}

/** 两个卡形共有的字段；种类特有的字段由各形校验。 */
function isGymCardCommon(view: Record<string, unknown>): boolean {
  return isEntityId(view.id)
    && isEntityId(view.memberId)
    && isEntityId(view.productId)
    && typeof view.name === 'string' && view.name.length > 0
    && (view.status === 'active' || view.status === 'void')
    && isIsoString(view.createdAt) && isIsoString(view.updatedAt)
}

/**
 * 判断 2xx 响应体是不是合同形状的 `GymCardView`（判别键 `kind` 分派期限卡与次卡两形）。
 * HTTP 客户端原样返回响应体，类型只是标注；页面在进成功态前先过这一关，
 * 空响应体或形状不对的值按读取失败处理，不渲染残缺内容。
 */
export function isGymCardView(value: unknown): value is GymCardView {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  if (!isGymCardCommon(view)) return false
  if (view.kind === 'duration') {
    return isFiniteNumber(view.validDays)
      && (view.startPolicy === 'immediate' || view.startPolicy === 'append')
      && isCalendarDateString(view.validFrom) && isCalendarDateString(view.validUntil)
      && isGymCardOrigin(view.origin, true)
  }
  if (view.kind === 'visit') {
    return isFiniteNumber(view.totalEntries) && isFiniteNumber(view.remainingEntries)
      && isGymCardOrigin(view.origin, false)
  }
  return false
}

/** 课包视图的形状守卫；`validUntil` 可为 null（无截止日期）。 */
export function isLessonPackageView(value: unknown): value is LessonPackageView {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return isEntityId(view.id)
    && isEntityId(view.memberId)
    && isEntityId(view.productId)
    && isEntityId(view.saleOrderId)
    && isEntityId(view.saleItemId)
    && typeof view.name === 'string' && view.name.length > 0
    && isFiniteNumber(view.totalLessons) && isFiniteNumber(view.remainingLessons)
    && isFiniteNumber(view.reservedLessons) && isFiniteNumber(view.availableLessons)
    && isCalendarDateString(view.validFrom)
    && (view.validUntil === null || isCalendarDateString(view.validUntil))
    && (view.status === 'active' || view.status === 'void')
    && isIsoString(view.createdAt) && isIsoString(view.updatedAt)
}

/** 会员健身资格的形状守卫；`eligibleCardIds` 是业务编号字符串数组。 */
export function isGymMembershipView(value: unknown): value is GymMembershipView {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return isEntityId(view.memberId)
    && isCalendarDateString(view.businessDate)
    && typeof view.isMember === 'boolean'
    && Array.isArray(view.eligibleCardIds) && view.eligibleCardIds.every(isEntityId)
}

function isPageMeta(value: unknown): value is { total: number; page: number; pageSize: number } {
  if (!value || typeof value !== 'object') return false
  const { total, page, pageSize } = value as Record<string, unknown>
  return typeof total === 'number' && Number.isSafeInteger(total) && total >= 0
    && typeof page === 'number' && Number.isSafeInteger(page) && page >= 1
    && typeof pageSize === 'number' && Number.isSafeInteger(pageSize) && pageSize >= 1
}

export function isGymCardPage(value: unknown): value is Page<GymCardView> {
  return Boolean(value) && typeof value === 'object'
    && Array.isArray((value as Record<string, unknown>).items)
    && (value as { items: unknown[] }).items.every(isGymCardView)
    && isPageMeta(value)
}

export function isLessonPackagePage(value: unknown): value is Page<LessonPackageView> {
  return Boolean(value) && typeof value === 'object'
    && Array.isArray((value as Record<string, unknown>).items)
    && (value as { items: unknown[] }).items.every(isLessonPackageView)
    && isPageMeta(value)
}

/** 响应体形状不对时抛出的读取失败：走与读取失败相同的错误态和重试，不渲染残缺内容。 */
export function invalidEntitlementResponse(): ApiError {
  return new ApiError({
    message: '服务返回的权益数据格式不正确。',
    action: 'continue',
    errorType: 'HttpError',
    requestId: null,
    recordId: null,
  }, 502)
}

export function createEntitlementApi(client: ApiClient) {
  return {
    /** 读取接口的 signal 是 TanStack Query 给的中止信号；可见范围由服务端按账号角色限定。 */
    listGymCards: (params: GymCardListParams, signal?: AbortSignal) =>
      client.request<Page<GymCardView>>({ method: 'GET', url: '/gym-cards', params, signal }),
    getGymCard: (cardId: EntityId, signal?: AbortSignal) =>
      client.request<GymCardView>({ method: 'GET', url: `/gym-cards/${cardId}`, signal }),
    /** 作废命令不带取消信号：离开页面后结果仍要能核实（按卡编号重读详情比对状态）。 */
    voidGymCard: (cardId: EntityId) =>
      client.request<GymCardView>({ method: 'POST', url: `/gym-cards/${cardId}/void` }),
    listPackages: (params: LessonPackageListParams, signal?: AbortSignal) =>
      client.request<Page<LessonPackageView>>({ method: 'GET', url: '/lesson-packages', params, signal }),
    getPackage: (packageId: EntityId, signal?: AbortSignal) =>
      client.request<LessonPackageView>({ method: 'GET', url: `/lesson-packages/${packageId}`, signal }),
    voidPackage: (packageId: EntityId) =>
      client.request<LessonPackageView>({ method: 'POST', url: `/lesson-packages/${packageId}/void` }),
    /** 会员健身资格；`businessDate` 缺省按门店时区当天，本单元页面只用默认。 */
    getGymMembership: (memberId: EntityId, businessDate?: string, signal?: AbortSignal) =>
      client.request<GymMembershipView>({
        method: 'GET', url: `/members/${memberId}/gym-membership`,
        params: businessDate === undefined ? undefined : { businessDate }, signal,
      }),
  }
}

export type EntitlementApi = ReturnType<typeof createEntitlementApi>
export const entitlementApiKey: InjectionKey<EntitlementApi> = Symbol('entitlementApi')

export function useEntitlementApi(): EntitlementApi {
  const api = inject(entitlementApiKey)
  if (!api) throw new Error('权益 API 尚未装配')
  return api
}
