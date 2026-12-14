import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin, onlineManager } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import CoachDetailPanel from '../../src/features/courses/coaches/components/CoachDetailPanel.vue'
import { appContextKey } from '../../src/app/context'
import { coachApiKey, type CoachApi, type CoachView } from '../../src/features/courses/coaches/api'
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

const CREATED = '2026-11-30T12:00:00Z'
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const LIN1: CoachView = { id: '13', name: '林一', phone: '13800000000', isActive: true, createdAt: CREATED, updatedAt: CREATED }
const LIN2: CoachView = { id: '7', name: '林二', phone: null, isActive: false, createdAt: CREATED, updatedAt: CREATED }

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', fields?: string[]) {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId: null, fields }, status)
}

interface MountOptions {
  coachId?: string
  getCoach?: ReturnType<typeof vi.fn>
  updateCoach?: ReturnType<typeof vi.fn>
  setCoachActive?: ReturnType<typeof vi.fn>
}

interface Harness {
  panel: VueWrapper
  queryClient: QueryClient
  getCoach: ReturnType<typeof vi.fn>
  updateCoach: ReturnType<typeof vi.fn>
  setCoachActive: ReturnType<typeof vi.fn>
}

async function mountDetail(options: MountOptions = {}): Promise<Harness> {
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: { template: '<div />' } }] })
  router.push('/')
  await router.isReady()
  const getCoach = options.getCoach ?? vi.fn().mockImplementation((id: string) => Promise.resolve(id === LIN2.id ? LIN2 : LIN1))
  const updateCoach = options.updateCoach ?? vi.fn().mockResolvedValue({ ...LIN1 })
  const setCoachActive = options.setCoachActive ?? vi.fn().mockResolvedValue({ ...LIN1 })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const panel = mount(CoachDetailPanel, {
    props: { coachId: options.coachId ?? LIN1.id },
    // 面板把焦点移到输入与标题：不附到 document，focus() 不会改 document.activeElement。
    attachTo: document.body,
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [coachApiKey as symbol]: { listCoaches: vi.fn(), getCoach, createCoach: vi.fn(), updateCoach, setCoachActive } as unknown as CoachApi,
        // 详情页从应用上下文取当前账号放进查询键；上下文用 reactive 对齐真实 store 的 ref 解包。
        [appContextKey as symbol]: { auth: reactive({ actor: ADMIN }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { panel, queryClient, getCoach, updateCoach, setCoachActive }
}

async function enterEdit(panel: VueWrapper): Promise<void> {
  await panel.findAll('button').find(button => button.text() === '修改资料')!.trigger('click')
  await flushPromises()
}

async function fill(panel: VueWrapper, name: string, phone: string): Promise<void> {
  await panel.findAll('input')[0]!.setValue(name)
  await panel.findAll('input')[1]!.setValue(phone)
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

/** 动作行里按文字找按钮：断言在途禁用状态时用它定位。 */
function actionButton(panel: VueWrapper, label: string) {
  const button = panel.findAll('.coach-panel__actions button').find(item => item.text() === label)
  expect(button).toBeDefined()
  return button!
}

describe('教练详情面板（模拟响应）', () => {
  // 多条用例连续 mount 到 document.body 且不卸载：上一条留在面板元素上的焦点会残留给下一条，
  // 而真实页面里同一时刻只有一个面板（新建与详情互斥）。每条结束后把焦点归位到页面主体。
  afterEach(() => {
    // jsdom 里 body 无 tabindex、不是可聚焦区，body.focus() 不会移动焦点；blur 才会把焦点还给页面主体。
    ;(document.activeElement as HTMLElement | null)?.blur()
  })

  it('按编号请求详情并渲染六个字段；换编号后重新请求；联系方式为空显示占位符', async () => {
    const { panel, getCoach } = await mountDetail()
    expect(getCoach).toHaveBeenCalledWith('13', expect.any(AbortSignal))
    expect(panel.findAll('dl.kv dt').map(dt => dt.text()))
      .toEqual(['教练编号', '姓名', '联系方式', '状态', '建档时间', '更新时间'])
    expect(panel.findAll('dl.kv dd').map(dd => dd.text()))
      .toEqual(['13', '林一', '13800000000', '启用', formatDateTime(CREATED), formatDateTime(CREATED)])
    // 详情显示完整号码，脱敏只是列表口径。
    expect(panel.text()).not.toContain('****')

    // 空联系方式显示占位符。
    const empty = await mountDetail({ coachId: LIN2.id })
    expect(empty.panel.findAll('dl.kv dd').map(dd => dd.text()))
      .toEqual(['7', '林二', '—', '停用', formatDateTime(CREATED), formatDateTime(CREATED)])

    // 换目标教练：查询键是 computed（直接写 props 取的是 setup 时的快照），重新请求另一位并渲染。
    const getCoach2 = vi.fn().mockResolvedValueOnce(LIN1).mockResolvedValueOnce(LIN2)
    const swapped = await mountDetail({ getCoach: getCoach2 })
    await swapped.panel.setProps({ coachId: LIN2.id })
    await flushPromises()
    expect(getCoach2).toHaveBeenNthCalledWith(1, '13', expect.any(AbortSignal))
    expect(getCoach2).toHaveBeenNthCalledWith(2, '7', expect.any(AbortSignal))
    expect(swapped.panel.findAll('dl.kv dd').map(dd => dd.text())[1]).toBe('林二')
  })

  it('加载失败显示错误与重试；404 显示没有找到，点返回列表发出 close', async () => {
    const getCoach = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(LIN1)
    const { panel } = await mountDetail({ getCoach })
    const alert = panel.get('[role="alert"]')
    expect(alert.text()).toContain('教练资料加载失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(getCoach).toHaveBeenCalledTimes(2)
    expect(panel.get('dl.kv').text()).toContain('林一')

    const missing = await mountDetail({ getCoach: vi.fn().mockRejectedValue(failure(404, '教练不存在')) })
    expect(missing.panel.text()).toContain('没有找到这位教练')
    await missing.panel.findAll('button').find(button => button.text() === '返回列表')!.trigger('click')
    await flushPromises()
    expect(missing.panel.emitted('close')).toHaveLength(1)
  })

  it('进入编辑态焦点在姓名输入并预填原值；没有改动点取消直接回查看态；有改动先弹确认，放弃后显示服务端的值', async () => {
    const { panel } = await mountDetail()
    await enterEdit(panel)
    const nameInput = panel.findAll('input')[0]!
    expect(document.activeElement).toBe(nameInput.element)
    expect((panel.findAll('input')[0]!.element as HTMLInputElement).value).toBe('林一')
    expect((panel.findAll('input')[1]!.element as HTMLInputElement).value).toBe('13800000000')

    // 没有改动：直接回查看态，不弹对话框。
    await panel.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    expect(panel.find('dialog').exists()).toBe(false)
    expect(panel.get('dl.kv').text()).toContain('林一')

    // 有改动：先弹确认；点对话框的「取消」（主按钮）留在编辑态。
    await enterEdit(panel)
    await fill(panel, '林一一', '13800000000')
    await panel.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    const dialog = panel.get('dialog')
    expect(dialog.text()).toContain('放弃已修改的内容？')
    await dialog.get('.btn-primary').trigger('click')
    await flushPromises()
    expect(panel.find('form').exists()).toBe(true)

    await panel.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    await panel.get('dialog').get('.btn-danger').trigger('click')
    await flushPromises()
    // 放弃修改后回查看态，显示服务端的值。
    expect(panel.find('form').exists()).toBe(false)
    expect(panel.get('dl.kv').text()).toContain('林一')
    expect(panel.get('dl.kv').text()).not.toContain('林一一')
  })

  it('保存成功：写入详情缓存、让列表缓存失效、回查看态并提示已保存', async () => {
    const updated: CoachView = { ...LIN1, name: '林一一', updatedAt: '2026-12-07T12:00:00Z' }
    const { panel, queryClient, updateCoach } = await mountDetail({ updateCoach: vi.fn().mockResolvedValue(updated) })
    const setSpy = vi.spyOn(queryClient, 'setQueryData')
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await enterEdit(panel)
    await fill(panel, ' 林一一 ', '13800000000')
    await save(panel)
    expect(updateCoach).toHaveBeenCalledWith('13', { name: '林一一', phone: '13800000000' })
    expect(setSpy).toHaveBeenCalledWith(['coach', '4', '13'], updated)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['coaches', '4'] })
    expect(panel.get('.notice--ok').text()).toContain('教练资料已保存')
    expect(panel.get('dl.kv').text()).toContain('林一一')
    expect(panel.find('form').exists()).toBe(false)
  })

  it('保存被拒与启停结果未知后的焦点去向：行内错误到出错的输入，顶部提示到提示条，待核实到「重新确认」', async () => {
    // 保存被拒（422）：保存按钮在请求期间被禁用、焦点已掉到页面；失败后焦点移到出错的输入或表单顶部提示条。
    const edit = await mountDetail({
      updateCoach: vi.fn()
        .mockRejectedValueOnce(failure(422, '教练姓名须为 1 至 100 字', 'continue', ['name']))
        .mockRejectedValueOnce(failure(422, '请求字段格式不正确', 'continue', ['requestId'])),
    })
    await enterEdit(edit.panel)
    await fill(edit.panel, '林一一', '13800000000')
    await save(edit.panel)
    expect(document.activeElement).toBe(edit.panel.findAll('input')[0]!.element)
    await save(edit.panel)
    expect(document.activeElement).toBe(edit.panel.get('.coach-form__notice').element)

    // 启停结果未知且核实不一致（停在待核实）：焦点在「重新确认」按钮上。
    // 上一场景的面板先卸载：真实页面里新建与详情互斥，不会两个面板并存、焦点停在旧面板上。
    edit.panel.unmount()
    const pending = await mountDetail({
      setCoachActive: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getCoach: vi.fn().mockResolvedValue(LIN1),
    })
    await confirmActive(pending.panel, '停用教练', '.btn-danger')
    expect(pending.panel.get('.notice--warn').text()).toContain('停用结果待核实')
    const verify = pending.panel.findAll('button').find(button => button.text() === '重新确认')!
    expect(document.activeElement).toBe(verify.element)
  })

  it('停用与恢复都经确认对话框；取消不发请求；确认后请求体是目标状态，提示分别到位', async () => {
    const active = await mountDetail({ setCoachActive: vi.fn().mockResolvedValue({ ...LIN1, isActive: false }) })
    // 启用教练的详情里「停用教练」是红字次按钮，不带实色红（实色红只出现在确认对话框里）。
    const stop = active.panel.findAll('.coach-panel__actions button').find(button => button.text() === '停用教练')!
    expect(stop.classes()).toContain('btn-danger')
    expect(stop.classes()).not.toContain('btn-danger--solid')
    await stop.trigger('click')
    await flushPromises()
    const dialog = active.panel.get('dialog')
    expect(dialog.text()).toContain('停用教练？')
    expect(dialog.text()).toContain('将停用林一（教练编号 13）')
    expect(dialog.get('.btn-danger--solid').text()).toBe('确认停用')
    // 对话框的「取消」是主按钮：不发请求。
    await dialog.get('.btn-primary').trigger('click')
    await flushPromises()
    expect(active.setCoachActive).not.toHaveBeenCalled()

    await active.panel.findAll('button').find(button => button.text() === '停用教练')!.trigger('click')
    await flushPromises()
    await active.panel.get('dialog').get('.btn-danger').trigger('click')
    await flushPromises()
    expect(active.setCoachActive).toHaveBeenCalledWith('13', false)
    expect(active.panel.get('.notice--ok').text()).toContain('教练已停用')
    expect(active.panel.get('.notice--ok').text()).toContain('林一已停用')
    expect(active.panel.get('dl.kv').text()).toContain('停用')

    const inactive = await mountDetail({ coachId: LIN2.id, setCoachActive: vi.fn().mockResolvedValue({ ...LIN2, isActive: true }) })
    // 停用教练的详情里「恢复教练」是主按钮。
    const recover = inactive.panel.findAll('.coach-panel__actions button').find(button => button.text() === '恢复教练')!
    expect(recover.classes()).toContain('btn-primary')
    await confirmActive(inactive.panel, '恢复教练', '.btn-secondary')
    expect(inactive.setCoachActive).toHaveBeenCalledWith('7', true)
    expect(inactive.panel.get('.notice--ok').text()).toContain('教练已恢复')
    expect(inactive.panel.get('.notice--ok').text()).toContain('林二已恢复')
    expect(inactive.panel.get('dl.kv').text()).toContain('启用')
  })

  it('停用 409：显示未结束课次的处理要求，保持查看态，不发第二次启停请求', async () => {
    const { panel, setCoachActive } = await mountDetail({
      setCoachActive: vi.fn().mockRejectedValue(failure(409, '该教练仍有未结束课次，不能停用')),
    })
    await confirmActive(panel, '停用教练', '.btn-danger')
    const alert = panel.get('.notice--err')
    expect(alert.text()).toContain('不能停用这位教练')
    expect(alert.text()).toContain('该教练仍有未结束课次，不能停用。请先到排课管理取消或结束这些课次，再回来停用。')
    expect(panel.find('form').exists()).toBe(false)
    expect(panel.find('.notice--warn').exists()).toBe(false)
    expect(setCoachActive).toHaveBeenCalledTimes(1)
    expect(panel.get('dl.kv').text()).toContain('启用')
    // 按钮在请求期间被禁用、确认框关闭时焦点已掉到页面；提示出现后焦点回到「停用教练」。
    expect(document.activeElement).toBe(actionButton(panel, '停用教练').element)
  })

  it('启停结果未知：自动按编号查详情，状态等于目标按成功处理', async () => {
    const { panel, setCoachActive, getCoach } = await mountDetail({
      setCoachActive: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify')),
      getCoach: vi.fn().mockResolvedValueOnce(LIN1).mockResolvedValueOnce({ ...LIN1, isActive: false }),
    })
    await confirmActive(panel, '停用教练', '.btn-danger')
    // 自动核实：GET 走同一个编号；查到的 isActive 等于目标 false，按成功处理。
    expect(getCoach).toHaveBeenLastCalledWith('13', expect.any(AbortSignal))
    expect(getCoach).toHaveBeenCalledTimes(2)
    expect(panel.get('.notice--ok').text()).toContain('教练已停用')
    expect(setCoachActive).toHaveBeenCalledTimes(1)
  })

  it('启停结果未知且核实不一致：停在待核实，不自动重发；查询失败与 404 各有说明', async () => {
    const { panel, setCoachActive } = await mountDetail({
      setCoachActive: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getCoach: vi.fn().mockResolvedValue(LIN1),
    })
    await confirmActive(panel, '停用教练', '.btn-danger')
    const warn = panel.get('.notice--warn')
    expect(warn.text()).toContain('停用结果待核实')
    expect(warn.text()).toContain('仍是启用状态')
    expect(setCoachActive).toHaveBeenCalledTimes(1)
    // 操作按钮让位给待核实提示，不会误点出第二次启停。
    expect(panel.findAll('.coach-panel__actions button').map(button => button.text())).toEqual(['收起'])

    const failed = await mountDetail({
      setCoachActive: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getCoach: vi.fn().mockResolvedValueOnce(LIN1).mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。')),
    })
    await confirmActive(failed.panel, '停用教练', '.btn-danger')
    expect(failed.panel.get('.notice--warn').text()).toContain('暂时无法查询，请稍后再点「重新确认」')

    const gone = await mountDetail({
      setCoachActive: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getCoach: vi.fn().mockResolvedValueOnce(LIN1).mockRejectedValue(failure(404, '教练不存在')),
    })
    await confirmActive(gone.panel, '停用教练', '.btn-danger')
    expect(gone.panel.get('.notice--warn').text()).toContain('没有查到这位教练的档案，请返回列表核对')
    // 查不到的结论：主按钮是「返回列表核对」，点它收起面板回列表（不弹确认）；「重新提交」用 aria-disabled 标注不可用
    //（不用原生 disabled，键盘焦点不会因禁用掉回页面）并在悬浮说明里写明原因（保留而非移除）。
    const goneActions = gone.panel.get('.notice__actions')
    expect(goneActions.get('.btn-primary').text()).toBe('返回列表核对')
    const goneResubmit = goneActions.findAll('button').find(button => button.text() === '重新提交')!
    expect(goneResubmit.attributes('disabled')).toBeUndefined()
    expect(goneResubmit.attributes('aria-disabled')).toBe('true')
    expect(goneResubmit.attributes('title')).toBe('这次写入没有落地，没有可重新提交的内容')
    await goneActions.get('.btn-primary').trigger('click')
    await flushPromises()
    expect(gone.panel.emitted('close')).toBeTruthy()
    expect(gone.panel.find('dialog').exists()).toBe(false)
  })

  it('待核实按钮的主次跟着结论走：没有结论主按钮是重新确认，不一致换重新提交', async () => {
    // 查询一直挂起停在「没有结论」（正在查询…）：主按钮是「重新确认」。
    const checking = await mountDetail({
      setCoachActive: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getCoach: vi.fn().mockResolvedValueOnce(LIN1).mockReturnValueOnce(new Promise<CoachView>(() => {})),
    })
    await confirmActive(checking.panel, '停用教练', '.btn-danger')
    const checkingActions = checking.panel.get('.notice__actions')
    expect(checkingActions.get('.btn-primary').text()).toBe('正在查询…')
    expect(checkingActions.findAll('button').find(button => button.text() === '重新提交')!.classes()).toContain('btn-secondary')
    // 查询在途的「重新确认」保持可聚焦（不禁用），用 aria-busy / aria-disabled 传达在途状态。
    const checkingVerify = checkingActions.findAll('button').find(button => button.text() === '正在查询…')!
    expect(checkingVerify.attributes('disabled')).toBeUndefined()
    expect(checkingVerify.attributes('aria-busy')).toBe('true')
    expect(checkingVerify.attributes('aria-disabled')).toBe('true')
    // 同一条用例里连续两个场景：把上一幕的焦点还给页面主体，不残留给下一幕。
    ;(document.activeElement as HTMLElement | null)?.blur()

    // 不一致的结论：主按钮换成「重新提交」，「重新确认」降为次按钮。
    const mismatch = await mountDetail({
      setCoachActive: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getCoach: vi.fn().mockResolvedValueOnce(LIN1).mockResolvedValueOnce(LIN1),
    })
    await confirmActive(mismatch.panel, '停用教练', '.btn-danger')
    const mismatchActions = mismatch.panel.get('.notice__actions')
    expect(mismatchActions.get('.btn-primary').text()).toBe('重新提交')
    expect(mismatchActions.findAll('button').find(button => button.text() === '重新确认')!.classes()).toContain('btn-secondary')
    // 结论落在按钮上时焦点仍在「重新确认」上（按钮没有因结论变化重建）。
    expect(document.activeElement).toBe(mismatchActions.findAll('button').find(button => button.text() === '重新确认')!.element)
  })

  it('启停结果未知后核实 404：只停在待核实说明，不渲染「教练资料刷新失败」', async () => {
    const { panel, queryClient } = await mountDetail({
      setCoachActive: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getCoach: vi.fn().mockResolvedValueOnce(LIN1).mockRejectedValueOnce(failure(404, '教练不存在')),
    })
    await confirmActive(panel, '停用教练', '.btn-danger')
    expect(panel.get('.notice--warn').text()).toContain('没有查到这位教练的档案')
    // 核实用独立的查询键：404 只记在核实自己的键上，详情键的查询状态不被记成错误，
    // 已有资料上方不会再多渲染一块「教练资料刷新失败」与「重试」。
    expect(panel.text()).not.toContain('教练资料刷新失败')
    expect(queryClient.getQueryState(['coach', '4', LIN1.id])?.status).not.toBe('error')
    expect(queryClient.getQueryState(['coach', '4', LIN1.id, 'verify'])?.status).toBe('error')
  })

  it('离线时按编号核实不挂起：落到暂时无法查询，详情接口只再调一次', async () => {
    const { panel, getCoach } = await mountDetail({
      setCoachActive: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getCoach: vi.fn().mockResolvedValueOnce(LIN1).mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。')),
    })
    // 初始加载在联网时完成；断网后停用遇到结果未知，一次性核实查询不写 networkMode: 'always'
    // 会挂起等联网，界面停在「正在查询…」。还原放 finally：后面的用例共用这个单例。
    onlineManager.setOnline(false)
    try {
      await confirmActive(panel, '停用教练', '.btn-danger')
      const warn = panel.get('.notice--warn')
      expect(warn.text()).toContain('停用结果待核实')
      expect(warn.text()).toContain('暂时无法查询')
      expect(getCoach).toHaveBeenCalledTimes(2)
    } finally {
      onlineManager.setOnline(true)
    }
  })

  it('修改结果未知：查到的资料等于提交的输入按成功处理，否则停在待核实', async () => {
    const updated: CoachView = { ...LIN1, name: '林一一', updatedAt: '2026-12-07T12:00:00Z' }
    const matched = await mountDetail({
      updateCoach: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getCoach: vi.fn().mockResolvedValueOnce(LIN1).mockResolvedValueOnce(updated),
    })
    await enterEdit(matched.panel)
    await fill(matched.panel, '林一一', '13800000000')
    await save(matched.panel)
    expect(matched.updateCoach).toHaveBeenCalledWith('13', { name: '林一一', phone: '13800000000' })
    expect(matched.panel.get('.notice--ok').text()).toContain('教练资料已保存')

    const mismatch = await mountDetail({
      updateCoach: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getCoach: vi.fn().mockResolvedValue(LIN1),
    })
    await enterEdit(mismatch.panel)
    await fill(mismatch.panel, '林一一', '13800000000')
    await save(mismatch.panel)
    const warn = mismatch.panel.get('.notice--warn')
    expect(warn.text()).toContain('修改资料结果待核实')
    expect(warn.text()).toContain('资料还是修改前的内容')
    expect(mismatch.updateCoach).toHaveBeenCalledTimes(1)
    // 停在待核实而不是回编辑表单。
    expect(mismatch.panel.find('form').exists()).toBe(false)
  })

  it('核实请求在途时切换目标：迟到的结果不写新目标的缓存，也不在新面板上显示提示', async () => {
    // 保存返回 503 进入待核实，自动核实请求被挂起；期间切换到另一位教练。
    let resolveVerify: ((view: CoachView) => void) | null = null
    const pendingVerify = new Promise<CoachView>(resolve => { resolveVerify = resolve })
    const { panel, queryClient, getCoach } = await mountDetail({
      updateCoach: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getCoach: vi.fn().mockResolvedValueOnce(LIN1).mockImplementationOnce(() => pendingVerify).mockResolvedValue(LIN2),
    })
    await enterEdit(panel)
    await fill(panel, '林一一', '13800000000')
    await save(panel)
    expect(panel.get('.notice--warn').text()).toContain('正在查询教练档案…')

    // 核实在途时点另一位：待核实命令被清掉，核实请求还挂在 LIN1 的键上。
    await panel.setProps({ coachId: LIN2.id })
    await flushPromises()
    expect(panel.text()).not.toContain('正在查询教练档案…')

    // 迟到的核实结果属于上一位教练：不写进新目标的缓存，不显示提示，也不切回查看态。
    const setSpy = vi.spyOn(queryClient, 'setQueryData')
    resolveVerify!({ ...LIN1, name: '林一一', updatedAt: '2026-12-07T12:00:00Z' })
    await flushPromises()
    expect(setSpy).not.toHaveBeenCalled()
    expect(panel.find('.notice--ok').exists()).toBe(false)
    expect(panel.find('.notice--warn').exists()).toBe(false)
    expect(getCoach).toHaveBeenLastCalledWith('7', expect.any(AbortSignal))
  })

  it('启停请求在途时切换目标：新面板的动作按钮不被禁用；旧请求返回后不误清新面板的在途标志', async () => {
    // 对 LIN1 的停用请求挂起；期间换到 LIN2 并对它发起恢复（同样挂起），两个请求同时在途。
    let resolveStop: ((view: CoachView) => void) | null = null
    let resolveRecover: ((view: CoachView) => void) | null = null
    const pendingStop = new Promise<CoachView>(resolve => { resolveStop = resolve })
    const pendingRecover = new Promise<CoachView>(resolve => { resolveRecover = resolve })
    const setCoachActive = vi.fn()
      .mockImplementationOnce(() => pendingStop)
      .mockImplementationOnce(() => pendingRecover)
    const { panel } = await mountDetail({ setCoachActive })
    await confirmActive(panel, '停用教练', '.btn-danger')
    // 停用在途：动作按钮禁用。
    expect(actionButton(panel, '修改资料').attributes('disabled')).toBeDefined()

    // 换目标重置在途标志：新面板的「恢复教练」可以点（没有被旧请求的 setting 卡成禁用）。
    await panel.setProps({ coachId: LIN2.id })
    await flushPromises()
    expect(actionButton(panel, '恢复教练').attributes('disabled')).toBeUndefined()
    await confirmActive(panel, '恢复教练', '.btn-secondary')
    // 恢复也在途：按钮再次禁用。
    expect(actionButton(panel, '修改资料').attributes('disabled')).toBeDefined()

    // 旧教练的停用请求现在返回：结果丢弃，也不误清 LIN2 面板正在途的标志。
    resolveStop!({ ...LIN1, isActive: false })
    await flushPromises()
    expect(panel.text()).not.toContain('教练已停用')
    expect(actionButton(panel, '修改资料').attributes('disabled')).toBeDefined()

    // LIN2 的恢复请求返回：按成功处理，按钮恢复可用。
    resolveRecover!({ ...LIN2, isActive: true })
    await flushPromises()
    expect(panel.get('.notice--ok').text()).toContain('教练已恢复')
    expect(actionButton(panel, '修改资料').attributes('disabled')).toBeUndefined()
  })

  it('核实在途时同一位教练重新提交：新命令的自动核实不被丢在「正在查询」', async () => {
    // 第一次停用进入待核实，自动核实请求挂起；期间点「重新提交」发出第二次停用，同样回 503 换成新命令。
    let resolveVerify: ((view: CoachView) => void) | null = null
    const pendingVerify = new Promise<CoachView>(resolve => { resolveVerify = resolve })
    const { panel, setCoachActive, getCoach } = await mountDetail({
      setCoachActive: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify')),
      getCoach: vi.fn().mockResolvedValueOnce(LIN1).mockImplementationOnce(() => pendingVerify).mockResolvedValue({ ...LIN1, isActive: false }),
    })
    await confirmActive(panel, '停用教练', '.btn-danger')
    expect(panel.get('.notice--warn').text()).toContain('正在查询教练档案…')

    // 重新提交：旧核实的请求还挂在 LIN1 上，新命令的自动核实被在途标志挡住。
    await panel.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(setCoachActive).toHaveBeenCalledTimes(2)

    // 旧核实现在返回且与新命令不一致（结果丢弃）；随后补发的核实查到停用结果，按成功处理。
    resolveVerify!(LIN1)
    await flushPromises()
    expect(getCoach).toHaveBeenLastCalledWith('13', expect.any(AbortSignal))
    expect(panel.get('.notice--ok').text()).toContain('教练已停用')
  })

  it('保存请求在途时切换目标：迟到的成功只补上一位的详情缓存与列表失效，不在新面板显示提示', async () => {
    // 对 LIN1 的保存请求挂起；期间换到 LIN2 并对它发起恢复（同样挂起），两个请求同时在途。
    let resolveSave: ((view: CoachView) => void) | null = null
    let resolveRecover: ((view: CoachView) => void) | null = null
    const pendingSave = new Promise<CoachView>(resolve => { resolveSave = resolve })
    const pendingRecover = new Promise<CoachView>(resolve => { resolveRecover = resolve })
    const { panel, queryClient } = await mountDetail({
      updateCoach: vi.fn().mockImplementationOnce(() => pendingSave),
      setCoachActive: vi.fn().mockImplementationOnce(() => pendingRecover),
      getCoach: vi.fn().mockResolvedValueOnce(LIN1).mockResolvedValue(LIN2),
    })
    await enterEdit(panel)
    await fill(panel, '林一一', '13800000000')
    await save(panel)
    await panel.setProps({ coachId: LIN2.id })
    await flushPromises()
    await confirmActive(panel, '恢复教练', '.btn-secondary')
    expect(actionButton(panel, '修改资料').attributes('disabled')).toBeDefined()

    // LIN1 的保存迟到返回成功：写入已经落在服务端，只补它的详情缓存并让列表失效重取。
    const invalidateSpy = vi.spyOn(queryClient, 'invalidateQueries')
    resolveSave!({ ...LIN1, name: '林一一', updatedAt: '2026-12-12T12:00:00Z' })
    await flushPromises()
    expect(panel.find('.notice--ok').exists()).toBe(false)
    expect(panel.find('.notice--warn').exists()).toBe(false)
    expect(queryClient.getQueryData(['coach', '4', '13'])).toMatchObject({ id: '13', name: '林一一' })
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['coaches', '4'] })
    // LIN2 面板正在途的恢复标志不被迟到的保存误清：按钮仍禁用，恢复返回后按成功处理。
    expect(actionButton(panel, '修改资料').attributes('disabled')).toBeDefined()
    resolveRecover!({ ...LIN2, isActive: true })
    await flushPromises()
    expect(panel.get('.notice--ok').text()).toContain('教练已恢复')
    expect(actionButton(panel, '修改资料').attributes('disabled')).toBeUndefined()
  })

  it('保存请求在途时切换目标：迟到的结果未知不进入新目标的待核实', async () => {
    let rejectSave: ((error: ApiError) => void) | null = null
    const pendingSave = new Promise<CoachView>((resolve, reject) => { rejectSave = reject })
    const { panel } = await mountDetail({
      updateCoach: vi.fn().mockImplementationOnce(() => pendingSave),
      getCoach: vi.fn().mockResolvedValueOnce(LIN1).mockResolvedValue(LIN2),
    })
    await enterEdit(panel)
    await fill(panel, '林一一', '13800000000')
    await save(panel)
    await panel.setProps({ coachId: LIN2.id })
    await flushPromises()

    // LIN1 的保存迟到返回 503（结果未知）：上一位的命令不挂到新目标的面板上。
    rejectSave!(failure(503, '服务暂时不可用', 'verify'))
    await flushPromises()
    expect(panel.find('.notice--warn').exists()).toBe(false)
    expect(panel.find('.notice--ok').exists()).toBe(false)
    expect(panel.findAll('.coach-panel__actions button').map(button => button.text())).toEqual(['恢复教练', '修改资料', '收起'])
  })

  it('停用请求在途时切换目标：迟到的明确拒绝不在新面板显示提示', async () => {
    let rejectStop: ((error: ApiError) => void) | null = null
    let resolveRecover: ((view: CoachView) => void) | null = null
    const pendingStop = new Promise<CoachView>((resolve, reject) => { rejectStop = reject })
    const pendingRecover = new Promise<CoachView>(resolve => { resolveRecover = resolve })
    const { panel } = await mountDetail({
      setCoachActive: vi.fn()
        .mockImplementationOnce(() => pendingStop)
        .mockImplementationOnce(() => pendingRecover),
      getCoach: vi.fn().mockResolvedValueOnce(LIN1).mockResolvedValue(LIN2),
    })
    await confirmActive(panel, '停用教练', '.btn-danger')
    await panel.setProps({ coachId: LIN2.id })
    await flushPromises()
    await confirmActive(panel, '恢复教练', '.btn-secondary')
    expect(actionButton(panel, '修改资料').attributes('disabled')).toBeDefined()

    // LIN1 的停用迟到返回 409（仍有未结束课次）：拒绝说明不写进新目标的面板，在途标志也不被误清。
    rejectStop!(failure(409, '该教练仍有未结束课次，不能停用'))
    await flushPromises()
    expect(panel.text()).not.toContain('不能停用这位教练')
    expect(panel.find('.notice--warn').exists()).toBe(false)
    expect(actionButton(panel, '修改资料').attributes('disabled')).toBeDefined()
    resolveRecover!({ ...LIN2, isActive: true })
    await flushPromises()
    expect(panel.get('.notice--ok').text()).toContain('教练已恢复')
  })
})
