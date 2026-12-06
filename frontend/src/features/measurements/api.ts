import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../shared/api/client'
import { isEntityId, type EntityId, type Page } from '../../shared/api/types'

/** 合同 13.6 `MeasurementView` 的 HTTP 表示；数值为两位小数字符串，体脂未测为 null。 */
export interface MeasurementView {
  id: EntityId
  memberId: EntityId
  coachId: EntityId
  measuredAt: string
  createdAt: string
  heightCm: string
  weightKg: string
  bodyFatPct: string | null
}

/** 合同 13.6 `MeasurementComparison` 的 HTTP 表示；差值可负，体脂任一未测为 null。 */
export interface MeasurementComparison {
  before: MeasurementView
  after: MeasurementView
  heightDeltaCm: string
  weightDeltaKg: string
  bodyFatDeltaPct: string | null
}

/** 录入体测的请求体：时刻带时区（本地时间转 UTC ISO），数值两位小数字符串，体脂未测发 null。 */
export interface MeasurementInput {
  memberId: EntityId
  measuredAt: string
  heightCm: string
  weightKg: string
  bodyFatPct: string | null
}

/** 历史列表参数；`memberId` 必填并显式传输。 */
export interface MeasurementListParams {
  memberId: EntityId
  page: number
  pageSize: number
}

// 记录数值用与后端 `MeasurementDecimal` 相同的正则：整数段不以 0 开头（0 本身除外）且最多 5 位，前导零与超长整数段都按形状不对处理。
const TWO_DECIMALS = /^(0|[1-9]\d{0,4})\.\d{2}$/
/** 对比差值可能为负（如 "-2.50"），比记录数值多一个可选负号。 */
const TWO_DESIGN = /^-?\d+\.\d{2}$/

/**
 * 判断 2xx 响应体是不是合同形状的 `MeasurementView`。HTTP 客户端原样返回响应体，类型只是标注；
 * 录入与核实的调用方在进成功态前先过这一关，空响应体或形状不对的值按结果未知处理。
 */
export function isMeasurementView(value: unknown): value is MeasurementView {
  if (!value || typeof value !== 'object') return false
  const { id, memberId, coachId, measuredAt, createdAt, heightCm, weightKg, bodyFatPct } = value as Record<string, unknown>
  return isEntityId(id) && isEntityId(memberId) && isEntityId(coachId)
    && typeof measuredAt === 'string' && measuredAt.length > 0
    && typeof createdAt === 'string' && createdAt.length > 0
    && typeof heightCm === 'string' && TWO_DECIMALS.test(heightCm)
    && typeof weightKg === 'string' && TWO_DECIMALS.test(weightKg)
    && (bodyFatPct === null || (typeof bodyFatPct === 'string' && TWO_DECIMALS.test(bodyFatPct)))
}

/** 判断响应体是不是合同形状的对比结果；`before` / `after` 各自过一遍记录守卫。 */
export function isMeasurementComparison(value: unknown): value is MeasurementComparison {
  if (!value || typeof value !== 'object') return false
  const { before, after, heightDeltaCm, weightDeltaKg, bodyFatDeltaPct } = value as Record<string, unknown>
  return isMeasurementView(before) && isMeasurementView(after)
    && typeof heightDeltaCm === 'string' && TWO_DESIGN.test(heightDeltaCm)
    && typeof weightDeltaKg === 'string' && TWO_DESIGN.test(weightDeltaKg)
    && (bodyFatDeltaPct === null || (typeof bodyFatDeltaPct === 'string' && TWO_DESIGN.test(bodyFatDeltaPct)))
}

export function createMeasurementApi(client: ApiClient) {
  return {
    /** 查询某会员的体测历史；`memberId` 必填，会员带自己的编号，教练带目标会员的编号。 */
    listMeasurements: (params: MeasurementListParams, signal?: AbortSignal) =>
      client.request<Page<MeasurementView>>({ method: 'GET', url: '/measurements', params, signal }),
    getMeasurement: (measurementId: EntityId, signal?: AbortSignal) =>
      client.request<MeasurementView>({ method: 'GET', url: `/measurements/${measurementId}`, signal }),
    /** 对比同会员的两条记录；`beforeId` / `afterId` 按合同固定动作路由传输。 */
    compare: (beforeId: EntityId, afterId: EntityId, signal?: AbortSignal) =>
      client.request<MeasurementComparison>({
        method: 'GET',
        url: '/measurements/compare',
        params: { beforeId, afterId },
        signal,
      }),
    /** 录入命令：不接取消信号，离开页面后结果仍要能核实；体脂未测时 bodyFatPct 显式为 null。 */
    recordMeasurement: (input: MeasurementInput) =>
      client.request<MeasurementView>({ method: 'POST', url: '/measurements', data: { ...input } }),
  }
}

export type MeasurementApi = ReturnType<typeof createMeasurementApi>
export const measurementApiKey: InjectionKey<MeasurementApi> = Symbol('measurementApi')

export function useMeasurementApi(): MeasurementApi {
  const api = inject(measurementApiKey)
  if (!api) throw new Error('体测 API 尚未装配')
  return api
}
