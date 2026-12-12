import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../../shared/api/client'
import { isEntityId, type EntityId, type Page } from '../../../shared/api/types'

/** 合同 13.1 `RoomView` 的 HTTP 表示；位置未填写时为 null，时间带时区、按浏览器时区显示。 */
export interface RoomView {
  id: EntityId
  name: string
  location: string | null
  isActive: boolean
  createdAt: string
  updatedAt: string
}

/** 合同 13.1 `RoomInput` 的 HTTP 表示：建档与编辑都完整提交两项，位置未填写时为 null。 */
export interface RoomInput {
  name: string
  location: string | null
}

/**
 * 判断 2xx 响应体是不是合同形状的 `RoomView`。HTTP 客户端原样返回响应体，类型只是标注；
 * 写操作的调用方在进成功态前先过这一关，空响应体或形状不对的值按结果未知处理。
 */
export function isRoomView(value: unknown): value is RoomView {
  if (!value || typeof value !== 'object') return false
  const { id, name, location, isActive, createdAt, updatedAt } = value as Record<string, unknown>
  return isEntityId(id)
    && typeof name === 'string' && name.length > 0
    && (location === null || typeof location === 'string')
    && typeof isActive === 'boolean'
    && typeof createdAt === 'string'
    && typeof updatedAt === 'string'
}

/** 合同 `NamedQuery` 的列表参数；未填写的筛选项不带参数。 */
export interface RoomListParams {
  page: number
  pageSize: number
  keyword?: string
  isActive?: boolean
}

export function createRoomApi(client: ApiClient) {
  return {
    /** 两个读取接口的 signal 都是 TanStack Query 给的中止信号：查询键变化或离开页面时，旧请求不再占着连接。 */
    listRooms: (params: RoomListParams, signal?: AbortSignal) =>
      client.request<Page<RoomView>>({ method: 'GET', url: '/rooms', params, signal }),
    getRoom: (roomId: EntityId, signal?: AbortSignal) =>
      client.request<RoomView>({ method: 'GET', url: `/rooms/${roomId}`, signal }),
    /** 场地的写操作不带请求编号：结果未知时，修改与启停按场地编号核实；建档在错误体带回编号时按编号查详情比对，没有编号时按名称查列表核对。命令不接取消信号。 */
    createRoom: (input: RoomInput) =>
      client.request<RoomView>({ method: 'POST', url: '/rooms', data: input }),
    updateRoom: (roomId: EntityId, input: RoomInput) =>
      client.request<RoomView>({ method: 'PUT', url: `/rooms/${roomId}`, data: input }),
    /** 停用与恢复共用一条路由：目标状态与当前状态相同时后端返回当前档案，重复提交是安全的。 */
    setRoomActive: (roomId: EntityId, isActive: boolean) =>
      client.request<RoomView>({ method: 'POST', url: `/rooms/${roomId}/active`, data: { isActive } }),
  }
}

export type RoomApi = ReturnType<typeof createRoomApi>
export const roomApiKey: InjectionKey<RoomApi> = Symbol('roomApi')

export function useRoomApi(): RoomApi {
  const api = inject(roomApiKey)
  if (!api) throw new Error('场地 API 尚未装配')
  return api
}
