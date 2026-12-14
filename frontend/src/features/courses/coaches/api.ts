import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../../shared/api/client'
import { isEntityId, type EntityId, type Page } from '../../../shared/api/types'

/** 合同 13.1 `CoachView` 的 HTTP 表示；电话未填写时为 null，时间带时区、按浏览器时区显示。 */
export interface CoachView {
  id: EntityId
  name: string
  phone: string | null
  isActive: boolean
  createdAt: string
  updatedAt: string
}

/** 合同 13.1 `CoachInput` 的 HTTP 表示：建档与编辑都完整提交两项，电话未填写时为 null。 */
export interface CoachInput {
  name: string
  phone: string | null
}

/**
 * 判断 2xx 响应体是不是合同形状的 `CoachView`。HTTP 客户端原样返回响应体，类型只是标注；
 * 写操作的调用方在进成功态前先过这一关，空响应体或形状不对的值按结果未知处理。
 */
export function isCoachView(value: unknown): value is CoachView {
  if (!value || typeof value !== 'object') return false
  const { id, name, phone, isActive, createdAt, updatedAt } = value as Record<string, unknown>
  return isEntityId(id)
    && typeof name === 'string' && name.length > 0
    && (phone === null || typeof phone === 'string')
    && typeof isActive === 'boolean'
    && typeof createdAt === 'string'
    && typeof updatedAt === 'string'
}

/** 合同 `NamedQuery` 的列表参数；未填写的筛选项不带参数。 */
export interface CoachListParams {
  page: number
  pageSize: number
  keyword?: string
  isActive?: boolean
}

export function createCoachApi(client: ApiClient) {
  return {
    /** 两个读取接口的 signal 都是 TanStack Query 给的中止信号：查询键变化或离开页面时，旧请求不再占着连接。 */
    listCoaches: (params: CoachListParams, signal?: AbortSignal) =>
      client.request<Page<CoachView>>({ method: 'GET', url: '/coaches', params, signal }),
    getCoach: (coachId: EntityId, signal?: AbortSignal) =>
      client.request<CoachView>({ method: 'GET', url: `/coaches/${coachId}`, signal }),
    /** 建档命令：请求体带 requestId，同一编号重复提交返回首次创建的档案；结果未知按请求编号核实。命令不接取消信号。 */
    createCoach: (input: CoachInput, requestId: string) =>
      client.request<CoachView>({ method: 'POST', url: '/coaches', data: { ...input, requestId } }),
    /** 按请求编号核实建档结果（合同 17.5）：查到返回 CoachView，查不到 404。请求路径里的编号做编码。 */
    getCoachByRequest: (requestId: string) =>
      client.request<CoachView>({ method: 'GET', url: `/coaches/by-request/${encodeURIComponent(requestId)}` }),
    updateCoach: (coachId: EntityId, input: CoachInput) =>
      client.request<CoachView>({ method: 'PUT', url: `/coaches/${coachId}`, data: input }),
    /** 停用与恢复共用一条路由：目标状态与当前状态相同时后端返回当前档案，重复提交是安全的。 */
    setCoachActive: (coachId: EntityId, isActive: boolean) =>
      client.request<CoachView>({ method: 'POST', url: `/coaches/${coachId}/active`, data: { isActive } }),
  }
}

export type CoachApi = ReturnType<typeof createCoachApi>
export const coachApiKey: InjectionKey<CoachApi> = Symbol('coachApi')

export function useCoachApi(): CoachApi {
  const api = inject(coachApiKey)
  if (!api) throw new Error('教练 API 尚未装配')
  return api
}
