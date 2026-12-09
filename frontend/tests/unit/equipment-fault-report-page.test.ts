import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import axios from 'axios'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import EquipmentFaultReportPage from '../../src/features/equipment/pages/EquipmentFaultReportPage.vue'
import { appContextKey } from '../../src/app/context'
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

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', fields?: string[]) {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId: null, fields }, status)
}

/** 手动决定何时返回（或失败）的详情请求，用来构造「请求在途时缓存被并发改写」这类时序。 */
function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>(done => { resolve = done })
  return { promise, resolve }
}

interface Harness {
  root: VueWrapper
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  getEquipment: ReturnType<typeof vi.fn>
  reportFault: ReturnType<typeof vi.fn>
}

interface MountOptions {
  url?: string
  actor?: Actor
  getEquipment?: ReturnType<typeof vi.fn>
  reportFault?: ReturnType<typeof vi.fn>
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
    ],
  })
  router.push(url)
  await router.isReady()
  // 页面要经 RouterView 渲染，onBeforeRouteLeave 才会挂到这条路由上。
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const getEquipment = options.getEquipment ?? vi.fn().mockResolvedValue(TREADMILL)
  const reportFault = options.reportFault ?? vi.fn().mockResolvedValue(RECORD)
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [equipmentApiKey as symbol]: {
          getEquipment, reportFault, listEquipment: vi.fn(),
        } as unknown as EquipmentApi,
        [appContextKey as symbol]: { auth: reactive({ actor }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { root: wrapper, page: wrapper.findComponent(EquipmentFaultReportPage), router, queryClient, getEquipment, reportFault }
}

async function submit(page: VueWrapper, description: string): Promise<void> {
  await page.get('#equipment-description').setValue(description)
  await page.get('form').trigger('submit')
  await flushPromises()
}

describe('器械报修页（模拟响应）', () => {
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

  it('前端校验：空描述与超过 1000 个字符都在字段下提示，不发请求', async () => {
    const { page, reportFault } = await mountFault()
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(page.get('#equipment-description-error').text()).toBe('请填写故障描述。')
    expect(reportFault).not.toHaveBeenCalled()

    await submit(page, '𝐀'.repeat(1001))
    expect(page.get('#equipment-description-error').text()).toBe('故障描述不能超过 1000 个字符。')
    expect(reportFault).not.toHaveBeenCalled()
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

  it('422 字段错误显示在描述字段下并保留输入；没有 fields 的 422 也归到字段下', async () => {
    const reportFault = vi.fn()
      .mockRejectedValueOnce(failure(422, '描述包含不允许的字符', 'continue', ['description']))
      .mockRejectedValueOnce(failure(422, '请求字段格式不正确'))
    const { page } = await mountFault({ reportFault })
    await submit(page, '跑带打滑')
    expect(page.get('#equipment-description-error').text()).toBe('描述包含不允许的字符')
    expect((page.get('#equipment-description').element as HTMLTextAreaElement).value).toBe('跑带打滑')

    await submit(page, '跑带打滑')
    expect(page.get('#equipment-description-error').text()).toBe('请求字段格式不正确')
    expect(page.find('.notice--err').exists()).toBe(false)
  })

  it('409 当前不能报修：提示条里保留后端原句与查看详情链接，提交禁用，输入保留；同一句结论不重复出现', async () => {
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

    // 再次提交可以发出请求并进入结果面板。
    await submit(page, '跑带打滑，需要检修')
    expect(reportFault).toHaveBeenCalledTimes(2)
    expect(reportFault.mock.calls[1]![1]).toBe('跑带打滑，需要检修')
    expect(page.find('form').exists()).toBe(false)
    expect(page.get('.result-block .notice--ok').text()).toContain('报修已登记')
  })

  it('详情 404 与提交期间 404 都按「没有找到这件器械」处理，按角色给返回入口', async () => {
    const missing = await mountFault({ url: '/equipment/999/fault-report', getEquipment: vi.fn().mockRejectedValue(failure(404, '器械不存在')) })
    const alert = missing.page.get('[role="alert"]')
    expect(alert.text()).toContain('没有找到这件器械')
    expect(alert.get('a').text()).toBe('返回器械列表')
    expect(alert.get('a').attributes('href')).toBe('/equipment')
    expect(missing.page.find('.back').exists()).toBe(false)

    const gone = await mountFault({ getEquipment: vi.fn().mockResolvedValue(TREADMILL), reportFault: vi.fn().mockRejectedValue(failure(404, '器械不存在')) })
    await submit(gone.page, '跑带打滑')
    expect(gone.page.get('[role="alert"]').text()).toContain('没有找到这件器械')
  })

  it('提交结果未知（503 verify）自动核对：器械已是维修中，面板显示未确认与当前状态，不再发第二次 POST', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValue(IN_REPAIR)
    const { page, queryClient, router } = await mountFault({ getEquipment, reportFault })
    await submit(page, '跑带打滑')
    expect(reportFault).toHaveBeenCalledTimes(1)
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('报修结果未确认')
    expect(warn.text()).toContain('上次提交没有收到明确结果，这条报修是否登记无法确认。核对只查询器械状态，不会重复提交。')
    expect(warn.text()).toContain('器械当前状态：维修中。这件器械已有未完成的报修，但不能确认是这一次提交，请管理员在器械详情的维修记录中核对。')
    // 器械状态与本次提交没有绑定关系：页面不再声称「已登记」，也没有结果面板。
    expect(page.find('.result-block').exists()).toBe(false)
    expect(page.text()).not.toContain('报修已登记')
    // 核对到的视图写回详情缓存（键与详情查询一致），顶部「报修对象」徽标随之更新。
    expect(queryClient.getQueryData(['equipment', '7', 'detail', '9007199254740993'])).toEqual(IN_REPAIR)
    expect(page.get('.fault-target .badge').text()).toBe('维修中')
    // 维修中不提供「发起新报修」；主按钮是「查看器械详情」，次按钮是「刷新状态」。
    expect(page.findAll('button').map(button => button.text())).toEqual(['刷新状态'])
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['查看器械详情'])
    expect(router.currentRoute.value.path).toBe('/equipment/9007199254740993/fault-report')
  })

  it('网络异常与 2xx 形状不对：停在待核实面板不自动核对，也不再发第二次 POST', async () => {
    const network = await mountFault({ reportFault: vi.fn().mockRejectedValueOnce(new TypeError('adapter crashed')) })
    await submit(network.page, '跑带打滑')
    expect(network.page.get('.notice--warn').text()).toContain('报修结果未确认')
    expect(network.getEquipment).toHaveBeenCalledTimes(1)
    expect(network.reportFault).toHaveBeenCalledTimes(1)

    const malformed = await mountFault({ reportFault: vi.fn().mockResolvedValueOnce(null) })
    await submit(malformed.page, '跑带打滑')
    expect(malformed.page.get('.notice--warn').text()).toContain('报修结果未确认')
    expect(malformed.getEquipment).toHaveBeenCalledTimes(1)
  })

  it('2xx 形状不对进面板：说明可以点「刷新状态」查询而不是暂时无法查询，刷新后按状态给结论', async () => {
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(IN_REPAIR)
    const { page } = await mountFault({ getEquipment, reportFault: vi.fn().mockResolvedValueOnce(null) })
    await submit(page, '跑带打滑')
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('报修结果未确认')
    expect(warn.text()).toContain('点“刷新状态”查询器械当前状态。')
    expect(warn.text()).not.toContain('暂时无法查询')
    // 畸形成功体不自动核对：详情请求还是挂载那一次。
    expect(getEquipment).toHaveBeenCalledTimes(1)

    await page.findAll('button').find(button => button.text() === '刷新状态')!.trigger('click')
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('器械当前状态：维修中。')
  })

  it('结果未知的响应是服务要求退出：进入待核实面板后不再发任何请求', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务维护，请重新进入', 'exit'))
    const getEquipment = vi.fn().mockResolvedValue(TREADMILL)
    const { page } = await mountFault({ getEquipment, reportFault })
    await submit(page, '跑带打滑')
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('报修结果未确认')
    expect(warn.text()).toContain('点“刷新状态”查询器械当前状态。')
    expect(reportFault).toHaveBeenCalledTimes(1)
    // 退出响应由全局处理器接管：页面不再发新的详情请求，getEquipment 停在挂载那一次。
    expect(getEquipment).toHaveBeenCalledTimes(1)
  })

  it('结果未知核对到器械可用：停在待核实面板，描述冻结；「刷新状态」查到维修中后更新结论', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValue(IN_REPAIR)
    const { page } = await mountFault({ getEquipment, reportFault })
    await submit(page, '跑带打滑')
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('报修结果未确认')
    expect(warn.text()).toContain('上次提交没有收到明确结果，这条报修是否登记无法确认。核对只查询器械状态，不会重复提交。')
    expect(warn.text()).toContain('器械当前状态：可用。如果刚才的报修已登记，维修也已经完成；需要报修请发起新报修。')
    expect(page.get('#equipment-description').attributes('readonly')).toBeDefined()
    expect(page.get('#equipment-description-hint').text()).toBe('核实期间这项不能修改。')
    expect((page.get('#equipment-description').element as HTMLTextAreaElement).value).toBe('跑带打滑')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['查看器械详情'])
    expect(page.findAll('button').map(button => button.text())).toEqual(['刷新状态', '发起新报修'])

    await page.findAll('button').find(button => button.text() === '刷新状态')!.trigger('click')
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('器械当前状态：维修中。这件器械已有未完成的报修，但不能确认是这一次提交')
    // 器械转为维修中后不再提供「发起新报修」，面板仍在、不发第二次 POST。
    expect(page.findAll('button').map(button => button.text())).toEqual(['刷新状态'])
    expect(reportFault).toHaveBeenCalledTimes(1)
  })

  it('核对请求失败：说明暂时无法查询，停面板；「刷新状态」重试查到状态后给出结论', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockRejectedValueOnce(new TypeError('adapter crashed'))
      .mockResolvedValue(IN_REPAIR)
    const { page } = await mountFault({ getEquipment, reportFault })
    await submit(page, '跑带打滑')
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('报修结果未确认')
    expect(warn.text()).toContain('暂时无法查询，请稍后再试。')
    // 核对失败时没有状态结论，也不提供「发起新报修」。
    expect(page.findAll('button').map(button => button.text())).toEqual(['刷新状态'])

    await page.findAll('button').find(button => button.text() === '刷新状态')!.trigger('click')
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('器械当前状态：维修中。')
    expect(reportFault).toHaveBeenCalledTimes(1)
  })

  it('提交在途时请求被取消（如会话清除时中止旧请求）：回到可提交状态，不转入待核实，也不发核对请求', async () => {
    const reportFault = vi.fn()
      .mockRejectedValueOnce(new axios.CanceledError('canceled'))
      .mockResolvedValue(RECORD)
    const { page, getEquipment } = await mountFault({ reportFault })
    await page.get('#equipment-description').setValue('跑带打滑')
    await page.get('form').trigger('submit')
    await flushPromises()
    // 取消的请求没有带回结果：不算结果未知，不进待核实面板，也不自动核对。
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(page.find('.result-block').exists()).toBe(false)
    expect(getEquipment).toHaveBeenCalledTimes(1)
    // 表单恢复可编辑、描述保留，可以再次提交。
    expect(page.get('#equipment-description').attributes('readonly')).toBeUndefined()
    expect((page.get('#equipment-description').element as HTMLTextAreaElement).value).toBe('跑带打滑')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['提交报修'])
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(reportFault).toHaveBeenCalledTimes(2)
    expect(page.get('.result-block .notice--ok').text()).toContain('报修已登记')
  })

  it('待核实面板点「刷新状态」时请求被取消：面板保留、结论不变，不记成暂时无法查询', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(IN_REPAIR)
      .mockRejectedValueOnce(new axios.CanceledError('canceled'))
    const { page } = await mountFault({ getEquipment, reportFault })
    await submit(page, '跑带打滑')
    expect(page.get('.notice--warn').text()).toContain('器械当前状态：维修中。')
    await page.findAll('button').find(button => button.text() === '刷新状态')!.trigger('click')
    await flushPromises()
    expect(getEquipment).toHaveBeenCalledTimes(3)
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('报修结果未确认')
    // 上一次的核对结论保留，不换成「暂时无法查询」。
    expect(warn.text()).toContain('器械当前状态：维修中。')
    expect(warn.text()).not.toContain('暂时无法查询')
    expect(page.findAll('button').map(button => button.text())).toEqual(['刷新状态'])
  })

  it('上一次核对到可用、再次核对失败：结论回到暂时无法查询，不再提供「发起新报修」', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(TREADMILL)
      .mockRejectedValueOnce(new TypeError('adapter crashed'))
    const { page } = await mountFault({ getEquipment, reportFault })
    await submit(page, '跑带打滑')
    expect(page.findAll('button').map(button => button.text())).toEqual(['刷新状态', '发起新报修'])

    await page.findAll('button').find(button => button.text() === '刷新状态')!.trigger('click')
    await flushPromises()
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('暂时无法查询，请稍后再试。')
    // 结论读当前详情状态：核对失败后没有状态结论，按钮不给。
    expect(page.findAll('button').map(button => button.text())).toEqual(['刷新状态'])
  })

  it('结果未知核对到器械已报废：说明不能再报修，不提供「发起新报修」', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValue(RETIRED)
    const { page } = await mountFault({ getEquipment, reportFault })
    await submit(page, '跑带打滑')
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('报修结果未确认')
    expect(warn.text()).toContain('器械当前状态：已报废。不能再报修，如有需要请联系前台。')
    expect(page.findAll('button').map(button => button.text())).toEqual(['刷新状态'])
    expect(page.get('.fault-target .badge').text()).toBe('已报废')
    expect(reportFault).toHaveBeenCalledTimes(1)
  })

  it('器械可用时「发起新报修」先确认：取消停在面板，确认后表单恢复、描述保留、无待核实面板', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getEquipment = vi.fn().mockResolvedValue(TREADMILL)
    const { page } = await mountFault({ getEquipment, reportFault })
    await submit(page, '跑带打滑')
    expect(page.findAll('button').map(button => button.text())).toEqual(['刷新状态', '发起新报修'])

    await page.findAll('button').find(button => button.text() === '发起新报修')!.trigger('click')
    await flushPromises()
    const dialog = page.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('作为新报修再提交？')
    expect(dialog.get('.dialog__message').text()).toBe('上一次提交的结果未确认。继续后描述保留、可以修改，按「提交报修」会登记一条新的报修。')
    expect(dialog.findAll('button').map(button => button.text())).toEqual(['返回核对', '继续填写'])

    // 取消：停在待核实面板，描述仍冻结。
    await dialog.findAll('button').find(button => button.text() === '返回核对')!.trigger('click')
    await flushPromises()
    expect(page.find('dialog').exists()).toBe(false)
    expect(page.get('.notice--warn').text()).toContain('报修结果未确认')
    expect(page.get('#equipment-description').attributes('readonly')).toBeDefined()

    // 再次打开并确认：点「发起新报修」先重取详情，重取成功后才出现确认框；确认后表单恢复可编辑，
    // 描述保留，待核实面板消失，提交按钮恢复。
    await page.findAll('button').find(button => button.text() === '发起新报修')!.trigger('click')
    await flushPromises()
    await page.get('dialog').findAll('button').find(button => button.text() === '继续填写')!.trigger('click')
    await flushPromises()
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(page.find('dialog').exists()).toBe(false)
    expect(page.get('#equipment-description').attributes('readonly')).toBeUndefined()
    expect((page.get('#equipment-description').element as HTMLTextAreaElement).value).toBe('跑带打滑')
    expect(page.get('#equipment-description-hint').text()).toBe('1～1000 个字符，写明故障现象，方便维修人员定位。')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['提交报修'])
  })

  it('点「发起新报修」先重取详情：进行中按钮显示「正在刷新…」且不开框，重取成功且仍可用才打开确认框', async () => {
    const reread = deferred<EquipmentView>()
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    // 详情请求依次是：挂载回填、结果未知后的自动核对、点「发起新报修」后的重取。
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(TREADMILL)
      .mockReturnValueOnce(reread.promise)
    const { page } = await mountFault({ getEquipment, reportFault })
    await submit(page, '跑带打滑')
    expect(page.findAll('button').map(button => button.text())).toEqual(['刷新状态', '发起新报修'])

    await page.findAll('button').find(button => button.text() === '发起新报修')!.trigger('click')
    await flushPromises()
    // 重取进行中：该按钮显示「正在刷新…」并禁用，「刷新状态」也禁用，确认框还没有打开，面板保留。
    expect(page.findAll('button').find(button => button.text() === '正在刷新…')!.attributes('disabled')).toBeDefined()
    expect(page.findAll('button').find(button => button.text() === '刷新状态')!.attributes('disabled')).toBeDefined()
    expect(page.find('dialog').exists()).toBe(false)
    expect(page.get('.notice--warn').text()).toContain('报修结果未确认')

    // 重取成功且器械仍是可用：确认框这时才打开。
    reread.resolve(TREADMILL)
    await flushPromises()
    expect(getEquipment).toHaveBeenCalledTimes(3)
    expect(page.get('dialog').get('.dialog__title').text()).toBe('作为新报修再提交？')
    await page.get('dialog').findAll('button').find(button => button.text() === '继续填写')!.trigger('click')
    await flushPromises()
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(page.get('#equipment-description').attributes('readonly')).toBeUndefined()
  })

  it('点「发起新报修」重取失败：不开确认框，未确认结果面板保留，上方显示刷新失败的原因', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(TREADMILL)
      .mockRejectedValueOnce(new TypeError('adapter crashed'))
    const { page } = await mountFault({ getEquipment, reportFault })
    await submit(page, '跑带打滑')
    await page.findAll('button').find(button => button.text() === '发起新报修')!.trigger('click')
    await flushPromises()
    expect(getEquipment).toHaveBeenCalledTimes(3)
    expect(page.find('dialog').exists()).toBe(false)
    expect(page.get('.notice--warn').text()).toContain('报修结果未确认')
    expect(page.get('#equipment-description').attributes('readonly')).toBeDefined()
    const alert = page.get('[role="alert"]')
    expect(alert.text()).toContain('器械资料刷新失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    // 重取结束后「正在刷新…」撤掉：缓存里器械仍是可用，「发起新报修」恢复可点。
    expect(page.findAll('button').filter(button => button.text() === '正在刷新…')).toHaveLength(0)
    expect(page.findAll('button').find(button => button.text() === '发起新报修')!.attributes('disabled')).toBeUndefined()
  })

  it('点「发起新报修」重取到维修中：不开确认框，面板结论换成当前状态，「发起新报修」不再提供', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(IN_REPAIR)
    const { page } = await mountFault({ getEquipment, reportFault })
    await submit(page, '跑带打滑')
    expect(page.findAll('button').map(button => button.text())).toEqual(['刷新状态', '发起新报修'])

    // 重取到器械已转维修中：确认框不打开，面板结论跟着换成当前状态，「发起新报修」消失，描述仍只读。
    await page.findAll('button').find(button => button.text() === '发起新报修')!.trigger('click')
    await flushPromises()
    expect(getEquipment).toHaveBeenCalledTimes(3)
    expect(page.find('dialog').exists()).toBe(false)
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('报修结果未确认')
    expect(warn.text()).toContain('器械当前状态：维修中。')
    expect(page.get('.fault-target .badge').text()).toBe('维修中')
    expect(page.get('#equipment-description').attributes('readonly')).toBeDefined()
    expect(page.get('#equipment-description-hint').text()).toBe('核实期间这项不能修改。')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['查看器械详情'])
    expect(page.findAll('button').map(button => button.text())).toEqual(['刷新状态'])
  })

  it('点「发起新报修」重取到器械已报废：不开确认框，待核实面板保留', async () => {
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(RETIRED)
    const { page } = await mountFault({ getEquipment, reportFault })
    await submit(page, '跑带打滑')
    await page.findAll('button').find(button => button.text() === '发起新报修')!.trigger('click')
    await flushPromises()
    expect(page.find('dialog').exists()).toBe(false)
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('器械当前状态：已报废。不能再报修，如有需要请联系前台。')
    expect(page.get('#equipment-description').attributes('readonly')).toBeDefined()
    expect(page.findAll('button').map(button => button.text())).toEqual(['刷新状态'])
  })

  it('上一次核对失败后再点「刷新状态」：进行中只显示核对中的说明，不显示上一次的「暂时无法查询」', async () => {
    const second = deferred<EquipmentView>()
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    // 详情请求依次是：挂载回填、失败的自动核对、再次核对（手动返回）。
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockRejectedValueOnce(new TypeError('adapter crashed'))
      .mockReturnValueOnce(second.promise)
    const { page } = await mountFault({ getEquipment, reportFault })
    await submit(page, '跑带打滑')
    expect(page.get('.notice--warn').text()).toContain('暂时无法查询，请稍后再试。')

    await page.findAll('button').find(button => button.text() === '刷新状态')!.trigger('click')
    await flushPromises()
    const warn = page.get('.notice--warn')
    expect(page.findAll('button').map(button => button.text())).toEqual(['正在核对…'])
    expect(warn.text()).toContain('正在查询器械当前状态…')
    expect(warn.text()).not.toContain('暂时无法查询')

    // 请求结束后显示新的结论。
    second.resolve(IN_REPAIR)
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('器械当前状态：维修中。')
    expect(page.get('.notice--warn').text()).not.toContain('正在查询器械当前状态…')
  })

  it('核对期间详情缓存被并发改写：不写入核对取回的旧视图，等详情查询重新读取完成后按读到的状态下结论', async () => {
    const verification = deferred<EquipmentView>()
    const reread = deferred<EquipmentView>()
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    // 详情请求依次是：挂载回填、核对（返回可用的旧视图）、重新读取（维修中，手动返回）。
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockReturnValueOnce(verification.promise)
      .mockReturnValueOnce(reread.promise)
    const { page, queryClient } = await mountFault({ getEquipment, reportFault })
    const setQueryData = vi.spyOn(queryClient, 'setQueryData')
    await page.get('#equipment-description').setValue('跑带打滑')
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(getEquipment).toHaveBeenCalledTimes(2)
    // 核对在途：同一键的后台重取先把维修中写进了详情缓存。
    queryClient.setQueryData(['equipment', '7', 'detail', '9007199254740993'], IN_REPAIR)
    await flushPromises()
    setQueryData.mockClear()
    // 核对带着旧的可用状态返回：不写入，等详情查询重新读取；读取期间面板保持核对中、按钮禁用。
    verification.resolve(TREADMILL)
    await flushPromises()
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('正在查询器械当前状态…')
    expect(warn.text()).not.toContain('器械当前状态：')
    expect(setQueryData).not.toHaveBeenCalled()
    expect(page.findAll('button').map(button => button.text())).toEqual(['正在核对…'])
    expect(page.findAll('button').find(button => button.text() === '正在核对…')!.attributes('disabled')).toBeDefined()

    // 重新读取返回维修中：按读到的状态下结论。
    reread.resolve(IN_REPAIR)
    await flushPromises()
    expect(getEquipment).toHaveBeenCalledTimes(3)
    expect(queryClient.getQueryData(['equipment', '7', 'detail', '9007199254740993'])).toEqual(IN_REPAIR)
    expect(page.get('.fault-target .badge').text()).toBe('维修中')
    expect(page.get('.notice--warn').text()).toContain('器械当前状态：维修中。')
    expect(page.findAll('button').map(button => button.text())).toEqual(['刷新状态'])
  })

  it('详情读取在途时核对取回维修中：写入核实视图前取消在途的详情读取，迟到的旧值不会把面板结论盖回可用', async () => {
    const staleRead = deferred<EquipmentView>()
    const verification = deferred<EquipmentView>()
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    // 详情请求依次是：挂载回填、后台读取（取的是器械还可用时的旧资料，迟迟不返回）、核对。
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockReturnValueOnce(staleRead.promise)
      .mockReturnValueOnce(verification.promise)
    const { page, queryClient } = await mountFault({ getEquipment, reportFault })
    const detailKey = ['equipment', '7', 'detail', '9007199254740993'] as const
    const setQueryData = vi.spyOn(queryClient, 'setQueryData')
    // 窗口重新聚焦触发的后台读取在途，取的是器械还可用时的旧资料。
    void queryClient.refetchQueries({ queryKey: detailKey, exact: true })
    await flushPromises()
    expect(getEquipment).toHaveBeenCalledTimes(2)
    await submit(page, '跑带打滑')
    expect(getEquipment).toHaveBeenCalledTimes(3)

    // 核对取回维修中：写入核实视图之前取消那次在途读取。
    verification.resolve(IN_REPAIR)
    await flushPromises()
    expect((getEquipment.mock.calls[1]![1] as AbortSignal).aborted).toBe(true)
    expect(queryClient.getQueryState(detailKey)?.fetchStatus).toBe('idle')
    expect(setQueryData).toHaveBeenCalledWith(detailKey, IN_REPAIR)
    expect(queryClient.getQueryData(detailKey)).toEqual(IN_REPAIR)
    // 面板结论是未确认与当前状态「维修中」，不再提供「发起新报修」。
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('报修结果未确认')
    expect(warn.text()).toContain('器械当前状态：维修中。')
    expect(page.get('.fault-target .badge').text()).toBe('维修中')
    expect(page.findAll('button').map(button => button.text())).toEqual(['刷新状态'])

    // 在途读取这时才带着可用的旧视图返回：缓存仍是核实写入后的那一份数据，面板结论不回到可用。
    const cachedAfterVerify = queryClient.getQueryData(detailKey)
    staleRead.resolve(TREADMILL)
    await flushPromises()
    expect(queryClient.getQueryData(detailKey)).toBe(cachedAfterVerify)
    expect(queryClient.getQueryData(detailKey)).toEqual(IN_REPAIR)
    expect(page.get('.notice--warn').text()).toContain('器械当前状态：维修中。')
    expect(page.findAll('button').map(button => button.text())).toEqual(['刷新状态'])
    expect(getEquipment).toHaveBeenCalledTimes(3)
  })

  it('等待取消在途读取期间换了器械：核实视图不写缓存、不写页面状态，只让器械查询失效', async () => {
    const verification = deferred<EquipmentView>()
    const dumbbell: EquipmentView = { id: '6', assetCode: 'DB-02', name: '哑铃架 02', location: '二楼力量区', status: 'available', createdAt: CREATED, updatedAt: CREATED }
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    // 详情请求依次是：挂载回填、核对、换器械后新器械的详情。
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockReturnValueOnce(verification.promise)
      .mockResolvedValue(dumbbell)
    const { page, router, queryClient } = await mountFault({ getEquipment, reportFault })
    const detailKey = ['equipment', '7', 'detail', '9007199254740993'] as const
    const setQueryData = vi.spyOn(queryClient, 'setQueryData')
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await submit(page, '跑带打滑')
    expect(getEquipment).toHaveBeenCalledTimes(2)
    // 核对带着维修中的视图返回后，页面等待取消在途读取；这期间换到另一件器械（route.params 变化触发
    // 整体重置，不弹离开确认）。
    const cancelQueries = queryClient.cancelQueries.bind(queryClient)
    vi.spyOn(queryClient, 'cancelQueries').mockImplementationOnce(async (filters, options) => {
      await router.push('/equipment/6/fault-report')
      await flushPromises()
      return cancelQueries(filters, options)
    })
    verification.resolve(IN_REPAIR)
    // 等两次：先让核对结果走到等待取消，再等换器械之后取消结束。
    await flushPromises()
    await flushPromises()
    // 原器械的缓存没有被写入；新器械照常回填，没有待核实面板与结果态。
    expect(setQueryData).not.toHaveBeenCalled()
    expect(queryClient.getQueryData(detailKey)).toBe(TREADMILL)
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(page.find('.result-block').exists()).toBe(false)
    expect(page.get('.fault-target__name').text()).toBe('哑铃架 02')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '7'] })
  })

  it('等待取消期间缓存又被别的查询写过：不写入核实视图，等详情查询重新读取完成后按读到的状态下结论', async () => {
    const verification = deferred<EquipmentView>()
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    // 详情请求依次是：挂载回填、核对（取回维修中）、重新读取（已报废）。
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockReturnValueOnce(verification.promise)
      .mockResolvedValue(RETIRED)
    const { page, queryClient } = await mountFault({ getEquipment, reportFault })
    const detailKey = ['equipment', '7', 'detail', '9007199254740993'] as const
    const setQueryData = vi.spyOn(queryClient, 'setQueryData')
    await submit(page, '跑带打滑')
    expect(getEquipment).toHaveBeenCalledTimes(2)
    // 等待取消在途读取期间，后台刷新把已报废写进了详情缓存。
    const cancelQueries = queryClient.cancelQueries.bind(queryClient)
    vi.spyOn(queryClient, 'cancelQueries').mockImplementationOnce(async (filters, options) => {
      queryClient.setQueryData(detailKey, RETIRED)
      return cancelQueries(filters, options)
    })
    verification.resolve(IN_REPAIR)
    await flushPromises()
    // 核对取回的视图没有写入：等详情查询重新读取完成后按读到的状态下结论。
    expect(setQueryData).not.toHaveBeenCalledWith(detailKey, IN_REPAIR)
    expect(getEquipment).toHaveBeenCalledTimes(3)
    expect(queryClient.getQueryData(detailKey)).toEqual(RETIRED)
    expect(page.get('.fault-target .badge').text()).toBe('已报废')
    expect(page.get('.notice--warn').text()).toContain('器械当前状态：已报废。')
  })

  it('核对期间详情缓存被并发改写且重新读取失败：不给状态结论、不提供「发起新报修」；「刷新状态」重试成功后给出结论', async () => {
    const verification = deferred<EquipmentView>()
    const reportFault = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    // 详情请求依次是：挂载回填（可用）、核对（取回维修中）、重新读取（网络失败）、「刷新状态」后的再次核对（维修中）。
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockReturnValueOnce(verification.promise)
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValue(IN_REPAIR)
    const { page, queryClient } = await mountFault({ getEquipment, reportFault })
    const detailKey = ['equipment', '7', 'detail', '9007199254740993'] as const
    await submit(page, '跑带打滑')
    expect(getEquipment).toHaveBeenCalledTimes(2)
    // 核对在途：取数早于提交的后台读取把「可用」写进了详情缓存（内容不同的新对象，引用随之变化）。
    queryClient.setQueryData(detailKey, { ...TREADMILL, updatedAt: '2026-12-02T00:00:00Z' })
    await flushPromises()
    // 核对取回维修中：缓存被并发写过，不写入，等详情查询重新读取；重新读取以网络错误结束。
    verification.resolve(IN_REPAIR)
    await flushPromises()
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('报修结果未确认')
    expect(warn.text()).toContain('暂时无法查询，请稍后再试。')
    expect(warn.text()).not.toContain('器械当前状态')
    // 没有状态结论就不提供「发起新报修」；顶部错误态的「重试」属于「器械资料刷新失败」提示。
    expect(page.findAll('button').map(button => button.text())).toEqual(['重试', '刷新状态'])
    expect(page.get('[role="alert"]').text()).toContain('器械资料刷新失败')

    await page.findAll('button').find(button => button.text() === '刷新状态')!.trigger('click')
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('器械当前状态：维修中。')
    expect(page.get('.fault-target .badge').text()).toBe('维修中')
    expect(reportFault).toHaveBeenCalledTimes(1)
  })

  it('首次 409 InvalidState（状态不允许报修）：显示后端原句并锁定提交，不出现「已登记」', async () => {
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
  })

  it('提交在途时切到另一件器械：迟到的成功不写新页面，只让器械查询缓存失效', async () => {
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
    const pending = await mountFault({
      reportFault: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify')),
      getEquipment: vi.fn().mockResolvedValue(TREADMILL),
    })
    await submit(pending.page, '跑带打滑')
    expect(pending.page.get('.notice--warn').text()).toContain('报修结果未确认')
    await pending.router.push('/equipment')
    expect(pending.router.currentRoute.value.path).toBe('/equipment')
  })
})
