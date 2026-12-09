import { describe, expect, it, vi } from 'vitest'
import type { ApiClient } from '../../src/shared/api/client'
import { createSalesApi, type SaleOrderQuery } from '../../src/features/sales/api'
import type { GymCardSaleResult, SaleOrder } from '../../src/features/sales/types'
import {
  addOneDay, isCalendarDate, parseSaleOrderListQuery, saleOrderDetailKey, saleOrderListKey,
  toSaleOrderListParams, toSaleOrderLocationQuery, toSaleOrderRequestParams,
} from '../../src/features/sales/query'

const SOLD_AT = '2026-12-01T02:30:00Z'
const ORDER: SaleOrder = { id: '301', memberId: '12', kind: 'gym_card', totalAmount: '1280.00', soldAt: SOLD_AT, operatorId: '3' }

describe('销售订单 API 适配', () => {
  it('列表请求带筛选与分页参数和中止信号', async () => {
    const request = vi.fn().mockResolvedValue({ items: [ORDER], total: 1, page: 2, pageSize: 50 })
    const api = createSalesApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    const query: SaleOrderQuery = {
      page: 2, pageSize: 50, memberId: '12', kind: 'lesson_package', operatorId: '3',
      start: '2026-12-01', end: '2026-12-02',
    }
    const page = await api.listSaleOrders(query, controller.signal)
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/sale-orders', params: query, signal: controller.signal })
    // 响应体原样返回，不加工：列表的 Page 形状由页面读取。
    expect(page).toEqual({ items: [ORDER], total: 1, page: 2, pageSize: 50 })
  })

  it('未提供的筛选参数不进请求参数', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 20 })
    const api = createSalesApi({ request } as unknown as ApiClient)
    await api.listSaleOrders({ page: 1, pageSize: 20 })
    expect(request.mock.calls[0]![0].params).toEqual({ page: 1, pageSize: 20 })
    expect(request.mock.calls[0]![0].signal).toBeUndefined()
  })

  it('详情请求用路径编号并带中止信号，响应体原样返回', async () => {
    const detail = {
      order: ORDER,
      items: [],
      payment: { id: '401', saleOrderId: '301', memberId: '12', amount: '1280.00', method: 'cash', paidAt: SOLD_AT, operatorId: '3' },
      gymCards: [],
      lessonPackages: [],
      giftGrants: [],
    }
    const request = vi.fn().mockResolvedValue(detail)
    const api = createSalesApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    const result = await api.getSaleOrder('9007199254740993', controller.signal)
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/sale-orders/9007199254740993', signal: controller.signal })
    expect(result).toBe(detail)
  })
})

describe('订单列表的地址栏与请求参数换算', () => {
  it('isCalendarDate 只接受真实公历日期，addOneDay 正确跨月、跨年与闰日', () => {
    expect(isCalendarDate('2026-12-09')).toBe(true)
    expect(isCalendarDate('2026-02-29')).toBe(false)
    expect(isCalendarDate('2028-02-29')).toBe(true)
    expect(isCalendarDate('2026-13-01')).toBe(false)
    expect(isCalendarDate('2026-12-9')).toBe(false)
    expect(isCalendarDate('')).toBe(false)
    expect(addOneDay('2026-12-31')).toBe('2027-01-01')
    expect(addOneDay('2028-02-28')).toBe('2028-02-29')
    expect(addOneDay('2026-02-28')).toBe('2026-03-01')
  })

  it('解析地址栏：无效值回落默认，日期不成对、倒序或都是 9999-12-31 时置空', () => {
    expect(parseSaleOrderListQuery({}, 'employee')).toEqual({
      page: 1, pageSize: 20, memberId: '', kind: 'all', operatorId: '', start: '', end: '',
    })
    expect(parseSaleOrderListQuery({ page: '3', pageSize: '50', memberId: '12', kind: 'gym_card', operatorId: '3', start: '2026-12-01', end: '2026-12-31' }, 'employee'))
      .toEqual({ page: 3, pageSize: 50, memberId: '12', kind: 'gym_card', operatorId: '3', start: '2026-12-01', end: '2026-12-31' })
    expect(parseSaleOrderListQuery({ page: '0', pageSize: '101', memberId: '012', kind: 'card' }, 'employee'))
      .toEqual({ page: 1, pageSize: 20, memberId: '', kind: 'all', operatorId: '', start: '', end: '' })
    // 只填一个日期、开始晚于结束、起止都是 9999-12-31：窗口发不出去，两个都置空。
    expect(parseSaleOrderListQuery({ start: '2026-12-01' }, 'employee').start).toBe('')
    expect(parseSaleOrderListQuery({ start: '2026-12-02', end: '2026-12-01' }, 'employee').start).toBe('')
    expect(parseSaleOrderListQuery({ start: '9999-12-31', end: '9999-12-31' }, 'employee').end).toBe('')
    // 会员态忽略地址栏里的会员与操作者编号：服务端自动只查本人。
    expect(parseSaleOrderListQuery({ memberId: '12', operatorId: '3' }, 'member'))
      .toEqual({ page: 1, pageSize: 20, memberId: '', kind: 'all', operatorId: '', start: '', end: '' })
  })

  it('写回地址栏：默认值不带参数，会员态不写编号，日期存用户填的原值', () => {
    expect(toSaleOrderLocationQuery({ page: 1, pageSize: 20, memberId: '', kind: 'all', operatorId: '', start: '', end: '' }, 'employee')).toEqual({})
    const employee = toSaleOrderLocationQuery({ page: 2, pageSize: 50, memberId: '12', kind: 'lesson_package', operatorId: '3', start: '2026-12-01', end: '2026-12-05' }, 'employee')
    expect(employee).toEqual({ page: '2', pageSize: '50', memberId: '12', kind: 'lesson_package', operatorId: '3', start: '2026-12-01', end: '2026-12-05' })
    const member = toSaleOrderLocationQuery({ page: 1, pageSize: 20, memberId: '12', kind: 'gym_card', operatorId: '3', start: '', end: '' }, 'member')
    expect(member).toEqual({ kind: 'gym_card' })
  })

  it('转为请求参数：结束日期加一天对齐前含后不含，9999-12-31 原样发送，空筛选不带', () => {
    expect(toSaleOrderListParams({ page: 1, pageSize: 20, memberId: '', kind: 'all', operatorId: '', start: '2026-12-01', end: '2026-12-05' }, 'employee'))
      .toEqual({ page: 1, pageSize: 20, start: '2026-12-01', end: '2026-12-06' })
    expect(toSaleOrderListParams({ page: 1, pageSize: 20, memberId: '12', kind: 'gym_card', operatorId: '3', start: '2026-12-30', end: '9999-12-31' }, 'employee'))
      .toEqual({ page: 1, pageSize: 20, memberId: '12', kind: 'gym_card', operatorId: '3', start: '2026-12-30', end: '9999-12-31' })
    expect(toSaleOrderListParams({ page: 2, pageSize: 50, memberId: '', kind: 'all', operatorId: '', start: '', end: '' }, 'member'))
      .toEqual({ page: 2, pageSize: 50 })
  })

  it('查询键带账号与含入口模式的参数；请求参数剥掉只进键的 mode', () => {
    const params = { page: 1, pageSize: 20, memberId: '12', kind: 'gym_card' as const, operatorId: '3', start: '', end: '', mode: 'employee' as const }
    expect(saleOrderListKey('3', params)).toEqual(['saleOrders', '3', params])
    expect(saleOrderDetailKey('3', '301')).toEqual(['saleOrder', '3', '301'])
    expect(toSaleOrderRequestParams(params)).toEqual({ page: 1, pageSize: 20, memberId: '12', kind: 'gym_card', operatorId: '3', start: '', end: '' })
  })
})

describe('销售办理 API 适配', () => {
  const REQUEST_ID = '550e8400-e29b-41d4-a716-446655440000'
  const CARD_RESULT: GymCardSaleResult = {
    order: ORDER,
    item: { id: '351', saleOrderId: '301', kind: 'gym_card', productId: '11', productName: '单月健身卡', quantity: 1, unitPrice: '1280.00', lineAmount: '1280.00' },
    payment: { id: '401', saleOrderId: '301', memberId: '12', amount: '1280.00', method: 'cash', paidAt: SOLD_AT, operatorId: '3' },
    card: {
      kind: 'duration', id: '501', memberId: '12', productId: '11', name: '单月健身卡', validDays: 30, startPolicy: 'append',
      validFrom: '2026-12-15', validUntil: '2027-01-14', status: 'active',
      origin: { originKind: 'purchase', saleOrderId: '301', saleItemId: '351' }, createdAt: SOLD_AT, updatedAt: SOLD_AT,
    },
  }

  it('售卡命令：按合同载荷键序发送会员、产品、付款方式与请求编号，不带金额，响应体原样返回', async () => {
    const request = vi.fn().mockResolvedValue(CARD_RESULT)
    const sales = createSalesApi({ request } as unknown as ApiClient)
    const result = await sales.sellGymCard({ memberId: '12', gymCardProductId: '11', method: 'cash' }, REQUEST_ID)
    // 请求体字段顺序与合同载荷一致（键序参与后端的载荷指纹），金额由服务端计算、不在请求里。
    expect(request).toHaveBeenCalledWith({
      method: 'POST', url: '/sales/gym-cards',
      data: { memberId: '12', gymCardProductId: '11', method: 'cash', requestId: REQUEST_ID },
    })
    expect(result).toBe(CARD_RESULT)
  })

  it('售课包命令：产品键名换成课包编号，其余同售卡', async () => {
    const request = vi.fn().mockResolvedValue(null)
    const sales = createSalesApi({ request } as unknown as ApiClient)
    await sales.sellLessonPackage({ memberId: '12', lessonPackageProductId: '21', method: 'transfer' }, REQUEST_ID)
    expect(request).toHaveBeenCalledWith({
      method: 'POST', url: '/sales/lesson-packages',
      data: { memberId: '12', lessonPackageProductId: '21', method: 'transfer', requestId: REQUEST_ID },
    })
  })

  it('两条核实只发 GET、用请求编号拼路径，不带取消信号', async () => {
    const request = vi.fn().mockResolvedValue(CARD_RESULT)
    const sales = createSalesApi({ request } as unknown as ApiClient)
    await sales.verifyGymCardSale(REQUEST_ID)
    await sales.verifyLessonPackageSale(REQUEST_ID)
    expect(request.mock.calls[0]![0]).toEqual({ method: 'GET', url: `/sales/gym-cards/by-request/${REQUEST_ID}` })
    expect(request.mock.calls[1]![0]).toEqual({ method: 'GET', url: `/sales/lesson-packages/by-request/${REQUEST_ID}` })
  })

  it('两条候选产品列表只取在售的第一页并带中止信号', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 100 })
    const sales = createSalesApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    await sales.listGymCardProducts(controller.signal)
    await sales.listLessonPackageProducts(controller.signal)
    expect(request.mock.calls[0]![0]).toEqual({
      method: 'GET', url: '/gym-card-products', params: { page: 1, pageSize: 100, isActive: true }, signal: controller.signal,
    })
    expect(request.mock.calls[1]![0]).toEqual({
      method: 'GET', url: '/lesson-package-products', params: { page: 1, pageSize: 100, isActive: true }, signal: controller.signal,
    })
  })

  it('候选产品方法不接请求参数也不发多余字段', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 100 })
    const sales = createSalesApi({ request } as unknown as ApiClient)
    await sales.listGymCardProducts()
    expect(request.mock.calls[0]![0].params).toEqual({ page: 1, pageSize: 100, isActive: true })
    expect(request.mock.calls[0]![0].signal).toBeUndefined()
  })
})
