import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createMemoryHistory, createRouter } from 'vue-router'
import ProductCreatePage from '../../src/features/products/pages/ProductCreatePage.vue'
import { appContextKey } from '../../src/app/context'
import {
  productsApiKey,
  type DurationGymCardProductView, type GymCardProductView, type LessonPackageProductView,
} from '../../src/features/products/api'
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

// 用例结束卸载页面：beforeunload 的监听挂在 window 上，不卸载会串到后面的用例。
enableAutoUnmount(afterEach)

const TS = '2026-12-01T02:00:00Z'
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const DURATION: DurationGymCardProductView = {
  kind: 'duration', id: '12', name: '30 天期限卡', price: '399.00', validDays: 30,
  startPolicy: 'immediate', isSaleEnabled: true, isGiftEnabled: true, createdAt: TS, updatedAt: TS,
}
const PACKAGE: LessonPackageProductView = {
  id: '21', name: '10 节私教课包', price: '2999.00', lessonCredits: 10, validDays: null,
  isSaleEnabled: true, createdAt: TS, updatedAt: TS,
}
const SENT_LEAVE_MESSAGE = '创建请求已经发出，离开后页面不再跟进创建结果；产品可能已经建立，再次建档前先到产品列表核对。'

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', fields?: string[], recordId: string | null = null) {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId, fields }, status)
}

/** 结果由用例决定的一次请求：请求在途时切换页面，之后再用 resolve / reject 让它返回。 */
function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason: unknown) => void
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

function gymPage(items: GymCardProductView[], total = items.length): Page<GymCardProductView> {
  return { items, total, page: 1, pageSize: 100 }
}

interface Harness {
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  createGymCardProduct: ReturnType<typeof vi.fn>
  createLessonPackageProduct: ReturnType<typeof vi.fn>
  getGymCardProduct: ReturnType<typeof vi.fn>
  getLessonPackageProduct: ReturnType<typeof vi.fn>
  listGymCardProducts: ReturnType<typeof vi.fn>
  listLessonPackageProducts: ReturnType<typeof vi.fn>
}

async function mountCreate(options: {
  url?: string
  createGymCardProduct?: ReturnType<typeof vi.fn>
  createLessonPackageProduct?: ReturnType<typeof vi.fn>
  getGymCardProduct?: ReturnType<typeof vi.fn>
  getLessonPackageProduct?: ReturnType<typeof vi.fn>
  listGymCardProducts?: ReturnType<typeof vi.fn>
  listLessonPackageProducts?: ReturnType<typeof vi.fn>
} = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/products/new', component: ProductCreatePage },
      { path: '/admin/products', component: { template: '<div>产品列表</div>' } },
      { path: '/admin/products/gym-card/:productId', component: { template: '<div>卡详情 {{ $route.params.productId }}</div>' } },
      { path: '/admin/products/lesson-package/:productId', component: { template: '<div>课包详情 {{ $route.params.productId }}</div>' } },
      { path: '/login', name: 'login', component: { template: '<div>登录</div>' } },
      { path: '/service-unavailable', name: 'unavailable', component: { template: '<div>服务暂时不可用</div>' } },
    ],
  })
  router.push(options.url ?? '/admin/products/new')
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const createGymCardProduct = options.createGymCardProduct ?? vi.fn().mockResolvedValue(DURATION)
  const createLessonPackageProduct = options.createLessonPackageProduct ?? vi.fn().mockResolvedValue(PACKAGE)
  const getGymCardProduct = options.getGymCardProduct ?? vi.fn().mockResolvedValue(DURATION)
  const getLessonPackageProduct = options.getLessonPackageProduct ?? vi.fn().mockResolvedValue(PACKAGE)
  const listGymCardProducts = options.listGymCardProducts ?? vi.fn().mockResolvedValue(gymPage([DURATION]))
  const listLessonPackageProducts = options.listLessonPackageProducts ?? vi.fn()
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [productsApiKey as symbol]: {
          createGymCardProduct, createLessonPackageProduct, getGymCardProduct, getLessonPackageProduct,
          listGymCardProducts, listLessonPackageProducts,
        } as unknown as never,
        [appContextKey as symbol]: { auth: { actor: ADMIN }, fatalMessage: { value: null } },
      },
    },
  })
  await flushPromises()
  return {
    page: wrapper.findComponent(ProductCreatePage), router, queryClient,
    createGymCardProduct, createLessonPackageProduct, getGymCardProduct, getLessonPackageProduct,
    listGymCardProducts, listLessonPackageProducts,
  }
}

/** 填期限卡字段并提交（价格发送前补足两位小数）。 */
async function fillDuration(page: VueWrapper, name: string, price: string, validDays: string): Promise<void> {
  await page.get('#product-name').setValue(name)
  await page.get('#product-price').setValue(price)
  await page.get('#product-valid-days').setValue(validDays)
  await page.get('form').trigger('submit')
  await flushPromises()
}

describe('产品建档页（模拟响应）', () => {
  it('空表单：两级种类分段默认期限卡，主按钮「创建产品」，价格帮助文字写明格式', async () => {
    const { page } = await mountCreate()
    expect(page.get('form').attributes('aria-label')).toBe('新建产品')
    expect(page.findAll('.product-type-seg .seg button').map(button => [button.text(), button.attributes('aria-pressed')]))
      .toEqual([['健身房卡', 'true'], ['私教课包', 'false'], ['期限卡', 'true'], ['次卡', 'false']])
    expect(page.find('#product-valid-days').exists()).toBe(true)
    expect(page.find('#product-start-policy').exists()).toBe(true)
    expect(page.get('.btn-primary').text()).toBe('创建产品')
    expect(page.get('#product-price-hint').text()).toContain('0.01～99999999.99')
  })

  it('名称帮助的示例随条款形状切换：期限卡、次卡与私教课包各给一个同形状的名称', async () => {
    const { page } = await mountCreate()
    expect(page.get('#product-name-hint').text()).toBe('产品名称 1～100 个字符，例如「30 天期限卡」。')
    await page.findAll('.product-type-seg .seg button').find(button => button.text() === '次卡')!.trigger('click')
    await flushPromises()
    expect(page.get('#product-name-hint').text()).toBe('产品名称 1～100 个字符，例如「30 次入场卡」。')
    await page.findAll('.product-type-seg .seg button').find(button => button.text() === '私教课包')!.trigger('click')
    await flushPromises()
    expect(page.get('#product-name-hint').text()).toBe('产品名称 1～100 个字符，例如「10 节私教课包」。')
  })

  it('前端校验不通过：字段下提示、不发请求；改动字段后错误说明消失', async () => {
    const { page, createGymCardProduct } = await mountCreate()
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(page.get('#product-name-error').text()).toBe('产品名称不能为空，且不超过 100 个字符。')
    expect(page.find('#product-price-error').exists()).toBe(true)
    expect(createGymCardProduct).not.toHaveBeenCalled()

    await page.get('#product-name').setValue('30 天期限卡')
    expect(page.find('#product-name-error').exists()).toBe(false)
    await fillDuration(page, '30 天期限卡', '399.00', '30')
    expect(createGymCardProduct).toHaveBeenCalledTimes(1)
  })

  it('切换种类：名称与价格保留，种类专属字段清空并提示重填；次卡提交请求体带 kind: visit', async () => {
    const { page, createGymCardProduct } = await mountCreate()
    await page.get('#product-name').setValue('30 次入场卡')
    await page.get('#product-price').setValue('599')
    await page.get('#product-valid-days').setValue('30')
    await page.findAll('.product-type-seg .seg button').find(button => button.text() === '次卡')!.trigger('click')
    await flushPromises()
    expect(page.get('.footnote').text()).toContain('切换种类后，种类专属字段需要重新填写')
    expect((page.get('#product-name').element as HTMLInputElement).value).toBe('30 次入场卡')
    expect((page.get('#product-price').element as HTMLInputElement).value).toBe('599')
    expect(page.find('#product-total-entries').exists()).toBe(true)
    expect(page.find('#product-valid-days').exists()).toBe(false)

    await page.get('#product-total-entries').setValue('30')
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(createGymCardProduct.mock.calls[0]![0]).toEqual({ kind: 'visit', name: '30 次入场卡', price: '599.00', totalEntries: 30 })
  })

  it('创建成功：写详情缓存、失效产品查询、替换地址栏进详情页', async () => {
    const { page, router, createGymCardProduct, queryClient } = await mountCreate()
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await fillDuration(page, ' 30 天期限卡 ', '399', '30')
    expect(createGymCardProduct.mock.calls[0]![0]).toEqual({ kind: 'duration', name: '30 天期限卡', price: '399.00', validDays: 30, startPolicy: 'immediate' })
    expect(router.currentRoute.value.path).toBe('/admin/products/gym-card/12')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['products', '4'] })
  })

  it('422 字段错误：按 fields 显示在对应输入框下并保留输入；非字段 422 走表单级提示', async () => {
    const createGymCardProduct = vi.fn()
      .mockRejectedValueOnce(failure(422, '请求字段格式不正确', 'continue', ['name']))
      .mockRejectedValueOnce(failure(422, '名称包含不允许的字符'))
    const { page } = await mountCreate({ createGymCardProduct })
    await fillDuration(page, '30 天期限卡', '399.00', '30')
    expect(page.get('#product-name-error').text()).toBe('请求字段格式不正确')
    expect((page.get('#product-name').element as HTMLInputElement).value).toBe('30 天期限卡')
    expect(page.find('.notice').exists()).toBe(false)

    await page.get('#product-name').setValue('另一个名字')
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(createGymCardProduct.mock.calls.length).toBe(2)
    expect(page.get('.notice--err').text()).toBe('名称包含不允许的字符')
  })

  it('创建结果未知（网络中断）：停面板冻结输入，再查一次按名称查到同值记录进 found 面板，全程只有一次 POST', async () => {
    const createGymCardProduct = vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。'))
    const { page, router, createGymCardProduct: create, listGymCardProducts: list } = await mountCreate({ createGymCardProduct })
    await fillDuration(page, '30 天期限卡', '399.00', '30')

    // 没有服务端回填的编号：停在未核对面板，等用户点「再查一次」。
    expect(create).toHaveBeenCalledTimes(1)
    expect(page.get('.notice--warn').text()).toContain('创建结果待核实')
    expect(page.get('.notice--warn').text()).toContain('核对只按名称查询列表，不会重复提交')
    expect(page.get('#product-name').attributes('readonly')).toBeDefined()
    expect(page.get('#product-name-hint').text()).toBe('核实期间这些字段不能修改。')
    expect(list).not.toHaveBeenCalled()
    // 带「返回修改」的面板态：脚注保留说明再次提交行为的第二句。
    expect(page.text()).toContain('返回修改后，再次点击「创建产品」会提交一条新的产品记录，不会复用上一次提交。')

    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(list.mock.calls[0]![0]).toEqual({ page: 1, pageSize: 100, keyword: '30 天期限卡' })

    // 名称全等且条款一致：found 面板，说明无法区分是不是这次提交建立的。
    expect(page.get('.notice--warn').text()).toContain('查到一条名称与条款都一致的产品')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['查看该产品'])
    expect(page.findAll('.btn-secondary').map(button => button.text())).toEqual(['返回产品列表'])
    // found 面板没有「返回修改」：脚注第二句说的是这个按钮的行为，不再显示。
    expect(page.text()).not.toContain('返回修改后，再次点击「创建产品」会提交一条新的产品记录')
    expect(page.text()).toContain('创建后产品默认为销售中；期限卡同时默认可赠送。')

    await page.findAll('button').find(button => button.text() === '查看该产品')!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/products/gym-card/12')
    // 核对是查询不是重发：从头到尾只有一次 POST。
    expect(create).toHaveBeenCalledTimes(1)
  })

  it('待核对面板期间种类切换不可点：切换会清空种类专属字段，不能破坏冻结的提交值', async () => {
    const createGymCardProduct = vi.fn().mockRejectedValue(failure(null, '网络中断'))
    const { page } = await mountCreate({ createGymCardProduct })
    await fillDuration(page, '30 天期限卡', '399.00', '30')
    expect(page.get('.notice--warn').text()).toContain('创建结果待核实')
    // 两级分段的按钮全部禁用。
    for (const button of page.findAll('.product-type-seg .seg button')) {
      expect(button.attributes('disabled')).toBeDefined()
    }

    await page.findAll('button').find(button => button.text() === '返回修改')!.trigger('click')
    await flushPromises()
    for (const button of page.findAll('.product-type-seg .seg button')) {
      expect(button.attributes('disabled')).toBeUndefined()
    }
  })

  it('创建结果未知且按名称没有查到：notFound 面板；返回修改后内容保留，再提交是新的一次 POST', async () => {
    const createGymCardProduct = vi.fn().mockRejectedValue(failure(null, '网络中断'))
    const listGymCardProducts = vi.fn().mockResolvedValue(gymPage([], 0))
    const { page } = await mountCreate({ createGymCardProduct, listGymCardProducts })
    await fillDuration(page, '30 天期限卡', '399.00', '30')
    expect(page.get('.notice--warn').text()).toContain('创建结果待核实')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['再查一次'])

    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('刚刚查询过，还没有查到这个名称的产品')

    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(listGymCardProducts).toHaveBeenCalledTimes(2)

    await page.findAll('button').find(button => button.text() === '返回修改')!.trigger('click')
    await flushPromises()
    expect(page.find('.notice').exists()).toBe(false)
    expect((page.get('#product-name').element as HTMLInputElement).value).toBe('30 天期限卡')
    expect((page.get('#product-valid-days').element as HTMLInputElement).value).toBe('30')
    expect(page.get('#product-name').attributes('readonly')).toBeUndefined()

    await page.get('form').trigger('submit')
    await flushPromises()
    expect(createGymCardProduct).toHaveBeenCalledTimes(2)
  })

  it('按名称核实翻到第二页才命中：每页 100 条，逐页按名称全等找第一条', async () => {
    const createGymCardProduct = vi.fn().mockRejectedValue(failure(null, '网络中断'))
    // 第一页是别的产品（名称不同），total 150 表示还有第二页；第二页才出现同值记录。
    const OTHER: DurationGymCardProductView = { ...DURATION, id: '13', name: '90 天期限卡', validDays: 90 }
    const listGymCardProducts = vi.fn()
      .mockResolvedValueOnce(gymPage([OTHER], 150))
      .mockResolvedValueOnce(gymPage([DURATION], 150))
    const { page, listGymCardProducts: list } = await mountCreate({ createGymCardProduct, listGymCardProducts })
    await fillDuration(page, '30 天期限卡', '399.00', '30')
    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(list.mock.calls.map(call => call[0])).toEqual([
      { page: 1, pageSize: 100, keyword: '30 天期限卡' },
      { page: 2, pageSize: 100, keyword: '30 天期限卡' },
    ])
    expect(page.get('.notice--warn').text()).toContain('查到一条名称与条款都一致的产品')
  })

  it('按名称核实翻完全部页仍不命中：notFound 面板', async () => {
    const createGymCardProduct = vi.fn().mockRejectedValue(failure(null, '网络中断'))
    const listGymCardProducts = vi.fn()
      .mockResolvedValue(gymPage([], 150))
    const { page, listGymCardProducts: list } = await mountCreate({ createGymCardProduct, listGymCardProducts })
    await fillDuration(page, '30 天期限卡', '399.00', '30')
    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(list.mock.calls.map(call => call[0])).toEqual([
      { page: 1, pageSize: 100, keyword: '30 天期限卡' },
      { page: 2, pageSize: 100, keyword: '30 天期限卡' },
    ])
    expect(list).toHaveBeenCalledTimes(2)
    expect(page.get('.notice--warn').text()).toContain('刚刚查询过，还没有查到这个名称的产品')
  })

  it('按名称查到同名但条款不同：conflict 面板，主按钮「查看该产品」、次按钮「返回修改」', async () => {
    const createGymCardProduct = vi.fn().mockRejectedValue(failure(null, '网络中断'))
    const OTHER: DurationGymCardProductView = { ...DURATION, validDays: 90 }
    const listGymCardProducts = vi.fn().mockResolvedValue(gymPage([OTHER]))
    const { page } = await mountCreate({ createGymCardProduct, listGymCardProducts })
    await fillDuration(page, '30 天期限卡', '399.00', '30')
    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(page.get('.notice--err').text()).toContain('查到同名但条款不同的产品')
    expect(page.get('.notice--err').text()).toContain('有效 90 天')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['查看该产品'])
    expect(page.findAll('.btn-secondary').map(button => button.text())).toEqual(['返回修改'])
  })

  it('核实查询失败：面板说明暂时无法查询，可再查一次', async () => {
    const createGymCardProduct = vi.fn().mockRejectedValue(failure(null, '网络中断'))
    const listGymCardProducts = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用'))
    const { page } = await mountCreate({ createGymCardProduct, listGymCardProducts })
    await fillDuration(page, '30 天期限卡', '399.00', '30')
    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('暂时无法查询，请稍后再试。')

    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(listGymCardProducts).toHaveBeenCalledTimes(2)
    expect(page.get('.notice--warn').text()).toContain('暂时无法查询，请稍后再试。')
  })

  it('2xx 但响应体不是产品对象：停在未核对面板，再查一次按名称查到同值记录', async () => {
    const createGymCardProduct = vi.fn().mockResolvedValue(null)
    const { page } = await mountCreate({ createGymCardProduct })
    await fillDuration(page, '30 天期限卡', '399.00', '30')
    expect(page.get('.notice--warn').text()).toContain('创建结果待核实')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['再查一次'])
    expect(createGymCardProduct).toHaveBeenCalledTimes(1)

    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('查到一条名称与条款都一致的产品')
  })

  it('503 verify 带新产品编号：自动按编号核对，读数与提交一致进确认面板「产品已创建」，只有一次 POST', async () => {
    const createGymCardProduct = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用，请核实。', 'verify', undefined, '34'))
    const getGymCardProduct = vi.fn().mockResolvedValue({ ...DURATION, id: '34' })
    const { page, router, createGymCardProduct: create, getGymCardProduct: get, listGymCardProducts: list } = await mountCreate({ createGymCardProduct, getGymCardProduct })
    await fillDuration(page, '30 天期限卡', '399.00', '30')

    expect(create).toHaveBeenCalledTimes(1)
    expect(get).toHaveBeenCalledTimes(1)
    expect(get.mock.calls[0]).toEqual(['34'])
    // 有服务端回填的编号：核对按编号进行，不再按名称查列表。
    expect(list).not.toHaveBeenCalled()
    expect(page.get('.notice--ok').text()).toContain('产品已创建')
    expect(page.get('.notice--ok').text()).toContain('34')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['查看该产品'])
    expect(page.findAll('.btn-secondary').map(button => button.text())).toEqual(['返回产品列表'])
    // created 面板同样没有「返回修改」：脚注只留第一句。
    expect(page.text()).not.toContain('返回修改后，再次点击「创建产品」会提交一条新的产品记录')

    await page.findAll('button').find(button => button.text() === '查看该产品')!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/products/gym-card/34')
    expect(create).toHaveBeenCalledTimes(1)
  })

  it('503 verify 带编号但编号对应的产品不存在：recordMissing 面板说明上次提交没有建立产品，返回修改后表单解冻', async () => {
    const createGymCardProduct = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用，请核实。', 'verify', undefined, '34'))
    const getGymCardProduct = vi.fn().mockRejectedValue(failure(404, '未找到'))
    const { page, createGymCardProduct: create, getGymCardProduct: get } = await mountCreate({ createGymCardProduct, getGymCardProduct })
    await fillDuration(page, '30 天期限卡', '399.00', '30')

    expect(get).toHaveBeenCalledTimes(1)
    expect(page.get('.notice--warn').text()).toContain('没有查到上次提交对应编号的产品')
    expect(page.get('.notice--warn').text()).toContain('上次提交没有建立产品')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['返回修改'])
    expect(page.findAll('.btn-secondary').map(button => button.text())).toEqual(['再查一次'])

    await page.findAll('button').find(button => button.text() === '返回修改')!.trigger('click')
    await flushPromises()
    expect(page.find('.notice').exists()).toBe(false)
    expect(page.get('#product-name').attributes('readonly')).toBeUndefined()
    expect((page.get('#product-name').element as HTMLInputElement).value).toBe('30 天期限卡')
    expect(create).toHaveBeenCalledTimes(1)
  })

  it('recordMissing 面板核对进行中「返回修改」不可点：旧核对响应落地前不能回表单发起新提交', async () => {
    const createGymCardProduct = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用，请核实。', 'verify', undefined, '34'))
    // 第一次按编号核对得到 recordMissing；第二次「再查一次」的核对挂起不返回，页面停在核对进行中。
    const getGymCardProduct = vi.fn()
      .mockRejectedValueOnce(failure(404, '未找到'))
      .mockReturnValue(new Promise(() => {}))
    const { page } = await mountCreate({ createGymCardProduct, getGymCardProduct })
    await fillDuration(page, '30 天期限卡', '399.00', '30')
    expect(page.get('.notice--warn').text()).toContain('没有查到上次提交对应编号的产品')
    expect(page.findAll('button').find(button => button.text() === '返回修改')!.attributes('disabled')).toBeUndefined()

    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    // 核对进行中两个按钮都不可点：防止退出面板后旧核对响应落地覆写状态、诱发第二次 POST。
    expect(page.findAll('button').find(button => button.text() === '返回修改')!.attributes('disabled')).toBeDefined()
    expect(page.findAll('button').find(button => button.text() === '正在查询…')!.attributes('disabled')).toBeDefined()
  })

  it('503 verify 带编号但读到的条款与提交不一致：recordConflict 面板，主按钮「查看该产品」、次按钮「返回修改」', async () => {
    const createGymCardProduct = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用，请核实。', 'verify', undefined, '34'))
    const getGymCardProduct = vi.fn().mockResolvedValue({ ...DURATION, id: '34', validDays: 90 })
    const { page } = await mountCreate({ createGymCardProduct, getGymCardProduct })
    await fillDuration(page, '30 天期限卡', '399.00', '30')

    expect(page.get('.notice--err').text()).toContain('编号对应的产品条款与这次提交不一致')
    expect(page.get('.notice--err').text()).toContain('有效 90 天')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['查看该产品'])
    expect(page.findAll('.btn-secondary').map(button => button.text())).toEqual(['返回修改'])
  })

  it('503 verify 带编号但自动核对读取失败：面板说明暂时无法查询，再查一次与返回修改可点，不停在「正在查询…」', async () => {
    const createGymCardProduct = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用，请核实。', 'verify', undefined, '34'))
    const getGymCardProduct = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用'))
    const { page, getGymCardProduct: get } = await mountCreate({ createGymCardProduct, getGymCardProduct })
    await fillDuration(page, '30 天期限卡', '399.00', '30')

    // 自动核对的读取失败被接住并落到面板的 failed 说明，异常不从 submit() 抛出。
    expect(get).toHaveBeenCalledTimes(1)
    expect(page.get('.notice--warn').text()).toContain('创建结果待核实')
    expect(page.get('.notice--warn').text()).toContain('暂时无法查询，请稍后再试。')
    expect(page.findAll('button').some(button => button.text() === '正在查询…')).toBe(false)
    expect(page.findAll('button').find(button => button.text() === '再查一次')!.attributes('disabled')).toBeUndefined()
    expect(page.findAll('button').find(button => button.text() === '返回修改')!.attributes('disabled')).toBeUndefined()
  })

  it('私教课包建档：初始分段来自地址参数，请求体带 null 天数，成功后进课包详情', async () => {
    const { page, router, createLessonPackageProduct } = await mountCreate({ url: '/admin/products/new?type=lesson-package' })
    await page.get('#product-name').setValue('10 节私教课包')
    await page.get('#product-price').setValue('2999')
    await page.get('#product-lesson-credits').setValue('10')
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(createLessonPackageProduct.mock.calls[0]![0]).toEqual({ name: '10 节私教课包', price: '2999.00', lessonCredits: 10, validDays: null })
    expect(router.currentRoute.value.path).toBe('/admin/products/lesson-package/21')
  })

  it('离开确认：填写过内容时弹对话框，继续填写留在页面，放弃后离开', async () => {
    const { page, router } = await mountCreate()
    await page.get('#product-name').setValue('30 天期限卡')
    const staying = router.push('/admin/products')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/products/new')
    const dialog = page.get('dialog')
    expect(dialog.attributes('open')).toBeDefined()
    expect(dialog.get('.dialog__title').text()).toBe('放弃已填写的内容？')
    expect(dialog.get('.dialog__message').text()).toBe('产品名称和条款还没有提交，离开后需要重新填写。')
    await dialog.findAll('button').find(button => button.text() === '继续填写')!.trigger('click')
    await staying
    expect(router.currentRoute.value.path).toBe('/admin/products/new')
    expect(page.find('dialog').exists()).toBe(false)

    const leaving = router.push('/admin/products')
    await flushPromises()
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await leaving
    expect(router.currentRoute.value.path).toBe('/admin/products')
  })

  it('刷新拦截：填写过内容时 beforeunload 被取消，空表单且空闲时不拦', async () => {
    const { page } = await mountCreate()
    const idle = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(idle)
    expect(idle.defaultPrevented).toBe(false)

    await page.get('#product-name').setValue('30 天期限卡')
    const guarded = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(guarded)
    expect(guarded.defaultPrevented).toBe(true)
  })

  it('离开确认放行：登录失效回登录页时不弹确认，直接离开', async () => {
    const { page, router } = await mountCreate()
    await page.get('#product-name').setValue('30 天期限卡')
    await router.push('/login')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/login')
    expect(page.find('dialog').exists()).toBe(false)
  })

  it('离开确认放行：跳到服务不可用页时不弹确认，直接离开', async () => {
    const { page, router } = await mountCreate()
    await page.get('#product-name').setValue('30 天期限卡')
    await router.push('/service-unavailable')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/service-unavailable')
    expect(page.find('dialog').exists()).toBe(false)
  })

  it('离开确认正文：没有发出请求时写还没有提交；提交中写创建请求已经发出、离开后不再跟进', async () => {
    const pending = deferred<GymCardProductView>()
    const { page, router } = await mountCreate({ createGymCardProduct: vi.fn().mockReturnValue(pending.promise) })
    await page.get('#product-name').setValue('30 天期限卡')
    const drafting = router.push('/admin/products')
    await flushPromises()
    expect(page.get('dialog .dialog__message').text()).toBe('产品名称和条款还没有提交，离开后需要重新填写。')
    await page.get('dialog').findAll('button').find(button => button.text() === '继续填写')!.trigger('click')
    await drafting

    await page.get('#product-price').setValue('399')
    await page.get('#product-valid-days').setValue('30')
    await page.get('form').trigger('submit')
    await flushPromises()
    const submitting = router.push('/admin/products')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/products/new')
    expect(page.get('dialog .dialog__message').text()).toBe(SENT_LEAVE_MESSAGE)
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await submitting
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/products')
  })

  it('提交在途时取消并选「放弃」离开：迟到的创建成功只写详情缓存与失效产品查询，不再跳转', async () => {
    const pending = deferred<GymCardProductView>()
    const { page, router, queryClient } = await mountCreate({ createGymCardProduct: vi.fn().mockReturnValue(pending.promise) })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await fillDuration(page, '30 天期限卡', '399.00', '30')
    expect(router.currentRoute.value.path).toBe('/admin/products/new')

    const leaving = router.push('/admin/products')
    await flushPromises()
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await leaving
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/products')

    const created = { ...DURATION, id: '34' }
    pending.resolve(created)
    await flushPromises()
    // 用户已确认离开：迟到的成功不再把应用跳到新产品的详情页。
    expect(router.currentRoute.value.path).toBe('/admin/products')
    expect(queryClient.getQueryData(['products', '4', 'gym-card', 'detail', '34'])).toEqual(created)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['products', '4'] })
  })

  it('创建结果未知后停在待核实面板：产品查询随即失效，选「放弃」后回到列表页', async () => {
    const createGymCardProduct = vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。'))
    const { page, router, queryClient } = await mountCreate({ createGymCardProduct })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await fillDuration(page, '30 天期限卡', '399.00', '30')
    // 产品可能已经建立：一进面板就让本账号的产品查询过期，不等用户离开。
    expect(page.get('.notice--warn').text()).toContain('创建结果待核实')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['products', '4'] })

    const leaving = router.push('/admin/products')
    await flushPromises()
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await leaving
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/products')
  })

  it('提交在途时确认离开、随后请求以结果未知收场：页面已卸载也让产品查询过期，不再跳转', async () => {
    const pending = deferred<GymCardProductView>()
    const { page, router, queryClient } = await mountCreate({ createGymCardProduct: vi.fn().mockReturnValue(pending.promise) })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await fillDuration(page, '30 天期限卡', '399.00', '30')

    const leaving = router.push('/admin/products')
    await flushPromises()
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await leaving
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/products')
    expect(invalidate).not.toHaveBeenCalled()

    pending.reject(failure(null, '暂时无法连接服务，请稍后重试。'))
    await flushPromises()
    // 页面已经卸载：产品可能已经建立，这次结果未知照样让本账号的产品查询过期；面板不再显示，也不跳转。
    expect(invalidate).toHaveBeenCalledTimes(1)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['products', '4'] })
    expect(router.currentRoute.value.path).toBe('/admin/products')
  })
})
