import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createMemoryHistory, createRouter } from 'vue-router'
import ProductEditPage from '../../src/features/products/pages/ProductEditPage.vue'
import { appContextKey } from '../../src/app/context'
import {
  productsApiKey,
  type DurationGymCardProductView, type LessonPackageProductView, type VisitGymCardProductView,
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

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', fields?: string[]) {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId: null, fields }, status)
}

/** 结果由用例决定的一次请求：请求在途时切换页面，之后再用 resolve / reject 让它返回。 */
function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason: unknown) => void
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

const DETAIL_KEY = ['products', '4', 'gym-card', 'detail', '12']
const KEY_12 = ['products', '4', 'gym-card', 'detail', '12']
const KEY_34 = ['products', '4', 'gym-card', 'detail', '34']
/** 换到另一条产品时用的第二条产品（34 号次卡）。 */
const OTHER: VisitGymCardProductView = {
  kind: 'visit', id: '34', name: '30 次入场卡', price: '599.00', totalEntries: 30, isSaleEnabled: true, createdAt: TS, updatedAt: TS,
}
/** 按编号返回产品：34 号是次卡，其余是 12 号期限卡。 */
const byId = () => vi.fn().mockImplementation((id: string) => Promise.resolve(id === '34' ? OTHER : DURATION))
const SENT_LEAVE_MESSAGE = '这次修改已经发出，离开后页面不再跟进保存结果；是否生效以产品详情显示的条款为准。'

interface Harness {
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  getGymCardProduct: ReturnType<typeof vi.fn>
  getLessonPackageProduct: ReturnType<typeof vi.fn>
  updateGymCardProduct: ReturnType<typeof vi.fn>
  updateLessonPackageProduct: ReturnType<typeof vi.fn>
}

async function mountEdit(options: {
  url?: string
  getGymCardProduct?: ReturnType<typeof vi.fn>
  getLessonPackageProduct?: ReturnType<typeof vi.fn>
  updateGymCardProduct?: ReturnType<typeof vi.fn>
  updateLessonPackageProduct?: ReturnType<typeof vi.fn>
} = {}): Promise<Harness> {
  const url = options.url ?? '/admin/products/gym-card/12/edit'
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/products', component: { template: '<div>产品列表</div>' } },
      { path: '/admin/products/gym-card/:productId', component: { template: '<div>卡详情</div>' } },
      { path: '/admin/products/gym-card/:productId/edit', component: ProductEditPage },
      { path: '/admin/products/lesson-package/:productId', component: { template: '<div>课包详情</div>' } },
      { path: '/admin/products/lesson-package/:productId/edit', component: ProductEditPage },
    ],
  })
  router.push(url)
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const apiStub = {
    getGymCardProduct: options.getGymCardProduct ?? vi.fn().mockResolvedValue(DURATION),
    getLessonPackageProduct: options.getLessonPackageProduct ?? vi.fn().mockResolvedValue(PACKAGE),
    updateGymCardProduct: options.updateGymCardProduct ?? vi.fn().mockResolvedValue(DURATION),
    updateLessonPackageProduct: options.updateLessonPackageProduct ?? vi.fn().mockResolvedValue(PACKAGE),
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
  return { page: wrapper.findComponent(ProductEditPage), router, queryClient, ...apiStub }
}

function valueOf(page: VueWrapper, id: string): string {
  return (page.get(`#${id}`).element as HTMLInputElement).value
}

describe('产品修改页（模拟响应）', () => {
  it('回填当前条款，种类与编号只读展示并说明种类不可改', async () => {
    const { page } = await mountEdit()
    expect(page.get('form').attributes('aria-label')).toBe('修改条款')
    expect(valueOf(page, 'product-name')).toBe('30 天期限卡')
    expect(valueOf(page, 'product-price')).toBe('399.00')
    expect(valueOf(page, 'product-valid-days')).toBe('30')
    expect((page.get('#product-start-policy').element as HTMLSelectElement).value).toBe('immediate')
    expect(page.get('.form__context').text()).toContain('期限卡')
    expect(page.get('.form__context').text()).toContain('12')
    expect(page.get('.footnote').text()).toContain('产品种类创建后不能修改')
    expect(page.get('a.back').attributes('href')).toBe('/admin/products/gym-card/12')
    expect(page.get('a.btn-secondary').text()).toBe('取消')
    expect(page.get('.btn-primary').text()).toBe('保存修改')
  })

  it('保存成功：PUT 请求体价格补足两位，结果块展示保存后的条款并失效产品查询，只有一次 PUT', async () => {
    const updateGymCardProduct = vi.fn().mockResolvedValue({ ...DURATION, name: '60 天期限卡', price: '699.00', validDays: 60, startPolicy: 'append' })
    const { page, updateGymCardProduct: update, queryClient } = await mountEdit({ updateGymCardProduct })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.get('#product-name').setValue('60 天期限卡')
    await page.get('#product-price').setValue('699')
    await page.get('#product-valid-days').setValue('60')
    await page.get('#product-start-policy').setValue('append')
    await page.get('form').trigger('submit')
    await flushPromises()

    expect(update).toHaveBeenCalledTimes(1)
    expect(update.mock.calls[0]).toEqual(['12', { kind: 'duration', name: '60 天期限卡', price: '699.00', validDays: 60, startPolicy: 'append' }])
    expect(page.find('form').exists()).toBe(false)
    expect(page.get('.notice--ok').text()).toContain('条款已保存')
    expect(page.get('.result-block').text()).toContain('60 天期限卡的条款已更新。')
    expect(page.get('.result-block').text()).toContain('有效 60 天 · 并入当前有效期')
    expect(page.get('a.btn-primary').attributes('href')).toBe('/admin/products/gym-card/12')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['products', '4'] })
  })

  it('前端校验不通过不发 PUT；422 按字段显示行内错误并保留输入', async () => {
    const updateGymCardProduct = vi.fn()
      .mockRejectedValueOnce(failure(422, '请求字段格式不正确', 'continue', ['name']))
      .mockResolvedValue(DURATION)
    const { page, updateGymCardProduct: update } = await mountEdit({ updateGymCardProduct })
    await page.get('#product-name').setValue('')
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(page.get('#product-name-error').text()).toBe('产品名称不能为空，且不超过 100 个字符。')
    expect(update).not.toHaveBeenCalled()

    await page.get('#product-name').setValue('另一个名字')
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(update).toHaveBeenCalledTimes(1)
    expect(page.get('#product-name-error').text()).toBe('请求字段格式不正确')
    expect(valueOf(page, 'product-name')).toBe('另一个名字')
  })

  it('保存期间产品被删除（PUT 404）：整页替换为「没有找到这个产品」', async () => {
    const updateGymCardProduct = vi.fn().mockRejectedValue(failure(404, '未找到'))
    const { page } = await mountEdit({ updateGymCardProduct })
    await page.get('#product-name').setValue('改名')
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(page.text()).toContain('没有找到这个产品')
    expect(page.find('form').exists()).toBe(false)
    expect(page.get('a.btn-secondary').attributes('href')).toBe('/admin/products')
  })

  it('保存结果未知（网络中断）：停在未核对面板；再查一次读数与提交一致按成功处理，只有一次 PUT', async () => {
    const updateGymCardProduct = vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。'))
    // 第一次 GET 是挂载时的详情查询；「再查一次」重读返回改后的值，与提交一致。
    const getGymCardProduct = vi.fn()
      .mockResolvedValueOnce(DURATION)
      .mockResolvedValue({ ...DURATION, name: '30 天期限卡（新）' })
    const { page, updateGymCardProduct: update } = await mountEdit({ updateGymCardProduct, getGymCardProduct })
    await page.get('#product-name').setValue('30 天期限卡（新）')
    await page.get('form').trigger('submit')
    await flushPromises()

    // 网络中断没有服务端的核对信号：停在未核对面板，核对由「再查一次」触发。
    expect(update).toHaveBeenCalledTimes(1)
    expect(page.get('.notice--warn').text()).toContain('保存结果待核实')
    expect(page.get('.notice--warn').text()).toContain('不会重复提交')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['再查一次'])

    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    // 重读到的条款与提交一致：直接进结果块，不再重发 PUT。
    expect(page.get('.result-block').text()).toContain('条款已保存')
    expect(update).toHaveBeenCalledTimes(1)
  })

  it('待核对面板核对进行中「返回修改」不可点：旧核对响应落地前不能回表单发起新保存', async () => {
    const updateGymCardProduct = vi.fn().mockRejectedValue(failure(null, '网络中断'))
    // 第一次 GET 是挂载时的详情查询；「再查一次」的核对挂起不返回，页面停在核对进行中。
    const getGymCardProduct = vi.fn()
      .mockResolvedValueOnce(DURATION)
      .mockReturnValue(new Promise(() => {}))
    const { page, updateGymCardProduct: update } = await mountEdit({ updateGymCardProduct, getGymCardProduct })
    await page.get('#product-name').setValue('改名')
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('保存结果待核实')
    expect(page.findAll('button').find(button => button.text() === '返回修改')!.attributes('disabled')).toBeUndefined()

    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    // 核对进行中两个按钮都不可点：防止退出面板后旧核对响应落地覆写状态、诱发第二次 PUT。
    expect(page.findAll('button').find(button => button.text() === '正在查询…')!.attributes('disabled')).toBeDefined()
    expect(page.findAll('button').find(button => button.text() === '返回修改')!.attributes('disabled')).toBeDefined()
    expect(update).toHaveBeenCalledTimes(1)
  })

  it('保存结果未知且重读不一致：差异面板逐行列出，返回修改后冲突条与表单状态就绪，可放弃我的修改', async () => {
    const updateGymCardProduct = vi.fn().mockRejectedValue(failure(null, '网络中断'))
    const getGymCardProduct = vi.fn().mockResolvedValue(DURATION)
    const { page } = await mountEdit({ updateGymCardProduct, getGymCardProduct })
    await page.get('#product-name').setValue('30 天期限卡（新）')
    await page.get('#product-price').setValue('500.00')
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['再查一次'])
    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()

    expect(page.get('.notice--warn').text()).toContain('产品名称：服务端当前「30 天期限卡」，您提交的是「30 天期限卡（新）」。')
    expect(page.get('.notice--warn').text()).toContain('价格：服务端当前「399.00」，您提交的是「500.00」。')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['返回修改'])
    // 面板期间输入冻结。
    expect(page.get('#product-name').attributes('readonly')).toBeDefined()

    await page.findAll('button').find(button => button.text() === '返回修改')!.trigger('click')
    await flushPromises()
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(page.get('.notice--err').text()).toContain('产品名称已被他人改为「30 天期限卡」，您改成了「30 天期限卡（新）」。')
    expect(page.get('.notice--err').text()).toContain('价格已被他人改为「399.00」，您改成了「500.00」。')
    // 有未处理冲突：保存禁用并降为次按钮样式。
    const save = page.findAll('button').find(button => button.text() === '保存修改')!
    expect(save.attributes('disabled')).toBeDefined()
    expect(save.classes()).toContain('btn-secondary')

    await page.findAll('button').find(button => button.text() === '放弃我的修改')!.trigger('click')
    await flushPromises()
    expect(page.find('.notice--err').exists()).toBe(false)
    expect(valueOf(page, 'product-name')).toBe('30 天期限卡')
    expect(valueOf(page, 'product-price')).toBe('399.00')
    expect(page.findAll('button').find(button => button.text() === '保存修改')!.classes()).toContain('btn-primary')
  })

  it('后台刷新的字段级回填：没改过的字段跟随服务端值，改过的字段记冲突并拦下保存', async () => {
    const { page, queryClient } = await mountEdit()
    await page.get('#product-price').setValue('500.00')
    queryClient.setQueryData(DETAIL_KEY, { ...DURATION, price: '499.00', validDays: 90, startPolicy: 'append' })
    await flushPromises()

    expect(valueOf(page, 'product-price')).toBe('500.00')
    // 未改过的字段跟随。
    expect(valueOf(page, 'product-valid-days')).toBe('90')
    expect((page.get('#product-start-policy').element as HTMLSelectElement).value).toBe('append')
    expect(page.get('.notice--err').text()).toContain('价格已被他人改为「499.00」，您改成了「500.00」。')
    expect(page.findAll('button').find(button => button.text() === '保存修改')!.attributes('disabled')).toBeDefined()

    // 放弃我的修改后冲突清掉，保存恢复可用并成功进结果块。
    await page.findAll('button').find(button => button.text() === '放弃我的修改')!.trigger('click')
    await flushPromises()
    expect(valueOf(page, 'product-price')).toBe('499.00')
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(page.get('.result-block').text()).toContain('条款已保存')
  })

  it('离开确认：没改过直接离开；改过弹对话框，继续修改留在页面，放弃后离开', async () => {
    // 没改过任何字段：导航直接放行。
    const untouched = await mountEdit()
    await untouched.router.push('/admin/products')
    await flushPromises()
    expect(untouched.router.currentRoute.value.path).toBe('/admin/products')

    // 改过字段：离开前弹确认对话框。
    const { page, router } = await mountEdit()
    await page.get('#product-price').setValue('500.00')
    const guarded = router.push('/admin/products')
    await flushPromises()
    const dialog = page.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('放弃已修改的内容？')
    expect(dialog.get('.dialog__message').text()).toBe('条款还没有保存，返回后需要重新填写。')
    await dialog.findAll('button').find(button => button.text() === '继续修改')!.trigger('click')
    await guarded
    expect(router.currentRoute.value.path).toBe('/admin/products/gym-card/12/edit')

    const final = router.push('/admin/products')
    await flushPromises()
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await final
    expect(router.currentRoute.value.path).toBe('/admin/products')
  })

  it('路由参数更新：换记录编号时同样先确认，只改 query 的更新直接放行', async () => {
    const getGymCardProduct = vi.fn().mockResolvedValue(DURATION)
    const { page, router } = await mountEdit({ getGymCardProduct })
    await page.get('#product-price').setValue('500.00')

    // 同一路由换到另一条记录：先弹确认。
    const guarded = router.push('/admin/products/gym-card/34/edit')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/products/gym-card/12/edit')
    expect(page.find('dialog').exists()).toBe(true)
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await guarded
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/products/gym-card/34/edit')

    // 只改 query、hash 的同路由更新：不弹确认。
    await page.get('#product-price').setValue('600.00')
    await router.replace({ path: '/admin/products/gym-card/34/edit', query: { from: 'list' } })
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/admin/products/gym-card/34/edit?from=list')
    expect(page.find('dialog').exists()).toBe(false)
  })

  it('刷新拦截：改过条款时 beforeunload 被取消，未改动时不拦', async () => {
    const { page } = await mountEdit()
    const untouched = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(untouched)
    expect(untouched.defaultPrevented).toBe(false)

    await page.get('#product-name').setValue('改名')
    const guarded = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(guarded)
    expect(guarded.defaultPrevented).toBe(true)
  })

  it('私教课包：null 天数回填为空输入，改天数后保存请求体带数字', async () => {
    const updateLessonPackageProduct = vi.fn().mockResolvedValue(PACKAGE)
    const { page, updateLessonPackageProduct: update } = await mountEdit({
      url: '/admin/products/lesson-package/21/edit',
      updateLessonPackageProduct,
    })
    expect(page.get('.form__context').text()).toContain('私教课包')
    expect(valueOf(page, 'product-package-valid-days')).toBe('')
    await page.get('#product-package-valid-days').setValue('180')
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(update.mock.calls[0]).toEqual(['21', { name: '10 节私教课包', price: '2999.00', lessonCredits: 10, validDays: 180 }])
  })

  it('私教课包：空输入提交时天数按 null 发送（长期有效）', async () => {
    const updateLessonPackageProduct = vi.fn().mockResolvedValue(PACKAGE)
    const { page, updateLessonPackageProduct: update } = await mountEdit({
      url: '/admin/products/lesson-package/21/edit',
      updateLessonPackageProduct,
    })
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(update.mock.calls[0]).toEqual(['21', { name: '10 节私教课包', price: '2999.00', lessonCredits: 10, validDays: null }])
  })

  it('换到另一条产品的修改页并选「放弃」：表单重置并回填新产品，上一条的草稿不记成冲突；此后的修改仍受刷新拦截，保存发给新产品', async () => {
    const updateGymCardProduct = vi.fn().mockResolvedValue({ ...OTHER, price: '699.00' })
    const { page, router } = await mountEdit({ getGymCardProduct: byId(), updateGymCardProduct })
    await page.get('#product-name').setValue('改名后的期限卡')
    const guarded = router.push('/admin/products/gym-card/34/edit')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/products/gym-card/12/edit')
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await guarded
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/products/gym-card/34/edit')
    // 放弃的草稿没有带过来：表单是 34 号的条款，没有冲突条，页头种类是次卡、编号是 34。
    expect(valueOf(page, 'product-name')).toBe('30 次入场卡')
    expect(valueOf(page, 'product-price')).toBe('599.00')
    expect(valueOf(page, 'product-total-entries')).toBe('30')
    expect(page.find('#product-valid-days').exists()).toBe(false)
    expect(page.text()).not.toContain('已被他人改为')
    expect(page.get('.form__context').text()).toContain('次卡')
    expect(page.get('.form__context').text()).toContain('34')
    // 刚换过来时表单干净，刷新不拦；上一条确认留下的「正在离开」状态已经结束，再改字段就拦。
    const clean = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(clean)
    expect(clean.defaultPrevented).toBe(false)
    await page.get('#product-price').setValue('699.00')
    const guardedUnload = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(guardedUnload)
    expect(guardedUnload.defaultPrevented).toBe(true)
    // 保存发给 34 号，请求体是 34 号的条款。
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(updateGymCardProduct.mock.calls[0]).toEqual(['34', { kind: 'visit', name: '30 次入场卡', price: '699.00', totalEntries: 30 }])
    expect(page.get('.result-block').text()).toContain('30 次入场卡的条款已更新。')
  })

  it('保存请求在途时换到另一条产品并选「放弃」：原产品的详情缓存随即失效，迟到的保存成功不在新产品的页面上显示结果块，也不改新产品的缓存', async () => {
    const pending = deferred<DurationGymCardProductView>()
    const { page, router, queryClient } = await mountEdit({ getGymCardProduct: byId(), updateGymCardProduct: vi.fn().mockReturnValue(pending.promise) })
    await page.get('#product-name').setValue('60 天期限卡')
    await page.get('form').trigger('submit')
    await flushPromises()

    const guarded = router.push('/admin/products/gym-card/34/edit')
    await flushPromises()
    expect(page.get('dialog .dialog__message').text()).toBe(SENT_LEAVE_MESSAGE)
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await guarded
    await flushPromises()
    expect(valueOf(page, 'product-name')).toBe('30 次入场卡')
    // 换过去时上一条的保存还没有结论：12 号的详情缓存已经失效（修改可能已经提交）。
    expect(queryClient.getQueryState(KEY_12)?.isInvalidated).toBe(true)

    pending.resolve({ ...DURATION, name: '60 天期限卡' })
    await flushPromises()
    expect(page.find('.result-block').exists()).toBe(false)
    expect(valueOf(page, 'product-name')).toBe('30 次入场卡')
    expect(queryClient.getQueryData(KEY_34)).toEqual(OTHER)
    expect(router.currentRoute.value.path).toBe('/admin/products/gym-card/34/edit')
  })

  it('保存请求在途时经「取消」离开到同一条产品的详情页并选「放弃」：页面卸载后保存以网络错误结束，修改可能已经提交，原产品的详情缓存失效', async () => {
    const pending = deferred<DurationGymCardProductView>()
    const { page, router, queryClient } = await mountEdit({ updateGymCardProduct: vi.fn().mockReturnValue(pending.promise) })
    await page.get('#product-name').setValue('60 天期限卡')
    await page.get('form').trigger('submit')
    await flushPromises()
    // 「取消」链接指向同一条产品的详情页，这里直接导航到同一目的地：路由仍带编号 12，换产品的重置不会触发，页面直接卸载。
    const leaving = router.push('/admin/products/gym-card/12')
    await flushPromises()
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await leaving
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/products/gym-card/12')
    expect(queryClient.getQueryState(KEY_12)?.isInvalidated).toBe(false)

    pending.reject(failure(null, '暂时无法连接服务，请稍后重试。'))
    await flushPromises()
    expect(queryClient.getQueryState(KEY_12)?.isInvalidated).toBe(true)
  })

  it('停在待核实时换到另一条产品并选「放弃」：面板不带到新产品的页面，原产品的详情缓存失效', async () => {
    const { page, router, queryClient } = await mountEdit({ getGymCardProduct: byId(), updateGymCardProduct: vi.fn().mockRejectedValue(failure(null, '网络中断')) })
    await page.get('#product-price').setValue('500.00')
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('保存结果待核实')

    const guarded = router.push('/admin/products/gym-card/34/edit')
    await flushPromises()
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await guarded
    await flushPromises()
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(valueOf(page, 'product-name')).toBe('30 次入场卡')
    expect(queryClient.getQueryState(KEY_12)?.isInvalidated).toBe(true)
  })

  it('自动核对在途时换到另一条产品并选「放弃」：核对读数返回后不在新产品的页面上显示结果块，也不改新产品的缓存', async () => {
    const pending = deferred<DurationGymCardProductView>()
    // 第一次 GET 是挂载时读 12 号；第二次是自动核对重读 12 号，先不返回；之后是 34 号的读取。
    const getGymCardProduct = vi.fn()
      .mockResolvedValueOnce(DURATION)
      .mockReturnValueOnce(pending.promise)
      .mockResolvedValue(OTHER)
    const { page, router, queryClient } = await mountEdit({ getGymCardProduct, updateGymCardProduct: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify')) })
    await page.get('#product-price').setValue('500.00')
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(getGymCardProduct).toHaveBeenCalledTimes(2)
    expect(page.get('.notice--warn').text()).toContain('保存结果待核实')

    const guarded = router.push('/admin/products/gym-card/34/edit')
    await flushPromises()
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await guarded
    await flushPromises()
    expect(valueOf(page, 'product-name')).toBe('30 次入场卡')

    pending.resolve({ ...DURATION, price: '500.00' })
    await flushPromises()
    expect(page.find('.result-block').exists()).toBe(false)
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(queryClient.getQueryData(KEY_34)).toEqual(OTHER)
  })
})
