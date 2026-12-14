import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../../shared/api/client'
import { ApiError, loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId, type EntityId, type Page } from '../../../shared/api/types'

export type WaitlistStatus = 'waiting' | 'promoted' | 'cancelled' | 'closed'

/** 合同 `WaitlistView` 的 HTTP 表示；关联预约、关闭时刻与队列位置可空。 */
export interface WaitlistView {
  id: EntityId
  memberId: EntityId
  sessionId: EntityId
  lessonPackageId: EntityId
  status: WaitlistStatus
  bookingId: EntityId | null
  joinedAt: string
  closedAt: string | null
  queuePosition: number | null
}

/** 课次候补人数汇总（合同 `WaitlistSummaryView`）：教练只见人数，不见队列明细。 */
export interface WaitlistSummaryView {
  sessionId: EntityId
  waitingCount: number
}

/** 加入候补的输入：三个编号，请求体另带 requestId。与预约输入同形。 */
export type WaitlistJoinInput = {
  memberId: EntityId
  sessionId: EntityId
  lessonPackageId: EntityId
}

/** 列表接口的筛选项与分页；未填写的筛选项不带参数。 */
export interface WaitlistListParams {
  page: number
  pageSize: number
  memberId?: EntityId
  sessionId?: EntityId
  status?: WaitlistStatus
}

function isIsoString(value: unknown): value is string {
  return typeof value === 'string' && value.length > 0
}

function isQueuePosition(value: unknown): value is number | null {
  if (value === null) return true
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 1
}

/**
 * 判断 2xx 响应体是不是合同形状的 `WaitlistView`。HTTP 客户端原样返回响应体，类型只是标注；
 * 页面在进成功态前先过这一关，空响应体或形状不对的值按读取失败或结果未知处理，不渲染残缺内容。
 */
export function isWaitlistView(value: unknown): value is WaitlistView {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return isEntityId(view.id)
    && isEntityId(view.memberId)
    && isEntityId(view.sessionId)
    && isEntityId(view.lessonPackageId)
    && (view.status === 'waiting' || view.status === 'promoted' || view.status === 'cancelled' || view.status === 'closed')
    && (view.bookingId === null || isEntityId(view.bookingId))
    && isIsoString(view.joinedAt)
    && (view.closedAt === null || isIsoString(view.closedAt))
    && isQueuePosition(view.queuePosition)
}

/** 逐项校验列表响应体；分页字段是正整数范围内的安全整数。 */
export function isWaitlistPage(value: unknown): value is Page<WaitlistView> {
  if (!value || typeof value !== 'object') return false
  const page = value as Record<string, unknown>
  const { total, page: pageNumber, pageSize } = page
  return Array.isArray(page.items) && page.items.every(isWaitlistView)
    && typeof total === 'number' && Number.isSafeInteger(total) && total >= 0
    && typeof pageNumber === 'number' && Number.isSafeInteger(pageNumber) && pageNumber >= 1
    && typeof pageSize === 'number' && Number.isSafeInteger(pageSize) && pageSize >= 1
}

/** 人数汇总的形状校验：编号合法且人数是非负安全整数。 */
export function isWaitlistSummary(value: unknown): value is WaitlistSummaryView {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return isEntityId(view.sessionId)
    && typeof view.waitingCount === 'number' && Number.isSafeInteger(view.waitingCount) && view.waitingCount >= 0
}

/** 响应体形状不对时抛出的读取失败：走与读取失败相同的错误态和重试，不渲染残缺内容。 */
export function invalidWaitlistResponse(): ApiError {
  return new ApiError({
    message: '候补数据格式不正确，请稍后重试。',
    action: 'continue',
    errorType: 'InvalidResponse',
    requestId: null,
    recordId: null,
  }, 200)
}

/** 候补写操作的失败说明：原样展示服务端文案；无法归类时按读取失败给文字。 */
export function waitlistErrorText(error: unknown): string {
  if (error instanceof ApiError) return error.payload.message
  return loadFailureMessage(error)
}

/** 加入成功的提示：排队中带上当前位置，转正前的位置对会员与前台都有参考意义。 */
export function waitlistJoinedText(view: WaitlistView): string {
  return view.status === 'waiting' && view.queuePosition !== null
    ? `已加入候补，当前第 ${view.queuePosition} 位。`
    : '已加入候补。'
}

export function createWaitlistApi(client: ApiClient) {
  return {
    /** 列表与详情的 signal 都是 TanStack Query 给的中止信号；可见范围由服务端按账号角色限定。 */
    listWaitlist: (params: WaitlistListParams, signal?: AbortSignal) =>
      client.request<Page<WaitlistView>>({ method: 'GET', url: '/waitlist', params, signal }),
    getWaitlist: (waitlistId: EntityId, signal?: AbortSignal) =>
      client.request<WaitlistView>({ method: 'GET', url: `/waitlist/${waitlistId}`, signal }),
    /** 人数汇总：教练页对当前页每个课次各发一个查询。 */
    getWaitlistSummary: (sessionId: EntityId, signal?: AbortSignal) =>
      client.request<WaitlistSummaryView>({ method: 'GET', url: `/sessions/${sessionId}/waitlist-summary`, signal }),
    /** 加入候补命令：请求体带 requestId，同一编号重试时后端返回原结果；命令不接取消信号，结果未知时仍按编号核实。 */
    joinWaitlist: (input: WaitlistJoinInput, requestId: string) =>
      client.request<WaitlistView>({ method: 'POST', url: '/waitlist', data: { ...input, requestId } }),
    /** 退出候补命令：没有请求体，也不带请求编号；结果未知时按候补编号重读详情比对状态。 */
    leaveWaitlist: (waitlistId: EntityId) =>
      client.request<WaitlistView>({ method: 'POST', url: `/waitlist/${waitlistId}/leave` }),
    /** 按请求编号核实加入候补的结果：查到返回 WaitlistView，查不到 404，编号被别的操作使用 409。 */
    getWaitlistByRequest: (requestId: string, signal?: AbortSignal) =>
      client.request<WaitlistView>({ method: 'GET', url: `/waitlist/by-request/${requestId}`, signal }),
  }
}

export type WaitlistApi = ReturnType<typeof createWaitlistApi>
export const waitlistApiKey: InjectionKey<WaitlistApi> = Symbol('waitlistApi')

export function useWaitlistApi(): WaitlistApi {
  const api = inject(waitlistApiKey)
  if (!api) throw new Error('候补 API 尚未装配')
  return api
}
