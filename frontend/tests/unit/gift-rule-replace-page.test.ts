import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createMemoryHistory, createRouter } from 'vue-router'
import GiftRuleReplacePage from '../../src/features/products/gift-rules/pages/GiftRuleReplacePage.vue'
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

// 用例结束卸载页面：离开确认的路由守卫挂在路由组件上，不卸载会串到后面的用例。
enableAutoUnmount(afterEach)

const TS = '2026-12-01T02:00:00Z'
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }

const RULE: GiftRuleView = {
  id: '31', triggerProductId: '21', rewardGymCardProductId: '12',
  rewardQuantity: 1, activationPolicy: 'immediate', version: 2, isActive: true,
  createdAt: TS, updatedAt: TS,
}
const NEW_VERSION: GiftRuleView = {
  ...RULE, id: '33', rewardGymCardProductId: '13', rewardQuantity: 3,
  activationPolicy: 'append', version: 3,
}

const DURATION: DurationGymCardProductView = {
  kind: 'duration', id: '12', name: '30 天期限卡', price: '399.00', validDays: 30,
  startPolicy: 'immediate', isSaleEnabled: true, isGiftEnabled: true, createdAt: TS, updatedAt: TS,
}
const REWARD_CARD: DurationGymCardProductView = {
  ...DURATION, id: '13', name: '90 天期限卡', validDays: 90, startPolicy: 'append',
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
  replaceGiftRule: ReturnType<typeof vi.fn>
  listGiftRules: ReturnType<typeof vi.fn>
}

async function mountReplace(options: {
  url?: string
  getGiftRule?: ReturnType<typeof vi.fn>
  replaceGiftRule?: ReturnType<typeof vi.fn>
  listGiftRules?: ReturnType<typeof vi.fn>
} = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/gift-rules/:ruleId/replace', component: GiftRuleReplacePage },
      { path: '/admin/gift-rules/:ruleId', component: { template: '<div>规则详情 {{ $route.params.ruleId }}</div>' } },
      { path: '/admin/gift-rules', component: { template: '<div>规则列表</div>' } },
      { path: '/admin/members', component: { template: '<div>会员管理</div>' } },
    ],
  })
  router.push(options.url ?? '/admin/gift-rules/31/replace')
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const getGiftRule = options.getGiftRule ?? vi.fn().mockResolvedValue(RULE)
  const replaceGiftRule = options.replaceGiftRule ?? vi.fn().mockResolvedValue(NEW_VERSION)
  const listGiftRules = options.listGiftRules ?? vi.fn().mockResolvedValue(rulePage([RULE]))
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [giftRulesApiKey as symbol]: { getGiftRule, replaceGiftRule, listGiftRules } as unknown as never,
        [productsApiKey as symbol]: {
          listGymCardProducts: vi.fn().mockResolvedValue(gymPage([DURATION, REWARD_CARD])),
          listLessonPackageProducts: vi.fn().mockResolvedValue(packagePage([PACKAGE])),
        } as unknown as never,
        [appContextKey as symbol]: { auth: { actor: ADMIN }, fatalMessage: { value: null } },
      },
    },
  })
  await flushPromises()
  return { page: wrapper.findComponent(GiftRuleReplacePage), router, queryClient, getGiftRule, replaceGiftRule, listGiftRules }
}

/** 改奖励产品为 90 天期限卡（第二行）、数量 3、策略顺序接续。 */
async function changeTerms(page: VueWrapper): Promise<void> {
  await page.findAll('input[name="gift-reward-options"]')[1]!.trigger('change')
  await page.get('.gift-policy input[value="append"]').trigger('change')
  await page.get('#gift-quantity').setValue('3')
  await flushPromises()
}

describe('赠卡规则替换页（模拟响应）', () => {
  it('详情读回后回填草稿：触发课包只读展示，奖励字段按当前版本，主按钮「替换出新版本」', async () => {
    const { page } = await mountReplace()
    expect(page.text()).toContain('10 节私教课包（编号 21）')
    expect(page.text()).toContain('替换沿原规则的触发课包产品，不能改选')
    expect(page.find('input[name="gift-trigger-options"]').exists()).toBe(false)
    expect((page.get('#gift-quantity').element as HTMLInputElement).value).toBe('1')
    expect(page.get('.btn-primary').text()).toBe('替换出新版本')
  })

  it('条款与当前版本一致时提交不发请求，提示没有需要替换的改动', async () => {
    const harness = await mountReplace()
    await harness.page.get('form').trigger('submit')
    await flushPromises()
    expect(harness.replaceGiftRule).not.toHaveBeenCalled()
    expect(harness.page.text()).toContain('条款与当前版本一致，没有需要替换的改动')
  })

  it('改动后提交：请求体不带触发产品，成功后写新编号缓存并替换地址栏进新版本详情', async () => {
    const harness = await mountReplace()
    await changeTerms(harness.page)
    await harness.page.get('form').trigger('submit')
    await flushPromises()
    expect(harness.replaceGiftRule).toHaveBeenCalledWith('31', {
      rewardGymCardProductId: '13', rewardQuantity: 3, activationPolicy: 'append',
    })
    expect(harness.router.currentRoute.value.path).toBe('/admin/gift-rules/33')
    expect(harness.queryClient.getQueryData(['gift-rules', '4', 'detail', '33'])).toMatchObject({ id: '33', version: 3 })
  })

  it('409 只能替换最新版本：表单保留，顶部显示后端原句', async () => {
    const harness = await mountReplace({ replaceGiftRule: vi.fn().mockRejectedValue(failure(409, '只能替换最新版本的赠卡规则')) })
    await changeTerms(harness.page)
    await harness.page.get('form').trigger('submit')
    await flushPromises()
    expect(harness.page.text()).toContain('只能替换最新版本的赠卡规则')
    expect(harness.page.get('.btn-primary').text()).toBe('替换出新版本')
  })

  it('503 verify 带回填编号：自动按编号核对，条款一致进「新版本已建立」面板', async () => {
    const harness = await mountReplace({
      replaceGiftRule: vi.fn().mockRejectedValue(failure(503, '请求结果尚未确认，请查询原请求', 'verify', '33')),
      getGiftRule: vi.fn().mockResolvedValueOnce(RULE).mockResolvedValue(NEW_VERSION),
    })
    await changeTerms(harness.page)
    await harness.page.get('form').trigger('submit')
    await flushPromises()
    // 编号核对本身只读：之后本页详情查询因缓存失效在后台重读旧编号，不影响面板结论。
    expect(harness.getGiftRule).toHaveBeenCalledWith('33')
    expect(harness.page.text()).toContain('新版本已建立')
    expect(harness.page.text()).toContain('这次替换已确认建立新版本')
    expect(harness.page.get('.btn-primary').text()).toBe('查看该版本')
  })

  it('503 verify 带编号后的自动核对读取失败：面板说明暂时无法查询，「再查一次」与「返回修改」可以点', async () => {
    const harness = await mountReplace({
      replaceGiftRule: vi.fn().mockRejectedValue(failure(503, '请求结果尚未确认，请查询原请求', 'verify', '33')),
      getGiftRule: vi.fn().mockResolvedValueOnce(RULE).mockRejectedValue(failure(503, '服务暂时不可用')),
    })
    await changeTerms(harness.page)
    await harness.page.get('form').trigger('submit')
    await flushPromises()
    expect(harness.getGiftRule).toHaveBeenCalledWith('33')
    expect(harness.page.text()).toContain('替换结果待核实')
    expect(harness.page.text()).toContain('暂时无法查询，请稍后再试。')
    const retry = harness.page.findAll('button').find(button => button.text() === '再查一次')!
    const back = harness.page.findAll('button').find(button => button.text() === '返回修改')!
    expect((retry.element as HTMLButtonElement).disabled).toBe(false)
    expect((back.element as HTMLButtonElement).disabled).toBe(false)
  })

  it('图例按当前版本的启用状态取文案：启用中提示停用旧版并建立启用的新版，已停用提示新版保持停用', async () => {
    const active = await mountReplace()
    expect(active.page.text()).toContain('替换会停用当前版本并建立启用的新版本 3')
    const inactive = await mountReplace({ getGiftRule: vi.fn().mockResolvedValue({ ...RULE, isActive: false }) })
    expect(inactive.page.text()).toContain('替换会建立停用的新版本 3，启用状态与当前版本相同')
  })

  it('已有资料后的刷新失败保留表单与已填内容，上方给出刷新失败提示与重试', async () => {
    const getGiftRule = vi.fn().mockResolvedValueOnce(RULE).mockRejectedValueOnce(failure(503, '服务暂时不可用'))
    const harness = await mountReplace({ getGiftRule })
    await changeTerms(harness.page)
    await harness.queryClient.invalidateQueries({ queryKey: ['gift-rules', '4', 'detail', '31'] })
    await flushPromises()
    expect(harness.page.text()).toContain('赠卡规则详情刷新失败')
    expect((harness.page.get('#gift-quantity').element as HTMLInputElement).value).toBe('3')
    expect(harness.page.get('.btn-primary').text()).toBe('替换出新版本')
    expect(harness.page.findAll('button').map(button => button.text())).toContain('重试')
  })

  it('无编号的未知结果：「再查一次」按课包查最新版本——仍是原版本提示可返回修改重发', async () => {
    const harness = await mountReplace({ replaceGiftRule: vi.fn().mockRejectedValue(failure(null, '网络中断')) })
    await changeTerms(harness.page)
    await harness.page.get('form').trigger('submit')
    await flushPromises()
    expect(harness.page.text()).toContain('替换结果待核实')

    await harness.page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(harness.listGiftRules).toHaveBeenLastCalledWith({ page: 1, pageSize: 100, triggerProductId: '21' })
    expect(harness.page.text()).toContain('上次替换没有建立新版本')
  })

  it('按课包核对查到条款一致的新版本与条款不同的新版本各给对应面板', async () => {
    const found = await mountReplace({
      replaceGiftRule: vi.fn().mockRejectedValue(failure(null, '网络中断')),
      listGiftRules: vi.fn().mockResolvedValue(rulePage([RULE, NEW_VERSION])),
    })
    await changeTerms(found.page)
    await found.page.get('form').trigger('submit')
    await found.page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(found.page.text()).toContain('查到条款一致的新版本')
    expect(found.page.get('.btn-primary').text()).toBe('查看该版本')

    const conflict = await mountReplace({
      replaceGiftRule: vi.fn().mockRejectedValue(failure(null, '网络中断')),
      listGiftRules: vi.fn().mockResolvedValue(rulePage([RULE, { ...NEW_VERSION, rewardQuantity: 5 }])),
    })
    await changeTerms(conflict.page)
    await conflict.page.get('form').trigger('submit')
    await conflict.page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(conflict.page.text()).toContain('最新版本的条款与这次提交不一致')
  })

  it('404 详情缺失显示「没有找到这条赠卡规则」；脏表单的离开确认在确认后放行', async () => {
    const missing = await mountReplace({ getGiftRule: vi.fn().mockRejectedValue(failure(404, '赠卡规则不存在')) })
    expect(missing.page.text()).toContain('没有找到这条赠卡规则')

    // 改动后的离开先确认：导航停在守卫上等用户决定，确认「放弃」后才完成跳转。
    const harness = await mountReplace()
    await changeTerms(harness.page)
    const leaving = harness.router.push('/admin/gift-rules/31')
    await flushPromises()
    expect(harness.page.find('.dialog').exists()).toBe(true)
    await harness.page.findAll('.dialog button').find(button => button.text() === '放弃')!.trigger('click')
    await leaving
    await flushPromises()
    expect(harness.router.currentRoute.value.path).toBe('/admin/gift-rules/31')
  })
})
