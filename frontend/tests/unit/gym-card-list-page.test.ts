import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import GymCardListPage from '../../src/features/products/entitlements/pages/GymCardListPage.vue'
import EntitlementFilters from '../../src/features/products/entitlements/components/EntitlementFilters.vue'
import { appContextKey } from '../../src/app/context'
import { entitlementApiKey, type EntitlementApi, type GymCardView } from '../../src/features/products/entitlements/api'
import { memberApiKey, type MemberApi, type MemberView } from '../../src/features/members/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor, Page } from '../../src/shared/api/types'

const STAMP = '2026-11-01T02:00:00Z'
const MEMBER: Actor = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const ADMIN: Actor = { accountId: '1', role: 'admin', memberId: null, coachId: null }
const SCOPED_MEMBER: MemberView = { id: '12', name: '张三', phone: '13800000000', status: 'active', archivedAt: null, createdAt: STAMP, updatedAt: STAMP }

const DURATION: GymCardView = {
  kind: 'duration', id: '31', memberId: '12', productId: '5', name: '标准年卡',
  validDays: 365, startPolicy: 'immediate', validFrom: '2026-11-01', validUntil: '2027-10-31',
  status: 'active', origin: { originKind: 'purchase', saleOrderId: '88', saleItemId: '101' },
  createdAt: STAMP, updatedAt: STAMP,
}
const VISIT: GymCardView = {
  kind: 'visit', id: '32', memberId: '12', productId: '6', name: '30 次卡',
  totalEntries: 30, remainingEntries: 27, status: 'active',
  origin: { originKind: 'purchase', saleOrderId: '89', saleItemId: '103' },
  createdAt: STAMP, updatedAt: STAMP,
}
const GIFTED: GymCardView = {
  kind: 'duration', id: '33', memberId: '12', productId: '5', name: '赠送月卡',
  validDays: 30, startPolicy: 'append', validFrom: '2027-11-01', validUntil: '2027-11-30',
  status: 'void', origin: { originKind: 'gift', giftGrantId: '15', triggerSaleOrderId: '88', triggerSaleItemId: '102', giftRuleId: '3' },
  createdAt: STAMP, updatedAt: STAMP,
}

function reply(items: GymCardView[], total = items.length, page = 1, pageSize = 20): Page<GymCardView> {
  return { items, total, page, pageSize }
}

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  listGymCards: ReturnType<typeof vi.fn>
  getMember: ReturnType<typeof vi.fn>
  listMembers: ReturnType<typeof vi.fn>
}

async function mountList(
  url = '/entitlements/cards',
  actor: Actor = MEMBER,
  listGymCards: ReturnType<typeof vi.fn> = vi.fn().mockResolvedValue(reply([DURATION, VISIT])),
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/entitlements/cards', component: GymCardListPage },
      { path: '/entitlements/cards/:cardId', component: { template: '<div>详情 {{ $route.params.cardId }}</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  const getMember = vi.fn().mockResolvedValue(SCOPED_MEMBER)
  const listMembers = vi.fn().mockResolvedValue({ items: [SCOPED_MEMBER], total: 1, page: 1, pageSize: 10 })
  const wrapper = mount(GymCardListPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [entitlementApiKey as symbol]: {
          listGymCards, getGymCard: vi.fn(), voidGymCard: vi.fn(),
          listPackages: vi.fn(), getPackage: vi.fn(), voidPackage: vi.fn(), getGymMembership: vi.fn(),
        } as unknown as EntitlementApi,
        [memberApiKey as symbol]: { listMembers, getMember } as unknown as MemberApi,
        // 应用上下文里 Pinia 的 store 会解包 actor；测试用 reactive 模拟同一形态。
        [appContextKey as symbol]: { auth: reactive({ actor }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, listGymCards, getMember, listMembers }
}

async function go(wrapper: VueWrapper, url: string): Promise<void> {
  await wrapper.vm.$router.replace(url)
  await flushPromises()
}

/** 三个分段组的按钮文字与按下态，按种类、状态、来源的顺序。 */
function segments(wrapper: VueWrapper) {
  return wrapper.findAll('.seg').map(group => group.findAll('button').map(button => [button.text(), button.attributes('aria-pressed')]))
}

describe('我的健身卡列表页（模拟响应）', () => {
  it('首次加载先显示加载反馈，随后按两个卡形渲染行内容与详情链接', async () => {
    let resolve!: (value: Page<GymCardView>) => void
    const pending = new Promise<Page<GymCardView>>(done => { resolve = done })
    const listGymCards = vi.fn().mockReturnValue(pending)
    const { wrapper } = await mountList('/entitlements/cards', MEMBER, listGymCards)
    // 会员视角不带 memberId：Service 按登录账号收敛到本人。
    expect(listGymCards).toHaveBeenCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(wrapper.get('[role="status"]').text()).toBe('正在加载我的健身卡…')
    // 筛选面板的称谓跟视角走：会员是「我的健身卡」。
    expect(wrapper.get('form.filters').attributes('aria-label')).toBe('筛选我的健身卡')

    resolve(reply([DURATION, VISIT]))
    await flushPromises()
    expect(wrapper.find('.loading').exists()).toBe(false)
    const rows = wrapper.findAll('tbody tr')
    expect(rows).toHaveLength(2)
    expect(rows[0]!.text()).toContain('标准年卡')
    expect(rows[0]!.text()).toContain('期限卡')
    expect(rows[0]!.text()).toContain('2026-11-01 ～ 2027-10-31')
    expect(rows[0]!.text()).toContain('购买')
    expect(rows[1]!.text()).toContain('30 次卡')
    expect(rows[1]!.text()).toContain('次卡')
    expect(rows[1]!.text()).toContain('27/30 次')
    expect(rows[0]!.get('.badge').text()).toBe('生效中')
    expect(wrapper.get('tbody .name').attributes('href')).toBe('/entitlements/cards/31')
    // 没有单独的「操作」列：名称链接与整行点击是仅有的两个详情入口。
    expect(wrapper.findAll('thead th').map(th => th.text())).toEqual(['名称', '种类', '有效期 / 剩余次数', '来源', '状态'])
    expect(wrapper.findAll('td.c-actions')).toHaveLength(0)
    expect(wrapper.findAll('tbody .btn-quiet')).toHaveLength(0)
    expect(wrapper.text()).toContain('共 2 张卡')
    expect(wrapper.text()).toContain('时间按浏览器时区显示。')
  })

  it('赠送来源与已作废状态照常渲染：来源按嵌套判别键分派', async () => {
    const { wrapper } = await mountList('/entitlements/cards', MEMBER, vi.fn().mockResolvedValue(reply([GIFTED])))
    const row = wrapper.get('tbody tr')
    expect(row.text()).toContain('赠送月卡')
    expect(row.text()).toContain('赠送')
    expect(row.get('.badge').text()).toBe('已作废')
  })

  it('种类、状态与来源分段点击立即生效：写回地址栏并回到第一页', async () => {
    const { wrapper, router, listGymCards } = await mountList('/entitlements/cards?page=3')
    expect(listGymCards).toHaveBeenLastCalledWith({ page: 3, pageSize: 20 }, expect.any(AbortSignal))

    await wrapper.findAll('.seg')[0]!.findAll('button')[2]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ kind: 'visit' })
    expect(listGymCards).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, kind: 'visit' }, expect.any(AbortSignal))

    await wrapper.findAll('.seg')[1]!.findAll('button')[2]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ kind: 'visit', status: 'void' })
    expect(listGymCards).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, kind: 'visit', status: 'void' }, expect.any(AbortSignal))

    await wrapper.findAll('.seg')[2]!.findAll('button')[2]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ kind: 'visit', status: 'void', originKind: 'gift' })
    expect(listGymCards).toHaveBeenLastCalledWith(
      { page: 1, pageSize: 20, kind: 'visit', status: 'void', originKind: 'gift' }, expect.any(AbortSignal),
    )
    // 分段按钮的按下态与地址栏一致。
    expect(segments(wrapper)).toEqual([
      [['全部种类', 'false'], ['期限卡', 'false'], ['次卡', 'true']],
      [['全部状态', 'false'], ['生效中', 'false'], ['已作废', 'true']],
      [['全部来源', 'false'], ['购买', 'false'], ['赠送', 'true']],
    ])
    // 筛选摘要进入记分牌。
    expect(wrapper.text()).toContain('种类：次卡')
    expect(wrapper.text()).toContain('状态：已作废')
    expect(wrapper.text()).toContain('来源：赠送')
  })

  it('日期条件点「查询」提交生效；清除筛选还原地址栏并清掉输入框草稿', async () => {
    const { wrapper, router, listGymCards } = await mountList('/entitlements/cards?kind=duration&status=active', MEMBER,
      vi.fn().mockResolvedValue(reply([])))
    await wrapper.get('#entitlement-filter-valid-on').setValue('2026-12-01')
    await wrapper.get('#entitlement-filter-expires-before').setValue('2027-01-01')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ kind: 'duration', status: 'active', validOn: '2026-12-01', expiresBefore: '2027-01-01' })
    expect(listGymCards).toHaveBeenLastCalledWith(
      { page: 1, pageSize: 20, kind: 'duration', status: 'active', validOn: '2026-12-01', expiresBefore: '2027-01-01' },
      expect.any(AbortSignal),
    )

    await wrapper.get('.filters .btn-quiet').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect(listGymCards).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect((wrapper.get('#entitlement-filter-valid-on').element as HTMLInputElement).value).toBe('')
  })

  it('填了日期草稿没点查询时点分段：只带地址栏里已生效的日期', async () => {
    const { wrapper, router, listGymCards } = await mountList('/entitlements/cards?validOn=2026-12-01', MEMBER,
      vi.fn().mockResolvedValue(reply([])))
    await wrapper.get('#entitlement-filter-valid-on').setValue('2026-12-05')
    await wrapper.get('#entitlement-filter-expires-before').setValue('2027-01-01')
    await wrapper.findAll('.seg')[0]!.findAll('button')[2]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ kind: 'visit', validOn: '2026-12-01' })
    expect(listGymCards).toHaveBeenLastCalledWith(
      { page: 1, pageSize: 20, kind: 'visit', validOn: '2026-12-01' }, expect.any(AbortSignal),
    )
    // 草稿留在输入框里，点「查询」才生效。
    expect((wrapper.get('#entitlement-filter-valid-on').element as HTMLInputElement).value).toBe('2026-12-05')
  })

  it('日期草稿不合法时分段点击照常生效', async () => {
    const { wrapper, router, listGymCards } = await mountList('/entitlements/cards', MEMBER,
      vi.fn().mockResolvedValue(reply([])))
    // jsdom 会把 date 输入框里的不合法日期清成空串，这里直接改组件里的草稿来构造该状态。
    const filters = wrapper.findComponent(EntitlementFilters)
    ;(filters.vm as unknown as { draftValidOn: string }).draftValidOn = '2026-02-30'
    await flushPromises()
    expect(wrapper.text()).toContain('请填写真实公历日期')
    await wrapper.findAll('.seg')[1]!.findAll('button')[2]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ status: 'void' })
    expect(listGymCards).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, status: 'void' }, expect.any(AbortSignal))
  })

  it('员工视角的加载与失败文案不带「我的」', async () => {
    let resolve!: (value: Page<GymCardView>) => void
    const pending = new Promise<Page<GymCardView>>(done => { resolve = done })
    const loading = await mountList('/entitlements/cards?memberId=12', ADMIN, vi.fn().mockReturnValue(pending))
    expect(loading.wrapper.get('[role="status"]').text()).toBe('正在加载健身卡…')
    expect(loading.wrapper.text()).not.toContain('我的健身卡…')
    // 筛选面板的称谓跟视角走：员工替会员查，不带「我的」。
    expect(loading.wrapper.get('form.filters').attributes('aria-label')).toBe('筛选健身卡')
    resolve(reply([DURATION]))
    await flushPromises()

    const failed = await mountList('/entitlements/cards?memberId=12', ADMIN,
      vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。')))
    expect(failed.wrapper.get('[role="alert"]').text()).toContain('健身卡加载失败')
    expect(failed.wrapper.text()).not.toContain('我的健身卡')
  })

  it('空库与筛选无结果区分：筛选空提供清除筛选；没有表格就不显示时区脚注', async () => {
    const { wrapper } = await mountList('/entitlements/cards', MEMBER, vi.fn().mockResolvedValue(reply([], 0)))
    expect(wrapper.text()).toContain('还没有健身卡')
    expect(wrapper.text()).toContain('购买产品后在这里展示。')
    // 脚注跟着表格走：空库没有表格，不显示。
    expect(wrapper.find('.footnote').exists()).toBe(false)

    const filtered = await mountList('/entitlements/cards?status=void', MEMBER, vi.fn().mockResolvedValue(reply([], 0)))
    expect(filtered.wrapper.text()).toContain('没有符合筛选条件的健身卡')
    expect(filtered.wrapper.find('.footnote').exists()).toBe(false)
    await filtered.wrapper.get('.state button').trigger('click')
    await flushPromises()
    expect(filtered.router.currentRoute.value.query).toEqual({})
  })

  it('加载失败按恢复动作给出原因并重试；翻页后的失败用替换式错误态', async () => {
    const listGymCards = vi.fn()
      .mockResolvedValueOnce(reply([DURATION]))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockRejectedValueOnce(failure(403, '当前角色不能查询健身房卡', 'PermissionDenied'))
    const { wrapper } = await mountList('/entitlements/cards', MEMBER, listGymCards)
    await go(wrapper, '/entitlements/cards?page=2')
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('我的健身卡加载失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    // 翻页后的失败没有当前页的结果：表格与记分牌都撤掉。
    expect(wrapper.find('tbody').exists()).toBe(false)
    expect(wrapper.find('.board').exists()).toBe(false)
    // 整页替换式错误态没有表格，时区脚注也不显示。
    expect(wrapper.find('.footnote').exists()).toBe(false)

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('当前角色不能查询健身房卡')
    expect(listGymCards).toHaveBeenCalledTimes(3)
  })

  it('已有结果后后台刷新失败：表格、分页与记分牌保留，上方出现可重试的错误提示', async () => {
    const listGymCards = vi.fn()
      .mockResolvedValueOnce(reply([DURATION, VISIT], 22))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(reply([DURATION, VISIT], 22))
    const { wrapper, queryClient } = await mountList('/entitlements/cards', MEMBER, listGymCards)
    // 已有结果后让缓存失效触发同键后台刷新（例如作废健身卡后回到列表页）。
    await queryClient.invalidateQueries({ queryKey: ['gym-cards', '7'] })
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('我的健身卡刷新失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    // 旧结果保留：表格、分页与记分牌都在，不切换成替换式错误态。
    expect(wrapper.findAll('tbody tr')).toHaveLength(2)
    expect(wrapper.find('.pages').exists()).toBe(true)
    expect(wrapper.find('.board').exists()).toBe(true)
    expect(wrapper.text()).toContain('共 22 张卡')

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.findAll('tbody tr')).toHaveLength(2)
    expect(listGymCards).toHaveBeenCalledTimes(3)
  })

  it('首次加载成功后翻页保持旧数据，占位期间显示正在更新；新页到达后替换', async () => {
    let resolve!: (value: Page<GymCardView>) => void
    const pending = new Promise<Page<GymCardView>>(done => { resolve = done })
    const listGymCards = vi.fn()
      .mockResolvedValueOnce(reply([DURATION, VISIT], 22))
      .mockReturnValueOnce(pending)
    const { wrapper } = await mountList('/entitlements/cards', MEMBER, listGymCards)
    expect(wrapper.findAll('tbody tr')).toHaveLength(2)

    await go(wrapper, '/entitlements/cards?page=2')
    expect(listGymCards).toHaveBeenLastCalledWith({ page: 2, pageSize: 20 }, expect.any(AbortSignal))
    expect(wrapper.get('.updating').text()).toBe('正在更新…')
    // 占位期间保留旧表格，不显示空状态。
    expect(wrapper.findAll('tbody tr')).toHaveLength(2)
    expect(wrapper.text()).not.toContain('还没有健身卡')

    resolve(reply([GIFTED], 22, 2, 20))
    await flushPromises()
    expect(wrapper.find('.updating').exists()).toBe(false)
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
    expect(wrapper.get('tbody tr').text()).toContain('赠送月卡')
  })

  it('地址栏页码超出范围时回到第 1 页，不停在空页上', async () => {
    const listGymCards = vi.fn()
      .mockResolvedValueOnce(reply([], 22, 99, 20))
      .mockResolvedValueOnce(reply([DURATION], 22, 1, 20))
    const { wrapper, router } = await mountList('/entitlements/cards?page=99', MEMBER, listGymCards)
    expect(listGymCards).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(router.currentRoute.value.query).toEqual({})
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
    expect(listGymCards).toHaveBeenCalledTimes(2)
  })

  it('分页与每页条数写回地址栏；点击行或名称进入卡详情', async () => {
    const { wrapper, router, listGymCards } = await mountList('/entitlements/cards?pageSize=50', MEMBER,
      vi.fn().mockResolvedValue(reply([DURATION, VISIT], 128, 1, 50)))
    expect(wrapper.text()).toContain('共 128 张卡')
    await wrapper.findAll('.pages button').at(-1)!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ page: '2', pageSize: '50' })
    expect(listGymCards).toHaveBeenLastCalledWith({ page: 2, pageSize: 50 }, expect.any(AbortSignal))

    await wrapper.get('select').setValue('20')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect(listGymCards).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))

    await wrapper.findAll('tbody tr')[1]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/entitlements/cards/32')
  })

  it('员工视角未选会员时先选会员：提交编号后带 memberId 查询并显示会员上下文', async () => {
    const listGymCards = vi.fn().mockResolvedValue(reply([DURATION]))
    const { wrapper, router, getMember } = await mountList('/entitlements/cards', ADMIN, listGymCards)
    expect(wrapper.text()).toContain('先选择会员')
    expect(wrapper.text()).toContain('选择会员后查询该会员的健身卡。')
    // 选人面板不套外层纸面：MemberPicker 自带的表单纸是唯一一层。
    expect(wrapper.get('.entitlements-picker').classes()).not.toContain('sheet')
    // 选人态没有表格，时区脚注不显示。
    expect(wrapper.find('.footnote').exists()).toBe(false)
    // 未定位会员时请求照发（员工可见全部卡），但页面提示先选择会员。
    expect(listGymCards).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))

    await wrapper.get('#picker-member-id').setValue('12')
    await wrapper.get('form[aria-label="选择会员"]').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ memberId: '12' })
    expect(listGymCards).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, memberId: '12' }, expect.any(AbortSignal))
    expect(getMember).toHaveBeenCalledWith('12', expect.any(AbortSignal))
    expect(wrapper.text()).toContain('张三（编号 12）')

    await wrapper.get('.entitlements-context .btn-quiet').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect(wrapper.text()).toContain('先选择会员')
  })

  it('员工视角按姓名搜索候选并从结果里选择会员', async () => {
    const { wrapper, router, listMembers } = await mountList('/entitlements/cards', ADMIN,
      vi.fn().mockResolvedValue(reply([])))
    await wrapper.get('#picker-keyword').setValue('张')
    await wrapper.get('.member-picker .btn-secondary').trigger('click')
    await flushPromises()
    expect(listMembers).toHaveBeenCalledWith({ page: 1, pageSize: 10, keyword: '张' })
    const row = wrapper.get('.member-picker__results tbody tr')
    expect(row.text()).toContain('张三')
    await row.get('button').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ memberId: '12' })
  })
})
