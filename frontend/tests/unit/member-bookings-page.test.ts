import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createPinia } from 'pinia'
import MemberBookingsPage from '../../src/features/reservations/pages/MemberBookingsPage.vue'
import { appContextKey } from '../../src/app/context'
import { pendingSpecs } from '../../src/app/pendingOperations'
import { createPendingCommandsStore, pendingKey, type PendingCommand } from '../../src/shared/pendingCommands'
import { reservationApiKey, type BookingView, type ReservationsApi } from '../../src/features/reservations/api'
import type { CourseSessionView } from '../../src/features/courses/sessions/api'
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
const REQUEST_ID = '550e8400-e29b-41d4-a716-446655440000'

function session(startsAt: string, endsAt: string, overrides: Partial<CourseSessionView> = {}): CourseSessionView {
  return {
    id: '9001',
    course: { id: '21', name: '体态评估体验课', description: '第一次来店的建议入口。', kind: 'private', durationMinutes: 60, isActive: true, createdAt: '2026-11-21T06:30:00Z', updatedAt: '2026-11-21T06:30:00Z' },
    coach: { id: '13', name: '李教练', isActive: true, createdAt: '2026-10-01T02:00:00Z', updatedAt: '2026-10-01T02:00:00Z' },
    room: { id: '4', name: '私教室 B', location: '2 层东区', isActive: true, createdAt: '2026-10-01T02:00:00Z', updatedAt: '2026-10-01T02:00:00Z' },
    courseName: '体态评估体验课',
    kind: 'private',
    durationMinutes: 60,
    startsAt,
    endsAt,
    capacity: 1,
    occupiedCount: 0,
    availableCount: 1,
    status: 'scheduled',
    createdAt: '2026-11-21T06:30:00Z',
    updatedAt: '2026-11-21T06:30:00Z',
    ...overrides,
  }
}

const FUTURE_START = '2099-01-05T02:00:00Z'
const FUTURE_END = '2099-01-05T03:00:00Z'

function booking(overrides: Partial<BookingView> = {}): BookingView {
  return {
    id: '501', memberId: '12', memberName: '顾清言', lessonPackageId: '77',
    session: session(FUTURE_START, FUTURE_END),
    status: 'reserved', bookedAt: '2026-12-01T10:00:00Z', checkedInAt: null, closedAt: null,
    ...overrides,
  }
}

function pageOf(items: BookingView[]) {
  return { items, total: items.length, page: 1, pageSize: 20 }
}

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', errorType = 'HttpError') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

/** 已开课未下课的课次：开始在一小时前、结束在半小时后，动作列出现「签到」。 */
function ongoing(): BookingView {
  const now = Date.now()
  return booking({ session: session(new Date(now - 3_600_000).toISOString(), new Date(now + 1_800_000).toISOString()) })
}

interface Harness {
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  listBookings: ReturnType<typeof vi.fn>
  getBooking: ReturnType<typeof vi.fn>
  book: ReturnType<typeof vi.fn>
  cancelBooking: ReturnType<typeof vi.fn>
  getBookingByRequest: ReturnType<typeof vi.fn>
  checkIn: ReturnType<typeof vi.fn>
  queryClient: QueryClient
}

function storedKeys(): string[] {
  return Array.from({ length: sessionStorage.length }, (_, index) => sessionStorage.key(index) ?? '')
}

async function mountBookings(options: {
  listBookings?: ReturnType<typeof vi.fn>
  cancelBooking?: ReturnType<typeof vi.fn>
  getBooking?: ReturnType<typeof vi.fn>
  getBookingByRequest?: ReturnType<typeof vi.fn>
  checkIn?: ReturnType<typeof vi.fn>
  seed?: PendingCommand[]
  query?: Record<string, string>
} = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/bookings', component: MemberBookingsPage },
      { path: '/sessions', component: { template: '<div>课程安排</div>' } },
      { path: '/sessions/:sessionId', component: { template: '<div>课次详情</div>' } },
    ],
  })
  router.push({ path: '/bookings', query: options.query })
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  for (const record of options.seed ?? []) sessionStorage.setItem(pendingKey(MEMBER.accountId, record), JSON.stringify(record))
  const pendingCommands = createPendingCommandsStore({ storage: sessionStorage, specs: pendingSpecs })(createPinia())
  const api = {
    listBookings: options.listBookings ?? vi.fn().mockResolvedValue(pageOf([booking()])),
    getBooking: options.getBooking ?? vi.fn().mockResolvedValue(booking()),
    book: vi.fn(),
    cancelBooking: options.cancelBooking ?? vi.fn().mockResolvedValue(booking({ status: 'cancelled', closedAt: '2026-12-01T11:00:00Z' })),
    getBookingByRequest: options.getBookingByRequest ?? vi.fn().mockRejectedValue(failure(404, '未找到', 'continue', 'NotFound')),
    checkIn: options.checkIn ?? vi.fn().mockResolvedValue(booking({ status: 'checked_in', checkedInAt: '2026-12-01T10:30:00Z' })),
  }
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [reservationApiKey as symbol]: api as unknown as ReservationsApi,
        [appContextKey as symbol]: {
          auth: reactive({ actor: MEMBER }), fatalMessage: ref<string | null>(null), pendingCommands, pendingSpecs,
        },
      },
    },
  })
  await flushPromises()
  return {
    page: wrapper.findComponent(MemberBookingsPage), router,
    listBookings: api.listBookings, getBooking: api.getBooking, book: api.book,
    cancelBooking: api.cancelBooking, getBookingByRequest: api.getBookingByRequest, checkIn: api.checkIn,
    queryClient,
  }
}

beforeEach(() => sessionStorage.clear())

describe('我的预约页（模拟响应）', () => {
  it('渲染列表：课程链接到课次详情、状态徽标、未开课的行有取消入口；列表参数不带编号筛选', async () => {
    const { page, listBookings } = await mountBookings()
    expect(listBookings.mock.calls[0]![0]).toEqual({ page: 1, pageSize: 20 })
    const row = page.get('.booking-table tbody tr')
    expect(row.get('a.name').attributes('href')).toBe('/sessions/9001')
    expect(row.get('.c-status .badge').text()).toBe('已预约')
    expect(row.findAll('button').map(button => button.text())).toEqual(['取消预约'])
    expect(page.find('[role="alert"]').exists()).toBe(false)
  })

  it('空列表区分「还没有预约记录」（带去课程安排的主按钮）与筛选无结果（只有清除筛选）', async () => {
    const empty = await mountBookings({ listBookings: vi.fn().mockResolvedValue(pageOf([])) })
    expect(empty.page.text()).toContain('还没有预约记录')
    expect(empty.page.get('a.btn-primary').attributes('href')).toBe('/sessions')
    // 没有待核实记录时不提醒核实。
    expect(empty.page.text()).not.toContain('核实后再决定是否重新预约')

    const filtered = await mountBookings({
      listBookings: vi.fn().mockResolvedValue(pageOf([])),
      query: { status: 'cancelled' },
    })
    expect(filtered.page.text()).toContain('这个筛选条件下没有预约记录')
    expect(filtered.page.find('a.btn-primary').exists()).toBe(false)
    expect(filtered.page.findAll('button').map(button => button.text())).toContain('清除筛选')

    // 空列表但还有预约的待核实记录：空态补一句先核实再决定是否重新预约。
    sessionStorage.clear()
    const seed: PendingCommand = { requestId: REQUEST_ID, operation: 'book', input: { memberId: '12', sessionId: '9001', lessonPackageId: '77' }, savedAt: '2026-11-27T06:32:00.000Z' }
    const pending = await mountBookings({
      listBookings: vi.fn().mockResolvedValue(pageOf([])),
      getBookingByRequest: vi.fn().mockRejectedValue(failure(404, '未找到')),
      seed: [seed],
    })
    await flushPromises()
    expect(pending.page.text()).toContain('还没有预约记录')
    expect(pending.page.text()).toContain('刚提交的预约还没有核实，核实后再决定是否重新预约。')
  })

  it('状态分段点击立即写地址栏并按新条件重查；「查询」提交日期窗口；清除筛选恢复默认', async () => {
    const { page, router, listBookings } = await mountBookings()
    await page.findAll('.seg button').find(button => button.text() === '已预约')!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ status: 'reserved' })
    expect(listBookings.mock.calls.at(-1)![0]).toMatchObject({ status: 'reserved' })

    await page.get('#booking-filter-start').setValue('2026-12-01')
    await page.get('#booking-filter-end').setValue('2026-12-31')
    await page.get('form.booking-filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ status: 'reserved', start: '2026-12-01', end: '2026-12-31' })
    expect(listBookings.mock.calls.at(-1)![0]).toMatchObject({ start: '2026-12-01', end: '2027-01-01' })

    await page.findAll('button').find(button => button.text() === '清除筛选')!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect((page.get('#booking-filter-start').element as HTMLInputElement).value).toBe('')
  })

  it('取消预约：确认对话框正文带课次与「课节不扣除」说明，确认后发取消命令并失效缓存', async () => {
    const { page, cancelBooking, queryClient } = await mountBookings()
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.get('.booking-table tbody tr').get('button').trigger('click')
    const dialog = page.get('dialog')
    expect(dialog.attributes('open')).toBeDefined()
    expect(dialog.get('.dialog__title').text()).toBe('取消预约')
    expect(dialog.text()).toContain('取消后释放课包占用，课节不扣除。')
    await dialog.findAll('button').find(button => button.text() === '取消预约')!.trigger('click')
    await flushPromises()
    expect(cancelBooking).toHaveBeenCalledTimes(1)
    expect(cancelBooking.mock.calls[0]![0]).toBe('501')
    expect(cancelBooking.mock.calls[0]![1]).toMatch(/^[0-9a-f-]{36}$/)
    expect(page.get('.notice--ok').text()).toBe('预约已取消。')
    expect(page.find('dialog[open]').exists()).toBe(false)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['bookings'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['booking', '7', '501'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '7', '9001'] })
  })

  it('取消被拒（409 满员类文案）：说明显示在对话框内，输入区不关闭；非满员的 409 展示服务端文案', async () => {
    const capacity = vi.fn().mockRejectedValue(failure(409, '课次剩余名额不足', 'continue', 'CapacityExceeded'))
    const first = await mountBookings({ cancelBooking: capacity })
    await first.page.get('.booking-table tbody tr').get('button').trigger('click')
    await first.page.get('dialog').findAll('button').find(button => button.text() === '取消预约')!.trigger('click')
    await flushPromises()
    expect(first.page.get('dialog').get('.notice--err').text()).toBe('该课次已满。候补功能随后开放。')
    expect(first.page.find('dialog[open]').exists()).toBe(true)

    sessionStorage.clear()
    const conflict = vi.fn().mockRejectedValue(failure(409, '已下课的预约不能取消'))
    const second = await mountBookings({ cancelBooking: conflict })
    await second.page.get('.booking-table tbody tr').get('button').trigger('click')
    await second.page.get('dialog').findAll('button').find(button => button.text() === '取消预约')!.trigger('click')
    await flushPromises()
    expect(second.page.get('dialog').get('.notice--err').text()).toBe('已下课的预约不能取消')
  })

  it('取消结果未知：只发一次取消命令，记录写进存储并自动按编号核实；404 时停在「刚刚查询过」，再查一次只发 GET', async () => {
    const cancelBooking = vi.fn().mockRejectedValue(new TypeError('adapter crashed'))
    const getBookingByRequest = vi.fn().mockRejectedValue(failure(404, '未找到', 'continue', 'NotFound'))
    const { page, cancelBooking: cancelCount } = await mountBookings({ cancelBooking, getBookingByRequest })
    await page.get('.booking-table tbody tr').get('button').trigger('click')
    await page.get('dialog').findAll('button').find(button => button.text() === '取消预约')!.trigger('click')
    // 核实链路里查询通知要等一个宏任务：连刷两次确保面板状态落定。
    await flushPromises()
    await flushPromises()
    expect(cancelCount).toHaveBeenCalledTimes(1)
    const requestId = cancelBooking.mock.calls[0]![1] as string
    expect(storedKeys()).toEqual([pendingKey('7', { operation: 'cancel_booking', requestId })])
    expect(getBookingByRequest).toHaveBeenCalledTimes(1)
    const panel = page.get('.notice--warn')
    expect(panel.text()).toContain('取消预约结果待核实')
    expect(panel.text()).toContain('刚刚查询过，还没有查到这次提交的结果')
    expect(page.find('dialog[open]').exists()).toBe(false)

    await panel.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(getBookingByRequest).toHaveBeenCalledTimes(2)
    expect(getBookingByRequest.mock.calls[1]![0]).toBe(requestId)
    expect(cancelCount).toHaveBeenCalledTimes(1)
  })

  it('核实查到结果：取消已生效的记录被清除并提示；进入页面时自动接管本账号的既有记录', async () => {
    const getBookingByRequest = vi.fn()
      .mockResolvedValueOnce(booking({ status: 'cancelled', closedAt: '2026-12-01T11:00:00Z' }))
    const seed: PendingCommand = { requestId: REQUEST_ID, operation: 'cancel_booking', input: { bookingId: '501' }, savedAt: '2026-11-27T06:32:00.000Z' }
    const { page } = await mountBookings({ getBookingByRequest, seed: [seed] })
    // 挂载时的自动核实要再等一个宏任务才落定面板。
    await flushPromises()
    expect(getBookingByRequest).toHaveBeenCalledTimes(1)
    expect(getBookingByRequest.mock.calls[0]![0]).toBe(REQUEST_ID)
    expect(page.get('.notice--ok').text()).toBe('预约已取消。')
    expect(storedKeys()).toEqual([])
    expect(page.find('.notice--warn').exists()).toBe(false)

    // 既有记录核实结果为「已预约生效」：文案随操作与状态变化。
    sessionStorage.clear()
    const bookSeed: PendingCommand = { requestId: REQUEST_ID, operation: 'book', input: { memberId: '12', sessionId: '9001', lessonPackageId: '77' }, savedAt: '2026-11-27T06:32:00.000Z' }
    const adopted = await mountBookings({ getBookingByRequest: vi.fn().mockResolvedValue(booking()), seed: [bookSeed] })
    await flushPromises()
    expect(adopted.page.get('.notice--ok').text()).toBe('预约已生效。')
    expect(storedKeys()).toEqual([])
  })

  it('签到入口只出现在已开课未下课的已预约行；签到成功后提示并失效缓存', async () => {
    const { page, checkIn, queryClient } = await mountBookings({ listBookings: vi.fn().mockResolvedValue(pageOf([ongoing(), booking({ status: 'completed', closedAt: '2026-01-05T04:00:00Z' })])) })
    const rows = page.findAll('.booking-table tbody tr')
    expect(rows[0]!.findAll('button').map(button => button.text())).toEqual(['签到'])
    expect(rows[1]!.find('button').exists()).toBe(false)
    expect(rows[1]!.text()).toContain('—')

    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await rows[0]!.get('button').trigger('click')
    const dialog = page.get('dialog[open]')
    expect(dialog.get('.dialog__title').text()).toBe('确认到场签到？')
    expect(dialog.get('.dialog__message').text()).toContain('体态评估体验课')
    await dialog.findAll('button').find(button => button.text() === '签到')!.trigger('click')
    await flushPromises()
    expect(checkIn).toHaveBeenCalledTimes(1)
    expect(checkIn.mock.calls[0]![0]).toBe('501')
    expect(page.get('.notice--ok').text()).toBe('已签到。')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['booking', '7', '501'] })
  })

  it('签到结果未知：不重发签到，按预约编号重读详情比对状态；查到已签到给结论，不符只陈述服务端现状', async () => {
    const checkIn = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify'))
    const getBooking = vi.fn().mockResolvedValue(booking({ status: 'checked_in', checkedInAt: '2026-12-01T10:30:00Z' }))
    const first = await mountBookings({ listBookings: vi.fn().mockResolvedValue(pageOf([ongoing()])), checkIn, getBooking })
    await first.page.get('.booking-table tbody tr').get('button').trigger('click')
    await first.page.get('dialog[open]').findAll('button').find(button => button.text() === '签到')!.trigger('click')
    await flushPromises()
    await flushPromises()
    expect(checkIn).toHaveBeenCalledTimes(1)
    expect(getBooking).toHaveBeenCalledTimes(1)
    expect(getBooking.mock.calls[0]![0]).toBe('501')
    expect(first.page.get('.notice--ok').text()).toBe('预约 501 已签到。')

    sessionStorage.clear()
    const mismatch = vi.fn().mockResolvedValue(booking({ status: 'reserved' }))
    const second = await mountBookings({ listBookings: vi.fn().mockResolvedValue(pageOf([ongoing()])), checkIn, getBooking: mismatch })
    await second.page.get('.booking-table tbody tr').get('button').trigger('click')
    await second.page.get('dialog[open]').findAll('button').find(button => button.text() === '签到')!.trigger('click')
    await flushPromises()
    await flushPromises()
    expect(second.page.get('.notice--warn').text()).toContain('预约 501 当前状态为「已预约」')
    // 比对有了结论就撤掉核实面板：服务端现状就是答案，只陈述、不提供再查入口，也不重发签到。
    expect(second.page.text()).not.toContain('签到结果待核实')
    expect(mismatch).toHaveBeenCalledTimes(1)
    // checkIn 这个 mock 被上下两段挂载共用：上一段签到一次、这一段一次，累计 2。
    expect(checkIn).toHaveBeenCalledTimes(2)
  })

  it('签到结果未知且查不到详情：面板写明哪节课的签到，并说明再查一次不会重复签到', async () => {
    const checkIn = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify'))
    const getBooking = vi.fn().mockRejectedValue(failure(404, '未找到'))
    const { page } = await mountBookings({ listBookings: vi.fn().mockResolvedValue(pageOf([ongoing()])), checkIn, getBooking })
    await page.get('.booking-table tbody tr').get('button').trigger('click')
    await page.get('dialog[open]').findAll('button').find(button => button.text() === '签到')!.trigger('click')
    // 核实链路里查询通知要等一个宏任务：连刷两次确保面板状态落定。
    await flushPromises()
    await flushPromises()
    const panel = page.get('.notice--warn')
    expect(panel.text()).toContain('签到结果待核实')
    // 对象只写课名与时间（本页都是自己账号的预约，不用再写会员）。
    expect(panel.text()).toContain('课程《体态评估体验课》')
    expect(panel.text()).toContain('的签到，提交结果还没有核实。再查一次只做查询，不会重复签到。')
  })
})
