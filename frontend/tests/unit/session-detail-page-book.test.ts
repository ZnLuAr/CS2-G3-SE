import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import SessionDetailPage from '../../src/features/courses/sessions/pages/SessionDetailPage.vue'
import { appContextKey } from '../../src/app/context'
import { courseSessionApiKey, type CourseSessionApi, type CourseSessionView } from '../../src/features/courses/sessions/api'
import { reservationApiKey, type BookingView, type ReservationsApi } from '../../src/features/reservations/api'
import { waitlistApiKey, type WaitlistApi, type WaitlistView } from '../../src/features/reservations/waitlist/api'
import type { PendingCommandsStore } from '../../src/shared/pendingCommands'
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
const RECEPTIONIST: Actor = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }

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

function booking(): BookingView {
  return {
    id: '501', memberId: '12', memberName: '顾清言', lessonPackageId: '77', session: session(),
    status: 'reserved', bookedAt: '2026-12-01T10:00:00Z', checkedInAt: null, closedAt: null,
  }
}

function waitlistEntry(overrides: Partial<WaitlistView> = {}): WaitlistView {
  return {
    id: '5001', memberId: '12', sessionId: '9001', lessonPackageId: '77',
    status: 'waiting', bookingId: null, joinedAt: '2026-12-08T09:30:00Z', closedAt: null, queuePosition: 2,
    ...overrides,
  }
}

interface Harness {
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  book: ReturnType<typeof vi.fn>
  joinWaitlist: ReturnType<typeof vi.fn>
  save: ReturnType<typeof vi.fn>
  queryClient: QueryClient
}

async function mountDetail(options: {
  actor?: Actor
  session?: CourseSessionView
  getSession?: ReturnType<typeof vi.fn>
  book?: ReturnType<typeof vi.fn>
  joinWaitlist?: ReturnType<typeof vi.fn>
  saveThrows?: boolean
} = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/sessions', component: { template: '<div>列表页</div>' } },
      { path: '/sessions/:sessionId', component: SessionDetailPage },
      { path: '/bookings', component: { template: '<div>我的预约</div>' } },
      { path: '/waitlist', component: { template: '<div>我的候补</div>' } },
    ],
  })
  router.push('/sessions/9001')
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const book = options.book ?? vi.fn().mockResolvedValue(booking())
  const joinWaitlist = options.joinWaitlist ?? vi.fn().mockResolvedValue(waitlistEntry())
  const save = vi.fn(() => { if (options.saveThrows) throw new DOMException('QuotaExceededError') })
  const pendingCommands = { save, remove: vi.fn(), listFor: () => [] } as unknown as PendingCommandsStore
  const wrapper = mount(SessionDetailPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [courseSessionApiKey as symbol]: { listSessions: vi.fn(), getSession: options.getSession ?? vi.fn().mockResolvedValue(options.session ?? session()) } as unknown as CourseSessionApi,
        [reservationApiKey as symbol]: { book } as unknown as ReservationsApi,
        [waitlistApiKey as symbol]: { joinWaitlist, getWaitlistByRequest: vi.fn() } as unknown as WaitlistApi,
        [appContextKey as symbol]: {
          auth: reactive({ actor: options.actor ?? MEMBER }), fatalMessage: ref<string | null>(null), pendingCommands,
        },
      },
    },
  })
  await flushPromises()
  return { page: wrapper, router, book, joinWaitlist, save, queryClient }
}

const dialogButton = (page: VueWrapper, text: string) =>
  page.get('dialog[open]').findAll('button').find(button => button.text() === text)!

describe('课次详情页的会员预约动作（模拟响应）', () => {
  it('会员看已排且未开课的课次时出现「预约」主按钮；前台与管理员、已下课的课次都没有动作区', async () => {
    const member = await mountDetail()
    expect(member.page.get('.booking-panel').attributes('aria-label')).toBe('预约该课次')
    expect(member.page.get('.booking-panel .btn-primary').text()).toBe('预约')

    const staff = await mountDetail({ actor: RECEPTIONIST })
    expect(staff.page.find('.booking-panel').exists()).toBe(false)
    expect(staff.page.find('.btn-primary').exists()).toBe(false)

    const finished = await mountDetail({ session: session({ status: 'completed', occupiedCount: 1, availableCount: 0 }) })
    expect(finished.page.find('.booking-panel').exists()).toBe(false)
  })

  it('确认框展示课次摘要与课包输入；空课包在字段下提示，不发请求', async () => {
    const { page, book } = await mountDetail()
    await page.get('.booking-panel .btn-primary').trigger('click')
    const dialog = page.get('dialog[open]')
    expect(dialog.get('.dialog__title').text()).toBe('确认预约该课次？')
    expect(dialog.text()).toContain('余位 1')
    expect(dialog.text()).toContain('课次编号 9001')
    await dialogButton(page, '确认预约').trigger('click')
    await flushPromises()
    expect(page.get('#book-package-id-error').text()).toBe('请填写课包编号。')
    expect(book).not.toHaveBeenCalled()
  })

  it('预约成功：以会员本人的编号发预约命令，提示已预约并给「查看我的预约」链接，失效课次与预约缓存，动作按钮让位给提示条', async () => {
    const { page, book, queryClient } = await mountDetail()
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.get('.booking-panel .btn-primary').trigger('click')
    await page.get('#book-package-id').setValue('77')
    await dialogButton(page, '确认预约').trigger('click')
    await flushPromises()
    expect(book).toHaveBeenCalledTimes(1)
    expect(book.mock.calls[0]![0]).toEqual({ memberId: '12', sessionId: '9001', lessonPackageId: '77' })
    expect(book.mock.calls[0]![1]).toMatch(/^[0-9a-f-]{36}$/)
    const notice = page.get('.notice--ok')
    expect(notice.text()).toBe('已预约。查看我的预约')
    expect(notice.get('a').attributes('href')).toBe('/bookings')
    expect(page.find('.booking-panel .btn-primary').exists()).toBe(false)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '7', '9001'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['bookings'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['booking', '7', '501'] })
  })

  it('满员 409：同一确认框切到候补确认态（课包保留），重复预约 409 仍展示服务端文案', async () => {
    const capacity = new ApiError({ message: '课次剩余名额不足', action: 'continue', errorType: 'CapacityExceeded', requestId: null, recordId: null }, 409)
    const first = await mountDetail({ book: vi.fn().mockRejectedValue(capacity) })
    await first.page.get('.booking-panel .btn-primary').trigger('click')
    await first.page.get('#book-package-id').setValue('77')
    await dialogButton(first.page, '确认预约').trigger('click')
    await flushPromises()
    const dialog = first.page.get('dialog[open]')
    expect(dialog.get('.dialog__title').text()).toBe('加入候补队列？')
    expect(dialog.text()).toContain('该课次已满。')
    expect(dialog.text()).toContain('是否加入候补队列？')
    expect((first.page.get('#book-package-id').element as HTMLInputElement).value).toBe('77')
    expect(first.joinWaitlist).not.toHaveBeenCalled()

    const conflict = new ApiError({ message: '已有预约记录', action: 'continue', errorType: 'InvalidState', requestId: null, recordId: null }, 409)
    const second = await mountDetail({ book: vi.fn().mockRejectedValue(conflict) })
    await second.page.get('.booking-panel .btn-primary').trigger('click')
    await second.page.get('#book-package-id').setValue('77')
    await dialogButton(second.page, '确认预约').trigger('click')
    await flushPromises()
    expect(second.page.get('dialog[open]').get('.notice--err').text()).toBe('已有预约记录')
  })

  it('满员后加入候补：用新的请求编号发加入命令，失效候补缓存不动课次与预约，提示当前位置并给「查看我的候补」链接', async () => {
    const capacity = new ApiError({ message: '课次剩余名额不足', action: 'continue', errorType: 'CapacityExceeded', requestId: null, recordId: null }, 409)
    const { page, book, joinWaitlist, queryClient } = await mountDetail({ book: vi.fn().mockRejectedValue(capacity) })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.get('.booking-panel .btn-primary').trigger('click')
    await page.get('#book-package-id').setValue('77')
    await dialogButton(page, '确认预约').trigger('click')
    await flushPromises()
    await dialogButton(page, '加入候补').trigger('click')
    await flushPromises()
    expect(book).toHaveBeenCalledTimes(1)
    expect(joinWaitlist).toHaveBeenCalledTimes(1)
    expect(joinWaitlist.mock.calls[0]![0]).toEqual({ memberId: '12', sessionId: '9001', lessonPackageId: '77' })
    // 两步不共享事务：候补用新的请求编号，不复用预约提交的编号。
    expect(joinWaitlist.mock.calls[0]![1]).not.toBe(book.mock.calls[0]![1])
    expect(joinWaitlist.mock.calls[0]![1]).toMatch(/^[0-9a-f-]{36}$/)
    expect(page.find('dialog[open]').exists()).toBe(false)
    const notice = page.get('.notice--ok')
    expect(notice.text()).toBe('已加入候补，当前第 2 位。查看我的候补')
    expect(notice.get('a').attributes('href')).toBe('/waitlist')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['waitlist'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['waitlistEntry', '7', '5001'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['sessionWaitlistSummary', '7', '9001'] })
    expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ['courseSession', '7', '9001'] })
    expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ['bookings'] })
  })

  it('加入候补被告知尚有空位（SessionNotFull）：服务端文案显示在确认框内并切回预约态；刷新课次缓存让余位跟上', async () => {
    const capacity = new ApiError({ message: '课次剩余名额不足', action: 'continue', errorType: 'CapacityExceeded', requestId: null, recordId: null }, 409)
    const freed = new ApiError({ message: '该课次尚有空位，请直接预约', action: 'continue', errorType: 'SessionNotFull', requestId: null, recordId: null }, 409)
    const { page, queryClient } = await mountDetail({ book: vi.fn().mockRejectedValueOnce(capacity), joinWaitlist: vi.fn().mockRejectedValueOnce(freed) })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.get('.booking-panel .btn-primary').trigger('click')
    await page.get('#book-package-id').setValue('77')
    await dialogButton(page, '确认预约').trigger('click')
    await flushPromises()
    await dialogButton(page, '加入候补').trigger('click')
    await flushPromises()
    const dialog = page.get('dialog[open]')
    expect(dialog.get('.dialog__title').text()).toBe('确认预约该课次？')
    expect(dialog.get('.notice--err').text()).toBe('该课次尚有空位，请直接预约')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '7', '9001'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
  })

  it('409 但错误类型不是 SessionNotFull（文案恰好含「尚有空位」）：留在候补确认态按普通拒绝处理，不刷新课次缓存', async () => {
    const capacity = new ApiError({ message: '该课次已满', action: 'continue', errorType: 'CapacityExceeded', requestId: null, recordId: null }, 409)
    const conflict = new ApiError({ message: '该课次尚有空位，请直接预约', action: 'continue', errorType: 'InvalidState', requestId: null, recordId: null }, 409)
    const { page, queryClient } = await mountDetail({ book: vi.fn().mockRejectedValueOnce(capacity), joinWaitlist: vi.fn().mockRejectedValueOnce(conflict) })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.get('.booking-panel .btn-primary').trigger('click')
    await page.get('#book-package-id').setValue('77')
    await dialogButton(page, '确认预约').trigger('click')
    await flushPromises()
    await dialogButton(page, '加入候补').trigger('click')
    await flushPromises()
    const dialog = page.get('dialog[open]')
    expect(dialog.get('.dialog__title').text()).toBe('加入候补队列？')
    expect(dialog.get('.notice--err').text()).toBe('该课次尚有空位，请直接预约')
    expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ['courseSession', '7', '9001'] })
    expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
  })

  it('加入候补结果未知：只发一次加入命令，请求编号存进待核实记录，提示去我的候补核实；存储不可用时说明恢复办法', async () => {
    const capacity = new ApiError({ message: '课次剩余名额不足', action: 'continue', errorType: 'CapacityExceeded', requestId: null, recordId: null }, 409)
    const crashed = await mountDetail({
      book: vi.fn().mockRejectedValueOnce(capacity),
      joinWaitlist: vi.fn().mockRejectedValueOnce(new TypeError('adapter crashed')),
    })
    await crashed.page.get('.booking-panel .btn-primary').trigger('click')
    await crashed.page.get('#book-package-id').setValue('77')
    await dialogButton(crashed.page, '确认预约').trigger('click')
    await flushPromises()
    await dialogButton(crashed.page, '加入候补').trigger('click')
    await flushPromises()
    expect(crashed.joinWaitlist).toHaveBeenCalledTimes(1)
    expect(crashed.save).toHaveBeenCalledTimes(1)
    const record = crashed.save.mock.calls[0]![1] as { operation: string; input: unknown }
    expect(record.operation).toBe('join_waitlist')
    expect(record.input).toEqual({ memberId: '12', sessionId: '9001', lessonPackageId: '77' })
    expect(crashed.page.find('dialog[open]').exists()).toBe(false)
    expect(crashed.page.get('.notice--warn').text()).toContain('候补提交结果还没有核实')
    expect(crashed.page.get('.notice--warn').get('a').attributes('href')).toBe('/waitlist')

    const noStorage = await mountDetail({
      book: vi.fn().mockRejectedValueOnce(capacity),
      joinWaitlist: vi.fn().mockRejectedValueOnce(new TypeError('adapter crashed')),
      saveThrows: true,
    })
    await noStorage.page.get('.booking-panel .btn-primary').trigger('click')
    await noStorage.page.get('#book-package-id').setValue('77')
    await dialogButton(noStorage.page, '确认预约').trigger('click')
    await flushPromises()
    await dialogButton(noStorage.page, '加入候补').trigger('click')
    await flushPromises()
    expect(noStorage.page.get('.notice--warn').text()).toContain('浏览器存储不可用')
    expect(noStorage.page.get('.notice--warn').find('a').exists()).toBe(false)
  })

  it('预约成功后换到另一个课次，预约提示随课次编号变化清空', async () => {
    const { page, router } = await mountDetail()
    await page.get('.booking-panel .btn-primary').trigger('click')
    await page.get('#book-package-id').setValue('77')
    await dialogButton(page, '确认预约').trigger('click')
    await flushPromises()
    expect(page.get('.notice--ok').text()).toContain('已预约。')
    // 同一路由、参数变化时组件被复用（浏览器前进后退）：上一课次的提示不留在新课次上。
    await router.push('/sessions/9002')
    await flushPromises()
    expect(page.find('.notice--ok').exists()).toBe(false)
    expect(page.get('.booking-panel .btn-primary').text()).toBe('预约')
  })

  it('提交在途时换到另一个课次：迟到的成功结果只失效缓存，新课次的动作区没有上一课次的提示、仍是自己的「预约」按钮', async () => {
    let resolveBook: (view: BookingView) => void = () => {}
    const book = vi.fn().mockImplementation(() => new Promise<BookingView>((resolve) => { resolveBook = resolve }))
    const getSession = vi.fn((id: string) => Promise.resolve(id === '9002' ? session({ id: '9002' }) : session()))
    const { page, router, queryClient } = await mountDetail({ book, getSession })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.get('.booking-panel .btn-primary').trigger('click')
    await page.get('#book-package-id').setValue('77')
    await dialogButton(page, '确认预约').trigger('click')
    // 提交在途时经路由参数换到另一个课次（同一路由组件复用，浏览器前进后退同样触发）。
    await router.push('/sessions/9002')
    await flushPromises()
    resolveBook(booking())
    await flushPromises()
    // 迟到的成功结果照常失效上一课次的缓存，但「已预约」提示不落在新课次的动作区上。
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '7', '9001'] })
    expect(page.find('.notice--ok').exists()).toBe(false)
    expect(page.get('.booking-panel .btn-primary').text()).toBe('预约')
    expect(page.get('.booking-panel .btn-primary').attributes('disabled')).toBeUndefined()
  })

  it('结果未知：只发一次预约命令，请求编号存进待核实记录，提示去我的预约核实；存储不可用时说明恢复办法', async () => {
    const crashed = await mountDetail({ book: vi.fn().mockRejectedValue(new TypeError('adapter crashed')) })
    await crashed.page.get('.booking-panel .btn-primary').trigger('click')
    await crashed.page.get('#book-package-id').setValue('77')
    await dialogButton(crashed.page, '确认预约').trigger('click')
    await flushPromises()
    expect(crashed.book).toHaveBeenCalledTimes(1)
    expect(crashed.save).toHaveBeenCalledTimes(1)
    const record = crashed.save.mock.calls[0]![1] as { operation: string; input: unknown }
    expect(record.operation).toBe('book')
    expect(record.input).toEqual({ memberId: '12', sessionId: '9001', lessonPackageId: '77' })
    expect(crashed.page.find('dialog[open]').exists()).toBe(false)
    expect(crashed.page.get('.notice--warn').text()).toContain('预约提交结果还没有核实')
    expect(crashed.page.get('.notice--warn').get('a').attributes('href')).toBe('/bookings')

    const noStorage = await mountDetail({ book: vi.fn().mockRejectedValue(new TypeError('adapter crashed')), saveThrows: true })
    await noStorage.page.get('.booking-panel .btn-primary').trigger('click')
    await noStorage.page.get('#book-package-id').setValue('77')
    await dialogButton(noStorage.page, '确认预约').trigger('click')
    await flushPromises()
    expect(noStorage.page.get('.notice--warn').text()).toContain('浏览器存储不可用')
    expect(noStorage.page.get('.notice--warn').find('a').exists()).toBe(false)
  })
})
