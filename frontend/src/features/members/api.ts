import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../shared/api/client'
import type { EntityId, Page } from '../../shared/api/types'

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
  }
}

export type MemberApi = ReturnType<typeof createMemberApi>
export const memberApiKey: InjectionKey<MemberApi> = Symbol('memberApi')

export function useMemberApi(): MemberApi {
  const api = inject(memberApiKey)
  if (!api) throw new Error('会员 API 尚未装配')
  return api
}
