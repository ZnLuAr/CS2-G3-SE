import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../shared/api/client'
import { isEntityId, type EntityId, type Page, type Role } from '../../shared/api/types'

export type AccountRole = Role

/** 合同 9.1 `AccountView` 的 HTTP 表示；账号未关联档案时对应编号为 null。 */
export interface AccountView {
  id: EntityId
  username: string
  role: AccountRole
  isActive: boolean
  memberId: EntityId | null
  coachId: EntityId | null
}

/**
 * 判断 2xx 响应体是不是合同形状的 `AccountView`。HTTP 客户端原样返回响应体，类型只是标注；
 * 创建、停用恢复与关联移交的调用方在进成功态前先过这一关，空响应体或形状不对的值按结果未知处理。
 */
export function isAccountView(value: unknown): value is AccountView {
  if (!value || typeof value !== 'object') return false
  const { id, username, role, isActive, memberId, coachId } = value as Record<string, unknown>
  return isEntityId(id)
    && typeof username === 'string' && username.length > 0
    && (role === 'member' || role === 'coach' || role === 'receptionist' || role === 'admin')
    && typeof isActive === 'boolean'
    && (memberId === null || isEntityId(memberId))
    && (coachId === null || isEntityId(coachId))
}

/** 合同 `NamedQuery` 的列表参数；未填写的筛选项不带参数。 */
export interface AccountListParams {
  page: number
  pageSize: number
  keyword?: string
  isActive?: boolean
}

/** 关联与移交请求体：`memberId` 与 `coachId` 恰好提供一个（合同 17.4）。 */
export type AccountLinkTarget = { memberId: EntityId } | { coachId: EntityId }

export function createAccountApi(client: ApiClient) {
  return {
    /** 列表与详情的 signal 是 TanStack Query 给的中止信号：查询键变化或离开页面时，旧请求不再占着连接。 */
    listAccounts: (params: AccountListParams, signal?: AbortSignal) =>
      client.request<Page<AccountView>>({ method: 'GET', url: '/accounts', params, signal }),
    getAccount: (accountId: EntityId, signal?: AbortSignal) =>
      client.request<AccountView>({ method: 'GET', url: `/accounts/${accountId}`, signal }),
    /** 命令不接取消信号：提交结果要在离开页面后仍能落回页面状态。 */
    createAccount: (input: { username: string; password: string; role: AccountRole }) =>
      client.request<AccountView>({ method: 'POST', url: '/accounts', data: input }),
    setAccountActive: (accountId: EntityId, isActive: boolean) =>
      client.request<AccountView>({ method: 'POST', url: `/accounts/${accountId}/active`, data: { isActive } }),
    /** 首次关联用 POST；移交（账号已有关联或要覆盖旧关联）用 PUT（合同 17.4 的细化）。 */
    linkAccountProfile: (accountId: EntityId, target: AccountLinkTarget) =>
      client.request<AccountView>({ method: 'POST', url: `/accounts/${accountId}/profile-link`, data: target }),
    relinkAccountProfile: (accountId: EntityId, target: AccountLinkTarget) =>
      client.request<AccountView>({ method: 'PUT', url: `/accounts/${accountId}/profile-link`, data: target }),
  }
}

export type AccountApi = ReturnType<typeof createAccountApi>
export const accountApiKey: InjectionKey<AccountApi> = Symbol('accountApi')

export function useAccountApi(): AccountApi {
  const api = inject(accountApiKey)
  if (!api) throw new Error('账号 API 尚未装配')
  return api
}
