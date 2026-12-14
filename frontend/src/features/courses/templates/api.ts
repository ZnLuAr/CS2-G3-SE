import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../../shared/api/client'
import { isEntityId, type EntityId, type Page, type PageRequest } from '../../../shared/api/types'

/** 合同 13.1 `CourseKind`：当前只有私教。 */
export type CourseKind = 'private'

export const COURSE_KIND_LABELS: Record<CourseKind, string> = { private: '私教' }

/** 合同 13.1 `CourseView` 的 HTTP 表示；时间带时区，按浏览器时区显示。 */
export interface CourseView {
  id: EntityId
  name: string
  description: string | null
  kind: CourseKind
  durationMinutes: number
  isActive: boolean
  createdAt: string
  updatedAt: string
}

/** 合同 13.1 `CourseInput` 的 HTTP 表示：说明未填写时为 null。 */
export interface CourseInput {
  name: string
  description: string | null
  kind: CourseKind
  durationMinutes: number
}

/**
 * 判断 2xx 响应体是不是合同形状的 `CourseView`。HTTP 客户端原样返回响应体，类型只是标注；
 * 写操作的调用方在进成功态前先过这一关，空响应体或形状不对的值按结果未知处理。
 */
export function isCourseView(value: unknown): value is CourseView {
  if (!value || typeof value !== 'object') return false
  const { id, name, description, kind, durationMinutes, isActive, createdAt, updatedAt } = value as Record<string, unknown>
  return isEntityId(id)
    && typeof name === 'string' && name.length > 0
    && (description === null || typeof description === 'string')
    && kind === 'private'
    && typeof durationMinutes === 'number' && Number.isInteger(durationMinutes) && durationMinutes >= 1 && durationMinutes <= 150
    && typeof isActive === 'boolean'
    && typeof createdAt === 'string'
    && typeof updatedAt === 'string'
}

/** 合同 `NamedQuery` 的列表参数；未填写的筛选项不带参数。 */
export interface CourseListParams {
  page: number
  pageSize: number
  keyword?: string
  isActive?: boolean
}

/** 合同 16.4 `CourseTagView` 的 HTTP 表示。 */
export interface CourseTagView {
  courseId: EntityId
  tag: string
  createdAt: string
}

/** 合同 16.4 `CourseTagRemovalView` 的 HTTP 表示；标签不存在时 removed 为 false。 */
export interface CourseTagRemoval {
  courseId: EntityId
  tag: string
  removed: boolean
}

/** 标签格式：去首尾空白后整串匹配，与服务层校验、数据库 CHECK 是同一规则。 */
export const COURSE_TAG_PATTERN = /^[a-z][a-z0-9_-]{0,31}$/

export function isCourseTagView(value: unknown): value is CourseTagView {
  if (!value || typeof value !== 'object') return false
  const { courseId, tag, createdAt } = value as Record<string, unknown>
  return isEntityId(courseId) && typeof tag === 'string' && tag.length > 0 && typeof createdAt === 'string'
}

export function isCourseTagRemoval(value: unknown): value is CourseTagRemoval {
  if (!value || typeof value !== 'object') return false
  const { courseId, tag, removed } = value as Record<string, unknown>
  return isEntityId(courseId) && typeof tag === 'string' && tag.length > 0 && typeof removed === 'boolean'
}

/** 核实时最多翻多少页（每页 100 条）；超过这个数的模板标签不做自动判定。 */
export const TAG_VERIFY_MAX_PAGES = 20

export function createCourseApi(client: ApiClient) {
  return {
    /** 两个读取接口的 signal 都是 TanStack Query 给的中止信号：查询键变化或离开页面时，旧请求不再占着连接。 */
    listCourses: (params: CourseListParams, signal?: AbortSignal) =>
      client.request<Page<CourseView>>({ method: 'GET', url: '/courses', params, signal }),
    getCourse: (courseId: EntityId, signal?: AbortSignal) =>
      client.request<CourseView>({ method: 'GET', url: `/courses/${courseId}`, signal }),
    /** 写操作都不带请求编号，命令不接取消信号：离开页面后结果仍要落回缓存。 */
    createCourse: (input: CourseInput) =>
      client.request<CourseView>({ method: 'POST', url: '/courses', data: input }),
    updateCourse: (courseId: EntityId, input: CourseInput) =>
      client.request<CourseView>({ method: 'PUT', url: `/courses/${courseId}`, data: input }),
    setCourseActive: (courseId: EntityId, isActive: boolean) =>
      client.request<CourseView>({ method: 'POST', url: `/courses/${courseId}/active`, data: { isActive } }),
    listCourseTags: (courseId: EntityId, params: PageRequest, signal?: AbortSignal) =>
      client.request<Page<CourseTagView>>({ method: 'GET', url: `/courses/${courseId}/tags`, params, signal }),
    addCourseTag: (courseId: EntityId, tag: string) =>
      client.request<CourseTagView>({ method: 'POST', url: `/courses/${courseId}/tags`, data: { tag } }),
    removeCourseTag: (courseId: EntityId, tag: string) =>
      client.request<CourseTagRemoval>({ method: 'POST', url: `/courses/${courseId}/tags/remove`, data: { tag } }),
    /**
     * 核实用：把模板上的标签全部取回（每页 100 条，最多 TAG_VERIFY_MAX_PAGES 页）。
     * 判断「某个标签还在不在」只看当前页不够，所以按页取到 total 为止；只给结果待核实的比对用，不进展示用的缓存。
     */
    listAllCourseTags: async (courseId: EntityId, signal?: AbortSignal): Promise<CourseTagView[]> => {
      const items: CourseTagView[] = []
      for (let page = 1; page <= TAG_VERIFY_MAX_PAGES; page += 1) {
        const result = await client.request<Page<CourseTagView>>({ method: 'GET', url: `/courses/${courseId}/tags`, params: { page, pageSize: 100 }, signal })
        if (!result.items.every(isCourseTagView)) throw new Error('课程标签响应格式不正确')
        items.push(...result.items)
        if (result.items.length === 0 || items.length >= result.total) break
      }
      return items
    },
  }
}

export type CourseApi = ReturnType<typeof createCourseApi>
export const courseApiKey: InjectionKey<CourseApi> = Symbol('courseApi')

export function useCourseApi(): CourseApi {
  const api = inject(courseApiKey)
  if (!api) throw new Error('课程 API 尚未装配')
  return api
}
