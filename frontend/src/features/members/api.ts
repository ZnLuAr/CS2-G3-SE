import { inject, type InjectionKey } from 'vue'
import { ApiError } from '../../shared/api/errors'
import type { ApiClient } from '../../shared/api/client'
import { isEntityId, type EntityId, type Page } from '../../shared/api/types'

export type MemberStatus = 'active' | 'archived'

/** 合同 12.2.2 `MemberView` 的 HTTP 表示；时间带时区，按浏览器时区显示。 */
export interface MemberView {
  id: EntityId
  name: string
  phone: string | null
  status: MemberStatus
  archivedAt: string | null
  createdAt: string
  updatedAt: string
}

/** 合同 12.2.2 `MemberInput` 的 HTTP 表示：联系方式未填写时为 null，空字符串不合法。 */
export interface MemberInput {
  name: string
  phone: string | null
}

/**
 * 判断 2xx 响应体是不是合同形状的 `MemberView`。HTTP 客户端原样返回响应体，类型只是标注；
 * 建档、修改资料与核实的调用方在进成功态前先过这一关，空响应体或形状不对的值按结果未知处理。
 */
export function isMemberView(value: unknown): value is MemberView {
  if (!value || typeof value !== 'object') return false
  const { id, name, phone, status, archivedAt, createdAt, updatedAt } = value as Record<string, unknown>
  return isEntityId(id)
    && typeof name === 'string' && name.length > 0
    && (phone === null || typeof phone === 'string')
    && (status === 'active' || status === 'archived')
    && (archivedAt === null || typeof archivedAt === 'string')
    && typeof createdAt === 'string'
    && typeof updatedAt === 'string'
}

/** 详情查询的 2xx 响应体不是合同形状的会员对象时抛出的错误：查询进入错误态，页面显示加载失败与重试。 */
export function malformedMemberView(): ApiError {
  return new ApiError({
    message: '服务返回的会员资料格式不正确。',
    action: 'continue',
    errorType: 'HttpError',
    requestId: null,
    recordId: null,
  }, 502)
}

/** 合同 `MemberQuery` 的列表参数；未填写的筛选项不带参数。 */
export interface MemberListParams {
  page: number
  pageSize: number
  memberId?: EntityId
  keyword?: string
  status?: MemberStatus
}

export function createMemberApi(client: ApiClient) {
  return {
    /** 两个读取接口的 signal 都是 TanStack Query 给的中止信号：查询键变化或离开页面时，旧请求不再占着连接。 */
    listMembers: (params: MemberListParams, signal?: AbortSignal) =>
      client.request<Page<MemberView>>({ method: 'GET', url: '/members', params, signal }),
    getMember: (memberId: EntityId, signal?: AbortSignal) =>
      client.request<MemberView>({ method: 'GET', url: `/members/${memberId}`, signal }),
    /** 建档命令：请求体带 requestId，同一编号重试时后端返回原结果；命令不接取消信号，离开页面后结果仍要落回待核实记录。 */
    createMember: (input: MemberInput, requestId: string) =>
      client.request<MemberView>({ method: 'POST', url: '/members', data: { ...input, requestId } }),
    /** 按请求编号核实建档结果（合同 17.5）：查到返回 MemberView，查不到 404，编号被别的操作使用 409。 */
    getMemberByRequest: (requestId: string) =>
      client.request<MemberView>({ method: 'GET', url: `/members/by-request/${requestId}` }),
    /**
     * 修改资料命令：请求体只有姓名与联系方式（合同 12.3.1 `update_member` 完整提交两项），不带请求编号，也不写待核实记录。
     * signal 是可选的取消信号，与读取接口一致。
     */
    updateMember: (memberId: EntityId, input: MemberInput, signal?: AbortSignal) =>
      client.request<MemberView>({
        method: 'PUT', url: `/members/${memberId}`, data: { name: input.name, phone: input.phone }, signal,
      }),
    /** 归档 / 恢复命令：请求体只有 status；档案已是目标状态时后端幂等返回当前视图，重复提交同一目标安全。命令不接取消信号，迟到结果由页面按缓存口径处理。 */
    setMemberStatus: (memberId: EntityId, status: MemberStatus) =>
      client.request<MemberView>({ method: 'POST', url: `/members/${memberId}/status`, data: { status } }),
  }
}

export type MemberApi = ReturnType<typeof createMemberApi>
export const memberApiKey: InjectionKey<MemberApi> = Symbol('memberApi')

export function useMemberApi(): MemberApi {
  const api = inject(memberApiKey)
  if (!api) throw new Error('会员 API 尚未装配')
  return api
}
