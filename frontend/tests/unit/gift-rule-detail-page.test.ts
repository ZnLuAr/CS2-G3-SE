import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createMemoryHistory, createRouter } from 'vue-router'
import GiftRuleDetailPage from '../../src/features/products/gift-rules/pages/GiftRuleDetailPage.vue'
import { appContextKey } from '../../src/app/context'
import { giftRulesApiKey, type GiftRuleView } from '../../src/features/products/gift-rules/api'
import { productsApiKey, type DurationGymCardProductView, type GymCardProductView, type LessonPackageProductView } from '../../src/features/products/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor, Page } from '../../src/shared/api/types'

// jsdom 没有实现 <dialog>：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件，和浏览器一致。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
})

// 用例结束卸载页面，避免路由守卫与查询串到后面的用例。
enableAutoUnmount(afterEach)

const TS = '2026-12-01T02:00:00Z'
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }

const RULE: GiftRuleView = {
  id: '31', triggerProductId: '21', rewardGymCardProductId: '12',
  rewardQuantity: 1, activationPolicy: 'immediate', version: 2, isActive: true,
  createdAt: TS, updatedAt: TS,
}
const RULE_V1: GiftRuleView = { ...RULE, id: '30', version: 1, isActive: false, rewardQuantity: 2, activationPolicy: 'append' }

const DURATION: DurationGymCardProductView = {
  kind: 'duration', id: '12', name: '30 天期限卡', price: '399.00', validDays: 30,
  startPolicy: 'immediate', isSaleEnabled: true, isGiftEnabled: true, createdAt: TS, updatedAt: TS,
}
const PACKAGE: LessonPackageProductView = {
  id: '21', name: '10 节私教课包', price: '2999.00', lessonCredits: 10, validDays: null,
  isSaleEnabled: true, createdAt: TS, updatedAt: TS,
}

function rulePage(items: GiftRuleView[], total = items.length): Page<GiftRuleView> {
  return { items, total, page: 1, pageSize: 100 }
}

function gymPage(items: GymCardProductView[], total = items.length): Page<GymCardProductView> {
  return { items, total, page: 1, pageSize: 100 }
}

function packagePage(items: LessonPackageProductView[], total = items.length): Page<LessonPackageProductView> {
  return { items, total, page: 1, pageSize: 100 }
}

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', recordId: string | null = null) {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId }, status)
}

interface Harness {
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  getGiftRule: ReturnType<typeof vi.fn>
  setGiftRuleActive: ReturnType<typeof vi.fn>
  listGiftRules: ReturnType<typeof vi.fn>
}

async function mountDetail(options: {
  url?: string
  getGiftRule?: ReturnType<typeof vi.fn>
  setGiftRuleActive?: ReturnType<typeof vi.fn>
  listGiftRules?: ReturnType<typeof vi.fn>
  listGymCardProducts?: ReturnType<typeof vi.fn>
  listLessonPackageProducts?: ReturnType<typeof vi.fn>
} = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/gift-rules/:ruleId', component: GiftRuleDetailPage },
      { path: '/admin/gift-rules/:ruleId/replace', component: { template: '<div>替换页</div>' } },
      { path: '/admin/gift-rules', component: { template: '<div>规则列表</div>' } },
      { path: '/admin/products/gym-card/:productId', component: { template: '<div>卡详情</div>' } },
      { path: '/admin/products/lesson-package/:productId', component: { template: '<div>课包详情</div>' } },
      { path: '/admin/members', component: { template: '<div>会员管理</div>' } },
    ],
  })
  router.push(options.url ?? '/admin/gift-rules/31')
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const getGiftRule = options.getGiftRule ?? vi.fn().mockResolvedValue(RULE)
  const setGiftRuleActive = options.setGiftRuleActive ?? vi.fn().mockResolvedValue({ ...RULE, isActive: false })
  const listGiftRules = options.listGiftRules ?? vi.fn().mockResolvedValue(rulePage([RULE_V1, RULE]))
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [giftRulesApiKey as symbol]: { getGiftRule, setGiftRuleActive, listGiftRules } as unknown as never,
        [productsApiKey as symbol]: {
          listGymCardProducts: options.listGymCardProducts ?? vi.fn().mockResolvedValue(gymPage([DURATION])),
          listLessonPackageProducts: options.listLessonPackageProducts ?? vi.fn().mockResolvedValue(packagePage([PACKAGE])),
        } as unknown as never,
        [appContextKey as symbol]: { auth: { actor: ADMIN }, fatalMessage: { value: null } },
      },
    },
  })
  await flushPromises()
  return { page: wrapper.findComponent(GiftRuleDetailPage), router, queryClient, getGiftRule, setGiftRuleActive, listGiftRules }
}

describe('赠卡规则详情页（模拟响应）', () => {
  it('渲染条款：产品名称从目录聚合并链接产品详情，版本、状态与策略说明成行，历史版本倒序且当前行标注', async () => {
    const { page } = await mountDetail()
    expect(page.text()).toContain('10 节私教课包')
    expect(page.text()).toContain('30 天期限卡')
    expect(page.text()).toContain('1 张 · 立即生效')
    expect(page.text()).toContain('启用中')
    expect(page.text()).toContain('赠卡从购买当天起算有效期')
    const hrefs = page.findAll('a').map(a => a.attributes('href'))
    expect(hrefs).toContain('/admin/products/lesson-package/21')
    expect(hrefs).toContain('/admin/products/gym-card/12')
    expect(hrefs).toContain('/admin/gift-rules/31/replace')

    const historyRows = page.findAll('.gift-history-table tbody tr')
    expect(historyRows).toHaveLength(2)
    expect(historyRows[0]!.text()).toContain('2')
    expect(historyRows[0]!.text()).toContain('本版本')
    expect(historyRows[1]!.text()).toContain('1')
    expect(historyRows[1]!.find('a')!.attributes('href')).toBe('/admin/gift-rules/30')
  })

  it('目录聚合失败不阻塞详情：产品位置降级显示编号', async () => {
    const { page } = await mountDetail({
      listGymCardProducts: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用')),
      listLessonPackageProducts: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用')),
    })
    expect(page.text()).toContain('编号 21')
    expect(page.text()).toContain('编号 12')
  })

  it('停用经确认对话框发出，成功后提示并写详情缓存', async () => {
    // 详情缓存失效后的后台重读也返回停用后的视图，读数与提示一致。
    const harness = await mountDetail({ getGiftRule: vi.fn().mockResolvedValueOnce(RULE).mockResolvedValue({ ...RULE, isActive: false }) })
    await harness.page.get('.gift-actions .btn-danger').trigger('click')
    await flushPromises()
    expect(harness.page.get('.dialog').attributes('open')).toBeDefined()
    await harness.page.findAll('.dialog button').find(button => button.text() === '停用')!.trigger('click')
    await flushPromises()
    expect(harness.setGiftRuleActive).toHaveBeenCalledWith('31', false)
    expect(harness.page.text()).toContain('这条规则已停用')
    expect(harness.queryClient.getQueryData(['gift-rules', '4', 'detail', '31'])).toMatchObject({ isActive: false })
  })

  it('409 变更被拒绝：保留原状态，红条显示后端原句', async () => {
    const harness = await mountDetail({ setGiftRuleActive: vi.fn().mockRejectedValue(failure(409, '该课包产品已有启用的赠卡规则版本')) })
    await harness.page.get('.gift-actions .btn-danger').trigger('click')
    await harness.page.findAll('.dialog button').find(button => button.text() === '停用')!.trigger('click')
    await flushPromises()
    expect(harness.page.text()).toContain('变更被拒绝')
    expect(harness.page.text()).toContain('该课包产品已有启用的赠卡规则版本')
    expect(harness.page.text()).toContain('启用中')
  })

  it('503 verify：自动按编号重读核对，读数与目标一致按成功处理（面板出现与退出在同一轮完成）', async () => {
    const harness = await mountDetail({
      setGiftRuleActive: vi.fn().mockRejectedValue(failure(503, '请求结果尚未确认，请查询原请求', 'verify', '31')),
      getGiftRule: vi.fn().mockResolvedValueOnce(RULE).mockResolvedValue({ ...RULE, isActive: false }),
    })
    await harness.page.get('.gift-actions .btn-danger').trigger('click')
    await harness.page.findAll('.dialog button').find(button => button.text() === '停用')!.trigger('click')
    await flushPromises()
    // 核对读数与目标一致：面板退出，显示成功提示，主按钮恢复「替换出新版本」。
    expect(harness.getGiftRule).toHaveBeenCalledWith('31')
    expect(harness.page.text()).toContain('这条规则已停用')
    expect(harness.page.text()).not.toContain('待核实')
    expect(harness.page.find('.btn-primary').text()).toBe('替换出新版本')
  })

  it('核对读数与目标不一致：退出面板显示现状，警示条说明上次变更没有确认生效', async () => {
    const harness = await mountDetail({
      setGiftRuleActive: vi.fn().mockRejectedValue(failure(503, '请求结果尚未确认，请查询原请求', 'verify', '31')),
      getGiftRule: vi.fn().mockResolvedValue(RULE),
    })
    await harness.page.get('.gift-actions .btn-danger').trigger('click')
    await harness.page.findAll('.dialog button').find(button => button.text() === '停用')!.trigger('click')
    await flushPromises()
    expect(harness.page.text()).toContain('启用状态待确认')
    expect(harness.page.text()).toContain('查到的当前状态与要变更的目标不一致')
    // 读到的现状仍是启用中，按钮还是「停用」，再操作是用户的新一次提交。
    expect(harness.page.get('.gift-actions .btn-danger').text()).toBe('停用')
  })

  it('核对查询失败停在面板，「再查一次」成为主按钮；再次失败仍停在面板', async () => {
    const getGiftRule = vi.fn()
      .mockResolvedValueOnce(RULE)
      .mockRejectedValueOnce(failure(null, '网络中断'))
      .mockResolvedValueOnce({ ...RULE, isActive: false })
    const harness = await mountDetail({
      setGiftRuleActive: vi.fn().mockRejectedValue(failure(503, '请求结果尚未确认，请查询原请求', 'verify', '31')),
      getGiftRule,
    })
    await harness.page.get('.gift-actions .btn-danger').trigger('click')
    await harness.page.findAll('.dialog button').find(button => button.text() === '停用')!.trigger('click')
    await flushPromises()
    expect(harness.page.text()).toContain('暂时无法查询')
    expect(harness.page.get('.btn-primary').text()).toBe('再查一次')

    await harness.page.get('.btn-primary').trigger('click')
    await flushPromises()
    expect(harness.page.text()).toContain('这条规则已停用')
  })

  it('404 与编号不合法都显示「没有找到这条赠卡规则」，后者不发请求', async () => {
    const missing = await mountDetail({ getGiftRule: vi.fn().mockRejectedValue(failure(404, '赠卡规则不存在')) })
    expect(missing.page.text()).toContain('没有找到这条赠卡规则')

    const invalid = await mountDetail({ url: '/admin/gift-rules/0a' })
    expect(invalid.page.text()).toContain('没有找到这条赠卡规则')
    expect(invalid.getGiftRule).not.toHaveBeenCalled()
  })

  it('启停提示条随规则编号重置：从版本记录切到另一条规则，不带上一条的提示，启停按钮可用', async () => {
    const getGiftRule = vi.fn().mockImplementation((id: string) =>
      Promise.resolve(id === '30' ? RULE_V1 : RULE))
    const harness = await mountDetail({ getGiftRule })
    await harness.page.get('.gift-actions .btn-danger').trigger('click')
    await harness.page.findAll('.dialog button').find(button => button.text() === '停用')!.trigger('click')
    await flushPromises()
    expect(harness.page.text()).toContain('这条规则已停用')

    await harness.router.push('/admin/gift-rules/30')
    await flushPromises()
    expect(harness.page.text()).not.toContain('这条规则已停用')
    // 新规则的启停按钮没有被上一条规则的待核实状态禁用。
    expect((harness.page.get('.gift-actions button').element as HTMLButtonElement).disabled).toBe(false)
  })

  it('核对在途时切到另一条规则：面板随编号关闭，迟到的核对结果只落缓存、不写新页面的提示与面板', async () => {
    let releaseRead: (view: GiftRuleView) => void = () => {}
    const read = new Promise<GiftRuleView>(resolve => { releaseRead = resolve })
    let servedInitial = false
    const getGiftRule = vi.fn().mockImplementation((id: string) => {
      if (id === '30') return Promise.resolve(RULE_V1)
      if (!servedInitial) {
        servedInitial = true
        return Promise.resolve(RULE)
      }
      return read
    })
    const harness = await mountDetail({
      setGiftRuleActive: vi.fn().mockRejectedValue(failure(503, '请求结果尚未确认，请查询原请求', 'verify', '31')),
      getGiftRule,
    })
    await harness.page.get('.gift-actions .btn-danger').trigger('click')
    await harness.page.findAll('.dialog button').find(button => button.text() === '停用')!.trigger('click')
    await flushPromises()
    // 自动核对已发出、还在途：待核实面板开着，启停按钮被禁用。
    expect(harness.page.text()).toContain('启用状态待核实')
    expect((harness.page.get('.gift-actions button').element as HTMLButtonElement).disabled).toBe(true)

    await harness.router.push('/admin/gift-rules/30')
    await flushPromises()
    expect(harness.page.text()).not.toContain('启用状态待核实')
    expect((harness.page.get('.gift-actions button').element as HTMLButtonElement).disabled).toBe(false)

    releaseRead({ ...RULE, isActive: false })
    await flushPromises()
    // 迟到的核对读数与目标一致：只写旧编号的缓存，规则 30 的页面上不出现提示或面板。
    expect(harness.page.text()).not.toContain('这条规则已停用')
    expect(harness.page.text()).not.toContain('启用状态待核实')
    expect(harness.page.get('.btn-primary').text()).toBe('替换出新版本')
  })

  it('启停在途时切到另一条规则：迟到的成功结果落回发起那条规则的缓存并失效规则查询，新页面没有提示、启停按钮可用', async () => {
    let release: (view: GiftRuleView) => void = () => {}
    const action = new Promise<GiftRuleView>(resolve => { release = resolve })
    const harness = await mountDetail({ setGiftRuleActive: vi.fn().mockImplementation(() => action) })
    await harness.page.get('.gift-actions .btn-danger').trigger('click')
    await harness.page.findAll('.dialog button').find(button => button.text() === '停用')!.trigger('click')
    await flushPromises()
    expect(harness.setGiftRuleActive).toHaveBeenCalledWith('31', false)
    // 启停请求在途：启停按钮禁用。
    expect((harness.page.get('.gift-actions button').element as HTMLButtonElement).disabled).toBe(true)

    await harness.router.push('/admin/gift-rules/30')
    await flushPromises()
    const invalidate = vi.spyOn(harness.queryClient, 'invalidateQueries')

    release({ ...RULE, isActive: false })
    await flushPromises()
    // 迟到的成功结果写回发起那条规则（编号 31）的详情缓存，并失效本账号的规则查询。
    expect(harness.queryClient.getQueryData(['gift-rules', '4', 'detail', '31'])).toEqual({ ...RULE, isActive: false })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['gift-rules', '4'] })
    // 规则 30 的页面不出现上一条的提示，启停按钮可用。
    expect(harness.page.text()).not.toContain('这条规则已停用')
    expect((harness.page.get('.gift-actions button').element as HTMLButtonElement).disabled).toBe(false)
  })

  it('旧规则的核对在途时切到另一条规则并发出新的启停：旧核对迟到返回不一致的读数，新规则的启停按钮保持禁用', async () => {
    let releaseRead: (view: GiftRuleView) => void = () => {}
    const read = new Promise<GiftRuleView>(resolve => { releaseRead = resolve })
    let servedInitial = false
    const getGiftRule = vi.fn().mockImplementation((id: string) => {
      if (id === '30') return Promise.resolve(RULE_V1)
      if (!servedInitial) {
        servedInitial = true
        return Promise.resolve(RULE)
      }
      return read
    })
    let releaseAction: (view: GiftRuleView) => void = () => {}
    const newAction = new Promise<GiftRuleView>(resolve => { releaseAction = resolve })
    const setGiftRuleActive = vi.fn().mockImplementation((id: string) => {
      if (id === '31') return Promise.reject(failure(503, '请求结果尚未确认，请查询原请求', 'verify', '31'))
      return newAction
    })
    const harness = await mountDetail({ setGiftRuleActive, getGiftRule })
    await harness.page.get('.gift-actions .btn-danger').trigger('click')
    await harness.page.findAll('.dialog button').find(button => button.text() === '停用')!.trigger('click')
    await flushPromises()
    // 503 verify 触发的自动核对还在途：待核实面板开着，启停按钮禁用。
    expect(harness.page.text()).toContain('启用状态待核实')
    expect((harness.page.get('.gift-actions button').element as HTMLButtonElement).disabled).toBe(true)

    await harness.router.push('/admin/gift-rules/30')
    await flushPromises()
    // 在规则 30 上点「启用」并确认：新的启停在途，按钮禁用。
    await harness.page.get('.gift-actions .btn-secondary').trigger('click')
    await harness.page.findAll('.dialog button').find(button => button.text() === '启用')!.trigger('click')
    await flushPromises()
    expect(harness.setGiftRuleActive).toHaveBeenCalledWith('30', true)
    expect((harness.page.get('.gift-actions button').element as HTMLButtonElement).disabled).toBe(true)

    releaseRead({ ...RULE, isActive: true })
    await flushPromises()
    // 旧核对迟到的读数与目标「停用」不一致：不写规则 30 页面的警示条，也不解禁新的启停按钮。
    expect(harness.page.text()).not.toContain('启用状态待确认')
    expect((harness.page.get('.gift-actions button').element as HTMLButtonElement).disabled).toBe(true)

    releaseAction({ ...RULE_V1, isActive: true })
    await flushPromises()
    // 新的启停成功：规则 30 的页面出现自己的成功提示，按钮恢复可用。
    expect(harness.page.text()).toContain('这条规则已启用')
    expect((harness.page.get('.gift-actions button').element as HTMLButtonElement).disabled).toBe(false)
  })
})
