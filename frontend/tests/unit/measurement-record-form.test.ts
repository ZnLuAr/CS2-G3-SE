import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import MeasurementRecordForm from '../../src/features/measurements/components/MeasurementRecordForm.vue'
import { appContextKey } from '../../src/app/context'
import { measurementApiKey, type MeasurementApi, type MeasurementView } from '../../src/features/measurements/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor } from '../../src/shared/api/types'

const SAVED: MeasurementView = {
  id: '77', memberId: '12', coachId: '13',
  measuredAt: '2026-12-06T02:00:00Z', createdAt: '2026-12-06T02:01:00Z',
  heightCm: '172.00', weightKg: '65.50', bodyFatPct: '21.30',
}

const COACH: Actor = { accountId: '3', role: 'coach', memberId: null, coachId: '13' }

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', fields?: string[], recordId: string | null = null) {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId, fields }, status)
}

interface Harness {
  wrapper: VueWrapper
  recordMeasurement: ReturnType<typeof vi.fn>
  getMeasurement: ReturnType<typeof vi.fn>
  invalidateSpy: ReturnType<typeof vi.spyOn>
}

async function mountForm(options: {
  recordMeasurement?: ReturnType<typeof vi.fn>
  getMeasurement?: ReturnType<typeof vi.fn>
  memberId?: string
} = {}): Promise<Harness> {
  const recordMeasurement = options.recordMeasurement ?? vi.fn().mockResolvedValue(SAVED)
  const getMeasurement = options.getMeasurement ?? vi.fn().mockResolvedValue(SAVED)
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const invalidateSpy = vi.spyOn(queryClient, 'invalidateQueries')
  const wrapper = mount(MeasurementRecordForm, {
    props: { memberId: options.memberId ?? '12' },
    global: {
      plugins: [[VueQueryPlugin, { queryClient }]],
      provide: {
        [measurementApiKey as symbol]: { listMeasurements: vi.fn(), getMeasurement, compare: vi.fn(), recordMeasurement } as unknown as MeasurementApi,
        [appContextKey as symbol]: { auth: reactive({ actor: ref(COACH) }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, recordMeasurement, getMeasurement, invalidateSpy }
}

/** 填一份合法输入；覆盖默认测量时间。setValue 都要 await，字段错误的 watch 才会在提交前跑完。 */
async function fill(wrapper: VueWrapper, overrides: { measuredAt?: string; height?: string; weight?: string; fat?: string } = {}) {
  await wrapper.get('#measurement-time').setValue(overrides.measuredAt ?? '2026-12-06T10:00')
  await wrapper.get('#measurement-height').setValue(overrides.height ?? '172')
  await wrapper.get('#measurement-weight').setValue(overrides.weight ?? '65.5')
  if (overrides.fat !== undefined) await wrapper.get('#measurement-fat').setValue(overrides.fat)
}

async function submit(wrapper: VueWrapper): Promise<void> {
  await wrapper.get('form').trigger('submit')
  await flushPromises()
}

beforeEach(() => {
  vi.useFakeTimers()
  // 挂在 2026-12-07 10:00:00 +08:00，即 UTC 的 02:00:00，日期断言按这个时点写。
  vi.setSystemTime(new Date('2026-12-07T10:00:00+08:00'))
})

afterEach(() => vi.useRealTimers())

describe('录入体测表单（模拟响应）', () => {
  it('空闲：必填星标、编号只读、测量时间默认当前时刻', async () => {
    const { wrapper } = await mountForm()
    // 表单卡直接把 .sheet .form 铺在 form 元素上（与会员建档页同一结构，网格间距由此生效）。
    expect(wrapper.get('form[aria-label="录入体测表单"]').classes()).toEqual(expect.arrayContaining(['sheet', 'form']))
    expect(wrapper.findAll('.field__req')).toHaveLength(3)
    const memberId = wrapper.get('#measurement-member').element as HTMLInputElement
    expect(memberId.readOnly).toBe(true)
    expect(memberId.value).toBe('12')
    // 默认测量时间是当前本地时刻（UTC+8），到分钟。
    expect((wrapper.get('#measurement-time').element as HTMLInputElement).value).toBe('2026-12-07T10:00')
    expect(wrapper.get('button[type="submit"]').text()).toBe('保存体测记录')
  })

  it('前端校验：空表单给三个必填行内错误，不发请求', async () => {
    const { wrapper, recordMeasurement } = await mountForm()
    await wrapper.get('#measurement-time').setValue('')
    await submit(wrapper)
    expect(wrapper.text()).toContain('请选择测量时间。')
    expect(wrapper.text()).toContain('请填写身高。')
    expect(wrapper.text()).toContain('请填写体重。')
    expect(recordMeasurement).not.toHaveBeenCalled()
  })

  it.each([
    ['身高', '#measurement-height', 'abc', '身高需是数字，最多两位小数。'],
    ['身高越界', '#measurement-height', '99', '身高需在 100～250 厘米之间。'],
    ['身高上限外', '#measurement-height', '250.01', '身高需在 100～250 厘米之间。'],
    ['体重越界', '#measurement-weight', '29', '体重需在 30～150 公斤之间。'],
    ['体脂非数字', '#measurement-fat', 'x', '体脂率需是数字，最多两位小数。'],
    ['体脂越界', '#measurement-fat', '100.01', '体脂率需在 0～100% 之间。'],
  ])('%s 校验失败给行内错误，不发请求', async (_name, selector, value, message) => {
    const { wrapper, recordMeasurement } = await mountForm()
    await wrapper.get(selector).setValue(value)
    await submit(wrapper)
    expect(wrapper.text()).toContain(message)
    expect(recordMeasurement).not.toHaveBeenCalled()
  })

  it('未来时刻（超过一分钟余量）拒绝提交', async () => {
    const { wrapper, recordMeasurement } = await mountForm()
    await wrapper.get('#measurement-time').setValue('2026-12-07T10:05')
    await submit(wrapper)
    expect(wrapper.text()).toContain('测量时间不能晚于现在。')
    expect(recordMeasurement).not.toHaveBeenCalled()
    // 一分钟余量内的时刻（本地时区，datetime-local 到分钟）可以提交。
    await wrapper.get('#measurement-time').setValue('2026-12-07T10:00')
    await wrapper.get('#measurement-height').setValue('172')
    await wrapper.get('#measurement-weight').setValue('65.5')
    await submit(wrapper)
    expect(recordMeasurement).toHaveBeenCalled()
  })

  it('提交成功：本地时刻转 UTC、体脂留空发 null、进入成功态并失效缓存', async () => {
    const { wrapper, recordMeasurement, invalidateSpy } = await mountForm()
    await fill(wrapper, { measuredAt: '2026-12-06T10:00', fat: '' })
    await submit(wrapper)
    expect(recordMeasurement).toHaveBeenCalledWith({
      memberId: '12', measuredAt: '2026-12-06T02:00:00.000Z',
      heightCm: '172.00', weightKg: '65.50', bodyFatPct: null,
    })
    // 成功态：新记录卡 + 成功提示 + 两个动作，表单撤掉；记录卡带会员编号，连录多人时可核对归属。
    expect(wrapper.find('form').exists()).toBe(false)
    expect(wrapper.get('section[aria-label="录入成功"]').classes()).toEqual(expect.arrayContaining(['sheet', 'result-block']))
    expect(wrapper.get('section[aria-label="录入成功"]').text()).toContain('会员编号')
    expect(wrapper.text()).toContain('已保存体测记录')
    expect(wrapper.text()).toContain('测量时间 2026-12-06，记录编号 77。')
    expect(wrapper.text()).toContain('查看对比')
    expect(wrapper.text()).toContain('再录一次')
    // 成功后该会员的列表与对比缓存失效。
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['measurements', '3'] })
  })

  it('「查看对比」把新记录交给父页面；「再录一次」回空表单并重置测量时间', async () => {
    const { wrapper } = await mountForm()
    await fill(wrapper)
    await submit(wrapper)
    await wrapper.findAll('button').find(b => b.text() === '查看对比')!.trigger('click')
    expect(wrapper.emitted('compare-with')).toEqual([[SAVED]])
    await wrapper.findAll('button').find(b => b.text() === '再录一次')!.trigger('click')
    expect(wrapper.find('form').exists()).toBe(true)
    expect((wrapper.get('#measurement-time').element as HTMLInputElement).value).toBe('2026-12-07T10:00')
    expect((wrapper.get('#measurement-height').element as HTMLInputElement).value).toBe('')
  })

  it('提交中按钮禁用文案变化，输入冻结；失败后恢复可编辑', async () => {
    // 用未决 promise 把请求卡在在途，才能断言提交中的状态。
    let fail!: (error: unknown) => void
    const gate = new Promise<never>((_, reject) => { fail = reject })
    const { wrapper, recordMeasurement } = await mountForm({
      recordMeasurement: vi.fn().mockImplementation(() => gate),
    })
    await fill(wrapper)
    await wrapper.get('form').trigger('submit')
    // 提交在途：按钮禁用并显示「正在保存…」，字段只读。
    expect(wrapper.get('button[type="submit"]').text()).toBe('正在保存…')
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect((wrapper.get('#measurement-height').element as HTMLInputElement).readOnly).toBe(true)
    fail(failure(409, '测量时间与已有记录重复，请调整后重试。'))
    await flushPromises()
    // 明确被拒：回到可编辑表单，顶部显示后端文案，已填内容按原样保留（不回写规范化值）。
    expect(wrapper.find('form').exists()).toBe(true)
    expect((wrapper.get('#measurement-height').element as HTMLInputElement).value).toBe('172')
    expect(wrapper.text()).toContain('测量时间与已有记录重复，请调整后重试。')
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeUndefined()
    expect(recordMeasurement).toHaveBeenCalledTimes(1)
  })

  it('422 行内错误映射回对应输入框，提示不含体测值', async () => {
    // 身高用夹具默认的 172：能通过前端校验，请求才会发出，走到后端 422 的行内映射。
    const recordMeasurement = vi.fn().mockRejectedValue(
      failure(422, '身高必须在 100.00 至 250.00 范围内', 'continue', ['heightCm']))
    const { wrapper } = await mountForm({ recordMeasurement })
    await fill(wrapper, { fat: '21.3' })
    await submit(wrapper)
    // 行内错误落在身高输入框下，显示的是后端说明（与前端校验文案「身高需在 100～250 厘米之间。」不同）；体脂值不出现在任何提示里。
    expect(recordMeasurement).toHaveBeenCalledTimes(1)
    expect(wrapper.get('#measurement-height-error').text()).toContain('100.00 至 250.00')
    expect(wrapper.text()).not.toContain('身高需在 100～250 厘米之间。')
    expect(wrapper.text()).not.toContain('21.3')
    expect(wrapper.find('.notice--err').exists()).toBe(false)
  })

  it('422 字段映射不全时在表单顶部显示后端说明', async () => {
    const { wrapper } = await mountForm({
      recordMeasurement: vi.fn().mockRejectedValue(failure(422, 'memberId 需是不以 0 开头的正整数。', 'continue', ['memberId'])),
    })
    await fill(wrapper)
    await submit(wrapper)
    // memberId 不映射输入框，走顶部错误提示条。
    expect(wrapper.find('.notice--err').text()).toContain('memberId 需是不以 0 开头的正整数。')
  })

  it('网络错误（结果未知、无 recordId）：进待核实面板给刷新列表指引，重发按钮失效缓存', async () => {
    const { wrapper, recordMeasurement, invalidateSpy } = await mountForm({
      recordMeasurement: vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。', 'continue')),
    })
    await fill(wrapper)
    await submit(wrapper)
    expect(wrapper.text()).toContain('保存结果待核实')
    expect(wrapper.text()).toContain('刷新下方列表确认是否已生成记录')
    // 输入冻结：五个字段的帮助位统一换成冻结提示（数值单位说明在冻结期间没有意义）。
    expect((wrapper.get('#measurement-height').element as HTMLInputElement).readOnly).toBe(true)
    for (const id of ['measurement-member', 'measurement-time', 'measurement-height', 'measurement-weight', 'measurement-fat']) {
      expect(wrapper.get(`#${id}-hint`).text()).toBe('核实期间输入不能修改。')
    }
    // 主按钮换成「刷新列表核对」。
    expect(wrapper.findAll('button').map(b => b.text())).toContain('刷新列表核对')
    await wrapper.findAll('button').find(b => b.text() === '刷新列表核对')!.trigger('click')
    await flushPromises()
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['measurements', '3'] })
    // 程序不自动重发 POST。
    expect(recordMeasurement).toHaveBeenCalledTimes(1)
  })

  it('结果未知带 recordId：自动按记录编号核实，查到进成功态', async () => {
    const { wrapper, getMeasurement } = await mountForm({
      recordMeasurement: vi.fn().mockRejectedValue(failure(null, '服务暂时不可用。', 'verify', undefined, '77')),
    })
    await fill(wrapper)
    await submit(wrapper)
    // 不重发 POST，改查详情核实。
    expect(getMeasurement).toHaveBeenCalledWith('77')
    expect(wrapper.text()).toContain('已保存体测记录')
    expect(wrapper.text()).toContain('记录编号 77')
  })

  it('核实 404：面板说明没查到，可再查一次或按原内容重新提交', async () => {
    const { wrapper, recordMeasurement, getMeasurement } = await mountForm({
      recordMeasurement: vi.fn()
        .mockRejectedValueOnce(failure(null, '服务暂时不可用。', 'verify', undefined, '77'))
        .mockResolvedValue(SAVED),
      getMeasurement: vi.fn().mockRejectedValue(failure(404, '记录不存在或已删除。')),
    })
    await fill(wrapper)
    await submit(wrapper)
    expect(wrapper.text()).toContain('没有查到新记录')
    // 「再查一次」仍然 404；「重新提交」复用冻结输入发 POST。
    await wrapper.findAll('button').find(b => b.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(getMeasurement).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('没有查到新记录')
    await wrapper.findAll('button').find(b => b.text() === '重新提交（可能重复）')!.trigger('click')
    await flushPromises()
    expect(recordMeasurement).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('已保存体测记录')
  })

  it('核实本身失败：面板提示稍后再试', async () => {
    const { wrapper } = await mountForm({
      recordMeasurement: vi.fn().mockRejectedValue(failure(null, '服务暂时不可用。', 'verify', undefined, '77')),
      getMeasurement: vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。', 'continue')),
    })
    await fill(wrapper)
    await submit(wrapper)
    expect(wrapper.text()).toContain('暂时无法查询，请稍后再试。')
  })

  it('2xx 但响应体不是记录形状：按结果未知处理，不进成功态', async () => {
    const { wrapper } = await mountForm({
      recordMeasurement: vi.fn().mockResolvedValue({ unexpected: true }),
    })
    await fill(wrapper)
    await submit(wrapper)
    expect(wrapper.text()).toContain('保存结果待核实')
    expect(wrapper.text()).toContain('刷新下方列表确认是否已生成记录')
  })

  it('action=exit 的结果未知：停在面板等全局处理，不自动核实', async () => {
    const { wrapper, getMeasurement } = await mountForm({
      recordMeasurement: vi.fn().mockRejectedValue(failure(null, '服务暂时不可用。', 'exit', undefined, '77')),
    })
    await fill(wrapper)
    await submit(wrapper)
    expect(wrapper.text()).toContain('保存结果待核实')
    expect(getMeasurement).not.toHaveBeenCalled()
  })

  it('直跳换会员：待核实面板清空、冻结输入重置，重新提交入口不再出现', async () => {
    const { wrapper, recordMeasurement } = await mountForm({
      recordMeasurement: vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。', 'continue')),
    })
    await fill(wrapper)
    await submit(wrapper)
    expect(wrapper.text()).toContain('保存结果待核实')
    await wrapper.setProps({ memberId: '34' })
    await flushPromises()
    // 面板与冻结输入一并清掉：回到新编号的空表单，「重新提交」随面板消失，不会把旧会员的提交再发一次。
    expect(wrapper.text()).not.toContain('保存结果待核实')
    expect(wrapper.findAll('button').map(b => b.text())).not.toContain('重新提交（可能重复）')
    const memberId = wrapper.get('#measurement-member').element as HTMLInputElement
    expect(memberId.value).toBe('34')
    const height = wrapper.get('#measurement-height').element as HTMLInputElement
    expect(height.value).toBe('')
    expect(height.readOnly).toBe(false)
    expect(recordMeasurement).toHaveBeenCalledTimes(1)
  })

  it('提交在途时换了会员：迟到的成功属于旧会员，不写回新会员的成功态', async () => {
    let ok!: (value: MeasurementView) => void
    const gate = new Promise<MeasurementView>(resolve => { ok = resolve })
    const { wrapper } = await mountForm({
      recordMeasurement: vi.fn().mockImplementation(() => gate),
    })
    await fill(wrapper)
    // 请求卡在在途时换会员；放行后成功响应里是旧会员（12）的记录。
    await wrapper.get('form').trigger('submit')
    await wrapper.setProps({ memberId: '34' })
    await flushPromises()
    ok({ ...SAVED })
    await flushPromises()
    expect(wrapper.text()).not.toContain('已保存体测记录')
    expect(wrapper.find('form').exists()).toBe(true)
  })

  it('提交在途时换了会员：迟到的结果未知（带编号）不进新会员的待核实面板，也不自动核实', async () => {
    let fail!: (error: unknown) => void
    const gate = new Promise<never>((_, reject) => { fail = reject })
    const { wrapper, getMeasurement, invalidateSpy } = await mountForm({
      recordMeasurement: vi.fn().mockImplementation(() => gate),
      getMeasurement: vi.fn().mockResolvedValue(SAVED),
    })
    await fill(wrapper)
    await wrapper.get('form').trigger('submit')
    await wrapper.setProps({ memberId: '34' })
    await flushPromises()
    // 放行迟到的 503 verify（带 recordId）：新会员页面不弹面板，也不会按旧编号去核实。
    fail(failure(null, '服务暂时不可用。', 'verify', undefined, '77'))
    await flushPromises()
    // 迟到的结果未知：原会员（教练账号 3）的体测查询缓存失效，不写新会员的页面状态。
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['measurements', '3'] })
    expect(wrapper.text()).not.toContain('保存结果待核实')
    expect(getMeasurement).not.toHaveBeenCalled()
  })

  it('提交在途时换了会员：迟到的 422 不往新表单写错误，表单保持重置后的可编辑空态', async () => {
    let fail!: (error: unknown) => void
    const gate = new Promise<never>((_, reject) => { fail = reject })
    const { wrapper, invalidateSpy } = await mountForm({
      recordMeasurement: vi.fn().mockImplementation(() => gate),
    })
    await fill(wrapper)
    await wrapper.get('form').trigger('submit')
    await wrapper.setProps({ memberId: '34' })
    await flushPromises()
    fail(failure(422, '身高需在 100～250 厘米之间。', 'continue', ['heightCm']))
    await flushPromises()
    // 明确被拒：后端没有写入，缓存不动。
    expect(invalidateSpy).not.toHaveBeenCalled()
    expect(wrapper.text()).not.toContain('身高需在 100～250')
    expect(wrapper.find('.notice--err').exists()).toBe(false)
    const height = wrapper.get('#measurement-height').element as HTMLInputElement
    expect(height.value).toBe('')
    expect(height.readOnly).toBe(false)
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeUndefined()
  })

  it('提交在途时换了会员：迟到的网络错误让原会员的体测查询缓存失效，不写页面状态', async () => {
    let fail!: (error: unknown) => void
    const gate = new Promise<never>((_, reject) => { fail = reject })
    const { wrapper, invalidateSpy } = await mountForm({
      recordMeasurement: vi.fn().mockImplementation(() => gate),
    })
    await fill(wrapper)
    await wrapper.get('form').trigger('submit')
    await wrapper.setProps({ memberId: '34' })
    await flushPromises()
    // 放行迟到的网络错误（不是 ApiError）：后端可能已经写入，只让原会员的体测查询缓存失效。
    fail(new TypeError('Network Error'))
    await flushPromises()
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['measurements', '3'] })
    expect(wrapper.text()).not.toContain('保存结果待核实')
    expect(wrapper.find('form').exists()).toBe(true)
  })

  it('核实中换了会员：迟到的核实结果不写进新会员页面', async () => {
    let ok!: (value: MeasurementView) => void
    const gate = new Promise<MeasurementView>(resolve => { ok = resolve })
    const { wrapper } = await mountForm({
      recordMeasurement: vi.fn().mockRejectedValue(failure(null, '服务暂时不可用。', 'verify', undefined, '77')),
      getMeasurement: vi.fn().mockImplementation(() => gate),
    })
    await fill(wrapper)
    // POST 立刻以结果未知带编号拒绝，自动核实挂在在途：进入「正在查询…」。
    await submit(wrapper)
    expect(wrapper.text()).toContain('正在查询…')
    await wrapper.setProps({ memberId: '34' })
    await flushPromises()
    ok({ ...SAVED })
    await flushPromises()
    expect(wrapper.text()).not.toContain('已保存体测记录')
    expect(wrapper.text()).not.toContain('正在查询…')
    expect(wrapper.find('form').exists()).toBe(true)
  })
})
