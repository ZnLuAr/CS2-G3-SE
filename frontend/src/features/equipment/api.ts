import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../shared/api/client'
import { isEntityId, type EntityId, type Page } from '../../shared/api/types'

export type EquipmentStatus = 'available' | 'maintenance' | 'retired'

/** 器械状态的中文说法；维修记录的完成状态单独用「未完成 / 已完成」。 */
export const EQUIPMENT_STATUS_LABELS: Record<EquipmentStatus, string> = {
  available: '可用', maintenance: '维修中', retired: '已报废',
}

/** 合同 `EquipmentView` 的 HTTP 表示；时间带时区，按浏览器时区显示。 */
export interface EquipmentView {
  id: EntityId
  assetCode: string
  name: string
  location: string
  status: EquipmentStatus
  createdAt: string
  updatedAt: string
}

/** 合同 `MaintenanceView` 的 HTTP 表示；维修完成时 resolvedAt 与 resolvedBy 才有值。 */
export interface MaintenanceView {
  id: EntityId
  equipmentId: EntityId
  description: string
  reportedAt: string
  resolvedAt: string | null
  operatorId: EntityId
  resolvedBy: EntityId | null
}

/** 列表接口的参数；未填写的筛选项不带参数。 */
export interface EquipmentListParams {
  page: number
  pageSize: number
  keyword?: string
  status?: EquipmentStatus
}

/** 维修记录列表的参数；只有分页。 */
export interface MaintenanceListParams {
  page: number
  pageSize: number
}

/** 器械建档请求体；三个字段都必填。 */
export interface EquipmentInput {
  assetCode: string
  name: string
  location: string
}

/** 器械资料修改请求体；完整提交名称与位置，资产编号不可改。 */
export interface EquipmentUpdateInput {
  name: string
  location: string
}

/**
 * 判断 2xx 响应体是不是合同形状的 `EquipmentView`。HTTP 客户端原样返回响应体，类型只是标注；
 * 建档与修改的调用方在进成功态前先过这一关，空响应体或形状不对的值按结果未知处理。
 */
export function isEquipmentView(value: unknown): value is EquipmentView {
  if (!value || typeof value !== 'object') return false
  const { id, assetCode, name, location, status, createdAt, updatedAt } = value as Record<string, unknown>
  return isEntityId(id)
    && typeof assetCode === 'string' && assetCode.length > 0
    && typeof name === 'string' && name.length > 0
    && typeof location === 'string' && location.length > 0
    && (status === 'available' || status === 'maintenance' || status === 'retired')
    && typeof createdAt === 'string'
    && typeof updatedAt === 'string'
}

/** 判断 2xx 响应体是不是合同形状的 `MaintenanceView`；报修的调用方在进成功态前先过这一关。 */
export function isMaintenanceView(value: unknown): value is MaintenanceView {
  if (!value || typeof value !== 'object') return false
  const { id, equipmentId, description, reportedAt, resolvedAt, operatorId, resolvedBy } = value as Record<string, unknown>
  return isEntityId(id)
    && isEntityId(equipmentId)
    && typeof description === 'string' && description.length > 0
    && typeof reportedAt === 'string'
    && (resolvedAt === null || typeof resolvedAt === 'string')
    && isEntityId(operatorId)
    && (resolvedBy === null || isEntityId(resolvedBy))
}

export function createEquipmentApi(client: ApiClient) {
  return {
    /** 读取接口的 signal 是 TanStack Query 给的中止信号：查询键变化或离开页面时，旧请求不再占着连接。 */
    listEquipment: (params: EquipmentListParams, signal?: AbortSignal) =>
      client.request<Page<EquipmentView>>({ method: 'GET', url: '/equipment', params, signal }),
    getEquipment: (equipmentId: EntityId, signal?: AbortSignal) =>
      client.request<EquipmentView>({ method: 'GET', url: `/equipment/${equipmentId}`, signal }),
    listMaintenance: (equipmentId: EntityId, params: MaintenanceListParams, signal?: AbortSignal) =>
      client.request<Page<MaintenanceView>>({ method: 'GET', url: `/equipment/${equipmentId}/maintenance`, params, signal }),
    /** 器械建档与资料修改没有请求编号（后端没有按请求编号查询的通道），结果未知时按详情或列表核对，不自动重发。 */
    createEquipment: (input: EquipmentInput) =>
      client.request<EquipmentView>({ method: 'POST', url: '/equipment', data: input }),
    updateEquipment: (equipmentId: EntityId, input: EquipmentUpdateInput) =>
      client.request<EquipmentView>({ method: 'PUT', url: `/equipment/${equipmentId}`, data: input }),
    /** 报修带请求编号：同一编号重试时服务端回放原维修记录，结果未知时按 getFaultReportByRequest 核实。 */
    reportFault: (equipmentId: EntityId, description: string, requestId: string) =>
      client.request<MaintenanceView>({ method: 'POST', url: `/equipment/${equipmentId}/faults`, data: { description, requestId } }),
    /** 按请求编号查询报修结果；报修页对待核实记录的核实只发这一个查询。 */
    getFaultReportByRequest: (requestId: string) =>
      client.request<MaintenanceView>({ method: 'GET', url: `/equipment/faults/by-request/${requestId}` }),
    finishMaintenance: (equipmentId: EntityId, maintenanceId: EntityId) =>
      client.request<MaintenanceView>({ method: 'POST', url: `/equipment/${equipmentId}/maintenance/${maintenanceId}/finish` }),
    retireEquipment: (equipmentId: EntityId) =>
      client.request<EquipmentView>({ method: 'POST', url: `/equipment/${equipmentId}/retire` }),
  }
}

export type EquipmentApi = ReturnType<typeof createEquipmentApi>
export const equipmentApiKey: InjectionKey<EquipmentApi> = Symbol('equipmentApi')

export function useEquipmentApi(): EquipmentApi {
  const api = inject(equipmentApiKey)
  if (!api) throw new Error('器械 API 尚未装配')
  return api
}
