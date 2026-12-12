import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import { isEntityId } from '../../../shared/api/types'
import type { GymCardListParams, LessonPackageListParams } from './api'

export const PAGE_SIZES: readonly number[] = [20, 50, 100]

/** 卡种类的分段视图：`all` 表示不筛（不发送）。 */
export type GymCardKindView = 'all' | 'duration' | 'visit'
/** 状态的分段视图：`all` 表示不筛（不发送）。 */
export type StatusView = 'all' | 'active' | 'void'
/** 来源的分段视图：`all` 表示不筛（不发送）；查询参数名是 `originKind`。 */
export type OriginKindView = 'all' | 'purchase' | 'gift'

/**
 * 权益列表的筛选与分页状态，与地址栏查询参数一一对应；卡与课包两个列表共用，
 * 课包页不使用种类与来源（恒为 `all`）。
 */
export interface EntitlementListQuery {
  page: number
  pageSize: number
  /** 员工视角的会员编号；member 视角恒为空串（后端把查询收敛到本人，地址栏里的值被忽略）。 */
  memberId: string
  kind: GymCardKindView
  status: StatusView
  originKind: OriginKindView
  /** 只看该日期仍在有效期内的权益（YYYY-MM-DD）。 */
  validOn: string
  /** 只看在该日期前到期的权益（YYYY-MM-DD）。 */
  expiresBefore: string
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

function text(query: LocationQuery, key: string): string {
  const value = query[key]
  return typeof value === 'string' ? value : ''
}

function dateOrEmpty(value: string): string {
  return isCalendarDate(value) ? value : ''
}

/**
 * 读取地址栏里的筛选与分页；无效值回落到默认值，不报错。
 * `view` 决定种类与来源是否参与（课包没有这两个条件）；`role` 为 member 时忽略
 * 地址栏里的 `memberId`（会员只能看本人，员工视角按编号定位会员）。
 */
export function parseEntitlementListQuery(query: LocationQuery, view: 'cards' | 'packages', role: 'member' | 'staff'): EntitlementListQuery {
  const page = Number(text(query, 'page'))
  const size = Number(text(query, 'pageSize'))
  const memberId = text(query, 'memberId')
  const kind = text(query, 'kind')
  const status = text(query, 'status')
  const originKind = text(query, 'originKind')
  return {
    page: Number.isInteger(page) && page >= 1 ? page : 1,
    pageSize: PAGE_SIZES.includes(size) ? size : 20,
    memberId: role === 'staff' && isEntityId(memberId) ? memberId : '',
    kind: view === 'cards' && (kind === 'duration' || kind === 'visit') ? kind : 'all',
    status: status === 'active' || status === 'void' ? status : 'all',
    originKind: view === 'cards' && (originKind === 'purchase' || originKind === 'gift') ? originKind : 'all',
    validOn: dateOrEmpty(text(query, 'validOn')),
    expiresBefore: dateOrEmpty(text(query, 'expiresBefore')),
  }
}

/** 把筛选与分页写回地址栏；默认值不带参数，「全部」不写。 */
export function toEntitlementLocationQuery(query: EntitlementListQuery, view: 'cards' | 'packages'): LocationQueryRaw {
  const result: LocationQueryRaw = {}
  if (query.page !== 1) result.page = String(query.page)
  if (query.pageSize !== 20) result.pageSize = String(query.pageSize)
  if (query.memberId) result.memberId = query.memberId
  if (view === 'cards' && query.kind !== 'all') result.kind = query.kind
  if (query.status !== 'all') result.status = query.status
  if (view === 'cards' && query.originKind !== 'all') result.originKind = query.originKind
  if (query.validOn) result.validOn = query.validOn
  if (query.expiresBefore) result.expiresBefore = query.expiresBefore
  return result
}

/** 会员定位（员工视角的 `memberId`）不算筛选条件：空态文案与「清除筛选」按钮只看条件字段。 */
export function hasEntitlementFilters(query: EntitlementListQuery, view: 'cards' | 'packages'): boolean {
  if (view === 'cards' && (query.kind !== 'all' || query.originKind !== 'all')) return true
  return query.status !== 'all' || Boolean(query.validOn) || Boolean(query.expiresBefore)
}

/** 转为健身卡列表接口参数；分段视图的 `all` 不发送。 */
export function toGymCardListParams(query: EntitlementListQuery): GymCardListParams {
  const params: GymCardListParams = { page: query.page, pageSize: query.pageSize }
  if (query.memberId) params.memberId = query.memberId
  if (query.kind !== 'all') params.kind = query.kind
  if (query.status !== 'all') params.status = query.status
  if (query.originKind !== 'all') params.originKind = query.originKind
  if (query.validOn) params.validOn = query.validOn
  if (query.expiresBefore) params.expiresBefore = query.expiresBefore
  return params
}

/** 转为课包列表接口参数；课包没有种类与来源条件。 */
export function toPackageListParams(query: EntitlementListQuery): LessonPackageListParams {
  const params: LessonPackageListParams = { page: query.page, pageSize: query.pageSize }
  if (query.memberId) params.memberId = query.memberId
  if (query.status !== 'all') params.status = query.status
  if (query.validOn) params.validOn = query.validOn
  if (query.expiresBefore) params.expiresBefore = query.expiresBefore
  return params
}

export function gymCardDetailPath(cardId: string): string {
  return `/entitlements/cards/${cardId}`
}

export function packageDetailPath(packageId: string): string {
  return `/entitlements/packages/${packageId}`
}

/** 健身卡列表地址：员工视角带定位的会员编号，从详情返回时仍停在同一会员的列表。 */
export function gymCardListPath(memberId = ''): string {
  return memberId ? `/entitlements/cards?memberId=${memberId}` : '/entitlements/cards'
}

/** 课包列表地址：同健身卡列表，员工视角带定位的会员编号。 */
export function packageListPath(memberId = ''): string {
  return memberId ? `/entitlements/packages?memberId=${memberId}` : '/entitlements/packages'
}
