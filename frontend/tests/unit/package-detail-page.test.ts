import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import PackageDetailPage from '../../src/features/products/entitlements/pages/PackageDetailPage.vue'
import { appContextKey } from '../../src/app/context'
import { entitlementApiKey, type EntitlementApi, type LessonPackageView } from '../../src/features/products/entitlements/api'
import { memberApiKey, type MemberApi, type MemberView } from '../../src/features/members/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor } from '../../src/shared/api/types'

// jsdom 没有实现 <dialog> 的 showModal / close：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件，和浏览器一致。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
})

const STAMP = '2026-11-01T02:00:00Z'
const MEMBER: Actor = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const RECEPTIONIST: Actor = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const ADMIN: Actor = { accountId: '1', role: 'admin', memberId: null, coachId: null }
const SCOPED_MEMBER: MemberView = { id: '12', name: '林晓棠', phone: '13800000000', status: 'active', archivedAt: null, createdAt: STAMP, updatedAt: STAMP }

const OPEN_ENDED: LessonPackageView = {
  id: '41', memberId: '12', productId: '7', saleOrderId: '91', saleItemId: '104',
  name: '私教 10 节', totalLessons: 10, remainingLessons: 8, reservedLessons: 2, availableLessons: 6,
  validFrom: '2026-11-01', validUntil: null, status: 'active', createdAt: STAMP, updatedAt: STAMP,
}
const DATED: LessonPackageView = { ...OPEN_ENDED, id: '42', validUntil: '2027-05-01' }
const VOIDED: LessonPackageView = { ...OPEN_ENDED, status: 'void', name: '已作废课包' }

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  getPackage: ReturnType<typeof vi.fn>
  voidPackage: ReturnType<typeof vi.fn>
  getMember: ReturnType<typeof vi.fn>
}

async function mountDetail(
  packageId = '41',
  actor: Actor = MEMBER,
  getPackage: ReturnType<typeof vi.fn> = vi.fn().mockResolvedValue(OPEN_ENDED),
  voidPackage: ReturnType<typeof vi.fn> = vi.fn().mockResolvedValue(VOIDED),
  getMember: ReturnType<typeof vi.fn> = vi.fn().mockResolvedValue(null),
): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/entitlements/packages/:packageId', component: PackageDetailPage },
      { path: '/entitlements/packages', component: { template: '<div>课包列表</div>' } },
      { path: '/profile', component: { template: '<div>我的资料</div>' } },
      { path: '/front/members/:memberId', component: { template: '<div>会员详情 {{ $route.params.memberId }}</div>' } },
    ],
  })
  router.push(`/entitlements/packages/${packageId}`)
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount(PackageDetailPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [entitlementApiKey as symbol]: {
          listGymCards: vi.fn(), getGymCard: vi.fn(), voidGymCard: vi.fn(),
          listPackages: vi.fn(), getPackage, voidPackage, getGymMembership: vi.fn(),
        } as unknown as EntitlementApi,
        [memberApiKey as symbol]: { listMembers: vi.fn(), getMember } as unknown as MemberApi,
        // 应用上下文里 Pinia 的 store 会解包 actor；测试用 reactive 模拟同一形态。
        [appContextKey as symbol]: { auth: reactive({ actor }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, getPackage, voidPackage, getMember }
}

describe('课包详情页（模拟响应）', () => {
  it('显示课节余额三分类、来源订单与无截止日期；会员视角持课人链接到资料页', async () => {
    const { wrapper, getPackage } = await mountDetail('41', MEMBER)
    expect(getPackage).toHaveBeenCalledWith('41', expect.any(AbortSignal))
    const terms = wrapper.findAll('dl.kv dt').map(dt => dt.text())
    expect(terms).toEqual(['编号', '名称', '持课会员', '产品编号', '销售订单', '总课节', '课节余额', '有效期', '状态', '创建时间', '更新时间'])
    const values = wrapper.findAll('dl.kv dd').map(dd => dd.text())
    expect(values[0]).toBe('41')
    expect(values[1]).toBe('私教 10 节')
    expect(values[2]).toBe('会员 12')
    expect(values[4]).toBe('91（明细 104）')
    expect(values[5]).toBe('10 节')
    expect(values[6]).toBe('6 可用、2 占用、2 已消耗')
    expect(values[7]).toBe('2026-11-01 起，无截止日期')
    expect(wrapper.get('.badge').text()).toBe('生效中')
    expect(wrapper.get('dl.kv a').attributes('href')).toBe('/profile')
    // 返回入口：会员视角回自己的列表，不带会员参数。
    expect(wrapper.get('.back').attributes('href')).toBe('/entitlements/packages')
    expect(wrapper.get('.back').text()).toBe('返回我的课包')
    // 会员不作废：纸面里没有作废按钮（对话框常驻 DOM，里面的确认按钮不算）。
    expect(wrapper.find('.sheet .btn-danger').exists()).toBe(false)
  })

  it('有截止日期的课包显示日期窗口', async () => {
    const { wrapper } = await mountDetail('42', MEMBER, vi.fn().mockResolvedValue(DATED))
    expect(wrapper.findAll('dl.kv dd').map(dd => dd.text())).toContain('2026-11-01 ～ 2027-05-01')
  })

  it('管理员确认作废：正文写明课节余额与影响，成功后失效列表缓存并显示已作废', async () => {
    const { wrapper, voidPackage, queryClient } = await mountDetail('41', ADMIN)
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await wrapper.get('.btn-danger').trigger('click')
    await flushPromises()
    const dialog = wrapper.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('作废课包')
    expect(dialog.get('.dialog__message').text()).toContain('会员 12 的「私教 10 节」')
    expect(dialog.get('.dialog__message').text()).toContain('编号 41')
    expect(dialog.get('.dialog__message').text()).toContain('剩余 6 节可用课节')
    expect(dialog.get('.dialog__message').text()).toContain('不能再约课')

    await dialog.findAll('button').find(button => button.text() === '确认作废')!.trigger('click')
    await flushPromises()
    expect(voidPackage).toHaveBeenCalledWith('41')
    expect(wrapper.get('.notice--ok').text()).toBe('已作废。')
    expect(wrapper.get('.badge').text()).toBe('已作废')
    expect(queryClient.getQueryData(['lesson-package', '1', '41'])).toMatchObject({ status: 'void' })
    // 缓存失效范围：只有课包列表的键前缀失效；健身卡列表与会员健身资格不受影响。
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['lesson-packages', '1'] })
    expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ['gym-cards', '1'] })
    expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ['gym-membership', '1'] })
  })

  it('课包尚有预约占用的课节时作废被拒（409）：显示 Service 原句，状态不变', async () => {
    const { wrapper } = await mountDetail('41', ADMIN, vi.fn().mockResolvedValue(OPEN_ENDED),
      vi.fn().mockRejectedValue(failure(409, '课包尚有预约占用的课节，不能作废', 'InvalidState')))
    await wrapper.get('.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认作废')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--err').text()).toBe('作废没有完成：课包尚有预约占用的课节，不能作废。')
    expect(wrapper.get('.badge').text()).toBe('生效中')
  })

  it('员工视角返回入口带定位的会员编号回同一会员的课包列表', async () => {
    const { wrapper, router } = await mountDetail('41', RECEPTIONIST)
    expect(wrapper.get('.back').attributes('href')).toBe('/entitlements/packages?memberId=12')
    expect(wrapper.get('.back').text()).toBe('返回课包')
    await wrapper.get('.back').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/entitlements/packages?memberId=12')
  })

  it('员工视角查到会员详情：持课人一栏显示「姓名（编号）」', async () => {
    const { wrapper, getMember } = await mountDetail('41', RECEPTIONIST, undefined, undefined,
      vi.fn().mockResolvedValue(SCOPED_MEMBER))
    expect(getMember).toHaveBeenCalledWith('12', expect.any(AbortSignal))
    expect(wrapper.findAll('dl.kv dd').map(dd => dd.text())[2]).toBe('林晓棠（编号 12）')
    expect(wrapper.get('dl.kv a').attributes('href')).toBe('/front/members/12')
  })

  it('员工视角会员详情查询被拒（403）：回落只显示编号，链接与页面其余内容不变', async () => {
    const { wrapper } = await mountDetail('41', RECEPTIONIST, undefined, undefined,
      vi.fn().mockRejectedValue(failure(403, '当前角色不能查询会员资料', 'PermissionDenied')))
    expect(wrapper.findAll('dl.kv dd').map(dd => dd.text())[2]).toBe('会员 12')
    expect(wrapper.get('dl.kv a').attributes('href')).toBe('/front/members/12')
    expect(wrapper.get('dl.kv dd').text()).toBe('41')
    expect(wrapper.get('.badge').text()).toBe('生效中')
  })

  it('会员视角不另查会员详情：持课人只显示编号，链接到自己的资料页', async () => {
    const { wrapper, getMember } = await mountDetail('41', MEMBER, undefined, undefined,
      vi.fn().mockResolvedValue(SCOPED_MEMBER))
    expect(getMember).not.toHaveBeenCalled()
    expect(wrapper.findAll('dl.kv dd').map(dd => dd.text())[2]).toBe('会员 12')
    expect(wrapper.get('dl.kv a').attributes('href')).toBe('/profile')
  })

  it('管理员打开作废确认：查到会员详情时正文写「姓名（编号）」', async () => {
    const { wrapper } = await mountDetail('41', ADMIN, undefined, undefined,
      vi.fn().mockResolvedValue(SCOPED_MEMBER))
    await wrapper.get('.btn-danger').trigger('click')
    await flushPromises()
    expect(wrapper.get('dialog .dialog__message').text()).toContain('林晓棠（编号 12）的「私教 10 节」')
  })

  it('作废结果未知时重读详情核实，仍是生效中就提示待核实', async () => {
    const getPackage = vi.fn()
      .mockResolvedValueOnce(OPEN_ENDED)
      .mockResolvedValueOnce(OPEN_ENDED)
    const { wrapper, voidPackage } = await mountDetail('41', ADMIN, getPackage,
      vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。')))
    await wrapper.get('.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认作废')!.trigger('click')
    await flushPromises()
    expect(voidPackage).toHaveBeenCalledTimes(1)
    expect(wrapper.get('.notice--warn').text()).toContain('作废结果未知')
    expect(wrapper.get('.badge').text()).toBe('生效中')
    expect(getPackage).toHaveBeenCalledTimes(2)
  })

  it('作废结果未知时提示旁提供重新核实：只重读详情、不再发作废请求，核实完成换已作废', async () => {
    const getPackage = vi.fn()
      .mockResolvedValueOnce(OPEN_ENDED)
      .mockResolvedValueOnce(OPEN_ENDED)
      .mockResolvedValueOnce(VOIDED)
    const { wrapper, voidPackage } = await mountDetail('41', ADMIN, getPackage,
      vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。')))
    await wrapper.get('.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认作废')!.trigger('click')
    await flushPromises()
    // 与健身卡详情页同一口径：说明仍是生效中，并讲清「重新核实」只查询、不再提交作废。
    expect(wrapper.get('.notice--warn p').text()).toBe('作废结果未知：这个课包仍是生效中。重新核实只查询状态，不会再提交作废。')
    expect(wrapper.get('.notice__actions button').text()).toBe('重新核实')
    await wrapper.get('.notice__actions button').trigger('click')
    await flushPromises()
    // 重读拿到已作废后提示换结论；整个过程中作废请求只在最初发出一次。
    expect(getPackage).toHaveBeenCalledTimes(3)
    expect(voidPackage).toHaveBeenCalledTimes(1)
    expect(wrapper.get('.notice--ok').text()).toBe('已作废。')
    expect(wrapper.find('.notice__actions').exists()).toBe(false)
  })

  it('作废结果未知且重读也失败：重试加载成功发现已作废后，不再出现互相矛盾的提示', async () => {
    const getPackage = vi.fn()
      .mockResolvedValueOnce(OPEN_ENDED)
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(VOIDED)
    const { wrapper } = await mountDetail('41', ADMIN, getPackage,
      vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。')))
    await wrapper.get('.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认作废')!.trigger('click')
    await flushPromises()
    // 重读失败：错误态接管详情，但待核实的说明仍显示在它上方，且不断言「仍是生效中」。
    expect(wrapper.get('[role="alert"]').text()).toContain('课包详情加载失败')
    expect(wrapper.get('.notice--warn').text()).toContain('作废结果未知')
    expect(wrapper.text()).not.toContain('这个课包仍是生效中')
    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(wrapper.get('.badge').text()).toBe('已作废')
    expect(wrapper.get('.notice--ok').text()).toBe('已作废。')
    expect(wrapper.text()).not.toContain('作废结果未知')
  })

  it('确认作废后请求返回前按钮禁用，期间只发出一次作废请求', async () => {
    let releaseVoid: (view: LessonPackageView) => void = () => {}
    const voidPackage = vi.fn().mockImplementation(() => new Promise<LessonPackageView>(resolve => { releaseVoid = resolve }))
    const { wrapper, voidPackage: voidCall } = await mountDetail('41', ADMIN, vi.fn().mockResolvedValue(OPEN_ENDED), voidPackage)
    await wrapper.get('.btn-danger').trigger('click')
    await flushPromises()
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认作废')!.trigger('click')
    await flushPromises()
    expect(voidCall).toHaveBeenCalledTimes(1)
    const button = wrapper.get('.sheet .btn-danger')
    expect(button.attributes('disabled')).toBeDefined()
    expect(button.text()).toBe('正在作废…')
    releaseVoid(VOIDED)
    await flushPromises()
    expect(voidCall).toHaveBeenCalledTimes(1)
    expect(wrapper.get('.notice--ok').text()).toBe('已作废。')
  })

  it('404 与畸形响应体按读取失败处理并可重试', async () => {
    const getPackage = vi.fn()
      .mockRejectedValueOnce(failure(404, '课包不存在', 'NotFoundError'))
      .mockResolvedValueOnce(OPEN_ENDED)
    const { wrapper } = await mountDetail('999', MEMBER, getPackage)
    expect(wrapper.get('[role="alert"]').text()).toContain('课包不存在')
    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(wrapper.get('dl.kv dd').text()).toBe('41')

    const malformed = await mountDetail('41', MEMBER, vi.fn().mockResolvedValue({ id: '41' }))
    expect(malformed.wrapper.get('[role="alert"]').text()).toContain('服务返回的权益数据格式不正确。')
  })
})
