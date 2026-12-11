import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import axios from 'axios'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createPinia } from 'pinia'
import EquipmentFaultReportPage from '../../src/features/equipment/pages/EquipmentFaultReportPage.vue'
import { appContextKey } from '../../src/app/context'
import { pendingSpecs } from '../../src/app/pendingOperations'
import { createPendingCommandsStore, pendingKey, type PendingCommand, type PendingCommandsStore } from '../../src/shared/pendingCommands'
import { isRequestId } from '../../src/shared/requests'
import { equipmentApiKey, type EquipmentApi, type EquipmentView, type MaintenanceView } from '../../src/features/equipment/api'
import { ApiError } from '../../src/shared/api/errors'
import { formatDateTime } from '../../src/shared/format'
import type { Actor } from '../../src/shared/api/types'

// jsdom 没有实现 <dialog> 的 showModal / close：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件，和浏览器一致。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
})

const CREATED = '2026-11-30T12:00:00Z'
const REPORTED = '2026-12-02T02:30:00Z'
const MEMBER: Actor = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }

const TREADMILL: EquipmentView = { id: '9007199254740993', assetCode: 'TM-01', name: '跑步机 01', location: '一楼有氧区', status: 'available', createdAt: CREATED, updatedAt: CREATED }
const IN_REPAIR: EquipmentView = { ...TREADMILL, status: 'maintenance' }
const RETIRED: EquipmentView = { ...TREADMILL, status: 'retired' }
const RECORD: MaintenanceView = { id: '35', equipmentId: '9007199254740993', description: '跑带打滑，速度调不上去。', reportedAt: REPORTED, resolvedAt: null, operatorId: '7', resolvedBy: null }
const REQUEST_ID = '550e8400-e29b-41d4-a716-446655440000'
/** 刷新或从横幅进入前留在存储里的待核实记录：挂在跑步机上，属于会员账号 7。 */
const STORED: PendingCommand = {
  requestId: REQUEST_ID, operation: 'report_fault',
  input: { equipmentId: '9007199254740993', description: '跑带打滑，速度调不上去。' },
  savedAt: '2026-12-02T02:00:00.000Z',
}

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', fields?: string[]) {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId: null, fields }, status)
}

/** 手动决定何时返回（或失败）的请求，用来构造「请求在途时页面已换器械或卸载」这类时序。 */
function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>(done => { resolve = done })
  return { promise, resolve }
}

/** 只实现 Storage 接口，setItem 可以按需抛错。 */
function throwingStorage(): Storage {
  const map = new Map<string, string>()
  return {
    get length() { return map.size },
    key: index => [...map.keys()][index] ?? null,
    getItem: key => map.get(key) ?? null,
    setItem: () => { throw new DOMException('QuotaExceededError') },
    removeItem: key => { map.delete(key) },
    clear: () => { map.clear() },
  }
}

interface Harness {
  root: VueWrapper
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  pendingCommands: PendingCommandsStore
  getEquipment: ReturnType<typeof vi.fn>
  reportFault: ReturnType<typeof vi.fn>
  getFaultReportByRequest: ReturnType<typeof vi.fn>
}

interface MountOptions {
  url?: string
  actor?: Actor
  getEquipment?: ReturnType<typeof vi.fn>
  reportFault?: ReturnType<typeof vi.fn>
  getFaultReportByRequest?: ReturnType<typeof vi.fn>
  /** 种子记录在 store 创建前写进存储，模拟刷新或从横幅进来时已经有待核实记录。 */
  seed?: PendingCommand[]
  /** 默认用 jsdom 的 sessionStorage；要模拟存储写入失败时换成自己的实现。 */
  storage?: Storage
}

async function mountFault(options: MountOptions = {}): Promise<Harness> {
  const url = options.url ?? '/equipment/9007199254740993/fault-report'
  const actor = options.actor ?? MEMBER
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/equipment/:equipmentId/fault-report', component: EquipmentFaultReportPage },
      { path: '/equipment/:equipmentId', component: { template: '<div>详情 {{ $route.params.equipmentId }}</div>' } },
      { path: '/equipment', component: { template: '<div>器械列表</div>' } },
      { path: '/admin/equipment', component: { template: '<div>器械管理</div>' } },
      { path: '/login', name: 'login', component: { template: '<div>登录</div>' } },
      { path: '/service-unavailable', name: 'unavailable', component: { template: '<div>服务不可用</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  // 页面要经 RouterView 渲染，onBeforeRouteLeave 才会挂到这条路由上。
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const storage = options.storage ?? sessionStorage
  for (const record of options.seed ?? []) storage.setItem(pendingKey(actor.accountId, record), JSON.stringify(record))
  const pendingCommands = createPendingCommandsStore({ storage, specs: pendingSpecs })(createPinia())
  const getEquipment = options.getEquipment ?? vi.fn().mockResolvedValue(TREADMILL)
  const reportFault = options.reportFault ?? vi.fn().mockResolvedValue(RECORD)
  const getFaultReportByRequest = options.getFaultReportByRequest ?? vi.fn().mockResolvedValue(RECORD)
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [equipmentApiKey as symbol]: {
          getEquipment, reportFault, getFaultReportByRequest, listEquipment: vi.fn(),
        } as unknown as EquipmentApi,
        [appContextKey as symbol]: {
          auth: reactive({ actor }), fatalMessage: ref<string | null>(null), pendingCommands, pendingSpecs,
        },
      },
    },
  })
  await flushPromises()
  return {
    root: wrapper, page: wrapper.findComponent(EquipmentFaultReportPage), router, queryClient, pendingCommands,
    getEquipment, reportFault, getFaultReportByRequest,
  }
}

async function submit(page: VueWrapper, description: string): Promise<void> {
  await page.get('#equipment-description').setValue(description)
  await page.get('form').trigger('submit')
  await flushPromises()
}

function storedKeys(): string[] {
  return Array.from({ length: sessionStorage.length }, (_, index) => sessionStorage.key(index) ?? '')
}

beforeEach(() => sessionStorage.clear())

describe('器械报修页（模拟响应）', () => {
  it('整页刷新拦截：描述有内容时 beforeunload 被取消；空表单、待核实面板与结果面板下不拦', async () => {
    const dirty = await mountFault()
    await dirty.page.get('#equipment-description').setValue('跑带打滑')
    const dirtyEvent = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(dirtyEvent)
    expect(dirtyEvent.defaultPrevented).toBe(true)
    dirty.root.unmount()

    const clean = await mountFault()
    const cleanEvent = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(cleanEvent)
    expect(cleanEvent.defaultPrevented).toBe(false)
    clean.root.unmount()

    const pending = await mountFault({
      reportFault: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getFaultReportByRequest: vi.fn().mockRejectedValue(failure(404, '报修记录不存在')),
    })
    await submit(pending.page, '跑带打滑')
    expect(pending.page.get('.notice--warn').text()).toContain('报修结果未确认')
    const pendingEvent = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(pendingEvent)
    expect(pendingEvent.defaultPrevented).toBe(false)
    pending.root.unmount()

    // 第三段留下了待核实记录：清掉后再挂载，否则页面会接管它并自动核实，直接进结果面板。
    sessionStorage.clear()
    const done = await mountFault()
    await submit(done.page, '跑带打滑')
    expect(done.page.find('form').exists()).toBe(false)
    expect(done.page.get('.result-block').attributes('aria-label')).toBe('报修结果')
    const doneEvent = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(doneEvent)
    expect(doneEvent.defaultPrevented).toBe(false)
    done.root.unmount()
  })
  it('空闲：顶部显示报修对象的状态、名称与资产编号，表单只有一个描述字段与一个主按钮；取消与返回指向器械详情', async () => {
    const member = await mountFault()
    const target = member.page.get('.fault-target')
    expect(target.attributes('aria-label')).toBe('报修对象')
    expect(target.get('.badge').text()).toBe('可用')
    expect(target.get('.fault-target__name').text()).toBe('跑步机 01')
    expect(target.get('.fault-target__meta').text()).toBe('资产编号 TM-01')
    expect(member.page.get('form').attributes('aria-label')).toBe('器械报修')
    expect(member.page.get('#equipment-description-hint').text()).toBe('1～1000 个字符，写明故障现象，方便维修人员定位。')
    expect(member.page.findAll('.btn-primary').map(button => button.text())).toEqual(['提交报修'])
    expect(member.page.get('a.btn-secondary').text()).toBe('取消')
    expect(member.page.get('a.btn-secondary').attributes('href')).toBe('/equipment/9007199254740993')
    expect(member.page.get('.back').text()).toBe('返回器械详情')
    expect(member.page.get('.back').attributes('href')).toBe('/equipment/9007199254740993')
    expect(member.getFaultReportByRequest).not.toHaveBeenCalled()

    const admin = await mountFault({ actor: ADMIN })
    expect(admin.page.get('.back').text()).toBe('返回器械详情')
  })

  it('维修中的器械不显示表单：说明已有未完成的维修，主按钮是查看器械详情', async () => {
    const { page } = await mountFault({ getEquipment: vi.fn().mockResolvedValue(IN_REPAIR) })
    expect(page.find('form').exists()).toBe(false)
    const empty = page.get('.state--empty')
    expect(empty.get('h2').text()).toBe('这件器械正在维修')
    expect(empty.get('p').text()).toBe('已有未完成的维修记录，完成后再报修。')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['查看器械详情'])
    expect(page.get('.btn-primary').attributes('href')).toBe('/equipment/9007199254740993')
  })

  it('已报废的器械不显示表单：正文给出下一步（联系前台）', async () => {
    const { page } = await mountFault({ getEquipment: vi.fn().mockResolvedValue(RETIRED) })
    expect(page.find('form').exists()).toBe(false)
    const empty = page.get('.state--empty')
    expect(empty.get('h2').text()).toBe('已报废的器械不能报修')
    expect(empty.get('p').text()).toBe('这件器械已报废，不能再报修。如有需要请联系前台。')
  })

  it('前端校验：空描述与超过 1000 个字符都在字段下提示，不发请求、不写记录', async () => {
    const { page, reportFault } = await mountFault()
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(page.get('#equipment-description-error').text()).toBe('请填写故障描述。')
    expect(reportFault).not.toHaveBeenCalled()

    await submit(page, '𝐀'.repeat(1001))
    expect(page.get('#equipment-description-error').text()).toBe('故障描述不能超过 1000 个字符。')
    expect(reportFault).not.toHaveBeenCalled()
    expect(storedKeys()).toEqual([])
  })

  it('提交先保存待核实记录再发请求：键名带账号、操作与请求编号，内容与请求体一致；成功后记录清除', async () => {
    let savedKey = ''
    let savedJson = ''
    const reportFault = vi.fn().mockImplementation(async () => {
      // 请求发出的瞬间快照存储；成功后记录会被清掉，之后读不到。
      savedKey = storedKeys()[0] ?? ''
      savedJson = sessionStorage.getItem(savedKey) ?? ''
      return RECORD
    })
    const { page } = await mountFault({ reportFault })
    await submit(page, ' 跑带打滑，速度调不上去。 ')
    // POST 发出时记录已经写进存储：键名是前缀 + 账号 + 操作名 + 请求编号。
    expect(savedKey).toMatch(/^gym\.pending\.7\.report_fault\.[0-9a-f-]{36}$/)
    const requestId = reportFault.mock.calls[0]![2] as string
    expect(isRequestId(requestId)).toBe(true)
    expect(savedKey).toBe(`gym.pending.7.report_fault.${requestId}`)
    // 记录内容：编号与请求体一致，输入是去首尾空白后的规范化值，保存时间可解析。
    const stored = JSON.parse(savedJson) as PendingCommand
    expect(stored.requestId).toBe(requestId)
    expect(stored.operation).toBe('report_fault')
    expect(stored.input).toEqual({ equipmentId: '9007199254740993', description: '跑带打滑，速度调不上去。' })
    expect(Number.isFinite(Date.parse(stored.savedAt))).toBe(true)
    // 成功后记录清除。
    expect(storedKeys()).toEqual([])
  })

  it('浏览器存储不可用：提示恢复存储，不生成记录也不发请求，表单照常可编辑', async () => {
    const { page, reportFault } = await mountFault({ storage: throwingStorage() })
    await submit(page, '跑带打滑')
    expect(reportFault).not.toHaveBeenCalled()
    expect(page.get('.notice--err').text()).toContain('浏览器存储不可用，无法记录本次报修的请求编号')
    expect(page.get('#equipment-description').attributes('readonly')).toBeUndefined()
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['提交报修'])
  })

  it('提交成功：面板显示维修记录编号、描述、报修时间与「未完成」，器械缓存失效，主按钮查看器械详情', async () => {
    const { page, router, queryClient } = await mountFault()
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await submit(page, ' 跑带打滑，速度调不上去。 ')
    expect(page.find('form').exists()).toBe(false)
    const result = page.get('.result-block')
    expect(result.attributes('aria-label')).toBe('报修结果')
    expect(result.get('.notice--ok').text()).toContain('报修已登记')
    expect(result.findAll('dt').map(dt => dt.text())).toEqual(['维修记录编号', '故障描述', '报修时间', '状态'])
    expect(result.findAll('dd').map(dd => dd.text()))
      .toEqual(['35', '跑带打滑，速度调不上去。', formatDateTime(REPORTED), '未完成'])
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '7'] })
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['查看器械详情'])
    expect(page.get('.btn-primary').attributes('href')).toBe('/equipment/9007199254740993')
    expect(page.get('a.btn-secondary').text()).toBe('返回器械列表')
    expect(router.currentRoute.value.path).toBe('/equipment/9007199254740993/fault-report')
  })

  it('422 字段错误显示在描述字段下并保留输入；没有 fields 的 422 也归到字段下；记录随之清除', async () => {
    const reportFault = vi.fn()
      .mockRejectedValueOnce(failure(422, '描述包含不允许的字符', 'continue', ['description']))
      .mockRejectedValueOnce(failure(422, '请求字段格式不正确'))
    const { page } = await mountFault({ reportFault })
    await submit(page, '跑带打滑')
    expect(page.get('#equipment-description-error').text()).toBe('描述包含不允许的字符')
    expect((page.get('#equipment-description').element as HTMLTextAreaElement).value).toBe('跑带打滑')
    expect(storedKeys()).toEqual([])

    await submit(page, '跑带打滑')
    expect(page.get('#equipment-description-error').text()).toBe('请求字段格式不正确')
    expect(page.find('.notice--err').exists()).toBe(false)
    expect(storedKeys()).toEqual([])
  })

  it('409 当前不能报修：提示条里保留后端原句与查看详情链接，提交禁用，输入保留；记录清除；同一句结论不重复出现', async () => {
    const reportFault = vi.fn().mockRejectedValue(failure(409, '这件器械已有未完成的维修，不能重复报修'))
    const { page, queryClient } = await mountFault({ reportFault })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await submit(page, '跑带打滑')
    const notice = page.get('.notice--err')
    expect(notice.text()).toContain('这件器械已有未完成的维修，不能重复报修')
    expect(notice.get('a').text()).toBe('查看器械详情')
    expect(notice.get('a').attributes('href')).toBe('/equipment/9007199254740993')
    expect((page.get('#equipment-description').element as HTMLTextAreaElement).value).toBe('跑带打滑')
    expect(page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect(invalidate).toHaveBeenCalled()
    expect(storedKeys()).toEqual([])
    // 「这件器械当前不能报修。」只在提示条说一次：字段错误与表单脚注都不再重复这句。
    expect(page.find('#equipment-description-error').exists()).toBe(false)
    expect(page.findAll('.footnote')).toHaveLength(0)
    expect(page.text()).not.toContain('这件器械当前不能报修')

    // 被拒绝后提交已禁用：再点提交也不发请求。
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(reportFault).toHaveBeenCalledTimes(1)
  })

  it('409 之后详情刷新成维修中：状态卡不替换表单，后端的拒绝说明与已填的描述都保留，提交保持禁用', async () => {
    const reportFault = vi.fn().mockRejectedValue(failure(409, '这件器械已有未完成的维修，不能重复报修'))
    // 详情请求依次是：挂载回填（可用）、409 之后让查询失效触发的重取（维修中）。
    const getEquipment = vi.fn().mockResolvedValueOnce(TREADMILL).mockResolvedValue(IN_REPAIR)
    const { page, queryClient } = await mountFault({ reportFault, getEquipment })
    await submit(page, '跑带打滑')
    expect(getEquipment).toHaveBeenCalledTimes(2)
    // 顶部的报修对象随刷新显示维修中；表单没有被状态说明卡换掉。
    expect(page.get('.fault-target .badge').text()).toBe('维修中')
    expect(page.get('form').attributes('aria-label')).toBe('器械报修')
    const notice = page.get('.notice--err')
    expect(notice.text()).toContain('这件器械已有未完成的维修，不能重复报修')
    expect(notice.get('a').text()).toBe('查看器械详情')
    expect(notice.get('a').attributes('href')).toBe('/equipment/9007199254740993')
    expect((page.get('#equipment-description').element as HTMLTextAreaElement).value).toBe('跑带打滑')
    expect(page.get('#equipment-description').attributes('readonly')).toBeUndefined()
    expect(page.get('button[type="submit"]').text()).toBe('提交报修')
    expect(page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect(page.find('.state--empty').exists()).toBe(false)
    expect(queryClient.getQueryData(['equipment', '7', 'detail', '9007199254740993'])).toEqual(IN_REPAIR)
  })

  it('409 锁定期间详情再读到其他状态：保持锁定；读到器械恢复可用：解除锁定、清掉拒绝说明，可以再次提交', async () => {
    const reportFault = vi.fn()
      .mockRejectedValueOnce(failure(409, '这件器械已有未完成的维修，不能重复报修'))
      .mockResolvedValue(RECORD)
    // 详情请求依次是：挂载回填（可用）、409 之后的重取（维修中）、之后的两次刷新（已报废、可用）、
    // 报修成功后让查询失效触发的重取。
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(IN_REPAIR)
      .mockResolvedValueOnce(RETIRED)
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValue(IN_REPAIR)
    const { page, queryClient } = await mountFault({ reportFault, getEquipment })
    await submit(page, '跑带打滑')
    expect(page.get('.notice--err').text()).toContain('这件器械已有未完成的维修，不能重复报修')
    expect(page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    const detailKey = ['equipment', '7', 'detail', '9007199254740993'] as const

    // 刷新读到其他状态：锁定与拒绝说明都保持。
    await queryClient.refetchQueries({ queryKey: detailKey, exact: true })
    await flushPromises()
    expect(page.get('.fault-target .badge').text()).toBe('已报废')
    expect(page.get('.notice--err').text()).toContain('这件器械已有未完成的维修，不能重复报修')
    expect(page.get('button[type="submit"]').attributes('disabled')).toBeDefined()

    // 之后的刷新读到可用：解除锁定、清掉拒绝说明，描述保留。
    await queryClient.refetchQueries({ queryKey: detailKey, exact: true })
    await flushPromises()
    expect(page.get('.fault-target .badge').text()).toBe('可用')
    expect(page.find('.notice--err').exists()).toBe(false)
    expect(page.get('button[type="submit"]').attributes('disabled')).toBeUndefined()
    expect((page.get('#equipment-description').element as HTMLTextAreaElement).value).toBe('跑带打滑')

    // 再次提交可以发出请求并进入结果面板；这次提交带新的请求编号。
    await submit(page, '跑带打滑，需要检修')
    expect(reportFault).toHaveBeenCalledTimes(2)
    expect(reportFault.mock.calls[1]![1]).toBe('跑带打滑，需要检修')
    expect(isRequestId(reportFault.mock.calls[1]![2] as string)).toBe(true)
    expect(reportFault.mock.calls[1]![2]).not.toBe(reportFault.mock.calls[0]![2])
    expect(page.find('form').exists()).toBe(false)
    expect(page.get('.result-block .notice--ok').text()).toContain('报修已登记')
    expect(storedKeys()).toEqual([])
  })

  it('详情 404 与提交期间 404 都按「没有找到这件器械」处理，按角色给返回入口；提交期间的 404 清掉记录', async () => {
    const missing = await mountFault({ url: '/equipment/999/fault-report', getEquipment: vi.fn().mockRejectedValue(failure(404, '器械不存在')) })
    const alert = missing.page.get('[role="alert"]')
    expect(alert.text()).toContain('没有找到这件器械')
    expect(alert.get('a').text()).toBe('返回器械列表')
    expect(alert.get('a').attributes('href')).toBe('/equipment')
    expect(missing.page.find('.back').exists()).toBe(false)

    const gone = await mountFault({ getEquipment: vi.fn().mockResolvedValue(TREADMILL), reportFault: vi.fn().mockRejectedValue(failure(404, '器械不存在')) })
    await submit(gone.page, '跑带打滑')
    expect(gone.page.get('[role="alert"]').text()).toContain('没有找到这件器械')
    expect(storedKeys()).toEqual([])
  })

  it('提交结果未知（503 verify）自动按请求编号核实一次：查到后记录清除、进结果面板、器械缓存失效，不再发第二次 POST', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const { page, reportFault: posted, getFaultReportByRequest, queryClient } = await mountFault({ reportFault })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await submit(page, '跑带打滑')
    expect(posted).toHaveBeenCalledTimes(1)
    expect(getFaultReportByRequest).toHaveBeenCalledTimes(1)
    expect(getFaultReportByRequest).toHaveBeenCalledWith(posted.mock.calls[0]![2])
    expect(storedKeys()).toEqual([])
    const result = page.get('.result-block')
    expect(result.get('.notice--ok').text()).toContain('报修已登记')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '7'] })
  })

  it('网络错误与 2xx 形状不符同样按结果未知处理：自动按编号核实一次，不再发第二次 POST', async () => {
    const network = await mountFault({
      reportFault: vi.fn().mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。')),
      getFaultReportByRequest: vi.fn().mockResolvedValue(RECORD),
    })
    await submit(network.page, '跑带打滑')
    expect(network.reportFault).toHaveBeenCalledTimes(1)
    expect(network.getFaultReportByRequest).toHaveBeenCalledTimes(1)
    expect(network.page.get('.result-block .notice--ok').text()).toContain('报修已登记')

    const malformed = await mountFault({
      reportFault: vi.fn().mockResolvedValueOnce(null),
      getFaultReportByRequest: vi.fn().mockResolvedValue(RECORD),
    })
    await submit(malformed.page, '跑带打滑')
    expect(malformed.reportFault).toHaveBeenCalledTimes(1)
    expect(malformed.getFaultReportByRequest).toHaveBeenCalledTimes(1)
    expect(malformed.page.get('.result-block .notice--ok').text()).toContain('报修已登记')
  })

  it('接口适配之外抛出的异常：提交按结果未知进待核实面板（不自动核实），记录保留；手动再查遇到同类异常说明暂时无法查询', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(new TypeError('adapter crashed'))
    const getFaultReportByRequest = vi.fn().mockRejectedValue(new TypeError('adapter crashed'))
    const { page } = await mountFault({ reportFault, getFaultReportByRequest })
    await submit(page, '跑带打滑')
    expect(page.get('.notice--warn').text()).toContain('报修结果未确认')
    expect(getFaultReportByRequest).not.toHaveBeenCalled()
    expect(storedKeys()).toHaveLength(1)

    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(getFaultReportByRequest).toHaveBeenCalledTimes(1)
    expect(page.get('.notice--warn').text()).toContain('暂时无法查询，请稍后再试。')
    expect(storedKeys()).toHaveLength(1)
  })

  it('提交收到 401：记录保留，进待核实面板，不自动核实', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(failure(401, '登录已失效', 'login'))
    const { page, getFaultReportByRequest } = await mountFault({ reportFault })
    await submit(page, '跑带打滑')
    // 401 由全局处理器回登录页：这里不发查询，记录留给原账号重新登录后核实。
    expect(getFaultReportByRequest).not.toHaveBeenCalled()
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('报修结果未确认')
    expect(page.get('#equipment-description').attributes('readonly')).toBeDefined()
    expect(storedKeys()).toHaveLength(1)
  })

  it('核实收到 401：记录保留，面板说明不变，不记成暂时无法查询', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getFaultReportByRequest = vi.fn()
      .mockRejectedValueOnce(failure(404, '报修记录不存在'))
      .mockRejectedValueOnce(failure(401, '登录已失效', 'login'))
    const { page } = await mountFault({ reportFault, getFaultReportByRequest })
    await submit(page, '跑带打滑')
    expect(page.get('.notice--warn').text()).toContain('暂时查不到这次报修的结果')

    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(getFaultReportByRequest).toHaveBeenCalledTimes(2)
    // 全局处理器回登录页：这次查询没有结论，上一次的说明保留，面板回到可以再查的状态。
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('报修结果未确认')
    expect(warn.text()).toContain('暂时查不到这次报修的结果')
    expect(warn.text()).not.toContain('暂时无法查询')
    expect(page.findAll('button').map(button => button.text())).toEqual(['再查一次', '按原内容重试'])
    expect(storedKeys()).toHaveLength(1)
  })

  it('核实 404：面板说明暂时查不到、记录保留；「再查一次」只发 GET；「按原内容重试」请求体与首次完全相同，成功后记录清除', async () => {
    const reportFault = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockResolvedValue(RECORD)
    const getFaultReportByRequest = vi.fn().mockRejectedValue(failure(404, '报修记录不存在'))
    const { page } = await mountFault({ reportFault, getFaultReportByRequest })
    await submit(page, '跑带打滑，速度调不上去。')
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('报修结果未确认')
    expect(warn.text()).toContain('暂时查不到这次报修的结果')
    expect(warn.text()).toContain('重试用同一个请求编号，服务端已登记时返回原记录，不会重复报修')
    expect(storedKeys()).toHaveLength(1)

    // 「再查一次」只发 GET，不重发 POST。
    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(getFaultReportByRequest).toHaveBeenCalledTimes(2)
    expect(reportFault).toHaveBeenCalledTimes(1)
    expect(warn.text()).toContain('暂时查不到这次报修的结果')

    // 「按原内容重试」：同一器械、同一描述、同一请求编号。
    await page.findAll('button').find(button => button.text() === '按原内容重试')!.trigger('click')
    await flushPromises()
    expect(reportFault).toHaveBeenCalledTimes(2)
    expect(reportFault.mock.calls[1]).toEqual(reportFault.mock.calls[0])
    expect(page.find('form').exists()).toBe(false)
    expect(page.get('.result-block .notice--ok').text()).toContain('报修已登记')
    expect(storedKeys()).toEqual([])
  })

  it('核实 404 后「按原内容重试」被 409 拒绝：记录保留、面板显示拒绝原句并收起重试；再查一次 404 后重试入口重新出现', async () => {
    const reportFault = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockRejectedValueOnce(failure(409, '这件器械已有未完成的维修，不能重复报修'))
    const getFaultReportByRequest = vi.fn().mockRejectedValue(failure(404, '报修记录不存在'))
    const { page } = await mountFault({ reportFault, getFaultReportByRequest })
    await submit(page, '跑带打滑')
    expect(page.get('.notice--warn').text()).toContain('暂时查不到这次报修的结果')

    // 重试被拒只拒绝这一次重发：最初那次提交的结果仍待核实，记录不能清掉，器械状态已变所以缓存失效。
    await page.findAll('button').find(button => button.text() === '按原内容重试')!.trigger('click')
    await flushPromises()
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('按原内容重试被拒绝：这件器械已有未完成的维修，不能重复报修')
    expect(warn.text()).toContain('最初那次提交的结果仍待核实，可以稍后再查一次')
    expect(page.find('.notice--err').exists()).toBe(false)
    expect(page.findAll('button').find(button => button.text() === '按原内容重试')).toBeUndefined()
    expect(page.findAll('button').find(button => button.text() === '再查一次')!.attributes('disabled')).toBeUndefined()
    expect(storedKeys()).toHaveLength(1)

    // 再查一次仍查不到：面板换成查不到的说明，拒绝原句不再显示，「按原内容重试」重新出现。
    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(warn.text()).toContain('暂时查不到这次报修的结果')
    expect(warn.text()).not.toContain('按原内容重试被拒绝')
    expect(page.findAll('button').find(button => button.text() === '按原内容重试')).toBeDefined()
    expect(storedKeys()).toHaveLength(1)
  })

  it('待核实面板里「按原内容重试」在途时，面板说明说的是重新提交，不是核实', async () => {
    const retrying = deferred<MaintenanceView>()
    const reportFault = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockReturnValueOnce(retrying.promise)
    const getFaultReportByRequest = vi.fn().mockRejectedValue(failure(404, '报修记录不存在'))
    const { page } = await mountFault({ reportFault, getFaultReportByRequest })
    await submit(page, '跑带打滑')
    expect(page.get('.notice--warn').text()).toContain('暂时查不到这次报修的结果')

    await page.findAll('button').find(button => button.text() === '按原内容重试')!.trigger('click')
    await flushPromises()
    expect(reportFault).toHaveBeenCalledTimes(2)
    // 这时发的是提交请求：面板只说明正在重新提交，不显示「正在核实」，也不带上一次查不到的结论。
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('正在按原内容重新提交：使用同一个请求编号，服务端已登记时返回原记录，不会重复报修。')
    expect(warn.text()).not.toContain('正在按请求编号核实')
    expect(warn.text()).not.toContain('暂时查不到这次报修的结果')
    expect(page.findAll('button').find(button => button.text() === '正在提交…')!.attributes('disabled')).toBeDefined()

    // 重试返回维修记录：进入结果面板，记录清除。
    retrying.resolve(RECORD)
    await flushPromises()
    expect(page.get('.result-block .notice--ok').text()).toContain('报修已登记')
    expect(storedKeys()).toEqual([])
  })

  it('待核实面板里「按原内容重试」在途时请求被取消：面板收起、表单可编辑，描述与已保存的记录都保留', async () => {
    const reportFault = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockRejectedValueOnce(new axios.CanceledError('canceled'))
    const getFaultReportByRequest = vi.fn().mockRejectedValue(failure(404, '报修记录不存在'))
    const { page } = await mountFault({ reportFault, getFaultReportByRequest })
    await submit(page, '跑带打滑')
    expect(page.get('.notice--warn').text()).toContain('暂时查不到这次报修的结果')

    await page.findAll('button').find(button => button.text() === '按原内容重试')!.trigger('click')
    await flushPromises()
    // 取消的请求没有带回结果：页面回到普通表单，没有待核实面板；已保存的记录留着，下次提交时接管它再核实。
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(page.get('#equipment-description').attributes('readonly')).toBeUndefined()
    expect((page.get('#equipment-description').element as HTMLTextAreaElement).value).toBe('跑带打滑')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['提交报修'])
    expect(getFaultReportByRequest).toHaveBeenCalledTimes(1)
    expect(storedKeys()).toHaveLength(1)
  })

  it('核实 409：记录清除、表单恢复可编辑、描述保留，表单顶部显示后端原句', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getFaultReportByRequest = vi.fn().mockRejectedValue(failure(409, '请求编号已被其他操作使用'))
    const { page } = await mountFault({ reportFault, getFaultReportByRequest })
    await submit(page, '跑带打滑')
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(page.get('.notice--err').text()).toContain('请求编号已被其他操作使用')
    expect(page.get('#equipment-description').attributes('readonly')).toBeUndefined()
    expect((page.get('#equipment-description').element as HTMLTextAreaElement).value).toBe('跑带打滑')
    expect(page.get('button[type="submit"]').attributes('disabled')).toBeUndefined()
    expect(storedKeys()).toEqual([])
  })

  it('核实失败（网络、5xx、403、2xx 形状不符）：面板说明暂时无法查询，记录保留', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getFaultReportByRequest = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockRejectedValueOnce(failure(503, '服务暂时不可用'))
      .mockRejectedValueOnce(failure(403, '没有权限查询这条报修'))
      .mockResolvedValueOnce({ id: '35' })
    const { page } = await mountFault({ reportFault, getFaultReportByRequest })
    await submit(page, '跑带打滑')
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('暂时无法查询，请稍后再试。')
    expect(storedKeys()).toHaveLength(1)

    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(warn.text()).toContain('暂时无法查询，请稍后再试。')
    expect(storedKeys()).toHaveLength(1)

    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(warn.text()).toContain('暂时无法查询，请稍后再试。')
    expect(storedKeys()).toHaveLength(1)

    // 2xx 但响应体不是维修记录：这次查询不算数，同样按查询失败处理。
    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(warn.text()).toContain('暂时无法查询，请稍后再试。')
    expect(storedKeys()).toHaveLength(1)
  })

  it('结果未知的响应是服务要求退出：只进待核实面板，不发任何请求，记录保留', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务维护，请重新进入', 'exit'))
    const getFaultReportByRequest = vi.fn()
    const { page } = await mountFault({ reportFault, getFaultReportByRequest })
    await submit(page, '跑带打滑')
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('报修结果未确认')
    expect(warn.text()).toContain('上次提交没有收到明确结果，正在按请求编号核实；核实只查询，不会重复提交。')
    expect(reportFault).toHaveBeenCalledTimes(1)
    expect(getFaultReportByRequest).not.toHaveBeenCalled()
    expect(storedKeys()).toHaveLength(1)
  })

  it('刷新恢复：挂载时接管本账号本器械的记录，描述回填并只读，自动核实一次，查到后进结果面板', async () => {
    const gate = deferred<MaintenanceView>()
    const getFaultReportByRequest = vi.fn().mockReturnValue(gate.promise)
    const { page } = await mountFault({ seed: [STORED], getFaultReportByRequest })
    expect(getFaultReportByRequest).toHaveBeenCalledTimes(1)
    expect(getFaultReportByRequest).toHaveBeenCalledWith(REQUEST_ID)
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('报修结果未确认')
    expect(warn.text()).toContain('正在按请求编号查询报修结果…')
    expect((page.get('#equipment-description').element as HTMLTextAreaElement).value).toBe('跑带打滑，速度调不上去。')
    expect(page.get('#equipment-description').attributes('readonly')).toBeDefined()
    expect(page.get('#equipment-description-hint').text()).toBe('核实期间这项不能修改。')

    gate.resolve(RECORD)
    await flushPromises()
    expect(page.get('.result-block .notice--ok').text()).toContain('报修已登记')
    expect(storedKeys()).toEqual([])
  })

  it('接管了待核实记录时面板优先：详情状态已是维修中仍显示表单里的待核实面板', async () => {
    const gate = deferred<MaintenanceView>()
    const { page } = await mountFault({
      getEquipment: vi.fn().mockResolvedValue(IN_REPAIR),
      seed: [STORED],
      getFaultReportByRequest: vi.fn().mockReturnValue(gate.promise),
    })
    expect(page.get('form').attributes('aria-label')).toBe('器械报修')
    expect(page.get('.notice--warn').text()).toContain('报修结果未确认')
    expect(page.find('.state--empty').exists()).toBe(false)
  })

  it('详情加载失败或 404 时接管了的记录照样自动核实', async () => {
    const failing = await mountFault({
      getEquipment: vi.fn().mockRejectedValue(new TypeError('adapter crashed')),
      seed: [STORED],
      getFaultReportByRequest: vi.fn().mockReturnValue(deferred<MaintenanceView>().promise),
    })
    expect(failing.getFaultReportByRequest).toHaveBeenCalledTimes(1)

    const missingRecord: PendingCommand = { ...STORED, input: { equipmentId: '999', description: '跑带打滑。' } }
    const missing = await mountFault({
      url: '/equipment/999/fault-report',
      getEquipment: vi.fn().mockRejectedValue(failure(404, '器械不存在')),
      seed: [missingRecord],
      getFaultReportByRequest: vi.fn().mockReturnValue(deferred<MaintenanceView>().promise),
    })
    expect(missing.getFaultReportByRequest).toHaveBeenCalledTimes(1)
  })

  it('接管了待核实记录而详情读取失败、核实查到：结果面板与读取失败提示同时可见，记录清除', async () => {
    const gate = deferred<MaintenanceView>()
    const { page } = await mountFault({
      getEquipment: vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。')),
      seed: [STORED],
      getFaultReportByRequest: vi.fn().mockReturnValue(gate.promise),
    })
    expect(page.get('.notice--warn').text()).toContain('正在按请求编号查询报修结果…')
    gate.resolve(RECORD)
    await flushPromises()
    // 核实查到维修记录：结果面板照常显示，器械详情读不到只在上方补一条失败提示，不再盖住面板。
    const result = page.get('.result-block')
    expect(result.get('.notice--ok').text()).toContain('报修已登记')
    const alert = page.findAll('[role="alert"]').find(item => item.text().includes('器械资料加载失败'))
    expect(alert).toBeDefined()
    expect(alert!.get('button').text()).toBe('重试')
    expect(page.find('.fault-target').exists()).toBe(false)
    expect(storedKeys()).toEqual([])
  })

  it('接管了待核实记录而详情读取失败、核实 404：待核实面板可见，再查与按原内容重试都可用，记录保留', async () => {
    const { page } = await mountFault({
      getEquipment: vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。')),
      seed: [STORED],
      getFaultReportByRequest: vi.fn().mockRejectedValue(failure(404, '报修记录不存在')),
    })
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('暂时查不到这次报修的结果')
    expect(page.get('form').attributes('aria-label')).toBe('器械报修')
    expect(page.findAll('button').find(button => button.text() === '再查一次')!.attributes('disabled')).toBeUndefined()
    expect(page.findAll('button').find(button => button.text() === '按原内容重试')!.attributes('disabled')).toBeUndefined()
    const alert = page.findAll('[role="alert"]').find(item => item.text().includes('器械资料加载失败'))
    expect(alert).toBeDefined()
    expect(alert!.get('button').text()).toBe('重试')
    expect(storedKeys()).toHaveLength(1)
  })

  it('别的器械的报修记录不接管、不发查询；别的账号的记录读不到', async () => {
    const otherEquipment: PendingCommand = { ...STORED, input: { equipmentId: '6', description: '托架变形。' } }
    const getFaultReportByRequest = vi.fn()
    await mountFault({ seed: [otherEquipment], getFaultReportByRequest })
    expect(getFaultReportByRequest).not.toHaveBeenCalled()

    sessionStorage.setItem(pendingKey('9', STORED), JSON.stringify(STORED))
    const stranger = await mountFault({ getFaultReportByRequest })
    expect(stranger.getFaultReportByRequest).not.toHaveBeenCalled()
    expect(stranger.page.get('#equipment-description').attributes('readonly')).toBeUndefined()
    expect(stranger.page.find('.notice--warn').exists()).toBe(false)
  })

  it('提交在途时请求被取消（如会话清除时中止旧请求）：不进面板、不发查询、页面回到表单，已保存的记录保留；再次提交接管记录并核实', async () => {
    const reportFault = vi.fn()
      .mockRejectedValueOnce(new axios.CanceledError('canceled'))
      .mockResolvedValue(RECORD)
    const gate = deferred<MaintenanceView>()
    const getFaultReportByRequest = vi.fn().mockReturnValue(gate.promise)
    const { page } = await mountFault({ reportFault, getFaultReportByRequest })
    await page.get('#equipment-description').setValue('跑带打滑')
    await page.get('form').trigger('submit')
    await flushPromises()
    // 取消的请求没有带回结果：不算结果未知，不进待核实面板，也不自动核实。
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(page.find('.result-block').exists()).toBe(false)
    expect(getFaultReportByRequest).not.toHaveBeenCalled()
    expect(storedKeys()).toHaveLength(1)
    // 表单恢复可编辑、描述保留。
    expect(page.get('#equipment-description').attributes('readonly')).toBeUndefined()
    expect((page.get('#equipment-description').element as HTMLTextAreaElement).value).toBe('跑带打滑')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['提交报修'])

    // 再次提交接管存储里的记录：转入待核实面板并核实，不生成新编号、不发第二次 POST。
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(reportFault).toHaveBeenCalledTimes(1)
    expect(getFaultReportByRequest).toHaveBeenCalledTimes(1)
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('报修结果未确认')
    expect(warn.text()).toContain('正在按请求编号查询报修结果…')
  })

  it('待核实面板里核实请求被取消：面板保留、说明不变，不记成暂时无法查询', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getFaultReportByRequest = vi.fn()
      .mockRejectedValueOnce(failure(404, '报修记录不存在'))
      .mockRejectedValueOnce(new axios.CanceledError('canceled'))
    const { page } = await mountFault({ reportFault, getFaultReportByRequest })
    await submit(page, '跑带打滑')
    expect(page.get('.notice--warn').text()).toContain('暂时查不到这次报修的结果')
    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('报修结果未确认')
    // 上一次的查询说明保留，不换成「暂时无法查询」。
    expect(warn.text()).toContain('暂时查不到这次报修的结果')
    expect(warn.text()).not.toContain('暂时无法查询')
    expect(page.findAll('button').map(button => button.text())).toEqual(['再查一次', '按原内容重试'])
    expect(storedKeys()).toHaveLength(1)
  })

  it('再次核实进行中只显示查询中的说明，不显示上一次的结论；查到后进结果面板', async () => {
    const second = deferred<MaintenanceView>()
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getFaultReportByRequest = vi.fn()
      .mockRejectedValueOnce(failure(404, '报修记录不存在'))
      .mockReturnValueOnce(second.promise)
    const { page } = await mountFault({ reportFault, getFaultReportByRequest })
    await submit(page, '跑带打滑')
    expect(page.get('.notice--warn').text()).toContain('暂时查不到这次报修的结果')

    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    const warn = page.get('.notice--warn')
    expect(page.findAll('button').find(button => button.text() === '正在查询…')!.attributes('disabled')).toBeDefined()
    expect(warn.text()).toContain('正在按请求编号查询报修结果…')
    expect(warn.text()).not.toContain('暂时查不到')

    second.resolve(RECORD)
    await flushPromises()
    expect(page.get('.result-block .notice--ok').text()).toContain('报修已登记')
  })

  it('首次 409 InvalidState（状态不允许报修）：显示后端原句并锁定提交，不出现「已登记」，记录清除', async () => {
    const reportFault = vi.fn().mockRejectedValue(new ApiError({ message: '器械处于维修中，不能报修', action: 'continue', errorType: 'InvalidState', requestId: null, recordId: null }, 409))
    const { page } = await mountFault({ reportFault })
    await submit(page, '跑带打滑')
    const notice = page.get('.notice--err')
    expect(notice.text()).toContain('器械处于维修中，不能报修')
    expect(notice.get('a').text()).toBe('查看器械详情')
    expect(page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect((page.get('#equipment-description').element as HTMLTextAreaElement).value).toBe('跑带打滑')
    expect(page.find('.result-block').exists()).toBe(false)
    expect(page.text()).not.toContain('报修已登记')
    expect(storedKeys()).toEqual([])
  })

  it('首次 409 ConflictError（已有未完成的维修）：同样按明确拒绝处理，不按已登记', async () => {
    const reportFault = vi.fn().mockRejectedValue(new ApiError({ message: '这件器械已有未完成的维修，不能重复报修', action: 'continue', errorType: 'ConflictError', requestId: null, recordId: null }, 409))
    const { page } = await mountFault({ reportFault })
    await submit(page, '跑带打滑')
    const notice = page.get('.notice--err')
    expect(notice.text()).toContain('这件器械已有未完成的维修，不能重复报修')
    expect(page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect(page.find('.result-block').exists()).toBe(false)
    expect(page.text()).not.toContain('报修已登记')
    expect(storedKeys()).toEqual([])
  })

  it('结果面板：核实的记录已完成时状态显示「已完成」，正文说明这条维修记录已经完成', async () => {
    const finished: MaintenanceView = { ...RECORD, resolvedAt: '2026-12-03T09:00:00Z', resolvedBy: '4' }
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getFaultReportByRequest = vi.fn().mockResolvedValue(finished)
    const { page } = await mountFault({ reportFault, getFaultReportByRequest })
    await submit(page, '跑带打滑，速度调不上去。')
    const result = page.get('.result-block')
    expect(result.get('.notice--ok').text()).toContain('报修已登记')
    expect(result.text()).toContain('这条维修记录已经完成。')
    expect(result.text()).not.toContain('器械已转为维修中')
    expect(result.findAll('dd').map(dd => dd.text())).toEqual(['35', '跑带打滑，速度调不上去。', formatDateTime(REPORTED), '已完成'])
    expect(storedKeys()).toEqual([])
  })

  it('全局跳转不弹离开确认：描述有内容时跳登录页或服务不可用页照常进行', async () => {
    for (const name of ['login', 'unavailable']) {
      const { page, router } = await mountFault()
      await page.get('#equipment-description').setValue('跑带打滑')
      await router.push({ name })
      await flushPromises()
      // 全局处理发起的跳转直接放行：没有确认对话框，路由到达目标页。
      expect(router.currentRoute.value.name).toBe(name)
      expect(page.find('dialog').exists()).toBe(false)
      expect(page.exists()).toBe(false)
    }
  })


  it('同一路由内换到另一件器械：整体重置后按新器械查找记录并接管', async () => {
    const dumbbell: EquipmentView = { id: '6', assetCode: 'DB-02', name: '哑铃架 02', location: '二楼力量区', status: 'available', createdAt: CREATED, updatedAt: CREATED }
    const forDumbbell: PendingCommand = {
      requestId: '0b1e8a5e-6f1d-4d2b-9c3a-7e5f1a2b3c4d', operation: 'report_fault',
      input: { equipmentId: '6', description: '托架变形。' }, savedAt: '2026-12-02T02:00:00.000Z',
    }
    const gate = deferred<MaintenanceView>()
    const getFaultReportByRequest = vi.fn().mockReturnValue(gate.promise)
    const getEquipment = vi.fn().mockResolvedValueOnce(TREADMILL).mockResolvedValue(dumbbell)
    const { page, router } = await mountFault({ seed: [forDumbbell], getEquipment, getFaultReportByRequest })
    expect(getFaultReportByRequest).not.toHaveBeenCalled()

    await router.push('/equipment/6/fault-report')
    await flushPromises()
    expect(getEquipment).toHaveBeenCalledTimes(2)
    expect(getFaultReportByRequest).toHaveBeenCalledTimes(1)
    expect(getFaultReportByRequest).toHaveBeenCalledWith(forDumbbell.requestId)
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('正在按请求编号查询报修结果…')
    expect((page.get('#equipment-description').element as HTMLTextAreaElement).value).toBe('托架变形。')
  })

  it('同一路由内换到另一件器械：描述有内容时先确认，继续填写留在原器械，放弃后切换并清空描述', async () => {
    const getEquipment = vi.fn().mockResolvedValue(TREADMILL)
    const { page, router } = await mountFault({ getEquipment })
    await page.get('#equipment-description').setValue('跑带打滑')

    const staying = router.push('/equipment/6/fault-report')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/equipment/9007199254740993/fault-report')
    const dialog = page.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('放弃已填写的内容？')
    await dialog.findAll('button').find(button => button.text() === '继续填写')!.trigger('click')
    await staying
    expect(router.currentRoute.value.path).toBe('/equipment/9007199254740993/fault-report')
    expect((page.get('#equipment-description').element as HTMLTextAreaElement).value).toBe('跑带打滑')

    const leaving = router.push('/equipment/6/fault-report')
    await flushPromises()
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await leaving
    expect(router.currentRoute.value.path).toBe('/equipment/6/fault-report')
    expect(getEquipment).toHaveBeenCalledTimes(2)
    // 新器械的资料读回后表单才出现：整体重置后描述是空的。
    await flushPromises()
    expect((page.get('#equipment-description').element as HTMLTextAreaElement).value).toBe('')
  })

  it('提交在途时切到另一件器械：迟到的成功不写新页面，只让器械查询缓存失效，记录保留', async () => {
    let resolve!: (value: MaintenanceView) => void
    const pending = new Promise<MaintenanceView>(done => { resolve = done })
    const reportFault = vi.fn().mockReturnValue(pending)
    const { page, router, queryClient } = await mountFault({ reportFault })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.get('#equipment-description').setValue('跑带打滑')
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(reportFault).toHaveBeenCalledTimes(1)

    // 提交在途时直接切到另一件器械（route.params 变化触发整体重置，不弹离开确认）。
    await router.push('/equipment/6/fault-report')
    await flushPromises()
    resolve(RECORD)
    await flushPromises()

    expect(page.get('#equipment-description').attributes('readonly')).toBeUndefined()
    expect((page.get('#equipment-description').element as HTMLTextAreaElement).value).toBe('')
    expect(page.find('.result-block').exists()).toBe(false)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '7'] })
    expect(storedKeys()).toHaveLength(1)
  })

  it('提交在途时离开页面，请求在卸载后才成功：不写页面状态、记录保留、器械缓存失效；重新进入按编号核实后进结果面板', async () => {
    const pending = deferred<MaintenanceView>()
    const reportFault = vi.fn().mockReturnValue(pending.promise)
    const getFaultReportByRequest = vi.fn().mockResolvedValue(RECORD)
    const { root, page, router, queryClient } = await mountFault({ reportFault, getFaultReportByRequest })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.get('#equipment-description').setValue('跑带打滑')
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(reportFault).toHaveBeenCalledTimes(1)

    // 提交中直接离开（不弹离开确认），页面卸载。
    await router.push('/equipment')
    await flushPromises()
    expect((page.vm as unknown as { $: { isUnmounted: boolean } }).$.isUnmounted).toBe(true)

    // 请求随后成功：记录仍在存储里（卸载后的实例不删它），器械缓存照样失效。
    pending.resolve(RECORD)
    await flushPromises()
    expect(storedKeys()).toHaveLength(1)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '7'] })

    // 重新进入报修页：新实例接管记录并按编号查到这次成功，不会再发第二次 POST。
    await router.push('/equipment/9007199254740993/fault-report')
    await flushPromises()
    const again = root.findComponent(EquipmentFaultReportPage)
    expect(getFaultReportByRequest).toHaveBeenCalledWith(reportFault.mock.calls[0]![2])
    expect(again.get('.result-block .notice--ok').text()).toContain('报修已登记')
    expect(reportFault).toHaveBeenCalledTimes(1)
    expect(storedKeys()).toEqual([])
  })

  it('核实还在途时离开页面，请求在卸载后才成功：不写页面状态、记录保留、器械缓存失效', async () => {
    const gate = deferred<MaintenanceView>()
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getFaultReportByRequest = vi.fn().mockReturnValue(gate.promise)
    const { page, router, queryClient } = await mountFault({ reportFault, getFaultReportByRequest })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await submit(page, '跑带打滑')
    expect(getFaultReportByRequest).toHaveBeenCalledTimes(1)

    await router.push('/equipment')
    await flushPromises()
    gate.resolve(RECORD)
    await flushPromises()
    expect(storedKeys()).toHaveLength(1)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '7'] })
  })

  it('离开确认：描述有内容时弹出对话框，放弃后才离开；待核实直接离开', async () => {
    const { page, router } = await mountFault()
    await page.get('#equipment-description').setValue('跑带打滑')
    const staying = router.push('/equipment')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/equipment/9007199254740993/fault-report')
    const dialog = page.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('放弃已填写的内容？')
    expect(dialog.get('.dialog__message').text()).toBe('故障描述还没有提交，返回后需要重新填写。')
    await dialog.findAll('button').find(button => button.text() === '继续填写')!.trigger('click')
    await staying
    expect(router.currentRoute.value.path).toBe('/equipment/9007199254740993/fault-report')

    const leaving = router.push('/equipment')
    await flushPromises()
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await leaving
    expect(router.currentRoute.value.path).toBe('/equipment')

    // 待核实状态直接离开。
    const pendingCase = await mountFault({
      reportFault: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getFaultReportByRequest: vi.fn().mockRejectedValue(failure(404, '报修记录不存在')),
    })
    await submit(pendingCase.page, '跑带打滑')
    expect(pendingCase.page.get('.notice--warn').text()).toContain('报修结果未确认')
    await pendingCase.router.push('/equipment')
    expect(pendingCase.router.currentRoute.value.path).toBe('/equipment')
  })
})
