import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { nextTick, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import LogsPage from '../../src/features/operation-logs/pages/LogsPage.vue'
import { appContextKey } from '../../src/app/context'
import { logsApiKey, type LogEntryView, type LogSnapshotInfo, type LogsApi } from '../../src/features/operation-logs/api'
import { ApiError } from '../../src/shared/api/errors'

const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const SNAPSHOT: LogSnapshotInfo = {
  snapshotId: 'a'.repeat(32),
  capturedAt: '2026-12-06T02:00:00Z',
  totalCount: 3,
  skippedLines: 0,
  operations: ['attendance.check_in', 'member.create'],
}
const CAPTURED_LOCAL = '2026-12-06 10:00'

function entry(partial: Partial<LogEntryView>): LogEntryView {
  return {
    timestamp: '2026-12-06T01:30:00Z',
    level: 'INFO',
    operation: 'member.create',
    outcome: 'success',
    actorId: '7',
    requestId: null,
    resultId: null,
    errorType: null,
    errorMessage: null,
    attendanceChange: null,
    frames: [],
    truncated: false,
    ...partial,
  }
}

const ENTRY_ERROR = entry({
  level: 'ERROR',
  operation: 'attendance.check_in',
  outcome: 'failed',
  requestId: '550e8400-e29b-41d4-a716-446655440000',
  errorType: 'ScheduleConflict',
  errorMessage: '该时段已被预约',
  truncated: true,
  frames: [{ filename: 'src/web/routers/logs.py', lineNumber: 42, functionName: 'list_entries' }],
})

function page(items: LogEntryView[], total = items.length, page = 1, pageSize = 20) {
  return { items, total, page, pageSize }
}

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  createSnapshot: ReturnType<typeof vi.fn>
  listEntries: ReturnType<typeof vi.fn>
}

const request = (params: object) => expect.objectContaining(params)

async function mountLogs(
  url = '/admin/logs',
  overrides: { snapshot?: ReturnType<typeof vi.fn>; entries?: ReturnType<typeof vi.fn>; snapshotInfo?: LogSnapshotInfo } = {},
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
): Promise<Harness> {
  const snapshotInfo = overrides.snapshotInfo ?? SNAPSHOT
  const createSnapshot = overrides.snapshot ?? vi.fn().mockResolvedValue(snapshotInfo)
  // 默认 total 取 3：两条展示数据之外留出可翻的第二页（快照内 3 条）。
  const listEntries = overrides.entries ?? vi.fn().mockResolvedValue(page([ENTRY_ERROR, entry({})], 3))
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/admin/logs', component: LogsPage }],
  })
  router.push(url)
  await router.isReady()
  const wrapper = mount(LogsPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [logsApiKey as symbol]: { createSnapshot, listEntries } as unknown as LogsApi,
        [appContextKey as symbol]: { auth: { actor: ref(ADMIN) }, fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, createSnapshot, listEntries }
}

let consoleError: ReturnType<typeof vi.spyOn> | undefined
afterEach(() => {
  consoleError?.mockRestore()
  consoleError = undefined
})

/** 查询失败会以 error 抛出，挂载时压掉 Vue 的未处理错误告警。 */
function silenceErrors(): void {
  consoleError = vi.spyOn(console, 'error').mockImplementation(() => {})
}

describe('日志页（模拟响应）', () => {
  it('进入页面自动创建快照，先显示创建中，成功后渲染快照信息与条目表格', async () => {
    let resolve!: (value: LogSnapshotInfo) => void
    const snapshot = vi.fn().mockReturnValue(new Promise<LogSnapshotInfo>(done => { resolve = done }))
    const { wrapper, createSnapshot, listEntries } = await mountLogs('/admin/logs', { snapshot })
    expect(createSnapshot).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('正在创建日志快照…')

    resolve(SNAPSHOT)
    await flushPromises()
    expect(wrapper.text()).toContain(CAPTURED_LOCAL)
    expect(wrapper.text()).toContain('快照内条目3')
    expect(wrapper.text()).toContain('跳过行数0')
    // skippedLines 为 0 时不显示跳过说明提示条。
    expect(wrapper.text()).not.toContain('行日志无法解析')
    expect(listEntries).toHaveBeenCalledWith(
      SNAPSHOT.snapshotId,
      request({ page: 1, pageSize: 20 }),
      expect.any(AbortSignal),
    )
    const rows = wrapper.findAll('tbody tr:not(.log-detail)').map(row => row.text())
    expect(rows[0]).toContain('2026-12-06 09:30')
    expect(rows[0]).toContain('ERROR')
    expect(rows[0]).toContain('失败')
    expect(wrapper.text()).toContain('共 3 条日志')
    expect(wrapper.text()).toContain('时间按浏览器时区显示。')
  })

  it('点击行展开详情：错误信息、调用帧与截断说明；skippedLines > 0 显示跳过说明', async () => {
    const { wrapper } = await mountLogs('/admin/logs', {
      snapshotInfo: { ...SNAPSHOT, skippedLines: 3 },
    })
    expect(wrapper.text()).toContain('有 3 行日志无法解析，已从快照中跳过。')

    await wrapper.findAll('tbody tr')[0].trigger('click')
    await nextTick()
    const detail = wrapper.get('.log-detail')
    expect(detail.text()).toContain('ScheduleConflict')
    expect(detail.text()).toContain('该时段已被预约')
    expect(detail.text()).toContain('src/web/routers/logs.py:42 list_entries')
    expect(detail.text()).toContain('该条日志超过大小上限被截断，内容可能不完整。')
    // 再次点击收起。
    await wrapper.findAll('tbody tr')[0].trigger('click')
    await nextTick()
    expect(wrapper.find('.log-detail').exists()).toBe(false)
  })

  it('行可聚焦并支持键盘展开：回车展开、空格收起，aria-expanded 随之变化', async () => {
    const { wrapper } = await mountLogs('/admin/logs')
    const row = wrapper.findAll('tbody tr')[0]
    expect(row.attributes('tabindex')).toBe('0')
    expect(row.attributes('aria-expanded')).toBe('false')

    await row.trigger('keydown', { key: 'Enter' })
    await nextTick()
    expect(wrapper.find('.log-detail').exists()).toBe(true)
    expect(row.attributes('aria-expanded')).toBe('true')

    await row.trigger('keydown', { key: ' ' })
    await nextTick()
    expect(wrapper.find('.log-detail').exists()).toBe(false)
    expect(row.attributes('aria-expanded')).toBe('false')
  })

  it('操作下拉的选项来自快照响应的 operations；级别与操作下拉立即生效并回第 1 页', async () => {
    const { wrapper, router, listEntries } = await mountLogs('/admin/logs?page=2')
    const options = wrapper.findAll('select[aria-label="操作名称"] option').map(option => (option.element as HTMLOptionElement).value)
    expect(options).toEqual(['', 'attendance.check_in', 'member.create'])

    await wrapper.get('select[aria-label="日志级别"]').setValue('ERROR')
    await flushPromises()
    // 页码 1 是默认值，不进地址栏。
    expect(router.currentRoute.value.query).toEqual({ level: 'ERROR' })
    expect(listEntries).toHaveBeenLastCalledWith(
      SNAPSHOT.snapshotId,
      request({ page: 1, pageSize: 20, level: 'ERROR' }),
      expect.any(AbortSignal),
    )

    await wrapper.get('select[aria-label="操作名称"]').setValue('member.create')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ level: 'ERROR', operation: 'member.create' })
    expect(listEntries).toHaveBeenLastCalledWith(
      SNAPSHOT.snapshotId,
      request({ page: 1, pageSize: 20, level: 'ERROR', operation: 'member.create' }),
      expect.any(AbortSignal),
    )
  })

  it('时间范围与文本编号点「查询」生效并写入地址栏；不合法的输入提示且不发请求', async () => {
    const { wrapper, router, listEntries } = await mountLogs('/admin/logs')
    await wrapper.get('input[aria-label="操作者编号"]').setValue('0')
    await wrapper.get('input[aria-label="请求编号"]').setValue('nope')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('操作者编号应是不以 0 开头的正整数。')
    expect(wrapper.text()).toContain('请求编号应是 UUID 格式。')
    expect(listEntries).toHaveBeenCalledTimes(1)

    await wrapper.get('input[aria-label="操作者编号"]').setValue('7')
    await wrapper.get('input[aria-label="请求编号"]').setValue('550e8400-e29b-41d4-a716-446655440000')
    await wrapper.get('input[aria-label="开始时间"]').setValue('2026-12-06T08:00')
    await wrapper.get('input[aria-label="结束时间"]').setValue('2026-12-06T09:00')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({
      start: '2026-12-06T08:00',
      end: '2026-12-06T09:00',
      actorId: '7',
      requestId: '550e8400-e29b-41d4-a716-446655440000',
    })
    expect(listEntries).toHaveBeenLastCalledWith(
      SNAPSHOT.snapshotId,
      request({
        page: 1, pageSize: 20,
        start: '2026-12-06T00:00:00.000Z', end: '2026-12-06T01:00:00.000Z',
        actorId: '7', requestId: '550e8400-e29b-41d4-a716-446655440000',
      }),
      expect.any(AbortSignal),
    )
  })

  it('时间窗口 start ≥ end 或只填一边时表单顶部提示且不发请求', async () => {
    const { wrapper, listEntries } = await mountLogs('/admin/logs')
    await wrapper.get('input[aria-label="开始时间"]').setValue('2026-12-06T09:00')
    await wrapper.get('input[aria-label="结束时间"]').setValue('2026-12-06T08:00')
    await wrapper.get('form.filters').trigger('submit')
    expect(wrapper.text()).toContain('时间范围的开始必须早于结束。')
    expect(listEntries).toHaveBeenCalledTimes(1)

    await wrapper.get('input[aria-label="结束时间"]').setValue('')
    await wrapper.get('form.filters').trigger('submit')
    expect(wrapper.text()).toContain('时间范围的开始和结束需要同时填写。')
    expect(listEntries).toHaveBeenCalledTimes(1)
  })

  it('空快照与筛选无结果文案区分；清除筛选还原地址栏', async () => {
    const { wrapper, router } = await mountLogs('/admin/logs', {
      entries: vi.fn().mockResolvedValue(page([], 0)),
    })
    expect(wrapper.text()).toContain('日志还是空的')
    expect(wrapper.text()).not.toContain('没有找到匹配的日志条目')

    await go(wrapper, '/admin/logs?operation=member.create')
    expect(wrapper.text()).toContain('没有找到匹配的日志条目')
    await wrapper.get('.state button').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect(wrapper.text()).toContain('日志还是空的')
  })

  it('地址栏页码超出范围时回到第 1 页', async () => {
    const { wrapper, router, listEntries } = await mountLogs('/admin/logs?page=99', {
      entries: vi.fn().mockResolvedValue(page([], 0, 99, 20)),
    })
    expect(router.currentRoute.value.query).toEqual({})
    expect(listEntries).toHaveBeenLastCalledWith(
      SNAPSHOT.snapshotId, request({ page: 1, pageSize: 20 }), expect.any(AbortSignal),
    )
    expect(wrapper.text()).not.toContain('这一页没有日志条目')
  })

  it('翻页与每页条数写回地址栏，请求沿用同一 snapshotId', async () => {
    const { wrapper, router, listEntries } = await mountLogs('/admin/logs?pageSize=50', {
      entries: vi.fn().mockResolvedValue(page([ENTRY_ERROR, entry({})], 128, 1, 50)),
    })
    await wrapper.findAll('.pages button').at(-1)!.trigger('click')
    await flushPromises()
    // 从第 1 页翻到第 2 页：起始页码是默认值不进地址栏，落点写 page=2。
    expect(router.currentRoute.value.query).toEqual({ page: '2', pageSize: '50' })
    expect(listEntries).toHaveBeenLastCalledWith(
      SNAPSHOT.snapshotId, request({ page: 2, pageSize: 50 }), expect.any(AbortSignal),
    )
    await wrapper.get('select[aria-label="每页条数"]').setValue('20')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
  })

  it('「刷新快照」触发第二次 POST，snapshotId 更新且回到第 1 页；操作不在新快照列表时静默回落', async () => {
    const newSnapshot = { ...SNAPSHOT, snapshotId: 'b'.repeat(32), operations: ['member.create'] }
    const snapshot = vi.fn().mockResolvedValueOnce(SNAPSHOT).mockResolvedValueOnce(newSnapshot)
    const { wrapper, router, listEntries } = await mountLogs('/admin/logs?operation=attendance.check_in&page=2', { snapshot })

    await wrapper.get('button.btn-secondary:not(form button)').trigger('click')
    await flushPromises()
    expect(snapshot).toHaveBeenCalledTimes(2)
    // 页码回到第 1 页（默认值不进地址栏），失效的 operation 回落为未筛选。
    expect(router.currentRoute.value.query).toEqual({})
    expect(listEntries).toHaveBeenLastCalledWith(
      newSnapshot.snapshotId, request({ page: 1, pageSize: 20 }), expect.any(AbortSignal),
    )
    // operation=attendance.check_in 不在新快照的 operations 里，下拉回落到「全部」。
    expect((wrapper.get('select[aria-label="操作名称"]').element as HTMLSelectElement).value).toBe('')
  })

  it('窗口重新聚焦与网络重连不创建新快照；重新挂载时重建', async () => {
    const { wrapper, queryClient, createSnapshot } = await mountLogs('/admin/logs')
    expect(createSnapshot).toHaveBeenCalledTimes(1)

    // 派发真实的聚焦与重连事件：快照查询已显式关闭 refetchOnWindowFocus / refetchOnReconnect。
    window.dispatchEvent(new Event('focus'))
    document.dispatchEvent(new Event('visibilitychange'))
    await flushPromises()
    expect(createSnapshot).toHaveBeenCalledTimes(1)

    window.dispatchEvent(new Event('online'))
    await flushPromises()
    expect(createSnapshot).toHaveBeenCalledTimes(1)

    // 条目查询的重试只重发 GET，不创建新快照。
    await queryClient.refetchQueries({ queryKey: ['logs-entries'] })
    await flushPromises()
    expect(createSnapshot).toHaveBeenCalledTimes(1)

    // 卸载后重新挂载：refetchOnMount: 'always' 触发一次新的 POST。
    wrapper.unmount()
    const again = await mountLogs('/admin/logs', {}, queryClient)
    expect(again.createSnapshot).toHaveBeenCalledTimes(1)
  })

  it('条目 409 提示快照已失效，重新创建后新快照恢复列表并沿用筛选', async () => {
    silenceErrors()
    const entries = vi.fn()
      .mockResolvedValueOnce(page([entry({})], 23))
      .mockRejectedValueOnce(failure(409, '日志快照已过期，请重新创建', 'ConflictError'))
      .mockResolvedValueOnce(page([entry({})]))
    const { wrapper, createSnapshot } = await mountLogs('/admin/logs?level=ERROR', { entries })
    expect(wrapper.findAll('tbody tr:not(.log-detail)')).toHaveLength(1)

    // 在同一快照上翻页，此时快照已过期。
    await wrapper.findAll('.pages button').at(-1)!.trigger('click')
    await flushPromises()
    const stale = await wrapper.get('.notice--warn')
    expect(stale.text()).toContain('日志快照已失效')
    expect(stale.text()).toContain('快照创建已超过 10 分钟')
    // 筛选控件保留，表格区换成提示条。
    expect(wrapper.find('form.filters').exists()).toBe(true)
    expect(wrapper.find('table').exists()).toBe(false)

    await stale.get('button').trigger('click')
    await flushPromises()
    expect(createSnapshot).toHaveBeenCalledTimes(2)
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
    expect(wrapper.findAll('tbody tr:not(.log-detail)')).toHaveLength(1)
    // 沿用当前筛选：级别下拉仍是 ERROR，页码回到第 1 页。
    expect((wrapper.get('select[aria-label="日志级别"]').element as HTMLSelectElement).value).toBe('ERROR')
    expect(wrapper.vm.$router.currentRoute.value.query).toEqual({ level: 'ERROR' })
  })

  it('条目 404 提示快照不存在或已被替换，重新创建恢复', async () => {
    silenceErrors()
    const entries = vi.fn()
      .mockResolvedValueOnce(page([entry({})], 23))
      .mockRejectedValueOnce(failure(404, '日志快照不存在，请重新创建', 'NotFoundError'))
      .mockResolvedValueOnce(page([entry({})]))
    const { wrapper, createSnapshot } = await mountLogs('/admin/logs', { entries })
    await wrapper.findAll('.pages button').at(-1)!.trigger('click')
    await flushPromises()
    const stale = await wrapper.get('.notice--warn')
    expect(stale.text()).toContain('快照不存在或已被新的刷新替换')

    await stale.get('button').trigger('click')
    await flushPromises()
    expect(createSnapshot).toHaveBeenCalledTimes(2)
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
  })

  it('条目其他错误：首次失败替换式错误态，已有结果后的刷新失败保留表格', async () => {
    silenceErrors()
    const entries = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(page([entry({})]))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
    const { wrapper, queryClient } = await mountLogs('/admin/logs', { entries })
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('日志条目加载失败')
    expect(wrapper.find('table').exists()).toBe(false)

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('tbody tr:not(.log-detail)')).toHaveLength(1)

    // 同一查询的后台刷新失败：表格与分页保留，只在上方给出错误与重试。
    await queryClient.refetchQueries({ queryKey: ['logs-entries'] })
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('日志条目刷新失败')
    expect(wrapper.findAll('tbody tr:not(.log-detail)')).toHaveLength(1)
    expect(wrapper.text()).toContain('共 1 条日志')
  })

  it('快照创建失败显示原因与重试；响应体形状不对按错误态处理', async () => {
    silenceErrors()
    const snapshot = vi.fn().mockRejectedValue(failure(403, '只有管理员可以执行该操作', 'PermissionDenied'))
    const { wrapper, createSnapshot } = await mountLogs('/admin/logs', { snapshot })
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('日志快照创建失败')
    expect(alert.text()).toContain('只有管理员可以执行该操作')
    expect(wrapper.find('form.filters').exists()).toBe(false)

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(createSnapshot).toHaveBeenCalledTimes(2)

    // 2xx 响应体不是合同形状：不进成功态，按创建失败处理。
    const broken = await mountLogs('/admin/logs', { snapshot: vi.fn().mockResolvedValue({ nope: true }) })
    expect(broken.wrapper.get('[role="alert"]').text()).toContain('日志快照创建失败')
    expect(broken.wrapper.text()).toContain('快照响应格式不正确')
  })
})

async function go(wrapper: VueWrapper, url: string): Promise<void> {
  await wrapper.vm.$router.replace(url)
  await flushPromises()
}
