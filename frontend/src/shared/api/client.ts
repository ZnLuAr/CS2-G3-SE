import axios, { type AxiosError, type AxiosRequestConfig } from 'axios'
import { ApiError, toApiError } from './errors'

interface ClientOptions {
  baseURL: string
  getAccessToken: () => string | null
  onError: (error: ApiError) => void
}

/** 下载结果：文件内容与 Content-Disposition 里的文件名；响应头缺失或文件名不安全时 filename 为 null。 */
export interface DownloadResult {
  blob: Blob
  filename: string | null
}

export interface DownloadConfig {
  url: string
  params?: Record<string, string | undefined>
  signal?: AbortSignal
}

/** 下载单独的超时：导出要读完整张报表，比普通请求的 15 秒长。 */
export const DOWNLOAD_TIMEOUT_MS = 60_000

/** 浏览器保存时直接用作文件名的字符串只允许这些字符：防止响应头里的路径分隔符或控制字符进入保存对话框。 */
const SAFE_FILENAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/

/** 解析 `Content-Disposition: attachment; filename="revenue.csv"`；形状不符或含不安全字符返回 null。 */
export function filenameFromDisposition(header: unknown): string | null {
  if (typeof header !== 'string') return null
  const match = /^attachment;\s*filename="?([^";]+)"?\s*$/i.exec(header.trim())
  const name = match?.[1]
  return name !== undefined && SAFE_FILENAME.test(name) ? name : null
}

/** Blob 转文本：走 FileReader，浏览器与测试环境都支持（jsdom 的 Blob 没有 text 方法）。 */
function readBlobText(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result ?? ''))
    reader.onerror = () => reject(reader.error ?? new Error('读取下载响应失败'))
    reader.readAsText(blob)
  })
}

/** 下载失败的映射：responseType 为 blob 时错误响应体也是 Blob，先读成 JSON 再交给 toApiError 判断是不是合同错误载荷。 */
async function toDownloadError(error: unknown): Promise<ApiError> {
  if (axios.isAxiosError(error)) {
    const requestError: AxiosError = error
    const data = requestError.response?.data
    if (data instanceof Blob && data.size > 0) {
      let parsed: unknown
      try { parsed = JSON.parse(await readBlobText(data)) } catch { parsed = undefined }
      if (parsed !== undefined && requestError.response) {
        // 用解析后的 JSON 重建 AxiosError：toApiError 会判断形状，是合同载荷就得到带后端说明的 ApiError。
        error = new axios.AxiosError(requestError.message, requestError.code, requestError.config, requestError.request, {
          ...requestError.response, data: parsed, status: requestError.response.status,
        })
      }
    }
    if (requestError.code === 'ECONNABORTED' || requestError.code === 'ETIMEDOUT') {
      return new ApiError({ message: '请求超时，请稍后重试。', action: 'continue', errorType: 'TimeoutError', requestId: null, recordId: null }, null)
    }
  }
  return toApiError(error)
}

export function createApiClient(options: ClientOptions) {
  const http = axios.create({ baseURL: options.baseURL, timeout: 15_000 })
  let sessionController = new AbortController()

  /** 身份切换时终止旧请求，防止旧账号数据进入新会话。 */
  function cancelRequests(): void {
    sessionController.abort()
    sessionController = new AbortController()
  }

  async function request<T>(config: AxiosRequestConfig): Promise<T> {
    const token = options.getAccessToken()
    const activeSession = sessionController.signal
    const signal = config.signal
      ? AbortSignal.any([activeSession, config.signal as AbortSignal])
      : activeSession
    try {
      const response = await http.request<T>({
        ...config,
        signal,
        headers: { ...config.headers, ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      })
      // 测试适配器或服务工作线程可能在中止后仍返回响应。
      if (signal.aborted) throw new axios.CanceledError()
      return response.data
    } catch (error) {
      if (axios.isCancel(error) || signal.aborted) throw new axios.CanceledError()
      const mapped = toApiError(error)
      options.onError(mapped)
      throw mapped
    }
  }

  /** CSV 等文件下载：响应是 Blob，错误响应体可能是 JSON，先解析再走统一错误映射；不接页面级取消信号。 */
  async function download(config: DownloadConfig): Promise<DownloadResult> {
    const token = options.getAccessToken()
    const activeSession = sessionController.signal
    const signal = config.signal ? AbortSignal.any([activeSession, config.signal as AbortSignal]) : activeSession
    try {
      const response = await http.request<Blob>({
        url: config.url,
        params: config.params,
        method: 'GET',
        responseType: 'blob',
        timeout: DOWNLOAD_TIMEOUT_MS,
        signal,
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      })
      // 测试适配器或服务工作线程可能在中止后仍返回响应。
      if (signal.aborted) throw new axios.CanceledError()
      return { blob: response.data, filename: filenameFromDisposition(response.headers['content-disposition']) }
    } catch (error) {
      if (axios.isCancel(error) || signal.aborted) throw new axios.CanceledError()
      const mapped = await toDownloadError(error)
      options.onError(mapped)
      throw mapped
    }
  }

  return { request, download, cancelRequests }
}

export type ApiClient = ReturnType<typeof createApiClient>
