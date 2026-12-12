import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../shared/api/client'
import { isEntityId, type EntityId, type Page } from '../../shared/api/types'

/** 合同 13.7 `ReviewView` 的 HTTP 表示；时间带时区，按浏览器时区显示。 */
export interface ReviewView {
  id: EntityId
  bookingId: EntityId
  memberId: EntityId
  sessionId: EntityId
  coachId: EntityId
  rating: number
  comment: string
  createdAt: string
}

/**
 * 判断 2xx 响应体是不是合同形状的 `ReviewView`。HTTP 客户端原样返回响应体，类型只是标注；
 * 提交与核实的调用方在进成功态前先过这一关，空响应体或形状不对的值按结果未知处理。
 */
export function isReviewView(value: unknown): value is ReviewView {
  if (!value || typeof value !== 'object') return false
  const { id, bookingId, memberId, sessionId, coachId, rating, comment, createdAt } = value as Record<string, unknown>
  return isEntityId(id)
    && isEntityId(bookingId)
    && isEntityId(memberId)
    && isEntityId(sessionId)
    && isEntityId(coachId)
    && typeof rating === 'number' && Number.isInteger(rating) && rating >= 1 && rating <= 5
    && typeof comment === 'string'
    && typeof createdAt === 'string'
}

/** 合同 `ReviewQuery` 的列表参数；未填写的筛选项不带参数。 */
export interface ReviewListParams {
  page: number
  pageSize: number
  memberId?: EntityId
  coachId?: EntityId
}

/** 提交评价的输入；评价不是请求编号操作，请求体不带 requestId。 */
export interface ReviewCreateInput {
  bookingId: EntityId
  rating: number
  comment: string
}

export function createReviewApi(client: ApiClient) {
  return {
    /** 读取接口的 signal 是 TanStack Query 给的中止信号：查询键变化或离开页面时，旧请求不再占着连接。 */
    listReviews: (params: ReviewListParams, signal?: AbortSignal) =>
      client.request<Page<ReviewView>>({ method: 'GET', url: '/reviews', params, signal }),
    /** 评价详情：提交结果未知时按 503 verify 附带的 recordId 核实。 */
    getReview: (reviewId: EntityId, signal?: AbortSignal) =>
      client.request<ReviewView>({ method: 'GET', url: `/reviews/${reviewId}`, signal }),
    /** 提交命令不接取消信号：离开页面后迟到的结果仍要完成列表缓存失效（数据库 UNIQUE(booking_id) 保证不会重复写库）。 */
    createReview: (input: ReviewCreateInput) =>
      client.request<ReviewView>({ method: 'POST', url: '/reviews', data: input }),
  }
}

export type ReviewApi = ReturnType<typeof createReviewApi>
export const reviewApiKey: InjectionKey<ReviewApi> = Symbol('reviewApi')

export function useReviewApi(): ReviewApi {
  const api = inject(reviewApiKey)
  if (!api) throw new Error('评价 API 尚未装配')
  return api
}
