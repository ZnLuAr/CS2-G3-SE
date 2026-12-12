import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createMemoryHistory, createRouter } from 'vue-router'
import GiftRuleCreatePage from '../../src/features/products/gift-rules/pages/GiftRuleCreatePage.vue'
import { appContextKey } from '../../src/app/context'
import { giftRulesApiKey, type GiftRuleView } from '../../src/features/products/gift-rules/api'
import { productsApiKey, type DurationGymCardProductView, type GymCardProductView, type LessonPackageProductView, type VisitGymCardProductView } from '../../src/features/products/api'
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
  rewardQuantity: 1, activationPolicy: 'immediate', version: 1, isActive: true,
  createdAt: TS, updatedAt: TS,
}

const DURATION: DurationGymCardProductView = {
  kind: 'duration', id: '12', name: '30 天期限卡', price: '399.00', validDays: 30,
  startPolicy: 'immediate', isSaleEnabled: true, isGiftEnabled: true, createdAt: TS, updatedAt: TS,
}
const VISIT: VisitGymCardProductView = {
  kind: 'visit', id: '13', name: '30 次入场卡', price: '599.00', totalEntries: 30,
  isSaleEnabled: true, createdAt: TS, updatedAt: TS,
}
const DURATION_OFF: DurationGymCardProductView = {
  ...DURATION, id: '14', name: '90 天期限卡', isGiftEnabled: false,
}
const PACKAGE: LessonPackageProductView = {
  id: '21', name: '10 节私教课包', price: '2999.00', lessonCredits: 10, validDays: null,
  isSaleEnabled: true, createdAt: TS, updatedAt: TS,
}
const PACKAGE_OFF: LessonPackageProductView = {
  ...PACKAGE, id: '22', name: '20 节私教课包', isSaleEnabled: false,
}

function gymPage(items: GymCardProductView[], total = items.length): Page<GymCardProductView> {
  return { items, total, page: 1, pageSize: 100 }
}

function packagePage(items: LessonPackageProductView[], total = items.length): Page<LessonPackageProductView> {
  return { items, total, page: 1, pageSize: 100 }
}

function rulePage(items: GiftRuleView[], total = items.length): Page<GiftRuleView> {
  return { items, total, page: 1, pageSize: 100 }
}

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', recordId: string | null = null, fields?: string[]) {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId, fields }, status)
}

interface Harness {
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  createGiftRule: ReturnType<typeof vi.fn>
  getGiftRule: ReturnType<typeof vi.fn>
  listGiftRules: ReturnType<typeof vi.fn>
}

async function mountCreate(options: {
  createGiftRule?: ReturnType<typeof vi.fn>
  getGiftRule?: ReturnType<typeof vi.fn>
  listGiftRules?: ReturnType<typeof vi.fn>
} = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/gift-rules/new', component: GiftRuleCreatePage },
      { path: '/admin/gift-rules', component: { template: '<div>规则列表</div>' } },
      { path: '/admin/gift-rules/:ruleId', component: { template: '<div>规则详情 {{ $route.params.ruleId }}</div>' } },
    ],
  })
  router.push('/admin/gift-rules/new')
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const createGiftRule = options.createGiftRule ?? vi.fn().mockResolvedValue(RULE)
  const getGiftRule = options.getGiftRule ?? vi.fn().mockResolvedValue(RULE)
  const listGiftRules = options.listGiftRules ?? vi.fn().mockResolvedValue(rulePage([]))
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [giftRulesApiKey as symbol]: { createGiftRule, getGiftRule, listGiftRules } as unknown as never,
        [productsApiKey as symbol]: {
          listGymCardProducts: vi.fn().mockResolvedValue(gymPage([DURATION, VISIT, DURATION_OFF])),
          listLessonPackageProducts: vi.fn().mockResolvedValue(packagePage([PACKAGE, PACKAGE_OFF])),
        } as unknown as never,
        [appContextKey as symbol]: { auth: { actor: ADMIN }, fatalMessage: { value: null } },
      },
    },
  })
  await flushPromises()
  return { page: wrapper.findComponent(GiftRuleCreatePage), router, queryClient, createGiftRule, getGiftRule, listGiftRules }
}

/** 选触发课包（第一行）与奖励期限卡（第一行），可选改数量与策略。 */
async function fillForm(page: VueWrapper, options: { quantity?: string; policy?: 'immediate' | 'append' } = {}): Promise<void> {
  await page.findAll('input[name="gift-trigger-options"]')[0]!.trigger('change')
  await page.findAll('input[name="gift-reward-options"]')[0]!.trigger('change')
  if (options.policy === 'append') {
    await page.get('.gift-policy input[value="append"]').trigger('change')
    if (options.quantity !== undefined) await page.get('#gift-quantity').setValue(options.quantity)
  }
  await flushPromises()
}

describe('赠卡规则新建页（模拟响应）', () => {
  it('空表单：默认立即生效、数量固定 1 且禁用；两个产品都没选时提交不发请求，行内提示各归其位', async () => {
    const harness = await mountCreate()
    const quantity = harness.page.get('#gift-quantity')
    expect((quantity.element as HTMLInputElement).value).toBe('1')
    expect((quantity.element as HTMLInputElement).disabled).toBe(true)
    expect(harness.page.get('.btn-primary').text()).toBe('创建规则')

    await harness.page.get('form').trigger('submit')
    await flushPromises()
    expect(harness.createGiftRule).not.toHaveBeenCalled()
    expect(harness.page.get('#gift-trigger-error').text()).toBe('请选择触发课包产品。')
    expect(harness.page.get('#gift-reward-error').text()).toBe('请选择奖励期限卡产品。')
  })

  it('候选列表：奖励侧只列期限卡（次卡不出现）且已停赠的禁选；触发侧已停售的课包禁选', async () => {
    const { page } = await mountCreate()
    const triggerRows = page.findAll('input[name="gift-trigger-options"]')
    expect(triggerRows).toHaveLength(2)
    expect((triggerRows[1]!.element as HTMLInputElement).disabled).toBe(true)

    const rewardRows = page.findAll('input[name="gift-reward-options"]')
    expect(rewardRows).toHaveLength(2)
    expect(page.text()).not.toContain('30 次入场卡')
    expect((rewardRows[1]!.element as HTMLInputElement).disabled).toBe(true)
    expect(rewardRows[1]!.element!.closest('.gift-picker__row')!.textContent).toContain('已停赠')
  })

  it('切到顺序接续后数量可编辑；数量不合法时提交仍不发请求并给行内提示', async () => {
    const harness = await mountCreate()
    await harness.page.get('.gift-policy input[value="append"]').trigger('change')
    await flushPromises()
    expect((harness.page.get('#gift-quantity').element as HTMLInputElement).disabled).toBe(false)

    await fillForm(harness.page, { policy: 'append', quantity: '0' })
    await harness.page.get('form').trigger('submit')
    await flushPromises()
    expect(harness.createGiftRule).not.toHaveBeenCalled()
    expect(harness.page.get('#gift-quantity-error').text()).toBe('奖励数量必须是 1 以上的整数。')

    // 切回立即生效：数量自动回 1 并再次禁用。
    await harness.page.get('.gift-policy input[value="immediate"]').trigger('change')
    await flushPromises()
    expect((harness.page.get('#gift-quantity').element as HTMLInputElement).value).toBe('1')
    expect((harness.page.get('#gift-quantity').element as HTMLInputElement).disabled).toBe(true)
  })

  it('填好提交：按表单值调用创建接口，成功后写缓存并替换地址栏进详情', async () => {
    const harness = await mountCreate()
    await fillForm(harness.page, { policy: 'append', quantity: '3' })
    await harness.page.get('form').trigger('submit')
    await flushPromises()
    expect(harness.createGiftRule).toHaveBeenCalledWith({
      triggerProductId: '21', rewardGymCardProductId: '12', rewardQuantity: 3, activationPolicy: 'append',
    })
    expect(harness.router.currentRoute.value.path).toBe('/admin/gift-rules/31')
    expect(harness.queryClient.getQueryData(['gift-rules', '4', 'detail', '31'])).toMatchObject({ id: '31' })
  })

  it('409 已存在版本与 422 字段错误：表单保留可编辑，前者在顶部显示后端原句，后者落在行内', async () => {
    const conflict = await mountCreate({ createGiftRule: vi.fn().mockRejectedValue(failure(409, '该课包产品已存在赠卡规则版本，请使用替换功能')) })
    await fillForm(conflict.page)
    await conflict.page.get('form').trigger('submit')
    await flushPromises()
    expect(conflict.page.text()).toContain('该课包产品已存在赠卡规则版本，请使用替换功能')
    expect(conflict.page.get('form').text()).toContain('创建规则')

    const invalid = await mountCreate({ createGiftRule: vi.fn().mockRejectedValue(failure(422, '激活策略为立即生效时奖励数量必须为 1', 'continue', null, ['rewardQuantity'])) })
    await fillForm(invalid.page)
    await invalid.page.get('form').trigger('submit')
    await flushPromises()
    expect(invalid.page.get('#gift-quantity-error').text()).toContain('立即生效')
    // 字段都对得上输入框时不再在表单顶部重复显示。
    expect(invalid.page.find('.form .notice--err').exists()).toBe(false)
  })

  it('503 verify 带回填编号：自动按编号重读详情核对，条款一致进「已创建」面板', async () => {
    const harness = await mountCreate({
      createGiftRule: vi.fn().mockRejectedValue(failure(503, '请求结果尚未确认，请查询原请求', 'verify', '31')),
      getGiftRule: vi.fn().mockResolvedValue(RULE),
    })
    await fillForm(harness.page)
    await harness.page.get('form').trigger('submit')
    await flushPromises()
    expect(harness.getGiftRule).toHaveBeenCalledWith('31')
    expect(harness.page.text()).toContain('赠卡规则已创建')
    expect(harness.page.text()).toContain('这次提交已确认创建赠卡规则')
    expect(harness.page.get('.btn-primary').text()).toBe('查看该规则')
  })

  it('503 verify 的编号读回条款不一致：进「编号对应条款不一致」面板', async () => {
    const harness = await mountCreate({
      createGiftRule: vi.fn().mockRejectedValue(failure(503, '请求结果尚未确认，请查询原请求', 'verify', '31')),
      getGiftRule: vi.fn().mockResolvedValue({ ...RULE, rewardGymCardProductId: '14', rewardQuantity: 2 }),
    })
    await fillForm(harness.page)
    await harness.page.get('form').trigger('submit')
    await flushPromises()
    expect(harness.page.text()).toContain('编号对应的规则条款与这次提交不一致')
  })

  it('503 verify 带编号后的自动核对读取失败：面板说明暂时无法查询，「再查一次」与「返回修改」可以点', async () => {
    const harness = await mountCreate({
      createGiftRule: vi.fn().mockRejectedValue(failure(503, '请求结果尚未确认，请查询原请求', 'verify', '31')),
      getGiftRule: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用')),
    })
    await fillForm(harness.page)
    await harness.page.get('form').trigger('submit')
    await flushPromises()
    expect(harness.getGiftRule).toHaveBeenCalledWith('31')
    expect(harness.page.text()).toContain('创建结果待核实')
    expect(harness.page.text()).toContain('暂时无法查询，请稍后再试。')
    const retry = harness.page.findAll('button').find(button => button.text() === '再查一次')!
    const back = harness.page.findAll('button').find(button => button.text() === '返回修改')!
    expect((retry.element as HTMLButtonElement).disabled).toBe(false)
    expect((back.element as HTMLButtonElement).disabled).toBe(false)
  })

  it('无编号的未知结果：停面板；「再查一次」按触发课包查列表——没有规则提示可返回修改重发', async () => {
    const harness = await mountCreate({ createGiftRule: vi.fn().mockRejectedValue(failure(null, '网络中断')) })
    await fillForm(harness.page)
    await harness.page.get('form').trigger('submit')
    await flushPromises()
    expect(harness.page.text()).toContain('创建结果待核实')
    expect(harness.getGiftRule).not.toHaveBeenCalled()

    await harness.page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(harness.listGiftRules).toHaveBeenLastCalledWith({ page: 1, pageSize: 100, triggerProductId: '21' })
    expect(harness.page.text()).toContain('这个课包还没有赠卡规则')

    // 返回修改：面板退出，表单保留可再次提交。
    await harness.page.findAll('button').find(button => button.text() === '返回修改')!.trigger('click')
    await flushPromises()
    expect(harness.page.get('.btn-primary').text()).toBe('创建规则')
  })

  it('按触发课包核对查到条款一致与不一致的规则各给对应面板', async () => {
    const found = await mountCreate({
      createGiftRule: vi.fn().mockRejectedValue(failure(null, '网络中断')),
      listGiftRules: vi.fn().mockResolvedValue(rulePage([RULE])),
    })
    await fillForm(found.page)
    await found.page.get('form').trigger('submit')
    await found.page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(found.page.text()).toContain('查到一条条款一致的赠卡规则')
    expect(found.page.text()).toContain('无法区分它是这次提交建立的')

    const conflict = await mountCreate({
      createGiftRule: vi.fn().mockRejectedValue(failure(null, '网络中断')),
      listGiftRules: vi.fn().mockResolvedValue(rulePage([{ ...RULE, rewardQuantity: 5 }])),
    })
    await fillForm(conflict.page)
    await conflict.page.get('form').trigger('submit')
    await conflict.page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(conflict.page.text()).toContain('查到条款不同的赠卡规则')
  })
})
