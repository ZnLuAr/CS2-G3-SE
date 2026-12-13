import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import AccountListPage from '../../src/features/accounts/pages/AccountListPage.vue'
import { appContextKey } from '../../src/app/context'
import { accountApiKey, type AccountApi, type AccountView } from '../../src/features/accounts/api'
import { memberApiKey, type MemberApi } from '../../src/features/members/api'
import { ApiError } from '../../src/shared/api/errors'

const ALICE: AccountView = { id: '9007199254740993', username: 'alice', role: 'member', isActive: true, memberId: '12', coachId: null }
const BOB: AccountView = { id: '7', username: 'bob_coach', role: 'coach', isActive: false, memberId: null, coachId: '13' }
const CAROL: AccountView = { id: '8', username: 'carol', role: 'admin', isActive: true, memberId: null, coachId: null }
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }

function reply(items: AccountView[], total = items.length, page = 1, pageSize = 20) {
  return { items, total, page, pageSize }
}

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  listAccounts: ReturnType<typeof vi.fn>
  accountApi: AccountApi
  clearSession: ReturnType<typeof vi.fn>
}

async function mountList(
  url = '/admin/accounts',
  listAccounts = vi.fn().mockResolvedValue(reply([ALICE, BOB, CAROL])),
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
  attachTo?: HTMLElement,
): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/admin/accounts', component: AccountListPage }],
  })
  router.push(url)
  await router.isReady()
  const accountApi = {
    listAccounts,
    createAccount: vi.fn(), setAccountActive: vi.fn(),
    linkAccountProfile: vi.fn(), relinkAccountProfile: vi.fn(),
    getAccount: vi.fn(),
  }
  const clearSession = vi.fn()
  const wrapper = mount(AccountListPage, {
    attachTo,
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        // 详情面板要用到完整账号 API 与会员 API（会员姓名附属查询），这里都给桩。
        [accountApiKey as symbol]: accountApi as unknown as AccountApi,
        [memberApiKey as symbol]: { getMember: vi.fn().mockResolvedValue(null), listMembers: vi.fn() } as unknown as MemberApi,
        // 列表页从应用上下文取当前账号放进查询键；actor 是普通对象，与 Pinia store 解包后的形态一致。
        [appContextKey as symbol]: { auth: { actor: ADMIN, clearSession }, fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, listAccounts, accountApi: accountApi as unknown as AccountApi, clearSession }
}

async function go(wrapper: VueWrapper, url: string): Promise<void> {
  await wrapper.vm.$router.replace(url)
  await flushPromises()
}

describe('账号列表页（模拟响应）', () => {
  // jsdom 没有实现 scrollIntoView：打桩后断言调用，生产代码不做存在性判断。
  const scrollIntoView = vi.fn()
  // jsdom 也没有实现 <dialog> 的 showModal / close：详情面板的停用确认对话框要靠它开关。
  beforeAll(() => {
    Element.prototype.scrollIntoView = scrollIntoView
    HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
    HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
      this.removeAttribute('open')
      this.dispatchEvent(new Event('close'))
    }
  })
  afterEach(() => { scrollIntoView.mockClear() })

  it('首次加载先显示加载反馈，随后按编号、用户名、角色、状态与关联档案渲染每一行', async () => {
    let resolve!: (value: ReturnType<typeof reply>) => void
    const pending = new Promise<ReturnType<typeof reply>>(done => { resolve = done })
    const listAccounts = vi.fn().mockReturnValue(pending)
    const { wrapper } = await mountList('/admin/accounts', listAccounts)
    expect(listAccounts).toHaveBeenCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(wrapper.get('[role="status"]').text()).toBe('正在加载账号列表…')

    resolve(reply([ALICE, BOB, CAROL]))
    await flushPromises()
    const rows = wrapper.findAll('tbody tr').map(row => row.text())
    expect(rows[0]).toContain('9007199254740993')
    expect(rows[0]).toContain('alice')
    expect(rows[0]).toContain('会员')
    expect(rows[0]).toContain('启用')
    expect(rows[0]).toContain('会员 12')
    expect(rows[1]).toContain('bob_coach')
    expect(rows[1]).toContain('教练 13')
    // 无关联档案的账号显示「—」（与会员页空值一致），窄屏折卡片时同一格同样有占位。
    const carolCell = wrapper.findAll('tbody tr')[2]!.get('td.c-link')
    expect(carolCell.text()).toBe('—')
    expect(carolCell.classes()).toContain('empty-cell')
    expect(wrapper.text()).toContain('共 3 个账号')
    // 本页没有时间字段，不需要时区脚注。
    expect(wrapper.text()).not.toContain('时间按浏览器时区显示')
  })

  it('按用户名搜索写入地址栏并回到第一页，请求只带填写了的筛选项', async () => {
    const { wrapper, router, listAccounts } = await mountList('/admin/accounts?page=3')
    expect(listAccounts).toHaveBeenLastCalledWith({ page: 3, pageSize: 20 }, expect.any(AbortSignal))
    await wrapper.get('input[aria-label="用户名"]').setValue('  ali ')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ keyword: 'ali' })
    expect(listAccounts).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, keyword: 'ali' }, expect.any(AbortSignal))
    expect(wrapper.get('.btn-quiet').text()).toBe('清除筛选')
  })

  it('状态分段立即生效并写地址栏，全部时不发 isActive', async () => {
    const { wrapper, router, listAccounts } = await mountList('/admin/accounts?isActive=false')
    expect(listAccounts).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, isActive: false }, expect.any(AbortSignal))
    expect(wrapper.findAll('.seg button').map(button => [button.text(), button.attributes('aria-pressed')]))
      .toEqual([['全部', 'false'], ['启用', 'false'], ['停用', 'true']])

    await wrapper.findAll('.seg button')[1]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ isActive: 'true' })
    expect(listAccounts).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, isActive: true }, expect.any(AbortSignal))

    await wrapper.findAll('.seg button')[0]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect(listAccounts).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
  })

  it('空库提示新建账号（主按钮在空状态里），筛选无结果时提供清除筛选并还原地址栏', async () => {
    const { wrapper, router } = await mountList('/admin/accounts', vi.fn().mockResolvedValue(reply([], 0)))
    expect(wrapper.text()).toContain('还没有账号')
    expect(wrapper.get('.state button').text()).toBe('新建账号')
    expect(wrapper.get('.state button').classes()).toContain('btn-primary')
    // 空库时筛选条上的「新建账号」降为次按钮，一页只有空状态里这一个主按钮。
    expect(wrapper.get('.filters .btns .btn-secondary').text()).toBe('搜索')
    expect(wrapper.get('.filters .btns button.btn-secondary:last-child').text()).toBe('新建账号')

    await go(wrapper, '/admin/accounts?keyword=zzz')
    expect(wrapper.text()).toContain('没有找到匹配的账号')
    await wrapper.get('.state button').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
  })

  it('空库打开新建面板后容器内只有一个主按钮（表单的创建按钮），空状态卡的新建账号降为次按钮', async () => {
    const { wrapper } = await mountList('/admin/accounts', vi.fn().mockResolvedValue(reply([], 0)))
    await wrapper.get('.state button').trigger('click')
    await flushPromises()
    expect(wrapper.find('form[aria-label="新建账号"]').exists()).toBe(true)
    const primary = wrapper.findAll('.page .btn-primary')
    expect(primary).toHaveLength(1)
    expect(primary[0]!.text()).toBe('创建账号')
    expect(wrapper.get('.state button').classes()).toContain('btn-secondary')
    expect(wrapper.get('.state button').classes()).not.toContain('btn-primary')
  })

  it('地址栏页码超出范围时回到第 1 页，不停在空页上', async () => {
    const { wrapper, router, listAccounts } = await mountList('/admin/accounts?page=99', vi.fn().mockResolvedValue(reply([], 128, 99, 20)))
    expect(listAccounts).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(router.currentRoute.value.query).toEqual({})
    expect(wrapper.text()).toContain('这一页没有账号记录')
    expect(wrapper.text()).not.toContain('还没有账号')
  })

  it('加载失败按恢复动作给出原因，重试重新请求', async () => {
    const listAccounts = vi.fn()
      .mockResolvedValueOnce(reply([ALICE]))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockRejectedValueOnce(failure(403, '当前角色不能管理账号', 'PermissionDenied'))
    const { wrapper } = await mountList('/admin/accounts', listAccounts)
    await go(wrapper, '/admin/accounts?page=2')
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('账号列表加载失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    // 翻页后的失败没有当前页的结果，用替换式的错误态：不保留上一页的表格，记分牌也撤掉。
    expect(wrapper.find('tbody').exists()).toBe(false)
    expect(wrapper.find('.board').exists()).toBe(false)

    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('当前角色不能管理账号')
  })

  it('首次加载成功后后台刷新失败：保留表格与分页，上方显示刷新失败与重试，重试成功后撤掉', async () => {
    const listAccounts = vi.fn()
      .mockResolvedValueOnce(reply([ALICE, BOB, CAROL]))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(reply([ALICE, BOB, CAROL]))
    const { wrapper, queryClient } = await mountList('/admin/accounts', listAccounts)
    expect(wrapper.findAll('tbody tr')).toHaveLength(3)

    await queryClient.refetchQueries({ queryKey: ['accounts'] })
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('账号列表刷新失败')
    expect(wrapper.get('.board__big').text()).toBe('3')
    expect(wrapper.findAll('tbody tr')).toHaveLength(3)

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('筛选无结果后清除筛选：占位的空结果不当成空库，记分牌先给骨架条', async () => {
    let resolve!: (value: ReturnType<typeof reply>) => void
    const pending = new Promise<ReturnType<typeof reply>>(done => { resolve = done })
    const listAccounts = vi.fn()
      .mockResolvedValueOnce(reply([], 0))
      .mockReturnValueOnce(pending)
    const { wrapper } = await mountList('/admin/accounts?keyword=zzz', listAccounts)
    expect(wrapper.text()).toContain('没有找到匹配的账号')

    await wrapper.get('.state button').trigger('click')
    await flushPromises()
    expect(wrapper.find('.state').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('还没有账号')
    expect(wrapper.get('.updating').text()).toBe('正在更新…')
    expect(wrapper.findAll('.board .skeleton')).toHaveLength(2)

    resolve(reply([ALICE, BOB, CAROL]))
    await flushPromises()
    expect(wrapper.findAll('tbody tr')).toHaveLength(3)
  })

  it('点击行打开详情面板，再点同一行收起；打开新建面板时详情关闭', async () => {
    const { wrapper, accountApi } = await mountList('/admin/accounts')
    // 详情面板加载该账号；会员姓名附属查询拿到 null 只显示编号。
    vi.mocked(accountApi.getAccount).mockResolvedValue(ALICE)
    await wrapper.get('tbody tr').trigger('click')
    await flushPromises()
    expect(wrapper.get('[aria-label="账号详情"]').text()).toContain('alice')

    await wrapper.get('tbody tr').trigger('click')
    await flushPromises()
    expect(wrapper.find('[aria-label="账号详情"]').exists()).toBe(false)

    await wrapper.get('.filters .btns button:last-child').trigger('click')
    await flushPromises()
    expect(wrapper.find('[aria-label="新建账号"]').exists()).toBe(true)
    // 新建面板打开时列表照常显示。
    expect(wrapper.findAll('tbody tr')).toHaveLength(3)
  })

  it('点行后面板滚入视口且焦点移到面板标题，收起后焦点回到触发行，切换目标再次滚动', async () => {
    // 焦点断言要求元素挂在文档里：未连接的元素 focus 是 no-op，activeElement 不会变。
    const host = document.createElement('div')
    document.body.appendChild(host)
    try {
      const harness = await mountList('/admin/accounts', undefined, undefined, host)
      const { wrapper } = harness
      vi.mocked(harness.accountApi.getAccount).mockResolvedValue(ALICE)
      const firstRow = wrapper.findAll('tbody tr')[0]!
      await firstRow.trigger('click')
      await flushPromises()
      // 面板根按 block:start 滚入视口（scroll-margin-top 在样式表里预留顶栏），焦点落在面板内标题上。
      const heading = wrapper.get('[aria-label="账号详情"] h3')
      expect(scrollIntoView).toHaveBeenCalledWith({ block: 'start' })
      expect(document.activeElement).toBe(heading.element)

      // 切换到另一行：面板保持打开，再次滚入视口并把焦点带回标题。
      scrollIntoView.mockClear()
      vi.mocked(harness.accountApi.getAccount).mockResolvedValue(BOB)
      const secondRow = wrapper.findAll('tbody tr')[1]!
      await secondRow.trigger('click')
      await flushPromises()
      expect(scrollIntoView).toHaveBeenCalledWith({ block: 'start' })
      expect(document.activeElement).toBe(wrapper.get('[aria-label="账号详情"] h3').element)

      // 收起面板：焦点回到最后一次打开它的那一行。
      await wrapper.get('.account-panel__actions .btn-quiet').trigger('click')
      await flushPromises()
      expect(wrapper.find('[aria-label="账号详情"]').exists()).toBe(false)
      expect(document.activeElement).toBe(secondRow.element)
    } finally {
      document.body.removeChild(host)
    }
  })

  it('停用 A 的请求在途时切到 B：A 迟到的结果未知不出现在 B 的面板上', async () => {
    const A: AccountView = { id: '12', username: 'alice', role: 'member', isActive: true, memberId: '34', coachId: null }
    const B: AccountView = { id: '13', username: 'bob', role: 'coach', isActive: true, memberId: null, coachId: null }
    const { wrapper, accountApi } = await mountList('/admin/accounts', vi.fn().mockResolvedValue(reply([A, B])))
    // 两个账号打开时都返回各自的详情；A 的停用请求挂在手动控制的 Promise 上。
    vi.mocked(accountApi.getAccount).mockImplementation(id => Promise.resolve(id === A.id ? A : B))
    let rejectA!: (reason: unknown) => void
    vi.mocked(accountApi.setAccountActive).mockReturnValue(new Promise<AccountView>((_, reject) => { rejectA = reject }))
    const rows = wrapper.findAll('tbody tr')
    await rows[0]!.trigger('click')
    await flushPromises()
    await wrapper.get('[aria-label="账号详情"] .account-panel__actions button.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-danger').trigger('click')
    await flushPromises()
    expect(accountApi.setAccountActive).toHaveBeenCalledTimes(1)

    // A 的请求在途时切到 B，随后 A 的请求以带 A 编号的结果未知返回。
    await rows[1]!.trigger('click')
    await flushPromises()
    const panel = wrapper.get('[aria-label="账号详情"]')
    expect(panel.text()).toContain('bob')
    rejectA(new ApiError({ message: '提交结果未知', action: 'verify', errorType: 'OutcomeUnknown', requestId: null, recordId: A.id }, 503))
    await flushPromises()
    expect(panel.text()).not.toContain('结果待核实')
    expect(panel.text()).not.toContain('重新提交')
    expect(accountApi.setAccountActive).toHaveBeenCalledTimes(1)
    // 卸载的 A 面板照常按自己的编号核实。
    expect(accountApi.getAccount).toHaveBeenCalledWith('12', expect.anything())
  })

  it('先打开自己的账号再切到 B，停用 B 后不登出', async () => {
    const SELF: AccountView = { id: '4', username: 'me', role: 'admin', isActive: true, memberId: null, coachId: null }
    const OTHER: AccountView = { id: '12', username: 'alice', role: 'member', isActive: true, memberId: '34', coachId: null }
    const { wrapper, router, accountApi, clearSession } = await mountList('/admin/accounts', vi.fn().mockResolvedValue(reply([SELF, OTHER])))
    vi.mocked(accountApi.getAccount).mockImplementation(id => Promise.resolve(id === '4' ? SELF : OTHER))
    vi.mocked(accountApi.setAccountActive).mockResolvedValue({ ...OTHER, isActive: false })
    const rows = wrapper.findAll('tbody tr')
    await rows[0]!.trigger('click')
    await flushPromises()
    expect(wrapper.get('[aria-label="账号详情"]').text()).toContain('me')
    await rows[1]!.trigger('click')
    await flushPromises()
    const panel = wrapper.get('[aria-label="账号详情"]')
    expect(panel.text()).toContain('alice')

    await panel.get('.account-panel__actions button.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-danger').trigger('click')
    await flushPromises()
    expect(accountApi.setAccountActive).toHaveBeenCalledWith('12', false)
    expect(clearSession).not.toHaveBeenCalled()
    expect(router.currentRoute.value.path).toBe('/admin/accounts')
  })

  it('窄屏下详情面板动作按钮为触控高度、账号表格的用户名格允许折行', () => {
    // jsdom 不计算媒体查询里的布局，按 styles.css 文本断言规则存在（口径同 design-tokens 对窄屏表头的检查）。
    const styles = readFileSync(join(process.cwd(), 'src/app/styles.css'), 'utf8')
    const accountsSection = styles.split('/* ===== 账号管理 ===== */')[1]!
    const narrow = accountsSection.split('@media (max-width: 719px)')[1]!
    expect(narrow).toMatch(/\.account-panel__actions \.btn\s*\{[^}]*min-height:\s*var\(--ctl-h\)/)
    // 折行规则限定在账号表格（account-table），不影响会员页的同名列。
    expect(narrow).toMatch(/\.account-table td\.c-name\s*\{[^}]*white-space:\s*normal[^}]*overflow-wrap:\s*anywhere/)
    const table = readFileSync(join(process.cwd(), 'src/features/accounts/components/AccountTable.vue'), 'utf8')
    expect(table).toContain('class="data data--row-click account-table"')
  })

  it('账号表格带行点击修饰类，行显示手形光标', async () => {
    const { wrapper } = await mountList('/admin/accounts')
    expect(wrapper.get('table.account-table').classes()).toContain('data--row-click')
  })

  it('空状态里的「清除筛选」也清掉输入框里的关键字草稿', async () => {
    // 只按状态筛选得到空结果。
    const listAccounts = vi.fn().mockResolvedValue(reply([], 0))
    const { wrapper, router } = await mountList('/admin/accounts?isActive=false', listAccounts)
    expect(wrapper.text()).toContain('没有找到匹配的账号')

    // 在输入框里输入 alice 但不提交，点空状态里的「清除筛选」。
    const keyword = wrapper.get('input[aria-label="用户名"]')
    await keyword.setValue('alice')
    await wrapper.get('.state button').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect((keyword.element as HTMLInputElement).value).toBe('')

    // 之后再点状态分段：发出的请求不带刚才的草稿。
    await wrapper.findAll('.seg button')[1]!.trigger('click')
    await flushPromises()
    expect(listAccounts).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, isActive: true }, expect.any(AbortSignal))
  })

  it('输入关键字未提交时点状态分段只写状态，草稿保留到点「搜索」', async () => {
    const { wrapper, router, listAccounts } = await mountList('/admin/accounts')
    // 输入 alice 但不提交，点「停用」：地址栏与请求只带状态，输入框里的草稿保留。
    await wrapper.get('input[aria-label="用户名"]').setValue('alice')
    await wrapper.findAll('.seg button')[2]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ isActive: 'false' })
    expect(listAccounts).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, isActive: false }, expect.any(AbortSignal))
    expect((wrapper.get('input[aria-label="用户名"]').element as HTMLInputElement).value).toBe('alice')

    // 点「搜索」时草稿才生效：地址栏与请求同时带关键字与状态。
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ keyword: 'alice', isActive: 'false' })
    expect(listAccounts).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, keyword: 'alice', isActive: false }, expect.any(AbortSignal))
  })

  it('表格不在时收起详情面板把焦点移到「新建账号」', async () => {
    // 焦点断言要求元素挂在文档里：未连接的元素 focus 是 no-op，activeElement 不会变。
    const host = document.createElement('div')
    document.body.appendChild(host)
    try {
      const listAccounts = vi.fn()
        .mockResolvedValueOnce(reply([ALICE, BOB, CAROL]))
        .mockResolvedValueOnce(reply([], 0))
      const harness = await mountList('/admin/accounts', listAccounts, undefined, host)
      const { wrapper } = harness
      vi.mocked(harness.accountApi.getAccount).mockResolvedValue(ALICE)
      await wrapper.findAll('tbody tr')[0]!.trigger('click')
      await flushPromises()
      expect(wrapper.find('[aria-label="账号详情"]').exists()).toBe(true)

      // 打开详情后把列表筛到无结果：空状态分支撤掉表格，收起面板时行与表格都不在。
      await go(wrapper, '/admin/accounts?keyword=zzz')
      expect(wrapper.find('tbody').exists()).toBe(false)
      await wrapper.get('.account-panel__actions .btn-quiet').trigger('click')
      await flushPromises()
      expect(wrapper.find('[aria-label="账号详情"]').exists()).toBe(false)
      expect(document.activeElement).toBe(wrapper.get('.filters .btns button:last-child').element)
    } finally {
      document.body.removeChild(host)
    }
  })

  it('触发行不在文档里而表格还在时收起详情面板：表格滚回视口内，焦点落在表格上', async () => {
    // 焦点断言要求元素挂在文档里：未连接的元素 focus 是 no-op，activeElement 不会变。
    const host = document.createElement('div')
    document.body.appendChild(host)
    try {
      const listAccounts = vi.fn()
        .mockResolvedValueOnce(reply([ALICE, BOB, CAROL]))
        .mockResolvedValueOnce(reply([CAROL]))
      const harness = await mountList('/admin/accounts', listAccounts, undefined, host)
      const { wrapper } = harness
      vi.mocked(harness.accountApi.getAccount).mockResolvedValue(ALICE)
      await wrapper.findAll('tbody tr')[0]!.trigger('click')
      await flushPromises()
      expect(wrapper.find('[aria-label="账号详情"]').exists()).toBe(true)

      // 打开详情后把列表筛到只剩别的账号：触发行不在文档里，表格还在。页面没有顶栏元素，表格整个在视口下方。
      await go(wrapper, '/admin/accounts?keyword=carol')
      await flushPromises()
      expect(wrapper.findAll('tbody tr')).toHaveLength(1)
      const table = wrapper.get('table.account-table').element
      table.getBoundingClientRect = () => ({ top: window.innerHeight + 100, bottom: window.innerHeight + 400 } as DOMRect)
      // jsdom 也没有实现窗口滚动：打桩后断言调用。
      const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
      await wrapper.get('.account-panel__actions .btn-quiet').trigger('click')
      await flushPromises()
      expect(wrapper.find('[aria-label="账号详情"]').exists()).toBe(false)
      expect(scrollTo).toHaveBeenCalledOnce()
      expect(document.activeElement).toBe(table)
    } finally {
      document.body.removeChild(host)
    }
  })

  it('新建面板关闭后焦点回到筛选条上的「新建账号」', async () => {
    // 焦点断言要求元素挂在文档里：未连接的元素 focus 是 no-op，activeElement 不会变。
    const host = document.createElement('div')
    document.body.appendChild(host)
    try {
      const created: AccountView = { id: '99', username: 'new_user', role: 'member', isActive: true, memberId: null, coachId: null }
      const harness = await mountList('/admin/accounts', vi.fn().mockResolvedValue(reply([ALICE, BOB, CAROL])), undefined, host)
      const { wrapper } = harness
      vi.mocked(harness.accountApi.createAccount).mockResolvedValue(created)
      const createButton = wrapper.get('.filters .btns button:last-child')

      // 填写表单后点「取消」：面板关闭，焦点回到筛选条上的「新建账号」。
      await createButton.trigger('click')
      await flushPromises()
      const form = wrapper.get('form[aria-label="新建账号"]')
      await form.get('input[name="username"]').setValue('new_user')
      await form.get('.form__actions .btn-secondary').trigger('click')
      await flushPromises()
      expect(wrapper.find('form[aria-label="新建账号"]').exists()).toBe(false)
      expect(document.activeElement).toBe(createButton.element)

      // 创建成功后从结果面板点「完成」：同样回到「新建账号」。
      await createButton.trigger('click')
      await flushPromises()
      const again = wrapper.get('form[aria-label="新建账号"]')
      await again.get('input[name="username"]').setValue('new_user')
      await again.get('input[name="password"]').setValue('pw1234')
      await again.trigger('submit')
      await flushPromises()
      const result = wrapper.get('[aria-label="创建账号结果"]')
      await result.findAll('.form__actions button').find(button => button.text() === '完成')!.trigger('click')
      await flushPromises()
      expect(wrapper.find('[aria-label="创建账号结果"]').exists()).toBe(false)
      expect(document.activeElement).toBe(createButton.element)
    } finally {
      document.body.removeChild(host)
    }
  })

  it('分页与每页条数写回地址栏', async () => {
    const { wrapper, router, listAccounts } = await mountList('/admin/accounts?pageSize=50', vi.fn().mockResolvedValue(reply([ALICE, BOB], 128, 1, 50)))
    expect(wrapper.text()).toContain('共 128 个账号')
    await wrapper.findAll('.pages button').at(-1)!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ page: '2', pageSize: '50' })
    expect(listAccounts).toHaveBeenLastCalledWith({ page: 2, pageSize: 50 }, expect.any(AbortSignal))

    await wrapper.get('select').setValue('20')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect(listAccounts).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
  })
})
