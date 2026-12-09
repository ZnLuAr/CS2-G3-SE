import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createMemoryHistory, createRouter } from 'vue-router'
import ProductListPage from '../../src/features/products/pages/ProductListPage.vue'
import { appContextKey } from '../../src/app/context'
import {
  productsApiKey,
  type DurationGymCardProductView, type GymCardProductView, type LessonPackageProductView,
} from '../../src/features/products/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor, Page } from '../../src/shared/api/types'

const TS = '2026-12-01T02:00:00Z'
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }
type VisitGymCard = Extract<GymCardProductView, { kind: 'visit' }>

const DURATION: DurationGymCardProductView = {
  kind: 'duration', id: '12', name: '30 天期限卡', price: '399.00', validDays: 30,
  startPolicy: 'immediate', isSaleEnabled: true, isGiftEnabled: true, createdAt: TS, updatedAt: TS,
}
const VISIT: VisitGymCard = {
  kind: 'visit', id: '13', name: '30 次入场卡', price: '599.00', totalEntries: 30,
  isSaleEnabled: false, createdAt: TS, updatedAt: TS,
}
const PACKAGE: LessonPackageProductView = {
  id: '21', name: '10 节私教课包', price: '2999.00', lessonCredits: 10, validDays: null,
  isSaleEnabled: true, createdAt: TS, updatedAt: TS,
}

function gymPage(items: GymCardProductView[], total = items.length): Page<GymCardProductView> {
  return { items, total, page: 1, pageSize: 20 }
}

function packagePage(items: LessonPackageProductView[], total = items.length): Page<LessonPackageProductView> {
  return { items, total, page: 1, pageSize: 20 }
}

function failure(status: number, message: string): ApiError {
  return new ApiError({ message, action: 'continue', errorType: 'HttpError', requestId: null, recordId: null }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  listGymCardProducts: ReturnType<typeof vi.fn>
  listLessonPackageProducts: ReturnType<typeof vi.fn>
}

async function mountList(
  url = '/admin/products',
  listGymCardProducts: ReturnType<typeof vi.fn> = vi.fn().mockResolvedValue(gymPage([DURATION, VISIT])),
  listLessonPackageProducts: ReturnType<typeof vi.fn> = vi.fn().mockResolvedValue(packagePage([PACKAGE])),
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/products', component: ProductListPage },
      { path: '/admin/products/new', component: { template: '<div>新建产品</div>' } },
      { path: '/admin/products/gym-card/:productId', component: { template: '<div>卡详情</div>' } },
      { path: '/admin/products/lesson-package/:productId', component: { template: '<div>课包详情</div>' } },
      { path: '/admin/members', component: { template: '<div>会员管理</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  const wrapper = mount(ProductListPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [productsApiKey as symbol]: { listGymCardProducts, listLessonPackageProducts } as unknown as never,
        [appContextKey as symbol]: { auth: { actor: ADMIN }, fatalMessage: { value: null } },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, listGymCardProducts, listLessonPackageProducts }
}

describe('产品列表页（模拟响应）', () => {
  it('首次加载显示加载反馈，随后渲染种类徽标、价格、条款与销售状态，记分牌合计产品数', async () => {
    let resolve!: (value: ReturnType<typeof gymPage>) => void
    const pending = new Promise<ReturnType<typeof gymPage>>(done => { resolve = done })
    const { wrapper } = await mountList('/admin/products', vi.fn().mockReturnValue(pending))
    expect(wrapper.get('[role="status"]').text()).toBe('正在加载产品…')

    resolve(gymPage([DURATION, VISIT]))
    await flushPromises()
    const rows = wrapper.findAll('tbody tr').map(row => row.text())
    expect(rows[0]).toContain('30 天期限卡')
    expect(rows[0]).toContain('期限卡')
    expect(rows[0]).toContain('399.00')
    expect(rows[0]).toContain('有效 30 天 · 立即生效')
    expect(rows[0]).toContain('销售中')
    expect(rows[1]).toContain('次卡')
    expect(rows[1]).toContain('30 次入场')
    expect(rows[1]).toContain('已停售')
    expect(wrapper.text()).toContain('2 个产品')
    expect(wrapper.text()).toContain('停售的产品不再出现在可销售产品里；已售出的卡和课包不受影响。')
  })

  it('行里没有单独的详情按钮：名称链接与整行点击都是详情入口，按行的种类带类别段', async () => {
    const { wrapper } = await mountList()
    const links = wrapper.findAll('tbody a').map(a => a.attributes('href'))
    expect(links).toContain('/admin/products/gym-card/12')
    expect(links).toContain('/admin/products/gym-card/13')
    // 每行只有名称一个链接，没有「详情」按钮列。
    expect(wrapper.findAll('tbody a').length).toBe(2)
    expect(wrapper.findAll('tbody button').length).toBe(0)
    expect(wrapper.findAll('td.c-actions').length).toBe(0)
    expect(wrapper.get('.filters a.btn-primary').attributes('href')).toBe('/admin/products/new')

    // 点整行同样进入详情。
    await wrapper.findAll('tbody tr')[0]!.trigger('click')
    await flushPromises()
  })

  it('类别分段切换调用对应域的接口，页码回 1，关键词保留并写进地址栏', async () => {
    const harness = await mountList('/admin/products?page=3&keyword=卡')
    expect(harness.listGymCardProducts).toHaveBeenLastCalledWith({ page: 3, pageSize: 20, keyword: '卡' }, expect.any(AbortSignal))
    expect(harness.listLessonPackageProducts).not.toHaveBeenCalled()

    await harness.wrapper.findAll('.product-type-seg .seg button')[1]!.trigger('click')
    await flushPromises()
    expect(harness.router.currentRoute.value.query).toEqual({ type: 'lesson-package', keyword: '卡' })
    expect(harness.listLessonPackageProducts).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, keyword: '卡' }, expect.any(AbortSignal))

    // 切回健身房卡：地址栏不再带 type。
    await harness.wrapper.findAll('.product-type-seg .seg button')[0]!.trigger('click')
    await flushPromises()
    expect(harness.router.currentRoute.value.query).toEqual({ keyword: '卡' })
  })

  it('关键词是草稿：回车或「查询」才应用；销售状态下拉立即生效；清除筛选还原地址栏', async () => {
    const harness = await mountList()
    const wrapper = harness.wrapper
    await wrapper.get('input[aria-label="产品名称"]').setValue('  期限卡  ')
    await wrapper.get('input[aria-label="产品名称"]').trigger('keyup.enter')
    await flushPromises()
    expect(harness.router.currentRoute.value.query).toEqual({ keyword: '期限卡' })
    expect(harness.listGymCardProducts).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, keyword: '期限卡' }, expect.any(AbortSignal))

    await wrapper.get('select[aria-label="销售状态"]').setValue('false')
    await flushPromises()
    expect(harness.router.currentRoute.value.query).toEqual({ keyword: '期限卡', isActive: 'false' })
    expect(harness.listGymCardProducts).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, keyword: '期限卡', isActive: false }, expect.any(AbortSignal))

    await wrapper.findAll('button').find(button => button.text() === '清除筛选')!.trigger('click')
    await flushPromises()
    expect(harness.router.currentRoute.value.query).toEqual({})
    expect((wrapper.get('input[aria-label="产品名称"]').element as HTMLInputElement).value).toBe('')
  })

  it('空库提示用工具行新建；空状态里没有新建入口，工具行的主按钮仍在；带筛选无结果提供清除筛选', async () => {
    const empty = await mountList('/admin/products', vi.fn().mockResolvedValue(gymPage([], 0)))
    expect(empty.wrapper.text()).toContain('还没有产品')
    expect(empty.wrapper.text()).toContain('用工具行的「新建产品」建第一个健身房卡产品或私教课包产品。')
    expect(empty.wrapper.find('.state a').exists()).toBe(false)
    expect(empty.wrapper.get('.filters a.btn-primary').text()).toBe('新建产品')

    const noMatch = await mountList('/admin/products?keyword=不存在', vi.fn().mockResolvedValue(gymPage([], 0)))
    expect(noMatch.wrapper.text()).toContain('没有符合条件的产品')
    expect(noMatch.wrapper.findAll('button').map(button => button.text())).toContain('清除筛选')
    // 没有表格（空库与筛选空态）时不渲染表格脚注。
    expect(noMatch.wrapper.text()).not.toContain('停售的产品不再出现在可销售产品里')
    expect(empty.wrapper.text()).not.toContain('停售的产品不再出现在可销售产品里')
  })

  it('403：错误态说明只对管理员开放，没有重试按钮，提供返回管理员首页', async () => {
    const harness = await mountList('/admin/products', vi.fn().mockRejectedValue(failure(403, '需要管理员权限')))
    expect(harness.wrapper.text()).toContain('没有权限查看产品')
    expect(harness.wrapper.text()).toContain('产品管理只对管理员开放。')
    expect(harness.wrapper.findAll('button').map(button => button.text())).not.toContain('重试')
    expect(harness.wrapper.get('a.btn-secondary').attributes('href')).toBe('/admin/members')
    // 首次加载失败的替换式错误态没有表格，也不渲染表格脚注。
    expect(harness.wrapper.text()).not.toContain('停售的产品不再出现在可销售产品里')
  })

  it('首次加载失败可重试；翻页与每页条数写进地址栏并作为请求参数', async () => {
    const listGymCardProducts = vi.fn()
      .mockImplementationOnce(() => Promise.reject(failure(503, '服务暂时不可用')))
      .mockResolvedValue(gymPage([DURATION]))
    const harness = await mountList('/admin/products', listGymCardProducts)
    expect(harness.wrapper.text()).toContain('产品列表加载失败')

    await harness.wrapper.findAll('button').find(button => button.text() === '重试')!.trigger('click')
    await flushPromises()
    expect(harness.wrapper.text()).toContain('30 天期限卡')

    await harness.router.replace('/admin/products?page=2&pageSize=50')
    await flushPromises()
    expect(listGymCardProducts).toHaveBeenLastCalledWith({ page: 2, pageSize: 50 }, expect.any(AbortSignal))
  })

  it('默认请求只带分页，不带未填写的筛选', async () => {
    const harness = await mountList()
    expect(harness.listGymCardProducts).toHaveBeenCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
  })

  it('地址栏页码越界（第 2 页返回空）：地址栏回到第 1 页，不停在空页上', async () => {
    const harness = await mountList('/admin/products?page=2', vi.fn().mockResolvedValue(gymPage([], 0)))
    await flushPromises()
    expect(harness.router.currentRoute.value.query).toEqual({})
    expect(harness.listGymCardProducts).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
  })
})
