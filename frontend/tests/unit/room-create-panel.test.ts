import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { onlineManager, QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import RoomCreatePanel from '../../src/features/courses/venues/components/RoomCreatePanel.vue'
import { appContextKey } from '../../src/app/context'
import { roomApiKey, type RoomApi, type RoomView } from '../../src/features/courses/venues/api'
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

const CREATED = '2026-12-07T12:00:00Z'
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const ROOM1: RoomView = { id: '13', name: '操房 A', location: '3 层东侧', isActive: true, createdAt: CREATED, updatedAt: CREATED }

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', fields?: string[], recordId: string | null = null) {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId, fields }, status)
}

interface Harness {
  /** 挂载 RouterView 的宿主组件：面板用了 onBeforeRouteLeave（经列表页）才会拦路由，这里直接经 RouterView 渲染面板本身。 */
  root: VueWrapper
  panel: VueWrapper
  queryClient: QueryClient
  createRoom: ReturnType<typeof vi.fn>
  getRoom: ReturnType<typeof vi.fn>
}

async function mountPanel(createRoom: ReturnType<typeof vi.fn> = vi.fn().mockResolvedValue(ROOM1), getRoom: ReturnType<typeof vi.fn> = vi.fn()): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: RoomCreatePanel },
      { path: '/elsewhere', component: { template: '<div>别处</div>' } },
    ],
  })
  router.push('/')
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount({ template: '<RouterView />' }, {
    // 待核实态把焦点移到提示条的「重新确认」：不附到 document，focus() 不会改 document.activeElement。
    attachTo: document.body,
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [roomApiKey as symbol]: { listRooms: vi.fn(), getRoom, createRoom, updateRoom: vi.fn(), setRoomActive: vi.fn() } as unknown as RoomApi,
        [appContextKey as symbol]: { auth: reactive({ actor: ADMIN }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { root: wrapper, panel: wrapper.findComponent(RoomCreatePanel), queryClient, createRoom, getRoom }
}

async function fill(panel: VueWrapper, name: string, location = ''): Promise<void> {
  await panel.findAll('input')[0]!.setValue(name)
  await panel.findAll('input')[1]!.setValue(location)
}

async function submit(panel: VueWrapper): Promise<void> {
  await panel.get('form').trigger('submit')
  await flushPromises()
}

describe('场地新建面板（模拟响应）', () => {
  it('前端校验不通过：不发请求，错误在字段下，输入保留', async () => {
    const { panel, createRoom } = await mountPanel()
    await submit(panel)
    expect(panel.get('.field__error').text()).toBe('请填写名称。')
    expect(createRoom).not.toHaveBeenCalled()

    await fill(panel, '房'.repeat(101), '层'.repeat(201))
    await submit(panel)
    expect(panel.findAll('.field__error').map(item => item.text()))
      .toEqual(['名称不能超过 100 个字符。', '位置不能超过 200 个字符。'])
    expect(createRoom).not.toHaveBeenCalled()
    expect((panel.findAll('input')[0]!.element as HTMLInputElement).value).toBe('房'.repeat(101))
  })

  it('提交中输入只读、按钮禁用；位置留空时请求体 location 是 null；成功后发出 created(view)，写入详情缓存并让列表缓存失效', async () => {
    let resolve!: (value: RoomView) => void
    const createRoom = vi.fn().mockReturnValue(new Promise<RoomView>(done => { resolve = done }))
    const { panel, queryClient } = await mountPanel(createRoom)
    const setSpy = vi.spyOn(queryClient, 'setQueryData')
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')

    await fill(panel, ' 操房 A ', '')
    await panel.get('form').trigger('submit')
    await flushPromises()
    expect(createRoom).toHaveBeenCalledWith({ name: '操房 A', location: null })
    expect(panel.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect(panel.findAll('input').map(input => input.attributes('readonly'))).toEqual([expect.any(String), expect.any(String)])

    resolve(ROOM1)
    await flushPromises()
    expect(setSpy).toHaveBeenCalledWith(['room', '4', '13'], ROOM1)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['rooms', '4'] })
    const created = panel.emitted('created')
    expect(created).toEqual([[ROOM1]])
  })

  it('422 的 fields 都对应输入框时是行内错误，否则是表单顶部提示；输入保留', async () => {
    const createRoom = vi.fn()
      .mockRejectedValueOnce(failure(422, '场地名称须为 1 至 100 字', 'continue', ['name']))
      .mockRejectedValueOnce(failure(422, '请求字段格式不正确', 'continue', ['requestId']))
    const { panel } = await mountPanel(createRoom)
    await fill(panel, '操房 A')
    await submit(panel)
    expect(panel.get('.field__error').text()).toBe('场地名称须为 1 至 100 字')
    expect(panel.find('.notice--err').exists()).toBe(false)
    expect((panel.findAll('input')[0]!.element as HTMLInputElement).value).toBe('操房 A')

    // fields 对不上输入框（如 requestId）时不用行内，在表单顶部显示后端说明。
    await submit(panel)
    expect(panel.get('.notice--err').text()).toBe('请求字段格式不正确')
    expect(panel.findAll('.field__error').length).toBe(0)
    expect((panel.findAll('input')[0]!.element as HTMLInputElement).value).toBe('操房 A')
  })

  it('结果未知（503 verify 不带编号、网络错误、2xx 但形状不对）进入待核实，不自动重发、不自动查询', async () => {
    const createRoom = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce({ id: '13' } as unknown as RoomView)
    const { panel, getRoom } = await mountPanel(createRoom)
    await fill(panel, '操房 A')
    await submit(panel)
    expect(panel.get('.notice--warn').text()).toContain('建档结果待核实')
    // 不带编号的（网络错误、超时、服务返回前失败）没有可查的编号：不自动核实，交给页面按名称筛选，由管理员核对。
    expect(createRoom).toHaveBeenCalledTimes(1)
    expect(getRoom).not.toHaveBeenCalled()

    // 「重新提交」依次遇到网络错误与「2xx 但响应体不是场地档案」：两种都按结果未知停在待核实。
    await panel.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(panel.get('.notice--warn').text()).toContain('建档结果待核实')
    await panel.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(panel.get('.notice--warn').text()).toContain('建档结果待核实')
    expect(panel.emitted('created')).toBeUndefined()
    // 待核实期间输入保留但只读。
    expect((panel.findAll('input')[0]!.element as HTMLInputElement).value).toBe('操房 A')
    expect(panel.findAll('input')[0]!.attributes('readonly')).toBeDefined()
    expect(panel.findAll('button').find(button => button.text() === '创建场地')).toBeUndefined()
  })

  it('「重新确认」发出 verify(提交的名称)；「重新提交」用同一份输入再发一次', async () => {
    const createRoom = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockResolvedValueOnce(ROOM1)
    const { panel } = await mountPanel(createRoom)
    await fill(panel, ' 操房 A ', '')
    await submit(panel)
    await panel.findAll('button').find(button => button.text() === '重新确认')!.trigger('click')
    await flushPromises()
    expect(panel.emitted('verify')).toEqual([['操房 A']])

    await panel.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(createRoom).toHaveBeenCalledTimes(2)
    expect(createRoom.mock.calls[1]![0]).toEqual({ name: '操房 A', location: null })
    const created = panel.emitted('created')
    expect(created).toEqual([[ROOM1]])
  })

  it('提示条按钮按结论切换主次：没有结论主按钮是重新确认；查不到主按钮是重新提交；不一致主按钮是到列表核对且重新提交不可用', async () => {
    // 没有结论（不带编号的结果未知）：先重新确认一次再决定，主按钮「重新确认」。
    const unchecked = await mountPanel(
      vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify')),
    )
    await fill(unchecked.panel, '操房 A')
    await submit(unchecked.panel)
    expect(unchecked.panel.get('.notice--warn .btn-primary').text()).toBe('重新确认')
    expect(unchecked.panel.get('.notice--warn .btn-secondary').text()).toBe('重新提交')

    // 查不到（编号核实 404，提交没有落地）：重新提交是安全的，做主按钮。
    const notFound = await mountPanel(
      vi.fn().mockRejectedValue(failure(503, '提交结果未知，请核实', 'verify', undefined, '9')),
      vi.fn().mockRejectedValue(failure(404, '场地不存在')),
    )
    await fill(notFound.panel, '壁球馆')
    await submit(notFound.panel)
    expect(notFound.panel.get('.notice--warn').text()).toContain('这个编号还没有场地档案')
    expect(notFound.panel.get('.notice--warn .btn-primary').text()).toBe('重新提交')
    expect(notFound.panel.get('.notice--warn .btn-secondary').text()).toBe('重新确认')

    // 不一致（编号查到但内容不同）：主按钮换成「到列表核对」；重新提交会建出两条同名场地，
    // 按钮用 aria-disabled 标注兜底（不用 disabled：禁用的按钮不可聚焦，键盘焦点会掉回 body）。
    const mismatch = await mountPanel(
      vi.fn().mockRejectedValue(failure(503, '提交结果未知，请核实', 'verify', undefined, '9')),
      vi.fn().mockResolvedValue({ ...ROOM1, id: '9', name: '别的场地' }),
    )
    await fill(mismatch.panel, '壁球馆')
    await submit(mismatch.panel)
    expect(mismatch.panel.get('.notice--warn').text()).toContain('与提交的内容不一致')
    expect(mismatch.panel.get('.notice--warn .btn-primary').text()).toBe('到列表核对')
    const mismatchResubmit = mismatch.panel.findAll('button').find(button => button.text() === '重新提交')
    expect(mismatchResubmit).toBeDefined()
    expect(mismatchResubmit!.attributes('aria-disabled')).toBe('true')
    expect(mismatchResubmit!.attributes('disabled')).toBeUndefined()
    expect(mismatchResubmit!.attributes('title')).toContain('重复提交会建出两条同名场地')
  })

  it('不一致结论下点「重新提交」不重发：aria-disabled 只是标注，点击由守卫挡住', async () => {
    const getRoom = vi.fn().mockResolvedValue({ ...ROOM1, id: '9', name: '别的场地' })
    const { panel, createRoom } = await mountPanel(vi.fn().mockRejectedValue(failure(503, '提交结果未知，请核实', 'verify', undefined, '9')), getRoom)
    await fill(panel, '壁球馆')
    await submit(panel)
    expect(panel.get('.notice--warn').text()).toContain('与提交的内容不一致')
    // 重复提交会建出两条同名场地：按钮保持可聚焦，点击被入口守卫挡住，不发第二次 POST。
    const resubmit = panel.findAll('button').find(button => button.text() === '重新提交')!
    expect(resubmit.attributes('aria-disabled')).toBe('true')
    await resubmit.trigger('click')
    await flushPromises()
    expect(createRoom).toHaveBeenCalledTimes(1)
  })

  it('不一致后点「到列表核对」：先发出 verify(提交的名称) 让列表按名称筛选，再收起面板，不弹确认', async () => {
    const other: RoomView = { id: '9', name: '别的场地', location: null, isActive: true, createdAt: CREATED, updatedAt: CREATED }
    const getRoom = vi.fn().mockResolvedValue(other)
    const createRoom = vi.fn().mockRejectedValue(failure(503, '提交结果未知，请核实', 'verify', undefined, '9'))
    const { panel } = await mountPanel(createRoom, getRoom)
    await fill(panel, '壁球馆')
    await submit(panel)
    expect(panel.get('.notice--warn').text()).toContain('与提交的内容不一致')

    // 面板自己的收起路径：与核对有结论后点「取消」相同，先筛选再收起，不弹确认对话框。
    await panel.findAll('button').find(button => button.text() === '到列表核对')!.trigger('click')
    await flushPromises()
    expect(panel.emitted('verify')).toEqual([['壁球馆']])
    expect(panel.emitted('close')).toHaveLength(1)
    expect(panel.find('dialog').exists()).toBe(false)
  })

  it('503 verify 带编号：自动按编号查详情，与提交一致时按成功处理', async () => {
    const created: RoomView = { id: '9', name: '壁球馆', location: null, isActive: true, createdAt: CREATED, updatedAt: CREATED }
    const getRoom = vi.fn().mockResolvedValue(created)
    const createRoom = vi.fn().mockRejectedValue(failure(503, '提交结果未知，请核实', 'verify', undefined, '9'))
    const { panel, queryClient } = await mountPanel(createRoom, getRoom)
    const setSpy = vi.spyOn(queryClient, 'setQueryData')
    await fill(panel, '壁球馆')
    await submit(panel)
    // 一个 POST，不自动重发；核实查询走错误体带回的编号 9，详情缓存写入查到的档案。
    expect(createRoom).toHaveBeenCalledTimes(1)
    expect(getRoom).toHaveBeenCalledTimes(1)
    expect(getRoom).toHaveBeenCalledWith('9', expect.any(AbortSignal))
    expect(setSpy).toHaveBeenCalledWith(['room', '4', '9'], created)
    // 与提交内容一致：面板回表单并发出 created，页面据此关面板开详情。
    expect(panel.emitted('created')).toEqual([[created]])
    expect(panel.find('.notice--warn').exists()).toBe(false)
  })

  it('503 verify 带编号但查到的档案与提交不一致：停在待核实；「重新确认」按编号再查一次', async () => {
    const other: RoomView = { id: '9', name: '别的场地', location: null, isActive: true, createdAt: CREATED, updatedAt: CREATED }
    const created: RoomView = { id: '9', name: '壁球馆', location: null, isActive: true, createdAt: CREATED, updatedAt: CREATED }
    const getRoom = vi.fn().mockResolvedValueOnce(other).mockResolvedValueOnce(created)
    const createRoom = vi.fn().mockRejectedValue(failure(503, '提交结果未知，请核实', 'verify', undefined, '9'))
    const { panel } = await mountPanel(createRoom, getRoom)
    await fill(panel, '壁球馆')
    await submit(panel)
    const warn = panel.get('.notice--warn')
    expect(warn.text()).toContain('与提交的内容不一致')
    expect(panel.emitted('created')).toBeUndefined()

    // 待核实时「重新确认」按编号再查，不再按名称筛列表；这次一致，按成功处理。
    await panel.findAll('button').find(button => button.text() === '重新确认')!.trigger('click')
    await flushPromises()
    expect(getRoom).toHaveBeenCalledTimes(2)
    expect(panel.emitted('created')).toHaveLength(1)
    expect(panel.emitted('verify')).toBeUndefined()
  })

  it('503 verify 带编号但按编号查不到（404）：停在没有建档的说明，之后可以重新提交', async () => {
    const getRoom = vi.fn().mockRejectedValue(failure(404, '场地不存在'))
    const createRoom = vi.fn().mockRejectedValue(failure(503, '提交结果未知，请核实', 'verify', undefined, '9'))
    const { panel } = await mountPanel(createRoom, getRoom)
    await fill(panel, '壁球馆')
    await submit(panel)
    expect(getRoom).toHaveBeenCalledWith('9', expect.any(AbortSignal))
    expect(panel.get('.notice--warn').text()).toContain('这个编号还没有场地档案')
    expect(panel.emitted('created')).toBeUndefined()
    // 编号查不到说明提交没有落地：待核实状态下「重新提交」仍可用。
    expect(panel.findAll('button').find(button => button.text() === '重新提交')).toBeDefined()
  })

  it('查询中的「重新确认」用 aria-disabled 与 aria-busy 标注且保持可聚焦：焦点不掉回 body', async () => {
    // 核实查询扣住不返回，停在「正在查询…」：按钮不带 disabled（禁用会让浏览器把焦点交回 body），用属性标注状态。
    const getRoom = vi.fn().mockReturnValue(new Promise<RoomView>(() => {}))
    const createRoom = vi.fn().mockRejectedValue(failure(503, '提交结果未知，请核实', 'verify', undefined, '9'))
    const { panel } = await mountPanel(createRoom, getRoom)
    await fill(panel, '壁球馆')
    await submit(panel)
    const recheck = panel.findAll('button').find(button => button.text() === '正在查询…')!
    expect(recheck.attributes('aria-disabled')).toBe('true')
    expect(recheck.attributes('aria-busy')).toBe('true')
    expect(recheck.attributes('disabled')).toBeUndefined()
    // 提交触发时焦点在「创建场地」上，它随待核实态一起被卸载；焦点应已移到提示条的「重新确认」上。
    expect(recheck.element).toBe(document.activeElement)
    // 查询在途时再点不发第二次核实请求。
    await recheck.trigger('click')
    await flushPromises()
    expect(getRoom).toHaveBeenCalledTimes(1)
  })

  it('键盘流：焦点在「创建场地」上提交，自动核实停在待核实后焦点在「重新确认」；不带编号的待核实态同样', async () => {
    // 带编号、核实查不到（提交没有落地）：自动核实结束后停在待核实，焦点留在「重新确认」上。
    const getRoom = vi.fn().mockRejectedValue(failure(404, '场地不存在'))
    const createRoom = vi.fn().mockRejectedValue(failure(503, '提交结果未知，请核实', 'verify', undefined, '9'))
    const { panel } = await mountPanel(createRoom, getRoom)
    await fill(panel, '壁球馆')
    // jsdom 不实现回车在提交按钮上的默认提交：把焦点放在「创建场地」上再派发 submit 事件，代表键盘流的起点。
    panel.findAll('button').find(button => button.text() === '创建场地')!.element.focus()
    await panel.get('form').trigger('submit')
    await flushPromises()
    expect(panel.get('.notice--warn').text()).toContain('这个编号还没有场地档案')
    expect(document.activeElement).toBe(panel.findAll('button').find(button => button.text() === '重新确认')!.element)

    // 不带编号（网络错误等）：没有自动核实，进入待核实后焦点同样落在「重新确认」上。
    const plain = await mountPanel(vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。')))
    await fill(plain.panel, '操房 A')
    await submit(plain.panel)
    expect(plain.panel.get('.notice--warn').text()).toContain('建档结果待核实')
    expect(document.activeElement).toBe(plain.panel.findAll('button').find(button => button.text() === '重新确认')!.element)
  })

  it('离线时按编号核实不挂起等联网：查询失败直接落到「暂时无法查询」', async () => {
    // 核实查询 networkMode: 'always'：离线时照样发出（这里用拒收的 getRoom 代替失败的适配层），
    // 不停在「正在按场地编号核对…」；没有这个选项时查询会挂起，getRoom 不会被调用，用例断言失败。
    const getRoom = vi.fn().mockRejectedValue(new Error('网络中断'))
    const createRoom = vi.fn().mockRejectedValue(failure(503, '提交结果未知，请核实', 'verify', undefined, '9'))
    const { panel } = await mountPanel(createRoom, getRoom)
    onlineManager.setOnline(false)
    try {
      await fill(panel, '壁球馆')
      await submit(panel)
      expect(getRoom).toHaveBeenCalledTimes(1)
      expect(panel.get('.notice--warn').text()).toContain('暂时无法查询')
      expect(panel.emitted('created')).toBeUndefined()
    } finally {
      onlineManager.setOnline(true)
    }
  })

  it('待核实时点「取消」先弹确认对话框，确认后才发出 close；点「仍然离开」前留下面板', async () => {
    const createRoom = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const { panel, root } = await mountPanel(createRoom)
    await fill(panel, '操房 A')
    await submit(panel)
    expect(panel.find('dialog').exists()).toBe(false)

    await panel.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    const dialog = panel.get('dialog')
    expect(dialog.text()).toContain('提交结果还没有确认？')
    expect(dialog.text()).toContain('离开后列表会按这个场地的名称筛选')
    // 确认之前既不收起，也不让列表按名称筛选。
    expect(panel.emitted('close')).toBeUndefined()
    expect(panel.emitted('verify')).toBeUndefined()

    // 对话框的「取消」是主按钮：留在面板，不发 close。
    await dialog.get('.btn-primary').trigger('click')
    await flushPromises()
    expect(panel.emitted('close')).toBeUndefined()
    expect(panel.emitted('verify')).toBeUndefined()

    await panel.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    await panel.get('dialog').get('.btn-danger').trigger('click')
    await flushPromises()
    // 确认离开后先发 verify(提交的名称) 让列表按名称筛选，再收起面板。
    expect(panel.emitted('verify')).toEqual([['操房 A']])
    expect(panel.emitted('close')).toHaveLength(1)
    expect(root.findComponent(RoomCreatePanel).exists()).toBe(true)
  })

  it('核对有结论（不一致）后点「取消」不弹确认：先发 verify(提交的名称) 让列表按名称筛选，再收起面板', async () => {
    const other: RoomView = { id: '9', name: '别的场地', location: null, isActive: true, createdAt: CREATED, updatedAt: CREATED }
    const getRoom = vi.fn().mockResolvedValue(other)
    const createRoom = vi.fn().mockRejectedValue(failure(503, '提交结果未知，请核实', 'verify', undefined, '9'))
    const { panel } = await mountPanel(createRoom, getRoom)
    await fill(panel, '壁球馆')
    await submit(panel)
    expect(panel.get('.notice--warn').text()).toContain('不一致')
    expect(panel.emitted('verify')).toBeUndefined()

    // 核对已有结论的关闭不再弹确认：verify 在 close 之前发出，参数是提交的名称。
    await panel.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    expect(panel.emitted('verify')).toEqual([['壁球馆']])
    expect(panel.emitted('close')).toHaveLength(1)
    expect(panel.find('dialog').exists()).toBe(false)
  })

  it('普通表单态点「取消」只发出 close，不让列表按名称筛选', async () => {
    const { panel } = await mountPanel()
    await fill(panel, '操房 A')
    await panel.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    expect(panel.emitted('close')).toHaveLength(1)
    expect(panel.emitted('verify')).toBeUndefined()
    expect(panel.emitted('created')).toBeUndefined()
  })
})
