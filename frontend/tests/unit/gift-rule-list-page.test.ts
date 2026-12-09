import { afterEach, describe, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createMemoryHistory, createRouter } from 'vue-router'
import GiftRuleListPage from '../../src/features/products/gift-rules/pages/GiftRuleListPage.vue'
import { appContextKey } from '../../src/app/context'
import { giftRulesApiKey, type GiftRuleView } from '../../src/features/products/gift-rules/api'
import { productsApiKey, type DurationGymCardProductView, type GymCardProductView, type LessonPackageProductView } from '../../src/features/products/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor, Page } from '../../src/shared/api/types'

// 用例结束卸载页面，避免路由守卫与查询串到后面的用例。
enableAutoUnmount(afterEach)

const TS = '2026-12-01T02:00:00Z'
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }

const RULE: GiftRuleView = {
  id: '31', triggerProductId: '21', rewardGymCardProductId: '12',
  rewardQuantity: 1, activationPolicy: 'immediate', version: 1, isActive: true,
  createdAt: TS, updatedAt: TS,
}
const RULE_V2: GiftRuleView = {
  ...RULE, id: '32', rewardGymCardProductId: '13', rewardQuantity: 3,
  activationPolicy: 'append', version: 2, isActive: false,
}

const DURATION: DurationGymCardProductView = {
  kind: 'duration', id: '12', name: '30 天期限卡', price: '399.00', validDays: 30,
  startPolicy: 'immediate', isSaleEnabled: true, isGiftEnabled: true, createdAt: TS, updatedAt: TS,
}
const PACKAGE: LessonPackageProductView = {
  id: '21', name: '10 节私教课包', price: '2999.00', lessonCredits: 10, validDays: null,
  isSaleEnabled: true, createdAt: TS, updatedAt: TS,
}

function rulePage(items: GiftRuleView[], total = items.length): Page<GiftRuleView> {
  return { items, total, page: 1, pageSize: 20 }
}

function gymPage(items: GymCardProductView[], total = items.length): Page<GymCardProductView> {
  return { items, total, page: 1, pageSize: 100 }
}

function packagePage(items: LessonPackageProductView[], total = items.length): Page<LessonPackageProductView> {
  return { items, total, page: 1, pageSize: 100 }
}

function failure(status: number, message: string): ApiError {
  return new ApiError({ message, action: 'continue', errorType: 'HttpError', requestId: null, recordId: null }, status)
}

interface Harness {
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  listGiftRules: ReturnType<typeof vi.fn>
  listGymCardProducts: ReturnType<typeof vi.fn>
  listLessonPackageProducts: ReturnType<typeof vi.fn>
}

async function mountList(options: {
  url?: string
  listGiftRules?: ReturnType<typeof vi.fn>
  listGymCardProducts?: ReturnType<typeof vi.fn>
  listLessonPackageProducts?: ReturnType<typeof vi.fn>
} = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/gift-rules', component: GiftRuleListPage },
      { path: '/admin/gift-rules/new', component: { template: '<div>新建规则</div>' } },
      { path: '/admin/gift-rules/:ruleId', component: { template: '<div>规则详情 {{ $route.params.ruleId }}</div>' } },
      { path: '/admin/products/lesson-package/:productId', component: { template: '<div>课包详情</div>' } },
      { path: '/admin/products/gym-card/:productId', component: { template: '<div>卡详情</div>' } },
      { path: '/admin/members', component: { template: '<div>会员管理</div>' } },
    ],
  })
  router.push(options.url ?? '/admin/gift-rules')
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const listGiftRules = options.listGiftRules ?? vi.fn().mockResolvedValue(rulePage([RULE, RULE_V2]))
  const listGymCardProducts = options.listGymCardProducts ?? vi.fn().mockResolvedValue(gymPage([DURATION]))
  const listLessonPackageProducts = options.listLessonPackageProducts ?? vi.fn().mockResolvedValue(packagePage([PACKAGE]))
  const wrapper = mount(GiftRuleListPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [giftRulesApiKey as symbol]: { listGiftRules } as unknown as never,
        [productsApiKey as symbol]: { listGymCardProducts, listLessonPackageProducts } as unknown as never,
        [appContextKey as symbol]: { auth: { actor: ADMIN }, fatalMessage: { value: null } },
      },
    },
  })
  await flushPromises()
  return { page: wrapper.findComponent(GiftRuleListPage), router, listGiftRules, listGymCardProducts, listLessonPackageProducts }
}

describe('赠卡规则列表页（模拟响应）', () => {
  it('首次加载后渲染各版本一行：产品名称从产品目录聚合并链接产品详情，奖励、版本与状态成列', async () => {
    const { page } = await mountList()
    const rows = page.findAll('tbody tr').map(row => row.text())
    expect(rows).toHaveLength(2)
    expect(rows[0]).toContain('10 节私教课包')
    expect(rows[0]).toContain('30 天期限卡')
    expect(rows[0]).toContain('1 张 · 立即生效')
    expect(rows[0]).toContain('启用中')
    expect(rows[1]).toContain('2')
    expect(rows[1]).toContain('3 张 · 顺序接续')
    expect(rows[1]).toContain('已停用')
    const hrefs = page.findAll('tbody a').map(a => a.attributes('href'))
    expect(hrefs).toContain('/admin/products/lesson-package/21')
    expect(hrefs).toContain('/admin/products/gym-card/12')
    expect(page.get('.filters a.btn-primary').attributes('href')).toBe('/admin/gift-rules/new')
    // 工具行只有「新建规则」一个主按钮。
    expect(page.findAll('.btn-primary')).toHaveLength(1)
  })

  it('目录未收录或聚合失败时直接显示编号，不阻塞列表', async () => {
    const { page } = await mountList({ listGymCardProducts: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用')) })
    const rows = page.findAll('tbody tr').map(row => row.text())
    expect(rows[0]).toContain('编号 12')
    expect(page.text()).toContain('暂时无法聚合，先显示编号')
  })

  it('两个编号筛选是草稿：回车才应用并写进地址栏，页码回 1；未填写的筛选不发送', async () => {
    const harness = await mountList()
    expect(harness.listGiftRules).toHaveBeenCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))

    await harness.page.get('input[aria-label="触发产品编号"]').setValue('21')
    await harness.page.get('input[aria-label="触发产品编号"]').trigger('keyup.enter')
    await flushPromises()
    expect(harness.router.currentRoute.value.query).toEqual({ triggerProductId: '21' })
    expect(harness.listGiftRules).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, triggerProductId: '21' }, expect.any(AbortSignal))

    await harness.page.get('input[aria-label="奖励产品编号"]').setValue('13')
    await harness.page.findAll('button').find(button => button.text() === '查询')!.trigger('click')
    await flushPromises()
    expect(harness.router.currentRoute.value.query).toEqual({ triggerProductId: '21', rewardGymCardProductId: '13' })
    expect(harness.listGiftRules).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, triggerProductId: '21', rewardGymCardProductId: '13' }, expect.any(AbortSignal))
  })

  it('编号草稿不合法时显示提示且不写入地址栏；清除筛选还原', async () => {
    const harness = await mountList({ url: '/admin/gift-rules?triggerProductId=21' })
    await harness.page.get('input[aria-label="触发产品编号"]').setValue('012')
    await harness.page.get('input[aria-label="触发产品编号"]').trigger('keyup.enter')
    await flushPromises()
    expect(harness.page.get('.gift-filter-error').text()).toContain('产品编号应是不以 0 开头的正整数')
    expect(harness.router.currentRoute.value.query).toEqual({ triggerProductId: '21' })

    await harness.page.findAll('button').find(button => button.text() === '清除筛选')!.trigger('click')
    await flushPromises()
    expect(harness.router.currentRoute.value.query).toEqual({})
    expect((harness.page.get('input[aria-label="触发产品编号"]').element as HTMLInputElement).value).toBe('')
  })

  it('启用状态下拉立即生效；地址栏无效参数回落默认值；翻页与每页条数写进地址栏', async () => {
    // 总数给到 60，让每页 50 条时出现第 2 页按钮；两页都返回条目，不触发越界守卫。
    const listGiftRules = vi.fn().mockImplementation((query: { page: number; pageSize: number }) =>
      Promise.resolve({ items: [RULE, RULE_V2], total: 60, page: query.page, pageSize: query.pageSize }))
    const harness = await mountList({ url: '/admin/gift-rules?page=abc&pageSize=50&isActive=maybe', listGiftRules })
    // page 与 isActive 非法回落默认值；pageSize 合法保留。
    expect(harness.listGiftRules).toHaveBeenCalledWith({ page: 1, pageSize: 50 }, expect.any(AbortSignal))

    await harness.page.get('select[aria-label="启用状态"]').setValue('false')
    await flushPromises()
    expect(harness.router.currentRoute.value.query).toEqual({ pageSize: '50', isActive: 'false' })
    expect(harness.listGiftRules).toHaveBeenLastCalledWith({ page: 1, pageSize: 50, isActive: false }, expect.any(AbortSignal))

    await harness.page.findAll('.pager .pages button').find(button => button.text() === '2')!.trigger('click')
    await flushPromises()
    expect(harness.router.currentRoute.value.query).toEqual({ page: '2', pageSize: '50', isActive: 'false' })
    expect(harness.listGiftRules).toHaveBeenLastCalledWith({ page: 2, pageSize: 50, isActive: false }, expect.any(AbortSignal))

    await harness.page.get('select[aria-label="每页条数"]').setValue('100')
    await flushPromises()
    expect(harness.router.currentRoute.value.query).toEqual({ pageSize: '100', isActive: 'false' })
    expect(harness.listGiftRules).toHaveBeenLastCalledWith({ page: 1, pageSize: 100, isActive: false }, expect.any(AbortSignal))
  })

  it('地址栏页码越界拿到空页时回到第 1 页，不停在「还没有赠卡规则」的空态', async () => {
    const listGiftRules = vi.fn().mockImplementation((query: { page: number; pageSize: number }) =>
      Promise.resolve(query.page >= 2
        ? { items: [], total: 2, page: query.page, pageSize: query.pageSize }
        : rulePage([RULE, RULE_V2])))
    const harness = await mountList({ url: '/admin/gift-rules?page=2', listGiftRules })
    await flushPromises()
    expect(harness.router.currentRoute.value.query).toEqual({})
    expect(harness.page.findAll('tbody tr')).toHaveLength(2)
  })

  it('空库提示用工具行新建；带筛选无结果提供清除筛选；403 只对管理员开放且无重试', async () => {
    const empty = await mountList({ listGiftRules: vi.fn().mockResolvedValue(rulePage([], 0)) })
    expect(empty.page.text()).toContain('还没有赠卡规则')
    expect(empty.page.get('.filters a.btn-primary').text()).toBe('新建规则')

    const noMatch = await mountList({ url: '/admin/gift-rules?triggerProductId=99', listGiftRules: vi.fn().mockResolvedValue(rulePage([], 0)) })
    expect(noMatch.page.text()).toContain('没有符合条件的赠卡规则')
    expect(noMatch.page.findAll('button').map(button => button.text())).toContain('清除筛选')

    const forbidden = await mountList({ listGiftRules: vi.fn().mockRejectedValue(failure(403, '当前角色不能查询赠卡规则')) })
    expect(forbidden.page.text()).toContain('没有权限查看赠卡规则')
    expect(forbidden.page.findAll('button').map(button => button.text())).not.toContain('重试')
    expect(forbidden.page.get('a.btn-secondary').attributes('href')).toBe('/admin/members')
  })

  it('首次加载失败可重试；列表响应形状不对按失败处理', async () => {
    const listGiftRules = vi.fn()
      .mockImplementationOnce(() => Promise.reject(failure(503, '服务暂时不可用')))
      .mockResolvedValueOnce({ items: [RULE, { ...RULE, id: 0 }], total: 2, page: 1, pageSize: 20 })
      .mockResolvedValueOnce(rulePage([RULE]))
    const harness = await mountList({ listGiftRules })
    expect(harness.page.text()).toContain('赠卡规则列表加载失败')

    await harness.page.findAll('button').find(button => button.text() === '重试')!.trigger('click')
    await flushPromises()
    // 元素形状守卫拒绝带杂质字段的响应，仍显示失败。
    expect(harness.page.text()).toContain('赠卡规则列表加载失败')

    await harness.page.findAll('button').find(button => button.text() === '重试')!.trigger('click')
    await flushPromises()
    expect(harness.page.text()).toContain('10 节私教课包')
  })
})
