import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createPinia } from 'pinia'
import FrontBookingsPage from '../../src/features/reservations/pages/FrontBookingsPage.vue'
import { appContextKey } from '../../src/app/context'
import { pendingSpecs } from '../../src/app/pendingOperations'
import { createPendingCommandsStore, type PendingCommandsStore } from '../../src/shared/pendingCommands'
import { reservationApiKey, type BookingView, type ReservationsApi } from '../../src/features/reservations/api'
import { waitlistApiKey, type WaitlistApi, type WaitlistView } from '../../src/features/reservations/waitlist/api'
import { memberApiKey, type MemberApi, type MemberView } from '../../src/features/members/api'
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

const RECEPTIONIST: Actor = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const MEMBER: MemberView = { id: '12', name: '顾清言', phone: '13800000001', status: 'active', archivedAt: null, createdAt: '2026-11-30T12:00:00Z', updatedAt: '2026-11-30T12:00:00Z' }

function session(overrides: Partial<CourseSessionView> = {}): CourseSessionView {
  return {
    id: '9001',
    course: { id: '21', name: '体态评估体验课', description: '第一次来店的建议入口。', kind: 'private', durationMinutes: 60, isActive: true, createdAt: '2026-11-21T06:30:00Z', updatedAt: '2026-11-21T06:30:00Z' },
    coach: { id: '13', name: '李教练', isActive: true, createdAt: '2026-10-01T02:00:00Z', updatedAt: '2026-10-01T02:00:00Z' },
    room: { id: '4', name: '私教室 B', location: '2 层东区', isActive: true, createdAt: '2026-10-01T02:00:00Z', updatedAt: '2026-10-01T02:00:00Z' },
    courseName: '体态评估体验课',
    kind: 'private',
    durationMinutes: 60,
    startsAt: '2099-01-05T02:00:00Z',
    endsAt: '2099-01-05T03:00:00Z',
    capacity: 1,
    occupiedCount: 0,
    availableCount: 1,
    status: 'scheduled',
    createdAt: '2026-11-21T06:30:00Z',
    updatedAt: '2026-11-21T06:30:00Z',
    ...overrides,
  }
}

function booking(overrides: Partial<BookingView> = {}): BookingView {
  return {
    id: '501', memberId: '12', memberName: '顾清言', lessonPackageId: '77',
    session: session(),
    status: 'reserved', bookedAt: '2026-12-01T10:00:00Z', checkedInAt: null, closedAt: null,
    ...overrides,
  }
}

function pageOf(items: BookingView[]) {
  return { items, total: items.length, page: 1, pageSize: 20 }
}

function waitlistEntry(overrides: Partial<WaitlistView> = {}): WaitlistView {
  return {
    id: '5001', memberId: '12', sessionId: '9001', lessonPackageId: '77',
    status: 'waiting', bookingId: null, joinedAt: '2026-12-08T09:30:00Z', closedAt: null, queuePosition: 2,
    ...overrides,
  }
}

/** 已开课未下课的课次：开始在一小时前、结束在半小时后，动作列出现「代签到」。 */
function ongoing(): BookingView {
  const now = Date.now()
  return booking({ session: session({ startsAt: new Date(now - 3_600_000).toISOString(), endsAt: new Date(now + 1_800_000).toISOString() }) })
}

function failure(status: number | null, message: string, errorType = 'HttpError') {
  return new ApiError({ message, action: 'continue', errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  listMembers: ReturnType<typeof vi.fn>
  getMember: ReturnType<typeof vi.fn>
  listBookings: ReturnType<typeof vi.fn>
  book: ReturnType<typeof vi.fn>
  cancelBooking: ReturnType<typeof vi.fn>
  getBookingByRequest: ReturnType<typeof vi.fn>
  getBooking: ReturnType<typeof vi.fn>
  checkIn: ReturnType<typeof vi.fn>
  joinWaitlist: ReturnType<typeof vi.fn>
  getWaitlistByRequest: ReturnType<typeof vi.fn>
  queryClient: QueryClient
}

/** 前台代操作不进全局待核实记录，用空壳店替身断言没有写入。 */
function emptyPendingStore(): PendingCommandsStore {
  return { records: ref({}), listFor: () => [], save: () => {}, remove: () => {} } as unknown as PendingCommandsStore
}

async function mountFront(options: {
  getMember?: ReturnType<typeof vi.fn>
  listMembers?: ReturnType<typeof vi.fn>
  listBookings?: ReturnType<typeof vi.fn>
  book?: ReturnType<typeof vi.fn>
  cancelBooking?: ReturnType<typeof vi.fn>
  getBookingByRequest?: ReturnType<typeof vi.fn>
  getBooking?: ReturnType<typeof vi.fn>
  checkIn?: ReturnType<typeof vi.fn>
  joinWaitlist?: ReturnType<typeof vi.fn>
  getWaitlistByRequest?: ReturnType<typeof vi.fn>
  query?: Record<string, string>
} = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/front/bookings', component: FrontBookingsPage },
      { path: '/front/waitlist', component: { template: '<div>候补办理</div>' } },
      { path: '/front/members', component: { template: '<div>会员列表</div>' } },
      { path: '/sessions/:sessionId', component: { template: '<div>课次详情</div>' } },
      { path: '/login', name: 'login', component: { template: '<div>登录</div>' } },
      { path: '/service-unavailable', name: 'unavailable', component: { template: '<div>服务暂时不可用</div>' } },
    ],
  })
  router.push({ path: '/front/bookings', query: options.query })
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const api = {
    listMembers: options.listMembers ?? vi.fn().mockResolvedValue({ items: [MEMBER], total: 1, page: 1, pageSize: 10 }),
    getMember: options.getMember ?? vi.fn().mockResolvedValue(MEMBER),
    listBookings: options.listBookings ?? vi.fn().mockResolvedValue(pageOf([booking()])),
    book: options.book ?? vi.fn().mockResolvedValue(booking()),
    cancelBooking: options.cancelBooking ?? vi.fn().mockResolvedValue(booking({ status: 'cancelled', closedAt: '2026-12-01T11:00:00Z' })),
    getBookingByRequest: options.getBookingByRequest ?? vi.fn().mockRejectedValue(failure(404, '未找到', 'NotFound')),
    getBooking: options.getBooking ?? vi.fn().mockResolvedValue(booking()),
    checkIn: options.checkIn ?? vi.fn().mockResolvedValue(booking({ status: 'checked_in', checkedInAt: '2026-12-01T10:30:00Z' })),
  }
  const waitlist = {
    joinWaitlist: options.joinWaitlist ?? vi.fn().mockResolvedValue(waitlistEntry()),
    getWaitlistByRequest: options.getWaitlistByRequest ?? vi.fn().mockRejectedValue(failure(404, '未找到', 'NotFound')),
  }
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [reservationApiKey as symbol]: api as unknown as ReservationsApi,
        [waitlistApiKey as symbol]: waitlist as unknown as WaitlistApi,
        [memberApiKey as symbol]: { listMembers: api.listMembers, getMember: api.getMember } as unknown as MemberApi,
        [appContextKey as symbol]: {
          auth: reactive({ actor: RECEPTIONIST }), fatalMessage: ref<string | null>(null),
          pendingCommands: emptyPendingStore(), pendingSpecs,
        },
      },
    },
  })
  await flushPromises()
  return {
    page: wrapper.findComponent(FrontBookingsPage), router,
    listMembers: api.listMembers, getMember: api.getMember,
    listBookings: api.listBookings, book: api.book, cancelBooking: api.cancelBooking,
    getBookingByRequest: api.getBookingByRequest, getBooking: api.getBooking, checkIn: api.checkIn,
    joinWaitlist: waitlist.joinWaitlist, getWaitlistByRequest: waitlist.getWaitlistByRequest,
    queryClient,
  }
}

/** 通过选人面板的编号提交选中会员。 */
async function selectMember(harness: Harness, memberId = '12'): Promise<void> {
  await harness.page.get('#picker-member-id').setValue(memberId)
  await harness.page.get('.member-picker form').trigger('submit')
  await flushPromises()
}

const dialogButton = (page: VueWrapper, text: string) =>
  page.get('dialog[open]').findAll('button').find(button => button.text() === text)!

beforeEach(() => sessionStorage.clear())

describe('前台预约办理页（模拟响应）', () => {
  it('未选会员时只有选人面板，右侧列表照常渲染', async () => {
    const { page } = await mountFront()
    expect(page.get('.member-picker form').attributes('aria-label')).toBe('选择会员')
    expect(page.get('.member-picker__btns .btn-primary').text()).toBe('查询预约')
    expect(page.find('form.booking-form').exists()).toBe(false)
    const row = page.get('.booking-table tbody tr')
    expect(row.get('.c-member').text()).toBe('顾清言')
    expect(row.findAll('button').map(button => button.text())).toEqual(['代取消'])
  })

  it('前台模式下课程名渲染为纯文本不是链接（课次详情页只允许会员进入）', async () => {
    const { page } = await mountFront()
    const cell = page.get('.booking-table tbody .c-name')
    expect(cell.text()).toBe('体态评估体验课')
    expect(cell.find('a').exists()).toBe(false)
  })

  it('未选会员且列表为空时，右栏空态写明先选会员再办理预约', async () => {
    const { page } = await mountFront({ listBookings: vi.fn().mockResolvedValue(pageOf([])) })
    const empty = page.get('.state--empty')
    expect(empty.text()).toContain('还没有预约记录')
    expect(empty.text()).toContain('先选一名会员，再办理预约；办好的记录会显示在这里。')
  })

  it('编号选中会员后显示上下文行与代预约表单；404 提示档案不存在并留在选人面板', async () => {
    const ok = await mountFront()
    await selectMember(ok)
    const context = ok.page.get('.booking-context')
    expect(context.get('.num').text()).toBe('12')
    expect(context.text()).toContain('顾清言')
    expect(context.get('.badge').text()).toBe('有效')
    expect(context.get('button').text()).toBe('更换会员')
    expect(ok.page.get('form.booking-form').attributes('aria-label')).toBe('代预约')
    expect(ok.page.get('form.booking-form .form__legend').text()).toBe('带 * 的为必填项')
    expect(ok.getMember.mock.calls[0]![0]).toBe('12')

    sessionStorage.clear()
    const missing = await mountFront({ getMember: vi.fn().mockRejectedValue(failure(404, '会员不存在', 'NotFound')) })
    await selectMember(missing, '999')
    expect(missing.page.get('.notice--err').text()).toBe('会员档案不存在，请核对编号。')
    expect(missing.page.find('form.booking-form').exists()).toBe(false)
  })

  it('代预约：表单校验通过后开确认框（会员、课次、课包摘要），确认后发预约命令并失效缓存，成功后清空课次与课包输入', async () => {
    const { page, book, queryClient } = await mountFront()
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await selectMember({ page, getMember: vi.fn() } as unknown as Harness)
    await page.get('#front-session-id').setValue('9001')
    await page.get('#front-package-id').setValue('77')
    await page.get('form.booking-form').trigger('submit')
    await flushPromises()
    const dialog = page.get('dialog[open]')
    expect(dialog.get('.dialog__title').text()).toBe('确认为该会员预约此课次？')
    expect(dialog.text()).toContain('会员：顾清言（编号 12）')
    await dialogButton(page, '确认预约').trigger('click')
    await flushPromises()
    expect(book).toHaveBeenCalledTimes(1)
    expect(book.mock.calls[0]![0]).toEqual({ memberId: '12', sessionId: '9001', lessonPackageId: '77' })
    expect(book.mock.calls[0]![1]).toMatch(/^[0-9a-f-]{36}$/)
    expect(page.get('.notice--ok').text()).toBe('已预约。')
    expect((page.get('#front-session-id').element as HTMLInputElement).value).toBe('')
    expect((page.get('#front-package-id').element as HTMLInputElement).value).toBe('')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['bookings'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '3', '9001'] })
  })

  it('代预约校验：必填与编号格式在字段下提示；满员 409 后确认框切到候补确认态', async () => {
    const { page, book } = await mountFront()
    await selectMember({ page, getMember: vi.fn() } as unknown as Harness)
    await page.get('form.booking-form').trigger('submit')
    await flushPromises()
    expect(page.get('#front-session-id-error').text()).toBe('请填写课次编号。')
    expect(page.get('#front-package-id-error').text()).toBe('请填写课包编号。')
    expect(book).not.toHaveBeenCalled()

    await page.get('#front-session-id').setValue('0900')
    await page.get('#front-package-id').setValue('77')
    await page.get('form.booking-form').trigger('submit')
    await flushPromises()
    expect(page.get('#front-session-id-error').text()).toBe('课次编号应是不以 0 开头的正整数。')

    sessionStorage.clear()
    const full = await mountFront({ book: vi.fn().mockRejectedValue(failure(409, '课次剩余名额不足', 'CapacityExceeded')) })
    await selectMember(full)
    await full.page.get('#front-session-id').setValue('9001')
    await full.page.get('#front-package-id').setValue('77')
    await full.page.get('form.booking-form').trigger('submit')
    await flushPromises()
    await dialogButton(full.page, '确认预约').trigger('click')
    await flushPromises()
    // 满员拒绝后同一确认框切到候补确认态：满员说明与「加入候补」按钮，不发加入命令。
    const dialog = full.page.get('dialog[open]')
    expect(dialog.get('.dialog__title').text()).toBe('加入候补队列？')
    expect(dialog.text()).toContain('该课次已满。')
    expect(dialog.text()).toContain('是否加入候补队列？')
    expect(full.joinWaitlist).not.toHaveBeenCalled()
  })

  it('满员后代加入候补：用新的请求编号发加入命令，失效候补缓存不动预约缓存，成功后清空输入并提示当前位置', async () => {
    const { page, book, joinWaitlist, queryClient } = await mountFront({ book: vi.fn().mockRejectedValue(failure(409, '课次剩余名额不足', 'CapacityExceeded')) })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await selectMember({ page, getMember: vi.fn() } as unknown as Harness)
    await page.get('#front-session-id').setValue('9001')
    await page.get('#front-package-id').setValue('77')
    await page.get('form.booking-form').trigger('submit')
    await flushPromises()
    await dialogButton(page, '确认预约').trigger('click')
    await flushPromises()
    await dialogButton(page, '加入候补').trigger('click')
    await flushPromises()
    expect(book).toHaveBeenCalledTimes(1)
    expect(joinWaitlist).toHaveBeenCalledTimes(1)
    expect(joinWaitlist.mock.calls[0]![0]).toEqual({ memberId: '12', sessionId: '9001', lessonPackageId: '77' })
    // 两步不共享事务：候补用新的请求编号，不复用预约提交的编号。
    expect(joinWaitlist.mock.calls[0]![1]).not.toBe(book.mock.calls[0]![1])
    expect(page.get('.notice--ok').text()).toBe('已加入候补，当前第 2 位。')
    expect((page.get('#front-session-id').element as HTMLInputElement).value).toBe('')
    expect((page.get('#front-package-id').element as HTMLInputElement).value).toBe('')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['waitlist'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['waitlistEntry', '3', '5001'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['sessionWaitlistSummary', '3', '9001'] })
    expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ['bookings'] })
  })

  it('代加入候补结果未知：进本页内联面板按请求编号核实，再查一次只发 GET；查到给结论并撤下面板', async () => {
    const verifying = await mountFront({
      book: vi.fn().mockRejectedValueOnce(failure(409, '课次剩余名额不足', 'CapacityExceeded')),
      joinWaitlist: vi.fn().mockRejectedValueOnce(new TypeError('adapter crashed')),
      getWaitlistByRequest: vi.fn().mockRejectedValue(failure(404, '没有对应的候补结果', 'NotFound')),
    })
    await selectMember(verifying)
    await verifying.page.get('#front-session-id').setValue('9001')
    await verifying.page.get('#front-package-id').setValue('77')
    await verifying.page.get('form.booking-form').trigger('submit')
    await flushPromises()
    await dialogButton(verifying.page, '确认预约').trigger('click')
    await flushPromises()
    await dialogButton(verifying.page, '加入候补').trigger('click')
    await flushPromises()
    await flushPromises()
    expect(verifying.joinWaitlist).toHaveBeenCalledTimes(1)
    expect(verifying.getWaitlistByRequest).toHaveBeenCalledTimes(1)
    expect(verifying.getWaitlistByRequest.mock.calls[0]![0]).toBe(verifying.joinWaitlist.mock.calls[0]![1])
    const panel = verifying.page.get('.notice--warn')
    expect(panel.text()).toContain('候补结果待核实')
    expect(panel.text()).toContain('还没有查到这次提交的结果')
    expect(panel.text()).toContain('在候补办理页按会员编号查看这条候补并核实')
    expect(panel.findAll('button').map(button => button.text())).toEqual(['再查一次', '前往候补办理页'])

    await panel.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(verifying.getWaitlistByRequest).toHaveBeenCalledTimes(2)
    expect(verifying.joinWaitlist).toHaveBeenCalledTimes(1)

    sessionStorage.clear()
    const settled = await mountFront({
      book: vi.fn().mockRejectedValueOnce(failure(409, '课次剩余名额不足', 'CapacityExceeded')),
      joinWaitlist: vi.fn().mockRejectedValueOnce(new TypeError('adapter crashed')),
      getWaitlistByRequest: vi.fn().mockResolvedValue(waitlistEntry()),
    })
    await selectMember(settled)
    await settled.page.get('#front-session-id').setValue('9001')
    await settled.page.get('#front-package-id').setValue('77')
    await settled.page.get('form.booking-form').trigger('submit')
    await flushPromises()
    await dialogButton(settled.page, '确认预约').trigger('click')
    await flushPromises()
    await dialogButton(settled.page, '加入候补').trigger('click')
    await flushPromises()
    await flushPromises()
    expect(settled.page.get('.notice--ok').text()).toBe('服务端记录：已加入候补，当前第 2 位。')
    expect(settled.page.find('.notice--warn').exists()).toBe(false)
  })

  it('代加入候补被告知尚有空位（SessionNotFull）：服务端文案显示在确认框内并切回预约态', async () => {
    const harness = await mountFront({
      book: vi.fn().mockRejectedValueOnce(failure(409, '该课次已满', 'CapacityExceeded')),
      joinWaitlist: vi.fn().mockRejectedValueOnce(failure(409, '该课次尚有空位，请直接预约', 'SessionNotFull')),
    })
    const { page } = harness
    await selectMember(harness)
    await page.get('#front-session-id').setValue('9001')
    await page.get('#front-package-id').setValue('77')
    await page.get('form.booking-form').trigger('submit')
    await flushPromises()
    await dialogButton(page, '确认预约').trigger('click')
    await flushPromises()
    await dialogButton(page, '加入候补').trigger('click')
    await flushPromises()
    const dialog = page.get('dialog[open]')
    expect(dialog.get('.dialog__title').text()).toBe('确认为该会员预约此课次？')
    expect(dialog.get('.notice--err').text()).toBe('该课次尚有空位，请直接预约')
  })

  it('409 但错误类型不是 SessionNotFull（文案恰好含「尚有空位」）：留在候补确认态按普通拒绝处理', async () => {
    const harness = await mountFront({
      book: vi.fn().mockRejectedValueOnce(failure(409, '该课次已满', 'CapacityExceeded')),
      joinWaitlist: vi.fn().mockRejectedValueOnce(failure(409, '该课次尚有空位，请直接预约', 'InvalidState')),
    })
    const { page } = harness
    await selectMember(harness)
    await page.get('#front-session-id').setValue('9001')
    await page.get('#front-package-id').setValue('77')
    await page.get('form.booking-form').trigger('submit')
    await flushPromises()
    await dialogButton(page, '确认预约').trigger('click')
    await flushPromises()
    await dialogButton(page, '加入候补').trigger('click')
    await flushPromises()
    const dialog = page.get('dialog[open]')
    expect(dialog.get('.dialog__title').text()).toBe('加入候补队列？')
    expect(dialog.get('.notice--err').text()).toBe('该课次尚有空位，请直接预约')
  })

  it('候补待核实面板的「前往候补办理页」：有待核实记录时站内跳转先弹离开确认，确认放弃后到达候补办理页', async () => {
    const harness = await mountFront({
      book: vi.fn().mockRejectedValueOnce(failure(409, '该课次已满', 'CapacityExceeded')),
      joinWaitlist: vi.fn().mockRejectedValueOnce(new TypeError('adapter crashed')),
      getWaitlistByRequest: vi.fn().mockRejectedValue(failure(404, '没有对应的候补结果', 'NotFound')),
    })
    const { page } = harness
    await selectMember(harness)
    await page.get('#front-session-id').setValue('9001')
    await page.get('#front-package-id').setValue('77')
    await page.get('form.booking-form').trigger('submit')
    await flushPromises()
    await dialogButton(page, '确认预约').trigger('click')
    await flushPromises()
    await dialogButton(page, '加入候补').trigger('click')
    await flushPromises()
    await flushPromises()
    const panel = page.get('.notice--warn')
    const leaving = panel.findAll('button').find(button => button.text() === '前往候补办理页')!.trigger('click')
    // 待核实记录也算没办完的事：离开确认先拦，点「放弃」才放行。
    await flushPromises()
    expect(harness.router.currentRoute.value.path).toBe('/front/bookings')
    const confirmDialog = page.get('dialog[open]')
    expect(confirmDialog.get('.dialog__title').text()).toBe('放弃已填写的内容？')
    await dialogButton(page, '放弃').trigger('click')
    await leaving
    await flushPromises()
    expect(harness.router.currentRoute.value.path).toBe('/front/waitlist')
    expect(harness.page.exists()).toBe(false)
  })

  it('代预约结果未知：进本页内联面板（不写全局待核实存储），自动按编号核实一次；再查一次只发 GET，去列表查看失效列表缓存', async () => {
    const { page, book, getBookingByRequest, queryClient } = await mountFront({
      book: vi.fn().mockRejectedValue(new TypeError('adapter crashed')),
      getBookingByRequest: vi.fn().mockRejectedValue(failure(404, '未找到', 'NotFound')),
    })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await selectMember({ page, getMember: vi.fn() } as unknown as Harness)
    await page.get('#front-session-id').setValue('9001')
    await page.get('#front-package-id').setValue('77')
    await page.get('form.booking-form').trigger('submit')
    await flushPromises()
    await dialogButton(page, '确认预约').trigger('click')
    // 内联面板的自动核实要再等一个宏任务才落定：连刷两次确保面板状态更新。
    await flushPromises()
    await flushPromises()
    expect(book).toHaveBeenCalledTimes(1)
    expect(sessionStorage.length).toBe(0)
    expect(getBookingByRequest).toHaveBeenCalledTimes(1)
    const panel = page.get('.notice--warn')
    expect(panel.text()).toContain('预约结果待核实')
    expect(panel.text()).toContain('刚刚查询过，还没有查到这次提交的结果')

    await panel.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(getBookingByRequest).toHaveBeenCalledTimes(2)
    expect(book).toHaveBeenCalledTimes(1)
    await panel.findAll('button').find(button => button.text() === '去列表查看')!.trigger('click')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['bookings'] })
  })

  it('代取消：确认框正文含会员姓名，确认后发取消命令并提示；动作按钮按行状态出现', async () => {
    const { page, cancelBooking } = await mountFront()
    await page.get('.booking-table tbody tr').get('button').trigger('click')
    const dialog = page.get('dialog[open]')
    expect(dialog.get('.dialog__title').text()).toBe('取消预约')
    expect(dialog.text()).toContain('会员 顾清言')
    expect(dialog.text()).toContain('取消后释放课包占用，课节不扣除。')
    await dialogButton(page, '代取消').trigger('click')
    await flushPromises()
    expect(cancelBooking).toHaveBeenCalledTimes(1)
    expect(cancelBooking.mock.calls[0]![0]).toBe('501')
    expect(page.get('.notice--ok').text()).toBe('预约已取消。')
  })

  it('代签到入口只出现在已开课未下课的已预约行；确认框含会员、课程与时间，成功后提示并失效缓存', async () => {
    const { page, checkIn, queryClient } = await mountFront({
      listBookings: vi.fn().mockResolvedValue(pageOf([ongoing(), booking({ status: 'completed', closedAt: '2026-01-05T04:00:00Z' })])),
    })
    const rows = page.findAll('.booking-table tbody tr')
    expect(rows[0]!.findAll('button').map(button => button.text())).toEqual(['代签到'])
    expect(rows[1]!.find('button').exists()).toBe(false)
    expect(rows[1]!.text()).toContain('—')

    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await rows[0]!.get('button').trigger('click')
    const dialog = page.get('dialog[open]')
    expect(dialog.get('.dialog__title').text()).toBe('确认到场签到？')
    expect(dialog.get('.dialog__message').text()).toContain('会员 顾清言')
    expect(dialog.get('.dialog__message').text()).toContain('课程《体态评估体验课》')
    await dialog.findAll('button').find(button => button.text() === '代签到')!.trigger('click')
    await flushPromises()
    expect(checkIn).toHaveBeenCalledTimes(1)
    expect(checkIn.mock.calls[0]![0]).toBe('501')
    expect(page.get('.notice--ok').text()).toBe('已签到。')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['booking', '3', '501'] })
  })

  it('代签到结果未知：不重发签到，面板出现，「再查一次」只发详情查询', async () => {
    const checkIn = vi.fn().mockRejectedValue(new ApiError({ message: '服务暂时不可用', action: 'verify', errorType: 'HttpError', requestId: null, recordId: null }, 503))
    const getBooking = vi.fn().mockRejectedValue(failure(404, '未找到', 'NotFound'))
    const { page } = await mountFront({ listBookings: vi.fn().mockResolvedValue(pageOf([ongoing()])), checkIn, getBooking })
    await page.get('.booking-table tbody tr').get('button').trigger('click')
    await page.get('dialog[open]').findAll('button').find(button => button.text() === '代签到')!.trigger('click')
    // 核实链路里查询通知要等一个宏任务：连刷两次确保面板状态落定。
    await flushPromises()
    await flushPromises()
    expect(checkIn).toHaveBeenCalledTimes(1)
    expect(getBooking).toHaveBeenCalledTimes(1)
    expect(getBooking.mock.calls[0]![0]).toBe('501')
    const panel = page.get('.notice--warn')
    expect(panel.text()).toContain('签到结果待核实')
    // 面板写明是哪位会员哪节课的签到，以及再查一次不会重复签到。
    expect(panel.text()).toContain('会员 顾清言，课程《体态评估体验课》')
    expect(panel.text()).toContain('的签到，提交结果还没有核实。再查一次只做查询，不会重复签到。')
    // 详情查询失败（404 也按查询失败处理）：面板停在「暂时无法确认」。
    expect(panel.text()).toContain('暂时无法确认签到结果')

    await panel.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(getBooking).toHaveBeenCalledTimes(2)
    expect(checkIn).toHaveBeenCalledTimes(1)
  })

  it('筛选编号格式不合法时在字段下提示且不发查询；合法的会员编号提交后按 memberId 查询', async () => {
    const { page, router, listBookings } = await mountFront()
    await page.get('#booking-filter-member').setValue('abc')
    await page.get('form.booking-filters').trigger('submit')
    await flushPromises()
    expect(page.get('#booking-filter-id-error').text()).toBe('会员编号应是不以 0 开头的正整数。')
    expect(router.currentRoute.value.query).toEqual({})

    await page.get('#booking-filter-member').setValue('12')
    await page.get('form.booking-filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ memberId: '12' })
    expect(listBookings.mock.calls.at(-1)![0]).toMatchObject({ memberId: '12' })
  })

  it('左栏选中会员后右栏列表跟随：地址栏带 memberId 且页码回到 1', async () => {
    const { page, router, listBookings } = await mountFront({ query: { page: '3' } })
    await selectMember({ page, getMember: vi.fn() } as unknown as Harness)
    // 页码回到默认的 1 时不写参数，查询里只剩 memberId。
    expect(router.currentRoute.value.query).toEqual({ memberId: '12' })
    expect(listBookings.mock.calls.at(-1)![0]).toMatchObject({ page: 1, memberId: '12' })
    // 输入框草稿随地址栏同步。
    expect((page.get('#booking-filter-member').element as HTMLInputElement).value).toBe('12')
  })

  it('带页码与别的筛选时选中会员只改 memberId，其余筛选保留', async () => {
    const { page, router, listBookings } = await mountFront({
      query: { page: '2', sessionId: '9001', status: 'reserved', start: '2026-12-01', end: '2026-12-31' },
    })
    await selectMember({ page, getMember: vi.fn() } as unknown as Harness)
    expect(router.currentRoute.value.query).toEqual({
      sessionId: '9001', status: 'reserved', start: '2026-12-01', end: '2026-12-31', memberId: '12',
    })
    expect(listBookings.mock.calls.at(-1)![0]).toMatchObject({ page: 1, sessionId: '9001', status: 'reserved', memberId: '12' })
  })

  it('点「更换会员」后 memberId 从查询里去掉，其余筛选保留', async () => {
    const { page, router } = await mountFront({ query: { memberId: '12', sessionId: '9001' } })
    await selectMember({ page, getMember: vi.fn() } as unknown as Harness)
    expect(router.currentRoute.value.query).toEqual({ memberId: '12', sessionId: '9001' })
    await page.get('.booking-context').get('button').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ sessionId: '9001' })
    expect(page.find('.member-picker form').exists()).toBe(true)
  })

  it('选会员的资料在途时离开页面：页面卸载后迟到的返回不改写地址栏、不跳转、不抛错', async () => {
    let resolveMember: (view: MemberView) => void = () => {}
    const getMember = vi.fn().mockImplementation(() => new Promise<MemberView>((resolve) => { resolveMember = resolve }))
    const harness = await mountFront({ getMember })
    await harness.page.get('#picker-member-id').setValue('12')
    await harness.page.get('.member-picker form').trigger('submit')
    // 资料在途时没有已选会员也没有草稿，离开确认不拦，页面直接卸载。
    await harness.router.push('/front/members')
    await flushPromises()
    expect(harness.router.currentRoute.value.path).toBe('/front/members')
    expect(harness.page.exists()).toBe(false)
    const replace = vi.spyOn(harness.router, 'replace')
    const push = vi.spyOn(harness.router, 'push')
    resolveMember(MEMBER)
    await flushPromises()
    expect(replace).not.toHaveBeenCalled()
    expect(push).not.toHaveBeenCalled()
    expect(harness.router.currentRoute.value.path).toBe('/front/members')
    expect(harness.router.currentRoute.value.query).toEqual({})
  })

  it('离开确认：已选会员时站内离开先弹对话框，「继续填写」留下、「放弃」放行；什么都没填时直接离开', async () => {
    const dirty = await mountFront()
    await selectMember(dirty)
    const staying = dirty.router.push('/front/members')
    await flushPromises()
    expect(dirty.router.currentRoute.value.path).toBe('/front/bookings')
    const dialog = dirty.page.get('dialog[open]')
    expect(dialog.get('.dialog__title').text()).toBe('放弃已填写的内容？')
    expect(dialog.get('.dialog__message').text()).toBe('返回后未提交的代预约内容与待核实的记录会丢失。')
    await dialogButton(dirty.page, '继续填写').trigger('click')
    await staying
    expect(dirty.router.currentRoute.value.path).toBe('/front/bookings')

    const leaving = dirty.router.push('/front/members')
    await flushPromises()
    await dialogButton(dirty.page, '放弃').trigger('click')
    await leaving
    expect(dirty.router.currentRoute.value.path).toBe('/front/members')

    sessionStorage.clear()
    const clean = await mountFront()
    await clean.router.push('/front/members')
    expect(clean.router.currentRoute.value.path).toBe('/front/members')
  })

  it('代签到结果未知后站内跳转被离开确认拦下（不选会员也拦，待核实的签到也算没办完的事）', async () => {
    const checkIn = vi.fn().mockRejectedValue(new ApiError({ message: '服务暂时不可用', action: 'verify', errorType: 'HttpError', requestId: null, recordId: null }, 503))
    const getBooking = vi.fn().mockRejectedValue(failure(404, '未找到', 'NotFound'))
    const dirty = await mountFront({ listBookings: vi.fn().mockResolvedValue(pageOf([ongoing()])), checkIn, getBooking })
    await dirty.page.get('.booking-table tbody tr').get('button').trigger('click')
    await dirty.page.get('dialog[open]').findAll('button').find(button => button.text() === '代签到')!.trigger('click')
    await flushPromises()
    await flushPromises()
    expect(dirty.page.find('.notice--warn').exists()).toBe(true)
    const leaving = dirty.router.push('/front/members')
    await flushPromises()
    expect(dirty.router.currentRoute.value.path).toBe('/front/bookings')
    const dialog = dirty.page.get('dialog[open]')
    expect(dialog.get('.dialog__title').text()).toBe('放弃已填写的内容？')
    expect(dialog.get('.dialog__message').text()).toBe('返回后未提交的代预约内容与待核实的记录会丢失。')
    await dialogButton(dirty.page, '继续填写').trigger('click')
    await leaving
    expect(dirty.router.currentRoute.value.path).toBe('/front/bookings')
  })

  it('全局跳转不弹离开确认：已选会员时 push 到 login / unavailable 直接放行', async () => {
    for (const name of ['login', 'unavailable']) {
      const harness = await mountFront()
      await selectMember(harness)
      await harness.router.push({ name })
      await flushPromises()
      expect(harness.router.currentRoute.value.name, name).toBe(name)
      // 确认框的 <dialog> 常驻 DOM，判断有没有弹出的看 open 属性。
      expect(harness.page.find('dialog[open]').exists(), name).toBe(false)
      expect(harness.page.exists(), name).toBe(false)
    }
  })
})
