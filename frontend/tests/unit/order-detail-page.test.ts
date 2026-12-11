import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import OrderDetailPage from '../../src/features/sales/pages/OrderDetailPage.vue'
import { appContextKey } from '../../src/app/context'
import { salesApiKey, type SalesApi } from '../../src/features/sales/api'
import type { SaleOrderDetail } from '../../src/features/sales/types'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor } from '../../src/shared/api/types'

// 单元测试固定在 UTC+8 运行（vitest.config.ts 的 test.env.TZ）；2026-12-01T02:30:00Z 显示为 2026-12-01 10:30。
const SOLD_AT = '2026-12-01T02:30:00Z'
const ADMIN: Actor = { accountId: '1', role: 'admin', memberId: null, coachId: null }
const RECEPTIONIST: Actor = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const MEMBER: Actor = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const CREATED = '2026-12-01T02:30:05Z'

/** 一笔售课包订单：一个项目、一笔付款、两张卡（次卡购买、期限卡赠送）、一个长期课包与两条赠送记录。 */
const DETAIL: SaleOrderDetail = {
  order: { id: '301', memberId: '12', kind: 'lesson_package', totalAmount: '4480.00', soldAt: SOLD_AT, operatorId: '3' },
  items: [
    { id: '351', saleOrderId: '301', kind: 'lesson_package', productId: '21', productName: '体态改善 10 节私教课包', quantity: 1, unitPrice: '3200.00', lineAmount: '3200.00' },
    { id: '352', saleOrderId: '301', kind: 'gym_card', productId: '11', productName: '十次入场卡', quantity: 1, unitPrice: '1280.00', lineAmount: '1280.00' },
  ],
  payment: { id: '401', saleOrderId: '301', memberId: '12', amount: '4480.00', method: 'transfer', paidAt: SOLD_AT, operatorId: '3' },
  gymCards: [
    {
      kind: 'visit', id: '501', memberId: '12', productId: '11', name: '十次入场卡',
      totalEntries: 10, remainingEntries: 10, status: 'active',
      origin: { originKind: 'purchase', saleOrderId: '301', saleItemId: '352' }, createdAt: CREATED, updatedAt: CREATED,
    },
    {
      kind: 'duration', id: '502', memberId: '12', productId: '12', name: '单月健身卡',
      validDays: 30, startPolicy: 'append', validFrom: '2026-12-06', validUntil: '2027-01-05', status: 'active',
      origin: { originKind: 'gift', giftGrantId: '601', triggerSaleOrderId: '301', triggerSaleItemId: '351', giftRuleId: '71' },
      createdAt: CREATED, updatedAt: CREATED,
    },
  ],
  lessonPackages: [
    {
      id: '801', memberId: '12', productId: '21', saleOrderId: '301', saleItemId: '351', name: '体态改善 10 节私教课包',
      totalLessons: 10, remainingLessons: 10, reservedLessons: 0, validFrom: '2026-12-06', validUntil: null, status: 'active',
      createdAt: CREATED, updatedAt: CREATED,
    },
  ],
  giftGrants: [
    { id: '601', memberId: '12', triggerSaleOrderId: '301', triggerSaleItemId: '351', giftRuleId: '71', sequence: 1, gymCardId: '502', grantedAt: CREATED },
    { id: '602', memberId: '12', triggerSaleOrderId: '301', triggerSaleItemId: '351', giftRuleId: '71', sequence: 2, gymCardId: '503', grantedAt: CREATED },
  ],
}

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  getSaleOrder: ReturnType<typeof vi.fn>
}

async function mountDetail(url: string, actor: Actor, getSaleOrder = vi.fn().mockResolvedValue(DETAIL)): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/front/orders/:orderId', component: OrderDetailPage },
      { path: '/orders/:orderId', component: OrderDetailPage },
      { path: '/front/members/:memberId', component: { template: '<div>会员档案 {{ $route.params.memberId }}</div>' } },
      { path: '/front/orders', component: { template: '<div>订单查询</div>' } },
      { path: '/orders', component: { template: '<div>我的订单</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount(OrderDetailPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [salesApiKey as symbol]: { listSaleOrders: vi.fn(), getSaleOrder } as unknown as SalesApi,
        // 详情页从应用上下文取账号放进查询键、取角色决定「查看会员档案」的可见性。
        [appContextKey as symbol]: { auth: reactive({ actor }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, getSaleOrder }
}

describe('订单详情页（模拟响应）', () => {
  it('首次加载先显示加载反馈，随后渲染订单头、销售项目与付款各节', async () => {
    let resolve!: (value: SaleOrderDetail) => void
    const pending = new Promise<SaleOrderDetail>(done => { resolve = done })
    const getSaleOrder = vi.fn().mockReturnValue(pending)
    const { wrapper } = await mountDetail('/front/orders/301', RECEPTIONIST, getSaleOrder)
    expect(getSaleOrder).toHaveBeenCalledWith('301', expect.any(AbortSignal))
    expect(wrapper.get('[role="status"]').text()).toBe('正在加载订单详情…')

    resolve(DETAIL)
    await flushPromises()
    expect(wrapper.find('.loading').exists()).toBe(false)
    const head = wrapper.get('.sheet.detail .kv').text()
    expect(head).toContain('301')
    expect(head).toContain('私教课包')
    expect(head).toContain('4480.00')
    expect(head).toContain('2026-12-01 10:30')
    expect(head).toContain('操作者编号')

    const items = wrapper.get('table.order-items tbody').text()
    expect(items).toContain('体态改善 10 节私教课包')
    expect(items).toContain('3200.00')
    expect(items).toContain('1280.00')

    const payment = wrapper.findAll('.sheet.detail')[1]!.text()
    expect(payment).toContain('转账')
    expect(payment).toContain('4480.00')
    expect(wrapper.text()).toContain('时间按浏览器时区显示。')
  })

  it('产生的卡区分期限卡与次卡：期限卡显示服务端生效期与策略，次卡显示次数，来源区分购买与赠送', async () => {
    const { wrapper } = await mountDetail('/front/orders/301', RECEPTIONIST)
    const rows = wrapper.get('table.order-cards tbody').findAll('tr')
    const visit = rows[0]!.text()
    expect(visit).toContain('十次入场卡')
    expect(visit).toContain('次卡')
    expect(visit).toContain('共 10 次，剩余 10 次')
    expect(visit).toContain('购买自本订单')
    const duration = rows[1]!.text()
    expect(duration).toContain('单月健身卡')
    expect(duration).toContain('期限卡')
    expect(duration).toContain('2026-12-06 至 2027-01-05（并入现有有效期）')
    expect(duration).toContain('赠送')
  })

  it('私教课包显示课节数与有效期，不设期限的显示「长期」', async () => {
    const { wrapper } = await mountDetail('/front/orders/301', RECEPTIONIST)
    const row = wrapper.get('table.order-packages tbody tr')
    expect(row.text()).toContain('体态改善 10 节私教课包')
    expect(row.findAll('td.c-count').map(cell => cell.text())).toEqual(['10', '10'])
    expect(row.text()).toContain('长期（自 2026-12-06 起）')
  })

  it('赠送记录按序号列出赠卡编号与对应卡名称；编号对不上卡时留占位', async () => {
    const { wrapper } = await mountDetail('/front/orders/301', RECEPTIONIST)
    const rows = wrapper.get('table.order-grants tbody').findAll('tr')
    expect(rows).toHaveLength(2)
    expect(rows[0]!.get('td.c-seq').text()).toBe('1')
    expect(rows[0]!.text()).toContain('502')
    expect(rows[0]!.text()).toContain('单月健身卡')
    // 第二条记录指向的卡不在本单的卡列表里，显示占位符而不是空白。
    expect(rows[1]!.text()).toContain('503')
    expect(rows[1]!.text()).toContain('—')
  })

  it('前台与管理员看到「查看会员档案」链接，会员不显示；返回入口随角色不同', async () => {
    const front = await mountDetail('/front/orders/301', RECEPTIONIST)
    const memberLink = front.wrapper.get('.sheet.detail .btn-secondary')
    expect(memberLink.text()).toBe('查看会员档案')
    expect(memberLink.attributes('href')).toBe('/front/members/12')
    expect(front.wrapper.get('.back').attributes('href')).toBe('/front/orders')

    const admin = await mountDetail('/front/orders/301', ADMIN)
    expect(admin.wrapper.get('.sheet.detail .btn-secondary').text()).toBe('查看会员档案')

    const own = await mountDetail('/orders/301', MEMBER)
    const buttons = own.wrapper.findAll('.sheet.detail .btn-secondary')
    expect(buttons).toHaveLength(0)
    expect(own.wrapper.get('.back').attributes('href')).toBe('/orders')
  })

  it('404 与编号不合法都显示「订单不存在」空态，附返回入口', async () => {
    const missing = await mountDetail('/front/orders/999', RECEPTIONIST, vi.fn().mockRejectedValue(failure(404, '订单不存在', 'NotFoundError')))
    expect(missing.wrapper.text()).toContain('订单不存在')
    expect(missing.wrapper.text()).toContain('这笔订单不存在，或当前账号无法查看。')
    expect(missing.wrapper.get('.state a').attributes('href')).toBe('/front/orders')

    const invalid = await mountDetail('/front/orders/0abc', MEMBER)
    expect(invalid.wrapper.text()).toContain('订单编号应是不以 0 开头的正整数')
    expect(invalid.wrapper.text()).toContain('订单不存在')
    expect(invalid.wrapper.get('.state a').attributes('href')).toBe('/orders')
    expect(invalid.getSaleOrder).not.toHaveBeenCalled()
  })

  it('会员账号没有会员档案时接口返回 403：详情走通用读取失败态，不误报「订单不存在」', async () => {
    const denied = await mountDetail('/orders/301', MEMBER, vi.fn().mockRejectedValue(failure(403, '当前登录身份缺少会员档案', 'PermissionDenied')))
    const alert = denied.wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('订单详情加载失败')
    expect(alert.text()).toContain('当前登录身份缺少会员档案')
    expect(denied.wrapper.text()).not.toContain('订单不存在')
  })

  it('首次加载失败用替换式错误态并可重试；已有结果后刷新失败保留各节', async () => {
    const getSaleOrder = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(DETAIL)
    const first = await mountDetail('/front/orders/301', RECEPTIONIST, getSaleOrder)
    const alert = first.wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('订单详情加载失败')
    expect(first.wrapper.find('table').exists()).toBe(false)

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(first.wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(first.wrapper.find('table.order-items tbody tr').exists()).toBe(true)

    // 已有详情后刷新失败：各节保留，只在上方补原因。
    getSaleOrder.mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
    await first.queryClient.refetchQueries({ queryKey: ['saleOrder'] })
    await flushPromises()
    const refresh = first.wrapper.get('[role="alert"]')
    expect(refresh.text()).toContain('订单详情刷新失败')
    expect(first.wrapper.find('table.order-items tbody tr').exists()).toBe(true)
  })
})
