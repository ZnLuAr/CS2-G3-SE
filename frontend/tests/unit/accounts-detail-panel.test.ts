import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import axios from 'axios'
import { nextTick, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import AccountDetailPanel from '../../src/features/accounts/components/AccountDetailPanel.vue'
import { appContextKey } from '../../src/app/context'
import { accountApiKey, type AccountApi, type AccountView } from '../../src/features/accounts/api'
import { memberApiKey, type MemberApi, type MemberView } from '../../src/features/members/api'
import { ApiError } from '../../src/shared/api/errors'

const ALICE: AccountView = { id: '12', username: 'alice', role: 'member', isActive: true, memberId: '34', coachId: null }
const ALICE_OFF: AccountView = { ...ALICE, isActive: false }
const MEMBER: MemberView = { id: '34', name: '林晓棠', phone: null, status: 'active', archivedAt: null, createdAt: '2026-10-19T02:00:00Z', updatedAt: '2026-10-19T02:00:00Z' }
const SELF_ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }

function failure(status: number | null, message: string, extra: Partial<{ action: 'verify'; recordId: string | null }> = {}) {
  return new ApiError({
    message, action: extra.action ?? 'continue', errorType: 'Error', requestId: null, recordId: extra.recordId ?? null,
  }, status)
}

interface Harness {
  wrapper: VueWrapper
  api: { getAccount: ReturnType<typeof vi.fn>; setAccountActive: ReturnType<typeof vi.fn> }
  getMember: ReturnType<typeof vi.fn>
  queryClient: QueryClient
  clearSession: ReturnType<typeof vi.fn>
}

async function mountPanel(options: {
  account?: AccountView
  getAccount?: ReturnType<typeof vi.fn>
  setAccountActive?: ReturnType<typeof vi.fn>
  relinkAccountProfile?: ReturnType<typeof vi.fn>
  getMember?: ReturnType<typeof vi.fn>
  actor?: object
} = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/accounts', component: { template: '<div>列表</div>' } },
      { path: '/login', name: 'login', component: { template: '<div>登录页</div>' } },
    ],
  })
  router.push('/admin/accounts')
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const clearSession = vi.fn()
  const api = {
    getAccount: options.getAccount ?? vi.fn().mockResolvedValue(options.account ?? ALICE),
    setAccountActive: options.setAccountActive ?? vi.fn(),
    listAccounts: vi.fn(), createAccount: vi.fn(), linkAccountProfile: vi.fn(),
    relinkAccountProfile: options.relinkAccountProfile ?? vi.fn(),
  }
  const getMember = options.getMember ?? vi.fn().mockResolvedValue(MEMBER)
  const wrapper = mount(AccountDetailPanel, {
    props: { accountId: options.account?.id ?? ALICE.id },
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [accountApiKey as symbol]: api as unknown as AccountApi,
        [memberApiKey as symbol]: { getMember, listMembers: vi.fn() } as unknown as MemberApi,
        [appContextKey as symbol]: {
          // actor 是普通对象：真实的 auth store 是 Pinia setup store，通过实例访问时 ref 已解包。
          auth: { actor: options.actor ?? SELF_ADMIN, clearSession },
          fatalMessage: ref<string | null>(null),
        },
      },
    },
  })
  await flushPromises()
  return { wrapper, api, getMember, queryClient, clearSession }
}

describe('账号详情面板（模拟响应）', () => {
  beforeAll(() => {
    HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
    HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
      this.removeAttribute('open')
      this.dispatchEvent(new Event('close'))
    }
  })

  it('按 kv 渲染编号、用户名、角色、状态与关联档案，会员姓名来自附属查询', async () => {
    const { wrapper, getMember } = await mountPanel()
    const kv = wrapper.get('dl.kv').text()
    expect(kv).toContain('12')
    expect(kv).toContain('alice')
    expect(kv).toContain('会员')
    expect(kv).toContain('启用')
    expect(kv).toContain('34')
    expect(wrapper.text()).toContain('林晓棠')
    expect(getMember).toHaveBeenCalledWith('34', expect.anything())
  })

  it('会员姓名附属查询失败不打断面板，只显示编号', async () => {
    const { wrapper } = await mountPanel({ getMember: vi.fn().mockRejectedValue(new Error('网络错误')) })
    await flushPromises()
    expect(wrapper.get('dl.kv').text()).toContain('34')
    expect(wrapper.text()).not.toContain('林晓棠')
  })

  it('404 显示「没有找到这个账号」，返回列表发出关闭与刷新事件', async () => {
    const { wrapper } = await mountPanel({ getAccount: vi.fn().mockRejectedValue(failure(404, '账号不存在')) })
    const state = wrapper.get('[role="alert"]')
    expect(state.text()).toContain('没有找到这个账号')
    await state.get('button').trigger('click')
    expect(wrapper.emitted('close')).toHaveLength(1)
    expect(wrapper.emitted('refresh-list')).toHaveLength(1)
  })

  it('首次加载失败显示替换式错误与重试', async () => {
    const { wrapper, api } = await mountPanel({ getAccount: vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。')) })
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('账号详情加载失败')
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(api.getAccount).toHaveBeenCalledTimes(2)
  })

  it('停用确认对话框写明目标账号；停用自己时追加「返回登录页」说明', async () => {
    const { wrapper } = await mountPanel()
    await wrapper.get('.account-panel__actions button.btn-danger').trigger('click')
    await flushPromises()
    const dialog = wrapper.get('dialog')
    expect(dialog.text()).toContain('停用账号？')
    expect(dialog.text()).toContain('alice（账号 12）')
    expect(dialog.text()).not.toContain('这是你当前登录的账号')

    await wrapper.unmount()
    const selfPanel = await mountPanel({ account: { id: '4', username: 'me', role: 'admin', isActive: true, memberId: null, coachId: null } })
    await selfPanel.wrapper.get('.account-panel__actions button.btn-danger').trigger('click')
    await flushPromises()
    expect(selfPanel.wrapper.get('dialog').text()).toContain('这是你当前登录的账号，停用后将立即返回登录页')
  })

  it('确认停用后失效列表与详情缓存，显示成功提示；恢复的确认按钮不是危险色', async () => {
    const setAccountActive = vi.fn().mockResolvedValue(ALICE_OFF)
    // 停用后面板失效重查详情，要能拿到停用后的状态。
    const getAccount = vi.fn().mockResolvedValueOnce(ALICE).mockResolvedValue(ALICE_OFF)
    const { wrapper, queryClient } = await mountPanel({ setAccountActive, getAccount })
    const invalidateSpy = vi.spyOn(queryClient, 'invalidateQueries')
    await wrapper.get('.account-panel__actions button.btn-danger').trigger('click')
    await flushPromises()
    // ConfirmDialog 取消是主按钮，停用确认是危险按钮。
    await wrapper.get('dialog .btn-danger').trigger('click')
    await flushPromises()
    expect(setAccountActive).toHaveBeenCalledWith('12', false)
    expect(invalidateSpy.mock.calls.some(([arg]) => String((arg as { queryKey: string[] }).queryKey[0]) === 'accounts')).toBe(true)
    expect(wrapper.text()).toContain('已停用账号 alice。')
    expect(wrapper.get('dl.kv').text()).toContain('停用')

    // 恢复路径：对话框确认按钮是 btn-secondary。
    await wrapper.get('.account-panel__actions button.btn-primary').trigger('click')
    await flushPromises()
    expect(wrapper.get('dialog .btn-secondary').text()).toBe('恢复账号')
  })

  it('停用当前登录账号成功后直接 clearSession 并跳登录页，不显示本页成功提示', async () => {
    const setAccountActive = vi.fn().mockResolvedValue({ id: '4', username: 'me', role: 'admin', isActive: false, memberId: null, coachId: null })
    const { wrapper, clearSession } = await mountPanel({
      account: { id: '4', username: 'me', role: 'admin', isActive: true, memberId: null, coachId: null },
      setAccountActive,
    })
    await wrapper.get('.account-panel__actions button.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-danger').trigger('click')
    await flushPromises()
    expect(clearSession).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).not.toContain('已停用账号 me。')
    expect(wrapper.vm.$router.currentRoute.value.name).toBe('login')
  })

  it('停用最后一名启用的管理员返回 409 时，提示条说明且状态不变', async () => {
    const setAccountActive = vi.fn().mockRejectedValue(failure(409, '系统必须保留至少一名启用的管理员'))
    const { wrapper } = await mountPanel({ setAccountActive })
    await wrapper.get('.account-panel__actions button.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-danger').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('系统必须保留至少一名启用的管理员，无法停用。')
    expect(wrapper.get('dl.kv').text()).toContain('启用')
  })

  it('停用结果未知时按 recordId 自动核实，核实成功进成功提示', async () => {
    const setAccountActive = vi.fn().mockRejectedValue(failure(503, '提交结果未知', { action: 'verify', recordId: '12' }))
    // 首次加载返回启用的账号；停用后按编号核实时返回已停用的账号。
    const getAccount = vi.fn().mockResolvedValueOnce(ALICE).mockResolvedValue(ALICE_OFF)
    const { wrapper, api } = await mountPanel({ setAccountActive, getAccount })
    await wrapper.get('.account-panel__actions button.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-danger').trigger('click')
    await flushPromises()
    expect(api.getAccount).toHaveBeenCalledWith('12')
    expect(wrapper.text()).toContain('已停用账号 alice。')
    expect(wrapper.text()).not.toContain('结果待核实')
  })

  it('核实一直 404 时停在「结果待核实」并提供「再查一次」', async () => {
    const setAccountActive = vi.fn().mockRejectedValue(failure(503, '提交结果未知', { action: 'verify', recordId: '12' }))
    // 首次加载正常，只有按编号核实一直 404。
    const getAccount = vi.fn().mockResolvedValueOnce(ALICE).mockRejectedValue(failure(404, '账号不存在'))
    const { wrapper } = await mountPanel({ setAccountActive, getAccount })
    await wrapper.get('.account-panel__actions button.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-danger').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('结果待核实')
    expect(setAccountActive).toHaveBeenCalledTimes(1)
    const retry = wrapper.get('.notice__actions button')
    expect(retry.text()).toBe('再查一次')
    await retry.trigger('click')
    await flushPromises()
    expect(getAccount).toHaveBeenCalledTimes(3)
  })

  it('停用结果未知、核实查回仍是启用：停在待核实，显示仍是启用状态的说明，没有成功提示，不重发请求', async () => {
    const setAccountActive = vi.fn().mockRejectedValue(failure(503, '提交结果未知', { action: 'verify', recordId: '12' }))
    // 首次加载与按编号核实都返回仍启用的账号：停用没有落地。
    const getAccount = vi.fn().mockResolvedValue(ALICE)
    const { wrapper } = await mountPanel({ setAccountActive, getAccount })
    await wrapper.get('.account-panel__actions button.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-danger').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('结果待核实')
    expect(wrapper.text()).toContain('刚刚查询过，账号仍是启用状态。要停用就点「重新提交」。')
    expect(wrapper.text()).not.toContain('已停用账号')
    expect(wrapper.text()).not.toContain('已恢复账号')
    expect(setAccountActive).toHaveBeenCalledTimes(1)
  })

  it('点重新提交：用停用目标再发一次，成功后提示已停用并退出待核实', async () => {
    const setAccountActive = vi.fn()
      .mockRejectedValueOnce(failure(503, '提交结果未知', { action: 'verify', recordId: '12' }))
      .mockResolvedValueOnce(ALICE_OFF)
    // 首次加载与核实都返回启用的账号；重新提交成功后失效重查返回停用后的账号。
    const getAccount = vi.fn().mockResolvedValueOnce(ALICE).mockResolvedValueOnce(ALICE).mockResolvedValue(ALICE_OFF)
    const { wrapper } = await mountPanel({ setAccountActive, getAccount })
    await wrapper.get('.account-panel__actions button.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-danger').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('结果待核实')
    expect(setAccountActive).toHaveBeenCalledTimes(1)
    // 动作区里「移交档案」也是次按钮，按文案找「重新提交」。
    const resubmit = wrapper.findAll('.account-panel__actions button').find((b) => b.text() === '重新提交')
    expect(resubmit).toBeDefined()
    await resubmit!.trigger('click')
    await flushPromises()
    expect(setAccountActive).toHaveBeenCalledTimes(2)
    expect(setAccountActive).toHaveBeenLastCalledWith('12', false)
    expect(wrapper.text()).toContain('已停用账号 alice。')
    expect(wrapper.text()).not.toContain('结果待核实')
  })

  it('恢复结果未知、核实查回仍是停用：停在待核实并显示恢复方向的说明', async () => {
    // 面板账号当前停用，操作目标是恢复（启用）；核实查回的仍是停用账号。
    const setAccountActive = vi.fn().mockRejectedValue(failure(503, '提交结果未知', { action: 'verify', recordId: '12' }))
    const getAccount = vi.fn().mockResolvedValue(ALICE_OFF)
    const { wrapper } = await mountPanel({ account: ALICE_OFF, setAccountActive, getAccount })
    await wrapper.get('.account-panel__actions button.btn-primary').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-secondary').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('结果待核实')
    expect(wrapper.text()).toContain('刚刚查询过，账号仍是停用状态。要恢复就点「重新提交」。')
    expect(wrapper.text()).not.toContain('已恢复账号')
    expect(setAccountActive).toHaveBeenCalledTimes(1)
  })

  it('前台与管理员账号不显示关联入口，会员账号按钮文案按有无关联切换', async () => {
    const { wrapper } = await mountPanel({ account: ALICE })
    expect(wrapper.get('.account-panel__actions').text()).toContain('移交档案')

    await wrapper.unmount()
    const noLink = await mountPanel({ account: { id: '12', username: 'alice', role: 'member', isActive: true, memberId: null, coachId: null } })
    expect(noLink.wrapper.get('.account-panel__actions').text()).toContain('关联档案')

    await noLink.wrapper.unmount()
    const admin = await mountPanel({ account: { id: '8', username: 'carol', role: 'admin', isActive: true, memberId: null, coachId: null } })
    expect(admin.wrapper.get('.account-panel__actions').text()).not.toContain('关联档案')
    expect(admin.wrapper.get('.account-panel__actions').text()).not.toContain('移交档案')
  })

  it('移交档案按钮的 aria-expanded 随关联面板的展开状态切换', async () => {
    const { wrapper } = await mountPanel({ account: ALICE })
    const toggle = wrapper.get('.account-panel__actions button.btn-secondary')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(wrapper.find('.account-link').exists()).toBe(false)
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(wrapper.find('.account-link').exists()).toBe(true)
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(wrapper.find('.account-link').exists()).toBe(false)
  })

  it('停用的响应丢失、没有编号时按提交的账号编号核实，查回已停用进成功提示', async () => {
    // 不是 ApiError 的失败没有后端回填的编号：按提交的账号编号核实。
    const setAccountActive = vi.fn().mockRejectedValue(new Error('Network Error'))
    // 首次加载返回启用的账号；按提交的账号编号核实时返回已停用的账号。
    const getAccount = vi.fn().mockResolvedValueOnce(ALICE).mockResolvedValue(ALICE_OFF)
    const { wrapper, api } = await mountPanel({ setAccountActive, getAccount })
    await wrapper.get('.account-panel__actions button.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-danger').trigger('click')
    await flushPromises()
    expect(api.getAccount).toHaveBeenCalledWith('12')
    expect(wrapper.text()).toContain('已停用账号 alice。')
    expect(setAccountActive).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).not.toContain('结果待核实')
  })

  it('503 verify 且 recordId 为空时同样按账号编号核实', async () => {
    const setAccountActive = vi.fn().mockRejectedValue(failure(503, '提交结果未知', { action: 'verify', recordId: null }))
    const getAccount = vi.fn().mockResolvedValueOnce(ALICE).mockResolvedValue(ALICE_OFF)
    const { wrapper, api } = await mountPanel({ setAccountActive, getAccount })
    await wrapper.get('.account-panel__actions button.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-danger').trigger('click')
    await flushPromises()
    expect(api.getAccount).toHaveBeenCalledWith('12')
    expect(wrapper.text()).toContain('已停用账号 alice。')
    expect(setAccountActive).toHaveBeenCalledTimes(1)
  })

  it('停用返回 2xx 但响应体不是账号对象时，同样按提交的账号编号核实', async () => {
    const setAccountActive = vi.fn().mockResolvedValue('')
    const getAccount = vi.fn().mockResolvedValueOnce(ALICE).mockResolvedValue(ALICE_OFF)
    const { wrapper, api } = await mountPanel({ setAccountActive, getAccount })
    await wrapper.get('.account-panel__actions button.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-danger').trigger('click')
    await flushPromises()
    expect(api.getAccount).toHaveBeenCalledWith('12')
    expect(wrapper.text()).toContain('已停用账号 alice。')
  })

  it('核实进行中再确认一次状态命令不发请求', async () => {
    const setAccountActive = vi.fn().mockRejectedValue(failure(503, '提交结果未知', { action: 'verify', recordId: '12' }))
    // 首次加载与自动核实都返回仍启用的账号：停在待核实并提供「重新提交」；之后的查询默认返回停用后的账号。
    const getAccount = vi.fn().mockResolvedValueOnce(ALICE).mockResolvedValueOnce(ALICE).mockResolvedValue(ALICE_OFF)
    const { wrapper } = await mountPanel({ setAccountActive, getAccount })
    await wrapper.get('.account-panel__actions button.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-danger').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('结果待核实')
    expect(setAccountActive).toHaveBeenCalledTimes(1)

    // 「再查一次」的查询挂起期间：状态按钮与「重新提交」禁用，确认对话框里点确认也不再发请求。
    let resolve!: (value: AccountView) => void
    getAccount.mockReturnValueOnce(new Promise<AccountView>(done => { resolve = done }))
    await wrapper.get('.notice__actions button').trigger('click')
    await flushPromises()
    const resubmit = wrapper.findAll('.account-panel__actions button').find((b) => b.text() === '重新提交')!
    expect(resubmit.attributes('disabled')).toBeDefined()
    expect(wrapper.get('.account-panel__actions button.btn-danger').attributes('disabled')).toBeDefined()
    await wrapper.get('dialog .btn-danger').trigger('click')
    await flushPromises()
    expect(setAccountActive).toHaveBeenCalledTimes(1)

    // 查询带回目标状态：进成功提示，状态按钮（此时是「恢复账号」）恢复可用。
    resolve(ALICE_OFF)
    await flushPromises()
    expect(wrapper.text()).toContain('已停用账号 alice。')
    expect(wrapper.get('.account-panel__actions button.btn-primary').attributes('disabled')).toBeUndefined()
    expect(wrapper.text()).not.toContain('结果待核实')
  })

  it('关联核实等响应期间停用的核实另发读取，不与在途的关联核实合并', async () => {
    const relinkAccountProfile = vi.fn().mockRejectedValue(failure(503, '提交结果未知', { action: 'verify', recordId: '12' }))
    const setAccountActive = vi.fn().mockRejectedValue(failure(503, '提交结果未知', { action: 'verify', recordId: '12' }))
    let releaseLinkVerify!: (value: AccountView) => void
    const getAccount = vi.fn()
      // 面板加载详情一次；关联核实的读取挂起等响应；停用核实的读取立即取回（仍启用，与停用目标不一致）；之后详情重取。
      .mockResolvedValueOnce(ALICE)
      .mockReturnValueOnce(new Promise<AccountView>(done => { releaseLinkVerify = done }))
      .mockResolvedValueOnce(ALICE)
      .mockResolvedValue(ALICE)
    const { wrapper, api } = await mountPanel({ relinkAccountProfile, setAccountActive, getAccount })

    // 展开关联面板，编号直选 35 后确认移交：结果未知，按编号核实的读取挂起等响应。
    await wrapper.get('.account-panel__actions button.btn-secondary').trigger('click')
    await wrapper.get('#account-link-member-id').setValue('35')
    await wrapper.get('.account-link__manual button').trigger('click')
    await wrapper.get('.account-link .form__actions button.btn-secondary').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-secondary').trigger('click')
    await flushPromises()
    expect(api.getAccount).toHaveBeenCalledTimes(2)

    // 关联核实在途时提交停用：状态核实要自己发起读取（共 3 次），不能拿关联核实挂起的那次读取交差。
    await wrapper.get('.account-panel__actions button.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-danger').trigger('click')
    await flushPromises()
    expect(api.getAccount).toHaveBeenCalledTimes(3)
    expect(api.getAccount).toHaveBeenNthCalledWith(3, '12')
    // 停用核实用自己那次读取的结果下结论：账号仍是启用状态，停在待核实并提供「重新提交」。
    expect(wrapper.text()).toContain('刚刚查询过，账号仍是启用状态。要停用就点「重新提交」。')

    releaseLinkVerify({ ...ALICE, memberId: '35' })
    await flushPromises()
  })

  it('会话取消中断停用请求后不再核实', async () => {
    // 登出或切换身份时公共客户端中止在途请求并抛取消错误：这次请求属于原会话，面板不再发起核实。
    const setAccountActive = vi.fn().mockRejectedValue(new axios.CanceledError('canceled'))
    const getAccount = vi.fn().mockResolvedValue(ALICE)
    const { wrapper, api } = await mountPanel({ setAccountActive, getAccount })
    await wrapper.get('.account-panel__actions button.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-danger').trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('结果待核实')
    expect(wrapper.text()).not.toContain('正在查询操作结果')
    // getAccount 只有面板加载详情那一次，核实没有发起。
    expect(api.getAccount).toHaveBeenCalledTimes(1)
  })
})
