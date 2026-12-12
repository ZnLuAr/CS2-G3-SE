import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import RoomDetailPanel from '../../src/features/courses/venues/components/RoomDetailPanel.vue'
import { appContextKey } from '../../src/app/context'
import { roomApiKey, type RoomApi, type RoomView } from '../../src/features/courses/venues/api'
import { ApiError } from '../../src/shared/api/errors'
import { formatDateTime } from '../../src/shared/format'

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
const ROOM2: RoomView = { id: '7', name: '泳池', location: null, isActive: false, createdAt: CREATED, updatedAt: CREATED }

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', fields?: string[]) {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId: null, fields }, status)
}

interface MountOptions {
  roomId?: string
  getRoom?: ReturnType<typeof vi.fn>
  updateRoom?: ReturnType<typeof vi.fn>
  setRoomActive?: ReturnType<typeof vi.fn>
}

interface Harness {
  panel: VueWrapper
  queryClient: QueryClient
  getRoom: ReturnType<typeof vi.fn>
  updateRoom: ReturnType<typeof vi.fn>
  setRoomActive: ReturnType<typeof vi.fn>
}

async function mountDetail(options: MountOptions = {}): Promise<Harness> {
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: { template: '<div />' } }] })
  router.push('/')
  await router.isReady()
  const getRoom = options.getRoom ?? vi.fn().mockImplementation((id: string) => Promise.resolve(id === ROOM2.id ? ROOM2 : ROOM1))
  const updateRoom = options.updateRoom ?? vi.fn().mockResolvedValue({ ...ROOM1 })
  const setRoomActive = options.setRoomActive ?? vi.fn().mockResolvedValue({ ...ROOM1 })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const panel = mount(RoomDetailPanel, {
    props: { roomId: options.roomId ?? ROOM1.id },
    // 面板把焦点移到输入与标题：不附到 document，focus() 不会改 document.activeElement。
    attachTo: document.body,
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [roomApiKey as symbol]: { listRooms: vi.fn(), getRoom, createRoom: vi.fn(), updateRoom, setRoomActive } as unknown as RoomApi,
        // 详情页从应用上下文取当前账号放进查询键；上下文用 reactive 对齐真实 store 的 ref 解包。
        [appContextKey as symbol]: { auth: reactive({ actor: ADMIN }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { panel, queryClient, getRoom, updateRoom, setRoomActive }
}

async function enterEdit(panel: VueWrapper): Promise<void> {
  await panel.findAll('button').find(button => button.text() === '修改资料')!.trigger('click')
  await flushPromises()
}

async function fill(panel: VueWrapper, name: string, location: string): Promise<void> {
  await panel.findAll('input')[0]!.setValue(name)
  await panel.findAll('input')[1]!.setValue(location)
}

async function save(panel: VueWrapper): Promise<void> {
  await panel.get('form').trigger('submit')
  await flushPromises()
}

/** 停用（目标 false）或恢复（目标 true）走完确认对话框。 */
async function confirmActive(panel: VueWrapper, label: string, confirmClass: string): Promise<void> {
  await panel.findAll('button').find(button => button.text() === label)!.trigger('click')
  await flushPromises()
  await panel.get('dialog').get(confirmClass).trigger('click')
  await flushPromises()
}

describe('场地详情面板（模拟响应）', () => {
  it('按编号请求详情并渲染六个字段；换编号后重新请求（查询键是 computed）；位置为空显示占位符', async () => {
    const { panel, getRoom } = await mountDetail()
    expect(getRoom).toHaveBeenCalledWith('13', expect.any(AbortSignal))
    expect(panel.findAll('dl.kv dt').map(dt => dt.text()))
      .toEqual(['场地编号', '名称', '位置', '状态', '建档时间', '更新时间'])
    expect(panel.findAll('dl.kv dd').map(dd => dd.text()))
      .toEqual(['13', '操房 A', '3 层东侧', '启用', formatDateTime(CREATED), formatDateTime(CREATED)])

    // 空位置显示占位符。
    const empty = await mountDetail({ roomId: ROOM2.id })
    expect(empty.panel.findAll('dl.kv dd').map(dd => dd.text()))
      .toEqual(['7', '泳池', '—', '停用', formatDateTime(CREATED), formatDateTime(CREATED)])

    // 换目标场地：查询键是 computed（直接写 props 取的是 setup 时的快照），重新请求另一个场地并渲染。
    const getRoom2 = vi.fn().mockResolvedValueOnce(ROOM1).mockResolvedValueOnce(ROOM2)
    const swapped = await mountDetail({ getRoom: getRoom2 })
    await swapped.panel.setProps({ roomId: ROOM2.id })
    await flushPromises()
    expect(getRoom2).toHaveBeenNthCalledWith(1, '13', expect.any(AbortSignal))
    expect(getRoom2).toHaveBeenNthCalledWith(2, '7', expect.any(AbortSignal))
    expect(swapped.panel.findAll('dl.kv dd').map(dd => dd.text())[1]).toBe('泳池')
  })

  it('加载失败显示错误与重试；404 显示没有找到这个场地，点返回列表发出 close', async () => {
    const getRoom = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(ROOM1)
    const { panel } = await mountDetail({ getRoom })
    const alert = panel.get('[role="alert"]')
    expect(alert.text()).toContain('场地资料加载失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(getRoom).toHaveBeenCalledTimes(2)
    expect(panel.get('dl.kv').text()).toContain('操房 A')

    const missing = await mountDetail({ getRoom: vi.fn().mockRejectedValue(failure(404, '场地不存在')) })
    expect(missing.panel.text()).toContain('没有找到这个场地')
    await missing.panel.findAll('button').find(button => button.text() === '返回列表')!.trigger('click')
    await flushPromises()
    expect(missing.panel.emitted('close')).toHaveLength(1)
  })

  it('进入编辑态焦点在名称输入并预填原值；没有改动点取消直接回查看态；有改动先弹确认，放弃后显示服务端的值', async () => {
    const { panel } = await mountDetail()
    await enterEdit(panel)
    // 编辑态沿用查看态的固定编号：行上的 aria-controls 指向 room-detail-panel，编辑期间它仍然存在。
    expect(panel.find('form.room-edit').attributes('id')).toBe('room-detail-panel')
    const nameInput = panel.findAll('input')[0]!
    expect(document.activeElement).toBe(nameInput.element)
    expect((panel.findAll('input')[0]!.element as HTMLInputElement).value).toBe('操房 A')
    expect((panel.findAll('input')[1]!.element as HTMLInputElement).value).toBe('3 层东侧')

    // 没有改动：直接回查看态，不弹对话框。
    await panel.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    expect(panel.find('dialog').exists()).toBe(false)
    expect(panel.get('dl.kv').text()).toContain('操房 A')

    // 有改动：先弹确认；点对话框的「取消」（主按钮）留在编辑态。
    await enterEdit(panel)
    await fill(panel, '操房 A1', '3 层东侧')
    await panel.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    const dialog = panel.get('dialog')
    expect(dialog.text()).toContain('放弃已修改的内容？')
    await dialog.get('.btn-primary').trigger('click')
    await flushPromises()
    expect(panel.find('form').exists()).toBe(true)

    await panel.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    await panel.get('dialog').get('.btn-danger--solid').trigger('click')
    await flushPromises()
    // 放弃修改后回查看态，显示服务端的值。
    expect(panel.find('form').exists()).toBe(false)
    expect(panel.get('dl.kv').text()).toContain('操房 A')
    expect(panel.get('dl.kv').text()).not.toContain('操房 A1')
  })

  it('保存成功：写入详情缓存、让列表缓存失效、回查看态并提示已保存；清空位置后请求体 location 是 null', async () => {
    const updated: RoomView = { ...ROOM1, name: '操房 A1', updatedAt: '2026-12-08T12:00:00Z' }
    const { panel, queryClient, updateRoom } = await mountDetail({ updateRoom: vi.fn().mockResolvedValue(updated) })
    const setSpy = vi.spyOn(queryClient, 'setQueryData')
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await enterEdit(panel)
    await fill(panel, ' 操房 A1 ', '3 层东侧')
    await save(panel)
    expect(updateRoom).toHaveBeenCalledWith('13', { name: '操房 A1', location: '3 层东侧' })
    expect(setSpy).toHaveBeenCalledWith(['room', '4', '13'], updated)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['rooms', '4'] })
    expect(panel.emitted('refresh-list')).toHaveLength(1)
    expect(panel.get('.notice--ok').text()).toContain('场地资料已保存')
    expect(panel.get('dl.kv').text()).toContain('操房 A1')
    expect(panel.find('form').exists()).toBe(false)
    // 编辑保存成功回到查看态后焦点回到「修改资料」按钮：它刚随查看态一起重新出现。
    expect(document.activeElement).toBe(panel.findAll('button').find(button => button.text() === '修改资料')!.element)

    // 位置清空后保存：留空的位置显式发 null。
    await enterEdit(panel)
    await fill(panel, ' 操房 A1 ', '   ')
    await save(panel)
    expect(updateRoom).toHaveBeenLastCalledWith('13', { name: '操房 A1', location: null })
  })

  it('停用与恢复都经确认对话框；取消不发请求；确认后请求体是目标状态，提示分别到位', async () => {
    const active = await mountDetail({ setRoomActive: vi.fn().mockResolvedValue({ ...ROOM1, isActive: false }) })
    // 启用场地的详情里「停用场地」是红字次按钮（破坏性动作，实色红只出现在确认对话框里）；「恢复场地」只在停用场地的详情里出现且是主按钮。
    const stop = active.panel.findAll('.room-panel__actions button').find(button => button.text() === '停用场地')!
    expect(stop.classes()).toContain('btn-danger')
    expect(stop.classes()).not.toContain('btn-danger--solid')
    await stop.trigger('click')
    await flushPromises()
    const dialog = active.panel.get('dialog')
    expect(dialog.text()).toContain('停用场地？')
    expect(dialog.text()).toContain('将停用操房 A（场地编号 13）')
    // 对话框的「取消」是主按钮：不发请求。
    await dialog.get('.btn-primary').trigger('click')
    await flushPromises()
    expect(active.setRoomActive).not.toHaveBeenCalled()

    await active.panel.findAll('button').find(button => button.text() === '停用场地')!.trigger('click')
    await flushPromises()
    await active.panel.get('dialog').get('.btn-danger--solid').trigger('click')
    await flushPromises()
    expect(active.setRoomActive).toHaveBeenCalledWith('13', false)
    expect(active.panel.get('.notice--ok').text()).toContain('场地已停用')
    expect(active.panel.get('.notice--ok').text()).toContain('「操房 A」已停用')
    expect(active.panel.get('dl.kv').text()).toContain('停用')
    // 启停成功后实现把焦点放回状态按钮（请求在途时按钮禁用，浏览器会把焦点交回 body，解除禁用不自动恢复）：
    // 停用与恢复是同一个按钮元素（只换文案与类名），焦点回到它上面，文案已换成另一个方向的动作。
    const toggle = active.panel.findAll('.room-panel__actions button').find(button => button.text() === '恢复场地')!
    expect(toggle.classes()).toContain('btn-primary')
    expect(toggle.classes()).not.toContain('btn-danger--solid')
    expect(toggle.element).toBe(stop.element)
    expect(document.activeElement).toBe(stop.element)

    const inactive = await mountDetail({ roomId: ROOM2.id, setRoomActive: vi.fn().mockResolvedValue({ ...ROOM2, isActive: true }) })
    // 停用场地的详情里「恢复场地」是主按钮。
    const recover = inactive.panel.findAll('.room-panel__actions button').find(button => button.text() === '恢复场地')!
    expect(recover.classes()).toContain('btn-primary')
    await confirmActive(inactive.panel, '恢复场地', '.btn-secondary')
    expect(inactive.setRoomActive).toHaveBeenCalledWith('7', true)
    expect(inactive.panel.get('.notice--ok').text()).toContain('场地已恢复')
    expect(inactive.panel.get('.notice--ok').text()).toContain('「泳池」已恢复')
    expect(inactive.panel.get('dl.kv').text()).toContain('启用')

    // 启用场地的查看态里没有主按钮（没有「恢复场地」，「停用场地」是红字次按钮，「修改资料」是次按钮）。
    const enabled = await mountDetail()
    expect(enabled.panel.findAll('.room-panel__actions .btn-primary')).toHaveLength(0)
  })

  it('停用 409：显示未结束课次的处理要求，保持查看态，不发第二次启停请求', async () => {
    const { panel, setRoomActive } = await mountDetail({
      setRoomActive: vi.fn().mockRejectedValue(failure(409, '该场地仍有未结束课次，不能停用')),
    })
    await confirmActive(panel, '停用场地', '.btn-danger--solid')
    const alert = panel.get('.notice--err')
    expect(alert.text()).toContain('不能停用这个场地')
    expect(alert.text()).toContain('该场地仍有未结束课次，不能停用。请先到排课管理取消或结束这些课次，再回来停用。')
    expect(panel.find('form').exists()).toBe(false)
    expect(panel.find('.notice--warn').exists()).toBe(false)
    expect(setRoomActive).toHaveBeenCalledTimes(1)
    expect(panel.get('dl.kv').text()).toContain('启用')
  })

  it('启停结果未知：自动按编号查详情，状态等于目标按成功处理', async () => {
    const { panel, setRoomActive, getRoom } = await mountDetail({
      setRoomActive: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify')),
      getRoom: vi.fn().mockResolvedValueOnce(ROOM1).mockResolvedValueOnce({ ...ROOM1, isActive: false }),
    })
    await confirmActive(panel, '停用场地', '.btn-danger--solid')
    // 自动核实：GET 走同一个编号；查到的 isActive 等于目标 false，按成功处理。
    expect(getRoom).toHaveBeenLastCalledWith('13', expect.any(AbortSignal))
    expect(getRoom).toHaveBeenCalledTimes(2)
    expect(panel.get('.notice--ok').text()).toContain('场地已停用')
    expect(setRoomActive).toHaveBeenCalledTimes(1)
  })

  it('启停结果未知且核实不一致：停在待核实，不自动重发；查询失败与 404 各有说明', async () => {
    const { panel, setRoomActive } = await mountDetail({
      setRoomActive: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getRoom: vi.fn().mockResolvedValue(ROOM1),
    })
    await confirmActive(panel, '停用场地', '.btn-danger--solid')
    const warn = panel.get('.notice--warn')
    expect(warn.text()).toContain('停用结果待核实')
    expect(warn.text()).toContain('仍是启用状态')
    expect(setRoomActive).toHaveBeenCalledTimes(1)
    // 操作按钮让位给待核实提示，不会误点出第二次启停。
    expect(panel.findAll('.room-panel__actions button').map(button => button.text())).toEqual(['收起'])
    // 核实不一致：重新提交是幂等的（同一目标状态再发一次），做主按钮；「重新确认」降为次按钮。
    expect(panel.get('.notice--warn .btn-primary').text()).toBe('重新提交')
    expect(panel.get('.notice--warn .btn-secondary').text()).toBe('重新确认')

    const failed = await mountDetail({
      setRoomActive: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getRoom: vi.fn().mockResolvedValueOnce(ROOM1).mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。')),
    })
    await confirmActive(failed.panel, '停用场地', '.btn-danger--solid')
    expect(failed.panel.get('.notice--warn').text()).toContain('暂时无法查询，请稍后再点「重新确认」')
    // 查询失败还没有结论：先重新确认一次再决定，主按钮「重新确认」。
    expect(failed.panel.get('.notice--warn .btn-primary').text()).toBe('重新确认')

    const gone = await mountDetail({
      setRoomActive: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getRoom: vi.fn().mockResolvedValueOnce(ROOM1).mockRejectedValue(failure(404, '场地不存在')),
    })
    await confirmActive(gone.panel, '停用场地', '.btn-danger--solid')
    expect(gone.panel.get('.notice--warn').text()).toContain('没有查到这个场地的档案，请返回列表核对')
    // 查不到时「重新提交」按钮仍在（DOM 顺序固定，不随结论重建）但不可用：对不存在的档案重新提交没有意义。
    // 不可用按钮用 aria-disabled 标注而不用 disabled：禁用的按钮不可聚焦，键盘焦点会掉回 body。
    const goneResubmit = gone.panel.findAll('button').find(button => button.text() === '重新提交')
    expect(goneResubmit).toBeDefined()
    expect(goneResubmit!.attributes('aria-disabled')).toBe('true')
    expect(goneResubmit!.attributes('disabled')).toBeUndefined()
    expect(goneResubmit!.attributes('title')).toContain('重新提交没有意义')
    // 主按钮让给「返回列表核对」。
    expect(gone.panel.get('.notice--warn .btn-primary').text()).toBe('返回列表核对')
  })

  it('查询中的「重新确认」用 aria-disabled 与 aria-busy 标注且不带 disabled：点击仍被守卫挡住不重复发', async () => {
    // 核实查询扣住不返回，停在「正在查询…」；样式与外观由共享的 .btn[aria-disabled="true"] 规则给出。
    const getRoom = vi.fn()
      .mockResolvedValueOnce(ROOM1)
      .mockReturnValue(new Promise<RoomView>(() => {}))
    const { panel, setRoomActive } = await mountDetail({
      setRoomActive: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify')),
      getRoom,
    })
    await confirmActive(panel, '停用场地', '.btn-danger--solid')
    const checking = panel.findAll('button').find(button => button.text() === '正在查询…')!
    expect(checking.attributes('aria-disabled')).toBe('true')
    expect(checking.attributes('aria-busy')).toBe('true')
    expect(checking.attributes('disabled')).toBeUndefined()
    // 查询在途时再点不发第二次核实请求（入口守卫挡住）。
    await checking.trigger('click')
    await flushPromises()
    expect(getRoom).toHaveBeenCalledTimes(2)
    expect(setRoomActive).toHaveBeenCalledTimes(1)
  })

  it('修改结果未知：查到的资料等于提交的输入按成功处理，否则停在待核实', async () => {
    const updated: RoomView = { ...ROOM1, name: '操房 A1', updatedAt: '2026-12-08T12:00:00Z' }
    const matched = await mountDetail({
      updateRoom: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getRoom: vi.fn().mockResolvedValueOnce(ROOM1).mockResolvedValueOnce(updated),
    })
    await enterEdit(matched.panel)
    await fill(matched.panel, '操房 A1', '3 层东侧')
    await save(matched.panel)
    expect(matched.updateRoom).toHaveBeenCalledWith('13', { name: '操房 A1', location: '3 层东侧' })
    expect(matched.panel.get('.notice--ok').text()).toContain('场地资料已保存')

    const mismatch = await mountDetail({
      updateRoom: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getRoom: vi.fn().mockResolvedValue(ROOM1),
    })
    await enterEdit(mismatch.panel)
    await fill(mismatch.panel, '操房 A1', '3 层东侧')
    await save(mismatch.panel)
    const warn = mismatch.panel.get('.notice--warn')
    expect(warn.text()).toContain('修改资料结果待核实')
    expect(warn.text()).toContain('资料还是修改前的内容')
    expect(mismatch.updateRoom).toHaveBeenCalledTimes(1)
    // 停在待核实而不是回编辑表单。
    expect(mismatch.panel.find('form').exists()).toBe(false)
  })

  it('换目标场地时把旧编号的详情缓存失效：切回时重新请求而不是沿用旧状态', async () => {
    // 首次请求 ROOM1（启用）；换到 ROOM2 后切回 ROOM1，缓存已失效，重新请求。
    const getRoom = vi.fn()
      .mockResolvedValueOnce(ROOM1)
      .mockResolvedValueOnce(ROOM2)
      .mockResolvedValueOnce({ ...ROOM1, isActive: false })
    const { panel, getRoom: called } = await mountDetail({ roomId: ROOM1.id, getRoom })
    expect(panel.findAll('dl.kv dd').map(dd => dd.text())[3]).toBe('启用')

    await panel.setProps({ roomId: ROOM2.id })
    await flushPromises()
    expect(panel.findAll('dl.kv dd').map(dd => dd.text())[1]).toBe('泳池')

    await panel.setProps({ roomId: ROOM1.id })
    await flushPromises()
    // 缓存被换走时失效：第三次请求真实发出，显示的是服务端最新状态（已停用）而不是缓存里的启用。
    expect(called).toHaveBeenCalledTimes(3)
    expect(panel.findAll('dl.kv dd').map(dd => dd.text())[3]).toBe('停用')
  })

  // ===== 在途请求换目标的目标核对：迟到的结果不写进新目标的缓存与界面 =====
  // 扣住一个请求的落定时机，模拟「写请求在途时点列表切到另一间场地」。

  function deferred<T>() {
    let resolve!: (value: T) => void
    let reject!: (reason: unknown) => void
    const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej })
    return { promise, resolve, reject }
  }

  it('核实在途时换目标：迟到的核实结论不写新目标的缓存，面板仍显示新目标且不挂提示', async () => {
    const verify = deferred<RoomView>()
    let loads13 = 0
    const getRoom = vi.fn((id: string) => {
      if (id === ROOM1.id) {
        loads13 += 1
        return loads13 === 1 ? Promise.resolve(ROOM1) : verify.promise
      }
      return Promise.resolve(ROOM2)
    })
    const { panel, queryClient, setRoomActive } = await mountDetail({
      getRoom,
      setRoomActive: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify')),
    })
    await confirmActive(panel, '停用场地', '.btn-danger--solid')
    expect(panel.find('.notice--warn').exists()).toBe(true)
    // 核实查询在途时换到 7 号。
    await panel.setProps({ roomId: ROOM2.id })
    await flushPromises()
    expect(panel.findAll('dl.kv dd').map(dd => dd.text())[1]).toBe('泳池')
    // 13 号停用后的档案迟到：不写进 7 号的详情缓存，面板仍显示 7 号的资料，不挂任何提示。
    verify.resolve({ ...ROOM1, isActive: false })
    await flushPromises()
    expect(queryClient.getQueryData(['room', '4', '7'])).toEqual(ROOM2)
    expect(panel.findAll('dl.kv dd').map(dd => dd.text()))
      .toEqual(['7', '泳池', '—', '停用', formatDateTime(CREATED), formatDateTime(CREATED)])
    expect(panel.find('.notice--ok').exists()).toBe(false)
    expect(panel.find('.notice--err').exists()).toBe(false)
    expect(panel.find('.notice--warn').exists()).toBe(false)
    expect(setRoomActive).toHaveBeenCalledTimes(1)
    expect(setRoomActive).toHaveBeenCalledWith('13', false)
  })

  it('修改请求在途时换目标：迟到的结果未知不在新目标上挂待核实，也没有向新目标重发的入口', async () => {
    const write = deferred<RoomView>()
    const updateRoom = vi.fn().mockReturnValueOnce(write.promise).mockResolvedValue({ ...ROOM2 })
    const { panel, updateRoom: called } = await mountDetail({ updateRoom })
    await enterEdit(panel)
    await fill(panel, '操房 A1', '3 层东侧')
    await save(panel)
    expect(called).toHaveBeenCalledWith('13', { name: '操房 A1', location: '3 层东侧' })
    // 保存请求在途时换到 7 号。
    await panel.setProps({ roomId: ROOM2.id })
    await flushPromises()
    expect(panel.findAll('dl.kv dd').map(dd => dd.text())[1]).toBe('泳池')
    // 13 号保存的结果未知迟到：新目标上不出现待核实提示，也就没有「重新提交」入口向 7 号重发。
    write.reject(failure(503, '服务暂时不可用', 'verify'))
    await flushPromises()
    expect(panel.find('.notice--warn').exists()).toBe(false)
    expect(panel.findAll('button').find(button => button.text() === '重新提交')).toBeUndefined()
    expect(panel.findAll('dl.kv dd').map(dd => dd.text())[1]).toBe('泳池')
    expect(updateRoom).toHaveBeenCalledTimes(1)
    // 在途标志随旧请求落定复位：新目标的操作按钮没有被旧请求长期锁住。
    expect(panel.findAll('button').find(button => button.text() === '修改资料')!.attributes('disabled')).toBeUndefined()
  })

  it('启停在途时换目标：迟到的成功不把提示挂到新目标上，也不动新目标的界面与缓存', async () => {
    const write = deferred<RoomView>()
    const setRoomActive = vi.fn().mockReturnValueOnce(write.promise)
    const { panel, queryClient } = await mountDetail({ setRoomActive })
    await confirmActive(panel, '停用场地', '.btn-danger--solid')
    // 停用请求在途时换到 7 号。
    await panel.setProps({ roomId: ROOM2.id })
    await flushPromises()
    // 13 号停用成功的档案迟到：不提示、不动 7 号的界面与详情缓存，也不发 refresh-list。
    write.resolve({ ...ROOM1, isActive: false })
    await flushPromises()
    expect(panel.find('.notice--ok').exists()).toBe(false)
    expect(panel.findAll('dl.kv dd').map(dd => dd.text()))
      .toEqual(['7', '泳池', '—', '停用', formatDateTime(CREATED), formatDateTime(CREATED)])
    expect(queryClient.getQueryData(['room', '4', '7'])).toEqual(ROOM2)
    expect(panel.emitted('refresh-list')).toBeUndefined()
    expect(setRoomActive).toHaveBeenCalledTimes(1)
    expect(setRoomActive).toHaveBeenCalledWith('13', false)
  })
})
