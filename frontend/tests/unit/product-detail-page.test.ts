import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createMemoryHistory, createRouter } from 'vue-router'
import ProductDetailPage from '../../src/features/products/pages/ProductDetailPage.vue'
import { appContextKey } from '../../src/app/context'
import {
  productsApiKey,
  type DurationGymCardProductView, type GymCardProductView, type LessonPackageProductView,
} from '../../src/features/products/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor } from '../../src/shared/api/types'

// jsdom 没有实现 <dialog>：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件，和浏览器一致。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
})

const TS = '2026-12-01T02:00:00Z'
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const DURATION: DurationGymCardProductView = {
  kind: 'duration', id: '12', name: '30 天期限卡', price: '399.00', validDays: 30,
  startPolicy: 'immediate', isSaleEnabled: true, isGiftEnabled: true, createdAt: TS, updatedAt: TS,
}
const PACKAGE: LessonPackageProductView = {
  id: '21', name: '10 节私教课包', price: '2999.00', lessonCredits: 10, validDays: null,
  isSaleEnabled: false, createdAt: TS, updatedAt: TS,
}

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId: null }, status)
}

interface Harness {
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  getGymCardProduct: ReturnType<typeof vi.fn>
  getLessonPackageProduct: ReturnType<typeof vi.fn>
  setGymCardProductSaleEnabled: ReturnType<typeof vi.fn>
  setGymCardProductGiftEnabled: ReturnType<typeof vi.fn>
  setLessonPackageProductSaleEnabled: ReturnType<typeof vi.fn>
}

async function mountDetail(options: {
  url?: string
  getGymCardProduct?: ReturnType<typeof vi.fn>
  getLessonPackageProduct?: ReturnType<typeof vi.fn>
  setGymCardProductSaleEnabled?: ReturnType<typeof vi.fn>
  setGymCardProductGiftEnabled?: ReturnType<typeof vi.fn>
  setLessonPackageProductSaleEnabled?: ReturnType<typeof vi.fn>
} = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/products', component: { template: '<div>产品列表</div>' } },
      { path: '/admin/products/gym-card/:productId', component: ProductDetailPage },
      { path: '/admin/products/gym-card/:productId/edit', component: { template: '<div>修改产品</div>' } },
      { path: '/admin/products/lesson-package/:productId', component: ProductDetailPage },
      { path: '/admin/products/lesson-package/:productId/edit', component: { template: '<div>修改产品</div>' } },
      { path: '/admin/members', component: { template: '<div>会员管理</div>' } },
    ],
  })
  router.push(options.url ?? '/admin/products/gym-card/12')
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const getGymCardProduct = options.getGymCardProduct ?? vi.fn().mockResolvedValue(DURATION)
  const getLessonPackageProduct = options.getLessonPackageProduct ?? vi.fn().mockResolvedValue(PACKAGE)
  const apiStub = {
    getGymCardProduct, getLessonPackageProduct,
    setGymCardProductSaleEnabled: options.setGymCardProductSaleEnabled ?? vi.fn().mockResolvedValue(DURATION),
    setGymCardProductGiftEnabled: options.setGymCardProductGiftEnabled ?? vi.fn().mockResolvedValue(DURATION),
    setLessonPackageProductSaleEnabled: options.setLessonPackageProductSaleEnabled ?? vi.fn().mockResolvedValue(PACKAGE),
  }
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [productsApiKey as symbol]: apiStub as unknown as never,
        [appContextKey as symbol]: { auth: { actor: ADMIN }, fatalMessage: { value: null } },
      },
    },
  })
  await flushPromises()
  return {
    page: wrapper.findComponent(ProductDetailPage), router, queryClient, ...apiStub,
  }
}

describe('产品详情页（模拟响应）', () => {
  it('期限卡详情：标识区、条款字段、销售与赠送状态、时间与修改入口；返回链接去产品列表', async () => {
    const { page } = await mountDetail()
    expect(page.get('.product-identity__name').text()).toBe('30 天期限卡')
    expect(page.get('.product-identity__meta').text()).toContain('期限卡')
    expect(page.get('.product-identity__id').text()).toContain('12')
    const kv = page.get('.kv').text()
    expect(kv).toContain('399.00')
    expect(kv).toContain('有效 30 天 · 立即生效')
    expect(kv).toContain('销售中')
    expect(kv).toContain('可赠送')
    expect(page.get('a.back').attributes('href')).toBe('/admin/products')
    expect(page.get('a[href="/admin/products/gym-card/12/edit"]').text()).toBe('修改条款')
    // 正常态「修改条款」是本页唯一的主按钮。
    expect(page.get('a[href="/admin/products/gym-card/12/edit"]').classes()).toContain('btn-primary')
    expect(page.findAll('.form__actions .btn-primary').length).toBe(1)
    expect(page.findAll('.product-action').length).toBe(2)
    expect(page.text()).toContain('时间按浏览器时区显示。')
  })

  it('次卡与课包没有赠送开关；课包详情走课包接口', async () => {
    const visit = { kind: 'visit', id: '13', name: '30 次入场卡', price: '599.00', totalEntries: 30, isSaleEnabled: true, createdAt: TS, updatedAt: TS } as GymCardProductView
    const gym = await mountDetail({ url: '/admin/products/gym-card/13', getGymCardProduct: vi.fn().mockResolvedValue(visit) })
    expect(gym.page.get('.kv').text()).not.toContain('赠送状态')
    expect(gym.page.findAll('.product-action').length).toBe(1)

    const pack = await mountDetail({ url: '/admin/products/lesson-package/21' })
    expect(pack.getLessonPackageProduct).toHaveBeenCalled()
    expect(pack.getGymCardProduct).not.toHaveBeenCalled()
    expect(pack.page.get('.product-identity__meta').text()).toContain('私教课包')
    expect(pack.page.findAll('.product-action').length).toBe(1)
    expect(pack.page.find('a[href="/admin/products/lesson-package/21/edit"]').exists()).toBe(true)
  })

  it('停售：确认对话框写明后果，确认后成功提示、写缓存并失效产品查询，只有一次请求', async () => {
    const setGymCardProductSaleEnabled = vi.fn().mockResolvedValue({ ...DURATION, isSaleEnabled: false })
    const { page, setGymCardProductSaleEnabled: set, queryClient } = await mountDetail({ setGymCardProductSaleEnabled })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.findAll('.product-action button').find(button => button.text() === '停售')!.trigger('click')
    await flushPromises()
    const dialog = page.get('dialog')
    expect(dialog.get('.dialog__message').text()).toContain('不再出现在可销售产品里')
    await dialog.findAll('button').find(button => button.text() === '停售')!.trigger('click')
    await flushPromises()

    expect(set).toHaveBeenCalledTimes(1)
    expect(set.mock.calls[0]).toEqual(['12', { enabled: false }])
    expect(page.get('.notice--ok').text()).toContain('30 天期限卡已停售。')
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['products', '4'] })
  })

  it('409：保留当前状态，红条显示后端原句', async () => {
    const setGymCardProductSaleEnabled = vi.fn().mockRejectedValue(failure(409, '已停售的产品不能停售'))
    const { page } = await mountDetail({ setGymCardProductSaleEnabled })
    await page.findAll('.product-action button').find(button => button.text() === '停售')!.trigger('click')
    await flushPromises()
    const dialog = page.get('dialog')
    await dialog.findAll('button').find(button => button.text() === '停售')!.trigger('click')
    await flushPromises()
    expect(page.get('.notice--err').text()).toContain('变更被拒绝')
    expect(page.get('.notice--err').text()).toContain('已停售的产品不能停售')
    expect(page.get('.kv').text()).toContain('销售中')
  })

  it('启停结果未知（503 verify）：自动按编号重读核对，读数与目标一致按成功处理，只有一次启停请求', async () => {
    const setGymCardProductSaleEnabled = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify'))
    // 第一次 GET 是挂载时的详情查询（销售中）；核对重读返回停售，与目标一致。
    const getGymCardProduct = vi.fn()
      .mockResolvedValueOnce(DURATION)
      .mockResolvedValue({ ...DURATION, isSaleEnabled: false })
    const { page, setGymCardProductSaleEnabled: set } = await mountDetail({ setGymCardProductSaleEnabled, getGymCardProduct })
    await page.findAll('.product-action button').find(button => button.text() === '停售')!.trigger('click')
    await flushPromises()
    const dialog = page.get('dialog')
    await dialog.findAll('button').find(button => button.text() === '停售')!.trigger('click')
    await flushPromises()

    expect(set).toHaveBeenCalledTimes(1)
    expect(page.get('.notice--ok').text()).toContain('已停售')
    expect(page.find('.notice--warn').exists()).toBe(false)
    // 挂载时的详情查询 + 核对重读 + 核对成功失效产品查询后的刷新，共三次 GET。
    expect(getGymCardProduct).toHaveBeenCalledTimes(3)
  })

  it('启停结果未知（网络错误）：停在待核实面板；再查一次读到与目标不一致时退出面板显示现状，不重发请求', async () => {
    const setGymCardProductSaleEnabled = vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。'))
    const getGymCardProduct = vi.fn().mockResolvedValue(DURATION)
    const { page, setGymCardProductSaleEnabled: set } = await mountDetail({ setGymCardProductSaleEnabled, getGymCardProduct })
    await page.findAll('.product-action button').find(button => button.text() === '停售')!.trigger('click')
    await flushPromises()
    const dialog = page.get('dialog')
    await dialog.findAll('button').find(button => button.text() === '停售')!.trigger('click')
    await flushPromises()

    expect(page.get('.notice--warn').text()).toContain('销售状态待核实')
    expect(page.get('.notice--warn').text()).toContain('不会重复提交')
    // 面板期间启停按钮禁用；「修改条款」降为次按钮，「再查一次」是唯一的主按钮。
    expect(page.findAll('.product-action button').every(button => button.attributes('disabled') !== undefined)).toBe(true)
    expect(page.get('a[href="/admin/products/gym-card/12/edit"]').classes()).toContain('btn-secondary')
    expect(page.findAll('.form__actions .btn-primary').map(button => button.text())).toEqual(['再查一次'])

    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    // 读到的是销售中（与目标「停售」不一致）：退出面板，警示条说明上次变更没有确认生效，启停按钮恢复可点。
    expect(page.get('.notice--warn').text()).toContain('销售状态待确认')
    expect(page.get('.notice--warn').text()).toContain('上次变更没有确认生效')
    expect(page.get('.notice--warn').text()).toContain('已显示当前状态，可以重新操作')
    expect(page.text()).not.toContain('不会重复提交')
    expect(page.get('.kv').text()).toContain('销售中')
    expect(page.findAll('.product-action button').every(button => button.attributes('disabled') === undefined)).toBe(true)
    expect(set).toHaveBeenCalledTimes(1)
    expect(getGymCardProduct).toHaveBeenCalledTimes(2)
  })

  it('核对查询失败：面板说明暂时无法查询，「再查一次」成为主按钮', async () => {
    const setGymCardProductSaleEnabled = vi.fn().mockRejectedValue(failure(null, '网络中断'))
    // 第一次 GET 是挂载时的详情查询；「再查一次」触发的核对重读失败，面板说明暂时无法查询。
    const getGymCardProduct = vi.fn()
      .mockResolvedValueOnce(DURATION)
      .mockRejectedValue(failure(503, '服务暂时不可用'))
    const { page } = await mountDetail({ setGymCardProductSaleEnabled, getGymCardProduct })
    await page.findAll('.product-action button').find(button => button.text() === '停售')!.trigger('click')
    await flushPromises()
    const dialog = page.get('dialog')
    await dialog.findAll('button').find(button => button.text() === '停售')!.trigger('click')
    await flushPromises()
    // 网络中断没有服务端的核对信号：停在未核对面板，核对由「再查一次」触发。
    expect(page.get('.notice--warn').text()).toContain('待核实')
    expect(page.findAll('.form__actions .btn-primary').map(button => button.text())).toEqual(['再查一次'])

    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('暂时无法查询，请稍后再试。')
    expect(page.findAll('.form__actions .btn-primary').map(button => button.text())).toEqual(['再查一次'])
  })

  it('详情 404：整页替换为「没有找到这个产品」，提供返回产品列表', async () => {
    const { page } = await mountDetail({ getGymCardProduct: vi.fn().mockRejectedValue(failure(404, '未找到')) })
    expect(page.text()).toContain('没有找到这个产品')
    expect(page.text()).toContain('这个产品不存在或已停售（前台不可见），请从产品列表重新进入。')
    expect(page.get('a.btn-secondary').attributes('href')).toBe('/admin/products')
    expect(page.find('.kv').exists()).toBe(false)
  })

  it('详情 403：说明只对管理员开放，提供返回管理员首页', async () => {
    const { page } = await mountDetail({ getGymCardProduct: vi.fn().mockRejectedValue(failure(403, '需要管理员权限')) })
    expect(page.text()).toContain('没有权限查看产品')
    expect(page.text()).toContain('产品管理只对管理员开放。')
    expect(page.get('a.btn-secondary').attributes('href')).toBe('/admin/members')
  })

  it('编号不合法不发请求；查询失败可重试', async () => {
    const getGymCardProduct = vi.fn()
    const bad = await mountDetail({ url: '/admin/products/gym-card/012', getGymCardProduct })
    expect(getGymCardProduct).not.toHaveBeenCalled()
    expect(bad.page.text()).toContain('产品编号应是不以 0 开头的正整数')

    const failing = vi.fn().mockRejectedValue(failure(null, '网络中断'))
    const retry = await mountDetail({ getGymCardProduct: failing })
    expect(retry.page.text()).toContain('产品详情加载失败')
    await retry.page.findAll('button').find(button => button.text() === '重试')!.trigger('click')
    await flushPromises()
    expect(failing).toHaveBeenCalledTimes(2)
  })
})
