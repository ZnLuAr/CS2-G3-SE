import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import MeasurementCompare from '../../src/features/measurements/components/MeasurementCompare.vue'
import { appContextKey } from '../../src/app/context'
import { measurementApiKey, type MeasurementApi, type MeasurementView } from '../../src/features/measurements/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor, Page } from '../../src/shared/api/types'

const COACH: Actor = { accountId: '3', role: 'coach', memberId: null, coachId: '13' }

/** 三条记录，测量时间从早到晚；对比默认取最早与最晚。 */
function record(id: string, measuredAt: string, overrides: Partial<MeasurementView> = {}): MeasurementView {
  return {
    id, memberId: '12', coachId: '13', measuredAt, createdAt: `${measuredAt.slice(0, 11)}03:00:00Z`,
    heightCm: '170.00', weightKg: '66.00', bodyFatPct: '22.00', ...overrides,
  }
}
const EARLY = record('7', '2026-09-01T02:00:00Z', { heightCm: '170.00', weightKg: '66.00', bodyFatPct: '22.00' })
const MIDDLE = record('8', '2026-10-01T02:00:00Z', { heightCm: '171.00', weightKg: '65.00', bodyFatPct: null })
const LATE = record('9', '2026-11-01T02:00:00Z', { heightCm: '172.00', weightKg: '65.50', bodyFatPct: '21.30' })

function pageOf(items: MeasurementView[], total = items.length): Page<MeasurementView> {
  return { items, total, page: 1, pageSize: 100 }
}

function comparison(overrides: Partial<{ heightDeltaCm: string; weightDeltaKg: string; bodyFatDeltaPct: string | null }> = {}) {
  return {
    before: EARLY, after: LATE,
    heightDeltaCm: '2.00', weightDeltaKg: '-0.50', bodyFatDeltaPct: '-0.70',
    ...overrides,
  }
}

function failure(status: number, message: string) {
  return new ApiError({ message, action: 'continue', errorType: 'HttpError', requestId: null, recordId: null }, status)
}

async function mountCompare(options: {
  listMeasurements?: ReturnType<typeof vi.fn>
  compare?: ReturnType<typeof vi.fn>
  memberId?: string
} = {}) {
  const listMeasurements = options.listMeasurements ?? vi.fn().mockResolvedValue(pageOf([EARLY, MIDDLE, LATE]))
  const compare = options.compare ?? vi.fn().mockResolvedValue(comparison())
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount(MeasurementCompare, {
    props: { memberId: options.memberId ?? '12', owner: '3' },
    global: {
      plugins: [[VueQueryPlugin, { queryClient }]],
      provide: {
        [measurementApiKey as symbol]: { listMeasurements, getMeasurement: vi.fn(), compare, recordMeasurement: vi.fn() } as unknown as MeasurementApi,
        [appContextKey as symbol]: { auth: reactive({ actor: ref(COACH) }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  // 两轮 flush：先选项查询落地，自动选择触发对比查询再落地。
  await flushPromises()
  await flushPromises()
  return { wrapper, listMeasurements, compare, queryClient, find: (w: VueWrapper = wrapper) => w.findComponent(MeasurementCompare) }
}

const boardText = (wrapper: VueWrapper) => wrapper.get('[aria-label="对比结果"]').text()

describe('体测对比（模拟响应）', () => {
  it('记录不足两条不渲染选择器，也不发对比请求', async () => {
    const { wrapper, compare } = await mountCompare({
      listMeasurements: vi.fn().mockResolvedValue(pageOf([EARLY])),
    })
    expect(wrapper.text()).toContain('记录不足，暂时无法对比')
    expect(wrapper.find('select').exists()).toBe(false)
    expect(compare).not.toHaveBeenCalled()
  })

  it('选项查询失败时显示错误说明与重试，不显示记录不足', async () => {
    const listMeasurements = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用，请稍后重试。'))
      .mockResolvedValueOnce(pageOf([EARLY, LATE]))
    const { wrapper, compare } = await mountCompare({ listMeasurements })
    expect(wrapper.get('[role="alert"]').text()).toContain('体测记录读取失败')
    expect(wrapper.text()).not.toContain('记录不足')
    expect(wrapper.find('select').exists()).toBe(false)
    expect(compare).not.toHaveBeenCalled()
    // 重试成功后撤掉提示，下拉框出现，自动选最早与最晚并发对比。
    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.findAll('select')).toHaveLength(2)
    expect(listMeasurements).toHaveBeenCalledTimes(2)
  })

  it('选项还没返回时不显示记录不足的空态', async () => {
    const { wrapper } = await mountCompare({
      listMeasurements: vi.fn().mockImplementation(() => new Promise(() => {})),
    })
    expect(wrapper.text()).toContain('两次体测对比')
    expect(wrapper.text()).not.toContain('记录不足')
    expect(wrapper.find('select').exists()).toBe(false)
  })

  it('选项查询按 memberId 查最近 100 条；达标后自动选最早与最晚，按升序发参', async () => {
    const { wrapper, listMeasurements, compare } = await mountCompare()
    expect(listMeasurements).toHaveBeenCalledWith({ memberId: '12', page: 1, pageSize: 100 }, expect.any(AbortSignal))
    expect(compare).toHaveBeenCalledWith('7', '9', expect.any(AbortSignal))
    // 两个下拉各自选中最早与最晚。
    const selects = wrapper.findAll('select')
    expect((selects[0]!.element as HTMLSelectElement).value).toBe('7')
    expect((selects[1]!.element as HTMLSelectElement).value).toBe('9')
  })

  it('选项乱序返回时按 (measuredAt, id) 升序纠正展示与发参', async () => {
    const { wrapper, compare } = await mountCompare({
      listMeasurements: vi.fn().mockResolvedValue(pageOf([LATE, EARLY, MIDDLE])),
    })
    const firstOptions = wrapper.findAll('select')[0]!.findAll('option')
    expect(firstOptions[0]!.attributes('value')).toBe('7')
    // 下拉文案与表格一致按浏览器时区显示：TZ=Asia/Shanghai 下 02:00Z 是本地 10:00。
    expect(firstOptions[0]!.text()).toBe('2026-09-01 10:00（编号 7）')
    expect(firstOptions).toHaveLength(3)
    expect(compare).toHaveBeenCalledWith('7', '9', expect.any(AbortSignal))
  })

  it('同一时刻的记录按编号升序排', async () => {
    const sameTime = record('5', LATE.measuredAt)
    const { compare } = await mountCompare({
      listMeasurements: vi.fn().mockResolvedValue(pageOf([LATE, sameTime])),
    })
    // 最早 = 编号 5（同时刻编号小者），最晚 = 编号 9。
    expect(compare).toHaveBeenCalledWith('5', '9', expect.any(AbortSignal))
  })

  it('结果板展示三格差值：正数带加号、负数带减号、零不带符号', async () => {
    const { wrapper } = await mountCompare({
      compare: vi.fn().mockResolvedValue(comparison({ heightDeltaCm: '2.00', weightDeltaKg: '-0.50', bodyFatDeltaPct: '-0.70' })),
    })
    const cells = wrapper.findAll('.board__cell')
    expect(cells).toHaveLength(3)
    expect(cells[0]!.text()).toContain('+2.00')
    expect(cells[1]!.text()).toContain('-0.50')
    expect(cells[2]!.text()).toContain('-0.70')
    // 明细一行展示先后两次的值。
    expect(boardText(wrapper)).toContain('170.00 cm → 172.00 cm')
    expect(boardText(wrapper)).toContain('66.00 kg → 65.50 kg')
    expect(boardText(wrapper)).toContain('22.00 % → 21.30 %')
  })

  it('零差值不加符号；体脂任一未测显示破折号与说明', async () => {
    const { wrapper } = await mountCompare({
      compare: vi.fn().mockResolvedValue(comparison({ heightDeltaCm: '0.00', bodyFatDeltaPct: null })),
    })
    const cells = wrapper.findAll('.board__cell')
    expect(cells[0]!.text()).toContain('0.00')
    expect(cells[0]!.text()).not.toContain('+0.00')
    expect(cells[2]!.text()).toContain('—')
    expect(cells[2]!.text()).toContain('体脂未测，无法对比')
  })

  it('选项超过 100 条时提示只列最近 100 条', async () => {
    const { wrapper } = await mountCompare({
      listMeasurements: vi.fn().mockResolvedValue(pageOf([EARLY, LATE], 120)),
    })
    expect(wrapper.text()).toContain('最多显示最近 100 条')
  })

  it('对比 404 给可读提示；恢复后重选可再次对比', async () => {
    const compare = vi.fn()
      .mockRejectedValueOnce(failure(404, 'Measurement not found'))
      .mockResolvedValueOnce(comparison())
    const { wrapper } = await mountCompare({ compare })
    expect(wrapper.find('.notice--err').text()).toBe('体测记录不存在或不可见。')
    // 用户把「较晚一次」换成中间那条，重新发参对比成功。
    await wrapper.findAll('select')[1]!.setValue('8')
    await flushPromises()
    await flushPromises()
    expect(compare).toHaveBeenLastCalledWith('7', '8', expect.any(AbortSignal))
    expect(wrapper.find('.notice--err').exists()).toBe(false)
    expect(boardText(wrapper)).toContain('+2.00')
  })

  it('对比其他失败显示后端文案', async () => {
    const { wrapper } = await mountCompare({
      compare: vi.fn().mockRejectedValue(failure(422, '记录不属于同一会员')),
    })
    expect(wrapper.find('.notice--err').text()).toContain('记录不属于同一会员')
  })

  it('直跳换会员：旧选中编号不在新选项里被清掉，按新会员的记录重新自动选', async () => {
    const M34 = [record('21', '2026-12-01T02:00:00Z'), record('22', '2026-12-02T02:00:00Z')]
    const { wrapper, listMeasurements, compare } = await mountCompare({
      listMeasurements: vi.fn().mockImplementation((params: { memberId: string }) =>
        Promise.resolve(pageOf(params.memberId === '12' ? [EARLY, MIDDLE, LATE] : M34))),
    })
    expect(compare).toHaveBeenCalledWith('7', '9', expect.any(AbortSignal))
    await wrapper.setProps({ memberId: '34' })
    await flushPromises()
    await flushPromises()
    expect(listMeasurements).toHaveBeenLastCalledWith({ memberId: '34', page: 1, pageSize: 100 }, expect.any(AbortSignal))
    // 下拉换成新会员的最早与最晚，不再保留旧会员的选中值。
    const selects = wrapper.findAll('select')
    expect((selects[0]!.element as HTMLSelectElement).value).toBe('21')
    expect((selects[1]!.element as HTMLSelectElement).value).toBe('22')
    expect(compare).toHaveBeenLastCalledWith('21', '22', expect.any(AbortSignal))
  })

  it('直跳换会员：新会员数据未到时不发对比，也不带旧会员的编号', async () => {
    let release34!: (value: Page<MeasurementView>) => void
    const gate = new Promise<Page<MeasurementView>>(resolve => { release34 = resolve })
    const M34 = [record('21', '2026-12-01T02:00:00Z'), record('22', '2026-12-02T02:00:00Z')]
    const { wrapper, compare } = await mountCompare({
      listMeasurements: vi.fn().mockImplementation((params: { memberId: string }) =>
        params.memberId === '12' ? Promise.resolve(pageOf([EARLY, MIDDLE, LATE])) : gate),
    })
    expect(compare).toHaveBeenCalledTimes(1)
    expect(compare).toHaveBeenCalledWith('7', '9', expect.any(AbortSignal))
    await wrapper.setProps({ memberId: '34' })
    await flushPromises()
    // 新查询未决、选项被清空：选择器撤下，也不发任何对比请求。
    expect(wrapper.findAll('select')).toHaveLength(0)
    expect(compare).toHaveBeenCalledTimes(1)
    release34(pageOf(M34))
    await flushPromises()
    await flushPromises()
    expect(compare).toHaveBeenLastCalledWith('21', '22', expect.any(AbortSignal))
  })

  it('selectRecord 把录入的新记录设为较晚一条；早于当前较早一条时设为较早', async () => {
    // 录入成功后新记录编号暂时不在选项列表里，列表缓存重取到位后对比才发出（与页面真实流程一致）。
    const NEW = record('10', '2026-12-01T02:00:00Z', { heightCm: '173.00', weightKg: '65.00', bodyFatPct: '21.00' })
    const NEWER = record('4', '2026-08-01T02:00:00Z')
    const { compare, queryClient, find } = await mountCompare({
      listMeasurements: vi.fn()
        .mockResolvedValueOnce(pageOf([EARLY, MIDDLE, LATE]))
        .mockResolvedValueOnce(pageOf([EARLY, MIDDLE, LATE, NEW]))
        .mockResolvedValue(pageOf([NEWER, EARLY, MIDDLE, LATE, NEW])),
    })
    find().vm.selectRecord(NEW)
    await queryClient.invalidateQueries()
    await flushPromises()
    await flushPromises()
    // 新记录比当前较早一条晚：成为较晚一条，原最晚退场。
    expect(compare).toHaveBeenLastCalledWith('7', '10', expect.any(AbortSignal))
    find().vm.selectRecord(NEWER)
    await queryClient.invalidateQueries()
    await flushPromises()
    await flushPromises()
    // 新记录比当前较早一条还早：成为较早一条，原较早成为较晚。
    expect(compare).toHaveBeenLastCalledWith('4', '7', expect.any(AbortSignal))
  })
})
