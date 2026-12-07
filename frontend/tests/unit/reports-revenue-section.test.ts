import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import RevenueSection from '../../src/features/reports/components/RevenueSection.vue'
import { reportsApiKey, type ReportsApi, type RevenueView } from '../../src/features/reports/api'

const FIRST: RevenueView = {
  window: { start: '2026-01-01T16:00:00Z', end: '2026-02-01T16:00:00Z' },
  totalPaymentCount: 128,
  totalAmount: '12345.00',
  breakdowns: [
    { saleKind: 'gym_card', paymentCount: 100, totalAmount: '10000.00' },
    { saleKind: 'lesson_package', paymentCount: 28, totalAmount: '2345.00' },
  ],
}
const SECOND: RevenueView = {
  window: { start: '2026-03-01T16:00:00Z', end: '2026-04-01T16:00:00Z' },
  totalPaymentCount: 7,
  totalAmount: '999.00',
  breakdowns: [
    { saleKind: 'gym_card', paymentCount: 5, totalAmount: '900.00' },
    { saleKind: 'lesson_package', paymentCount: 2, totalAmount: '99.00' },
  ],
}

function deferred() {
  let resolve!: (value: RevenueView) => void
  const promise = new Promise<RevenueView>(done => { resolve = done })
  return { promise, resolve }
}

/** 只挂营收分区：参数由 props 传入，换 params 即触发 keepPreviousData 的重新请求。 */
function mountSection(getRevenue: ReturnType<typeof vi.fn>) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount(RevenueSection, {
    global: {
      plugins: [[VueQueryPlugin, { queryClient }]],
      provide: { [reportsApiKey as symbol]: { getRevenue } as unknown as ReportsApi },
    },
    props: {
      params: { start: '2026-01-01', end: '2026-02-01' },
      from: '2026-01-01',
      to: '2026-01-31',
      owner: 'admin-4',
      exporting: false,
      notice: null,
    },
  })
  return wrapper
}

describe('营收分区（模拟响应）', () => {
  it('改日期范围的重新请求期间显示「正在更新…」，分类表保留上一份数据；完成后提示消失、内容更新', async () => {
    const first = deferred()
    const second = deferred()
    const getRevenue = vi.fn()
      .mockImplementationOnce(() => first.promise)
      .mockImplementationOnce(() => second.promise)
    const wrapper = mountSection(getRevenue)

    first.resolve(FIRST)
    await flushPromises()
    expect(wrapper.get('.board__big').text()).toBe('12,345.00')
    expect(wrapper.find('.updating').exists()).toBe(false)

    await wrapper.setProps({
      params: { start: '2026-03-01', end: '2026-04-01' },
      from: '2026-03-01',
      to: '2026-03-31',
    })
    // 重新请求由 vue-query 的 notifyManager 异步调度，轮询等它启动
    await vi.waitFor(() => {
      expect(wrapper.get('.updating').attributes('role')).toBe('status')
      expect(wrapper.get('.updating').text()).toBe('正在更新…')
    })
    // 重新请求挂起：表右上提示可见，表格仍是上一份数据，记分牌金额与笔数变骨架条（标签仍是三个固定格）
    const rows = wrapper.findAll('tbody tr').map(row => row.text())
    expect(rows).toHaveLength(2)
    expect(rows[0]).toContain('100')
    expect(rows[0]).toContain('10,000.00')
    expect(wrapper.findAll('.board__label').map(label => label.text())).toEqual(['实收合计', '收款笔数', '日期范围'])
    expect(wrapper.get('.board__big').text()).toBe('')
    expect(wrapper.find('.skeleton').exists()).toBe(true)

    second.resolve(SECOND)
    // 提示消失与新数据渲染是同一次状态更新，等新数据出现后再核对提示已消失
    await vi.waitFor(() => {
      expect(wrapper.get('.board__big').text()).toBe('999.00')
    })
    expect(wrapper.find('.updating').exists()).toBe(false)
    const updatedRows = wrapper.findAll('tbody tr').map(row => row.text())
    expect(updatedRows[0]).toContain('900.00')
    expect(updatedRows[1]).toContain('99.00')
  })

  it('首次加载（还没有任何数据）显示加载态，不显示「正在更新…」', async () => {
    const getRevenue = vi.fn().mockImplementation(() => new Promise<RevenueView>(() => {}))
    const wrapper = mountSection(getRevenue)
    await flushPromises()
    expect(getRevenue).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('正在加载实收汇总…')
    expect(wrapper.find('.updating').exists()).toBe(false)
  })
})
