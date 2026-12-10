import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type DOMWrapper, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import axios from 'axios'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import EquipmentDetailPage from '../../src/features/equipment/pages/EquipmentDetailPage.vue'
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
const UPDATED = '2026-12-01T08:00:00Z'
const REPORTED = '2026-12-02T02:30:00Z'
const RESOLVED = '2026-12-03T09:00:00Z'
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const RECEPTIONIST: Actor = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }

const TREADMILL: EquipmentView = { id: '9007199254740993', assetCode: 'TM-01', name: '跑步机 01', location: '一楼有氧区', status: 'available', createdAt: CREATED, updatedAt: UPDATED }
const IN_REPAIR: EquipmentView = { ...TREADMILL, id: '6', assetCode: 'DB-02', name: '可调哑铃架', location: '二楼力量区', status: 'maintenance' }
/** 维修中的跑步机（编号不变）：完成维修用例的目标器械。 */
const REPAIRING: EquipmentView = { ...TREADMILL, status: 'maintenance' }
const RETIRED: EquipmentView = { ...TREADMILL, status: 'retired', updatedAt: UPDATED }
const OPEN_RECORD: MaintenanceView = { id: '35', equipmentId: '9007199254740993', description: '跑带打滑，速度调不上去。', reportedAt: REPORTED, resolvedAt: null, operatorId: '7', resolvedBy: null }
const DONE_RECORD: MaintenanceView = { id: '34', equipmentId: '9007199254740993', description: '显示屏不亮。', reportedAt: REPORTED, resolvedAt: RESOLVED, operatorId: '3', resolvedBy: '4' }
/** 完成后的 35 号记录：服务端 POST …/finish 的返回视图。 */
const FINISHED_RECORD: MaintenanceView = { ...OPEN_RECORD, resolvedAt: RESOLVED, resolvedBy: '4' }

function maintenance(items: MaintenanceView[], total = items.length, page = 1, pageSize = 20) {
  return { items, total, page, pageSize }
}

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  getEquipment: ReturnType<typeof vi.fn>
  listMaintenance: ReturnType<typeof vi.fn>
  retireEquipment: ReturnType<typeof vi.fn>
  finishMaintenance: ReturnType<typeof vi.fn>
}

interface ApiMocks {
  getEquipment?: ReturnType<typeof vi.fn>
  listMaintenance?: ReturnType<typeof vi.fn>
  retireEquipment?: ReturnType<typeof vi.fn>
  finishMaintenance?: ReturnType<typeof vi.fn>
}

async function mountDetail(url: string, actor: Actor, mocks: ApiMocks = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/equipment/:equipmentId', component: EquipmentDetailPage },
      { path: '/equipment/:equipmentId/fault-report', component: { template: '<div>报修 {{ $route.params.equipmentId }}</div>' } },
      { path: '/equipment/:equipmentId/edit', component: { template: '<div>编辑 {{ $route.params.equipmentId }}</div>' } },
      { path: '/equipment', component: { template: '<div>器械列表</div>' } },
      { path: '/admin/equipment', component: { template: '<div>器械管理</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const getEquipment = mocks.getEquipment ?? vi.fn().mockResolvedValue(TREADMILL)
  const listMaintenance = mocks.listMaintenance ?? vi.fn().mockResolvedValue(maintenance([OPEN_RECORD, DONE_RECORD]))
  const retireEquipment = mocks.retireEquipment ?? vi.fn()
  const finishMaintenance = mocks.finishMaintenance ?? vi.fn()
  const wrapper = mount(EquipmentDetailPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [equipmentApiKey as symbol]: {
          getEquipment, listMaintenance, retireEquipment, finishMaintenance, reportFault: vi.fn(),
        } as unknown as EquipmentApi,
        // 详情页从应用上下文取账号放进查询键、取角色决定显示哪些入口。
        [appContextKey as symbol]: { auth: reactive({ actor }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, getEquipment, listMaintenance, retireEquipment, finishMaintenance }
}

/** 收集一个容器里所有按钮的「文本 → 是否禁用」；get()/findComponent() 返回的包装类型都能传进来。 */
interface ButtonArea {
  findAll: (selector: string) => Array<{ text: () => string; attributes: (name: string) => string | undefined }>
}

function buttons(container: ButtonArea): Record<string, string> {
  const found: Record<string, string> = {}
  for (const button of container.findAll('button')) found[button.text()] = (button.attributes('disabled') !== undefined ? 'disabled' : 'enabled')
  return found
}

describe('器械详情页（模拟响应）', () => {
  it('管理员首次加载渲染资产卡、键值与维修记录；「修改资料」是本页唯一的主按钮', async () => {
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN)
    const card = wrapper.get('.asset-card')
    expect(card.get('.asset-card__num').text()).toBe('9007199254740993')
    expect(card.get('.asset-card__name').text()).toBe('跑步机 01')
    expect(card.get('.asset-card__meta').text()).toBe('资产编号 TM-01位置 一楼有氧区')
    expect(card.get('.badge').text()).toBe('可用')

    expect(wrapper.findAll('dl.kv dt').map(dt => dt.text())).toEqual(['资产编号', '名称', '位置', '状态', '录入时间', '更新时间'])
    expect(wrapper.findAll('dl.kv dd').map(dd => dd.text()))
      .toEqual(['TM-01', '跑步机 01', '一楼有氧区', '可用', formatDateTime(CREATED), formatDateTime(UPDATED)])
    expect(wrapper.text()).toContain('时间按浏览器时区显示。')

    expect(wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['修改资料'])
    expect(wrapper.get('.btn-primary').attributes('href')).toBe('/admin/equipment/9007199254740993/edit')
    expect(wrapper.get('.back').text()).toBe('返回器械管理')
    expect(wrapper.get('.back').attributes('href')).toBe('/admin/equipment')

    const rows = wrapper.findAll('.related-block tbody tr').map(row => row.text())
    expect(rows[0]).toMatch(/^35跑带打滑，速度调不上去。/)
    expect(rows[0]).toContain('未完成')
    expect(rows[0]).toContain(`报修人账号 7`)
    expect(rows[1]).toContain('已完成')
    expect(rows[1]).toContain(formatDateTime(RESOLVED))
    expect(rows[1]).toContain('处理人账号 4')

    // 空值单元格（未完成的完成时间、已完成的操作）带 is-empty 类：窄屏卡片式规则靠它隐藏只含「—」的整行。
    const openCells = wrapper.findAll('.related-block tbody tr')[0]!.findAll('td')
    expect(openCells[4]!.classes()).toContain('is-empty')
    expect(openCells[5]!.classes()).not.toContain('is-empty')
    const doneCells = wrapper.findAll('.related-block tbody tr')[1]!.findAll('td')
    expect(doneCells[4]!.classes()).not.toContain('is-empty')
    expect(doneCells[5]!.classes()).toContain('is-empty')
  })

  it('器械状态决定动作可用性：维修中与已报废的禁用原因写在按钮下方', async () => {
    const repairing = await mountDetail('/equipment/6', ADMIN, { getEquipment: vi.fn().mockResolvedValue(IN_REPAIR) })
    const state = buttons(repairing.wrapper.get('.detail-actions'))
    expect(state['修改资料']).toBeUndefined() // 修改资料是链接不是按钮
    expect(state['报修']).toBe('disabled')
    expect(repairing.wrapper.get('#equipment-report-note').text()).toBe('维修中：这件器械已有未完成的维修，完成后再报修。')
    expect(state['报废']).toBe('disabled')
    expect(repairing.wrapper.get('#equipment-retire-note').text()).toBe('器械有未完成的维修，先完成维修再报废。')

    const retired = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment: vi.fn().mockResolvedValue(RETIRED) })
    const retiredState = buttons(retired.wrapper.get('.detail-actions'))
    expect(retiredState['报修']).toBe('disabled')
    expect(retired.wrapper.get('#equipment-report-note').text()).toBe('已报废的器械不能报修。')
    expect(retiredState['报废']).toBe('disabled')
    expect(retired.wrapper.get('#equipment-retire-note').text()).toBe('这件器械已经报废。')
  })

  it('按状态禁用时按钮用 aria-describedby 指向自己的说明；正常状态没有说明节点', async () => {
    const repairing = await mountDetail('/equipment/6', ADMIN, { getEquipment: vi.fn().mockResolvedValue(IN_REPAIR) })
    const notes = repairing.wrapper.findAll('.detail-actions .action-note')
    expect(notes.map(note => note.attributes('id'))).toEqual(['equipment-report-note', 'equipment-retire-note'])
    expect(repairing.wrapper.get('.detail-actions button[aria-describedby="equipment-report-note"]').text()).toBe('报修')
    expect(repairing.wrapper.get('.detail-actions button[aria-describedby="equipment-retire-note"]').text()).toBe('报废')

    const healthy = await mountDetail('/equipment/9007199254740993', RECEPTIONIST)
    expect(healthy.wrapper.find('.detail-actions .action-note').exists()).toBe(false)
    expect(healthy.wrapper.get('.detail-actions button').attributes('aria-describedby')).toBeUndefined()
  })

  it('非管理员：只有「报修」一个动作且是主按钮，不请求维修记录，也不渲染维修记录节；报修进入报修路径', async () => {
    const { wrapper, router, listMaintenance } = await mountDetail('/equipment/9007199254740993', RECEPTIONIST)
    expect(listMaintenance).not.toHaveBeenCalled()
    expect(wrapper.find('.related-block').exists()).toBe(false)
    expect(wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['报修'])
    expect(wrapper.get('.back').text()).toBe('返回器械列表')
    expect(wrapper.get('.back').attributes('href')).toBe('/equipment')

    await wrapper.get('.btn-primary').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/equipment/9007199254740993/fault-report')
  })

  it('维修中的器械点报修不动：按钮禁用时不进报修路径', async () => {
    const { wrapper, router } = await mountDetail('/equipment/6', RECEPTIONIST, { getEquipment: vi.fn().mockResolvedValue(IN_REPAIR) })
    await wrapper.get('.detail-actions button').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/equipment/6')
  })

  it('404 显示「没有找到这件器械」，不带重试，前台和管理员各回自己的器械列表', async () => {
    const notFound = () => vi.fn().mockRejectedValue(failure(404, '器械不存在', 'NotFoundError'))
    const front = await mountDetail('/equipment/999', RECEPTIONIST, { getEquipment: notFound() })
    const alert = front.wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('没有找到这件器械')
    expect(alert.text()).toContain('这件器械的档案不存在，请从器械列表重新进入。')
    expect(alert.find('button').exists()).toBe(false)
    expect(alert.get('a').text()).toBe('返回器械列表')
    expect(front.wrapper.find('.back').exists()).toBe(false)

    const admin = await mountDetail('/equipment/999', ADMIN, { getEquipment: notFound() })
    expect(admin.wrapper.get('[role="alert"] a').attributes('href')).toBe('/admin/equipment')
    expect(admin.wrapper.get('[role="alert"] a').text()).toBe('返回器械管理')
  })

  it('地址栏编号不是规范十进制数字时不发请求，也不请求维修记录', async () => {
    for (const id of ['abc', '012', '1.5', '9223372036854775808']) {
      const { wrapper, getEquipment, listMaintenance } = await mountDetail(`/equipment/${id}`, ADMIN)
      expect(getEquipment, id).not.toHaveBeenCalled()
      expect(listMaintenance, id).not.toHaveBeenCalled()
      const alert = wrapper.get('[role="alert"]')
      expect(alert.text()).toContain('没有找到这件器械')
      expect(alert.text()).toContain('器械编号应是不以 0 开头的正整数')
    }
  })

  it('详情首次加载失败按恢复动作给出原因，重试重新请求直到成功', async () => {
    const getEquipment = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(TREADMILL)
    const { wrapper } = await mountDetail('/equipment/9007199254740993', RECEPTIONIST, { getEquipment })
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('器械详情加载失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    expect(alert.get('button').text()).toBe('重试')

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.get('.asset-card__name').text()).toBe('跑步机 01')
    expect(getEquipment).toHaveBeenCalledTimes(2)
  })

  it('首次加载成功后后台刷新失败：保留资产卡与维修记录，上方显示刷新失败与重试，重试成功后撤掉', async () => {
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(TREADMILL)
    const { wrapper, queryClient } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment })
    expect(wrapper.get('.asset-card__name').text()).toBe('跑步机 01')

    await queryClient.refetchQueries({ queryKey: ['equipment', '4', 'detail'] })
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('器械详情刷新失败')
    expect(wrapper.get('.asset-card__name').text()).toBe('跑步机 01')
    expect(wrapper.findAll('.related-block tbody tr')).toHaveLength(2)

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(getEquipment).toHaveBeenCalledTimes(3)
  })

  it('维修记录的空态、加载失败与分页', async () => {
    const empty = await mountDetail('/equipment/9007199254740993', ADMIN, { listMaintenance: vi.fn().mockResolvedValue(maintenance([], 0)) })
    expect(empty.wrapper.text()).toContain('还没有维修记录')
    expect(empty.wrapper.text()).toContain('这件器械还没有报修记录，报修后会显示在这里。')
    expect(empty.wrapper.find('.related-block tbody').exists()).toBe(false)

    const broken = await mountDetail('/equipment/9007199254740993', ADMIN, {
      listMaintenance: vi.fn()
        .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
        .mockResolvedValueOnce(maintenance([OPEN_RECORD])),
    })
    const alert = broken.wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('维修记录加载失败')
    expect(broken.wrapper.find('.related-block tbody').exists()).toBe(false)
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(broken.wrapper.findAll('.related-block tbody tr')).toHaveLength(1)

    const paged = await mountDetail('/equipment/9007199254740993', ADMIN, {
      listMaintenance: vi.fn()
        .mockResolvedValueOnce(maintenance([OPEN_RECORD], 25))
        .mockResolvedValueOnce(maintenance([DONE_RECORD], 25, 2)),
    })
    expect(paged.listMaintenance).toHaveBeenLastCalledWith('9007199254740993', { page: 1, pageSize: 20 }, expect.any(AbortSignal))
    await paged.wrapper.findAll('.pages button').find(button => button.text() === '下一页')!.trigger('click')
    await flushPromises()
    expect(paged.listMaintenance).toHaveBeenLastCalledWith('9007199254740993', { page: 2, pageSize: 20 }, expect.any(AbortSignal))
    expect(paged.wrapper.findAll('.related-block tbody tr')).toHaveLength(1)
  })

  it('换到另一件器械、新器械的维修请求未返回时不沿用上一件的维修行，返回后显示新器械的记录', async () => {
    const otherRecord: MaintenanceView = { id: '40', equipmentId: '6', description: '把手松动。', reportedAt: REPORTED, resolvedAt: null, operatorId: '3', resolvedBy: null }
    let resolveLater!: (value: ReturnType<typeof maintenance>) => void
    const slow = new Promise<ReturnType<typeof maintenance>>(done => { resolveLater = done })
    const listMaintenance = vi.fn()
      .mockResolvedValueOnce(maintenance([OPEN_RECORD, DONE_RECORD]))
      .mockReturnValueOnce(slow)
    const getEquipment = vi.fn().mockResolvedValueOnce(REPAIRING).mockResolvedValue(IN_REPAIR)
    const { wrapper, router } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, listMaintenance })
    expect(wrapper.findAll('.related-block tbody tr')).toHaveLength(2)
    expect(wrapper.findAll('button').some(button => button.text() === '完成维修')).toBe(true)

    await router.push('/equipment/6')
    await flushPromises()
    // 新器械的维修请求未返回：不渲染上一件的维修行，也没有可点的「完成维修」。
    expect(wrapper.findAll('.related-block tbody tr')).toHaveLength(0)
    expect(wrapper.text()).toContain('正在加载维修记录')
    expect(wrapper.findAll('button').some(button => button.text() === '完成维修')).toBe(false)

    resolveLater(maintenance([otherRecord]))
    await flushPromises()
    expect(wrapper.findAll('.related-block tbody tr')).toHaveLength(1)
    expect(wrapper.get('.related-block tbody tr').text()).toContain('把手松动')
  })

  it('上一件器械的第二页还在加载时切到另一件器械：新器械的详情先到也不显示上一件的占位行，新器械的记录返回后才显示', async () => {
    const otherRecord: MaintenanceView = { id: '40', equipmentId: '6', description: '把手松动。', reportedAt: REPORTED, resolvedAt: null, operatorId: '3', resolvedBy: null }
    let resolveSecondPage!: (value: ReturnType<typeof maintenance>) => void
    const secondPage = new Promise<ReturnType<typeof maintenance>>(done => { resolveSecondPage = done })
    let resolveOtherList!: (value: ReturnType<typeof maintenance>) => void
    const otherList = new Promise<ReturnType<typeof maintenance>>(done => { resolveOtherList = done })
    const listMaintenance = vi.fn()
      .mockResolvedValueOnce(maintenance([OPEN_RECORD], 25)) // 甲的第 1 页
      .mockReturnValueOnce(secondPage)                        // 甲的第 2 页，翻页期间受控不返回
      .mockReturnValueOnce(otherList)                         // 乙的查询（换器械时先发第 2 页、再回到第 1 页，两次共用这个受控 Promise）
      .mockReturnValueOnce(otherList)
    const getEquipment = vi.fn().mockResolvedValueOnce(REPAIRING).mockResolvedValue(IN_REPAIR)
    const { wrapper, router } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, listMaintenance })

    await wrapper.findAll('.pages button').find(button => button.text() === '下一页')!.trigger('click')
    await flushPromises()
    // 第 2 页还在加载：同一件器械内沿用第 1 页的占位行，行上有「完成维修」。
    expect(wrapper.findAll('.related-block tbody tr')).toHaveLength(1)
    expect(wrapper.get('.related-block tbody tr').text()).toContain('跑带打滑')
    expect(wrapper.findAll('button').some(button => button.text() === '完成维修')).toBe(true)

    await router.push('/equipment/6')
    await flushPromises()
    // 新器械的详情先返回、维修记录未返回：不显示上一件翻页期间的占位行，也没有可点的「完成维修」。
    expect(wrapper.findAll('.related-block tbody tr')).toHaveLength(0)
    expect(wrapper.text()).toContain('正在加载维修记录')
    expect(wrapper.findAll('button').some(button => button.text() === '完成维修')).toBe(false)

    // 上一件的第 2 页这时才返回：它属于旧器械，不能替换成乙的表格内容。
    resolveSecondPage(maintenance([DONE_RECORD], 25, 2))
    await flushPromises()
    expect(wrapper.findAll('.related-block tbody tr')).toHaveLength(0)
    expect(wrapper.findAll('button').some(button => button.text() === '完成维修')).toBe(false)

    resolveOtherList(maintenance([otherRecord]))
    await flushPromises()
    expect(wrapper.findAll('.related-block tbody tr')).toHaveLength(1)
    expect(wrapper.get('.related-block tbody tr').text()).toContain('把手松动')
  })

  it('同一件器械翻页期间仍显示上一页的数据，新页返回后替换', async () => {
    let resolveLater!: (value: ReturnType<typeof maintenance>) => void
    const slow = new Promise<ReturnType<typeof maintenance>>(done => { resolveLater = done })
    const listMaintenance = vi.fn()
      .mockResolvedValueOnce(maintenance([OPEN_RECORD], 25))
      .mockReturnValueOnce(slow)
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN, { listMaintenance })

    await wrapper.findAll('.pages button').find(button => button.text() === '下一页')!.trigger('click')
    await flushPromises()
    // 第 2 页请求未返回：同一件器械内占位数据照旧沿用，仍显示第 1 页的记录。
    expect(wrapper.findAll('.related-block tbody tr')).toHaveLength(1)
    expect(wrapper.get('.related-block tbody tr').text()).toContain('跑带打滑')

    resolveLater(maintenance([DONE_RECORD], 25, 2))
    await flushPromises()
    expect(wrapper.findAll('.related-block tbody tr')).toHaveLength(1)
    expect(wrapper.get('.related-block tbody tr').text()).toContain('显示屏不亮')
  })

  it('报废先弹确认对话框，确认后提交并显示结果提示，详情与列表缓存失效', async () => {
    const getEquipment = vi.fn().mockResolvedValueOnce(TREADMILL).mockResolvedValue(RETIRED)
    const retireEquipment = vi.fn().mockResolvedValue(RETIRED)
    const { wrapper, queryClient, retireEquipment: called } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, retireEquipment })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')

    await wrapper.findAll('.detail-actions button').find(button => button.text() === '报废')!.trigger('click')
    const dialog = wrapper.get('dialog')
    expect(dialog.attributes('open')).toBeDefined()
    expect(dialog.get('.dialog__title').text()).toBe('报废这件器械？')
    expect(dialog.get('.dialog__message').text()).toBe('将报废「跑步机 01」（资产编号 TM-01）。报废后不能再报修、完成维修或恢复为可用，维修记录仍然保留。')
    await dialog.findAll('button').find(button => button.text() === '确认报废')!.trigger('click')
    await flushPromises()

    expect(called).toHaveBeenCalledWith('9007199254740993')
    expect(wrapper.find('dialog').exists()).toBe(false)
    expect(wrapper.get('.notice--info').text()).toContain('器械已报废')
    expect(wrapper.get('.notice--info').text()).toContain('「跑步机 01」已报废。维修记录仍然可以查看。')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '4'] })
    // 缓存里写入的 retired 视图让页面直接显示报废状态。
    expect(wrapper.get('.detail-block .badge').text()).toBe('已报废')

    await wrapper.findAll('button').find(button => button.text() === '知道了')!.trigger('click')
    await flushPromises()
    expect(wrapper.find('.notice').exists()).toBe(false)
  })

  it('报废结果未知：自动核对未生效停在待核实面板，动作禁用；「刷新核对」查到已生效后按报废完成展示', async () => {
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValue(RETIRED)
    const retireEquipment = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, retireEquipment })

    await wrapper.findAll('.detail-actions button').find(button => button.text() === '报废')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认报废')!.trigger('click')
    await flushPromises()

    // 结果未知后自动核对一次：详情仍是可用，停面板并说明。
    expect(retireEquipment).toHaveBeenCalledTimes(1)
    expect(getEquipment).toHaveBeenCalledTimes(2)
    const warn = wrapper.get('.notice--warn')
    expect(warn.text()).toContain('结果待核实')
    expect(warn.text()).toContain('刚刚核对过，这次操作还没有生效。')
    const state = buttons(wrapper.get('.detail-actions'))
    expect(state['报修']).toBe('disabled')
    expect(state['报废']).toBe('disabled')
    // 待核实期间三枚禁用按钮（修改资料、报修、报废）都指向动作栏底部那句非空说明，不再渲染各自按状态的空说明节点。
    expect(state['修改资料']).toBe('disabled')
    const locked = wrapper.get('.detail-actions')
    expect(locked.get('#equipment-actions-note').text()).toBe('上次操作结果待核实，核实完成前不能修改资料、报修或报废，请先刷新核对。')
    expect(locked.findAll('button[aria-describedby="equipment-actions-note"]').map(button => button.text())).toEqual(['修改资料', '报修', '报废'])
    expect(locked.findAll('.detail-actions .action-note, .action-note')).toHaveLength(1)
    // 待核实期间主按钮是提示条里的「刷新核对」。
    expect(wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['刷新核对'])

    await wrapper.findAll('button').find(button => button.text() === '刷新核对')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--info').text()).toContain('器械已报废')
    expect(wrapper.get('.detail-block .badge').text()).toBe('已报废')
    // 核实完成后「修改资料」恢复为进入修改页的链接。
    expect(wrapper.get('.detail-actions a.btn-primary').attributes('href')).toBe('/admin/equipment/9007199254740993/edit')
  })

  it('待核实时「修改资料」是禁用按钮并引用共用说明，点击不跳转；核实完成后恢复为进入修改页的链接', async () => {
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValue(RETIRED)
    const retireEquipment = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
    const { wrapper, router } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, retireEquipment })

    await wrapper.findAll('.detail-actions button').find(button => button.text() === '报废')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认报废')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('结果待核实')

    // 待核实期间没有进修改页的链接；「修改资料」是禁用的次按钮，经说明关联指向动作栏底部的共用说明。
    expect(wrapper.find('.detail-actions a[href$="/edit"]').exists()).toBe(false)
    const edit = wrapper.findAll('.detail-actions button').find(button => button.text() === '修改资料')!
    expect(edit.attributes('disabled')).toBeDefined()
    expect(edit.attributes('type')).toBe('button')
    expect(edit.attributes('aria-describedby')).toBe('equipment-actions-note')
    expect(edit.classes()).toContain('btn-secondary')
    await edit.trigger('click')
    await flushPromises()
    // 跟进去会卸载详情页、丢掉待核实状态：点击不跳转。
    expect(router.currentRoute.value.path).toBe('/equipment/9007199254740993')
    expect(wrapper.text()).not.toContain('编辑 9007199254740993')

    // 核实到已报废后按报废完成展示，「修改资料」恢复为链接。
    await wrapper.findAll('button').find(button => button.text() === '刷新核对')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--info').text()).toContain('器械已报废')
    const link = wrapper.get('.detail-actions a.btn-primary')
    expect(link.text()).toBe('修改资料')
    expect(link.attributes('href')).toBe('/admin/equipment/9007199254740993/edit')
    expect(wrapper.findAll('.detail-actions button').some(button => button.text() === '修改资料')).toBe(false)
  })

  it('待核实面板里「重新提交」完成维修收到 401：不发维修记录查询，面板保留，不显示拒绝提示', async () => {
    const listMaintenance = vi.fn().mockResolvedValue(maintenance([OPEN_RECORD, DONE_RECORD]))
    const finishMaintenance = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
      .mockRejectedValueOnce(failure(401, '登录已失效', 'HttpError', 'login'))
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN, { listMaintenance, finishMaintenance })

    await wrapper.findAll('.related-block tbody button').find(button => button.text() === '完成维修')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '完成维修')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('结果待核实')
    // 挂载时的维修记录查询加结果未知后的自动核对，共两次。
    expect(listMaintenance).toHaveBeenCalledTimes(2)

    // 重新提交遇到登录失效：会话已由全局处理清掉、即将回登录页，不再发起没有令牌的核对，也不显示拒绝原因。
    await wrapper.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(finishMaintenance).toHaveBeenCalledTimes(2)
    expect(listMaintenance).toHaveBeenCalledTimes(2)
    expect(wrapper.get('.notice--warn').text()).toContain('结果待核实')
    expect(wrapper.find('.notice--err').exists()).toBe(false)
  })

  it('提交在途时请求被取消：回到可提交状态，不进待核实，也不发核对请求', async () => {
    const getEquipment = vi.fn().mockResolvedValue(TREADMILL)
    const retireEquipment = vi.fn().mockRejectedValueOnce(new axios.CanceledError())
    const { wrapper, queryClient } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, retireEquipment })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')

    await wrapper.findAll('.detail-actions button').find(button => button.text() === '报废')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认报废')!.trigger('click')
    await flushPromises()

    // 会话清除会中止在途写请求：取消只说明请求没有送到，页面回到可提交状态，不进待核实面板，也不发没有令牌的核对。
    expect(retireEquipment).toHaveBeenCalledTimes(1)
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
    expect(wrapper.find('.notice--err').exists()).toBe(false)
    expect(invalidate).not.toHaveBeenCalled()
    expect(getEquipment).toHaveBeenCalledTimes(1)
    expect(buttons(wrapper.get('.detail-actions'))['报废']).toBe('enabled')
  })

  it('报废提交与待核实面板里重新提交报废收到 401：不失效缓存、不显示拒绝提示，待核实面板保留', async () => {
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValue(TREADMILL)
    const retireEquipment = vi.fn()
      .mockRejectedValueOnce(failure(401, '登录已失效', 'HttpError', 'login'))
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
      .mockRejectedValueOnce(failure(401, '登录已失效', 'HttpError', 'login'))
    const { wrapper, queryClient } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, retireEquipment })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')

    // 确认框里的提交遇到登录失效：不进待核实面板，不失效缓存，不显示拒绝原因，按钮恢复可点。
    await wrapper.findAll('.detail-actions button').find(button => button.text() === '报废')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认报废')!.trigger('click')
    await flushPromises()
    expect(retireEquipment).toHaveBeenCalledTimes(1)
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
    expect(wrapper.find('.notice--err').exists()).toBe(false)
    expect(invalidate).not.toHaveBeenCalled()
    expect(buttons(wrapper.get('.detail-actions'))['报废']).toBe('enabled')

    // 再提交结果未知：停在待核实面板。
    await wrapper.findAll('.detail-actions button').find(button => button.text() === '报废')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认报废')!.trigger('click')
    await flushPromises()
    expect(retireEquipment).toHaveBeenCalledTimes(2)
    expect(wrapper.get('.notice--warn').text()).toContain('结果待核实')
    expect(getEquipment).toHaveBeenCalledTimes(2)

    // 面板里重新提交遇到登录失效：面板保留，不再失效缓存（等于再发一轮没有令牌的重取），不显示拒绝原因。
    await wrapper.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(retireEquipment).toHaveBeenCalledTimes(3)
    expect(wrapper.get('.notice--warn').text()).toContain('结果待核实')
    expect(wrapper.find('.notice--err').exists()).toBe(false)
    expect(invalidate).not.toHaveBeenCalled()
    expect(getEquipment).toHaveBeenCalledTimes(2)
  })

  it('待核实面板里「重新提交」遇 409「器械已报废」：按详情核对为已生效，说明无需重复操作，不声称这次成功', async () => {
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValue(RETIRED)
    const retireEquipment = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
      .mockRejectedValueOnce(failure(409, '器械已报废'))
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, retireEquipment })

    await wrapper.findAll('.detail-actions button').find(button => button.text() === '报废')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认报废')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('结果待核实')

    await wrapper.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(retireEquipment).toHaveBeenCalledTimes(2)
    expect(wrapper.get('.notice--info').text()).toContain('器械已报废')
    expect(wrapper.get('.notice--info').text()).toContain('这件器械已经报废，无需重复操作。')
    expect(wrapper.get('.detail-block .badge').text()).toBe('已报废')
  })

  it('待核实面板里重新提交报废被 409 拒绝（原因是有未完成维修）：保留待核实并记下原因，核对期间动作禁用，被拒处理不另发详情请求', async () => {
    let resolveVerify!: (value: EquipmentView) => void
    let resolveRefetch!: (value: EquipmentView) => void
    const verifyRead = new Promise<EquipmentView>(done => { resolveVerify = done })
    const refetchRead = new Promise<EquipmentView>(done => { resolveRefetch = done })
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL) // 挂载
      .mockResolvedValueOnce(TREADMILL) // 结果未知后的自动核对：仍未生效
      .mockReturnValueOnce(verifyRead)  // 被拒后核对
      .mockReturnValueOnce(refetchRead) // 失效后的缓存重取
    const retireEquipment = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
      .mockRejectedValueOnce(failure(409, '器械有未完成的维修，不能报废'))
    const { wrapper, queryClient } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, retireEquipment })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')

    await wrapper.findAll('.detail-actions button').find(button => button.text() === '报废')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认报废')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('结果待核实')
    expect(getEquipment).toHaveBeenCalledTimes(2)

    await wrapper.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(retireEquipment).toHaveBeenCalledTimes(2)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '4'] })
    // 被拒的处理只让器械查询失效并发起核对：详情请求新增核对与缓存重取各一次，被拒分支自己不另发详情请求。
    expect(getEquipment).toHaveBeenCalledTimes(4)
    // 核对在途：面板里的「刷新核对」与「重新提交」都禁用。
    const panel = buttons(wrapper.get('.notice--warn'))
    expect(panel['正在核对…']).toBe('disabled')
    expect(panel['重新提交']).toBe('disabled')

    resolveVerify(REPAIRING)
    resolveRefetch(REPAIRING)
    await flushPromises()
    // 核对到维修中：面板保留并显示后端原句，没有成功提示。
    const warn = wrapper.get('.notice--warn')
    expect(warn.text()).toContain('重新提交被拒绝：器械有未完成的维修，不能报废')
    expect(warn.text()).toContain('刚刚核对过，这次操作还没有生效。')
    expect(wrapper.find('.notice--ok').exists()).toBe(false)
    expect(wrapper.find('.notice--info').exists()).toBe(false)
  })

  it('重新提交报废被 409 拒绝（原因是有未完成维修）且核对到已报废：说明无需重复操作，不声称这次成功', async () => {
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValue(RETIRED)
    const retireEquipment = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
      .mockRejectedValueOnce(failure(409, '器械有未完成的维修，不能报废'))
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, retireEquipment })

    await wrapper.findAll('.detail-actions button').find(button => button.text() === '报废')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认报废')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('结果待核实')

    // 拒绝的原因与器械实际状态无关：以核对到的详情为准，按已生效展示并说明无需重复操作。
    await wrapper.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(retireEquipment).toHaveBeenCalledTimes(2)
    const info = wrapper.get('.notice--info')
    expect(info.text()).toContain('器械已报废')
    expect(info.text()).toContain('这件器械已经报废，无需重复操作。')
    expect(wrapper.get('.detail-block .badge').text()).toBe('已报废')
  })

  it('重新提交报废被 403 拒绝：待核实面板保留并显示原因，不再被清掉', async () => {
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValue(TREADMILL)
    const retireEquipment = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
      .mockRejectedValueOnce(failure(403, '没有报废权限', 'ForbiddenError'))
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, retireEquipment })

    await wrapper.findAll('.detail-actions button').find(button => button.text() === '报废')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认报废')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('结果待核实')

    // 403 只拒绝这次重发，原来的报废结果仍未知：面板保留、记下后端原句并立即重新核对。
    await wrapper.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(retireEquipment).toHaveBeenCalledTimes(2)
    const warn = wrapper.get('.notice--warn')
    expect(warn.text()).toContain('重新提交被拒绝：没有报废权限')
    expect(warn.text()).toContain('刚刚核对过，这次操作还没有生效。')
    expect(wrapper.find('.notice--err').exists()).toBe(false)
  })

  it('报废在途时「修改资料」是禁用按钮并引用共用说明，说明文字是在途的那一句；请求结束后恢复为链接', async () => {
    let resolveRetire!: (value: EquipmentView) => void
    const pending = new Promise<EquipmentView>(done => { resolveRetire = done })
    const retireEquipment = vi.fn().mockReturnValue(pending)
    const { wrapper, queryClient } = await mountDetail('/equipment/9007199254740993', ADMIN, { retireEquipment })
    vi.spyOn(queryClient, 'invalidateQueries')

    await wrapper.findAll('.detail-actions button').find(button => button.text() === '报废')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认报废')!.trigger('click')
    await flushPromises()
    // 提交在途期间动作入口同样锁住：没有进修改页的链接，「修改资料」是禁用按钮，共用说明写的是在途那一句。
    expect(wrapper.find('.detail-actions a[href$="/edit"]').exists()).toBe(false)
    const edit = wrapper.findAll('.detail-actions button').find(button => button.text() === '修改资料')!
    expect(edit.attributes('disabled')).toBeDefined()
    expect(edit.attributes('aria-describedby')).toBe('equipment-actions-note')
    expect(wrapper.get('#equipment-actions-note').text()).toBe('正在提交或核对，完成前不能修改资料、报修或报废。')

    // 请求返回后恢复为进入修改页的链接，共用说明撤掉。
    resolveRetire(RETIRED)
    await flushPromises()
    expect(wrapper.get('.detail-actions a.btn-primary').attributes('href')).toBe('/admin/equipment/9007199254740993/edit')
    expect(wrapper.find('#equipment-actions-note').exists()).toBe(false)
  })

  it('完成维修在途时「修改资料」是禁用按钮，说明文字是在途的那一句', async () => {
    let resolveFinish!: (value: MaintenanceView) => void
    const pending = new Promise<MaintenanceView>(done => { resolveFinish = done })
    const finishMaintenance = vi.fn().mockReturnValue(pending)
    const getEquipment = vi.fn().mockResolvedValue(REPAIRING)
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, finishMaintenance })

    await wrapper.findAll('.related-block tbody button').find(button => button.text() === '完成维修')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '完成维修')!.trigger('click')
    await flushPromises()
    const edit = wrapper.findAll('.detail-actions button').find(button => button.text() === '修改资料')!
    expect(edit.attributes('disabled')).toBeDefined()
    expect(wrapper.get('#equipment-actions-note').text()).toBe('正在提交或核对，完成前不能修改资料、报修或报废。')

    resolveFinish(FINISHED_RECORD)
    await flushPromises()
    expect(wrapper.get('.detail-actions a.btn-primary').attributes('href')).toBe('/admin/equipment/9007199254740993/edit')
  })

  it('报废在途时切到另一件器械：迟到的结果未知让器械查询缓存失效；迟到的明确拒绝不失效', async () => {
    let resolveRetire!: () => void
    const unknown = new Promise<void>(done => { resolveRetire = done })
    const retireEquipment = vi.fn().mockReturnValue(unknown.then(() => Promise.reject(failure(503, '服务暂时不可用', 'HttpError', 'verify'))))
    const getEquipment = vi.fn().mockResolvedValueOnce(TREADMILL).mockResolvedValue(IN_REPAIR)
    const { wrapper, router, queryClient } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, retireEquipment })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')

    await wrapper.findAll('.detail-actions button').find(button => button.text() === '报废')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认报废')!.trigger('click')
    await flushPromises()
    await router.push('/equipment/6')
    await flushPromises()

    // 离开页面后迟到的结果未知：不写页面状态，只让器械查询缓存失效。
    resolveRetire()
    await flushPromises()
    expect(wrapper.get('.asset-card__name').text()).toBe('可调哑铃架')
    expect(wrapper.find('.notice').exists()).toBe(false)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '4'] })
  })

  it('报废在途时切到另一件器械：迟到的明确拒绝不写页面状态，也不让器械缓存失效', async () => {
    let rejectRetire!: (error: unknown) => void
    const pending = new Promise<void>((_done, reject) => { rejectRetire = reject })
    const retireEquipment = vi.fn().mockReturnValue(pending.then(() => Promise.reject(new Error('unused'))))
    const getEquipment = vi.fn().mockResolvedValueOnce(TREADMILL).mockResolvedValue(IN_REPAIR)
    const { wrapper, router, queryClient } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, retireEquipment })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')

    await wrapper.findAll('.detail-actions button').find(button => button.text() === '报废')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认报废')!.trigger('click')
    await flushPromises()
    await router.push('/equipment/6')
    await flushPromises()

    rejectRetire(failure(409, '器械有未完成的维修，不能报废'))
    await flushPromises()
    expect(invalidate).not.toHaveBeenCalled()
    expect(wrapper.find('.notice').exists()).toBe(false)
  })

  it('完成维修在途时切到另一件器械：迟到的结果未知让器械查询缓存失效', async () => {
    let resolveFinish!: () => void
    const unknown = new Promise<void>(done => { resolveFinish = done })
    const finishMaintenance = vi.fn().mockReturnValue(unknown.then(() => Promise.reject(failure(503, '服务暂时不可用', 'HttpError', 'verify'))))
    const getEquipment = vi.fn().mockResolvedValueOnce(REPAIRING).mockResolvedValue(IN_REPAIR)
    const listMaintenance = vi.fn()
      .mockResolvedValueOnce(maintenance([OPEN_RECORD, DONE_RECORD]))
      .mockResolvedValue(maintenance([]))
    const { wrapper, router, queryClient } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, listMaintenance, finishMaintenance })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')

    await wrapper.findAll('.related-block tbody button').find(button => button.text() === '完成维修')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '完成维修')!.trigger('click')
    await flushPromises()
    await router.push('/equipment/6')
    await flushPromises()

    resolveFinish()
    await flushPromises()
    expect(wrapper.find('.notice').exists()).toBe(false)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '4'] })
  })

  it('待核实面板里重新提交在途时切到另一件器械：迟到的结果未知让器械查询缓存失效', async () => {
    let resolveResubmit!: () => void
    const unknown = new Promise<void>(done => { resolveResubmit = done })
    const retireEquipment = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
      .mockReturnValue(unknown.then(() => Promise.reject(failure(503, '服务再次不可用', 'HttpError', 'verify'))))
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValue(IN_REPAIR)
    const { wrapper, router, queryClient } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, retireEquipment })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')

    await wrapper.findAll('.detail-actions button').find(button => button.text() === '报废')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认报废')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('结果待核实')

    await wrapper.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    await router.push('/equipment/6')
    await flushPromises()

    resolveResubmit()
    await flushPromises()
    // 迟到的结果未知：不写新页面，只让器械查询缓存失效。
    expect(wrapper.get('.asset-card__name').text()).toBe('可调哑铃架')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '4'] })
  })

  it('报废在途时切到另一件器械：迟到的成功不写新页面，只让器械查询缓存失效', async () => {
    let resolve!: (value: EquipmentView) => void
    const pending = new Promise<EquipmentView>(done => { resolve = done })
    const retireEquipment = vi.fn().mockReturnValue(pending)
    const getEquipment = vi.fn().mockResolvedValueOnce(TREADMILL).mockResolvedValue(IN_REPAIR)
    const { wrapper, router, queryClient } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, retireEquipment })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')

    await wrapper.findAll('.detail-actions button').find(button => button.text() === '报废')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认报废')!.trigger('click')
    await flushPromises()
    expect(retireEquipment).toHaveBeenCalledTimes(1)

    // 提交在途时直接切到另一件器械（新器械有自己的待核实面板状态：无）。
    await router.push('/equipment/6')
    await flushPromises()
    resolve(RETIRED)
    await flushPromises()

    expect(wrapper.get('.asset-card__name').text()).toBe('可调哑铃架')
    expect(wrapper.find('.notice').exists()).toBe(false)
    expect(retireEquipment).toHaveBeenCalledTimes(1)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '4'] })
  })

  it('完成维修先弹确认对话框，确认后提交并显示成功提示，器械缓存失效', async () => {
    const getEquipment = vi.fn().mockResolvedValue(REPAIRING)
    const finishMaintenance = vi.fn().mockResolvedValue(FINISHED_RECORD)
    const { wrapper, queryClient, finishMaintenance: called } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, finishMaintenance })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')

    await wrapper.findAll('.related-block tbody button').find(button => button.text() === '完成维修')!.trigger('click')
    const dialog = wrapper.get('dialog')
    expect(dialog.attributes('open')).toBeDefined()
    expect(dialog.get('.dialog__title').text()).toBe('完成维修？')
    expect(dialog.get('.dialog__message').text()).toBe('将把维修记录 35 标记为已完成，器械「跑步机 01」恢复为可用。完成后不能撤销。')
    await dialog.findAll('button').find(button => button.text() === '完成维修')!.trigger('click')
    await flushPromises()

    expect(called).toHaveBeenCalledWith('9007199254740993', '35')
    expect(wrapper.find('dialog').exists()).toBe(false)
    expect(wrapper.get('.notice--ok').text()).toContain('已完成维修')
    expect(wrapper.get('.notice--ok').text()).toContain('维修记录 35 已标记为已完成。')
    // 提示只报记录状态：完成之后器械可能又有新报修，当前状态由状态卡显示，正文不再断言它恢复为可用。
    expect(wrapper.get('.notice--ok').text()).not.toContain('恢复为可用')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '4'] })

    await wrapper.findAll('button').find(button => button.text() === '知道了')!.trigger('click')
    await flushPromises()
    expect(wrapper.find('.notice').exists()).toBe(false)
  })

  it('完成维修结果未知：自动核对未生效停在待核实面板；「刷新核对」查到已完成后按成功展示', async () => {
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(REPAIRING)
      .mockResolvedValue(REPAIRING)
    const listMaintenance = vi.fn()
      .mockResolvedValueOnce(maintenance([OPEN_RECORD, DONE_RECORD]))
      .mockResolvedValueOnce(maintenance([OPEN_RECORD, DONE_RECORD]))
      .mockResolvedValue(maintenance([FINISHED_RECORD, DONE_RECORD]))
    const finishMaintenance = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, listMaintenance, finishMaintenance })

    await wrapper.findAll('.related-block tbody button').find(button => button.text() === '完成维修')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '完成维修')!.trigger('click')
    await flushPromises()

    // 结果未知后自动核对一次：那一页里 35 号记录仍未完成，停面板并说明。
    expect(finishMaintenance).toHaveBeenCalledTimes(1)
    const warn = wrapper.get('.notice--warn')
    expect(warn.text()).toContain('结果待核实')
    expect(warn.text()).toContain('上次提交没有收到明确结果，维修记录 35 可能已经完成。核对只查询维修记录，不会重复提交。')
    expect(warn.text()).toContain('刚刚核对过，这次操作还没有生效。')
    const state = buttons(wrapper.get('.detail-actions'))
    expect(state['报修']).toBe('disabled')
    expect(state['报废']).toBe('disabled')
    expect(wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['刷新核对'])

    await wrapper.findAll('button').find(button => button.text() === '刷新核对')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--ok').text()).toContain('已完成维修')
  })

  it('待核实面板里「重新提交」完成维修：服务端幂等返回当前视图，按成功处理', async () => {
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(REPAIRING)
      .mockResolvedValue(REPAIRING)
    const listMaintenance = vi.fn()
      .mockResolvedValueOnce(maintenance([OPEN_RECORD, DONE_RECORD]))
      .mockResolvedValueOnce(maintenance([OPEN_RECORD, DONE_RECORD]))
      .mockResolvedValue(maintenance([FINISHED_RECORD, DONE_RECORD]))
    const finishMaintenance = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
      .mockResolvedValueOnce(FINISHED_RECORD)
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, listMaintenance, finishMaintenance })

    await wrapper.findAll('.related-block tbody button').find(button => button.text() === '完成维修')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '完成维修')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('结果待核实')

    await wrapper.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(finishMaintenance).toHaveBeenCalledTimes(2)
    expect(finishMaintenance).toHaveBeenLastCalledWith('9007199254740993', '35')
    expect(wrapper.get('.notice--ok').text()).toContain('已完成维修')
    expect(wrapper.get('.notice--ok').text()).toContain('维修记录 35 已标记为已完成')
  })

  it('完成维修被明确拒绝（409 器械已报废）：显示后端说明并失效缓存，不进待核实面板', async () => {
    const getEquipment = vi.fn().mockResolvedValue(REPAIRING)
    const finishMaintenance = vi.fn().mockRejectedValueOnce(failure(409, '器械已报废，不能完成维修'))
    const { wrapper, queryClient } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, finishMaintenance })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')

    await wrapper.findAll('.related-block tbody button').find(button => button.text() === '完成维修')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '完成维修')!.trigger('click')
    await flushPromises()

    expect(wrapper.find('.notice--warn').exists()).toBe(false)
    expect(wrapper.get('.notice--err').text()).toContain('器械已报废，不能完成维修')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '4'] })
  })

  it('待核实面板里「重新提交」完成维修被 409 拒绝：保留待核实并立即核对，核对到已完成按成功展示且不再重发', async () => {
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(REPAIRING)
      .mockResolvedValue(RETIRED)
    const listMaintenance = vi.fn()
      .mockResolvedValueOnce(maintenance([OPEN_RECORD, DONE_RECORD]))
      .mockResolvedValueOnce(maintenance([OPEN_RECORD, DONE_RECORD]))
      .mockResolvedValue(maintenance([FINISHED_RECORD, DONE_RECORD]))
    const finishMaintenance = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
      .mockRejectedValueOnce(failure(409, '器械已报废，不能完成维修'))
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, listMaintenance, finishMaintenance })

    await wrapper.findAll('.related-block tbody button').find(button => button.text() === '完成维修')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '完成维修')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('结果待核实')

    // 待核实面板里的重发被明确拒绝：原完成可能早已生效（此后器械又被报废），不清待核实状态，立即核对原记录。
    await wrapper.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(finishMaintenance).toHaveBeenCalledTimes(2)
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
    const ok = wrapper.get('.notice--ok')
    expect(ok.text()).toContain('已完成维修')
    expect(ok.text()).toContain('维修记录 35 已标记为已完成。')
    // 核对到已完成就到此为止：没有第三次完成请求。
    expect(finishMaintenance).toHaveBeenCalledTimes(2)
  })

  it('待核实面板里「重新提交」完成维修被 409 拒绝且记录仍未完成：面板保留并显示拒绝原因', async () => {
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(REPAIRING)
      .mockResolvedValue(REPAIRING)
    const listMaintenance = vi.fn().mockResolvedValue(maintenance([OPEN_RECORD, DONE_RECORD]))
    const finishMaintenance = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
      .mockRejectedValueOnce(failure(409, '器械已报废，不能完成维修'))
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, listMaintenance, finishMaintenance })

    await wrapper.findAll('.related-block tbody button').find(button => button.text() === '完成维修')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '完成维修')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('结果待核实')

    await wrapper.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(finishMaintenance).toHaveBeenCalledTimes(2)
    const warn = wrapper.get('.notice--warn')
    expect(warn.text()).toContain('结果待核实')
    expect(warn.text()).toContain('重新提交被拒绝：器械已报废，不能完成维修')
    expect(warn.text()).toContain('刚刚核对过，这次操作还没有生效。')
  })

  it('完成维修结果未知：记录被新报修挤到那一页之外时逐页翻查到，按完成显示且核对期间不发完成请求', async () => {
    const newer: MaintenanceView = { id: '36', equipmentId: '9007199254740993', description: '显示屏又黑屏。', reportedAt: REPORTED, resolvedAt: null, operatorId: '7', resolvedBy: null }
    const getEquipment = vi.fn().mockResolvedValue(REPAIRING)
    const listMaintenance = vi.fn()
      .mockResolvedValueOnce(maintenance([OPEN_RECORD, DONE_RECORD]))
      .mockResolvedValueOnce(maintenance([newer, DONE_RECORD], 3))
      .mockResolvedValueOnce(maintenance([newer, FINISHED_RECORD, DONE_RECORD], 3, 1, 100))
    const finishMaintenance = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, listMaintenance, finishMaintenance })

    await wrapper.findAll('.related-block tbody button').find(button => button.text() === '完成维修')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '完成维修')!.trigger('click')
    await flushPromises()

    // 核对先查点按钮时那一页（20 条/页），找不到再从第 1 页起按每页 100 条翻查；翻查请求带核对的中止信号。
    expect(listMaintenance).toHaveBeenNthCalledWith(2, '9007199254740993', { page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(listMaintenance).toHaveBeenNthCalledWith(3, '9007199254740993', { page: 1, pageSize: 100 }, expect.any(AbortSignal))
    // 核对期间（含翻查）不发完成请求：finishMaintenance 只有最初提交那一次。
    expect(finishMaintenance).toHaveBeenCalledTimes(1)
    expect(wrapper.get('.notice--ok').text()).toContain('已完成维修')
    expect(wrapper.get('.notice--ok').text()).toContain('维修记录 35 已标记为已完成。')
    expect(wrapper.get('.notice--ok').text()).not.toContain('恢复为可用')
  })

  it('核对时翻完所有页都找不到这条维修记录：说明暂时无法核对，停留在待核实面板且不发完成请求', async () => {
    const getEquipment = vi.fn().mockResolvedValue(REPAIRING)
    const listMaintenance = vi.fn()
      .mockResolvedValueOnce(maintenance([OPEN_RECORD, DONE_RECORD]))
      .mockResolvedValueOnce(maintenance([DONE_RECORD]))
      .mockResolvedValueOnce(maintenance([DONE_RECORD], 1, 1, 100))
    const finishMaintenance = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, listMaintenance, finishMaintenance })

    await wrapper.findAll('.related-block tbody button').find(button => button.text() === '完成维修')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '完成维修')!.trigger('click')
    await flushPromises()

    const warn = wrapper.get('.notice--warn')
    expect(warn.text()).toContain('结果待核实')
    expect(warn.text()).toContain('暂时无法核对这条维修记录，请稍后再试。')
    expect(finishMaintenance).toHaveBeenCalledTimes(1)
    // 那一页（20 条/页）翻完第 1 页（100 条/页）就覆盖全部记录，停在这里。
    expect(listMaintenance).toHaveBeenNthCalledWith(2, '9007199254740993', { page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(listMaintenance).toHaveBeenNthCalledWith(3, '9007199254740993', { page: 1, pageSize: 100 }, expect.any(AbortSignal))
    expect(listMaintenance).toHaveBeenCalledTimes(3)
  })

  it('核对时翻页响应的 total 形状不合法：按核对失败处理，说明暂时无法查询', async () => {
    const getEquipment = vi.fn().mockResolvedValue(REPAIRING)
    const listMaintenance = vi.fn()
      .mockResolvedValueOnce(maintenance([OPEN_RECORD, DONE_RECORD]))
      .mockResolvedValueOnce(maintenance([DONE_RECORD]))
      .mockResolvedValueOnce({ items: [DONE_RECORD], total: null as unknown as number, page: 1, pageSize: 100 })
    const finishMaintenance = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, listMaintenance, finishMaintenance })

    await wrapper.findAll('.related-block tbody button').find(button => button.text() === '完成维修')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '完成维修')!.trigger('click')
    await flushPromises()

    const warn = wrapper.get('.notice--warn')
    expect(warn.text()).toContain('结果待核实')
    expect(warn.text()).toContain('暂时无法查询，请稍后再试。')
    expect(finishMaintenance).toHaveBeenCalledTimes(1)
  })

  it('核对翻查的命中项形状不合法（只有编号）：跳过继续找，翻完仍找不到按无法核对处理', async () => {
    const malformed = { id: '35' } as unknown as MaintenanceView
    const getEquipment = vi.fn().mockResolvedValue(REPAIRING)
    const listMaintenance = vi.fn()
      .mockResolvedValueOnce(maintenance([OPEN_RECORD, DONE_RECORD]))
      .mockResolvedValueOnce(maintenance([malformed, DONE_RECORD], 2))
      .mockResolvedValueOnce(maintenance([malformed], 1, 1, 100))
    const finishMaintenance = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, listMaintenance, finishMaintenance })

    await wrapper.findAll('.related-block tbody button').find(button => button.text() === '完成维修')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '完成维修')!.trigger('click')
    await flushPromises()

    // 只有编号的命中项不是合同形状的维修记录：两轮翻查都不按已完成显示，翻完按无法核对处理。
    const warn = wrapper.get('.notice--warn')
    expect(warn.text()).toContain('结果待核实')
    expect(warn.text()).toContain('暂时无法核对这条维修记录，请稍后再试。')
    expect(wrapper.find('.notice--ok').exists()).toBe(false)
  })

  it('核对翻查的命中项属于别的器械：跳过继续找，翻完仍找不到按无法核对处理', async () => {
    const foreign: MaintenanceView = { ...OPEN_RECORD, equipmentId: '6' }
    const getEquipment = vi.fn().mockResolvedValue(REPAIRING)
    const listMaintenance = vi.fn()
      .mockResolvedValueOnce(maintenance([OPEN_RECORD, DONE_RECORD]))
      .mockResolvedValueOnce(maintenance([foreign, DONE_RECORD], 2))
      .mockResolvedValueOnce(maintenance([foreign], 1, 1, 100))
    const finishMaintenance = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, listMaintenance, finishMaintenance })

    await wrapper.findAll('.related-block tbody button').find(button => button.text() === '完成维修')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '完成维修')!.trigger('click')
    await flushPromises()

    // 同号记录属于别的器械时不冒充本器械的记录：翻完按无法核对处理，不按已完成显示。
    const warn = wrapper.get('.notice--warn')
    expect(warn.text()).toContain('结果待核实')
    expect(warn.text()).toContain('暂时无法核对这条维修记录，请稍后再试。')
    expect(wrapper.find('.notice--ok').exists()).toBe(false)
  })

  it('完成维修的直接响应形状合法但没有完成时间：进待核实不显示成功，核对到仍未完成时说明尚未生效', async () => {
    const getEquipment = vi.fn().mockResolvedValue(REPAIRING)
    const listMaintenance = vi.fn().mockResolvedValue(maintenance([OPEN_RECORD, DONE_RECORD]))
    const finishMaintenance = vi.fn().mockResolvedValue(OPEN_RECORD)
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, listMaintenance, finishMaintenance })

    await wrapper.findAll('.related-block tbody button').find(button => button.text() === '完成维修')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '完成维修')!.trigger('click')
    await flushPromises()

    // 响应里记录仍没有完成时间：不算已完成，进待核实并自动核对；核对到仍未完成时面板说明尚未生效。
    const warn = wrapper.get('.notice--warn')
    expect(warn.text()).toContain('结果待核实')
    expect(wrapper.find('.notice--ok').exists()).toBe(false)
    expect(warn.text()).toContain('刚刚核对过，这次操作还没有生效。')
  })

  it('完成维修在途时切到另一件器械：迟到的成功不写新页面，只让器械查询缓存失效', async () => {
    let resolve!: (value: MaintenanceView) => void
    const pending = new Promise<MaintenanceView>(done => { resolve = done })
    const finishMaintenance = vi.fn().mockReturnValue(pending)
    const getEquipment = vi.fn().mockResolvedValueOnce(REPAIRING).mockResolvedValue(IN_REPAIR)
    const listMaintenance = vi.fn()
      .mockResolvedValueOnce(maintenance([OPEN_RECORD, DONE_RECORD]))
      .mockResolvedValue(maintenance([]))
    const { wrapper, router, queryClient } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, listMaintenance, finishMaintenance })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')

    await wrapper.findAll('.related-block tbody button').find(button => button.text() === '完成维修')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '完成维修')!.trigger('click')
    await flushPromises()
    expect(finishMaintenance).toHaveBeenCalledTimes(1)

    await router.push('/equipment/6')
    await flushPromises()
    resolve(FINISHED_RECORD)
    await flushPromises()

    expect(wrapper.get('.asset-card__name').text()).toBe('可调哑铃架')
    expect(wrapper.find('.notice').exists()).toBe(false)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '4'] })
  })

  it('核对翻查到一半换器械：不再翻旧器械后面的页，已发出请求的中止信号已置位', async () => {
    let resolvePage1!: (value: ReturnType<typeof maintenance>) => void
    const page1 = new Promise<ReturnType<typeof maintenance>>(done => { resolvePage1 = done })
    const getEquipment = vi.fn().mockResolvedValueOnce(REPAIRING).mockResolvedValue(IN_REPAIR)
    const listMaintenance = vi.fn()
      .mockResolvedValueOnce(maintenance([OPEN_RECORD, DONE_RECORD])) // 挂载
      .mockResolvedValueOnce(maintenance([DONE_RECORD], 250))          // 核对先查点按钮时那一页：35 不在
      .mockReturnValueOnce(page1)                                        // 翻查第 1 页（100 条/页），受控不返回
      .mockResolvedValue(maintenance([]))                                // 换到器械 6 之后的挂载查询
    const finishMaintenance = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
    const { wrapper, router } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, listMaintenance, finishMaintenance })

    await wrapper.findAll('.related-block tbody button').find(button => button.text() === '完成维修')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '完成维修')!.trigger('click')
    await flushPromises()
    // 挂载一次、preferred 一次、翻查第 1 页一次；第 1 页在途时换器械。
    expect(listMaintenance).toHaveBeenCalledTimes(3)

    await router.push('/equipment/6')
    await flushPromises()
    resolvePage1(maintenance([DONE_RECORD], 250, 1, 100))
    await flushPromises()

    // 换器械中止了核对：旧器械不再翻第 2 页，翻查请求用的中止信号已置位。
    const scansOfOld = listMaintenance.mock.calls.filter(call => call[0] === '9007199254740993')
    expect(scansOfOld).toHaveLength(3)
    const scanSignal = listMaintenance.mock.calls[2]?.[2] as AbortSignal | undefined
    expect(scanSignal?.aborted).toBe(true)
  })

  it('卸载页面时中止核对的翻查：不再翻后面的页，已发出请求的中止信号已置位', async () => {
    let resolvePage1!: (value: ReturnType<typeof maintenance>) => void
    const page1 = new Promise<ReturnType<typeof maintenance>>(done => { resolvePage1 = done })
    const getEquipment = vi.fn().mockResolvedValue(REPAIRING)
    const listMaintenance = vi.fn()
      .mockResolvedValueOnce(maintenance([OPEN_RECORD, DONE_RECORD]))
      .mockResolvedValueOnce(maintenance([DONE_RECORD], 250))
      .mockReturnValueOnce(page1)
    const finishMaintenance = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
    const { wrapper } = await mountDetail('/equipment/9007199254740993', ADMIN, { getEquipment, listMaintenance, finishMaintenance })

    await wrapper.findAll('.related-block tbody button').find(button => button.text() === '完成维修')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '完成维修')!.trigger('click')
    await flushPromises()
    expect(listMaintenance).toHaveBeenCalledTimes(3)

    wrapper.unmount()
    resolvePage1(maintenance([DONE_RECORD], 250, 1, 100))
    await flushPromises()

    // 卸载中止了核对：翻查停在第 1 页，已发出请求的中止信号已置位。
    expect(listMaintenance).toHaveBeenCalledTimes(3)
    const scanSignal = listMaintenance.mock.calls[2]?.[2] as AbortSignal | undefined
    expect(scanSignal?.aborted).toBe(true)
  })
})
