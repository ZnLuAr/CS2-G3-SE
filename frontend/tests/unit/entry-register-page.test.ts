import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createPinia } from 'pinia'
import EntryRegisterPage from '../../src/features/sales/entries/pages/EntryRegisterPage.vue'
import { appContextKey } from '../../src/app/context'
import { pendingSpecs } from '../../src/app/pendingOperations'
import { createPendingCommandsStore, pendingKey, type PendingCommand, type PendingCommandsStore } from '../../src/shared/pendingCommands'
import { entryApiKey, type EntryApi, type EntryView } from '../../src/features/sales/entries/api'
import { entitlementApiKey, type EntitlementApi, type GymCardView, type GymMembershipView } from '../../src/features/products/entitlements/api'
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

const STAMP = '2026-12-10T01:30:00Z'
const RECEPTIONIST: Actor = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const REQUEST_ID = '550e8400-e29b-41d4-a716-446655440000'

const MEMBER: MemberView = { id: '12', name: '顾清言', phone: '13800000001', status: 'active', archivedAt: null, createdAt: STAMP, updatedAt: STAMP }
const MEMBERS_PAGE = { items: [MEMBER], total: 1, page: 1, pageSize: 10 }
const MEMBERSHIP: GymMembershipView = { memberId: '12', businessDate: '2026-12-10', isMember: true, eligibleCardIds: ['31', '32'] }
const NO_MEMBERSHIP: GymMembershipView = { memberId: '12', businessDate: '2026-12-10', isMember: false, eligibleCardIds: [] }

const CARDS = {
  items: [
    {
      kind: 'duration', id: '31', memberId: '12', productId: '5', name: '标准年卡',
      validDays: 365, startPolicy: 'immediate', validFrom: '2026-11-01', validUntil: '2027-10-31',
      status: 'active',
      origin: { originKind: 'purchase', saleOrderId: '88', saleItemId: '101' },
      createdAt: STAMP, updatedAt: STAMP,
    },
    {
      kind: 'visit', id: '32', memberId: '12', productId: '6', name: '30 次卡',
      totalEntries: 30, remainingEntries: 27, status: 'active',
      origin: { originKind: 'purchase', saleOrderId: '88', saleItemId: '102' },
      createdAt: STAMP, updatedAt: STAMP,
    },
    // 不在资格名单里的卡不出现在候选里。
    {
      kind: 'duration', id: '33', memberId: '12', productId: '5', name: '未生效月卡',
      validDays: 30, startPolicy: 'immediate', validFrom: '2026-12-11', validUntil: '2027-01-10',
      status: 'active',
      origin: { originKind: 'purchase', saleOrderId: '89', saleItemId: '103' },
      createdAt: STAMP, updatedAt: STAMP,
    },
  ] as GymCardView[],
  total: 3, page: 1, pageSize: 100,
}

function durationEntry(overrides: Partial<EntryView> = {}): EntryView {
  return {
    id: '60', memberId: '12', businessDate: '2026-12-10', enteredAt: STAMP, operatorId: '3',
    authorization: {
      kind: 'duration_gym_card', entryId: '60', memberId: '12',
      businessDate: '2026-12-10', gymCardId: '31', authorizedAt: STAMP,
    },
    ...overrides,
  }
}

function visitEntry(overrides: Partial<EntryView> = {}): EntryView {
  return {
    id: '61', memberId: '12', businessDate: '2026-12-10', enteredAt: STAMP, operatorId: '3',
    authorization: {
      kind: 'visit_gym_card', entryId: '61', memberId: '12',
      businessDate: '2026-12-10', gymCardId: '32', remainingEntries: 26, authorizedAt: STAMP,
    },
    ...overrides,
  }
}

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId: null }, status)
}

interface Harness {
  root: VueWrapper
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  registerEntry: ReturnType<typeof vi.fn>
  getTodayEntry: ReturnType<typeof vi.fn>
  getEntryByRequest: ReturnType<typeof vi.fn>
  listGymCards: ReturnType<typeof vi.fn>
  getGymMembership: ReturnType<typeof vi.fn>
  getMember: ReturnType<typeof vi.fn>
  listMembers: ReturnType<typeof vi.fn>
  pendingCommands: PendingCommandsStore
  queryClient: QueryClient
}

interface MountOptions {
  actor?: Actor
  registerEntry?: ReturnType<typeof vi.fn>
  getTodayEntry?: ReturnType<typeof vi.fn>
  getEntryByRequest?: ReturnType<typeof vi.fn>
  listGymCards?: ReturnType<typeof vi.fn>
  getGymMembership?: ReturnType<typeof vi.fn>
  getMember?: ReturnType<typeof vi.fn>
  listMembers?: ReturnType<typeof vi.fn>
  seed?: PendingCommand[]
  /** 默认用 jsdom 的 sessionStorage；要模拟存储写入失败时换成自己的实现。 */
  storage?: Storage
  /** 挂载前的初始地址（默认不带会员编号）；要测地址栏直进的路径时传入。 */
  initialPath?: string
}

const STORED_ENTRY: PendingCommand = {
  requestId: REQUEST_ID, operation: 'register_entry',
  input: { memberId: '12', source: { kind: 'visit_gym_card', gymCardId: '32' } },
  savedAt: '2026-12-10T01:20:00.000Z',
}

async function mountEntry(options: MountOptions = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/front/entries', component: EntryRegisterPage },
      { path: '/front/members', component: { template: '<div>会员列表</div>' } },
    ],
  })
  const initial = router.resolve(options.initialPath ?? '/front/entries').href
  router.push(initial)
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const actor = options.actor ?? RECEPTIONIST
  const storage = options.storage ?? sessionStorage
  for (const record of options.seed ?? []) storage.setItem(pendingKey(actor.accountId, record), JSON.stringify(record))
  const pendingCommands = createPendingCommandsStore({ storage, specs: pendingSpecs })(createPinia())
  const registerEntry = options.registerEntry ?? vi.fn().mockResolvedValue(visitEntry())
  const getTodayEntry = options.getTodayEntry ?? vi.fn().mockResolvedValue(null)
  const getEntryByRequest = options.getEntryByRequest ?? vi.fn().mockResolvedValue(visitEntry())
  const listGymCards = options.listGymCards ?? vi.fn().mockResolvedValue(CARDS)
  const getGymMembership = options.getGymMembership ?? vi.fn().mockResolvedValue(MEMBERSHIP)
  const getMember = options.getMember ?? vi.fn().mockResolvedValue(MEMBER)
  const listMembers = options.listMembers ?? vi.fn().mockResolvedValue(MEMBERS_PAGE)
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [entryApiKey as symbol]: { registerEntry, getTodayEntry, getEntryByRequest } as unknown as EntryApi,
        [entitlementApiKey as symbol]: { listGymCards, getGymMembership } as unknown as EntitlementApi,
        [memberApiKey as symbol]: { getMember, listMembers } as unknown as MemberApi,
        [appContextKey as symbol]: {
          auth: reactive({ actor }), fatalMessage: ref<string | null>(null), pendingCommands, pendingSpecs,
        },
      },
    },
  })
  await flushPromises()
  return {
    root: wrapper, page: wrapper.findComponent(EntryRegisterPage), router,
    registerEntry, getTodayEntry, getEntryByRequest, listGymCards, getGymMembership, getMember, listMembers,
    pendingCommands, queryClient,
  }
}

function storedKeys(): string[] {
  return Array.from({ length: sessionStorage.length }, (_, index) => sessionStorage.key(index) ?? '')
}

const primaryTexts = (page: VueWrapper) => page.findAll('.btn-primary').map(button => button.text())

/** 走 MemberPicker 定位会员：输入编号后提交，进入已选态。 */
async function locate(page: VueWrapper, memberId = '12'): Promise<void> {
  await page.get('#picker-member-id').setValue(memberId)
  await page.get('form').trigger('submit')
  await flushPromises()
}

/** 选中一个来源单选（key 形如 `visit_gym_card:32`），返回该单选元素。 */
async function pickSource(page: VueWrapper, key: string): Promise<void> {
  const radio = page.get(`input[name="entry-source"][value="${key}"]`)
  await radio.setValue(true)
  await flushPromises()
}

async function submit(page: VueWrapper): Promise<void> {
  await page.findAll('button').find(button => button.text() === '登记入场')!.trigger('click')
  await flushPromises()
}

beforeEach(() => sessionStorage.clear())

describe('入场登记页（模拟响应）', () => {
  it('未选会员：左栏是选会员面板与定位主按钮，右栏提示先选择会员，不发起任何查询', async () => {
    const { page, getTodayEntry, getGymMembership, listGymCards } = await mountEntry()
    expect(page.text()).toContain('先选择会员')
    expect(primaryTexts(page)).toEqual(['定位会员'])
    expect(getTodayEntry).not.toHaveBeenCalled()
    expect(getGymMembership).not.toHaveBeenCalled()
    expect(listGymCards).not.toHaveBeenCalled()
  })

  it('定位会员后：显示会员上下文与资格摘要，候选来源与资格名单取交集，选好来源前「登记入场」禁用', async () => {
    const { page } = await mountEntry()
    await locate(page)
    expect(page.text()).toContain('顾清言（编号 12）')
    expect(page.text()).toContain('健身资格：生效中（可用来源 2 张）')
    // 资格名单里没有 33：候选只有年卡与次卡。
    const radios = page.findAll('input[name="entry-source"]')
    expect(radios.map(radio => (radio.element as HTMLInputElement).value)).toEqual(['duration_gym_card:31', 'visit_gym_card:32'])
    expect(page.text()).toContain('剩余 27 / 30 次')
    expect(page.text()).toContain('入场将扣减 1 次')
    const submitButton = () => page.findAll('button').find(button => button.text() === '登记入场')!
    expect(submitButton().attributes('disabled')).toBeDefined()
    await pickSource(page, 'visit_gym_card:32')
    expect(submitButton().attributes('disabled')).toBeUndefined()
  })

  it('今日已有入场记录：右栏直接展示首次记录，不再加载候选或提供登记表单', async () => {
    const { page, listGymCards } = await mountEntry({ getTodayEntry: vi.fn().mockResolvedValue(visitEntry()) })
    await locate(page)
    expect(page.get('.entry-outcome__title').text()).toBe('今日已入场')
    expect(page.get('.kv').text()).toContain('扣减后剩余')
    expect(page.get('.kv').text()).toContain('26 次')
    expect(page.find('input[name="entry-source"]').exists()).toBe(false)
    expect(primaryTexts(page)).toEqual([])
    expect(listGymCards).not.toHaveBeenCalled()
  })

  it('没有可作为来源的生效卡：显示空态；资格查询失败先重试资格', async () => {
    const empty = await mountEntry({ getGymMembership: vi.fn().mockResolvedValue(NO_MEMBERSHIP) })
    await locate(empty.page)
    expect(empty.page.text()).toContain('今天没有可用的入场来源')
    expect(empty.page.find('input[name="entry-source"]').exists()).toBe(false)

    const failed = await mountEntry({ getGymMembership: vi.fn().mockRejectedValue(failure(500, '服务暂时不可用')) })
    await locate(failed.page)
    expect(failed.page.text()).toContain('资格查询失败')
    expect(failed.page.text()).toContain('重试')
  })

  it('今日记录读取失败：显示「今日入场查询失败」，点「重试」后重新查询并恢复表单', async () => {
    const getTodayEntry = vi.fn()
      .mockRejectedValueOnce(failure(500, '服务暂时不可用'))
      .mockResolvedValueOnce(null)
    const { page } = await mountEntry({ getTodayEntry })
    await locate(page)
    expect(page.text()).toContain('今日入场查询失败')
    expect(page.text()).toContain('服务暂时不可用')
    expect(page.find('input[name="entry-source"]').exists()).toBe(false)

    await page.findAll('button').find(button => button.text() === '重试')!.trigger('click')
    await flushPromises()
    expect(getTodayEntry).toHaveBeenCalledTimes(2)
    expect(page.text()).not.toContain('今日入场查询失败')
    expect(page.findAll('input[name="entry-source"]')).toHaveLength(2)
  })

  it('候选来源读取失败：显示「可用来源加载失败」，点「重试」后恢复候选', async () => {
    const listGymCards = vi.fn()
      .mockRejectedValueOnce(failure(500, '服务暂时不可用'))
      .mockResolvedValueOnce(CARDS)
    const { page } = await mountEntry({ listGymCards })
    await locate(page)
    expect(page.text()).toContain('可用来源加载失败')
    expect(page.text()).toContain('服务暂时不可用')
    expect(page.find('input[name="entry-source"]').exists()).toBe(false)

    await page.findAll('button').find(button => button.text() === '重试')!.trigger('click')
    await flushPromises()
    expect(listGymCards).toHaveBeenCalledTimes(2)
    expect(page.findAll('input[name="entry-source"]')).toHaveLength(2)
  })

  it('提交被 404 拒绝：显示后端原句并恢复表单，记录清除', async () => {
    const registerEntry = vi.fn().mockRejectedValue(failure(404, '会员不存在或已归档'))
    const { page } = await mountEntry({ registerEntry })
    await locate(page)
    await pickSource(page, 'visit_gym_card:32')
    await submit(page)
    expect(page.get('.notice--err').text()).toBe('会员不存在或已归档')
    expect(storedKeys()).toEqual([])
    expect(page.findAll('button').some(button => button.text() === '登记入场')).toBe(true)
  })

  it('会员详情 404：显示「没有找到这名会员」，不渲染资格与来源', async () => {
    const { page } = await mountEntry({ getMember: vi.fn().mockRejectedValue(failure(404, '会员不存在')) })
    await locate(page)
    expect(page.text()).toContain('没有找到这名会员')
    expect(page.text()).toContain('这名会员的档案不存在，或当前账号无法查看。')
    expect(page.text()).not.toContain('健身资格')
    expect(page.find('input[name="entry-source"]').exists()).toBe(false)
  })

  it('会员详情 500：显示错误与重试，点「重试」后恢复', async () => {
    const getMember = vi.fn()
      .mockRejectedValueOnce(failure(500, '服务暂时不可用'))
      .mockResolvedValueOnce(MEMBER)
    const { page } = await mountEntry({ getMember })
    await locate(page)
    expect(page.text()).toContain('会员资料加载失败')
    expect(page.text()).toContain('服务暂时不可用')
    expect(page.find('input[name="entry-source"]').exists()).toBe(false)

    await page.findAll('button').find(button => button.text() === '重试')!.trigger('click')
    await flushPromises()
    expect(getMember).toHaveBeenCalledTimes(2)
    expect(page.text()).toContain('顾清言（编号 12）')
    expect(page.findAll('input[name="entry-source"]')).toHaveLength(2)
  })

  it('提交成功：显示「登记成功」结果卡与扣减后余额，待核实记录清除，今日记录、候选与卡详情缓存失效', async () => {
    const { page, queryClient } = await mountEntry()
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await locate(page)
    await pickSource(page, 'visit_gym_card:32')
    await submit(page)
    expect(page.get('.entry-outcome__title').text()).toBe('登记成功')
    expect(page.get('.entry-outcome__hint').text()).toContain('本次登记已按这个来源建立')
    expect(page.get('.kv').text()).toContain('26 次')
    expect(storedKeys()).toEqual([])
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['entry-today', '3'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['gym-cards', '3'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['gym-card', '3'] })
    // 一页至多一个可见主按钮；成功后表单区消失。
    expect(page.findAll('button').some(button => button.text() === '登记入场')).toBe(false)
  })

  it('409 明确拒绝：显示后端原句并恢复表单，候选与资格缓存失效；改选来源后重试用新请求编号', async () => {
    const registerEntry = vi.fn()
      .mockRejectedValueOnce(failure(409, '次卡余额不足'))
      .mockResolvedValueOnce(visitEntry())
    const { page, queryClient } = await mountEntry({ registerEntry })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await locate(page)
    await pickSource(page, 'visit_gym_card:32')
    await submit(page)
    const first = registerEntry.mock.calls[0]![1] as string
    expect(page.get('.notice--err').text()).toBe('次卡余额不足')
    expect(storedKeys()).toEqual([])
    expect(page.findAll('button').some(button => button.text() === '登记入场')).toBe(true)
    // 拒绝后候选与资格的缓存一并失效，下一次读取能看到作废或余额变化后的状态。
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['gym-cards', '3'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['gym-membership', '3'] })

    // 换一张卡重试：新的提交、新的请求编号。
    await pickSource(page, 'duration_gym_card:31')
    await submit(page)
    expect(registerEntry).toHaveBeenCalledTimes(2)
    expect(registerEntry.mock.calls[1]![1]).not.toBe(first)
    expect(registerEntry.mock.calls[1]![0]).toEqual({ memberId: '12', source: { kind: 'duration_gym_card', gymCardId: '31' } })
    expect(page.get('.entry-outcome__title').text()).toBe('登记成功')
    expect(storedKeys()).toEqual([])
  })

  it('结果未知（503 verify）：进入待核实面板并自动按同一编号核实，核实期间按钮禁用；查到后显示「找到入场记录」并清记录', async () => {
    const registerEntry = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify'))
    let resolveVerify!: (value: EntryView) => void
    const getEntryByRequest = vi.fn().mockReturnValue(new Promise<EntryView>(resolve => { resolveVerify = resolve }))
    const { page } = await mountEntry({ registerEntry, getEntryByRequest })
    await locate(page)
    await pickSource(page, 'visit_gym_card:32')
    await submit(page)
    // 发送时记录已写入存储，随后自动核实用同一编号；核实挂起期间停在待核实面板，按钮显示核实中并禁用。
    expect(registerEntry).toHaveBeenCalledTimes(1)
    const requestId = registerEntry.mock.calls[0]![1] as string
    expect(getEntryByRequest).toHaveBeenCalledWith(requestId)
    expect(page.get('.entry-pending__title').text()).toBe('入场登记结果待核实')
    const verifyingButton = page.findAll('button').find(button => button.text() === '正在核实…')
    expect(verifyingButton).toBeDefined()
    expect(verifyingButton!.attributes('disabled')).toBeDefined()
    resolveVerify(visitEntry())
    await flushPromises()
    expect(page.get('.entry-outcome__title').text()).toBe('找到入场记录')
    expect(page.get('.entry-outcome__hint').text()).toContain('核实结果')
    expect(storedKeys()).toEqual([])
  })

  it('结果未知且自动核实也失败：停在待核实面板提示暂时无法核实，记录保留；稍后核实成功显示「找到入场记录」且不重发登记', async () => {
    const registerEntry = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const getEntryByRequest = vi.fn()
      .mockRejectedValueOnce(failure(500, '服务暂时不可用'))
      .mockResolvedValueOnce(visitEntry())
    const { page } = await mountEntry({ registerEntry, getEntryByRequest })
    await locate(page)
    await pickSource(page, 'visit_gym_card:32')
    await submit(page)
    expect(page.get('.entry-pending__title').text()).toBe('入场登记结果待核实')
    expect(page.get('.entry-pending__message').text()).toContain('会员 12')
    expect(page.get('.notice--err').text()).toContain('暂时无法核实，请稍后再查')
    expect(storedKeys()).toHaveLength(1)
    expect(page.findAll('button').some(button => button.text() === '登记入场')).toBe(false)
    // 稍后再点核实：查到记录显示「找到入场记录」，登记接口自始至终只调用过一次。
    await page.findAll('button').find(button => button.text() === '按请求编号核实')!.trigger('click')
    await flushPromises()
    expect(page.get('.entry-outcome__title').text()).toBe('找到入场记录')
    expect(registerEntry).toHaveBeenCalledTimes(1)
    expect(storedKeys()).toEqual([])
  })

  it('结果未知且核实 404：移除记录并提示本次登记未建立，可重新选择来源登记（新请求编号）', async () => {
    const registerEntry = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockResolvedValueOnce(visitEntry())
    const getEntryByRequest = vi.fn().mockRejectedValueOnce(failure(404, '该请求编号没有对应的入场结果'))
    const { page } = await mountEntry({ registerEntry, getEntryByRequest })
    await locate(page)
    await pickSource(page, 'visit_gym_card:32')
    await submit(page)
    const first = registerEntry.mock.calls[0]![1] as string
    expect(page.get('.notice--err').text()).toContain('本次登记未建立')
    expect(storedKeys()).toEqual([])
    expect(page.findAll('button').some(button => button.text() === '登记入场')).toBe(true)

    await pickSource(page, 'duration_gym_card:31')
    await submit(page)
    expect(registerEntry.mock.calls[1]![1]).not.toBe(first)
    expect(page.get('.entry-outcome__title').text()).toBe('登记成功')
  })

  it('刷新恢复：进入页面时已有本账号的待核实记录，直接进待核实面板并自动核实一次；期间没有「登记入场」按钮', async () => {
    const getEntryByRequest = vi.fn().mockRejectedValue(failure(500, '服务暂时不可用'))
    const { page } = await mountEntry({ seed: [STORED_ENTRY], getEntryByRequest })
    expect(page.get('.entry-pending__title').text()).toBe('入场登记结果待核实')
    expect(page.get('.entry-pending__message').text()).toContain('会员 12')
    expect(page.get('.entry-pending__message').text()).toContain('次卡')
    expect(page.findAll('button').some(button => button.text() === '登记入场')).toBe(false)
    expect(getEntryByRequest).toHaveBeenCalledWith(REQUEST_ID)
    // 核实本身失败（5xx）：说明暂时无法核实，记录保留，可再点「按请求编号核实」。
    expect(page.get('.notice--err').text()).toContain('暂时无法核实')
    expect(storedKeys()).toEqual([pendingKey('3', STORED_ENTRY)])

    await page.findAll('button').find(button => button.text() === '按请求编号核实')!.trigger('click')
    await flushPromises()
    expect(getEntryByRequest).toHaveBeenCalledTimes(2)
    expect(storedKeys()).toEqual([pendingKey('3', STORED_ENTRY)])
  })

  it('不带会员编号进入且已有本账号的待核实记录：地址栏带上记录里的会员编号，显示该会员的核实结果', async () => {
    const getEntryByRequest = vi.fn().mockResolvedValue(visitEntry())
    const { page, router } = await mountEntry({ seed: [STORED_ENTRY], getEntryByRequest })
    expect(router.currentRoute.value.query.memberId).toBe('12')
    expect(page.get('.entry-outcome__title').text()).toBe('找到入场记录')
    expect(page.text()).toContain('顾清言（编号 12）')
    expect(storedKeys()).toEqual([])
  })

  it('地址栏是别的会员而记录属于会员 12：进入时地址栏改对准记录里的会员，待核实内容随会员 12 显示', async () => {
    const getEntryByRequest = vi.fn().mockRejectedValue(failure(500, '服务暂时不可用'))
    const { page, router } = await mountEntry({ seed: [STORED_ENTRY], getEntryByRequest, initialPath: '/front/entries?memberId=15' })
    expect(router.currentRoute.value.query.memberId).toBe('12')
    expect(page.get('.entry-pending__title').text()).toBe('入场登记结果待核实')
    expect(page.get('.entry-pending__message').text()).toContain('会员 12')
  })

  it('登记成功后更换会员：新会员的页面不显示上一位会员的结果卡与表单提示，显示登记表单', async () => {
    const { page } = await mountEntry()
    await locate(page)
    await pickSource(page, 'visit_gym_card:32')
    await submit(page)
    expect(page.get('.entry-outcome__title').text()).toBe('登记成功')

    // 更换会员再定位另一位：结果卡与提示不跨会员保留，右栏回到登记表单。
    await page.findAll('button').find(button => button.text() === '更换会员')!.trigger('click')
    await flushPromises()
    await locate(page, '15')
    expect(page.text()).toContain('编号 15')
    expect(page.find('.entry-outcome').exists()).toBe(false)
    expect(page.find('.notice--err').exists()).toBe(false)
    expect(page.findAll('input[name="entry-source"]').length).toBeGreaterThan(0)
    expect(page.findAll('button').some(button => button.text() === '登记入场')).toBe(true)
  })

  it('提交在途时更换会员：迟到的成功结果不显示在新会员的页面，待核实记录照常清除', async () => {
    let releaseRegister!: (value: EntryView) => void
    const registerEntry = vi.fn().mockReturnValue(new Promise<EntryView>(resolve => { releaseRegister = resolve }))
    const { page, pendingCommands } = await mountEntry({ registerEntry })
    await locate(page)
    await pickSource(page, 'visit_gym_card:32')
    await submit(page)

    // 提交在途时换到会员 15：页面实例不卸载，迟到的定论不写进新会员的页面。
    await page.findAll('button').find(button => button.text() === '更换会员')!.trigger('click')
    await flushPromises()
    await locate(page, '15')
    releaseRegister(visitEntry())
    await flushPromises()
    expect(page.find('.entry-outcome').exists()).toBe(false)
    // 定论后阶段复位，会员 15 的表单可选来源，「登记入场」可点。
    expect(page.findAll('input[name="entry-source"]').length).toBeGreaterThan(0)
    await pickSource(page, 'visit_gym_card:32')
    const submitButton = page.findAll('button').find(button => button.text() === '登记入场')!
    expect(submitButton.attributes('disabled')).toBeUndefined()
    // 记录的清除是账号级动作，换了会员也照常执行。
    expect(pendingCommands.listFor('3')).toEqual([])
  })

  it('核实在途时更换会员：迟到的 404 不在新会员的页面显示提示，待核实记录照常清除', async () => {
    let rejectVerify!: (reason: unknown) => void
    const getEntryByRequest = vi.fn().mockReturnValue(new Promise<EntryView>((_, reject) => { rejectVerify = reject }))
    const { page, pendingCommands } = await mountEntry({ seed: [STORED_ENTRY], getEntryByRequest })
    expect(page.get('.entry-pending__title').text()).toBe('入场登记结果待核实')

    // 自动核实挂起时换到会员 15：404 的提示不带进新会员的页面。
    await page.findAll('button').find(button => button.text() === '更换会员')!.trigger('click')
    await flushPromises()
    await locate(page, '15')
    rejectVerify(failure(404, '该请求编号没有对应的入场结果'))
    await flushPromises()
    expect(page.find('.notice--err').exists()).toBe(false)
    expect(pendingCommands.listFor('3')).toEqual([])
    expect(page.findAll('input[name="entry-source"]').length).toBeGreaterThan(0)
  })

  it('提交在途时更换会员：迟到的 409 拒绝不带进新会员的页面，待核实记录照常清除、表单恢复', async () => {
    let rejectRegister!: (reason: unknown) => void
    const registerEntry = vi.fn().mockReturnValue(new Promise<EntryView>((_, reject) => { rejectRegister = reject }))
    const { page, pendingCommands } = await mountEntry({ registerEntry })
    await locate(page)
    await pickSource(page, 'visit_gym_card:32')
    await submit(page)
    // 提交在途时换到会员 15：后端对会员 12 这次登记的拒绝原句不写进新会员的页面。
    await page.findAll('button').find(button => button.text() === '更换会员')!.trigger('click')
    await flushPromises()
    await locate(page, '15')
    rejectRegister(failure(409, '次卡余额不足'))
    await flushPromises()
    expect(page.find('.notice--err').exists()).toBe(false)
    // 明确被拒绝后的恢复是账号级动作：记录清除，会员 15 的表单可以继续登记。
    expect(pendingCommands.listFor('3')).toEqual([])
    expect(page.findAll('input[name="entry-source"]').length).toBeGreaterThan(0)
  })

  it('核实在途时更换会员：迟到的 409 不在新会员的页面提示编号被占用，待核实记录照常清除', async () => {
    let rejectVerify!: (reason: unknown) => void
    const getEntryByRequest = vi.fn().mockReturnValue(new Promise<EntryView>((_, reject) => { rejectVerify = reject }))
    const { page, pendingCommands } = await mountEntry({ seed: [STORED_ENTRY], getEntryByRequest })
    expect(page.get('.entry-pending__title').text()).toBe('入场登记结果待核实')
    // 自动核实挂起时换到会员 15：409 的提示不带进新会员的页面。
    await page.findAll('button').find(button => button.text() === '更换会员')!.trigger('click')
    await flushPromises()
    await locate(page, '15')
    rejectVerify(failure(409, '该请求编号已用于其他内容，请使用新的请求编号'))
    await flushPromises()
    expect(page.find('.notice--err').exists()).toBe(false)
    expect(pendingCommands.listFor('3')).toEqual([])
    expect(page.findAll('input[name="entry-source"]').length).toBeGreaterThan(0)
  })

  it('被 409 拒绝后更换会员：新会员的页面不显示上一位会员的拒绝提示', async () => {
    const registerEntry = vi.fn().mockRejectedValueOnce(failure(409, '次卡余额不足'))
    const { page } = await mountEntry({ registerEntry })
    await locate(page)
    await pickSource(page, 'visit_gym_card:32')
    await submit(page)
    expect(page.get('.notice--err').text()).toBe('次卡余额不足')

    await page.findAll('button').find(button => button.text() === '更换会员')!.trigger('click')
    await flushPromises()
    await locate(page, '15')
    expect(page.find('.notice--err').exists()).toBe(false)
  })

  it('核实面板点「按请求编号核实」：查到后清记录；409 提示编号被占用并恢复表单', async () => {
    const getEntryByRequest = vi.fn()
      .mockRejectedValueOnce(failure(500, '服务暂时不可用'))
      .mockResolvedValueOnce(durationEntry())
    const { page } = await mountEntry({ seed: [STORED_ENTRY], getEntryByRequest })
    // 恢复时的自动核实失败（5xx）：面板保留，期间不能登记，用户可再点核实。
    expect(page.get('.notice--err').text()).toContain('暂时无法核实')
    expect(page.findAll('button').some(button => button.text() === '登记入场')).toBe(false)
    expect(storedKeys()).toEqual([pendingKey('3', STORED_ENTRY)])

    await page.findAll('button').find(button => button.text() === '按请求编号核实')!.trigger('click')
    await flushPromises()
    expect(getEntryByRequest).toHaveBeenCalledTimes(2)
    expect(page.get('.entry-outcome__title').text()).toBe('找到入场记录')
    expect(storedKeys()).toEqual([])

    const conflict = await mountEntry({ seed: [STORED_ENTRY], getEntryByRequest: vi.fn().mockRejectedValue(failure(409, '该请求编号已用于其他内容，请使用新的请求编号')) })
    expect(conflict.page.get('.notice--err').text()).toBe('请求编号已被其他操作使用，请重新提交。')
    expect(storedKeys()).toEqual([])
    expect(conflict.page.findAll('button').some(button => button.text() === '登记入场')).toBe(true)
  })

  it('浏览器存储不可用：不生成记录也不发请求，表单提示恢复存储', async () => {
    // 只实现 Storage 接口，本地存储写满时 setItem 抛错。
    const map = new Map<string, string>()
    const throwingStorage: Storage = {
      get length() { return map.size },
      key: index => [...map.keys()][index] ?? null,
      getItem: key => map.get(key) ?? null,
      setItem: () => { throw new DOMException('QuotaExceededError') },
      removeItem: key => { map.delete(key) },
      clear: () => { map.clear() },
    }
    const registerEntry = vi.fn()
    const { page } = await mountEntry({ registerEntry, storage: throwingStorage })
    await locate(page)
    await pickSource(page, 'visit_gym_card:32')
    await submit(page)
    expect(page.get('.notice--err').text()).toContain('浏览器存储不可用')
    expect(registerEntry).not.toHaveBeenCalled()
  })

  it('别的账号的待核实记录不被本页接管；离开确认只拦「已选来源未提交」', async () => {
    sessionStorage.setItem(pendingKey('9', STORED_ENTRY), JSON.stringify(STORED_ENTRY))
    const getEntryByRequest = vi.fn()
    const { page, router } = await mountEntry({ getEntryByRequest })
    await locate(page)
    expect(getEntryByRequest).not.toHaveBeenCalled()
    expect(page.find('.entry-pending').exists()).toBe(false)

    // 选好来源未提交：离开弹确认。
    await pickSource(page, 'visit_gym_card:32')
    const staying = router.push('/front/members')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/front/entries')
    const dialog = page.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('放弃已填写的内容？')
    await dialog.findAll('button').find(button => button.text() === '继续选择')!.trigger('click')
    await staying
    expect(router.currentRoute.value.path).toBe('/front/entries')

    // 放弃后离开。
    const leaving = router.push('/front/members')
    await flushPromises()
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await leaving
    expect(router.currentRoute.value.path).toBe('/front/members')
    expect(storedKeys()).toEqual([pendingKey('9', STORED_ENTRY)])
  })

  it('提交在途时离开页面，请求在卸载后才成功：记录保留给下次进入，重进时自动核实查到且不再发第二次 POST', async () => {
    let resolveRegister!: (value: EntryView) => void
    const registerEntry = vi.fn().mockReturnValue(new Promise<EntryView>(resolve => { resolveRegister = resolve }))
    const { root, page, router, getEntryByRequest } = await mountEntry({ registerEntry })
    await locate(page)
    await pickSource(page, 'visit_gym_card:32')
    await submit(page)
    const requestId = registerEntry.mock.calls[0]![1] as string
    // 提交在途：来源单选不可改，已经冻结的提交内容不会被换掉。
    const frozenRadio = page.find('input[name="entry-source"][value="visit_gym_card:32"]')
    expect((frozenRadio.element as HTMLInputElement).disabled).toBe(true)

    // 提交中直接离开（不弹确认），页面卸载。
    await router.push('/front/members')
    expect(router.currentRoute.value.path).toBe('/front/members')

    // 请求随后成功：卸载后的实例不清记录。
    resolveRegister(visitEntry())
    await flushPromises()
    expect(storedKeys()).toEqual([`gym.pending.3.register_entry.${requestId}`])

    // 重新进入（地址栏带会员编号）：接管记录并自动核实查到，不再发第二次 POST。
    await router.push('/front/entries?memberId=12')
    await flushPromises()
    const again = root.findComponent(EntryRegisterPage)
    expect(getEntryByRequest).toHaveBeenCalledWith(requestId)
    expect(registerEntry).toHaveBeenCalledTimes(1)
    expect(again.get('.entry-outcome__title').text()).toBe('找到入场记录')
    expect(storedKeys()).toEqual([])
  })
})
