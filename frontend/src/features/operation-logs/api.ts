import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../shared/api/client'
import { isEntityId, type EntityId, type Page } from '../../shared/api/types'

/** 页面下拉只提供常用三级；后端仍接受 DEBUG / CRITICAL 全集。 */
export type LogLevel = 'INFO' | 'WARNING' | 'ERROR'

/** 合同 `LogFrame` 的 HTTP 表示。 */
export interface LogFrameView {
  filename: string
  lineNumber: number
  functionName: string
}

/** 合同 `AttendanceChange` 的 HTTP 表示；时刻带时区，按浏览器时区显示。 */
export interface AttendanceChangeView {
  before: 'reserved' | 'checked_in'
  after: 'reserved' | 'checked_in'
  beforeCheckedInAt: string | null
  afterCheckedInAt: string | null
  correctedAt: string | null
}

/** 合同 `LogEntry` 的 HTTP 表示；可空字段为 null，堆栈帧是数组。 */
export interface LogEntryView {
  timestamp: string
  level: string
  operation: string
  outcome: string
  actorId: EntityId | null
  requestId: string | null
  resultId: EntityId | null
  errorType: string | null
  errorMessage: string | null
  attendanceChange: AttendanceChangeView | null
  frames: LogFrameView[]
  truncated: boolean
}

/**
 * 创建快照响应的信息：`snapshotId` 是 32 位十六进制句柄，前端原样放回条目路径；
 * `operations` 是快照内条目的去重操作名（升序），供操作筛选下拉使用。
 */
export interface LogSnapshotInfo {
  snapshotId: string
  capturedAt: string
  totalCount: number
  skippedLines: number
  operations: string[]
}

/** 合同 `LogQuery` 的列表参数；未填写的筛选项不带参数。 */
export interface LogEntryParams {
  page: number
  pageSize: number
  start?: string
  end?: string
  level?: LogLevel
  operation?: string
  actorId?: EntityId
  requestId?: string
}

/**
 * 判断 2xx 响应体是不是合同形状的 `LogSnapshotInfo`。HTTP 客户端原样返回响应体，类型只是标注；
 * 页面在进成功态前先过这一关，空响应体或形状不对的值按快照创建失败处理。
 */
export function isLogSnapshotInfo(value: unknown): value is LogSnapshotInfo {
  if (!value || typeof value !== 'object') return false
  const data = value as Record<string, unknown>
  const { snapshotId, capturedAt, totalCount, skippedLines, operations } = data
  return typeof snapshotId === 'string' && /^[0-9a-f]{32}$/.test(snapshotId)
    && typeof capturedAt === 'string'
    && typeof totalCount === 'number' && Number.isInteger(totalCount) && totalCount >= 0
    && typeof skippedLines === 'number' && Number.isInteger(skippedLines) && skippedLines >= 0
    && Array.isArray(operations) && operations.every(item => typeof item === 'string')
}

export function createLogsApi(client: ApiClient) {
  return {
    /**
     * 创建快照：虽是 POST，但语义是「读一份固定数据」，由页面用查询承载；
     * 不带请求体，也不接取消信号之外的其他参数。
     */
    createSnapshot: (signal?: AbortSignal) =>
      client.request<LogSnapshotInfo>({ method: 'POST', url: '/log-snapshots', signal }),
    /** 在本人固定快照内筛选分页；signal 与其他读取接口一致，交给 TanStack Query 中止。 */
    listEntries: (snapshotId: string, params: LogEntryParams, signal?: AbortSignal) =>
      client.request<Page<LogEntryView>>({ method: 'GET', url: `/log-snapshots/${snapshotId}/entries`, params, signal }),
  }
}

export type LogsApi = ReturnType<typeof createLogsApi>
export const logsApiKey: InjectionKey<LogsApi> = Symbol('logsApi')

export function useLogsApi(): LogsApi {
  const api = inject(logsApiKey)
  if (!api) throw new Error('日志 API 尚未装配')
  return api
}
