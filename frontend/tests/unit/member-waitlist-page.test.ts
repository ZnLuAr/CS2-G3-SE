import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createPinia } from 'pinia'
import MemberWaitlistPage from '../../src/features/reservations/waitlist/pages/MemberWaitlistPage.vue'
import { appContextKey } from '../../src/app/context'
import { pendingSpecs } from '../../src/app/pendingOperations'
import { createPendingCommandsStore, pendingKey, type PendingCommand } from '../../src/shared/pendingCommands'
import { waitlistApiKey, type WaitlistApi, type WaitlistView } from '../../src/features/reservations/waitlist/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor } from '../../src/shared/api/types'

// jsdom 没有实现 <dialog> 的 showModal / close：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
})

const MEMBER: Actor = { accountId: '7', role: 'member', memberId: '12', coachId: null }

function entry(overrides: Partial<WaitlistView> = {}): WaitlistView {
  return {
    id: '5001', memberId: '12', sessionId: '9001', lessonPackageId: '34',
    status: 'waiting', bookingId: null, joinedAt: '2026-12-08T09:30:00Z', closedAt: null, queuePosition: 2,
    ...overrides,
  }
}

function pageOf(items: WaitlistView[]) {
  return { items, total: items.length, page: 1, pageSize: 20 }
}

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', errorType = 'HttpError') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  listWaitlist: ReturnType<typeof vi.fn>
  getWaitlist: ReturnType<typeof vi.fn>
  leaveWaitlist: ReturnType<typeof vi.fn>
  joinWaitlist: ReturnType<typeof vi.fn>
  getWaitlistByRequest: ReturnType<typeof vi.fn>
  queryClient: QueryClient
}

async function mountWaitlist(options: {
  listWaitlist?: ReturnType<typeof vi.fn>
  getWaitlist?: ReturnType<typeof vi.fn>
  leaveWaitlist?: ReturnType<typeof vi.fn>
  getWaitlistByRequest?: ReturnType<typeof vi.fn>
  seed?: PendingCommand[]
  query?: Record<string, string>
} = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/waitlist', component: MemberWaitlistPage },
      { path: '/sessions', component: { template: '<div>课程安排</div>' } },
      { path: '/sessions/:sessionId', component: { template: '<div>课次详情</div>' } },
      { path: '/bookings', component: { template: '<div>我的预约</div>' } },
    ],
  })
  router.push({ path: '/waitlist', query: options.query })
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  for (const record of options.seed ?? []) sessionStorage.setItem(pendingKey(MEMBER.accountId, record), JSON.stringify(record))
  const pendingCommands = createPendingCommandsStore({ storage: sessionStorage, specs: pendingSpecs })(createPinia())
  const api = {
    listWaitlist: options.listWaitlist ?? vi.fn().mockResolvedValue(pageOf([entry()])),
    getWaitlist: options.getWaitlist ?? vi.fn().mockResolvedValue(entry()),
    getWaitlistSummary: vi.fn().mockResolvedValue({ sessionId: '9001', waitingCount: 3 }),
    joinWaitlist: vi.fn(),
    leaveWaitlist: options.leaveWaitlist ?? vi.fn().mockResolvedValue(entry({ status: 'cancelled', queuePosition: null })),
    getWaitlistByRequest: options.getWaitlistByRequest ?? vi.fn().mockRejectedValue(failure(404, '没有对应的候补结果', 'continue', 'NotFound')),
  }
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [waitlistApiKey as symbol]: api as unknown as WaitlistApi,
        [appContextKey as symbol]: {
          auth: reactive({ actor: MEMBER }), fatalMessage: ref<string | null>(null), pendingCommands, pendingSpecs,
        },
      },
    },
  })
  await flushPromises()
  return {
    page: wrapper.findComponent(MemberWaitlistPage), router,
    listWaitlist: api.listWaitlist, getWaitlist: api.getWaitlist,
    leaveWaitlist: api.leaveWaitlist, joinWaitlist: api.joinWaitlist,
    getWaitlistByRequest: api.getWaitlistByRequest,
    queryClient,
  }
}

beforeEach(() => sessionStorage.clear())

describe('我的候补页（模拟响应）', () => {
  it('渲染列表：位置列显示「第 N 位」、课次链接到课次详情、状态徽标、排队中的行有退出入口；列表参数不带编号筛选', async () => {
    const { page, listWaitlist } = await mountWaitlist()
    expect(listWaitlist.mock.calls[0]![0]).toEqual({ page: 1, pageSize: 20 })
    const row = page.get('.waitlist-table tbody tr')
    expect(row.get('a.name').attributes('href')).toBe('/sessions/9001')
    expect(row.get('.c-status .badge').text()).toBe('排队中')
    expect(row.get('.c-position').text()).toContain('第 2 位')
    expect(row.findAll('button').map(button => button.text())).toEqual(['退出候补'])
    expect(page.text()).toContain('候补期间不占用课包课节')
  })

  it('非排队中的行：转正后给查看正式预约的入口，退出与关闭没有动作', async () => {
    const rows = [
      entry({ id: '5002', status: 'promoted', bookingId: '501', queuePosition: null }),
      entry({ id: '5003', status: 'cancelled', queuePosition: null }),
      entry({ id: '5004', status: 'closed', closedAt: '2026-12-08T11:00:00Z', queuePosition: null }),
    ]
    const { page } = await mountWaitlist({ listWaitlist: vi.fn().mockResolvedValue(pageOf(rows)) })
    const elements = page.findAll('.waitlist-table tbody tr')
    expect(elements[0]!.get('a.btn-secondary').attributes('href')).toBe('/bookings')
    expect(elements[1]!.get('.c-position').text()).toContain('—')
    expect(elements[1]!.find('button').exists()).toBe(false)
    expect(elements[2]!.find('button').exists()).toBe(false)
  })

  it('空列表区分「还没有候补记录」（带去课程安排的主按钮）与筛选无结果（只有清除筛选）', async () => {
    const empty = await mountWaitlist({ listWaitlist: vi.fn().mockResolvedValue(pageOf([])) })
    expect(empty.page.text()).toContain('还没有候补记录')
    expect(empty.page.get('a.btn-primary').attributes('href')).toBe('/sessions')

    const filtered = await mountWaitlist({
      listWaitlist: vi.fn().mockResolvedValue(pageOf([])),
      query: { status: 'cancelled' },
    })
    expect(filtered.page.text()).toContain('这个筛选条件下没有候补记录')
    expect(filtered.page.find('a.btn-primary').exists()).toBe(false)
    expect(filtered.page.findAll('button').map(button => button.text())).toContain('清除筛选')
  })

  it('状态分段点击立即写地址栏并按新条件重查；清除筛选恢复默认', async () => {
    const { page, router, listWaitlist } = await mountWaitlist()
    await page.findAll('.seg button').find(button => button.text() === '已退出')!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ status: 'cancelled' })
    expect(listWaitlist.mock.calls.at(-1)![0]).toMatchObject({ status: 'cancelled' })

    await page.findAll('button').find(button => button.text() === '清除筛选')!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect(listWaitlist.mock.calls.at(-1)![0]).toEqual({ page: 1, pageSize: 20 })
  })

  it('退出候补：确认对话框正文带课次编号与「重新加入将排到队尾」说明，确认后发退出命令并失效缓存', async () => {
    const { page, leaveWaitlist, queryClient } = await mountWaitlist()
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.get('.waitlist-table tbody tr').get('button').trigger('click')
    const dialog = page.get('dialog')
    expect(dialog.attributes('open')).toBeDefined()
    expect(dialog.get('.dialog__title').text()).toBe('退出候补？')
    expect(dialog.text()).toContain('课次编号 9001')
    expect(dialog.text()).toContain('退出后释放候补位置，重新加入将排到队尾。')
    await dialog.findAll('button').find(button => button.text() === '退出候补')!.trigger('click')
    await flushPromises()
    expect(leaveWaitlist).toHaveBeenCalledTimes(1)
    expect(leaveWaitlist.mock.calls[0]![0]).toBe('5001')
    expect(page.get('.notice--ok').text()).toBe('已退出候补。')
    expect(page.find('dialog[open]').exists()).toBe(false)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['waitlist'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['waitlistEntry', '7', '5001'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['sessionWaitlistSummary', '7', '9001'] })
  })

  it('退出被拒（409）：服务端文案显示在对话框内，输入区不关闭；同时失效列表让背景数据跟上', async () => {
    const { page, leaveWaitlist, queryClient } = await mountWaitlist({
      leaveWaitlist: vi.fn().mockRejectedValue(failure(409, '该候补已转正，不能退出')),
    })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.get('.waitlist-table tbody tr').get('button').trigger('click')
    await page.get('dialog').findAll('button').find(button => button.text() === '退出候补')!.trigger('click')
    await flushPromises()
    expect(leaveWaitlist).toHaveBeenCalledTimes(1)
    expect(page.get('dialog').get('.notice--err').text()).toBe('该候补已转正，不能退出')
    expect(page.find('dialog[open]').exists()).toBe(true)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['waitlist'] })
  })

  it('退出结果未知：整个流程只发一次退出命令，按候补编号重读详情；仍在队列时只陈述结论，再查一次仍只发 GET', async () => {
    const leaveWaitlist = vi.fn().mockRejectedValue(new TypeError('adapter crashed'))
    const getWaitlist = vi.fn().mockResolvedValue(entry())
    const { page } = await mountWaitlist({ leaveWaitlist, getWaitlist })
    await page.get('.waitlist-table tbody tr').get('button').trigger('click')
    await page.get('dialog').findAll('button').find(button => button.text() === '退出候补')!.trigger('click')
    // 退出后的自动核实要再等一个宏任务：连刷两次确保面板状态落定。
    await flushPromises()
    await flushPromises()
    expect(leaveWaitlist).toHaveBeenCalledTimes(1)
    expect(getWaitlist).toHaveBeenCalledTimes(1)
    expect(getWaitlist.mock.calls[0]![0]).toBe('5001')
    const panel = page.get('.notice--warn')
    expect(panel.text()).toContain('退出结果待核实')
    expect(panel.text()).toContain('这条候补仍在队列中')
    // 核实面板只有「再查一次」，没有重发退出的入口。
    expect(panel.findAll('button').map(button => button.text())).toEqual(['再查一次'])
    expect(page.find('dialog[open]').exists()).toBe(false)

    await panel.get('button').trigger('click')
    await flushPromises()
    expect(getWaitlist).toHaveBeenCalledTimes(2)
    expect(leaveWaitlist).toHaveBeenCalledTimes(1)
  })

  it('重读详情查到已退出：撤掉核实面板并给成功结论；查到转正给现状文案', async () => {
    const leaveWaitlist = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify'))
    const first = await mountWaitlist({
      leaveWaitlist,
      getWaitlist: vi.fn().mockResolvedValue(entry({ status: 'cancelled', queuePosition: null })),
    })
    await first.page.get('.waitlist-table tbody tr').get('button').trigger('click')
    await first.page.get('dialog').findAll('button').find(button => button.text() === '退出候补')!.trigger('click')
    await flushPromises()
    await flushPromises()
    expect(first.page.get('.notice--ok').text()).toBe('服务端记录：已退出候补。')
    expect(first.page.find('.notice--warn').exists()).toBe(false)

    sessionStorage.clear()
    const second = await mountWaitlist({
      leaveWaitlist,
      getWaitlist: vi.fn().mockResolvedValue(entry({ status: 'promoted', bookingId: '501', queuePosition: null })),
    })
    await second.page.get('.waitlist-table tbody tr').get('button').trigger('click')
    await second.page.get('dialog').findAll('button').find(button => button.text() === '退出候补')!.trigger('click')
    await flushPromises()
    await flushPromises()
    expect(second.page.get('.notice--warn').text()).toContain('该候补当前状态为「已转正」')
    expect(second.page.text()).not.toContain('退出结果待核实')
  })

  it('核实读取失败或形状不对：面板换成失败说明，可再查，仍不重发退出', async () => {
    const leaveWaitlist = vi.fn().mockRejectedValue(new TypeError('adapter crashed'))
    const { page } = await mountWaitlist({ leaveWaitlist, getWaitlist: vi.fn().mockRejectedValue(failure(500, '服务内部错误')) })
    await page.get('.waitlist-table tbody tr').get('button').trigger('click')
    await page.get('dialog').findAll('button').find(button => button.text() === '退出候补')!.trigger('click')
    await flushPromises()
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('暂时无法确认退出结果')
    expect(leaveWaitlist).toHaveBeenCalledTimes(1)

    sessionStorage.clear()
    const shaped = await mountWaitlist({ leaveWaitlist, getWaitlist: vi.fn().mockResolvedValue({ id: '5001' }) })
    await shaped.page.get('.waitlist-table tbody tr').get('button').trigger('click')
    await shaped.page.get('dialog').findAll('button').find(button => button.text() === '退出候补')!.trigger('click')
    await flushPromises()
    await flushPromises()
    expect(shaped.page.get('.notice--warn').text()).toContain('暂时无法确认退出结果')
    expect(leaveWaitlist).toHaveBeenCalledTimes(2)
  })

  it('2xx 但响应体不是合同形状的候补对象：结果按未知处理，不当作已退出', async () => {
    const { page, leaveWaitlist } = await mountWaitlist({
      leaveWaitlist: vi.fn().mockResolvedValue({ id: '5001' }),
    })
    await page.get('.waitlist-table tbody tr').get('button').trigger('click')
    await page.get('dialog').findAll('button').find(button => button.text() === '退出候补')!.trigger('click')
    await flushPromises()
    await flushPromises()
    expect(page.find('.notice--ok').exists()).toBe(false)
    expect(page.get('.notice--warn').text()).toContain('退出结果待核实')
    expect(leaveWaitlist).toHaveBeenCalledTimes(1)
  })

  it('进入页面恢复加入候补的待核实记录：按请求编号自动核实一次，查不到保持未确认且再查只发 GET；查到给结论并清记录', async () => {
    const record: PendingCommand = {
      requestId: '0b9a3f1e-1111-4222-8333-444455556666',
      operation: 'join_waitlist',
      input: { memberId: '12', sessionId: '9001', lessonPackageId: '34' },
      savedAt: '2026-12-09T10:00:00.000Z',
    }
    const unresolved = await mountWaitlist({
      seed: [record],
      getWaitlistByRequest: vi.fn().mockRejectedValue(failure(404, '没有对应的候补结果', 'continue', 'NotFound')),
    })
    // 核实链路要等宏任务：连刷两次确保面板状态落定。
    await flushPromises()
    await flushPromises()
    expect(unresolved.getWaitlistByRequest).toHaveBeenCalledTimes(1)
    expect(unresolved.getWaitlistByRequest.mock.calls[0]![0]).toBe(record.requestId)
    expect(unresolved.joinWaitlist).not.toHaveBeenCalled()
    const panel = unresolved.page.get('.notice--warn')
    expect(panel.text()).toContain('候补结果待核实')
    expect(panel.text()).toContain('课次 9001的候补提交结果还没有核实')
    expect(panel.text()).toContain('还没有查到这次提交的结果')
    // 核实面板只有「再查一次」，没有重发加入的入口。
    expect(panel.findAll('button').map(button => button.text())).toEqual(['再查一次'])
    expect(sessionStorage.getItem(pendingKey(MEMBER.accountId, record))).not.toBeNull()
    await panel.get('button').trigger('click')
    await flushPromises()
    expect(unresolved.getWaitlistByRequest).toHaveBeenCalledTimes(2)
    expect(unresolved.joinWaitlist).not.toHaveBeenCalled()

    sessionStorage.clear()
    const settled = await mountWaitlist({ seed: [record], getWaitlistByRequest: vi.fn().mockResolvedValue(entry()) })
    await flushPromises()
    await flushPromises()
    expect(settled.page.get('.notice--ok').text()).toBe('服务端记录：已加入候补，当前第 2 位。')
    expect(settled.page.find('.notice--warn').exists()).toBe(false)
    expect(sessionStorage.getItem(pendingKey(MEMBER.accountId, record))).toBeNull()
  })

  it('核实加入结果返回 409（编号被别的操作占用）：这份记录无法核实，清除待核实记录并显示服务端文案', async () => {
    const record: PendingCommand = {
      requestId: '0b9a3f1e-1111-4222-8333-444455556666',
      operation: 'join_waitlist',
      input: { memberId: '12', sessionId: '9001', lessonPackageId: '34' },
      savedAt: '2026-12-09T10:00:00.000Z',
    }
    const { page, getWaitlistByRequest, joinWaitlist } = await mountWaitlist({
      seed: [record],
      getWaitlistByRequest: vi.fn().mockRejectedValue(failure(409, '该请求编号已用于其他操作', 'continue', 'ConflictError')),
    })
    await flushPromises()
    await flushPromises()
    expect(getWaitlistByRequest).toHaveBeenCalledTimes(1)
    expect(joinWaitlist).not.toHaveBeenCalled()
    expect(page.get('.notice--err').text()).toBe('该请求编号已用于其他操作')
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(sessionStorage.getItem(pendingKey(MEMBER.accountId, record))).toBeNull()
  })
})
