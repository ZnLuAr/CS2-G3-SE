import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import GymCardDetailPage from '../../src/features/products/entitlements/pages/GymCardDetailPage.vue'
import { appContextKey } from '../../src/app/context'
import { entitlementApiKey, type EntitlementApi, type GymCardView } from '../../src/features/products/entitlements/api'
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

const DURATION: GymCardView = {
  kind: 'duration', id: '31', memberId: '12', productId: '5', name: '标准年卡',
  validDays: 365, startPolicy: 'immediate', validFrom: '2026-11-01', validUntil: '2027-10-31',
  status: 'active', origin: { originKind: 'purchase', saleOrderId: '88', saleItemId: '101' },
  createdAt: STAMP, updatedAt: STAMP,
}
const GIFTED: GymCardView = {
  kind: 'duration', id: '33', memberId: '12', productId: '5', name: '赠送月卡',
  validDays: 30, startPolicy: 'append', validFrom: '2027-11-01', validUntil: '2027-11-30',
  status: 'active', origin: { originKind: 'gift', giftGrantId: '15', triggerSaleOrderId: '88', triggerSaleItemId: '102', giftRuleId: '3' },
  createdAt: STAMP, updatedAt: STAMP,
}
const VISIT: GymCardView = {
  kind: 'visit', id: '32', memberId: '12', productId: '6', name: '30 次卡',
  totalEntries: 30, remainingEntries: 27, status: 'active',
  origin: { originKind: 'purchase', saleOrderId: '89', saleItemId: '103' },
  createdAt: STAMP, updatedAt: STAMP,
}
const VOIDED: GymCardView = { ...DURATION, status: 'void', name: '已作废年卡' }

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  getGymCard: ReturnType<typeof vi.fn>
  voidGymCard: ReturnType<typeof vi.fn>
  getMember: ReturnType<typeof vi.fn>
}

async function mountDetail(
  cardId = '31',
  actor: Actor = MEMBER,
  getGymCard: ReturnType<typeof vi.fn> = vi.fn().mockResolvedValue(DURATION),
  voidGymCard: ReturnType<typeof vi.fn> = vi.fn().mockResolvedValue(VOIDED),
  getMember: ReturnType<typeof vi.fn> = vi.fn().mockResolvedValue(null),
): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/entitlements/cards/:cardId', component: GymCardDetailPage },
      { path: '/entitlements/cards', component: { template: '<div>健身卡列表</div>' } },
      { path: '/profile', component: { template: '<div>我的资料</div>' } },
      { path: '/front/members/:memberId', component: { template: '<div>会员详情 {{ $route.params.memberId }}</div>' } },
    ],
  })
  router.push(`/entitlements/cards/${cardId}`)
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount(GymCardDetailPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [entitlementApiKey as symbol]: {
          listGymCards: vi.fn(), getGymCard, voidGymCard,
          listPackages: vi.fn(), getPackage: vi.fn(), voidPackage: vi.fn(), getGymMembership: vi.fn(),
        } as unknown as EntitlementApi,
        [memberApiKey as symbol]: { listMembers: vi.fn(), getMember } as unknown as MemberApi,
        // 应用上下文里 Pinia 的 store 会解包 actor；测试用 reactive 模拟同一形态。
        [appContextKey as symbol]: { auth: reactive({ actor }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, getGymCard, voidGymCard, getMember }
}

/** 点开作废确认并按下「确认作废」。 */
async function confirmVoid(wrapper: VueWrapper): Promise<void> {
  await wrapper.get('.btn-danger').trigger('click')
  await flushPromises()
  await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认作废')!.trigger('click')
  await flushPromises()
}

describe('健身卡详情页（模拟响应）', () => {
  it('期限卡显示条款、购买来源与状态；会员视角持卡人链接到自己的资料页', async () => {
    const { wrapper, getGymCard } = await mountDetail('31', MEMBER)
    expect(getGymCard).toHaveBeenCalledWith('31', expect.any(AbortSignal))
    const terms = wrapper.findAll('dl.kv dt').map(dt => dt.text())
    expect(terms).toEqual(['编号', '名称', '种类', '持卡会员', '产品编号', '有效期', '有效天数', '生效方式', '状态', '来源', '销售订单', '创建时间', '更新时间'])
    const values = wrapper.findAll('dl.kv dd').map(dd => dd.text())
    expect(values[0]).toBe('31')
    expect(values[1]).toBe('标准年卡')
    expect(values[3]).toBe('会员 12')
    expect(values[5]).toBe('2026-11-01 ～ 2027-10-31')
    expect(values[6]).toBe('365 天')
    expect(values[7]).toBe('立即生效')
    expect(wrapper.get('.badge').text()).toBe('生效中')
    expect(values[9]).toBe('购买')
    expect(values[10]).toBe('88（明细 101）')
    expect(wrapper.get('dl.kv a').attributes('href')).toBe('/profile')
    // 返回入口：会员视角回自己的列表，不带会员参数。
    expect(wrapper.get('.back').attributes('href')).toBe('/entitlements/cards')
    expect(wrapper.get('.back').text()).toBe('返回我的健身卡')
    // 会员不作废：纸面里没有作废按钮（对话框常驻 DOM，里面的确认按钮不算）。
    expect(wrapper.find('.sheet .btn-danger').exists()).toBe(false)
  })

  it('赠送来源显示赠卡编号、触发订单与规则版本；顺延生效文案化', async () => {
    const { wrapper } = await mountDetail('33', MEMBER, vi.fn().mockResolvedValue(GIFTED))
    const values = wrapper.findAll('dl.kv dd').map(dd => dd.text())
    expect(values[7]).toBe('顺延生效')
    expect(values[9]).toBe('赠送')
    expect(values[10]).toBe('15')
    expect(values[11]).toBe('88（明细 102）')
    expect(values[12]).toBe('3')
  })

  it('次卡显示剩余次数而不是有效期窗口', async () => {
    const { wrapper } = await mountDetail('32', MEMBER, vi.fn().mockResolvedValue(VISIT))
    const terms = wrapper.findAll('dl.kv dt').map(dt => dt.text())
    expect(terms).toContain('入场次数')
    expect(terms).not.toContain('有效期')
    expect(wrapper.findAll('dl.kv dd').map(dd => dd.text())).toContain('27/30 次')
  })

  it('员工视角持卡人链接到会员详情页', async () => {
    const { wrapper, router } = await mountDetail('31', RECEPTIONIST)
    expect(wrapper.get('dl.kv a').attributes('href')).toBe('/front/members/12')
    expect(wrapper.find('.sheet .btn-danger').exists()).toBe(false)
    // 返回入口：员工视角带定位的会员编号回同一会员的列表。
    expect(wrapper.get('.back').attributes('href')).toBe('/entitlements/cards?memberId=12')
    expect(wrapper.get('.back').text()).toBe('返回健身卡')
    await wrapper.get('.back').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/entitlements/cards?memberId=12')
  })

  it('员工视角查到会员详情：持卡人一栏显示「姓名（编号）」', async () => {
    const { wrapper, getMember } = await mountDetail('31', RECEPTIONIST, undefined, undefined,
      vi.fn().mockResolvedValue(SCOPED_MEMBER))
    expect(getMember).toHaveBeenCalledWith('12', expect.any(AbortSignal))
    expect(wrapper.findAll('dl.kv dd').map(dd => dd.text())[3]).toBe('林晓棠（编号 12）')
    expect(wrapper.get('dl.kv a').attributes('href')).toBe('/front/members/12')
  })

  it('员工视角会员详情查询被拒（403）：回落只显示编号，链接与页面其余内容不变', async () => {
    const { wrapper } = await mountDetail('31', RECEPTIONIST, undefined, undefined,
      vi.fn().mockRejectedValue(failure(403, '当前角色不能查询会员资料', 'PermissionDenied')))
    expect(wrapper.findAll('dl.kv dd').map(dd => dd.text())[3]).toBe('会员 12')
    expect(wrapper.get('dl.kv a').attributes('href')).toBe('/front/members/12')
    expect(wrapper.get('dl.kv dd').text()).toBe('31')
    expect(wrapper.get('.badge').text()).toBe('生效中')
  })

  it('会员视角不另查会员详情：持卡人只显示编号，链接到自己的资料页', async () => {
    const { wrapper, getMember } = await mountDetail('31', MEMBER, undefined, undefined,
      vi.fn().mockResolvedValue(SCOPED_MEMBER))
    expect(getMember).not.toHaveBeenCalled()
    expect(wrapper.findAll('dl.kv dd').map(dd => dd.text())[3]).toBe('会员 12')
    expect(wrapper.get('dl.kv a').attributes('href')).toBe('/profile')
  })

  it('管理员打开作废确认：查到会员详情时正文写「姓名（编号）」', async () => {
    const { wrapper } = await mountDetail('31', ADMIN, undefined, undefined,
      vi.fn().mockResolvedValue(SCOPED_MEMBER))
    await wrapper.get('.btn-danger').trigger('click')
    await flushPromises()
    expect(wrapper.get('dialog .dialog__message').text()).toContain('林晓棠（编号 12）的「标准年卡」')
  })

  it('管理员确认作废：对话框写明目标与影响，确认后失效列表与资格缓存并显示已作废', async () => {
    const { wrapper, voidGymCard, queryClient } = await mountDetail('31', ADMIN)
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await wrapper.get('.btn-danger').trigger('click')
    await flushPromises()
    const dialog = wrapper.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('作废健身卡')
    expect(dialog.get('.dialog__message').text()).toContain('会员 12 的「标准年卡」')
    expect(dialog.get('.dialog__message').text()).toContain('编号 31')
    expect(dialog.get('.dialog__message').text()).toContain('2026-11-01～2027-10-31')
    expect(dialog.get('.dialog__message').text()).toContain('不能再作为入场来源')

    await dialog.findAll('button').find(button => button.text() === '确认作废')!.trigger('click')
    await flushPromises()
    expect(voidGymCard).toHaveBeenCalledWith('31')
    expect(wrapper.get('.notice--ok').text()).toBe('已作废。')
    // 作废结果直接写进详情缓存：状态徽章随之更新，按钮禁用并说明原因。
    expect(wrapper.get('.badge').text()).toBe('已作废')
    expect(wrapper.get('.btn-danger').attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('这张卡已作废，不能再作废。')
    expect(queryClient.getQueryData(['gym-card', '1', '31'])).toMatchObject({ status: 'void' })
    // 缓存失效范围：健身卡列表与会员健身资格两个键前缀都失效；课包列表不受影响。
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['gym-cards', '1'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['gym-membership', '1'] })
    expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ['lesson-packages', '1'] })
  })

  it('作废被拒绝（409）时提示 Service 原句并补齐句号，状态保持生效中', async () => {
    const { wrapper } = await mountDetail('31', ADMIN, vi.fn().mockResolvedValue(DURATION),
      vi.fn().mockRejectedValue(failure(409, '健身房卡已作废', 'InvalidState')))
    await confirmVoid(wrapper)
    expect(wrapper.get('.notice--err').text()).toBe('作废没有完成：健身房卡已作废。')
    // 被拒是确定的结论：提示旁没有「重新核实」按钮。
    expect(wrapper.find('.notice__actions').exists()).toBe(false)
    expect(wrapper.get('.badge').text()).toBe('生效中')
  })

  it('作废结果未知时重读详情核实：仍是生效中就提示待核实，不重发', async () => {
    const getGymCard = vi.fn()
      .mockResolvedValueOnce(DURATION)
      .mockResolvedValueOnce(DURATION)
    const { wrapper, voidGymCard } = await mountDetail('31', ADMIN, getGymCard,
      vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。')))
    await confirmVoid(wrapper)
    expect(voidGymCard).toHaveBeenCalledTimes(1)
    expect(wrapper.get('.notice--warn').text()).toContain('作废结果未知')
    expect(wrapper.get('.badge').text()).toBe('生效中')
    // 核实只读：重读了一次详情，作废命令没有重发。
    expect(getGymCard).toHaveBeenCalledTimes(2)
  })

  it('作废结果未知但重读发现已作废：按成功呈现', async () => {
    const getGymCard = vi.fn()
      .mockResolvedValueOnce(DURATION)
      .mockResolvedValueOnce(VOIDED)
    const { wrapper } = await mountDetail('31', ADMIN, getGymCard,
      vi.fn().mockRejectedValue(failure(503, '处理结果未知，请核实后重试', 'OutcomeUnknownError', 'verify')))
    await confirmVoid(wrapper)
    expect(wrapper.get('.notice--ok').text()).toBe('已作废。')
    expect(wrapper.get('.badge').text()).toBe('已作废')
  })

  it('结果未知时提示旁提供「重新核实」：只重读详情，读到已作废就按成功呈现', async () => {
    const getGymCard = vi.fn()
      .mockResolvedValueOnce(DURATION)
      .mockResolvedValueOnce(DURATION)
      .mockResolvedValueOnce(VOIDED)
    const { wrapper, voidGymCard } = await mountDetail('31', ADMIN, getGymCard,
      vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。')))
    await confirmVoid(wrapper)
    const notice = wrapper.get('.notice--warn')
    expect(notice.text()).toContain('这张卡仍是生效中。重新核实只查询状态，不会再提交作废。')
    // 重新核实只读：点按钮重读详情，作废命令不再发。
    await notice.get('button').trigger('click')
    await flushPromises()
    expect(getGymCard).toHaveBeenCalledTimes(3)
    expect(voidGymCard).toHaveBeenCalledTimes(1)
    expect(wrapper.get('.notice--ok').text()).toBe('已作废。')
    expect(wrapper.find('.notice__actions').exists()).toBe(false)
  })

  it('作废结果未知且重读也失败：重试加载成功发现已作废后，不再出现互相矛盾的提示', async () => {
    const getGymCard = vi.fn()
      .mockResolvedValueOnce(DURATION)
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(VOIDED)
    const { wrapper } = await mountDetail('31', ADMIN, getGymCard,
      vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。')))
    await confirmVoid(wrapper)
    // 重读失败：错误态接管详情，但待核实的说明仍显示在它上方，且不断言「仍是生效中」。
    expect(wrapper.get('[role="alert"]').text()).toContain('健身卡详情加载失败')
    expect(wrapper.get('.notice--warn').text()).toContain('作废结果未知')
    expect(wrapper.text()).not.toContain('这张卡仍是生效中')
    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(wrapper.get('.badge').text()).toBe('已作废')
    expect(wrapper.get('.notice--ok').text()).toBe('已作废。')
    expect(wrapper.text()).not.toContain('作废结果未知')
  })

  it('作废结果未知且重读也失败：重试加载成功仍生效时，提示与状态一致', async () => {
    const getGymCard = vi.fn()
      .mockResolvedValueOnce(DURATION)
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(DURATION)
    const { wrapper } = await mountDetail('31', ADMIN, getGymCard,
      vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。')))
    await confirmVoid(wrapper)
    expect(wrapper.get('[role="alert"]').text()).toContain('健身卡详情加载失败')
    expect(wrapper.get('.notice--warn').text()).toContain('暂时读不到这张卡的状态')
    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(wrapper.get('.badge').text()).toBe('生效中')
    expect(wrapper.get('.notice--warn').text()).toContain('这张卡仍是生效中')
    expect(wrapper.text()).not.toContain('暂时读不到')
  })

  it('确认作废后请求返回前按钮禁用，期间只发出一次作废请求', async () => {
    let releaseVoid: (view: GymCardView) => void = () => {}
    const voidGymCard = vi.fn().mockImplementation(() => new Promise<GymCardView>(resolve => { releaseVoid = resolve }))
    const { wrapper, voidGymCard: voidCall } = await mountDetail('31', ADMIN, vi.fn().mockResolvedValue(DURATION), voidGymCard)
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

  it('加载失败与 404 显示原因并可重试；畸形响应体按格式不正确处理', async () => {
    const getGymCard = vi.fn()
      .mockRejectedValueOnce(failure(404, '健身房卡不存在', 'NotFoundError'))
      .mockResolvedValueOnce(DURATION)
    const { wrapper } = await mountDetail('999', MEMBER, getGymCard)
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('健身卡详情加载失败')
    expect(alert.text()).toContain('健身房卡不存在')
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.get('dl.kv dd').text()).toBe('31')

    const malformed = await mountDetail('31', MEMBER, vi.fn().mockResolvedValue({ id: '31' }))
    expect(malformed.wrapper.get('[role="alert"]').text()).toContain('服务返回的权益数据格式不正确。')
  })
})
