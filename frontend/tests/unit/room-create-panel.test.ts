import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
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

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', fields?: string[]) {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId: null, fields }, status)
}

interface Harness {
  /** 挂载 RouterView 的宿主组件：面板用了 onBeforeRouteLeave（经列表页）才会拦路由，这里直接经 RouterView 渲染面板本身。 */
  root: VueWrapper
  panel: VueWrapper
  queryClient: QueryClient
  createRoom: ReturnType<typeof vi.fn>
}

async function mountPanel(createRoom: ReturnType<typeof vi.fn> = vi.fn().mockResolvedValue(ROOM1)): Promise<Harness> {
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
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [roomApiKey as symbol]: { listRooms: vi.fn(), getRoom: vi.fn(), createRoom, updateRoom: vi.fn(), setRoomActive: vi.fn() } as unknown as RoomApi,
        [appContextKey as symbol]: { auth: reactive({ actor: ADMIN }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { root: wrapper, panel: wrapper.findComponent(RoomCreatePanel), queryClient, createRoom }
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

  it('结果未知（503 verify、网络错误、2xx 但形状不对）进入待核实，不自动重发', async () => {
    const createRoom = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce({ id: '13' } as unknown as RoomView)
    const { panel } = await mountPanel(createRoom)
    await fill(panel, '操房 A')
    await submit(panel)
    expect(panel.get('.notice--warn').text()).toContain('建档结果待核实')
    // 场地建档没有请求编号，且名称不是唯一键，不能自动核实；重复提交会建出两条同名场地，必须由管理员核对。
    expect(createRoom).toHaveBeenCalledTimes(1)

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

  it('「刷新核对」发出 verify(提交的名称)；「重新提交」用同一份输入再发一次', async () => {
    const createRoom = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockResolvedValueOnce(ROOM1)
    const { panel } = await mountPanel(createRoom)
    await fill(panel, ' 操房 A ', '')
    await submit(panel)
    await panel.findAll('button').find(button => button.text() === '刷新核对')!.trigger('click')
    await flushPromises()
    expect(panel.emitted('verify')).toEqual([['操房 A']])

    await panel.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(createRoom).toHaveBeenCalledTimes(2)
    expect(createRoom.mock.calls[1]![0]).toEqual({ name: '操房 A', location: null })
    const created = panel.emitted('created')
    expect(created).toEqual([[ROOM1]])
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
    expect(root.findComponent(RoomCreatePanel).exists()).toBe(true)
  })
})
