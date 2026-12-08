import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../../shared/api/client'
import { isEntityId, type EntityId, type Page } from '../../../shared/api/types'
import { ApiError } from '../../../shared/api/errors'

export type SessionStatus = 'scheduled' | 'completed' | 'cancelled'
export type CourseKind = 'private'

/** 课次里内嵌的教练；响应里没有联系方式。 */
export interface CourseSessionCoach {
  id: EntityId
  name: string
  isActive: boolean
  createdAt: string
  updatedAt: string
}

/** 课次里内嵌的课程模板；description 可为空。 */
export interface CourseSessionCourse {
  id: EntityId
  name: string
  description: string | null
  kind: CourseKind
  durationMinutes: number
  isActive: boolean
  createdAt: string
  updatedAt: string
}

/** 课次里内嵌的场地；location 可为空。 */
export interface CourseSessionRoom {
  id: EntityId
  name: string
  location: string | null
  isActive: boolean
  createdAt: string
  updatedAt: string
}

/** 合同 `SessionView` 的 HTTP 表示；时间带时区，按浏览器时区显示。 */
export interface CourseSessionView {
  id: EntityId
  course: CourseSessionCourse
  coach: CourseSessionCoach
  room: CourseSessionRoom
  courseName: string
  kind: CourseKind
  durationMinutes: number
  startsAt: string
  endsAt: string
  capacity: number
  occupiedCount: number
  availableCount: number
  status: SessionStatus
  createdAt: string
  updatedAt: string
}

/** 列表接口的地址栏筛选（教练名按钮额外发送的教练编号）；start 与 end 成对，窗口前含后不含。 */
export interface CourseSessionListParams {
  page: number
  pageSize: number
  coachId?: EntityId
  start?: string
  end?: string
  status?: SessionStatus
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

function isIsoString(value: unknown): value is string {
  return typeof value === 'string' && value.length > 0
}

/** 内嵌对象：编号合法且姓名是非空字符串即可，其余字段由响应形状校验兜底。 */
function isNestedRecord(value: unknown): value is { id: EntityId; name: string } {
  if (!value || typeof value !== 'object') return false
  const { id, name } = value as Record<string, unknown>
  return isEntityId(id) && typeof name === 'string' && name.length > 0
}

/**
 * 判断 2xx 响应体是不是合同形状的 `SessionView`。HTTP 客户端原样返回响应体，类型只是标注；
 * 页面在进成功态前先过这一关，空响应体或形状不对的值按读取失败处理，不渲染残缺内容。
 */
export function isCourseSessionView(value: unknown): value is CourseSessionView {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return isEntityId(view.id)
    && isNestedRecord(view.course)
    && isNestedRecord(view.coach)
    && isNestedRecord(view.room)
    && typeof view.courseName === 'string' && view.courseName.length > 0
    && (view.kind === 'private')
    && isFiniteNumber(view.durationMinutes)
    && isIsoString(view.startsAt) && isIsoString(view.endsAt)
    && isFiniteNumber(view.capacity) && isFiniteNumber(view.occupiedCount) && isFiniteNumber(view.availableCount)
    && (view.status === 'scheduled' || view.status === 'completed' || view.status === 'cancelled')
    && isIsoString(view.createdAt) && isIsoString(view.updatedAt)
}

/** 逐项校验列表响应体；`total`、`page`、`pageSize` 是正整数范围内的安全整数（合同里分页字段是整数）。 */
export function isCourseSessionPage(value: unknown): value is Page<CourseSessionView> {
  if (!value || typeof value !== 'object') return false
  const page = value as Record<string, unknown>
  const { total, page: pageNumber, pageSize } = page
  return Array.isArray(page.items) && page.items.every(isCourseSessionView)
    && typeof total === 'number' && Number.isSafeInteger(total) && total >= 0
    && typeof pageNumber === 'number' && Number.isSafeInteger(pageNumber) && pageNumber >= 1
    && typeof pageSize === 'number' && Number.isSafeInteger(pageSize) && pageSize >= 1
}

/** 响应体形状不对时抛出的读取失败：走与读取失败相同的错误态和重试，不渲染残缺内容。 */
export function invalidCourseSessionResponse(): ApiError {
  return new ApiError({
    message: '课次数据格式不正确，请稍后重试。',
    action: 'continue',
    errorType: 'InvalidResponse',
    requestId: null,
    recordId: null,
  }, 200)
}

export function createCourseSessionApi(client: ApiClient) {
  return {
    /** 两个读取接口的 signal 都是 TanStack Query 给的中止信号；可见范围由服务端按账号角色限定。 */
    listSessions: (params: CourseSessionListParams, signal?: AbortSignal) =>
      client.request<Page<CourseSessionView>>({ method: 'GET', url: '/sessions', params, signal }),
    getSession: (sessionId: EntityId, signal?: AbortSignal) =>
      client.request<CourseSessionView>({ method: 'GET', url: `/sessions/${sessionId}`, signal }),
  }
}

export type CourseSessionApi = ReturnType<typeof createCourseSessionApi>
export const courseSessionApiKey: InjectionKey<CourseSessionApi> = Symbol('courseSessionApi')

export function useCourseSessionApi(): CourseSessionApi {
  const api = inject(courseSessionApiKey)
  if (!api) throw new Error('课次 API 尚未装配')
  return api
}
