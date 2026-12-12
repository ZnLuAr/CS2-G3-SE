import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import axios, { type AxiosPromise, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios'
import { createApiClient, DOWNLOAD_TIMEOUT_MS, filenameFromDisposition, type DownloadResult } from '../../src/shared/api/client'
import { ApiError } from '../../src/shared/api/errors'
import { exportFailureMessage, FALLBACK_FILENAMES, saveBlob } from '../../src/features/reports/download'

const payload = { message: '导出超过 10000 行，请缩小筛选范围', action: 'continue', errorType: 'InvalidInputError', requestId: null, recordId: null }

function blobResponse(data: Blob | string, status: number, headers: Record<string, string>): AxiosResponse {
  const body = data instanceof Blob ? data : new Blob([data])
  return { data: body, status, statusText: status === 200 ? 'OK' : 'Error', headers, config: {} as InternalAxiosRequestConfig }
}

/** 用 mock 适配器建客户端：download 的 blob 错误体、超时码与响应头都在这里造。
 * axios 只对 AxiosError 之外的对象自动包错误；这里显式抛 AxiosError 模拟失败响应。
 */
function clientWith(adapter: (config: InternalAxiosRequestConfig) => AxiosPromise) {
  const http = axios.create({ adapter })
  vi.spyOn(axios, 'create').mockReturnValue(http)
  const onError = vi.fn()
  const client = createApiClient({ baseURL: '/api', getAccessToken: () => 'token', onError })
  return { client, onError }
}

function statusError(status: number, data: string, code?: string): Promise<AxiosResponse> {
  return Promise.reject(new axios.AxiosError('Request failed', code ?? 'ERR_BAD_REQUEST', {} as InternalAxiosRequestConfig, undefined, blobResponse(data, status, { 'content-type': 'application/json' })))
}

describe('filenameFromDisposition', () => {
  it.each([
    ['attachment; filename="revenue.csv"', 'revenue.csv'],
    ['attachment; filename=revenue.csv', 'revenue.csv'],
    ['ATTACHMENT; FILENAME="revenue.csv"', 'revenue.csv'],
    ['attachment; filename="pay_ments.2026-12-06.csv"', 'pay_ments.2026-12-06.csv'],
  ])('标准形状取文件名：%s', (header, expected) => {
    expect(filenameFromDisposition(header)).toBe(expected)
  })

  it.each([
    [undefined],
    [null],
    [42],
    ['inline; filename="revenue.csv"'],
    ['attachment; filename="../../x.csv"'],
    ['attachment; filename="a\nb.csv"'],
    ['attachment; filename="a;b.csv"'],
    ['attachment; filename=".hidden"'],
    ['attachment; filename="' + 'x'.repeat(130) + '.csv"'],
  ])('缺失或不安全返回 null：%s', header => {
    expect(filenameFromDisposition(header)).toBeNull()
  })
})

describe('createApiClient 的 download（模拟传输）', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('成功时返回 blob 与响应头里的文件名，带 Bearer 头与 60 秒超时', async () => {
    let request: InternalAxiosRequestConfig | undefined
    const { client } = clientWith(async config => {
      request = config
      return blobResponse(new Blob(['a,b']), 200, { 'content-disposition': 'attachment; filename="payments.csv"' })
    })
    const result: DownloadResult = await client.download({ url: '/export/payments', params: { start: '2026-11-30' } })
    expect(request?.headers.Authorization).toBe('Bearer token')
    expect(request?.timeout).toBe(DOWNLOAD_TIMEOUT_MS)
    expect(request?.params).toEqual({ start: '2026-11-30' })
    expect(result.filename).toBe('payments.csv')
    expect(result.blob.size).toBe(3)
  })

  it('错误响应体是合同 JSON 时解析成带后端说明的 ApiError', async () => {
    const { client, onError } = clientWith(async config => statusError(422, JSON.stringify(payload)))
    await expect(client.download({ url: '/export/payments' })).rejects.toMatchObject({
      payload: { message: '导出超过 10000 行，请缩小筛选范围', errorType: 'InvalidInputError' },
      status: 422,
    })
    expect(onError).toHaveBeenCalledTimes(1)
  })

  it('错误响应体是 HTML 或空时落到通用映射，网络失败 status 为 null', async () => {
    const { client } = clientWith(async config => Promise.reject(new axios.AxiosError('Network Error')))
    const error = await client.download({ url: '/export/payments' }).catch((reason: unknown) => reason)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).status).toBeNull()
    expect((error as ApiError).payload.message).toBe('暂时无法连接服务，请稍后重试。')
  })

  it('超时码映射成 TimeoutError，供页面换成交付文案', async () => {
    const { client } = clientWith(async config => Promise.reject(new axios.AxiosError('timeout of 60000ms exceeded', 'ECONNABORTED', config)))
    const error = await client.download({ url: '/export/payments' }).catch((reason: unknown) => reason)
    expect((error as ApiError).payload.errorType).toBe('TimeoutError')
    expect((error as ApiError).status).toBeNull()
  })

  it('401 错误体是 JSON 时给出 login 动作交给全局处理', async () => {
    const loginPayload = { message: '登录已失效，请重新登录。', action: 'login', errorType: 'AuthenticationError', requestId: null, recordId: null }
    const { client } = clientWith(async config => statusError(401, JSON.stringify(loginPayload)))
    const error = await client.download({ url: '/export/payments' }).catch((reason: unknown) => reason)
    expect((error as ApiError).payload.action).toBe('login')
  })

  it('会话中止时抛取消错误且不进 onError', async () => {
    const { client, onError } = clientWith(async config => blobResponse(new Blob(['x']), 200, {}))
    const pending = client.download({ url: '/export/payments' })
    client.cancelRequests()
    await expect(pending).rejects.toSatisfy(axios.isCancel)
    expect(onError).not.toHaveBeenCalled()
  })
})

describe('saveBlob 与导出失败文案', () => {
  let clickSpy: ReturnType<typeof vi.spyOn> | undefined

  beforeEach(() => {
    vi.stubGlobal('URL', {
      ...URL,
      createObjectURL: vi.fn(() => 'blob:test'),
      revokeObjectURL: vi.fn(),
    })
    clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  })

  afterEach(() => {
    clickSpy?.mockRestore()
    vi.unstubAllGlobals()
    vi.useRealTimers()
  })

  it('saveBlob 建对象 URL、点一次隐藏链接并释放', () => {
    vi.useFakeTimers()
    saveBlob(new Blob(['x']), 'revenue.csv')
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1)
    expect(clickSpy).toHaveBeenCalledTimes(1)
    const anchor = clickSpy!.mock.instances[0] as HTMLAnchorElement
    expect(anchor.download).toBe('revenue.csv')
    expect(anchor.rel).toBe('noopener')
    vi.advanceTimersByTime(1100)
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:test')
  })

  it('saveBlob 抛错时由页面 catch 提示「下载失败」', () => {
    vi.stubGlobal('URL', { ...URL, createObjectURL: vi.fn(() => { throw new Error('OOM') }), revokeObjectURL: vi.fn() })
    expect(() => saveBlob(new Blob(['x']), 'revenue.csv')).toThrow('OOM')
  })

  it.each([
    [new ApiError({ ...payload, action: 'continue' } as never, 422), '导出超过 10000 行，请缩小筛选范围'],
    [new ApiError({ message: 'x', action: 'continue', errorType: 'TimeoutError', requestId: null, recordId: null }, null), '导出超时，请缩小日期范围后重试。'],
    [new ApiError({ message: 'x', action: 'continue', errorType: 'NetworkError', requestId: null, recordId: null }, null), '暂时无法连接服务，请检查网络后重试。'],
    [new ApiError({ message: '后端说明', action: 'exit', errorType: 'ResourceError', requestId: null, recordId: null }, 503), '服务暂时不可用，请稍后重试。'],
    [new Error('boom'), '下载失败，请稍后重试。'],
  ])('exportFailureMessage 按失败分支给文案：%#', (error, expected) => {
    expect(exportFailureMessage(error)).toBe(expected)
  })

  it('回落文件名覆盖五类导出', () => {
    expect(Object.keys(FALLBACK_FILENAMES).sort()).toEqual(['coaches', 'memberships', 'payments', 'revenue', 'sessions'])
  })
})
