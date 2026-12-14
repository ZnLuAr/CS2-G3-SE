import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin, onlineManager } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import CoachCreatePanel from '../../src/features/courses/coaches/components/CoachCreatePanel.vue'
import { appContextKey } from '../../src/app/context'
import { coachApiKey, type CoachApi, type CoachView } from '../../src/features/courses/coaches/api'
import { ApiError } from '../../src/shared/api/errors'

// jsdom 没有实现 <dialog> 的 showModal / close：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件，和浏览器一致。
// jsdom 27 也没有实现 scrollIntoView：打开面板时把它滚进视口的一步打桩成空操作。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
  Element.prototype.scrollIntoView = function scrollIntoView() {}
})

// 附到 document 的用例把焦点留在按钮上：不清掉会挡住下一条用例的聚焦回调（焦点不在新面板内，回调按「管理员已移走」跳过）。
afterEach(() => {
  ;(document.activeElement as HTMLElement | null)?.blur()
})

const CREATED = '2026-11-30T12:00:00Z'
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const LIN1: CoachView = { id: '13', name: '林一', phone: '13800000000', isActive: true, createdAt: CREATED, updatedAt: CREATED }
/** 请求编号是标准 UUID：面板每次全新提交生成一个，「重新提交」沿用同一个。 */
const REQUEST_ID = '3f2a1c9e-8b47-4d20-9c6f-52a1b3d4e5f6'

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', fields?: string[], recordId: string | null = null) {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId, fields }, status)
}

interface Harness {
  /** 挂载 RouterView 的宿主组件：面板用了 onBeforeRouteLeave（经列表页）才会拦路由，这里直接经 RouterView 渲染面板本身。 */
  root: VueWrapper
  panel: VueWrapper
  queryClient: QueryClient
  createCoach: ReturnType<typeof vi.fn>
  getCoachByRequest: ReturnType<typeof vi.fn>
}

/** 按请求编号核实的用例要替换核实接口的应答；焦点断言的用例要把面板附到 document。
    核实接口默认挂起：只测提交路径的用例不受自动核实干扰（说明停在「正在核对」）。 */
async function mountPanel(options: {
  createCoach?: ReturnType<typeof vi.fn>
  getCoachByRequest?: ReturnType<typeof vi.fn>
  attach?: boolean
} = {}): Promise<Harness> {
  const createCoach = options.createCoach ?? vi.fn().mockResolvedValue(LIN1)
  const getCoachByRequest = options.getCoachByRequest ?? vi.fn().mockReturnValue(new Promise<CoachView>(() => {}))
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: CoachCreatePanel },
      { path: '/elsewhere', component: { template: '<div>别处</div>' } },
    ],
  })
  router.push('/')
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount({ template: '<RouterView />' }, {
    // 断言焦点去向的用例要附到 document：不附到 document 时 focus() 不会改 document.activeElement。
    attachTo: options.attach ? document.body : undefined,
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [coachApiKey as symbol]: { listCoaches: vi.fn(), getCoach: vi.fn(), getCoachByRequest, createCoach, updateCoach: vi.fn(), setCoachActive: vi.fn() } as unknown as CoachApi,
        [appContextKey as symbol]: { auth: reactive({ actor: ADMIN }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { root: wrapper, panel: wrapper.findComponent(CoachCreatePanel), queryClient, createCoach, getCoachByRequest }
}

async function fill(panel: VueWrapper, name: string, phone = ''): Promise<void> {
  await panel.findAll('input')[0]!.setValue(name)
  await panel.findAll('input')[1]!.setValue(phone)
}

async function submit(panel: VueWrapper): Promise<void> {
  await panel.get('form').trigger('submit')
  await flushPromises()
}

/** 生成一个「每次调用都返回新编号」的建档替身序列不太必要：用例里直接把请求体与编号成对断言。 */
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/

describe('教练新建面板（模拟响应）', () => {
  it('前端校验不通过：不发请求，错误在字段下，输入保留', async () => {
    const { panel, createCoach } = await mountPanel()
    await submit(panel)
    expect(panel.get('.field__error').text()).toBe('请填写姓名。')
    expect(createCoach).not.toHaveBeenCalled()

    await fill(panel, '林'.repeat(101), '1'.repeat(33))
    await submit(panel)
    expect(panel.findAll('.field__error').map(item => item.text()))
      .toEqual(['姓名不能超过 100 个字符。', '联系方式不能超过 32 个字符。'])
    expect(createCoach).not.toHaveBeenCalled()
    expect((panel.findAll('input')[0]!.element as HTMLInputElement).value).toBe('林'.repeat(101))
  })

  it('提交中输入只读、按钮禁用；成功后发出 created(view)，写入详情缓存并让列表缓存失效', async () => {
    let resolve!: (value: CoachView) => void
    const createCoach = vi.fn().mockReturnValue(new Promise<CoachView>(done => { resolve = done }))
    const { panel, queryClient } = await mountPanel({ createCoach: createCoach })
    const setSpy = vi.spyOn(queryClient, 'setQueryData')
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')

    await fill(panel, ' 林一 ', '13800000000')
    await panel.get('form').trigger('submit')
    await flushPromises()
    expect(createCoach).toHaveBeenCalledWith({ name: '林一', phone: '13800000000' }, expect.any(String))
    expect(createCoach.mock.calls[0]![1]).toMatch(UUID_PATTERN)
    expect(panel.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect(panel.findAll('input').map(input => input.attributes('readonly'))).toEqual([expect.any(String), expect.any(String)])

    resolve(LIN1)
    await flushPromises()
    expect(setSpy).toHaveBeenCalledWith(['coach', '4', '13'], LIN1)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['coaches', '4'] })
    const created = panel.emitted('created')
    expect(created).toEqual([[LIN1]])
  })

  it('422 的 fields 都对应输入框时是行内错误，否则是表单顶部提示；输入保留', async () => {
    const createCoach = vi.fn()
      .mockRejectedValueOnce(failure(422, '教练姓名须为 1 至 100 字', 'continue', ['name']))
      .mockRejectedValueOnce(failure(422, '请求字段格式不正确', 'continue', ['requestId']))
    const { panel } = await mountPanel({ createCoach: createCoach })
    await fill(panel, '林一')
    await submit(panel)
    expect(panel.get('.field__error').text()).toBe('教练姓名须为 1 至 100 字')
    expect(panel.find('.notice--err').exists()).toBe(false)
    expect((panel.findAll('input')[0]!.element as HTMLInputElement).value).toBe('林一')

    // fields 对不上输入框（如 requestId）时不用行内，在表单顶部显示后端说明。
    await submit(panel)
    expect(panel.get('.notice--err').text()).toBe('请求字段格式不正确')
    expect(panel.findAll('.field__error').length).toBe(0)
    expect((panel.findAll('input')[0]!.element as HTMLInputElement).value).toBe('林一')
  })

  it('结果未知（503 verify、网络错误、2xx 但形状不对）进入待核实，自动按请求编号核实一次，不自动重发', async () => {
    const createCoach = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce({ id: '13' } as unknown as CoachView)
    const { panel, getCoachByRequest } = await mountPanel({ createCoach: createCoach })
    await fill(panel, '林一')
    await submit(panel)
    expect(panel.get('.notice--warn').text()).toContain('建档结果待核实')
    // 自动核实按请求编号查：不自动重发 POST——重发由管理员点「重新提交」决定。
    expect(getCoachByRequest).toHaveBeenCalledTimes(1)
    expect(getCoachByRequest).toHaveBeenCalledWith(expect.stringMatching(UUID_PATTERN))
    expect(createCoach).toHaveBeenCalledTimes(1)
    // 待核实期间输入保留但只读。
    expect((panel.findAll('input')[0]!.element as HTMLInputElement).value).toBe('林一')
    expect(panel.findAll('input')[0]!.attributes('readonly')).toBeDefined()
    expect(panel.findAll('button').find(button => button.text() === '创建教练')).toBeUndefined()

    // 「重新提交」依次遇到网络错误与「2xx 但响应体不是教练档案」：两种都按结果未知停在待核实。
    await panel.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(panel.get('.notice--warn').text()).toContain('建档结果待核实')
    await panel.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(panel.get('.notice--warn').text()).toContain('建档结果待核实')
    expect(panel.emitted('created')).toBeUndefined()
  })

  it('「重新提交」沿用同一请求编号与同一份请求体；下一次全新提交换成新的请求编号', async () => {
    const createCoach = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockResolvedValueOnce(LIN1)
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const { panel } = await mountPanel({ createCoach })
    await fill(panel, ' 林一 ', '')
    await submit(panel)
    const firstId = createCoach.mock.calls[0]![1] as string

    // 查不到这次提交（404）后点「重新提交」：同一请求编号、同一份请求体（服务端幂等，不会建出第二份）。
    await panel.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(createCoach.mock.calls[1]).toEqual([{ name: '林一', phone: null }, firstId])

    // 重新提交成功（核实查到或 POST 返回档案都算）：这次提交结束，面板回到表单态。
    await panel.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(panel.emitted('created')).toEqual([[LIN1]])

    // 全新提交生成新的请求编号：与上一次提交的编号不同。
    await fill(panel, '林二', '')
    await submit(panel)
    expect(createCoach).toHaveBeenCalledTimes(4)
    const fourthId = createCoach.mock.calls[3]![1] as string
    expect(fourthId).toMatch(UUID_PATTERN)
    expect(fourthId).not.toBe(firstId)
  })

  it('自动核实查到教练档案：按成功处理（与正常成功同一去向）', async () => {
    const createCoach = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const { panel, queryClient, getCoachByRequest } = await mountPanel({ createCoach, getCoachByRequest: vi.fn().mockResolvedValue(LIN1) })
    const setSpy = vi.spyOn(queryClient, 'setQueryData')
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await fill(panel, ' 林一 ', '13800000000')
    await submit(panel)
    // 查到的就是这次提交建的档案，不再与输入逐字段比对。
    expect(getCoachByRequest).toHaveBeenCalledWith(createCoach.mock.calls[0]![1])
    expect(setSpy).toHaveBeenCalledWith(['coach', '4', LIN1.id], LIN1)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['coaches', '4'] })
    expect(panel.emitted('created')).toEqual([[LIN1]])
    expect(panel.find('.notice--warn').exists()).toBe(false)
  })

  it('核实查不到（404）：停在待核实说明这次提交没有建档，主按钮是「重新提交」', async () => {
    const createCoach = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const { panel, queryClient } = await mountPanel({ createCoach, getCoachByRequest: vi.fn().mockRejectedValue(failure(404, '没有这次提交的记录')) })
    const setSpy = vi.spyOn(queryClient, 'setQueryData')
    await fill(panel, '林一', '13800000000')
    await submit(panel)
    expect(panel.get('.notice--warn').text()).toContain('这次提交没有建立教练档案')
    expect(panel.emitted('created')).toBeUndefined()
    // 查不到的结论：主按钮换成「重新提交」，「重新确认」降为次按钮；面板上没有「到列表核对」。
    const actions = panel.get('.notice__actions')
    expect(actions.get('.btn-primary').text()).toBe('重新提交')
    expect(actions.findAll('button').find(button => button.text() === '重新确认')!.classes()).toContain('btn-secondary')
    expect(actions.findAll('button')).toHaveLength(2)
    // 404 不写进详情缓存：错误只记在核实自己的键上。
    expect(setSpy).not.toHaveBeenCalled()
    expect(queryClient.getQueryState(['coach', '4', 'by-request', createCoach.mock.calls[0]![1]])?.status).toBe('error')
  })

  it('核实查询失败（网络错误、5xx、畸形响应）：停在待核实说明暂时无法查询，主按钮是「重新确认」', async () => {
    const createCoach = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const { panel } = await mountPanel({ createCoach, getCoachByRequest: vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。')) })
    await fill(panel, '林一', '13800000000')
    await submit(panel)
    expect(panel.get('.notice--warn').text()).toContain('暂时无法查询')
    const actions = panel.get('.notice__actions')
    expect(actions.get('.btn-primary').text()).toBe('重新确认')
    expect(actions.findAll('button').find(button => button.text() === '重新提交')!.classes()).toContain('btn-secondary')
    expect(panel.emitted('created')).toBeUndefined()
  })

  it('「重新确认」再按请求编号查一次：第一次失败后第二次的结论落在按钮上，焦点仍在「重新确认」', async () => {
    const createCoach = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getCoachByRequest = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockRejectedValueOnce(failure(404, '没有这次提交的记录'))
    const { panel } = await mountPanel({ createCoach, getCoachByRequest, attach: true })
    await fill(panel, '林一', '13800000000')
    await submit(panel)
    const actions = panel.get('.notice__actions')
    // 查询失败：主按钮是「重新确认」，焦点也在它上面。
    expect(actions.get('.btn-primary').text()).toBe('重新确认')
    expect(document.activeElement).toBe(actions.get('.btn-primary').element)

    const verifyAgain = actions.get('.btn-primary')
    await verifyAgain.trigger('click')
    await flushPromises()
    expect(getCoachByRequest).toHaveBeenCalledTimes(2)
    // 第二次查到「没有这次提交」：主按钮换成「重新提交」。焦点不因结论变化移动：
    // 仍停在管理员点过的那个按钮上（「重新确认」，此刻降为次按钮）。
    expect(panel.get('.notice__actions').get('.btn-primary').text()).toBe('重新提交')
    expect(document.activeElement).toBe(verifyAgain.element)
  })

  it('自动核实还在途时点「重新确认」：同键在途的查询复用，不发第二个请求，落地后按成功处理', async () => {
    const createCoach = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    let resolveFirst!: (value: CoachView) => void
    const getCoachByRequest = vi.fn().mockReturnValueOnce(new Promise<CoachView>(done => { resolveFirst = done }))
    const { panel } = await mountPanel({ createCoach, getCoachByRequest })
    await fill(panel, '林一', '13800000000')
    await submit(panel)
    // 自动核实挂起中（提示停在「正在核对」）：点「重新确认」复用同键在途的查询。
    await panel.findAll('button').find(button => button.text() === '重新确认')!.trigger('click')
    await flushPromises()
    expect(getCoachByRequest).toHaveBeenCalledTimes(1)
    resolveFirst(LIN1)
    await flushPromises()
    expect(panel.emitted('created')).toEqual([[LIN1]])
  })

  it('离线时按请求编号核实不挂起：落到暂时无法查询，核实接口只调一次', async () => {
    const createCoach = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const { panel, getCoachByRequest } = await mountPanel({ createCoach, getCoachByRequest: vi.fn().mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。')) })
    // 离线是一次性核实查询的必经场景：不写 networkMode: 'always' 的话 fetchQuery 会挂起等联网，
    // 界面停在「正在按请求编号核对这次提交…」。这里把离线还原放 finally，后面的用例共用这个单例。
    onlineManager.setOnline(false)
    try {
      await fill(panel, '林一', '13800000000')
      await submit(panel)
      expect(panel.get('.notice--warn').text()).toContain('暂时无法查询')
      expect(getCoachByRequest).toHaveBeenCalledTimes(1)
    } finally {
      onlineManager.setOnline(true)
    }
  })

  it('核实查不到后点「取消」：已经核对过不弹确认，直接收起（不再按姓名筛选列表）', async () => {
    const createCoach = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const { panel } = await mountPanel({ createCoach, getCoachByRequest: vi.fn().mockRejectedValue(failure(404, '没有这次提交的记录')) })
    await fill(panel, '林一', '13800000000')
    await submit(panel)
    expect(panel.get('.notice--warn').text()).toContain('这次提交没有建立教练档案')
    await panel.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    expect(panel.find('dialog').exists()).toBe(false)
    expect(panel.emitted('close')).toHaveLength(1)
    expect(panel.emitted('verify')).toBeUndefined()

    // 没有进入待核实的普通表单态点「取消」只收起。
    const plain = await mountPanel()
    await plain.panel.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    expect(plain.panel.emitted('close')).toHaveLength(1)
  })

  it('查不到的点「重新提交」：POST 在途期间提示保持上一结论，按钮显示正在建档并被禁用', async () => {
    const createCoach = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockReturnValueOnce(new Promise<CoachView>(() => {}))
    const { panel } = await mountPanel({ createCoach, getCoachByRequest: vi.fn().mockRejectedValue(failure(404, '没有这次提交的记录')) })
    await fill(panel, '林一', '13800000000')
    await submit(panel)
    expect(panel.get('.notice--warn').text()).toContain('这次提交没有建立教练档案')
    await panel.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    // 「重新提交」在途：提示条保持查不到的结论，按钮文字换「正在建档…」并禁用。
    expect(panel.get('.notice--warn').text()).toContain('这次提交没有建立教练档案')
    expect(panel.findAll('button').find(button => button.text() === '正在建档…')!.attributes('disabled')).toBeDefined()
  })

  it('查不到后「重新提交」在途时点「取消」：先确认才收起，取消则留在面板等结果', async () => {
    const createCoach = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockReturnValueOnce(new Promise<CoachView>(() => {}))
    const { panel } = await mountPanel({ createCoach, getCoachByRequest: vi.fn().mockRejectedValue(failure(404, '没有这次提交的记录')) })
    await fill(panel, '林一', '13800000000')
    await submit(panel)
    expect(panel.get('.notice--warn').text()).toContain('这次提交没有建立教练档案')
    await panel.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(createCoach).toHaveBeenCalledTimes(2)

    // 「重新提交」是一次新的在途建档命令：之前查不到的结论不豁免它，点「取消」先弹确认。
    await panel.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    const dialog = panel.get('dialog')
    expect(dialog.text()).toContain('收起后这次待核实状态不会保留')
    expect(panel.emitted('close')).toBeUndefined()

    // 对话框的「取消」是主按钮：留在面板，提示仍是查不到的结论，「重新提交」仍在途。
    await dialog.get('.btn-primary').trigger('click')
    await flushPromises()
    expect(panel.find('dialog').exists()).toBe(false)
    expect(panel.emitted('close')).toBeUndefined()
    expect(panel.get('.notice--warn').text()).toContain('这次提交没有建立教练档案')
    expect(panel.findAll('button').find(button => button.text() === '正在建档…')!.attributes('disabled')).toBeDefined()

    // 再点「取消」并确认收起：这时才发出 close。
    await panel.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    await panel.get('dialog').get('.btn-danger').trigger('click')
    await flushPromises()
    expect(panel.emitted('close')).toHaveLength(1)
  })

  it('重新提交成功后，迟到的上一轮核实不产生第二个 created', async () => {
    const createCoach = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockResolvedValueOnce(LIN1)
    let resolveStale!: (value: CoachView) => void
    const getCoachByRequest = vi.fn().mockReturnValueOnce(new Promise<CoachView>(done => { resolveStale = done }))
    const { panel } = await mountPanel({ createCoach, getCoachByRequest })
    await fill(panel, '林一', '13800000000')
    await submit(panel)
    // 自动核实挂起期间点「重新提交」：POST 成功建出档案，成功路径清掉待核实的请求编号。
    await panel.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(panel.emitted('created')).toEqual([[LIN1]])
    // 挂起的旧核实随后才落地：请求编号已被清掉，守卫拦住它，不再发第二个 created。
    resolveStale(LIN1)
    await flushPromises()
    expect(panel.emitted('created')).toEqual([[LIN1]])
    expect(panel.find('.notice--warn').exists()).toBe(false)
  })

  it('提交被拒与结果未知后的焦点去向：行内错误到出错的输入，顶部提示到提示条，待核实到「重新确认」', async () => {
    const createCoach = vi.fn()
      .mockRejectedValueOnce(failure(422, '教练姓名须为 1 至 100 字', 'continue', ['name']))
      .mockRejectedValueOnce(failure(422, '请求字段格式不正确', 'continue', ['requestId']))
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    // 提交按钮在请求期间被禁用、焦点会掉到页面；失败后面板把焦点移到出错处。
    const { panel } = await mountPanel({ createCoach, attach: true })
    await fill(panel, '林一')
    await submit(panel)
    expect(document.activeElement).toBe(panel.findAll('input')[0]!.element)

    await submit(panel)
    expect(document.activeElement).toBe(panel.get('.coach-form__notice').element)

    await submit(panel)
    const verify = panel.findAll('button').find(button => button.text() === '重新确认')!
    expect(document.activeElement).toBe(verify.element)
  })

  it('待核实时点「取消」先弹确认对话框，确认后才发出 close；点「仍然离开」前留下面板', async () => {
    const createCoach = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const { panel, root } = await mountPanel({ createCoach: createCoach })
    await fill(panel, '林一')
    await submit(panel)
    expect(panel.find('dialog').exists()).toBe(false)

    await panel.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    const dialog = panel.get('dialog')
    expect(dialog.text()).toContain('提交结果还没有确认？')
    expect(panel.emitted('close')).toBeUndefined()

    // 对话框的「取消」是主按钮：留在面板，不发 close。
    await dialog.get('.btn-primary').trigger('click')
    await flushPromises()
    expect(panel.emitted('close')).toBeUndefined()

    await panel.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    await panel.get('dialog').get('.btn-danger').trigger('click')
    await flushPromises()
    expect(panel.emitted('close')).toHaveLength(1)
    expect(root.findComponent(CoachCreatePanel).exists()).toBe(true)
  })
})
