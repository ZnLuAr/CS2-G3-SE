import { inject, type InjectionKey } from 'vue'
import { ApiError } from '../../shared/api/errors'
import type { ApiClient } from '../../shared/api/client'
import { isEntityId, type EntityId, type Page } from '../../shared/api/types'
import { isCourseSessionView, type CourseSessionView } from '../courses/sessions/api'

/** 预约状态：与合同 `BookingStatus` 的五个字面量一致。 */
export type BookingStatus = 'reserved' | 'checked_in' | 'completed' | 'cancelled' | 'no_show'

/** 预约状态的中文名，徽标与核实文案共用。 */
export const BOOKING_STATUS_LABELS: Record<BookingStatus, string> = {
  reserved: '已预约',
  checked_in: '已签到',
  completed: '已完成',
  cancelled: '已取消',
  no_show: '缺席',
}

/** 合同 `BookingView` 的 HTTP 表示；内嵌课次与 `/api/sessions` 响应同形（教练不带联系方式）。 */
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

/** 合同 `ConsumptionView` 的 HTTP 表示；lessonsUsed 固定为 1。 */
export interface ConsumptionView {
  id: EntityId
  bookingId: EntityId
  lessonPackageId: EntityId
  lessonsUsed: number
  completedAt: string
  operatorId: EntityId
}

/** 名单列表参数；按课次维度固定，没有筛选字段。 */
export interface SessionBookingsParams { page: number; pageSize: number }

/** 名单行内动作的类型；present=true 的到场更正按入口时段分成「签到」与「补签」。 */
export type RosterActionType = 'check-in' | 'present' | 'absent' | 'complete' | 'no-show'

/** 待核实面板的核实结论；「预约不在名单里」由页面直接收起面板，不进面板状态。 */
export type VerifyPhase = 'checking' | 'confirmed' | 'unconfirmed' | 'unavailable'

function isIsoString(value: unknown): value is string {
  return typeof value === 'string' && value.length > 0
}

function isIsoOrNull(value: unknown): value is string | null {
  return value === null || isIsoString(value)
}

function isSafeInteger(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value)
}

function isBookingStatus(value: unknown): value is BookingStatus {
  return value === 'reserved' || value === 'checked_in' || value === 'completed'
    || value === 'cancelled' || value === 'no_show'
}

/**
 * 判断 2xx 响应体是不是合同形状的 `BookingView`。HTTP 客户端原样返回响应体，类型只是标注；
 * 名单页在进成功态前先过这一关，空响应体或形状不对的值按读取失败处理，不渲染残缺内容。
 */
export function isBookingView(value: unknown): value is BookingView {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return isEntityId(view.id)
    && isEntityId(view.memberId)
    && typeof view.memberName === 'string' && view.memberName.length > 0
    && isEntityId(view.lessonPackageId)
    && isCourseSessionView(view.session)
    && isBookingStatus(view.status)
    && isIsoString(view.bookedAt)
    && isIsoOrNull(view.checkedInAt)
    && isIsoOrNull(view.closedAt)
}

/** 逐项校验名单响应体；`total`、`page`、`pageSize` 是合同里的分页整数。 */
export function isBookingPage(value: unknown): value is Page<BookingView> {
  if (!value || typeof value !== 'object') return false
  const page = value as Record<string, unknown>
  const { total, page: pageNumber, pageSize } = page
  return Array.isArray(page.items) && page.items.every(isBookingView)
    && isSafeInteger(total) && total >= 0
    && isSafeInteger(pageNumber) && pageNumber >= 1
    && isSafeInteger(pageSize) && pageSize >= 1
}

/** 消课记录的响应体校验；课包扣节数是正整数。 */
export function isConsumptionView(value: unknown): value is ConsumptionView {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return isEntityId(view.id)
    && isEntityId(view.bookingId)
    && isEntityId(view.lessonPackageId)
    && isSafeInteger(view.lessonsUsed) && view.lessonsUsed > 0
    && isIsoString(view.completedAt)
    && isEntityId(view.operatorId)
}

/** 响应体形状不对时抛出的读取失败：走与读取失败相同的错误态和重试，不渲染残缺内容。 */
export function invalidAttendanceResponse(): ApiError {
  return new ApiError({
    message: '到课数据格式不正确，请稍后重试。',
    action: 'continue',
    errorType: 'InvalidResponse',
    requestId: null,
    recordId: null,
  }, 200)
}

export function createAttendanceApi(client: ApiClient) {
  return {
    /** 名单查询的 signal 是 TanStack Query 给的中止信号；可见范围由服务端按角色限定。 */
    listSessionBookings: (sessionId: EntityId, params: SessionBookingsParams, signal?: AbortSignal) =>
      client.request<Page<BookingView>>({ method: 'GET', url: `/sessions/${sessionId}/bookings`, params, signal }),
    /** 四个写操作不带请求编号：按预约编号自然幂等，重复调用返回当前记录（backend.md §17.5）。命令不接取消信号。 */
    checkIn: (bookingId: EntityId) =>
      client.request<BookingView>({ method: 'POST', url: `/bookings/${bookingId}/check-in` }),
    correctAttendance: (bookingId: EntityId, present: boolean) =>
      client.request<BookingView>({ method: 'POST', url: `/bookings/${bookingId}/attendance`, data: { present } }),
    completeLesson: (bookingId: EntityId) =>
      client.request<ConsumptionView>({ method: 'POST', url: `/bookings/${bookingId}/complete` }),
    markNoShow: (bookingId: EntityId) =>
      client.request<BookingView>({ method: 'POST', url: `/bookings/${bookingId}/no-show` }),
  }
}

export type AttendanceApi = ReturnType<typeof createAttendanceApi>
export const attendanceApiKey: InjectionKey<AttendanceApi> = Symbol('attendanceApi')

export function useAttendanceApi(): AttendanceApi {
  const api = inject(attendanceApiKey)
  if (!api) throw new Error('到课 API 尚未装配')
  return api
}
