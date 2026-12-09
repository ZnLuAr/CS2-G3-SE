import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { nextTick, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import AccountListPage from '../../src/features/accounts/pages/AccountListPage.vue'
import { appContextKey } from '../../src/app/context'
import { accountApiKey, type AccountApi, type AccountView } from '../../src/features/accounts/api'
import { memberApiKey, type MemberApi } from '../../src/features/members/api'
import { ApiError } from '../../src/shared/api/errors'

const NEW: AccountView = { id: '99', username: 'new_user', role: 'member', isActive: true, memberId: null, coachId: null }
const NEW_ADMIN: AccountView = { id: '99', username: 'new_user', role: 'admin', isActive: true, memberId: null, coachId: null }
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }

function failure(status: number | null, message: string, extra: Partial<{ fields: string[]; action: 'verify'; recordId: string | null }> = {}) {
  return new ApiError({
    message, action: extra.action ?? 'continue', errorType: 'Error', requestId: null,
    recordId: extra.recordId ?? null, ...(extra.fields ? { fields: extra.fields } : {}),
  }, status)
}

interface PanelHarness {
  wrapper: VueWrapper
  api: { createAccount: ReturnType<typeof vi.fn>; getAccount: ReturnType<typeof vi.fn> }
  queryClient: QueryClient
  written: string[]
}

async function mountWith(
  createAccount: ReturnType<typeof vi.fn>,
  getAccount: ReturnType<typeof vi.fn>,
  listAccounts: ReturnType<typeof vi.fn> = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 20 }),
): Promise<PanelHarness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/admin/accounts', component: AccountListPage }],
  })
  router.push('/admin/accounts')
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  // 监视会话存储真实的写入。直接给 window.sessionStorage.setItem 赋值只会写进一个名为 setItem 的存储项，方法没有被替换。
  // 监视挂在 sessionStorage 实例实际的原型上：测试环境里的全局 Storage 未必是它的构造函数，不从 Storage.prototype 取。
  const written: string[] = []
  const storageProto = Object.getPrototypeOf(window.sessionStorage) as Storage
  const originalSetItem = storageProto.setItem
  vi.spyOn(storageProto, 'setItem').mockImplementation(function (this: Storage, key, value) {
    written.push(value)
    originalSetItem.call(this, key, value)
  })
  const wrapper = mount(AccountListPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [accountApiKey as symbol]: {
          listAccounts, createAccount, getAccount,
          setAccountActive: vi.fn(), linkAccountProfile: vi.fn(), relinkAccountProfile: vi.fn(),
        } as unknown as AccountApi,
        // 详情面板的会员姓名附属查询需要会员 API。
        [memberApiKey as symbol]: { getMember: vi.fn().mockResolvedValue(null), listMembers: vi.fn() } as unknown as MemberApi,
        // actor 是普通对象，与 Pinia store 解包后的形态一致。
        [appContextKey as symbol]: { auth: { actor: ADMIN }, fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  await wrapper.get('.filters .btns button:last-child').trigger('click')
  await flushPromises()
  return { wrapper, api: { createAccount, getAccount }, queryClient, written }
}

function form(panel: PanelHarness) {
  return panel.wrapper.get('form[aria-label="新建账号"]')
}

async function fill(panel: PanelHarness, username = 'new_user', password = 'pw1234', role = 'member'): Promise<void> {
  await form(panel).get('input[name="username"]').setValue(username)
  await form(panel).get('input[name="password"]').setValue(password)
  await form(panel).get('select[name="role"]').setValue(role)
}

/** 会话存储里当前全部条目的值：密码不进会话存储的断言除了看监视到的写入，还要看存储里实际留下来的内容。 */
function sessionValues(): string[] {
  const storage = window.sessionStorage
  return Array.from({ length: storage.length }, (_, index) => storage.getItem(storage.key(index)!) ?? '')
}

describe('创建账号面板（模拟响应）', () => {
  beforeAll(() => {
    HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
    HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
      this.removeAttribute('open')
      this.dispatchEvent(new Event('close'))
    }
    // 面板经列表页打开时会滚入视口；jsdom 没有实现 scrollIntoView，打桩成空函数。
    Element.prototype.scrollIntoView = vi.fn()
  })

  beforeEach(() => {
    vi.restoreAllMocks()
  })

  // 对 setItem 的监视是在用例内挂上的：每条用例结束后再恢复一次原方法，并清空会话存储，存储断言不受别的用例留下的条目影响。
  afterEach(() => {
    vi.restoreAllMocks()
    window.sessionStorage.clear()
  })

  it('前端校验不通过时不发请求，行内错误在字段下显示；改动字段后错误清除', async () => {
    const panel = await mountWith(vi.fn(), vi.fn())
    await form(panel).get('input[name="username"]').setValue('ab')
    await form(panel).get('input[name="password"]').setValue('pw12')
    await form(panel).trigger('submit')
    await flushPromises()
    expect(panel.api.createAccount).not.toHaveBeenCalled()
    expect(form(panel).text()).toContain('用户名需为 3～50 位字母、数字或下划线。')
    expect(form(panel).text()).toContain('密码需为 6～32 位字母、数字、下划线或短横线。')

    await form(panel).get('input[name="username"]').setValue('new_user')
    await nextTick()
    expect(form(panel).text()).not.toContain('用户名需为 3～50 位字母、数字或下划线。')
  })

  it('提交成功进入结果面板：member 角色主按钮「去关联档案」，提交后密码与用户名清空且不进 sessionStorage', async () => {
    const createAccount = vi.fn().mockResolvedValue(NEW)
    // 「去关联档案」会打开新账号的详情面板，getAccount 桩返回创建结果。
    const panel = await mountWith(createAccount, vi.fn().mockResolvedValue(NEW))
    await fill(panel)
    await form(panel).trigger('submit')
    await flushPromises()
    expect(createAccount).toHaveBeenCalledWith({ username: 'new_user', password: 'pw1234', role: 'member' })
    const result = panel.wrapper.get('[aria-label="创建账号结果"]')
    expect(result.text()).toContain('已创建账号')
    expect(result.text()).toContain('new_user')
    expect(result.get('.btn-primary').text()).toBe('去关联档案')

    // 密码只在请求体里存在：不写 sessionStorage（监视到的写入与会话存储里的条目都不含密码），提交后输入框清空。
    expect(panel.written.some(value => value.includes('pw1234'))).toBe(false)
    expect(sessionValues().some(value => value.includes('pw1234'))).toBe(false)
    await result.get('.btn-primary').trigger('click')
    await flushPromises()
    // 「去关联档案」切换到详情面板并展开关联面板。
    expect(panel.wrapper.get('[aria-label="账号详情"]').text()).toContain('new_user')
  })

  it('admin 角色的结果面板主按钮是「再建一个」，没有「去关联档案」', async () => {
    const createAccount = vi.fn().mockResolvedValue(NEW_ADMIN)
    const panel = await mountWith(createAccount, vi.fn())
    await fill(panel, 'new_user', 'pw1234', 'admin')
    await form(panel).trigger('submit')
    await flushPromises()
    const result = panel.wrapper.get('[aria-label="创建账号结果"]')
    expect(result.find('.btn-primary').text()).toBe('再建一个')
    expect(result.text()).not.toContain('去关联档案')

    // 「再建一个」回到空表单。
    await result.get('.btn-primary').trigger('click')
    await flushPromises()
    expect((form(panel).get('input[name="username"]').element as HTMLInputElement).value).toBe('')
    expect((form(panel).get('input[name="password"]').element as HTMLInputElement).value).toBe('')
  })

  it('422 字段错误显示在对应字段下并对不上的在表单顶部；409 保留输入', async () => {
    const createAccount = vi.fn()
      .mockRejectedValueOnce(failure(422, '请求字段格式不正确', { fields: ['username'] }))
      .mockRejectedValueOnce(failure(422, '用户名格式不正确', { fields: ['extra'] }))
      .mockRejectedValueOnce(failure(409, '用户名已存在'))
    const panel = await mountWith(createAccount, vi.fn())
    await fill(panel)
    await form(panel).trigger('submit')
    await flushPromises()
    expect(form(panel).text()).toContain('请求字段格式不正确')

    await form(panel).trigger('submit')
    await flushPromises()
    expect(form(panel).text()).toContain('用户名格式不正确')

    await form(panel).trigger('submit')
    await flushPromises()
    expect(form(panel).text()).toContain('用户名已存在，请换一个用户名。')
    // 输入保留。
    expect((form(panel).get('input[name="username"]').element as HTMLInputElement).value).toBe('new_user')
  })

  it('503 verify 自动按 recordId 核实并进入结果面板', async () => {
    const createAccount = vi.fn().mockRejectedValue(failure(503, '提交结果未知', { action: 'verify', recordId: NEW.id }))
    const getAccount = vi.fn().mockResolvedValue(NEW)
    const panel = await mountWith(createAccount, getAccount)
    await fill(panel)
    await form(panel).trigger('submit')
    await flushPromises()
    expect(getAccount).toHaveBeenCalledWith(NEW.id, expect.anything())
    const result = panel.wrapper.get('[aria-label="创建账号结果"]')
    expect(result.text()).toContain('已创建账号')
    expect(result.text()).toContain(NEW.id)
  })

  it('核实 404 停在「结果待核实」，返回表单保留已填内容并预告用户名已存在的可能', async () => {
    const createAccount = vi.fn().mockRejectedValue(failure(503, '提交结果未知', { action: 'verify', recordId: '12' }))
    const getAccount = vi.fn().mockRejectedValue(failure(404, '账号不存在'))
    const panel = await mountWith(createAccount, getAccount)
    await fill(panel)
    await form(panel).trigger('submit')
    await flushPromises()
    expect(panel.wrapper.text()).toContain('创建结果待核实')
    expect(panel.wrapper.text()).toContain('还没有查到这次提交的结果')

    await panel.wrapper.get('.notice__actions button.btn-secondary').trigger('click')
    await flushPromises()
    // 返回表单：已填内容保留（密码仍在内存），显示预告说明。
    expect((form(panel).get('input[name="username"]').element as HTMLInputElement).value).toBe('new_user')
    expect((form(panel).get('input[name="password"]').element as HTMLInputElement).value).toBe('pw1234')
    expect(form(panel).text()).toContain('再次提交会提示用户名已存在')
  })

  it('「再查一次」复用核实查询，查询成功进结果面板', async () => {
    const createAccount = vi.fn().mockRejectedValue(failure(503, '提交结果未知', { action: 'verify', recordId: NEW.id }))
    const getAccount = vi.fn()
      .mockRejectedValueOnce(failure(404, '账号不存在'))
      .mockResolvedValueOnce(NEW)
    const panel = await mountWith(createAccount, getAccount)
    await fill(panel)
    await form(panel).trigger('submit')
    await flushPromises()
    const retry = panel.wrapper.get('.notice__actions button.btn-primary')
    expect(retry.text()).toBe('再查一次')
    await retry.trigger('click')
    await flushPromises()
    expect(getAccount).toHaveBeenCalledTimes(2)
    expect(panel.wrapper.text()).toContain('已创建账号')
  })

  it('核实取回的账号已停用时结果面板显示停用', async () => {
    // 提交的结果未知、按编号核实时账号已被另一位管理员停用：结果面板的状态随核实返回显示，不写死「启用」。
    const createAccount = vi.fn().mockRejectedValue(failure(503, '提交结果未知', { action: 'verify', recordId: NEW.id }))
    const getAccount = vi.fn().mockResolvedValue({ ...NEW, isActive: false })
    const panel = await mountWith(createAccount, getAccount)
    await fill(panel)
    await form(panel).trigger('submit')
    await flushPromises()
    const result = panel.wrapper.get('[aria-label="创建账号结果"]')
    expect(result.text()).toContain('已创建账号')
    expect(result.get('.badge').text()).toBe('停用')
    expect(result.get('.badge').classes()).toContain('badge-muted')
  })

  it('结果待核实期间不能再次提交', async () => {
    const createAccount = vi.fn()
      .mockRejectedValueOnce(failure(503, '提交结果未知', { action: 'verify', recordId: '12' }))
      .mockRejectedValueOnce(failure(409, '用户名已存在'))
    const getAccount = vi.fn().mockRejectedValue(failure(404, '账号不存在'))
    const panel = await mountWith(createAccount, getAccount)
    await fill(panel)
    await form(panel).trigger('submit')
    await flushPromises()
    expect(panel.wrapper.text()).toContain('创建结果待核实')

    // 待核实期间：表单里没有提交按钮，直接对表单触发 submit 也不再发创建请求。
    expect(form(panel).find('button[type="submit"]').exists()).toBe(false)
    await form(panel).trigger('submit')
    await flushPromises()
    expect(createAccount).toHaveBeenCalledTimes(1)
    // 输入冻结为原值：用户名与密码只读，角色不能改。
    expect(form(panel).get('input[name="username"]').attributes('readonly')).toBeDefined()
    expect(form(panel).get('input[name="password"]').attributes('readonly')).toBeDefined()
    expect((form(panel).get('select[name="role"]').element as HTMLSelectElement).disabled).toBe(true)

    // 返回表单后提交按钮回来、输入恢复可编辑；再次提交被 409 拒绝时照常提示。
    await panel.wrapper.get('.notice__actions button.btn-secondary').trigger('click')
    await flushPromises()
    expect(form(panel).get('button[type="submit"]').text()).toBe('创建账号')
    expect(form(panel).get('input[name="username"]').attributes('readonly')).toBeUndefined()
    expect((form(panel).get('select[name="role"]').element as HTMLSelectElement).disabled).toBe(false)
    await form(panel).trigger('submit')
    await flushPromises()
    expect(createAccount).toHaveBeenCalledTimes(2)
    expect(form(panel).text()).toContain('用户名已存在，请换一个用户名。')
  })

  it('暂时无法查询时也提供返回表单', async () => {
    const createAccount = vi.fn().mockRejectedValue(failure(503, '提交结果未知', { action: 'verify', recordId: '12' }))
    const getAccount = vi.fn().mockRejectedValue(failure(500, '服务暂时不可用'))
    const panel = await mountWith(createAccount, getAccount)
    await fill(panel)
    await form(panel).trigger('submit')
    await flushPromises()
    expect(panel.wrapper.text()).toContain('暂时无法查询，请稍后再试。')
    const back = panel.wrapper.get('.notice__actions button.btn-secondary')
    expect(back.text()).toBe('返回表单')
    await back.trigger('click')
    await flushPromises()
    expect(form(panel).get('button[type="submit"]').text()).toBe('创建账号')
    expect(form(panel).text()).toContain('表单内容已保留')
  })

  it('没有 recordId 的结果未知停在「待核实」，提供「刷新列表」与「返回表单」，不能再次提交', async () => {
    const createAccount = vi.fn().mockRejectedValue(failure(503, '提交结果未知', { action: 'verify', recordId: null }))
    const panel = await mountWith(createAccount, vi.fn())
    await fill(panel)
    await form(panel).trigger('submit')
    await flushPromises()
    expect(panel.wrapper.text()).toContain('创建结果待核实')
    expect(panel.wrapper.text()).toContain('刷新账号列表核对结果')
    expect(createAccount).toHaveBeenCalledTimes(1)
    // 面板动作是「刷新列表」与「返回表单」，不提供重发提交。
    expect(panel.wrapper.findAll('.notice__actions button').map(button => button.text())).toEqual(['刷新列表', '返回表单'])
    expect(form(panel).find('button[type="submit"]').exists()).toBe(false)
    await form(panel).trigger('submit')
    await flushPromises()
    expect(createAccount).toHaveBeenCalledTimes(1)
    expect(panel.wrapper.text()).not.toContain('按原内容重试')
  })
})
