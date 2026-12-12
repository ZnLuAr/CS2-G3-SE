import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../../shared/api/client'
import { ApiError } from '../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../shared/api/types'

export type EntrySourceKind = 'duration_gym_card' | 'visit_gym_card' | 'booking'

/** 入场来源的期限卡形：健身卡编号。 */
export interface DurationGymCardEntrySourceInput {
  kind: 'duration_gym_card'
  gymCardId: EntityId
}

/** 入场来源的次卡形：健身卡编号；登记成功时原子扣减 1 次。 */
export interface VisitGymCardEntrySourceInput {
  kind: 'visit_gym_card'
  gymCardId: EntityId
}

/** 入场来源的当日预约形：预约编号，不扣课节。 */
export interface BookingEntrySourceInput {
  kind: 'booking'
  bookingId: EntityId
}

export type EntrySourceInput =
  | DurationGymCardEntrySourceInput
  | VisitGymCardEntrySourceInput
  | BookingEntrySourceInput

/** 入场登记命令的规范化输入：待核实记录里冻结的就是这份内容。 */
export interface EntryInput {
  memberId: EntityId
  source: EntrySourceInput
}

/** 期限卡来源的入场授权。 */
export interface DurationGymCardEntryAuthorization {
  kind: 'duration_gym_card'
  entryId: EntityId
  memberId: EntityId
  businessDate: string
  gymCardId: EntityId
  authorizedAt: string
}

/** 次卡来源的入场授权；`remainingEntries` 是扣减 1 次后的余额。 */
export interface VisitGymCardEntryAuthorization {
  kind: 'visit_gym_card'
  entryId: EntityId
  memberId: EntityId
  businessDate: string
  gymCardId: EntityId
  remainingEntries: number
  authorizedAt: string
}

/** 当日预约来源的入场授权。 */
export interface BookingEntryAuthorization {
  kind: 'booking'
  entryId: EntityId
  memberId: EntityId
  businessDate: string
  bookingId: EntityId
  authorizedAt: string
}

export type EntryAuthorization =
  | DurationGymCardEntryAuthorization
  | VisitGymCardEntryAuthorization
  | BookingEntryAuthorization

/** 入场记录：同日重复登记与重放都返回首次建立的这条。 */
export interface EntryView {
  id: EntityId
  memberId: EntityId
  authorization: EntryAuthorization
  businessDate: string
  enteredAt: string
  operatorId: EntityId
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

function isCalendarDateString(value: unknown): value is string {
  return typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)
}

function isIsoString(value: unknown): value is string {
  return typeof value === 'string' && value.length > 0
}

function isAuthorizationCommon(value: Record<string, unknown>): boolean {
  return isEntityId(value.entryId)
    && isEntityId(value.memberId)
    && isCalendarDateString(value.businessDate)
    && isIsoString(value.authorizedAt)
}

/**
 * 判断 2xx 响应体是不是合同形状的 `EntryView`（授权按 `kind` 判别三形）。
 * 形状不对的值按读取失败处理，不渲染残缺内容。
 */
export function isEntryView(value: unknown): value is EntryView {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  if (!isEntityId(view.id) || !isEntityId(view.memberId) || !isEntityId(view.operatorId)) return false
  if (!isCalendarDateString(view.businessDate) || !isIsoString(view.enteredAt)) return false
  const authorization = view.authorization
  if (!authorization || typeof authorization !== 'object') return false
  const auth = authorization as Record<string, unknown>
  if (!isAuthorizationCommon(auth)) return false
  if (auth.kind === 'duration_gym_card') return isEntityId(auth.gymCardId)
  if (auth.kind === 'visit_gym_card') {
    return isEntityId(auth.gymCardId) && isFiniteNumber(auth.remainingEntries)
  }
  if (auth.kind === 'booking') return isEntityId(auth.bookingId)
  return false
}

/** 响应体形状不对时抛出的读取失败：走与读取失败相同的错误态和重试。 */
export function invalidEntryResponse(): ApiError {
  return new ApiError({
    message: '服务返回的入场数据格式不正确。',
    action: 'continue',
    errorType: 'HttpError',
    requestId: null,
    recordId: null,
  }, 502)
}

export function createEntryApi(client: ApiClient) {
  return {
    /** 登记命令不带取消信号：离开页面后结果仍要能按请求编号核实。 */
    registerEntry: (input: EntryInput, requestId: string) =>
      client.request<EntryView>({
        method: 'POST', url: '/entries',
        data: { requestId, memberId: input.memberId, source: input.source },
      }),
    /**
     * 某会员今日（门店时区）的入场记录；今日尚无记录是流程的正常分支，
     * 404 在这里转成 null，其余失败（403、5xx、网络）照常抛出。
     */
    getTodayEntry: async (memberId: EntityId, signal?: AbortSignal): Promise<EntryView | null> => {
      try {
        return await client.request<EntryView>({
          method: 'GET', url: '/entries/today', params: { memberId }, signal,
        })
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) return null
        throw error
      }
    },
    getEntryByRequest: (requestId: string, signal?: AbortSignal) =>
      client.request<EntryView>({ method: 'GET', url: `/entries/by-request/${requestId}`, signal }),
  }
}

export type EntryApi = ReturnType<typeof createEntryApi>
export const entryApiKey: InjectionKey<EntryApi> = Symbol('entryApi')

export function useEntryApi(): EntryApi {
  const api = inject(entryApiKey)
  if (!api) throw new Error('入场 API 尚未装配')
  return api
}
