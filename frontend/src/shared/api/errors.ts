import axios from 'axios'
import { isEntityId, type ApiErrorPayload } from './types'

export class ApiError extends Error {
  constructor(readonly payload: ApiErrorPayload, readonly status: number | null) {
    super(payload.message)
    this.name = 'ApiError'
  }
}

function isErrorPayload(value: unknown): value is ApiErrorPayload {
  if (!value || typeof value !== 'object') return false
  const data = value as Record<string, unknown>
  return typeof data.message === 'string'
    && typeof data.action === 'string'
    && ['continue', 'login', 'exit', 'verify'].includes(String(data.action))
    && typeof data.errorType === 'string'
    && (data.requestId === null || typeof data.requestId === 'string')
    && (data.recordId === null || isEntityId(data.recordId))
}

/** 安全地映射 HTTP/网络失败；保留结果核实编号，不拼接原始请求或响应。 */
export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error
  const status = axios.isAxiosError(error) ? error.response?.status ?? null : null
  if (axios.isAxiosError(error) && isErrorPayload(error.response?.data)) {
    return new ApiError(error.response.data, status)
  }
  return new ApiError({
    message: status === 401 ? '登录已失效，请重新登录。' : '暂时无法连接服务，请稍后重试。',
    action: status === 401 ? 'login' : 'continue',
    errorType: status === null ? 'NetworkError' : 'HttpError',
    requestId: null,
    recordId: null,
  }, status)
}

/** 读取类请求失败时显示的原因；登录失效和退出由全局处理，这里只给出说明文字。 */
export function loadFailureMessage(error: unknown): string {
  if (error instanceof ApiError) {
    const { action, message } = error.payload
    if (action === 'login') return '登录已失效，请重新登录。'
    if (action === 'exit' || action === 'verify') return '服务暂时不可用，请稍后重试。'
    if (error.status === null) return '暂时无法连接服务。请检查网络后重试。'
    return message
  }
  return '暂时无法连接服务。请检查网络后重试。'
}

/**
 * 提交结果是否未知：网络错误、超时、服务端 5xx（含 `action=verify` 的 OutcomeUnknownError）都算。
 * 结果未知时不能直接重发命令，要先按原请求编号核实。
 */
export function isUnknownOutcome(error: unknown): boolean {
  if (!(error instanceof ApiError)) return false
  return error.status === null || error.status >= 500 || error.payload.action === 'verify'
}

/** 请求字段校验失败（422）时后端附带的安全字段路径，例如 `['name']`；不是这类错误时返回空数组。 */
export function invalidFields(error: unknown): string[] {
  if (!(error instanceof ApiError) || error.status !== 422) return []
  const fields = error.payload.fields
  if (!Array.isArray(fields)) return []
  return fields.filter((field): field is string => typeof field === 'string' && field.length > 0)
}
