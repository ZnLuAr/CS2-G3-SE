import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../shared/api/client'
import { isEntityId, type EntityId, type Page } from '../../shared/api/types'
import { ApiError } from '../../shared/api/errors'
import { isCourseSessionView, type CourseSessionView } from '../courses/sessions/api'

export type RecommendationListParams = { memberId: EntityId; topN: number }

/** `RecommendedCourseView` 的 HTTP 表示；课次复用课表域的类型与形状校验。 */
export interface RecommendedCourseView {
  courseId: EntityId
  courseName: string
  score: number
  reason: string
  upcomingSessions: CourseSessionView[]
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

/** 单张推荐：编号合法、名称非空、分数是 0～1 的有限数、理由是字符串，内嵌课次逐个过课表域的形状校验。 */
export function isRecommendedCourseView(value: unknown): value is RecommendedCourseView {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return isEntityId(view.courseId)
    && typeof view.courseName === 'string' && view.courseName.length > 0
    && isFiniteNumber(view.score) && view.score >= 0 && view.score <= 1
    && typeof view.reason === 'string'
    && Array.isArray(view.upcomingSessions) && view.upcomingSessions.every(isCourseSessionView)
}

/**
 * 判断 2xx 响应体是不是合同形状的推荐分页。HTTP 客户端原样返回响应体，类型只是标注；
 * 页面在进成功态前先过这一关，空响应体或形状不对的值按读取失败处理，不渲染残缺内容。
 * `total`、`page`、`pageSize` 的口径与课次分页一致（非负或正的安全整数）。
 */
export function isRecommendedCoursePage(value: unknown): value is Page<RecommendedCourseView> {
  if (!value || typeof value !== 'object') return false
  const page = value as Record<string, unknown>
  const { total, page: pageNumber, pageSize } = page
  return Array.isArray(page.items) && page.items.every(isRecommendedCourseView)
    && typeof total === 'number' && Number.isSafeInteger(total) && total >= 0
    && typeof pageNumber === 'number' && Number.isSafeInteger(pageNumber) && pageNumber >= 1
    && typeof pageSize === 'number' && Number.isSafeInteger(pageSize) && pageSize >= 1
}

/** 响应体形状不对时抛出的读取失败：走与读取失败相同的错误态和重试，不渲染残缺内容。 */
export function invalidRecommendationResponse(): ApiError {
  return new ApiError({
    message: '推荐数据格式不正确，请稍后重试。',
    action: 'continue',
    errorType: 'InvalidResponse',
    requestId: null,
    recordId: null,
  }, 200)
}

export function createRecommendationApi(client: ApiClient) {
  return {
    /** 推荐查询：`topN` 是取前 N 条的领域语义，返回的分页恒为第 1 页；signal 是 TanStack Query 给的中止信号。 */
    listRecommendations: (params: RecommendationListParams, signal?: AbortSignal) =>
      client.request<Page<RecommendedCourseView>>({ method: 'GET', url: '/recommendations', params, signal }),
  }
}

export type RecommendationApi = ReturnType<typeof createRecommendationApi>
export const recommendationApiKey: InjectionKey<RecommendationApi> = Symbol('recommendationApi')

export function useRecommendationApi(): RecommendationApi {
  const api = inject(recommendationApiKey)
  if (!api) throw new Error('推荐 API 尚未装配')
  return api
}
