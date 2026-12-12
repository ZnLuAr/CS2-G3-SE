import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import MemberDetailPage from '../../src/features/members/pages/MemberDetailPage.vue'
import { appContextKey } from '../../src/app/context'
import { memberApiKey, type MemberApi, type MemberView } from '../../src/features/members/api'
import { entitlementApiKey, type EntitlementApi, type GymMembershipView } from '../../src/features/products/entitlements/api'
import { clearMemberSaved, markMemberSaved, takeMemberSaved } from '../../src/features/members/savedNotice'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor } from '../../src/shared/api/types'
import { formatDateTime } from '../../src/shared/format'

// 单元测试固定在 UTC+8 运行（vitest.config.ts 的 test.env.TZ），建档日期的断言按这个时区写；键值里的时间直接用 formatDateTime 作期望值。
const CREATED = '2026-10-19T12:00:00Z'
const UPDATED = '2026-10-26T12:00:00Z'
const ARCHIVED = '2026-11-01T12:00:00Z'
const RECEPTIONIST: Actor = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const MEMBER: Actor = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const ALICE: MemberView = { id: '1043', name: '林晓棠', phone: '13900000002', status: 'active', archivedAt: null, createdAt: CREATED, updatedAt: UPDATED }
const EVE: MemberView = { id: '14', name: 'Eve', phone: null, status: 'archived', archivedAt: ARCHIVED, createdAt: CREATED, updatedAt: UPDATED }

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  getMember: ReturnType<typeof vi.fn>
  getGymMembership: ReturnType<typeof vi.fn>
}

/** 资格摘要的默认应答：生效中，两个可用来源。 */
const MEMBERSHIP_OK: GymMembershipView = { memberId: '1043', businessDate: '2026-12-09', isMember: true, eligibleCardIds: ['31', '32'] }

async function mountDetail(url: string, actor: Actor, getMember = vi.fn().mockResolvedValue(ALICE), getGymMembership = vi.fn().mockResolvedValue(MEMBERSHIP_OK)): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/front/members/:memberId', component: MemberDetailPage },
      { path: '/profile', component: MemberDetailPage },
      { path: '/front/members/:memberId/edit', component: { template: '<div>编辑 {{ $route.params.memberId }}</div>' } },
      { path: '/front/members', component: { template: '<div>会员列表</div>' } },
      { path: '/admin/members', component: { template: '<div>会员管理</div>' } },
      { path: '/sessions', component: { template: '<div>首页</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount(MemberDetailPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [memberApiKey as symbol]: { listMembers: vi.fn(), getMember } as unknown as MemberApi,
        [entitlementApiKey as symbol]: {
          listGymCards: vi.fn(), getGymCard: vi.fn(), voidGymCard: vi.fn(),
          listPackages: vi.fn(), getPackage: vi.fn(), voidPackage: vi.fn(), getGymMembership,
        } as unknown as EntitlementApi,
        // 详情页从应用上下文取账号放进查询键、取角色决定显示哪些入口；Pinia store 读出来就是解包后的值，这里用 reactive 对齐。
        [appContextKey as symbol]: { auth: reactive({ actor }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, getMember, getGymMembership }
}

describe('会员详情页（模拟响应）', () => {
  it('首次加载先显示加载反馈，随后渲染会员卡与键值：完整号码、状态与时间，有效会员没有归档时间', async () => {
    let resolve!: (value: MemberView) => void
    const pending = new Promise<MemberView>(done => { resolve = done })
    const getMember = vi.fn().mockReturnValue(pending)
    const { wrapper } = await mountDetail('/front/members/1043', RECEPTIONIST, getMember)
    expect(getMember).toHaveBeenCalledWith('1043', expect.any(AbortSignal))
    expect(wrapper.get('[role="status"]').text()).toBe('正在加载会员资料…')

    resolve(ALICE)
    await flushPromises()
    expect(wrapper.find('.loading').exists()).toBe(false)
    const card = wrapper.get('.member-card')
    expect(card.get('.member-card__num').text()).toBe('1043')
    expect(card.get('.member-card__name').text()).toBe('林晓棠')
    expect(card.get('.member-card__since').text()).toBe('建档于 2026-10-19')
    expect(card.get('.badge').text()).toBe('有效')
    expect(card.get('.member-card__barcode').attributes('aria-hidden')).toBe('true')

    expect(wrapper.findAll('dl.kv dt').map(dt => dt.text())).toEqual(['联系方式', '状态', '建档时间', '更新时间'])
    expect(wrapper.findAll('dl.kv dd').map(dd => dd.text()))
      .toEqual(['13900000002', '有效', formatDateTime(CREATED), formatDateTime(UPDATED)])
    expect(wrapper.text()).toContain('时间按浏览器时区显示。')

    // 关联业务八行：权益两行是链接，其余六行仍是占位；页面标题由顶栏渲染，页面里没有 h1。
    expect(wrapper.get('.section-title').text()).toBe('关联业务')
    expect(wrapper.findAll('.related__row')).toHaveLength(8)
    expect(wrapper.findAll('.related__todo').map(item => item.text())).toEqual(Array(6).fill('相关功能未实现'))
    expect(wrapper.findAll('.related a').map(link => [link.text(), link.attributes('href')])).toEqual([
      ['查看', '/entitlements/cards?memberId=1043'],
      ['查看', '/entitlements/packages?memberId=1043'],
    ])
    // 资格摘要是关联业务上方的一行数据摘要；容器是带无障碍名称的 section（分组），读屏能按名称定位这块。
    expect(wrapper.get('section[aria-label="健身资格"]').text()).toContain('健身资格：生效中（可用来源 2 张）')
    // 状态词与张数各有强调层级：状态用 strong（字重 500 在样式里）、张数用等宽数字；与摘要的间距同样只在样式里。
    expect(wrapper.get('.entitlement-summary strong').text()).toBe('生效中')
    expect(wrapper.get('.entitlement-summary .num').text()).toBe('2')
    expect(wrapper.findAll('h1')).toHaveLength(0)
  })

  it('未填写联系方式显示破折号；已归档会员多出归档时间', async () => {
    const { wrapper } = await mountDetail('/front/members/14', RECEPTIONIST, vi.fn().mockResolvedValue(EVE))
    expect(wrapper.findAll('dl.kv dt').map(dt => dt.text())).toEqual(['联系方式', '状态', '建档时间', '更新时间', '归档时间'])
    expect(wrapper.findAll('dl.kv dd').map(dd => dd.text()))
      .toEqual(['—', '已归档', formatDateTime(CREATED), formatDateTime(UPDATED), formatDateTime(ARCHIVED)])
    expect(wrapper.get('.member-card .badge').text()).toBe('已归档')
  })

  it('404 显示「没有找到这名会员」，不带重试，前台和管理员各回自己的会员列表', async () => {
    const notFound = () => vi.fn().mockRejectedValue(failure(404, '会员不存在', 'NotFoundError'))
    const front = await mountDetail('/front/members/999', RECEPTIONIST, notFound())
    const alert = front.wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('没有找到这名会员')
    expect(alert.text()).toContain('这名会员的档案不存在，或当前账号无法查看。')
    expect(alert.find('button').exists()).toBe(false)
    expect(alert.get('a').text()).toBe('返回会员列表')
    // 状态卡已经带了返回动作，页面顶部不再重复一个同名链接。
    expect(front.wrapper.find('.back').exists()).toBe(false)
    await alert.get('a').trigger('click')
    await flushPromises()
    expect(front.router.currentRoute.value.path).toBe('/front/members')
    expect(front.getMember).toHaveBeenCalledTimes(1)

    const admin = await mountDetail('/front/members/999', ADMIN, notFound())
    expect(admin.wrapper.get('[role="alert"] a').attributes('href')).toBe('/admin/members')
    // 管理员从 /admin/members 进详情，成功态顶部链接回到那张列表。
    const { wrapper } = await mountDetail('/front/members/1043', ADMIN)
    expect(wrapper.get('.back').text()).toBe('返回会员列表')
    expect(wrapper.get('.back').attributes('href')).toBe('/admin/members')
  })

  it('403 与网络错误按恢复动作给出原因，重试重新请求直到成功', async () => {
    const getMember = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockRejectedValueOnce(failure(403, '当前角色不能查询会员资料', 'PermissionDenied'))
      .mockResolvedValueOnce(ALICE)
    const { wrapper } = await mountDetail('/front/members/1043', RECEPTIONIST, getMember)
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('会员资料加载失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    expect(alert.get('button').text()).toBe('重试')
    expect(alert.find('a').exists()).toBe(false)

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('当前角色不能查询会员资料')
    expect(getMember).toHaveBeenCalledTimes(2)

    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.get('.member-card__name').text()).toBe('林晓棠')
    expect(getMember).toHaveBeenCalledTimes(3)
  })

  it('首次加载返回缺 name 的 2xx 响应体（{ id: "1043" }）：按「会员资料加载失败」处理而不是「没有找到这名会员」，畸形对象不进查询缓存，重试拿到合法档案后正常显示', async () => {
    const getMember = vi.fn()
      .mockResolvedValueOnce({ id: '1043' })
      .mockResolvedValueOnce(ALICE)
    const { wrapper, queryClient } = await mountDetail('/front/members/1043', RECEPTIONIST, getMember)
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('会员资料加载失败')
    expect(alert.text()).not.toContain('没有找到这名会员')
    expect(alert.text()).toContain('服务返回的会员资料格式不正确。')
    expect(alert.get('button').text()).toBe('重试')
    // 修改资料页共用这个查询键载入原值，缺 name 的畸形对象不能写进缓存流进表单。
    expect(queryClient.getQueryData(['member', '3', '1043'])).toBeUndefined()

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(getMember).toHaveBeenCalledTimes(2)
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.get('.member-card__name').text()).toBe('林晓棠')
  })

  it('首次加载成功后后台刷新失败：保留会员卡与键值，上方显示刷新失败与重试，重试成功后撤掉', async () => {
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(ALICE)
    const { wrapper, queryClient } = await mountDetail('/front/members/1043', RECEPTIONIST, getMember)
    expect(wrapper.get('.member-card__name').text()).toBe('林晓棠')

    await queryClient.refetchQueries({ queryKey: ['member'] })
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('会员资料刷新失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    expect(alert.get('button').text()).toBe('重试')
    // 已加载的资料、返回链接与「修改资料」都保留，刷新失败的提示不是替换式错误态。
    expect(wrapper.get('.member-card__name').text()).toBe('林晓棠')
    expect(wrapper.findAll('dl.kv dd').map(dd => dd.text()))
      .toEqual(['13900000002', '有效', formatDateTime(CREATED), formatDateTime(UPDATED)])
    expect(wrapper.get('.back').text()).toBe('返回会员列表')
    expect(wrapper.findAll('.btn-primary')).toHaveLength(1)

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.get('.member-card__name').text()).toBe('林晓棠')
    expect(getMember).toHaveBeenCalledTimes(3)
  })

  it('刷新时后端改回 404：档案已不可见，按「没有找到这名会员」处理，不再保留旧资料', async () => {
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockRejectedValueOnce(failure(404, '会员不存在', 'NotFoundError'))
    const { wrapper, queryClient } = await mountDetail('/front/members/1043', RECEPTIONIST, getMember)
    expect(wrapper.get('.member-card__name').text()).toBe('林晓棠')

    await queryClient.refetchQueries({ queryKey: ['member'] })
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('没有找到这名会员')
    expect(alert.find('button').exists()).toBe(false)
    expect(wrapper.find('.member-card').exists()).toBe(false)
  })

  it('地址栏编号不是规范十进制数字时不发请求，提示编号格式并可返回会员列表', async () => {
    for (const id of ['abc', '012', '1.5', '9223372036854775808']) {
      const { wrapper, getMember } = await mountDetail(`/front/members/${id}`, RECEPTIONIST)
      expect(getMember, id).not.toHaveBeenCalled()
      const alert = wrapper.get('[role="alert"]')
      expect(alert.text()).toContain('没有找到这名会员')
      expect(alert.text()).toContain('会员编号应是不以 0 开头的正整数')
      expect(alert.get('a').text()).toBe('返回会员列表')
      expect(wrapper.find('.loading').exists()).toBe(false)
    }
  })

  it('会员在 /profile 只查账号关联的本人档案，没有修改资料和返回列表入口', async () => {
    const { wrapper, getMember } = await mountDetail('/profile', MEMBER, vi.fn().mockResolvedValue({ ...ALICE, id: '12' }))
    expect(getMember).toHaveBeenCalledWith('12', expect.any(AbortSignal))
    expect(wrapper.get('.member-card__num').text()).toBe('12')
    expect(wrapper.get('.member-card__name').text()).toBe('林晓棠')
    expect(wrapper.find('.btn-primary').exists()).toBe(false)
    expect(wrapper.find('.back').exists()).toBe(false)
    expect(wrapper.findAll('.related__row')).toHaveLength(8)
  })

  it('会员本人的权益入口不带 memberId：查的就是本人；资格摘要按账号关联档案查询', async () => {
    const { wrapper, getGymMembership } = await mountDetail('/profile', MEMBER, vi.fn().mockResolvedValue({ ...ALICE, id: '12' }),
      vi.fn().mockResolvedValue({ ...MEMBERSHIP_OK, memberId: '12', isMember: false, eligibleCardIds: [] }))
    expect(getGymMembership).toHaveBeenCalledWith('12', undefined, expect.any(AbortSignal))
    expect(wrapper.findAll('.related a').map(link => link.attributes('href')))
      .toEqual(['/entitlements/cards', '/entitlements/packages'])
    // is_member=false 是正常态不是错误：摘要显示「无」。
    expect(wrapper.get('.entitlement-summary').text()).toContain('健身资格：无')
  })

  it('资格摘要加载失败只降级为一行小字，不阻塞页面其余内容', async () => {
    const { wrapper } = await mountDetail('/front/members/1043', RECEPTIONIST, vi.fn().mockResolvedValue(ALICE),
      vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'StorageError', 'exit')))
    expect(wrapper.get('.entitlement-summary').text()).toContain('资格加载失败')
    // 会员资料、权益入口与占位行都不受影响。
    expect(wrapper.get('.member-card__name').text()).toBe('林晓棠')
    expect(wrapper.findAll('.related a')).toHaveLength(2)
  })

  it('资格接口返回 2xx 但形状不合合同时按读取失败显示，可稍后重查', async () => {
    const { wrapper } = await mountDetail('/front/members/1043', RECEPTIONIST, vi.fn().mockResolvedValue(ALICE),
      vi.fn().mockResolvedValue({ memberId: '1043', businessDate: '2026/12/09', isMember: true, eligibleCardIds: ['31'] }))
    expect(wrapper.get('.entitlement-summary').text()).toContain('资格加载失败')
    // 档案区照常渲染，不被摘要的读取失败牵连。
    expect(wrapper.get('.member-card__name').text()).toBe('林晓棠')
  })

  it('会员账号没有关联档案时不发请求，给出返回首页', async () => {
    const { wrapper, getMember } = await mountDetail('/profile', { ...MEMBER, memberId: null })
    expect(getMember).not.toHaveBeenCalled()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('当前账号尚未关联会员档案。')
    expect(alert.get('a').text()).toBe('返回首页')
    await alert.get('a').trigger('click')
    await flushPromises()
    expect(wrapper.vm.$router.currentRoute.value.path).toBe('/sessions')
  })

  it('前台点击「修改资料」进入编辑路径，它是本页唯一的主按钮', async () => {
    const { wrapper, router } = await mountDetail('/front/members/1043', RECEPTIONIST)
    expect(wrapper.findAll('.btn-primary')).toHaveLength(1)
    const edit = wrapper.get('.btn-primary')
    expect(edit.text()).toBe('修改资料')
    expect(edit.attributes('href')).toBe('/front/members/1043/edit')
    expect(wrapper.get('.back').text()).toBe('返回会员列表')
    await edit.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/front/members/1043/edit')
  })

  // 「资料已保存」标记只存在模块内存里，测试之间也不会自动清空：留下标记的用例要在结尾把它读掉。
  it('clearMemberSaved 只认留下标记时的凭证：自己的凭证清掉自己的标记；之后又一次保存（同一会员或另一名会员）留下新标记后，旧凭证清不掉它', () => {
    const mark = markMemberSaved('1043')
    clearMemberSaved(mark)
    expect(takeMemberSaved('1043')).toBe(false)

    const stale = markMemberSaved('1043')
    markMemberSaved('1043')
    clearMemberSaved(stale)
    expect(takeMemberSaved('1043')).toBe(true)

    const other = markMemberSaved('1043')
    markMemberSaved('14')
    clearMemberSaved(other)
    expect(takeMemberSaved('14')).toBe(true)
  })

  it('标记被详情页读掉后，再有一次保存留下新标记：读掉之前拿到的凭证清不掉新标记', () => {
    const mark = markMemberSaved('1043')
    expect(takeMemberSaved('1043')).toBe(true)
    markMemberSaved('1043')
    clearMemberSaved(mark)
    expect(takeMemberSaved('1043')).toBe(true)
  })

  it('不是从修改资料页回来时不显示「资料已保存」', async () => {
    expect(takeMemberSaved('1043')).toBe(false)
    const { wrapper } = await mountDetail('/front/members/1043', RECEPTIONIST)
    expect(wrapper.find('.notice').exists()).toBe(false)
    expect(wrapper.get('.member-card__name').text()).toBe('林晓棠')
  })

  it('修改资料页留下标记后进入详情显示一条 role="status" 的「资料已保存」，标记读一次即清，再次进入不再显示；标记属于别的会员时不显示', async () => {
    markMemberSaved('14')
    const other = await mountDetail('/front/members/1043', RECEPTIONIST)
    expect(other.wrapper.find('.notice').exists()).toBe(false)
    // 别人的标记没被这次进入读掉。
    expect(takeMemberSaved('14')).toBe(true)

    markMemberSaved('1043')
    const saved = await mountDetail('/front/members/1043', RECEPTIONIST)
    const notice = saved.wrapper.get('.notice--ok')
    expect(notice.attributes('role')).toBe('status')
    expect(notice.text()).toBe('资料已保存')
    expect(saved.wrapper.findAll('.notice')).toHaveLength(1)
    expect(saved.wrapper.get('.member-card__name').text()).toBe('林晓棠')
    expect(saved.wrapper.findAll('.btn-primary')).toHaveLength(1)

    const again = await mountDetail('/front/members/1043', RECEPTIONIST)
    expect(again.wrapper.find('.notice').exists()).toBe(false)
  })
})
