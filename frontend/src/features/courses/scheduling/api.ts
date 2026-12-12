import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../../shared/api/client'
import { ApiError } from '../../../shared/api/errors'
import { isEntityId, type EntityId, type Page } from '../../../shared/api/types'
import type { CourseSessionView, SessionStatus } from '../sessions/api'

/** 排课管理页的列表参数：比课表多一个场地筛选；未填写的筛选项不带参数，日期窗口前含后不含。 */
export interface ScheduleListParams {
  page: number
  pageSize: number
  start?: string
  end?: string
  status?: SessionStatus
  coachId?: EntityId
  roomId?: EntityId
}

/** 创建课次的输入（合同 `SessionInput` 的 HTTP 表示）：起止时间是带时区的 ISO 8601 字符串，提交时写成 UTC。 */
export interface SessionCreateInput {
  courseId: EntityId
  coachId: EntityId
  roomId: EntityId
  startsAt: string
  endsAt: string
}

/** 取消课次命令要冻结的内容只有课次编号；待核实记录里存的就是它。 */
export interface SessionCancelInput {
  sessionId: EntityId
}

/** 课程模板列表项（课程管理页的列表接口）；description 可为空。 */
export interface CourseTemplateView {
  id: EntityId
  name: string
  description: string | null
  kind: string
  durationMinutes: number
  isActive: boolean
  createdAt: string
  updatedAt: string
}

/** 教练列表项（教练管理页的列表接口）；响应里的联系方式排课用不到，这里不声明也不展示。 */
export interface CoachOptionView {
  id: EntityId
  name: string
  isActive: boolean
  createdAt: string
  updatedAt: string
}

/** 场地列表项（场地管理页的列表接口）；location 可为空。 */
export interface RoomOptionView {
  id: EntityId
  name: string
  location: string | null
  isActive: boolean
  createdAt: string
  updatedAt: string
}

/** 带时区的 ISO 8601 时间字符串：日期时间之后是 Z 或 ±HH:mm 时区偏移，长度不超过 35（合同对起止时间的要求）。 */
const ZONED_ISO_TIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$/

export function isZonedIsoTime(value: unknown): value is string {
  return typeof value === 'string' && value.length <= 35 && ZONED_ISO_TIME.test(value) && Number.isFinite(Date.parse(value))
}

/** 存储里读回的创建课次输入是否完整可用：三个编号合法，起止时间是带时区的时间且开始早于结束。 */
export function isSessionCreateInput(value: unknown): value is SessionCreateInput {
  if (!isRecord(value)) return false
  return isEntityId(value.courseId) && isEntityId(value.coachId) && isEntityId(value.roomId)
    && isZonedIsoTime(value.startsAt) && isZonedIsoTime(value.endsAt)
    && Date.parse(value.startsAt) < Date.parse(value.endsAt)
}

/** 存储里读回的取消课次输入是否完整可用：课次编号合法。 */
export function isSessionCancelInput(value: unknown): value is SessionCancelInput {
  return isRecord(value) && isEntityId(value.sessionId)
}

function isIsoString(value: unknown): value is string {
  return typeof value === 'string' && value.length > 0
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object'
}

/** 三个候选列表项共有的字段。 */
interface OptionFields {
  id: EntityId
  name: string
  isActive: boolean
  createdAt: string
  updatedAt: string
}

function isOptionView(value: unknown): value is OptionFields {
  if (!isRecord(value)) return false
  return isEntityId(value.id) && typeof value.name === 'string' && value.name.length > 0 && typeof value.isActive === 'boolean'
    && isIsoString(value.createdAt) && isIsoString(value.updatedAt)
}

function isCourseTemplate(value: unknown): value is CourseTemplateView {
  if (!isOptionView(value) || !isRecord(value)) return false
  return (value.description === null || typeof value.description === 'string')
    && typeof value.kind === 'string' && value.kind.length > 0
    && typeof value.durationMinutes === 'number' && Number.isFinite(value.durationMinutes)
}

function isCoachOption(value: unknown): value is CoachOptionView {
  return isOptionView(value)
}

function isRoomOption(value: unknown): value is RoomOptionView {
  return isOptionView(value) && isRecord(value) && (value.location === null || typeof value.location === 'string')
}

/** 分页响应的形状：items 逐项过校验，total 是非负整数，page 与 pageSize 是正整数。 */
function isPageOf<T>(item: (value: unknown) => boolean): (value: unknown) => value is Page<T> {
  return (value): value is Page<T> => {
    if (!isRecord(value)) return false
    const { items, total, page, pageSize } = value
    return Array.isArray(items) && items.every(entry => item(entry))
      && typeof total === 'number' && Number.isSafeInteger(total) && total >= 0
      && typeof page === 'number' && Number.isSafeInteger(page) && page >= 1
      && typeof pageSize === 'number' && Number.isSafeInteger(pageSize) && pageSize >= 1
  }
}

export const isCourseTemplatePage = isPageOf<CourseTemplateView>(isCourseTemplate)
export const isCoachOptionPage = isPageOf<CoachOptionView>(isCoachOption)
export const isRoomOptionPage = isPageOf<RoomOptionView>(isRoomOption)

/** 2xx 响应体形状不对时抛出的读取失败：走与读取失败相同的错误态和重试，不渲染残缺内容。what 写明是哪一类数据，如「课程模板数据」。 */
export function invalidScheduleResponse(what: string): ApiError {
  return new ApiError({ message: `${what}格式不正确，请稍后重试。`, action: 'continue', errorType: 'InvalidResponse', requestId: null, recordId: null }, 200)
}

/** 候选列表只取启用的记录，一页 100 条（接口页大小的上限）。 */
const CANDIDATE_PARAMS = { isActive: true, pageSize: 100 }

export function createSchedulingApi(client: ApiClient) {
  return {
    /** 排课管理页的列表：比课表多一个场地筛选。signal 是 TanStack Query 给的中止信号。 */
    listSessions: (params: ScheduleListParams, signal?: AbortSignal) =>
      client.request<Page<CourseSessionView>>({ method: 'GET', url: '/sessions', params, signal }),
    /** 课次详情：结束课次结果未知时，按课次编号重读详情比对状态用。 */
    getSession: (sessionId: EntityId, signal?: AbortSignal) =>
      client.request<CourseSessionView>({ method: 'GET', url: `/sessions/${sessionId}`, signal }),
    /** 课程模板候选：只取启用的记录；私教课的筛选在调用方做。 */
    listCourseTemplates: (signal?: AbortSignal) =>
      client.request<Page<CourseTemplateView>>({ method: 'GET', url: '/courses', params: CANDIDATE_PARAMS, signal }),
    /** 教练候选：只取启用的记录。 */
    listCoaches: (signal?: AbortSignal) =>
      client.request<Page<CoachOptionView>>({ method: 'GET', url: '/coaches', params: CANDIDATE_PARAMS, signal }),
    /** 场地候选：只取启用的记录。 */
    listRooms: (signal?: AbortSignal) =>
      client.request<Page<RoomOptionView>>({ method: 'GET', url: '/rooms', params: CANDIDATE_PARAMS, signal }),
    /**
     * 已约人数：取课次名单接口（课次下的预约记录，分页）的 total，只要 total，不解释名单项。
     * 响应不是分页形状时抛出读取失败，调用方按「人数取不到」处理。
     */
    countSessionBookings: async (sessionId: EntityId, signal?: AbortSignal): Promise<number> => {
      const page: unknown = await client.request<unknown>({ method: 'GET', url: `/sessions/${sessionId}/bookings`, params: { page: 1, pageSize: 1 }, signal })
      const { items, total } = (page ?? {}) as Record<string, unknown>
      if (!Array.isArray(items) || typeof total !== 'number' || !Number.isSafeInteger(total) || total < 0) throw invalidScheduleResponse('已约人数')
      return total
    },
    /** 创建课次命令：请求体带 requestId，同一编号重复提交时后端返回原结果；命令不接取消信号，离开页面后结果仍要落回待核实记录。 */
    createSession: (input: SessionCreateInput, requestId: string) =>
      client.request<CourseSessionView>({ method: 'POST', url: '/sessions', data: { ...input, requestId } }),
    /** 按请求编号核实创建或取消的结果：查到返回课次视图，查不到 404，编号对应其他操作 409，编号格式不合法 422。 */
    getSessionByRequest: (requestId: string) =>
      client.request<CourseSessionView>({ method: 'GET', url: `/sessions/by-request/${requestId}` }),
    /** 取消课次命令：请求体只有 requestId。 */
    cancelSession: (sessionId: EntityId, requestId: string) =>
      client.request<CourseSessionView>({ method: 'POST', url: `/sessions/${sessionId}/cancel`, data: { requestId } }),
    /** 结束课次命令：没有请求编号，重复调用返回课次的当前状态。 */
    completeSession: (sessionId: EntityId) =>
      client.request<CourseSessionView>({ method: 'POST', url: `/sessions/${sessionId}/complete` }),
  }
}

export type SchedulingApi = ReturnType<typeof createSchedulingApi>

export const schedulingApiKey: InjectionKey<SchedulingApi> = Symbol('schedulingApi')

export function useSchedulingApi(): SchedulingApi {
  const api = inject(schedulingApiKey)
  if (!api) throw new Error('排课 API 尚未装配')
  return api
}
