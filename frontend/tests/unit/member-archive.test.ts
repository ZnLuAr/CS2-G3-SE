import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import MemberDetailPage from '../../src/features/members/pages/MemberDetailPage.vue'
import { appContextKey } from '../../src/app/context'
import { memberApiKey, type MemberApi, type MemberView } from '../../src/features/members/api'
import { entitlementApiKey, type EntitlementApi } from '../../src/features/products/entitlements/api'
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

// 单元测试固定在 UTC+8 运行（vitest.config.ts 的 test.env.TZ），时间断言用 formatDateTime 作期望值。
const CREATED = '2026-10-19T12:00:00Z'
const UPDATED = '2026-10-26T12:00:00Z'
const ARCHIVED = '2026-11-01T12:00:00Z'
const RECEPTIONIST: Actor = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const MEMBER: Actor = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const ALICE: MemberView = { id: '1043', name: '林晓棠', phone: '13900000002', status: 'active', archivedAt: null, createdAt: CREATED, updatedAt: UPDATED }
const ARCHIVED_ALICE: MemberView = { ...ALICE, status: 'archived', archivedAt: ARCHIVED }
// 详情页的健身资格摘要区在挂载时就会请求；给一个生效中的空资格即可。

const EVE: MemberView = { id: '14', name: 'Eve', phone: null, status: 'archived', archivedAt: ARCHIVED, createdAt: CREATED, updatedAt: UPDATED }
const WANG: MemberView = { id: '2044', name: '王大力', phone: null, status: 'active', archivedAt: null, createdAt: CREATED, updatedAt: UPDATED }
const ARCHIVED_WANG: MemberView = { ...WANG, status: 'archived', archivedAt: ARCHIVED }

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', recordId: string | null = null) {
  return new ApiError({ message, action, errorType, requestId: null, recordId }, status)
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (error: unknown) => void
  const promise = new Promise<T>((done, fail) => { resolve = done; reject = fail })
  return { promise, resolve, reject }
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  getMember: ReturnType<typeof vi.fn>
  setMemberStatus: ReturnType<typeof vi.fn>
  invalidate: ReturnType<typeof vi.spyOn>
}

async function mountDetail(
  url: string,
  actor: Actor,
  getMember = vi.fn().mockResolvedValue(ALICE),
  setMemberStatus = vi.fn().mockResolvedValue(ARCHIVED_ALICE),
): Promise<Harness> {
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
  const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
  const wrapper = mount(MemberDetailPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [memberApiKey as symbol]: { listMembers: vi.fn(), getMemberByRequest: vi.fn(), getMember, setMemberStatus } as unknown as MemberApi,
        // 详情页合并了权益单元的资格摘要：装配一个只回空摘要的替身，归档用例不核对摘要内容。
        [entitlementApiKey as symbol]: {
          listGymCards: vi.fn(), getGymCard: vi.fn(), voidGymCard: vi.fn(),
          listPackages: vi.fn(), getPackage: vi.fn(), voidPackage: vi.fn(),
          getGymMembership: vi.fn().mockResolvedValue(undefined),
        } as unknown as EntitlementApi,
        [appContextKey as symbol]: { auth: reactive({ actor }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, getMember, setMemberStatus, invalidate }
}

/** 管理员打开归档确认对话框并确认提交（对话框在详情面板外，确认按钮是 dialog 内唯一的 btn-danger / btn-secondary）。 */
async function confirmDialog(wrapper: VueWrapper, confirmClass: '.btn-danger' | '.btn-secondary'): Promise<void> {
  await wrapper.get('.member-detail-actions button').trigger('click')
  await wrapper.get(`.dialog__actions ${confirmClass}`).trigger('click')
  await flushPromises()
}

describe('会员归档与恢复（模拟响应）', () => {
  it('管理员看到「归档档案」危险按钮，前台与会员看不到；详情面板内「修改资料」仍是唯一主按钮', async () => {
    const { wrapper } = await mountDetail('/front/members/1043', ADMIN)
    const archive = wrapper.get('.member-detail-actions button')
    expect(archive.text()).toBe('归档档案')
    expect(archive.classes()).toContain('btn-danger')
    // 主按钮计数限定在详情面板内：确认对话框常驻 DOM 且不在该容器里。
    expect(wrapper.findAll('.sheet.detail .btn-primary')).toHaveLength(1)
    expect(wrapper.get('.sheet.detail .btn-primary').text()).toBe('修改资料')

    const front = await mountDetail('/front/members/1043', RECEPTIONIST)
    expect(front.wrapper.find('.member-detail-actions button').exists()).toBe(false)
    const member = await mountDetail('/profile', MEMBER, vi.fn().mockResolvedValue({ ...ALICE, id: '12' }))
    expect(member.wrapper.find('.member-detail-actions button').exists()).toBe(false)
    expect(member.wrapper.find('.btn-primary').exists()).toBe(false)
  })

  it('已归档会员 + 管理员看到「恢复档案」次按钮', async () => {
    const { wrapper } = await mountDetail('/front/members/14', ADMIN, vi.fn().mockResolvedValue(EVE))
    const restore = wrapper.get('.member-detail-actions button')
    expect(restore.text()).toBe('恢复档案')
    expect(restore.classes()).toContain('btn-secondary')
    expect(wrapper.findAll('.sheet.detail .btn-primary')).toHaveLength(1)
  })

  it('确认对话框写明目标会员与后果；取消只关闭对话框不提交，恢复文案与归档不同', async () => {
    const { wrapper, setMemberStatus } = await mountDetail('/front/members/1043', ADMIN)
    await wrapper.get('.member-detail-actions button').trigger('click')
    expect(wrapper.get('.dialog__title').text()).toBe('归档档案？')
    const message = wrapper.get('.dialog__message').text()
    expect(message).toContain('林晓棠')
    expect(message).toContain('1043')
    expect(message).toContain('保留全部历史与账号关联')
    expect(message).toContain('不能再购买产品或新建预约')
    // 取消是主按钮：关闭后命令没有发出。
    await wrapper.get('.dialog__actions .btn-primary').trigger('click')
    await flushPromises()
    expect(setMemberStatus).not.toHaveBeenCalled()

    const archived = await mountDetail('/front/members/14', ADMIN, vi.fn().mockResolvedValue(EVE))
    await archived.wrapper.get('.member-detail-actions button').trigger('click')
    expect(archived.wrapper.get('.dialog__title').text()).toBe('恢复档案？')
    expect(archived.wrapper.get('.dialog__message').text()).toContain('恢复后可以重新购买产品与预约')
  })

  it('归档成功：ok 提示、徽标与归档时间随写入的详情缓存更新，会员列表缓存按账号失效，修改资料仍在', async () => {
    const { wrapper, queryClient, setMemberStatus, invalidate } = await mountDetail('/front/members/1043', ADMIN)
    await confirmDialog(wrapper, '.btn-danger')
    expect(setMemberStatus).toHaveBeenCalledWith('1043', 'archived')
    expect(wrapper.get('.notice--ok').text()).toContain('已归档 林晓棠。')
    expect(wrapper.get('.member-card .badge').text()).toBe('已归档')
    expect(wrapper.findAll('dl.kv dt').map(dt => dt.text())).toContain('归档时间')
    expect(queryClient.getQueryData(['member', '4', '1043'])).toEqual(ARCHIVED_ALICE)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['members', '4'] })
    expect(wrapper.get('.sheet.detail .btn-primary').text()).toBe('修改资料')
  })

  it('待核实（仍是原状态）后点「重新归档」固定重发原目标：两次调用参数相同，第二次成功进入成功态', async () => {
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockResolvedValueOnce(ALICE)
      .mockResolvedValueOnce(ARCHIVED_ALICE)
    const setMemberStatus = vi.fn()
      .mockRejectedValueOnce(failure(503, '提交结果未知，请核实', 'OutcomeUnknownError', 'verify', '1043'))
      .mockResolvedValueOnce(ARCHIVED_ALICE)
    const { wrapper } = await mountDetail('/front/members/1043', ADMIN, getMember, setMemberStatus)
    await confirmDialog(wrapper, '.btn-danger')
    // 自动核实返回原状态：停在「暂时无法确认」，说明指向「刷新核对」按钮。
    expect(wrapper.get('.notice--warn').text()).toContain('暂时无法确认这次归档是否成功，请点“刷新核对”核对结果后再决定是否重新归档。')
    const actions = wrapper.get('.notice__actions').findAll('button')
    expect(actions.map(button => button.text())).toEqual(['刷新核对', '重新归档'])
    await actions[1]!.trigger('click')
    await flushPromises()
    // 重新归档没有在中间态上翻转方向：两次都是归档。
    expect(setMemberStatus.mock.calls).toEqual([['1043', 'archived'], ['1043', 'archived']])
    expect(wrapper.get('.notice--ok').text()).toContain('已归档 林晓棠。')
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
  })

  it('待核实态下重新提交被明确拒绝（403）：待核实记录放回，缓存过期处理仍在', async () => {
    // 第三次及以后的读取（放回触发的详情重读）返回原档案，页面停在正常的资料态。
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockResolvedValueOnce(ALICE)
      .mockResolvedValue(ALICE)
    const setMemberStatus = vi.fn()
      .mockRejectedValueOnce(failure(503, '提交结果未知，请核实', 'OutcomeUnknownError', 'verify', '1043'))
      .mockRejectedValueOnce(failure(403, '当前角色不能归档或恢复会员', 'PermissionDenied'))
    const { wrapper, invalidate } = await mountDetail('/front/members/1043', ADMIN, getMember, setMemberStatus)
    await confirmDialog(wrapper, '.btn-danger')
    expect(wrapper.get('.notice--warn').text()).toContain('暂时无法确认这次归档是否成功')
    const invalidatedBefore = invalidate.mock.calls.length
    const memberExpiryCalls = () => invalidate.mock.calls
      .filter((call: [{ queryKey?: unknown }]) => JSON.stringify(call[0]?.queryKey) === JSON.stringify(['member', '4', '1043'])).length
    // 重新提交被明确拒绝：错误说明照常显示，上一条待核实记录放回，两个动作按钮仍在。
    await wrapper.get('.notice__actions').findAll('button')[1]!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--err').text()).toContain('当前角色不能归档或恢复会员')
    expect(wrapper.get('.notice--warn').text()).toContain('暂时无法确认这次归档是否成功')
    expect(wrapper.get('.notice__actions').findAll('button').map(button => button.text())).toEqual(['刷新核对', '重新归档'])
    // 放回触发的详情重读拿到原档案，页面不进「会员资料刷新失败」。
    expect(wrapper.text()).not.toContain('会员资料刷新失败')
    // 放回的同时让该会员的详情与列表缓存过期。
    expect(invalidate.mock.calls.length).toBeGreaterThan(invalidatedBefore)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['member', '4', '1043'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['members', '4'] })
    // 带着未解决的命令离开页面：仍让该会员的详情缓存过期。
    const expired = memberExpiryCalls()
    wrapper.unmount()
    expect(memberExpiryCalls()).toBeGreaterThan(expired)
  })

  it('恢复方向的待核实态：说明与动作按钮都按「恢复」命名', async () => {
    const getMember = vi.fn()
      .mockResolvedValueOnce(EVE)
      .mockResolvedValueOnce(EVE)
    const setMemberStatus = vi.fn()
      .mockRejectedValue(failure(503, '提交结果未知，请核实', 'OutcomeUnknownError', 'verify', '14'))
    const { wrapper } = await mountDetail('/front/members/14', ADMIN, getMember, setMemberStatus)
    await confirmDialog(wrapper, '.btn-secondary')
    expect(wrapper.get('.notice--warn').text()).toContain('暂时无法确认这次恢复是否成功，请点“刷新核对”核对结果后再决定是否重新恢复。')
    expect(wrapper.get('.notice__actions').findAll('button').map(button => button.text())).toEqual(['刷新核对', '重新恢复'])
  })

  it('403 显示后端说明，数据与按钮状态不变', async () => {
    const setMemberStatus = vi.fn().mockRejectedValue(failure(403, '当前角色不能归档或恢复会员', 'PermissionDenied'))
    const { wrapper } = await mountDetail('/front/members/1043', ADMIN, vi.fn().mockResolvedValue(ALICE), setMemberStatus)
    await confirmDialog(wrapper, '.btn-danger')
    expect(wrapper.get('.notice--err').text()).toContain('当前角色不能归档或恢复会员')
    expect(wrapper.get('.member-card__name').text()).toBe('林晓棠')
    const archive = wrapper.get('.member-detail-actions button')
    expect(archive.attributes('disabled')).toBeUndefined()
    expect(archive.text()).toBe('归档档案')
  })

  it('404 重新拉详情：页面按既有逻辑替换为「没有找到这名会员」', async () => {
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockRejectedValueOnce(failure(404, '会员档案不存在', 'NotFoundError'))
    const setMemberStatus = vi.fn().mockRejectedValue(failure(404, '会员档案不存在', 'NotFoundError'))
    const { wrapper, getMember: detail } = await mountDetail('/front/members/1043', ADMIN, getMember, setMemberStatus)
    await confirmDialog(wrapper, '.btn-danger')
    await flushPromises()
    expect(detail).toHaveBeenCalledTimes(2)
    expect(wrapper.get('[role="alert"]').text()).toContain('没有找到这名会员')
    expect(wrapper.find('.member-card').exists()).toBe(false)
  })

  it('结果未知带 recordId：自动核实查到目标状态按成功处理，命令不自动重发', async () => {
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockResolvedValueOnce(ARCHIVED_ALICE)
    const setMemberStatus = vi.fn().mockRejectedValue(failure(503, '提交结果未知，请核实', 'OutcomeUnknownError', 'verify', '1043'))
    const { wrapper, getMember: detail } = await mountDetail('/front/members/1043', ADMIN, getMember, setMemberStatus)
    await confirmDialog(wrapper, '.btn-danger')
    await flushPromises()
    expect(setMemberStatus).toHaveBeenCalledTimes(1)
    expect(detail).toHaveBeenCalledTimes(2)
    expect(detail.mock.calls[1]![0]).toBe('1043')
    expect(wrapper.get('.notice--ok').text()).toContain('已归档 林晓棠。')
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
  })

  it('核实仍是原状态：warn 提示给「刷新核对」「重新归档」，点「刷新核对」查到目标状态后转成功', async () => {
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockResolvedValueOnce(ALICE)
      .mockResolvedValueOnce(ARCHIVED_ALICE)
    const setMemberStatus = vi.fn().mockRejectedValue(failure(503, '提交结果未知，请核实', 'OutcomeUnknownError', 'verify', '1043'))
    const { wrapper } = await mountDetail('/front/members/1043', ADMIN, getMember, setMemberStatus)
    await confirmDialog(wrapper, '.btn-danger')
    expect(wrapper.get('.notice--warn').text()).toContain('暂时无法确认这次归档是否成功，请点“刷新核对”核对结果后再决定是否重新归档。')
    const refresh = wrapper.get('.notice__actions').findAll('button')[0]!
    expect(refresh.text()).toBe('刷新核对')
    await refresh.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--ok').text()).toContain('已归档 林晓棠。')
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
  })

  it('结果未知且没有 recordId：同样给出两个动作，「刷新核对」按本页会员编号核实', async () => {
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(ARCHIVED_ALICE)
    const setMemberStatus = vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。'))
    const { wrapper } = await mountDetail('/front/members/1043', ADMIN, getMember, setMemberStatus)
    await confirmDialog(wrapper, '.btn-danger')
    // 第一次核实失败（网络错误）：停在待核实态。
    expect(wrapper.get('.notice--warn').text()).toContain('暂时无法确认这次归档是否成功，请点“刷新核对”核对结果后再决定是否重新归档。')
    const refresh = wrapper.get('.notice__actions').findAll('button')[0]!
    await refresh.trigger('click')
    await flushPromises()
    // 没有后端编号时按本页编号 '1043' 直读核实（不带取消信号），查到目标状态按成功。
    expect(getMember).toHaveBeenCalledWith('1043')
    expect(wrapper.get('.notice--ok').text()).toContain('已归档 林晓棠。')
  })

  it('迟到结果：页面卸载时相关缓存已过期，迟到的成功不写页面状态也不写详情缓存，明确失败不提示不动缓存', async () => {
    // 幕一：迟到的成功。
    const first = deferred<MemberView>()
    const { wrapper, queryClient, invalidate } = await mountDetail(
      '/front/members/1043', ADMIN, vi.fn().mockResolvedValue(ALICE), vi.fn().mockReturnValue(first.promise),
    )
    await confirmDialog(wrapper, '.btn-danger')
    wrapper.unmount()
    // 卸载时命令在途：详情与列表缓存立刻过期，30 秒内再进来也会重查。
    expect(queryClient.getQueryState(['member', '4', '1043'])?.isInvalidated).toBe(true)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['members', '4'] })
    first.resolve(ARCHIVED_ALICE)
    await flushPromises()
    // 迟到的成功不写页面状态（页面已不在），也不写详情缓存——这份档案可能盖掉这期间别的写入（例如保存的修改资料）。
    expect(queryClient.getQueryData(['member', '4', '1043'])).toEqual(ALICE)
    expect(queryClient.getQueryState(['member', '4', '1043'])?.isInvalidated).toBe(true)

    // 幕二：迟到的 403。
    const second = deferred<MemberView>()
    const harness = await mountDetail(
      '/front/members/1043', ADMIN, vi.fn().mockResolvedValue(ALICE), vi.fn().mockReturnValue(second.promise),
    )
    await confirmDialog(harness.wrapper, '.btn-danger')
    harness.wrapper.unmount()
    expect(harness.queryClient.getQueryState(['member', '4', '1043'])?.isInvalidated).toBe(true)
    second.reject(failure(403, '当前角色不能归档或恢复会员', 'PermissionDenied'))
    await flushPromises()
    expect(harness.queryClient.getQueryData(['member', '4', '1043'])).toEqual(ALICE)
  })

  it('路由参数原地切换到另一名会员：成功提示与待核实态被清空，页面显示新会员', async () => {
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockResolvedValueOnce(WANG)
      .mockResolvedValueOnce(WANG)
      .mockResolvedValueOnce(ALICE)
    const setMemberStatus = vi.fn()
      .mockResolvedValueOnce(ARCHIVED_ALICE)
      .mockRejectedValueOnce(failure(503, '提交结果未知，请核实', 'OutcomeUnknownError', 'verify', '2044'))
    const { wrapper, router } = await mountDetail('/front/members/1043', ADMIN, getMember, setMemberStatus)
    await confirmDialog(wrapper, '.btn-danger')
    expect(wrapper.find('.notice--ok').exists()).toBe(true)
    await router.push('/front/members/2044')
    await flushPromises()
    expect(wrapper.find('.notice').exists()).toBe(false)
    expect(wrapper.get('.member-card__name').text()).toBe('王大力')

    // 新会员的归档提交进入待核实态后切回原会员：待核实提示同样清空。
    await confirmDialog(wrapper, '.btn-danger')
    await flushPromises()
    expect(wrapper.find('.notice--warn').exists()).toBe(true)
    await router.push('/front/members/1043')
    await flushPromises()
    expect(wrapper.find('.notice').exists()).toBe(false)
    expect(wrapper.get('.member-card__name').text()).toBe('林晓棠')
  })

  it('命令在途时路由参数切到另一名会员：新页面没有提示，旧会员的详情缓存被置为过期、没有写入', async () => {
    const first = deferred<MemberView>()
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockResolvedValueOnce(WANG)
    const { wrapper, router, queryClient } = await mountDetail(
      '/front/members/1043', ADMIN, getMember, vi.fn().mockReturnValue(first.promise),
    )
    await confirmDialog(wrapper, '.btn-danger')
    await router.push('/front/members/2044')
    await flushPromises()
    // 切换时命令在途：旧会员的详情缓存被置为过期（列表缓存同样），不再保持 30 秒新鲜。
    expect(queryClient.getQueryState(['member', '4', '1043'])?.isInvalidated).toBe(true)
    first.resolve(ARCHIVED_ALICE)
    await flushPromises()
    // 新会员页面没有成功提示，也没有被重新填上的待核实态。
    expect(wrapper.find('.notice').exists()).toBe(false)
    expect(wrapper.get('.member-card__name').text()).toBe('王大力')
    // 迟到的成功不写旧会员的详情缓存，只再失效一次。
    expect(queryClient.getQueryData(['member', '4', '1043'])).toEqual(ALICE)
    expect(queryClient.getQueryState(['member', '4', '1043'])?.isInvalidated).toBe(true)
  })

  it('A 的命令在途时切到 B 并发起 B 的命令，A 先返回：B 仍进行中不能再发，B 返回后正常进入成功态', async () => {
    const first = deferred<MemberView>()
    const second = deferred<MemberView>()
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockResolvedValueOnce(WANG)
    const setMemberStatus = vi.fn()
      .mockReturnValueOnce(first.promise)
      .mockReturnValueOnce(second.promise)
    const { wrapper, router, queryClient } = await mountDetail('/front/members/1043', ADMIN, getMember, setMemberStatus)
    await confirmDialog(wrapper, '.btn-danger')
    await router.push('/front/members/2044')
    await flushPromises()
    // 切换已清掉 A 的进行中，B 的命令可以发起；提交期间按钮禁用。
    await confirmDialog(wrapper, '.btn-danger')
    expect(wrapper.get('.member-detail-actions button').text()).toBe('正在归档…')
    expect(wrapper.get('.member-detail-actions button').attributes('disabled')).toBeDefined()
    // A 的命令先返回：清不掉 B 的进行中，按钮仍禁用，页面也没有 A 的提示。
    first.resolve(ARCHIVED_ALICE)
    await flushPromises()
    expect(wrapper.get('.member-detail-actions button').text()).toBe('正在归档…')
    expect(wrapper.get('.member-detail-actions button').attributes('disabled')).toBeDefined()
    expect(wrapper.find('.notice').exists()).toBe(false)
    // A 的迟到成功不写详情缓存（保持切换时失效后的旧值）。
    expect(queryClient.getQueryData(['member', '4', '1043'])).toEqual(ALICE)
    // B 的命令返回：正常进入成功态。
    second.resolve(ARCHIVED_WANG)
    await flushPromises()
    expect(wrapper.get('.notice--ok').text()).toContain('已归档 王大力。')
    expect(queryClient.getQueryData(['member', '4', '2044'])).toEqual(ARCHIVED_WANG)
  })

  it('同一会员新一次命令的核实新发读取：不等同键在途的旧核实', async () => {
    const oldVerify = deferred<MemberView>()
    const newVerify = deferred<MemberView>()
    // getMember 按编号分流：对 '1043' 依次是初载、第一次命令的自动核实（挂起）、切回后的重载、
    // 第二次命令的自动核实（挂起）；对 '2044'（路过加载）返回王大力。
    let seq1043 = 0
    const getMember = vi.fn((id: string) => {
      if (id === '2044') return Promise.resolve(WANG)
      seq1043 += 1
      if (seq1043 === 1) return Promise.resolve(ALICE)
      if (seq1043 === 2) return oldVerify.promise
      if (seq1043 === 3) return Promise.resolve(ALICE)
      return newVerify.promise
    })
    const setMemberStatus = vi.fn()
      .mockRejectedValueOnce(failure(503, '提交结果未知，请核实', 'OutcomeUnknownError', 'verify', '1043'))
      .mockRejectedValueOnce(failure(503, '提交结果未知，请核实', 'OutcomeUnknownError', 'verify', '1043'))
    const { wrapper, router } = await mountDetail('/front/members/1043', ADMIN, getMember, setMemberStatus)
    await confirmDialog(wrapper, '.btn-danger')
    // 第一次命令的自动核实挂起中：停在「正在查询操作结果…」。
    expect(wrapper.get('.notice--warn').text()).toContain('正在查询操作结果…')
    // 原地切到另一名会员再切回来：第一次核实仍在途，回来后缓存已过期、重新加载。
    await router.push('/front/members/2044')
    await flushPromises()
    await router.push('/front/members/1043')
    await flushPromises()
    const beforeSecondCommand = getMember.mock.calls.filter(([id]) => id === '1043').length
    await confirmDialog(wrapper, '.btn-danger')
    // 第二次命令的自动核实必须新发一次读取，而不是等到第一次核实那个在途的旧读取。
    const callsFor1043 = getMember.mock.calls.filter(([id]) => id === '1043')
    expect(callsFor1043.length).toBe(beforeSecondCommand + 1)
    expect(callsFor1043.at(-1)![0]).toBe('1043')
    // 新发的读取查到目标状态：按成功处理；第一次核实始终没返回也不影响。
    newVerify.resolve(ARCHIVED_ALICE)
    await flushPromises()
    expect(wrapper.get('.notice--ok').text()).toContain('已归档 林晓棠。')
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
  })

  it('被替换的核实返回后不改新一次核实的阶段：旧核实先返回仍停在查询中，新核实返回后转成功', async () => {
    const oldVerify = deferred<MemberView>()
    const newVerify = deferred<MemberView>()
    // getMember 依次是：A 初始加载、A 的自动核实（挂起）、B 初始加载、B 的自动核实（挂起）。
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockReturnValueOnce(oldVerify.promise)
      .mockResolvedValueOnce(WANG)
      .mockReturnValueOnce(newVerify.promise)
    const setMemberStatus = vi.fn()
      .mockRejectedValueOnce(failure(503, '提交结果未知，请核实', 'OutcomeUnknownError', 'verify', '1043'))
      .mockRejectedValueOnce(failure(503, '提交结果未知，请核实', 'OutcomeUnknownError', 'verify', '2044'))
    const { wrapper, router } = await mountDetail('/front/members/1043', ADMIN, getMember, setMemberStatus)
    await confirmDialog(wrapper, '.btn-danger')
    // A 的自动核实挂起中：停在「正在查询操作结果…」。
    expect(wrapper.get('.notice--warn').text()).toContain('正在查询操作结果…')
    await router.push('/front/members/2044')
    await flushPromises()
    await confirmDialog(wrapper, '.btn-danger')
    // B 的自动核实也挂起中。
    expect(wrapper.get('.notice--warn').text()).toContain('正在查询操作结果…')
    // A 的旧核实先返回（原状态）：不改 B 的核实阶段，B 仍在查询中、两个动作按钮仍禁用。
    oldVerify.resolve(ALICE)
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('正在查询操作结果…')
    const actions = wrapper.get('.notice__actions').findAll('button')
    expect(actions.map(button => button.attributes('disabled'))).toEqual(['', ''])
    // B 的核实返回目标状态：转成功。
    newVerify.resolve(ARCHIVED_WANG)
    await flushPromises()
    expect(wrapper.get('.notice--ok').text()).toContain('已归档 王大力。')
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
  })

  it('被替换的核实以形状不符的响应返回时不改新一次核实的阶段', async () => {
    const oldVerify = deferred<unknown>()
    const newVerify = deferred<MemberView>()
    // getMember 依次是：A 初始加载、A 的自动核实（挂起）、B 初始加载、B 的自动核实（挂起）。
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockReturnValueOnce(oldVerify.promise as unknown as MemberView)
      .mockResolvedValueOnce(WANG)
      .mockReturnValueOnce(newVerify.promise)
    const setMemberStatus = vi.fn()
      .mockRejectedValueOnce(failure(503, '提交结果未知，请核实', 'OutcomeUnknownError', 'verify', '1043'))
      .mockRejectedValueOnce(failure(503, '提交结果未知，请核实', 'OutcomeUnknownError', 'verify', '2044'))
    const { wrapper, router } = await mountDetail('/front/members/1043', ADMIN, getMember, setMemberStatus)
    await confirmDialog(wrapper, '.btn-danger')
    // A 的自动核实挂起中：停在「正在查询操作结果…」。
    expect(wrapper.get('.notice--warn').text()).toContain('正在查询操作结果…')
    await router.push('/front/members/2044')
    await flushPromises()
    await confirmDialog(wrapper, '.btn-danger')
    // B 的自动核实也挂起中。
    expect(wrapper.get('.notice--warn').text()).toContain('正在查询操作结果…')
    // A 的旧核实以形状不符的响应（不是会员对象）返回：这个分支在归属不成立时不能把新核实的阶段
    // 改回空闲，否则 B 的「正在查询操作结果…」会提前换成两个可用的动作按钮。
    oldVerify.resolve({})
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('正在查询操作结果…')
    const actions = wrapper.get('.notice__actions').findAll('button')
    expect(actions.map(button => button.attributes('disabled'))).toEqual(['', ''])
    expect(wrapper.find('.notice--ok').exists()).toBe(false)
    // B 的核实返回目标状态：照常转成功。
    newVerify.resolve(ARCHIVED_WANG)
    await flushPromises()
    expect(wrapper.get('.notice--ok').text()).toContain('已归档 王大力。')
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
  })

  it('被替换的核实以异常结束时（网络错误或超时）不改新一次核实的阶段', async () => {
    const oldVerify = deferred<MemberView>()
    const newVerify = deferred<MemberView>()
    // getMember 依次是：A 初始加载、A 的自动核实（挂起）、B 初始加载、B 的自动核实（挂起）。
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockReturnValueOnce(oldVerify.promise)
      .mockResolvedValueOnce(WANG)
      .mockReturnValueOnce(newVerify.promise)
    const setMemberStatus = vi.fn()
      .mockRejectedValueOnce(failure(503, '提交结果未知，请核实', 'OutcomeUnknownError', 'verify', '1043'))
      .mockRejectedValueOnce(failure(503, '提交结果未知，请核实', 'OutcomeUnknownError', 'verify', '2044'))
    const { wrapper, router } = await mountDetail('/front/members/1043', ADMIN, getMember, setMemberStatus)
    await confirmDialog(wrapper, '.btn-danger')
    // A 的自动核实挂起中：停在「正在查询操作结果…」。
    expect(wrapper.get('.notice--warn').text()).toContain('正在查询操作结果…')
    await router.push('/front/members/2044')
    await flushPromises()
    await confirmDialog(wrapper, '.btn-danger')
    // B 的自动核实也挂起中。
    expect(wrapper.get('.notice--warn').text()).toContain('正在查询操作结果…')
    // A 的旧核实以异常结束（网络错误或超时，核实读取被拒绝）：这个分支在归属不成立时不能把新核实
    // 的阶段改回空闲，否则 B 的「正在查询操作结果…」会提前换成两个可用的动作按钮。
    oldVerify.reject(failure(null, '暂时无法连接服务，请稍后重试。'))
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('正在查询操作结果…')
    const actions = wrapper.get('.notice__actions').findAll('button')
    expect(actions.map(button => button.attributes('disabled'))).toEqual(['', ''])
    expect(wrapper.find('.notice--ok').exists()).toBe(false)
    // B 的核实返回目标状态：照常转成功。
    newVerify.resolve(ARCHIVED_WANG)
    await flushPromises()
    expect(wrapper.get('.notice--ok').text()).toContain('已归档 王大力。')
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
  })

  it('带待核实态卸载：该会员的详情缓存与会员列表缓存都置为过期', async () => {
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockReturnValueOnce(deferred<MemberView>().promise)
    const setMemberStatus = vi.fn()
      .mockRejectedValueOnce(failure(503, '提交结果未知，请核实', 'OutcomeUnknownError', 'verify', '1043'))
    const { wrapper, queryClient, invalidate } = await mountDetail('/front/members/1043', ADMIN, getMember, setMemberStatus)
    await confirmDialog(wrapper, '.btn-danger')
    // 自动核实挂起中（待核实态未解决）卸载。
    expect(wrapper.get('.notice--warn').text()).toContain('正在查询操作结果…')
    wrapper.unmount()
    expect(queryClient.getQueryState(['member', '4', '1043'])?.isInvalidated).toBe(true)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['member', '4', '1043'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['members', '4'] })
  })

  it('带在途命令卸载：同样让该会员的详情与列表缓存过期', async () => {
    const post = deferred<MemberView>()
    const { wrapper, queryClient, invalidate } = await mountDetail(
      '/front/members/1043', ADMIN, vi.fn().mockResolvedValue(ALICE), vi.fn().mockReturnValue(post.promise),
    )
    await confirmDialog(wrapper, '.btn-danger')
    wrapper.unmount()
    expect(queryClient.getQueryState(['member', '4', '1043'])?.isInvalidated).toBe(true)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['member', '4', '1043'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['members', '4'] })
  })

  it('归档成功先取消在途的详情查询再写缓存：挂起的旧响应随后返回，缓存仍是已归档', async () => {
    const staleRefresh = deferred<MemberView>()
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockReturnValueOnce(staleRefresh.promise)
    const { wrapper, queryClient } = await mountDetail(
      '/front/members/1043', ADMIN, getMember, vi.fn().mockResolvedValue(ARCHIVED_ALICE),
    )
    // 窗口重新可见触发的后台刷新在归档提交前发出，挂起中。
    const refreshing = queryClient.refetchQueries({ queryKey: ['member'] })
    refreshing.catch(() => {})
    await confirmDialog(wrapper, '.btn-danger')
    // 归档成功：写缓存前先取消了在途的详情查询，缓存是已归档，成功提示照常。
    expect(queryClient.getQueryData(['member', '4', '1043'])).toEqual(ARCHIVED_ALICE)
    expect(wrapper.get('.notice--ok').text()).toContain('已归档 林晓棠。')
    // 挂起的旧响应（归档提交前读出的有效状态）随后返回：不再写进缓存。
    staleRefresh.resolve(ALICE)
    await flushPromises()
    await refreshing.catch(() => {})
    expect(queryClient.getQueryData(['member', '4', '1043'])).toEqual(ARCHIVED_ALICE)
    expect(wrapper.get('.member-card .badge').text()).toBe('已归档')
  })

  it('确认对话框开着时详情刷新显示状态已变：对话框关闭不提交，重新点按钮按新状态确认', async () => {
    // 防的是对话框内容随刷新漂移：开着时一次后台刷新带回别的管理员的归档结果，对话框不经用户操作
    // 从「归档」变成「恢复」，确认发出与用户本意相反的目标。
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockResolvedValueOnce(ARCHIVED_ALICE)
    const setMemberStatus = vi.fn().mockResolvedValue(ARCHIVED_ALICE)
    const { wrapper, queryClient } = await mountDetail('/front/members/1043', ADMIN, getMember, setMemberStatus)
    await wrapper.get('.member-detail-actions button').trigger('click')
    expect(wrapper.get('.dialog__title').text()).toBe('归档档案？')
    // 模拟对话框开着时一次后台刷新带回了别的管理员的归档结果：对话框自己关掉，不提交。
    await queryClient.refetchQueries({ queryKey: ['member', '4', '1043'] })
    await flushPromises()
    expect(wrapper.get('dialog').attributes('open')).toBeUndefined()
    expect(setMemberStatus).not.toHaveBeenCalled()
    // 刷新后按钮换方向：重新点开，按已归档的状态确认恢复。
    const restore = wrapper.get('.member-detail-actions button')
    expect(restore.text()).toBe('恢复档案')
    await restore.trigger('click')
    expect(wrapper.get('.dialog__title').text()).toBe('恢复档案？')
    expect(wrapper.get('.dialog__message').text()).toContain('将恢复会员 林晓棠（编号 1043）')
    await wrapper.get('.dialog__actions .btn-secondary').trigger('click')
    await flushPromises()
    expect(setMemberStatus).toHaveBeenCalledTimes(1)
    expect(setMemberStatus).toHaveBeenCalledWith('1043', 'active')
  })

  it('归档请求在途期间详情缓存被后台刷新写过：不用返回的档案覆盖，详情缓存失效后重取到最新档案', async () => {
    // 防的是迟到响应覆盖在途写入：归档已在服务端提交、响应还在途时，别的操作者改了联系方式，
    // 后台刷新已经把新号码写进缓存，迟到的归档响应再把旧号码写回去（修改资料页共用这个缓存）。
    const post = deferred<MemberView>()
    const latest = { ...ARCHIVED_ALICE, phone: '13800000000' }
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockResolvedValueOnce({ ...ALICE, phone: '13800000000' })
      .mockResolvedValueOnce(latest)
    const setMemberStatus = vi.fn().mockReturnValue(post.promise)
    const { wrapper, queryClient } = await mountDetail('/front/members/1043', ADMIN, getMember, setMemberStatus)
    await confirmDialog(wrapper, '.btn-danger')
    await flushPromises()
    expect(setMemberStatus).toHaveBeenCalledTimes(1)
    // 命令在途时的后台刷新：别人改了联系方式（状态仍有效），写进缓存并显示。
    await queryClient.refetchQueries({ queryKey: ['member', '4', '1043'] })
    await flushPromises()
    expect(queryClient.getQueryData(['member', '4', '1043'])).toEqual({ ...ALICE, phone: '13800000000' })
    // 命令返回的是提交时的档案（联系方式是旧的）：不覆盖，只失效重取到最新档案。
    post.resolve(ARCHIVED_ALICE)
    await flushPromises()
    expect(getMember).toHaveBeenCalledTimes(3)
    expect(queryClient.getQueryData(['member', '4', '1043'])).toEqual(latest)
    expect(wrapper.get('.notice--ok').text()).toContain('已归档 林晓棠。')
    expect(wrapper.get('.member-card .badge').text()).toBe('已归档')
  })

  it('核实读取在途期间详情缓存被写过：同样只失效重取，不覆盖', async () => {
    // 核实路径的同一件事：自动核实的读取挂起时别的查询写了缓存，查到目标状态后同样不覆盖那份。
    const setMemberStatus = vi.fn().mockRejectedValue(failure(503, '提交结果未知，请核实', 'OutcomeUnknownError', 'verify', '1043'))
    const verify = deferred<MemberView>()
    const latest = { ...ARCHIVED_ALICE, phone: '13800000000' }
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockReturnValueOnce(verify.promise)
      .mockResolvedValueOnce(latest)
    const { wrapper, queryClient } = await mountDetail('/front/members/1043', ADMIN, getMember, setMemberStatus)
    await confirmDialog(wrapper, '.btn-danger')
    await flushPromises()
    expect(wrapper.get('.member-status-pending').text()).toContain('正在查询操作结果…')
    // 核实读取在途时别的查询写了缓存（别人改了联系方式）。
    queryClient.setQueryData(['member', '4', '1043'], { ...ALICE, phone: '13800000000' })
    await flushPromises()
    verify.resolve(ARCHIVED_ALICE)
    await flushPromises()
    expect(getMember).toHaveBeenCalledTimes(3)
    expect(queryClient.getQueryData(['member', '4', '1043'])).toEqual(latest)
    expect(wrapper.get('.notice--ok').text()).toContain('已归档 林晓棠。')
  })

  it('重新提交被明确拒绝后刷新核对：仍无法确认时错误提示保留，查到目标状态后换成成功提示', async () => {
    // 防的是错误提示滞留：上一轮「重新归档」被明确拒绝（403）后，刷新核对仍无法确认时错误提示保留
    // （说明被拒的原因），查到目标状态得出成功结论时随之一并清掉，不再压在成功提示上方。
    const getMember = vi.fn()
      .mockResolvedValueOnce(ALICE)
      .mockResolvedValueOnce(ALICE)
      .mockResolvedValueOnce(ALICE)
      .mockResolvedValueOnce(ALICE)
      .mockResolvedValueOnce(ARCHIVED_ALICE)
    const setMemberStatus = vi.fn()
      .mockRejectedValueOnce(failure(503, '提交结果未知，请核实', 'OutcomeUnknownError', 'verify', '1043'))
      .mockRejectedValueOnce(failure(403, '当前角色不能归档或恢复会员', 'PermissionDenied'))
    const { wrapper } = await mountDetail('/front/members/1043', ADMIN, getMember, setMemberStatus)
    await confirmDialog(wrapper, '.btn-danger')
    expect(wrapper.get('.member-status-pending').text()).toContain('暂时无法确认这次归档是否成功')
    // 重新归档被明确拒绝：错误说明与待核实提示条同时在。
    await wrapper.get('.notice__actions').findAll('button')[1]!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--err').text()).toContain('当前角色不能归档或恢复会员')
    expect(wrapper.find('.member-status-pending').exists()).toBe(true)
    // 刷新核对仍是原状态：错误提示保留。
    await wrapper.get('.notice__actions').findAll('button')[0]!.trigger('click')
    await flushPromises()
    expect(wrapper.find('.notice--err').exists()).toBe(true)
    expect(wrapper.find('.member-status-pending').exists()).toBe(true)
    // 再次刷新核对查到目标状态：换成成功提示，错误提示与待核实提示条都消失。
    await wrapper.get('.notice__actions').findAll('button')[0]!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--ok').text()).toContain('已归档 林晓棠。')
    expect(wrapper.find('.notice--err').exists()).toBe(false)
    expect(wrapper.find('.member-status-pending').exists()).toBe(false)
  })
})
