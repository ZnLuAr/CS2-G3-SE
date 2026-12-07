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

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', fields?: string[], recordId: string | null = null) {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId, fields }, status)
}

interface Harness {
  /** 挂载 RouterView 的宿主组件：面板用了 onBeforeRouteLeave（经列表页）才会拦路由，这里直接经 RouterView 渲染面板本身。 */
  root: VueWrapper
  panel: VueWrapper
  queryClient: QueryClient
  createCoach: ReturnType<typeof vi.fn>
  getCoach: ReturnType<typeof vi.fn>
}

/** 按编号核实的用例要替换详情接口的应答；焦点断言的用例要把面板附到 document。 */
async function mountPanel(options: {
  createCoach?: ReturnType<typeof vi.fn>
  getCoach?: ReturnType<typeof vi.fn>
  attach?: boolean
} = {}): Promise<Harness> {
  const createCoach = options.createCoach ?? vi.fn().mockResolvedValue(LIN1)
  const getCoach = options.getCoach ?? vi.fn()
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
        [coachApiKey as symbol]: { listCoaches: vi.fn(), getCoach, createCoach, updateCoach: vi.fn(), setCoachActive: vi.fn() } as unknown as CoachApi,
        [appContextKey as symbol]: { auth: reactive({ actor: ADMIN }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { root: wrapper, panel: wrapper.findComponent(CoachCreatePanel), queryClient, createCoach, getCoach }
}

async function fill(panel: VueWrapper, name: string, phone = ''): Promise<void> {
  await panel.findAll('input')[0]!.setValue(name)
  await panel.findAll('input')[1]!.setValue(phone)
}

async function submit(panel: VueWrapper): Promise<void> {
  await panel.get('form').trigger('submit')
  await flushPromises()
}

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
    expect(createCoach).toHaveBeenCalledWith({ name: '林一', phone: '13800000000' })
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

  it('结果未知（503 verify、网络错误、2xx 但形状不对）进入待核实，不自动重发', async () => {
    const createCoach = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce({ id: '13' } as unknown as CoachView)
    const { panel } = await mountPanel({ createCoach: createCoach })
    await fill(panel, '林一')
    await submit(panel)
    expect(panel.get('.notice--warn').text()).toContain('建档结果待核实')
    // 这几种结果未知都不带档案编号（无编号的 503、网络错误、形状不对的 2xx）：不能按编号核实，
    // 也不能自动重发——重复提交会建出两份档案，必须由管理员按姓名核对。
    expect(createCoach).toHaveBeenCalledTimes(1)

    // 「重新提交」依次遇到网络错误与「2xx 但响应体不是教练档案」：两种都按结果未知停在待核实。
    await panel.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(panel.get('.notice--warn').text()).toContain('建档结果待核实')
    await panel.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(panel.get('.notice--warn').text()).toContain('建档结果待核实')
    expect(panel.emitted('created')).toBeUndefined()
    // 待核实期间输入保留但只读。
    expect((panel.findAll('input')[0]!.element as HTMLInputElement).value).toBe('林一')
    expect(panel.findAll('input')[0]!.attributes('readonly')).toBeDefined()
    expect(panel.findAll('button').find(button => button.text() === '创建教练')).toBeUndefined()
  })

  it('「重新确认」发出 verify(提交的姓名)；「重新提交」用同一份输入再发一次', async () => {
    const createCoach = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockResolvedValueOnce(LIN1)
    const { panel } = await mountPanel({ createCoach: createCoach })
    await fill(panel, ' 林一 ', '')
    await submit(panel)
    await panel.findAll('button').find(button => button.text() === '重新确认')!.trigger('click')
    await flushPromises()
    expect(panel.emitted('verify')).toEqual([['林一']])

    await panel.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(createCoach).toHaveBeenCalledTimes(2)
    expect(createCoach.mock.calls[1]![0]).toEqual({ name: '林一', phone: null })
    const created = panel.emitted('created')
    expect(created).toEqual([[LIN1]])
  })

  it('结果未知带档案编号：按编号查详情，与提交内容一致按成功处理（与正常成功同一去向）', async () => {
    const createCoach = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify', undefined, LIN1.id))
    const getCoach = vi.fn().mockResolvedValue(LIN1)
    const { panel, queryClient, getCoach: fetched } = await mountPanel({ createCoach, getCoach })
    const setSpy = vi.spyOn(queryClient, 'setQueryData')
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await fill(panel, ' 林一 ', '13800000000')
    await submit(panel)
    // 自动核实按错误体里的编号查详情；查到的档案与提交的输入一致，按成功处理。
    expect(fetched).toHaveBeenCalledWith(LIN1.id, expect.any(AbortSignal))
    expect(setSpy).toHaveBeenCalledWith(['coach', '4', LIN1.id], LIN1)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['coaches', '4'] })
    expect(panel.emitted('created')).toEqual([[LIN1]])
    expect(panel.find('.notice--warn').exists()).toBe(false)
  })

  it('结果未知带档案编号但核实不一致：停在待核实并说明，再查一次仍不一致，不自动重发', async () => {
    const createCoach = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify', undefined, LIN1.id))
    const getCoach = vi.fn().mockResolvedValue({ ...LIN1, name: '林二' })
    // 附到 document 才能断言焦点去向。
    const { panel } = await mountPanel({ createCoach, getCoach, attach: true })
    await fill(panel, '林一', '13800000000')
    await submit(panel)
    const warn = panel.get('.notice--warn')
    expect(warn.text()).toContain('与提交的内容不一致')
    expect(panel.emitted('created')).toBeUndefined()
    expect(createCoach).toHaveBeenCalledTimes(1)
    // 不一致的结论：主按钮是「到列表核对」，「重新确认」降为次按钮，「重新提交」禁用并在悬浮说明里写明原因（保留而非移除）。
    const actions = panel.get('.notice__actions')
    expect(actions.get('.btn-primary').text()).toBe('到列表核对')
    expect(actions.findAll('button').find(button => button.text() === '重新确认')!.classes()).toContain('btn-secondary')
    const resubmitButton = actions.findAll('button').find(button => button.text() === '重新提交')!
    expect(resubmitButton.attributes('disabled')).toBeDefined()
    expect(resubmitButton.attributes('title')).toBe('档案不一致，多半已建出另一份，不再提供重新提交')
    // 结论落在按钮上时焦点仍在「重新确认」上（按钮没有因结论变化重建）。
    expect(document.activeElement).toBe(actions.findAll('button').find(button => button.text() === '重新确认')!.element)
    // 点「到列表核对」走收起路径：已经核对过不弹确认，先让列表按提交的姓名筛选再收起。
    await actions.get('.btn-primary').trigger('click')
    await flushPromises()
    const events = panel.emitted()
    expect(events.verify).toEqual([['林一']])
    expect(events.close).toBeTruthy()
    expect(panel.find('dialog').exists()).toBe(false)

    // 「重新确认」继续按编号查，结果仍不一致。
    const again = await mountPanel({ createCoach: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify', undefined, LIN1.id)), getCoach })
    await fill(again.panel, '林一', '13800000000')
    await submit(again.panel)
    await again.panel.findAll('button').find(button => button.text() === '重新确认')!.trigger('click')
    await flushPromises()
    expect(getCoach).toHaveBeenCalledTimes(3)
    expect(again.panel.get('.notice--warn').text()).toContain('与提交的内容不一致')
    expect(again.panel.emitted('verify')).toBeUndefined()
  })

  it('结果未知带档案编号核实一致后，面板复用时再一次带编号的结果未知仍能核实', async () => {
    const createCoach = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify', undefined, LIN1.id))
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify', undefined, LIN1.id))
    const getCoach = vi.fn().mockResolvedValue(LIN1)
    const { panel } = await mountPanel({ createCoach, getCoach })
    await fill(panel, '林一', LIN1.phone ?? '')
    await submit(panel)
    expect(panel.emitted('created')).toEqual([[LIN1]])

    // 不卸载面板再提交一次（单元环境直接复用组件实例）：又一次带编号的结果未知，
    // 核实不能被上一次「一致」分支留下的在途标志挡在「正在按教练编号核对档案…」。
    await submit(panel)
    expect(getCoach).toHaveBeenCalledTimes(2)
    expect(panel.emitted('created')).toEqual([[LIN1], [LIN1]])
    expect(panel.find('.notice--warn').exists()).toBe(false)
  })

  it('结果未知带档案编号但查不到（404）：停在待核实说明编号还没有档案', async () => {
    const createCoach = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify', undefined, LIN1.id))
    const getCoach = vi.fn().mockRejectedValueOnce(failure(404, '教练不存在'))
    const { panel, queryClient } = await mountPanel({ createCoach, getCoach })
    const setSpy = vi.spyOn(queryClient, 'setQueryData')
    await fill(panel, '林一', '13800000000')
    await submit(panel)
    expect(panel.get('.notice--warn').text()).toContain('这个编号还没有教练档案')
    expect(panel.emitted('created')).toBeUndefined()
    // 查不到的结论：主按钮换成「重新提交」，「重新确认」降为次按钮。
    const actions = panel.get('.notice__actions')
    expect(actions.get('.btn-primary').text()).toBe('重新提交')
    expect(actions.findAll('button').find(button => button.text() === '重新确认')!.classes()).toContain('btn-secondary')
    // 404 不写进详情缓存：详情键上没有这条记录，错误只记在核实自己的键上。
    expect(setSpy).not.toHaveBeenCalled()
    expect(queryClient.getQueryState(['coach', '4', LIN1.id])).toBeUndefined()
    expect(queryClient.getQueryState(['coach', '4', LIN1.id, 'verify'])?.status).toBe('error')
  })

  it('待核实按钮的主次跟着结论走：没有结论主按钮是重新确认，核对过（无编号）换重新提交', async () => {
    // 没有编号的结果未知停在「没有结论」：主按钮是「重新确认」。
    const createCoach = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const { panel } = await mountPanel({ createCoach, getCoach: vi.fn() })
    await fill(panel, '林一', '13800000000')
    await submit(panel)
    const actions = panel.get('.notice__actions')
    expect(actions.get('.btn-primary').text()).toBe('重新确认')
    expect(actions.findAll('button').find(button => button.text() === '重新提交')!.classes()).toContain('btn-secondary')

    // 点「重新确认」后列表按姓名筛好（verifyAsked）：主按钮换成「重新提交」。
    await actions.get('.btn-primary').trigger('click')
    await flushPromises()
    expect(panel.emitted('verify')).toEqual([['林一']])
    expect(actions.get('.btn-primary').text()).toBe('重新提交')
    expect(actions.findAll('button').find(button => button.text() === '重新确认')!.classes()).toContain('btn-secondary')
  })

  it('离线时按编号核实不挂起：落到暂时无法查询，详情接口只调一次', async () => {
    const createCoach = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify', undefined, LIN1.id))
    const getCoach = vi.fn().mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
    const { panel, getCoach: fetched } = await mountPanel({ createCoach, getCoach })
    // 离线是一次性核实查询的必经场景：不写 networkMode: 'always' 的话 fetchQuery 会挂起等联网，
    // 界面停在「正在按教练编号核对档案…」。这里把离线还原放 finally，后面的用例共用这个单例。
    onlineManager.setOnline(false)
    try {
      await fill(panel, '林一', '13800000000')
      await submit(panel)
      expect(panel.get('.notice--warn').text()).toContain('暂时无法查询')
      expect(fetched).toHaveBeenCalledTimes(1)
    } finally {
      onlineManager.setOnline(true)
    }
  })

  it('带编号核实停在待核实后点「取消」：先发 verify(提交的姓名) 再发 close；普通表单态只发 close', async () => {
    const createCoach = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify', undefined, LIN1.id))
    const getCoach = vi.fn().mockResolvedValue({ ...LIN1, name: '林二' })
    const { panel } = await mountPanel({ createCoach, getCoach })
    await fill(panel, '林一', '13800000000')
    await submit(panel)
    // 核实已得出不一致（核对过），点「取消」不再弹确认：先让列表按姓名筛选，再收起面板。
    expect(panel.get('.notice--warn').text()).toContain('与提交的内容不一致')
    await panel.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    expect(panel.find('dialog').exists()).toBe(false)
    expect(panel.emitted('verify')).toEqual([['林一']])
    expect(panel.emitted('close')).toHaveLength(1)
    // emitted 的键按首次触发插入（还混有 input、submit 等原生事件）：verify 的首次触发在 close 之前。
    const order = Object.keys(panel.emitted())
    expect(order.indexOf('verify')).toBeLessThan(order.indexOf('close'))

    // 没有进入待核实的普通表单态点「取消」只收起，不触发列表筛选。
    const plain = await mountPanel()
    await plain.panel.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    expect(plain.panel.emitted('close')).toHaveLength(1)
    expect(plain.panel.emitted('verify')).toBeUndefined()
  })

  it('查不到的点「重新提交」：POST 在途期间提示不落到「下方列表已按姓名筛选」', async () => {
    const createCoach = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify', undefined, LIN1.id))
      .mockReturnValueOnce(new Promise<CoachView>(() => {}))
    const getCoach = vi.fn().mockRejectedValue(failure(404, '教练不存在'))
    const { panel } = await mountPanel({ createCoach, getCoach })
    await fill(panel, '林一', '13800000000')
    await submit(panel)
    expect(panel.get('.notice--warn').text()).toContain('这个编号还没有教练档案')
    // 「重新提交」不再先把编号置回 null：带编号的提示条在 POST 应答前保持原样，
    // 「下方列表已按姓名筛选」是没有编号且已核对过的分支，不应在这时出现。
    await panel.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    const warn = panel.get('.notice--warn')
    expect(warn.text()).not.toContain('下方列表已按姓名筛选')
    expect(warn.text()).toContain('还没有教练档案')
    // 「重新提交」进入在途：按钮显示正在建档并被禁用。
    expect(panel.findAll('button').find(button => button.text() === '正在建档…')!.attributes('disabled')).toBeDefined()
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
