import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import MyOrderListPage from '../../src/features/sales/pages/MyOrderListPage.vue'
import OrderListPage from '../../src/features/sales/pages/OrderListPage.vue'
import { appContextKey } from '../../src/app/context'
import { salesApiKey, type SalesApi } from '../../src/features/sales/api'
import type { SaleOrder } from '../../src/features/sales/types'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor } from '../../src/shared/api/types'

// 单元测试固定在 UTC+8 运行（vitest.config.ts 的 test.env.TZ）；2026-12-01T02:30:00Z 显示为 2026-12-01 10:30。
const RECEPTIONIST: Actor = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const MEMBER: Actor = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const SOLD_AT = '2026-12-01T02:30:00Z'
const CARD_ORDER: SaleOrder = { id: '301', memberId: '12', kind: 'gym_card', totalAmount: '1280.00', soldAt: SOLD_AT, operatorId: '3' }
const LESSON_ORDER: SaleOrder = { id: '302', memberId: '14', kind: 'lesson_package', totalAmount: '3200.00', soldAt: '2026-12-02T06:00:00Z', operatorId: '4' }

function reply(items: SaleOrder[], total = items.length, page = 1, pageSize = 20) {
  return { items, total, page, pageSize }
}

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  listSaleOrders: ReturnType<typeof vi.fn>
}

async function mountPage(
  page: typeof OrderListPage,
  url: string,
  actor: Actor,
  listSaleOrders = vi.fn().mockResolvedValue(reply([CARD_ORDER, LESSON_ORDER])),
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/front/orders', component: OrderListPage },
      { path: '/front/orders/:orderId', component: { template: '<div>员工详情 {{ $route.params.orderId }}</div>' } },
      { path: '/orders', component: MyOrderListPage },
      { path: '/orders/:orderId', component: { template: '<div>会员详情 {{ $route.params.orderId }}</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  const wrapper = mount(page, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [salesApiKey as symbol]: { listSaleOrders, getSaleOrder: vi.fn() } as unknown as SalesApi,
        // 列表页从应用上下文取当前账号放进查询键。
        [appContextKey as symbol]: { auth: { actor: ref(actor) }, fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, listSaleOrders }
}

const mountEmployee = (url = '/front/orders', listSaleOrders?: Parameters<typeof mountPage>[3], queryClient?: Parameters<typeof mountPage>[4]) =>
  mountPage(OrderListPage, url, RECEPTIONIST, listSaleOrders, queryClient)
const mountMember = (url = '/orders', listSaleOrders?: Parameters<typeof mountPage>[3], queryClient?: Parameters<typeof mountPage>[4]) =>
  mountPage(MyOrderListPage, url, MEMBER, listSaleOrders, queryClient)

async function go(wrapper: VueWrapper, url: string): Promise<void> {
  await wrapper.vm.$router.replace(url)
  await flushPromises()
}

describe('订单查询页（员工，模拟响应）', () => {
  it('首次加载先显示加载反馈，随后按编号、会员、种类、金额、售出时间与操作者渲染每一行', async () => {
    let resolve!: (value: ReturnType<typeof reply>) => void
    const pending = new Promise<ReturnType<typeof reply>>(done => { resolve = done })
    const listSaleOrders = vi.fn().mockReturnValue(pending)
    const { wrapper } = await mountEmployee('/front/orders', listSaleOrders)
    expect(listSaleOrders).toHaveBeenCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(wrapper.get('[role="status"]').text()).toBe('正在加载订单列表…')

    resolve(reply([CARD_ORDER, LESSON_ORDER]))
    await flushPromises()
    expect(wrapper.find('.loading').exists()).toBe(false)
    const rows = wrapper.findAll('tbody tr').map(row => row.text())
    expect(rows[0]).toMatch(/^30112健身房卡1280\.002026-12-01 10:303详情$/)
    expect(rows[1]).toContain('私教课包')
    expect(rows[1]).toContain('3200.00')
    expect(wrapper.text()).toContain('共 2 笔订单')
    expect(wrapper.text()).toContain('时间按浏览器时区显示；日期筛选按门店营业时区计算。')
  })

  it('筛选集合：编号与日期提交后写地址栏（日期存原值），请求的结束日期加一天并回到第一页', async () => {
    const { wrapper, router, listSaleOrders } = await mountEmployee('/front/orders?page=3')
    expect(listSaleOrders).toHaveBeenLastCalledWith({ page: 3, pageSize: 20 }, expect.any(AbortSignal))

    await wrapper.get('input[aria-label="会员编号"]').setValue('12')
    await wrapper.get('input[aria-label="操作者编号"]').setValue('3')
    await wrapper.get('#order-filter-start').setValue('2026-12-01')
    await wrapper.get('#order-filter-end').setValue('2026-12-05')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    // 地址栏存用户填的原值（含首尾的自然日区间），页码回到 1。
    expect(router.currentRoute.value.query).toEqual({ memberId: '12', operatorId: '3', start: '2026-12-01', end: '2026-12-05' })
    // 请求的结束日期是界面区间的后一天，对齐接口的前含后不含。
    expect(listSaleOrders).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, memberId: '12', operatorId: '3', start: '2026-12-01', end: '2026-12-06' }, expect.any(AbortSignal))
    expect(wrapper.get('.board__cell--filter').text()).toContain('2026-12-01 至 2026-12-05')
  })

  it('种类分段立即生效，带着未提交的编号草稿一起进入地址栏与请求', async () => {
    const { wrapper, router, listSaleOrders } = await mountEmployee('/front/orders')
    await wrapper.get('input[aria-label="会员编号"]').setValue('14')
    await wrapper.findAll('.seg button')[1]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ memberId: '14', kind: 'gym_card' })
    expect(listSaleOrders).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, memberId: '14', kind: 'gym_card' }, expect.any(AbortSignal))
    expect(wrapper.findAll('.seg button').map(button => [button.text(), button.attributes('aria-pressed')]))
      .toEqual([['全部', 'false'], ['健身房卡', 'true'], ['私教课包', 'false']])
  })

  it('编号只保留数字；编号不合法或日期只填一个时禁用「查询」并说明原因，不写地址栏', async () => {
    const { wrapper, router, listSaleOrders } = await mountEmployee('/front/orders?memberId=12')
    const idInput = wrapper.get('input[aria-label="会员编号"]')
    await idInput.setValue('34a')
    expect((idInput.element as HTMLInputElement).value).toBe('34')
    await idInput.setValue('0')
    expect(wrapper.text()).toContain('会员编号应是不以 0 开头的正整数。')
    expect(wrapper.get('form.filters button[type="submit"]').attributes('disabled')).toBeDefined()
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ memberId: '12' })

    await idInput.setValue('')
    await wrapper.get('input[aria-label="操作者编号"]').setValue('05')
    expect(wrapper.text()).toContain('操作者编号应是不以 0 开头的正整数。')
    await wrapper.get('input[aria-label="操作者编号"]').setValue('')

    await wrapper.get('#order-filter-start').setValue('2026-12-01')
    expect(wrapper.text()).toContain('请填写开始和结束日期。')
    await wrapper.get('#order-filter-end').setValue('2026-11-30')
    expect(wrapper.text()).toContain('结束日期不能早于开始日期。')
    await wrapper.findAll('.seg button')[2]!.trigger('click')
    await flushPromises()
    // 校验不通过时种类分段同样不提交。
    expect(router.currentRoute.value.query).toEqual({ memberId: '12' })
    expect(listSaleOrders).toHaveBeenCalledTimes(1)
  })

  it('判空口径：空库与筛选无结果各有说法，列表不出现「订单不存在」；清除筛选还原地址栏与草稿', async () => {
    const { wrapper, router } = await mountEmployee('/front/orders', vi.fn().mockResolvedValue(reply([], 0)))
    expect(wrapper.text()).toContain('还没有销售订单')
    expect(wrapper.text()).not.toContain('订单不存在')

    await go(wrapper, '/front/orders?kind=gym_card&start=2026-12-01&end=2026-12-05&page=2')
    expect(wrapper.text()).toContain('没有找到匹配的订单')
    // 地址栏有筛选时输入框草稿跟随；空状态里的「清除筛选」一并清掉。
    expect((wrapper.get('input[aria-label="会员编号"]').element as HTMLInputElement).value).toBe('')
    await wrapper.get('#order-filter-start').setValue('2026-12-07')
    await wrapper.get('.state button').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect((wrapper.get('#order-filter-start').element as HTMLInputElement).value).toBe('')
  })

  it('越界空页在守卫跳回第 1 页前显示越界文案，不显示空库说法', async () => {
    let resolve!: (value: ReturnType<typeof reply>) => void
    const pending = new Promise<ReturnType<typeof reply>>(done => { resolve = done })
    const { wrapper, router } = await mountEmployee('/front/orders?page=99', vi.fn().mockReturnValue(pending))
    // 把越界守卫的跳转换成不跳转的替身，页面停在越界空页上：这一刻的空状态说法与空库不同。
    const replace = vi.spyOn(router, 'replace').mockResolvedValue(undefined)
    resolve(reply([], 128, 99, 20))
    await flushPromises()
    expect(replace).toHaveBeenCalledTimes(1)
    expect(wrapper.get('.board__big').text()).toBe('128')
    const empty = wrapper.get('.state--empty')
    expect(empty.get('h2').text()).toBe('这一页没有订单记录')
    expect(empty.get('p').text()).toBe('页码超出了范围，正在回到第 1 页。')
  })

  it('地址栏页码超出范围时回到第 1 页，按第 1 页的结果渲染', async () => {
    // 第 99 页是空页，回第 1 页后有数据；列表对空页与空库分开说话。
    const listSaleOrders = vi.fn((query: { page: number }) =>
      Promise.resolve(query.page === 1 ? reply([CARD_ORDER], 128, 1, 20) : reply([], 128, query.page, 20)))
    const { wrapper, router } = await mountEmployee('/front/orders?page=99', listSaleOrders)
    expect(listSaleOrders).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(router.currentRoute.value.query).toEqual({})
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
    expect(listSaleOrders).toHaveBeenCalledTimes(2)

    // 两条列表路由不共用缓存（查询键带入口模式）：员工入口的越界空页不会让会员入口在挂载时改写地址栏。
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const first = await mountEmployee('/front/orders?page=9', vi.fn().mockResolvedValue(reply([], 0, 9, 20)), queryClient)
    first.wrapper.unmount()
    const member = await mountMember('/orders?page=9', vi.fn().mockResolvedValue(reply([CARD_ORDER], 1, 9, 20)), queryClient)
    expect(member.router.currentRoute.value.query).toEqual({ page: '9' })
  })

  it('翻页后的失败用替换式错误态；已有结果后刷新失败保留表格并在上方提示', async () => {
    const listSaleOrders = vi.fn()
      .mockResolvedValueOnce(reply([CARD_ORDER]))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      // 意外异常按合同映射是 500、动作 exit。
      .mockRejectedValueOnce(failure(500, '服务暂时不可用，请联系维护人员检查。', 'ValueError', 'exit'))
    const { wrapper, queryClient } = await mountEmployee('/front/orders', listSaleOrders)
    await queryClient.refetchQueries({ queryKey: ['saleOrders'] })
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('订单列表刷新失败')
    // 记分牌、表格与分页都保留。
    expect(wrapper.get('.board__big').text()).toBe('1')
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)

    await go(wrapper, '/front/orders?page=2')
    // 翻页后的失败没有当前页的结果，用替换式的错误态：不保留上一页的表格，记分牌也撤掉。
    const replaced = wrapper.get('[role="alert"]')
    expect(replaced.text()).toContain('订单列表加载失败')
    expect(wrapper.find('tbody').exists()).toBe(false)
    expect(wrapper.find('.board').exists()).toBe(false)
  })

  it('分页与每页条数写回地址栏；行尾「详情」进入员工的订单详情路由', async () => {
    const { wrapper, router, listSaleOrders } = await mountEmployee('/front/orders?pageSize=50', vi.fn().mockResolvedValue(reply([CARD_ORDER, LESSON_ORDER], 128, 1, 50)))
    expect(listSaleOrders).toHaveBeenLastCalledWith({ page: 1, pageSize: 50 }, expect.any(AbortSignal))
    expect(wrapper.text()).toContain('共 128 笔订单')

    await wrapper.findAll('.pages button').at(-1)!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ page: '2', pageSize: '50' })
    expect(listSaleOrders).toHaveBeenLastCalledWith({ page: 2, pageSize: 50 }, expect.any(AbortSignal))

    // 每页条数切换写回地址栏并回到第 1 页（写法照会员列表页的用例）。
    await wrapper.get('select').setValue('100')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ pageSize: '100' })
    expect(listSaleOrders).toHaveBeenLastCalledWith({ page: 1, pageSize: 100 }, expect.any(AbortSignal))

    expect(wrapper.get('tbody tr .c-action a').attributes('href')).toBe('/front/orders/301')
  })
})

describe('我的订单页（会员，模拟响应）', () => {
  it('没有会员与操作者筛选，请求不带编号参数；空库文案面向会员', async () => {
    const { wrapper, listSaleOrders } = await mountMember('/orders', vi.fn().mockResolvedValue(reply([], 0)))
    expect(wrapper.find('input[aria-label="会员编号"]').exists()).toBe(false)
    expect(wrapper.find('input[aria-label="操作者编号"]').exists()).toBe(false)
    expect(listSaleOrders).toHaveBeenCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(wrapper.text()).toContain('还没有订单')
  })

  it('地址栏里的会员与操作者编号被忽略：服务端自动只查本人', async () => {
    const { wrapper, router, listSaleOrders } = await mountMember('/orders?memberId=14&operatorId=4')
    expect(listSaleOrders).toHaveBeenCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(wrapper.find('input[aria-label="会员编号"]').exists()).toBe(false)

    await wrapper.findAll('.seg button')[2]!.trigger('click')
    await flushPromises()
    await wrapper.get('#order-filter-start').setValue('2026-12-01')
    await wrapper.get('#order-filter-end').setValue('2026-12-03')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ kind: 'lesson_package', start: '2026-12-01', end: '2026-12-03' })
    expect(listSaleOrders).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, kind: 'lesson_package', start: '2026-12-01', end: '2026-12-04' }, expect.any(AbortSignal))
  })

  it('日期只填一个时禁用「查询」，会员态同样拦截', async () => {
    const { wrapper, router, listSaleOrders } = await mountMember('/orders')
    await wrapper.get('#order-filter-end').setValue('2026-12-05')
    expect(wrapper.text()).toContain('请填写开始和结束日期。')
    expect(wrapper.get('form.filters button[type="submit"]').attributes('disabled')).toBeDefined()
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect(listSaleOrders).toHaveBeenCalledTimes(1)
  })

  it('行尾「详情」进入会员的订单详情路由', async () => {
    const { wrapper } = await mountMember('/orders')
    expect(wrapper.get('tbody tr .c-action a').attributes('href')).toBe('/orders/301')
  })

  it('会员账号没有会员档案时接口返回 403：列表走通用读取失败态', async () => {
    const { wrapper } = await mountMember('/orders', vi.fn().mockRejectedValue(failure(403, '当前登录身份缺少会员档案', 'PermissionDenied')))
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('订单列表加载失败')
    expect(alert.text()).toContain('当前登录身份缺少会员档案')
  })
})
