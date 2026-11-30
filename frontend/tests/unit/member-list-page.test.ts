import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import MemberListPage from '../../src/features/members/pages/MemberListPage.vue'
import { appContextKey } from '../../src/app/context'
import { memberApiKey, type MemberApi, type MemberView } from '../../src/features/members/api'
import { ApiError } from '../../src/shared/api/errors'

const CREATED = '2026-10-19T02:00:00Z'
const RECEPTIONIST = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const ALICE: MemberView = { id: '9007199254740993', name: 'Alice', phone: '18212340014', status: 'active', archivedAt: null, createdAt: CREATED, updatedAt: CREATED }
const EVE: MemberView = { id: '14', name: 'Eve', phone: null, status: 'archived', archivedAt: CREATED, createdAt: CREATED, updatedAt: CREATED }
const BOB: MemberView = { id: '11', name: 'Bob', phone: '0591-8800', status: 'active', archivedAt: null, createdAt: CREATED, updatedAt: CREATED }

function reply(items: MemberView[], total = items.length, page = 1, pageSize = 20) {
  return { items, total, page, pageSize }
}

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  listMembers: ReturnType<typeof vi.fn>
}

async function mountList(url = '/front/members', listMembers = vi.fn().mockResolvedValue(reply([ALICE, EVE, BOB])), queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/front/members', component: MemberListPage },
      { path: '/admin/members', component: MemberListPage },
      { path: '/front/members/new', component: { template: '<div>建档页</div>' } },
      { path: '/front/members/:memberId', component: { template: '<div>详情 {{ $route.params.memberId }}</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  const wrapper = mount(MemberListPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [memberApiKey as symbol]: { listMembers, getMember: vi.fn() } as unknown as MemberApi,
        // 列表页从应用上下文取当前账号放进查询键。
        [appContextKey as symbol]: { auth: { actor: ref(RECEPTIONIST) }, fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, listMembers }
}

async function go(wrapper: VueWrapper, url: string): Promise<void> {
  await wrapper.vm.$router.replace(url)
  await flushPromises()
}

describe('会员列表页（模拟响应）', () => {
  it('首次加载先显示加载反馈，随后按编号、姓名、脱敏号码、状态和时间渲染每一行', async () => {
    let resolve!: (value: ReturnType<typeof reply>) => void
    const pending = new Promise<ReturnType<typeof reply>>(done => { resolve = done })
    const listMembers = vi.fn().mockReturnValue(pending)
    const { wrapper } = await mountList('/front/members', listMembers)
    expect(listMembers).toHaveBeenCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(wrapper.get('[role="status"]').text()).toBe('正在加载会员列表…')

    resolve(reply([ALICE, EVE, BOB]))
    await flushPromises()
    expect(wrapper.find('.loading').exists()).toBe(false)
    const rows = wrapper.findAll('tbody tr').map(row => row.text())
    expect(rows[0]).toMatch(/^9007199254740993Alice182\*{4}0014有效/)
    expect(rows[1]).toMatch(/^14Eve—已归档/)
    expect(rows[2]).toContain('****')
    expect(rows[2]).not.toContain('0591')
    expect(wrapper.text()).toContain('共 3 位会员')
    expect(wrapper.text()).toContain('时间按浏览器时区显示。')
  })

  it('按姓名搜索写入地址栏并回到第一页，请求只带填写了的筛选项', async () => {
    const { wrapper, router, listMembers } = await mountList('/front/members?page=3')
    expect(listMembers).toHaveBeenLastCalledWith({ page: 3, pageSize: 20 }, expect.any(AbortSignal))
    await wrapper.get('input[aria-label="姓名"]').setValue('  ali ')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ keyword: 'ali' })
    expect(listMembers).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, keyword: 'ali' }, expect.any(AbortSignal))
    expect(wrapper.get('.btn-quiet').text()).toBe('清除筛选')
  })

  it('状态分段立即生效，会员编号只保留数字且不合法时不提交', async () => {
    const { wrapper, router, listMembers } = await mountList('/front/members?memberId=12&status=active')
    expect(listMembers).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, memberId: '12', status: 'active' }, expect.any(AbortSignal))
    expect(wrapper.findAll('.seg button').map(button => [button.text(), button.attributes('aria-pressed')]))
      .toEqual([['全部', 'false'], ['有效', 'true'], ['已归档', 'false']])

    await wrapper.findAll('.seg button')[2]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ memberId: '12', status: 'archived' })
    expect(listMembers).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, memberId: '12', status: 'archived' }, expect.any(AbortSignal))

    const idInput = wrapper.get('input[aria-label="会员编号"]')
    await idInput.setValue('34a')
    expect((idInput.element as HTMLInputElement).value).toBe('34')
    await idInput.setValue('0')
    expect(wrapper.text()).toContain('会员编号应是不以 0 开头的正整数。')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ memberId: '12', status: 'archived' })
  })

  it('空库提示建档，筛选无结果时提供清除筛选并还原地址栏', async () => {
    const { wrapper, router } = await mountList('/front/members', vi.fn().mockResolvedValue(reply([], 0)))
    expect(wrapper.text()).toContain('还没有会员档案')
    expect(wrapper.get('.state a').text()).toBe('建档')
    expect(wrapper.get('.state a').attributes('href')).toBe('/front/members/new')

    await go(wrapper, '/front/members?keyword=zzz&page=2')
    expect(wrapper.text()).toContain('没有找到匹配的会员')
    await wrapper.get('.state button').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
  })

  it('清除筛选时一并清掉输入框里的草稿：只按状态筛选时，没提交的关键词不会留在输入框', async () => {
    const { wrapper, router } = await mountList('/front/members?status=active')
    await wrapper.get('input[aria-label="姓名"]').setValue('Bob')
    await wrapper.get('.filters .btn-quiet').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect((wrapper.get('input[aria-label="姓名"]').element as HTMLInputElement).value).toBe('')
    expect(wrapper.get('.board__cell--filter .board__text').text()).toBe('未筛选')
  })

  it('挂载时直接命中缓存的越界空页也回到第 1 页：守卫对初始值生效', async () => {
    // 两条列表路由共用查询键：管理员路由先在第 3 页缓存了一个空结果。
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const first = await mountList('/admin/members?page=3', vi.fn().mockResolvedValue(reply([], 0, 3, 20)), queryClient)
    first.wrapper.unmount()

    const { wrapper, router } = await mountList('/front/members?page=3', vi.fn().mockResolvedValue(reply([], 0, 3, 20)), queryClient)
    expect(router.currentRoute.value.query).toEqual({})
    expect(wrapper.text()).not.toContain('这一页没有会员记录')
  })

  it('地址栏页码超出范围时回到第 1 页，不停在空页上', async () => {
    const { wrapper, router, listMembers } = await mountList('/front/members?page=99', vi.fn().mockResolvedValue(reply([], 128, 99, 20)))
    expect(listMembers).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(router.currentRoute.value.query).toEqual({})
    expect(wrapper.text()).toContain('这一页没有会员记录')
    expect(wrapper.text()).not.toContain('还没有会员档案')
    // 回到第 1 页后即使仍为空也不再改写地址栏。
    expect(listMembers).toHaveBeenCalledTimes(2)
  })

  it('加载失败按恢复动作给出原因，重试重新请求', async () => {
    const listMembers = vi.fn()
      .mockResolvedValueOnce(reply([ALICE]))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockRejectedValueOnce(failure(403, '当前角色不能查询会员列表', 'PermissionDenied'))
    const { wrapper } = await mountList('/front/members', listMembers)
    await go(wrapper, '/front/members?page=2')
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('会员列表加载失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    // 翻页后的失败没有当前页的结果，用替换式的错误态：不保留上一页的表格，记分牌也撤掉。
    expect(wrapper.find('tbody').exists()).toBe(false)
    expect(wrapper.find('.board').exists()).toBe(false)
    expect(listMembers).toHaveBeenCalledTimes(2)

    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('当前角色不能查询会员列表')
    expect(listMembers).toHaveBeenCalledTimes(3)
  })

  it('首次加载成功后后台刷新失败：保留表格与分页，上方显示刷新失败与重试，重试成功后撤掉', async () => {
    const listMembers = vi.fn()
      .mockResolvedValueOnce(reply([ALICE, EVE, BOB]))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(reply([ALICE, EVE, BOB]))
    const { wrapper, queryClient } = await mountList('/front/members', listMembers)
    expect(wrapper.findAll('tbody tr')).toHaveLength(3)

    await queryClient.refetchQueries({ queryKey: ['members'] })
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('会员列表刷新失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    // 记分牌、表格与分页都保留。
    expect(wrapper.get('.board__big').text()).toBe('3')
    expect(wrapper.findAll('tbody tr')).toHaveLength(3)
    expect(wrapper.text()).toContain('共 3 位会员')

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.findAll('tbody tr')).toHaveLength(3)
    expect(listMembers).toHaveBeenCalledTimes(3)
  })

  it('筛选无结果后清除筛选：占位的空结果不当成空库，显示「正在更新」而不是「还没有会员档案」', async () => {
    let resolve!: (value: ReturnType<typeof reply>) => void
    const pending = new Promise<ReturnType<typeof reply>>(done => { resolve = done })
    const listMembers = vi.fn()
      .mockResolvedValueOnce(reply([], 0))
      .mockReturnValueOnce(pending)
    const { wrapper } = await mountList('/front/members?keyword=zzz', listMembers)
    expect(wrapper.text()).toContain('没有找到匹配的会员')

    await wrapper.get('.state button').trigger('click')
    await flushPromises()
    expect(listMembers).toHaveBeenCalledTimes(2)
    expect(wrapper.find('.state').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('还没有会员档案')
    expect(wrapper.get('.updating').text()).toBe('正在更新…')
    // 占位期间记分牌不拿上一查询的总数（0）和清除后的「未筛选」并排显示，先给骨架条。
    expect(wrapper.findAll('.board .skeleton')).toHaveLength(2)
    expect(wrapper.find('.board__big').exists()).toBe(false)
    expect(wrapper.get('.board__cell--filter .board__text').text()).toBe('未筛选')
    // 占位期间没有空状态卡，筛选条上的「建档」仍是本页唯一的主按钮。
    expect(wrapper.findAll('.btn-primary')).toHaveLength(1)
    expect(wrapper.get('.filters .btn-primary').text()).toBe('建档')

    resolve(reply([ALICE, EVE, BOB]))
    await flushPromises()
    expect(wrapper.findAll('tbody tr')).toHaveLength(3)
    expect(wrapper.find('.updating').exists()).toBe(false)
    expect(wrapper.find('.board .skeleton').exists()).toBe(false)
    expect(wrapper.get('.board__big').text()).toBe('3')
  })

  it('页码越界守卫只对当前查询的完整结果生效：占位的空结果不会把页码改写', async () => {
    let resolve!: (value: ReturnType<typeof reply>) => void
    const pending = new Promise<ReturnType<typeof reply>>(done => { resolve = done })
    const listMembers = vi.fn()
      .mockResolvedValueOnce(reply([], 0))
      .mockReturnValueOnce(pending)
      .mockResolvedValueOnce(reply([ALICE]))
    const { wrapper, router } = await mountList('/front/members?keyword=zzz', listMembers)
    expect(wrapper.text()).toContain('没有找到匹配的会员')

    // 退到没有缓存的第 3 页：请求挂起期间拿到的占位还是上面那个空结果，不能据此判定越界。
    await go(wrapper, '/front/members?page=3')
    expect(router.currentRoute.value.query).toEqual({ page: '3' })
    expect(wrapper.text()).not.toContain('这一页没有会员记录')
    expect(wrapper.text()).not.toContain('还没有会员档案')

    resolve(reply([], 0, 3, 20))
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect(listMembers).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    // 回到第 1 页后按第 1 页的结果渲染。
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
  })

  it('分页与每页条数写回地址栏；点击行或姓名进入会员详情', async () => {
    const { wrapper, router, listMembers } = await mountList('/front/members?pageSize=50', vi.fn().mockResolvedValue(reply([ALICE, BOB], 128, 1, 50)))
    expect(listMembers).toHaveBeenLastCalledWith({ page: 1, pageSize: 50 }, expect.any(AbortSignal))
    expect(wrapper.text()).toContain('共 128 位会员')
    expect(wrapper.findAll('.pages button').map(button => button.text())).toEqual(['上一页', '1', '2', '3', '下一页'])
    expect(wrapper.findAll('.pages button')[0].attributes('disabled')).toBeDefined()

    await wrapper.findAll('.pages button').at(-1)!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ page: '2', pageSize: '50' })
    expect(listMembers).toHaveBeenLastCalledWith({ page: 2, pageSize: 50 }, expect.any(AbortSignal))

    await wrapper.get('select').setValue('20')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect(listMembers).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))

    await wrapper.get('tbody tr').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/front/members/9007199254740993')
    expect(wrapper.get('.name').attributes('href')).toBe('/front/members/9007199254740993')
  })
})
