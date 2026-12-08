import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../../shared/api/client'
import { ApiError, loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId, type EntityId, type Page } from '../../../shared/api/types'
import { isCourseSessionView, type CourseSessionView } from '../../courses/sessions/api'

export type BookingStatus = 'reserved' | 'checked_in' | 'completed' | 'cancelled' | 'no_show'

/** 合同 `BookingInput`：预约一个课次需要的三个编号，请求体另带 requestId。 */
export interface BookingInput {
  memberId: EntityId
  sessionId: EntityId
  lessonPackageId: EntityId
}

/** 合同 `BookingView` 的 HTTP 表示；内嵌课次沿用课表路由的脱敏形态（教练不带联系方式）。 */
export interface BookingView {
  id: EntityId
  memberId: EntityId
  memberName: string
  lessonPackageId: EntityId
  session: CourseSessionView
  status: BookingStatus
  bookedAt: string
  checkedInAt: string | null
  closedAt: string | null
}

/** 列表接口的筛选项与分页；未填写的筛选项不带参数。 */
export interface BookingListParams {
  page: number
  pageSize: number
  memberId?: EntityId
  sessionId?: EntityId
  status?: BookingStatus
  start?: string
  end?: string
}

function isIsoString(value: unknown): value is string {
  return typeof value === 'string' && value.length > 0
}

/**
 * 判断 2xx 响应体是不是合同形状的 `BookingView`。HTTP 客户端原样返回响应体，类型只是标注；
 * 页面在进成功态前先过这一关，空响应体或形状不对的值按读取失败或结果未知处理，不渲染残缺内容。
 * 内嵌课次复用课表响应的形状校验：两条路由由同一个后端响应模型序列化。
 */
export function isBookingView(value: unknown): value is BookingView {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return isEntityId(view.id)
    && isEntityId(view.memberId)
    && typeof view.memberName === 'string' && view.memberName.length > 0
    && isEntityId(view.lessonPackageId)
    && isCourseSessionView(view.session)
    && (view.status === 'reserved' || view.status === 'checked_in' || view.status === 'completed'
      || view.status === 'cancelled' || view.status === 'no_show')
    && isIsoString(view.bookedAt)
    && (view.checkedInAt === null || isIsoString(view.checkedInAt))
    && (view.closedAt === null || isIsoString(view.closedAt))
}

/** 逐项校验列表响应体；分页字段是正整数范围内的安全整数。 */
export function isBookingPage(value: unknown): value is Page<BookingView> {
  if (!value || typeof value !== 'object') return false
  const page = value as Record<string, unknown>
  const { total, page: pageNumber, pageSize } = page
  return Array.isArray(page.items) && page.items.every(isBookingView)
    && typeof total === 'number' && Number.isSafeInteger(total) && total >= 0
    && typeof pageNumber === 'number' && Number.isSafeInteger(pageNumber) && pageNumber >= 1
    && typeof pageSize === 'number' && Number.isSafeInteger(pageSize) && pageSize >= 1
}

/** 响应体形状不对时抛出的读取失败：走与读取失败相同的错误态和重试，不渲染残缺内容。 */
export function invalidBookingResponse(): ApiError {
  return new ApiError({
    message: '预约数据格式不正确，请稍后重试。',
    action: 'continue',
    errorType: 'InvalidResponse',
    requestId: null,
    recordId: null,
  }, 200)
}

/** 预约与取消的提交失败说明：满员给出去向说明（候补随后开放），其余原样展示服务端文案；无法归类时按读取失败给文字。 */
export function bookingErrorText(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 409 && error.payload.errorType === 'CapacityExceeded') return '该课次已满。候补功能随后开放。'
    return error.payload.message
  }
  return loadFailureMessage(error)
}

export function createReservationsApi(client: ApiClient) {
  return {
    /** 列表与详情的 signal 都是 TanStack Query 给的中止信号；可见范围由服务端按账号角色限定。 */
    listBookings: (params: BookingListParams, signal?: AbortSignal) =>
      client.request<Page<BookingView>>({ method: 'GET', url: '/bookings', params, signal }),
    getBooking: (bookingId: EntityId, signal?: AbortSignal) =>
      client.request<BookingView>({ method: 'GET', url: `/bookings/${bookingId}`, signal }),
    /** 预约命令：请求体带 requestId，同一编号重试时后端返回原结果；命令不接取消信号，结果未知时仍按编号核实。 */
    book: (input: BookingInput, requestId: string) =>
      client.request<BookingView>({ method: 'POST', url: '/bookings', data: { ...input, requestId } }),
    /** 取消预约命令：请求体只有 requestId（合同 17.5）。 */
    cancelBooking: (bookingId: EntityId, requestId: string) =>
      client.request<BookingView>({ method: 'POST', url: `/bookings/${bookingId}/cancel`, data: { requestId } }),
    /** 按请求编号核实预约或取消的结果（合同 17.5）：查到返回 BookingView，查不到 404，编号被别的操作使用 409。 */
    getBookingByRequest: (requestId: string) =>
      client.request<BookingView>({ method: 'GET', url: `/bookings/by-request/${requestId}` }),
    /** 签到：无请求体，也不带请求编号；结果未知时按预约编号重读详情比对状态。 */
    checkIn: (bookingId: EntityId) =>
      client.request<BookingView>({ method: 'POST', url: `/bookings/${bookingId}/check-in` }),
  }
}

export type ReservationsApi = ReturnType<typeof createReservationsApi>
export const reservationApiKey: InjectionKey<ReservationsApi> = Symbol('reservationApi')

export function useReservationsApi(): ReservationsApi {
  const api = inject(reservationApiKey)
  if (!api) throw new Error('预约 API 尚未装配')
  return api
}
