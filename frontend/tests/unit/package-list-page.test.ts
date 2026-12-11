import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import PackageListPage from '../../src/features/products/entitlements/pages/PackageListPage.vue'
import EntitlementFilters from '../../src/features/products/entitlements/components/EntitlementFilters.vue'
import { appContextKey } from '../../src/app/context'
import { entitlementApiKey, type EntitlementApi, type LessonPackageView } from '../../src/features/products/entitlements/api'
import { memberApiKey, type MemberApi, type MemberView } from '../../src/features/members/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor, Page } from '../../src/shared/api/types'

const STAMP = '2026-11-01T02:00:00Z'
const MEMBER: Actor = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const ADMIN: Actor = { accountId: '1', role: 'admin', memberId: null, coachId: null }
const SCOPED_MEMBER: MemberView = { id: '12', name: '张三', phone: '13800000000', status: 'active', archivedAt: null, createdAt: STAMP, updatedAt: STAMP }

const OPEN_ENDED: LessonPackageView = {
  id: '41', memberId: '12', productId: '7', saleOrderId: '91', saleItemId: '104',
  name: '私教 10 节', totalLessons: 10, remainingLessons: 8, reservedLessons: 2, availableLessons: 6,
  validFrom: '2026-11-01', validUntil: null, status: 'active', createdAt: STAMP, updatedAt: STAMP,
}
const DATED: LessonPackageView = {
  ...OPEN_ENDED, id: '42', name: '体态矫正 6 节', totalLessons: 6, remainingLessons: 3, reservedLessons: 0, availableLessons: 3,
  validUntil: '2027-05-01', status: 'void',
}

function reply(items: LessonPackageView[], total = items.length, page = 1, pageSize = 20): Page<LessonPackageView> {
  return { items, total, page, pageSize }
}

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  listPackages: ReturnType<typeof vi.fn>
  getMember: ReturnType<typeof vi.fn>
}

async function mountList(
  url = '/entitlements/packages',
  actor: Actor = MEMBER,
  listPackages: ReturnType<typeof vi.fn> = vi.fn().mockResolvedValue(reply([OPEN_ENDED, DATED])),
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/entitlements/packages', component: PackageListPage },
      { path: '/entitlements/packages/:packageId', component: { template: '<div>详情 {{ $route.params.packageId }}</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  const getMember = vi.fn().mockResolvedValue(SCOPED_MEMBER)
  const wrapper = mount(PackageListPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [entitlementApiKey as symbol]: {
          listGymCards: vi.fn(), getGymCard: vi.fn(), voidGymCard: vi.fn(),
          listPackages, getPackage: vi.fn(), voidPackage: vi.fn(), getGymMembership: vi.fn(),
        } as unknown as EntitlementApi,
        [memberApiKey as symbol]: { listMembers: vi.fn(), getMember } as unknown as MemberApi,
        // 应用上下文里 Pinia 的 store 会解包 actor；测试用 reactive 模拟同一形态。
        [appContextKey as symbol]: { auth: reactive({ actor }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, listPackages, getMember }
}

async function go(wrapper: VueWrapper, url: string): Promise<void> {
  await wrapper.vm.$router.replace(url)
  await flushPromises()
}

describe('我的课包列表页（模拟响应）', () => {
  it('首次加载渲染课节余额三分类、无截止日期与详情链接', async () => {
    const { wrapper, listPackages } = await mountList()
    expect(listPackages).toHaveBeenCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    // 筛选面板的称谓跟视角走：会员是「我的课包」。
    expect(wrapper.get('form.filters').attributes('aria-label')).toBe('筛选我的课包')
    const rows = wrapper.findAll('tbody tr')
    expect(rows).toHaveLength(2)
    // 三分类互斥：可用、占用、已消耗各算各的，可用用服务端的 availableLessons，已消耗是总数减剩余。
    expect(rows[0]!.text()).toContain('私教 10 节')
    expect(rows[0]!.text()).toContain('10')
    expect(rows[0]!.findAll('.entitlement-balance').map(cell => cell.text())).toEqual(['6 可用', '2 占用', '2 已消耗'])
    expect(rows[0]!.text()).toContain('2026-11-01 起，无截止日期')
    expect(rows[0]!.get('.badge').text()).toBe('生效中')
    // 有截止日期的课包显示窗口，已作废状态照常渲染。
    expect(rows[1]!.text()).toContain('体态矫正 6 节')
    expect(rows[1]!.text()).toContain('2026-11-01 ～ 2027-05-01')
    expect(rows[1]!.get('.badge').text()).toBe('已作废')
    expect(wrapper.get('tbody .name').attributes('href')).toBe('/entitlements/packages/41')
    // 没有单独的「操作」列：名称链接与整行点击是仅有的两个详情入口。
    expect(wrapper.findAll('thead th').map(th => th.text())).toEqual(['名称', '总课节', '余额', '有效期', '状态'])
    expect(wrapper.findAll('td.c-actions')).toHaveLength(0)
    expect(wrapper.findAll('tbody .btn-quiet')).toHaveLength(0)
    // 窄屏卡片的总课节与余额格用共享的 data-label 写法带列名。
    expect(rows[0]!.get('td.c-lessons').attributes('data-label')).toBe('总课节')
    expect(rows[0]!.get('td.c-balance').attributes('data-label')).toBe('余额')
    expect(wrapper.text()).toContain('共 2 个课包')
    expect(wrapper.text()).toContain('时间按浏览器时区显示。')
  })

  it('课包只有状态与日期条件：没有种类与来源分段', async () => {
    const { wrapper, router, listPackages } = await mountList('/entitlements/packages')
    expect(wrapper.findAll('.seg')).toHaveLength(1)
    expect(wrapper.findAll('.seg')[0]!.findAll('button').map(button => button.text()))
      .toEqual(['全部状态', '生效中', '已作废'])

    await wrapper.findAll('.seg')[0]!.findAll('button')[2]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ status: 'void' })
    expect(listPackages).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, status: 'void' }, expect.any(AbortSignal))

    await wrapper.get('#entitlement-filter-valid-on').setValue('2026-12-01')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ status: 'void', validOn: '2026-12-01' })
    expect(listPackages).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, status: 'void', validOn: '2026-12-01' }, expect.any(AbortSignal))
  })

  it('填了日期草稿没点查询时点分段：只带地址栏里已生效的日期', async () => {
    const { wrapper, router, listPackages } = await mountList('/entitlements/packages?expiresBefore=2027-01-01', MEMBER,
      vi.fn().mockResolvedValue(reply([])))
    await wrapper.get('#entitlement-filter-valid-on').setValue('2026-12-05')
    await wrapper.get('#entitlement-filter-expires-before').setValue('2027-02-01')
    await wrapper.findAll('.seg')[0]!.findAll('button')[2]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ status: 'void', expiresBefore: '2027-01-01' })
    expect(listPackages).toHaveBeenLastCalledWith(
      { page: 1, pageSize: 20, status: 'void', expiresBefore: '2027-01-01' }, expect.any(AbortSignal),
    )
    // 草稿留在输入框里，点「查询」才生效。
    expect((wrapper.get('#entitlement-filter-expires-before').element as HTMLInputElement).value).toBe('2027-02-01')
  })

  it('日期草稿不合法时分段点击照常生效', async () => {
    const { wrapper, router, listPackages } = await mountList('/entitlements/packages', MEMBER,
      vi.fn().mockResolvedValue(reply([])))
    // jsdom 会把 date 输入框里的不合法日期清成空串，这里直接改组件里的草稿来构造该状态。
    const filters = wrapper.findComponent(EntitlementFilters)
    ;(filters.vm as unknown as { draftValidOn: string }).draftValidOn = '2026-1-1'
    await flushPromises()
    expect(wrapper.text()).toContain('请填写真实公历日期')
    await wrapper.findAll('.seg')[0]!.findAll('button')[2]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ status: 'void' })
    expect(listPackages).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, status: 'void' }, expect.any(AbortSignal))
  })

  it('员工视角的加载与失败文案不带「我的」', async () => {
    let resolve!: (value: Page<LessonPackageView>) => void
    const pending = new Promise<Page<LessonPackageView>>(done => { resolve = done })
    const loading = await mountList('/entitlements/packages?memberId=12', ADMIN, vi.fn().mockReturnValue(pending))
    expect(loading.wrapper.get('[role="status"]').text()).toBe('正在加载课包…')
    // 筛选面板的称谓跟视角走：员工替会员查，不带「我的」。
    expect(loading.wrapper.get('form.filters').attributes('aria-label')).toBe('筛选课包')
    expect(loading.wrapper.text()).not.toContain('我的课包…')
    resolve(reply([OPEN_ENDED]))
    await flushPromises()

    const failed = await mountList('/entitlements/packages?memberId=12', ADMIN,
      vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。')))
    expect(failed.wrapper.get('[role="alert"]').text()).toContain('课包加载失败')
    expect(failed.wrapper.text()).not.toContain('我的课包')
  })

  it('空库与筛选无结果区分；没有表格就不显示时区脚注', async () => {
    const { wrapper } = await mountList('/entitlements/packages', MEMBER, vi.fn().mockResolvedValue(reply([], 0)))
    expect(wrapper.text()).toContain('还没有课包')
    expect(wrapper.text()).toContain('购买私教课包后在这里展示。')
    expect(wrapper.find('.footnote').exists()).toBe(false)

    const filtered = await mountList('/entitlements/packages?status=void', MEMBER, vi.fn().mockResolvedValue(reply([], 0)))
    expect(filtered.wrapper.text()).toContain('没有符合筛选条件的课包')
    expect(filtered.wrapper.find('.footnote').exists()).toBe(false)
    await filtered.wrapper.get('.state button').trigger('click')
    await flushPromises()
    expect(filtered.router.currentRoute.value.query).toEqual({})
  })

  it('首次加载失败显示替换式错误态并重试', async () => {
    const listPackages = vi.fn()
      .mockRejectedValueOnce(failure(403, '教练不能查询课包', 'PermissionDenied'))
      .mockResolvedValueOnce(reply([OPEN_ENDED]))
    const { wrapper } = await mountList('/entitlements/packages', MEMBER, listPackages)
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('我的课包加载失败')
    expect(alert.text()).toContain('教练不能查询课包')
    expect(wrapper.find('tbody').exists()).toBe(false)

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
    expect(listPackages).toHaveBeenCalledTimes(2)
  })

  it('已有结果后后台刷新失败：表格、分页与记分牌保留，上方出现可重试的错误提示', async () => {
    const listPackages = vi.fn()
      .mockResolvedValueOnce(reply([OPEN_ENDED, DATED], 22))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(reply([OPEN_ENDED, DATED], 22))
    const { wrapper, queryClient } = await mountList('/entitlements/packages', MEMBER, listPackages)
    // 已有结果后让缓存失效触发同键后台刷新（例如作废课包后回到列表页）。
    await queryClient.invalidateQueries({ queryKey: ['lesson-packages', '7'] })
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('我的课包刷新失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    // 旧结果保留：表格、分页与记分牌都在，不切换成替换式错误态。
    expect(wrapper.findAll('tbody tr')).toHaveLength(2)
    expect(wrapper.find('.pages').exists()).toBe(true)
    expect(wrapper.find('.board').exists()).toBe(true)
    expect(wrapper.text()).toContain('共 22 个课包')

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.findAll('tbody tr')).toHaveLength(2)
    expect(listPackages).toHaveBeenCalledTimes(3)
  })

  it('翻页保持旧数据并写回地址栏；点击行进入课包详情', async () => {
    let resolve!: (value: Page<LessonPackageView>) => void
    const pending = new Promise<Page<LessonPackageView>>(done => { resolve = done })
    const listPackages = vi.fn()
      .mockResolvedValueOnce(reply([OPEN_ENDED, DATED], 22))
      .mockReturnValueOnce(pending)
    const { wrapper, router } = await mountList('/entitlements/packages', MEMBER, listPackages)
    expect(wrapper.findAll('tbody tr')).toHaveLength(2)

    await wrapper.findAll('.pages button').at(-1)!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ page: '2' })
    expect(wrapper.get('.updating').text()).toBe('正在更新…')
    expect(wrapper.findAll('tbody tr')).toHaveLength(2)

    resolve(reply([DATED], 22, 2, 20))
    await flushPromises()
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)

    await wrapper.get('tbody tr').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/entitlements/packages/42')
  })

  it('员工视角带 memberId 直查并显示会员上下文；地址栏带进 memberId 时同样生效', async () => {
    const listPackages = vi.fn().mockResolvedValue(reply([OPEN_ENDED]))
    const { wrapper, getMember } = await mountList('/entitlements/packages?memberId=12', ADMIN, listPackages)
    expect(listPackages).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, memberId: '12' }, expect.any(AbortSignal))
    expect(getMember).toHaveBeenCalledWith('12', expect.any(AbortSignal))
    expect(wrapper.text()).toContain('张三（编号 12）')
    expect(wrapper.text()).not.toContain('先选择会员')

    // 会员视角忽略地址栏里的 memberId：请求不带，也不显示选择面板与上下文条。
    const memberView = await mountList('/entitlements/packages?memberId=12', MEMBER, listPackages)
    expect(memberView.listPackages).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(memberView.wrapper.text()).not.toContain('会员：')
    expect(memberView.router.currentRoute.value.query).toEqual({ memberId: '12' })
  })

  it('员工视角未选会员时先选会员：面板不套外层纸面，没有表格就不显示时区脚注', async () => {
    const { wrapper } = await mountList('/entitlements/packages', ADMIN, vi.fn().mockResolvedValue(reply([])))
    expect(wrapper.text()).toContain('先选择会员')
    // 选人面板不套外层纸面：MemberPicker 自带的表单纸是唯一一层。
    expect(wrapper.get('.entitlements-picker').classes()).not.toContain('sheet')
    expect(wrapper.find('.footnote').exists()).toBe(false)
  })
})
