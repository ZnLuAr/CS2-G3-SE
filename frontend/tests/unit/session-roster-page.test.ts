import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper, type DOMWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import CoachRosterPage from '../../src/features/attendance/pages/CoachRosterPage.vue'
import AdminRosterPage from '../../src/features/attendance/pages/AdminRosterPage.vue'
import { appContextKey } from '../../src/app/context'
import {
  attendanceApiKey, createAttendanceApi, type AttendanceApi,
} from '../../src/features/attendance/api'
import type { BookingView, ConsumptionView } from '../../src/features/attendance/api'
import { courseSessionApiKey, createCourseSessionApi, type CourseSessionApi, type CourseSessionView } from '../../src/features/courses/sessions/api'
import type { ApiClient } from '../../src/shared/api/client'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor, Page } from '../../src/shared/api/types'

// jsdom 没有实现 <dialog> 的 showModal / close：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件，和浏览器一致。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
})

// 单元测试固定在 UTC+8 运行（vitest.config.ts 的 test.env.TZ）。
const COACH: Actor = { accountId: '3', role: 'coach', memberId: null, coachId: '13' }
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }

function iso(minutesFromNow: number): string {
  return new Date(Date.now() + minutesFromNow * 60_000).toISOString()
}

function session(overrides: Partial<CourseSessionView> = {}): CourseSessionView {
  return {
    id: '9001',
    course: { id: '21', name: '体态评估体验课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: '2026-11-21T06:30:00Z', updatedAt: '2026-11-21T06:30:00Z' },
    coach: { id: '13', name: '李教练', isActive: true, createdAt: '2026-10-01T02:00:00Z', updatedAt: '2026-10-01T02:00:00Z' },
    room: { id: '4', name: '私教室 B', location: '2 层东区', isActive: true, createdAt: '2026-10-01T02:00:00Z', updatedAt: '2026-10-01T02:00:00Z' },
    courseName: '体态评估体验课',
    kind: 'private',
    durationMinutes: 60,
    // 默认课中：动作显隐矩阵的测试按需覆盖起止时间。
    startsAt: iso(-10),
    endsAt: iso(50),
    capacity: 1,
    occupiedCount: 0,
    availableCount: 1,
    status: 'scheduled',
    createdAt: '2026-11-21T06:30:00Z',
    updatedAt: '2026-11-21T06:30:00Z',
    ...overrides,
  }
}

function booking(status: BookingView['status'], overrides: Partial<BookingView> = {}): BookingView {
  return {
    id: '8001',
    memberId: '12',
    memberName: '测试会员',
    lessonPackageId: '55',
    session: session(),
    status,
    bookedAt: '2026-11-21T06:30:00Z',
    checkedInAt: status === 'checked_in' ? iso(-5) : null,
    closedAt: status === 'completed' || status === 'no_show' ? iso(-1) : null,
    ...overrides,
  }
}

function consumption(): ConsumptionView {
  return { id: '3001', bookingId: '8001', lessonPackageId: '55', lessonsUsed: 1, completedAt: iso(-1), operatorId: '3' }
}

function bookingPage(items: BookingView[], total = items.length, page = 1, pageSize = 20): Page<BookingView> {
  return { items, total, page, pageSize }
}

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', recordId: string | null = null): ApiError {
  return new ApiError({ message, action, errorType, requestId: null, recordId }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  getSession: ReturnType<typeof vi.fn>
  listSessionBookings: ReturnType<typeof vi.fn>
  checkIn: ReturnType<typeof vi.fn>
  correctAttendance: ReturnType<typeof vi.fn>
  completeLesson: ReturnType<typeof vi.fn>
  markNoShow: ReturnType<typeof vi.fn>
  invalidate: ReturnType<typeof vi.fn>
}

async function mountRoster(
  page: typeof CoachRosterPage | typeof AdminRosterPage,
  url: string,
  actor: Actor,
  options: {
    getSession?: ReturnType<typeof vi.fn>
    listSessionBookings?: ReturnType<typeof vi.fn>
    checkIn?: ReturnType<typeof vi.fn>
    correctAttendance?: ReturnType<typeof vi.fn>
    completeLesson?: ReturnType<typeof vi.fn>
    markNoShow?: ReturnType<typeof vi.fn>
  } = {},
): Promise<Harness> {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
  const getSession = options.getSession ?? vi.fn().mockResolvedValue(session())
  const listSessionBookings = options.listSessionBookings ?? vi.fn().mockResolvedValue(bookingPage([booking('reserved')]))
  const attendanceApi = createAttendanceApi({ request: vi.fn(), cancelRequests: vi.fn() } as unknown as ApiClient)
  // vi.fn() 的 Mock 类型与具体函数签名互斥，整体断言成接口形状（与会员域测试同口径）。
  const api = {
    ...attendanceApi,
    listSessionBookings: options.listSessionBookings ?? listSessionBookings,
    checkIn: options.checkIn ?? attendanceApi.checkIn,
    correctAttendance: options.correctAttendance ?? attendanceApi.correctAttendance,
    completeLesson: options.completeLesson ?? attendanceApi.completeLesson,
    markNoShow: options.markNoShow ?? attendanceApi.markNoShow,
  } as unknown as AttendanceApi
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/coach/attendance', component: { template: '<div>到课记录</div>' } },
      { path: '/admin/attendance', component: { template: '<div>到课管理</div>' } },
      { path: '/coach/sessions/:sessionId/attendees', component: page },
      { path: '/admin/attendance/sessions/:sessionId', component: page },
    ],
  })
  router.push(url)
  await router.isReady()
  const wrapper = mount(page, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [courseSessionApiKey as symbol]: { listSessions: vi.fn(), getSession } as unknown as CourseSessionApi,
        [attendanceApiKey as symbol]: api,
        // auth 是 Pinia store：实例上的 actor 是解包后的值，这里按同形状提供。
        [appContextKey as symbol]: { auth: { actor }, fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  await flushPromises()
  return {
    wrapper, router, queryClient, getSession, listSessionBookings,
    checkIn: options.checkIn ?? vi.fn(), correctAttendance: options.correctAttendance ?? vi.fn(),
    completeLesson: options.completeLesson ?? vi.fn(), markNoShow: options.markNoShow ?? vi.fn(),
    invalidate,
  }
}

const mountCoachRoster = (url = '/coach/sessions/9001/attendees', options?: Parameters<typeof mountRoster>[3]) =>
  mountRoster(CoachRosterPage, url, COACH, options)

/** 名单行里当前可见的动作按钮文案。 */
function actionLabels(row: DOMWrapper<Element>): string[] {
  return row.findAll('.roster-actions > button').map(button => button.text())
}

describe('学员名单页（教练，模拟响应）', () => {
  it('渲染课次头与名单行：会员、编号、课包、状态徽标、签到与结算时间、返回链接指向到课记录', async () => {
    const listSessionBookings = vi.fn().mockResolvedValue(bookingPage([
      booking('checked_in'),
      booking('completed', { id: '8002', checkedInAt: iso(-30), closedAt: iso(-2) }),
    ]))
    const { wrapper } = await mountCoachRoster('/coach/sessions/9001/attendees', { listSessionBookings })
    expect(wrapper.get('.back').text()).toBe('返回到课记录')
    expect(wrapper.get('.back').attributes('href')).toBe('/coach/attendance')
    expect(wrapper.get('.session-identity__name').text()).toBe('体态评估体验课')
    expect(wrapper.text()).toContain('课次编号')
    expect(wrapper.findAll('thead th').map(th => th.text()))
      .toEqual(['会员', '会员编号', '课包编号', '状态', '签到时间', '结算 / 关闭时间', '动作'])
    const rows = wrapper.findAll('tbody tr')
    expect(rows[0]!.findAll('td')[1]!.text()).toBe('12')
    expect(rows[0]!.findAll('td')[2]!.text()).toBe('55')
    expect(rows[0]!.find('.badge').text()).toBe('已签到')
    expect(rows[1]!.find('.badge').text()).toBe('已完成')
    // 结算 / 关闭时间空值显示破折号。
    expect(rows[0]!.findAll('td')[5]!.text()).toBe('—')
    expect(wrapper.text()).toContain('共 2 条预约')
    expect(wrapper.text()).toContain('消课与缺席的课包变动以结算结果为准')
    // 名单查询参数：第 1 页、20 条，带中止信号。
    expect(listSessionBookings).toHaveBeenCalledWith('9001', { page: 1, pageSize: 20 }, expect.any(AbortSignal))
  })

  it('课次头查询 404 时显示未找到与返回动作', async () => {
    const { wrapper, listSessionBookings } = await mountCoachRoster('/coach/sessions/9001/attendees', {
      getSession: vi.fn().mockRejectedValue(failure(404, '没有找到这个课次', 'NotFoundError')),
    })
    expect(wrapper.get('[role="alert"]').text()).toContain('没有找到这个课次')
    expect(wrapper.text()).toContain('这个课次不存在，或当前账号无法查看。')
    expect(wrapper.get('[role="alert"] a').text()).toBe('返回到课记录')
    expect(wrapper.find('.back').exists()).toBe(false)
    // 课次头没好不发名单请求。
    expect(listSessionBookings).not.toHaveBeenCalled()
  })

  it('课次编号不合法时不发请求，按未找到显示', async () => {
    const { wrapper, getSession } = await mountCoachRoster('/coach/sessions/abc/attendees')
    expect(getSession).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('课次编号应是不以 0 开头的正整数')
  })

  it('教练打开他人课次（404）与课次头加载失败（非 404）是两种状态', async () => {
    const { wrapper } = await mountCoachRoster('/coach/sessions/9001/attendees', {
      getSession: vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务。')),
    })
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('课次信息加载失败')
    await alert.get('button').trigger('click')
    await flushPromises()
    // 重试仍失败，保持替换式错误态（getSession 是同一个 mock）。
    expect(wrapper.get('[role="alert"]').text()).toContain('课次信息加载失败')
  })

  it('课次头已有数据后刷新失败：保留课次头与名单，重试成功后撤掉提示', async () => {
    const checkIn = vi.fn().mockResolvedValue(booking('checked_in'))
    const getSession = vi.fn()
      .mockResolvedValueOnce(session())
      // 签到成功后课次详情重取失败；点「重试」时恢复。
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务。'))
      .mockResolvedValueOnce(session({ occupiedCount: 1, availableCount: 0 }))
    const { wrapper } = await mountCoachRoster('/coach/sessions/9001/attendees', { checkIn, getSession })
    expect(wrapper.text()).not.toContain('课次信息刷新失败')

    await wrapper.get('.roster-actions button').trigger('click')
    await wrapper.get('.dialog__actions').findAll('button')[1]!.trigger('click')
    await flushPromises()
    await flushPromises()
    // 成功提示照常显示；课次头与名单都还在，只在课次头上方补「课次信息刷新失败」与重试入口。
    expect(wrapper.get('.notice--ok').text()).toContain('已为 测试会员 签到')
    const refreshFailure = wrapper.findAll('[role="alert"]').find(node => node.text().includes('课次信息刷新失败'))
    expect(refreshFailure).toBeDefined()
    expect(wrapper.get('.session-identity__name').text()).toBe('体态评估体验课')
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)

    await refreshFailure!.get('button').trigger('click')
    await flushPromises()
    await flushPromises()
    expect(wrapper.text()).not.toContain('课次信息刷新失败')
    expect(wrapper.get('.session-identity__name').text()).toBe('体态评估体验课')
  })

  it('名单为空显示空状态，没有预约时无动作', async () => {
    const { wrapper } = await mountCoachRoster('/coach/sessions/9001/attendees', {
      listSessionBookings: vi.fn().mockResolvedValue(bookingPage([], 0)),
    })
    expect(wrapper.text()).toContain('这节课还没有预约记录')
    expect(wrapper.text()).toContain('会员预约后会出现在这里。')
    expect(wrapper.find('tbody').exists()).toBe(false)
  })

  it('名单首次失败显示替换式错误；响应形状不对按读取失败处理', async () => {
    const { wrapper } = await mountCoachRoster('/coach/sessions/9001/attendees', {
      listSessionBookings: vi.fn().mockRejectedValue(failure(403, '当前账号不能查看这份名单。', 'PermissionDenied')),
    })
    expect(wrapper.get('[role="alert"]').text()).toContain('学员名单加载失败')
    expect(wrapper.get('[role="alert"]').text()).toContain('当前账号不能查看这份名单。')

    const bad = await mountCoachRoster('/coach/sessions/9001/attendees', {
      listSessionBookings: vi.fn().mockResolvedValue({ items: [{ id: '8001' }], total: 1, page: 1, pageSize: 20 }),
    })
    expect(bad.wrapper.get('[role="alert"]').text()).toContain('到课数据格式不正确，请稍后重试。')
  })

  it('动作显隐矩阵：课中签到 / 更正为未到场，课后补签、消课、缺席、更正，课前只有弱提示', async () => {
    // 课中：reserved → 签到；checked_in → 更正为未到场。
    const mid = await mountCoachRoster('/coach/sessions/9001/attendees', {
      listSessionBookings: vi.fn().mockResolvedValue(bookingPage([
        booking('reserved'),
        booking('checked_in', { id: '8002' }),
      ])),
    })
    expect(actionLabels(mid.wrapper.findAll('tbody tr')[0]!)).toEqual(['签到'])
    expect(actionLabels(mid.wrapper.findAll('tbody tr')[1]!)).toEqual(['更正为未到场'])

    // 课后：reserved → 补签 + 标记缺席（红字）；checked_in → 消课（红字）+ 更正为未到场。
    const after = await mountCoachRoster('/coach/sessions/9001/attendees', {
      listSessionBookings: vi.fn().mockResolvedValue(bookingPage([
        booking('reserved', { session: session({ startsAt: iso(-120), endsAt: iso(-60) }) }),
        booking('checked_in', { id: '8002', checkedInAt: iso(-90), session: session({ startsAt: iso(-120), endsAt: iso(-60) }) }),
      ])),
    })
    expect(actionLabels(after.wrapper.findAll('tbody tr')[0]!)).toEqual(['补签', '标记缺席'])
    expect(actionLabels(after.wrapper.findAll('tbody tr')[1]!)).toEqual(['消课', '更正为未到场'])
    const dangerLabels = after.wrapper.findAll('tbody .btn-danger').map(button => button.text())
    expect(dangerLabels).toEqual(['标记缺席', '消课'])

    // 课前：reserved 无按钮只有弱提示；checked_in 按状态机不可达，无按钮无提示。
    const before = await mountCoachRoster('/coach/sessions/9001/attendees', {
      listSessionBookings: vi.fn().mockResolvedValue(bookingPage([
        booking('reserved', { session: session({ startsAt: iso(60), endsAt: iso(120) }) }),
        booking('checked_in', { id: '8002', session: session({ startsAt: iso(60), endsAt: iso(120) }) }),
      ])),
    })
    expect(actionLabels(before.wrapper.findAll('tbody tr')[0]!)).toEqual([])
    expect(before.wrapper.get('.roster-hint').text()).toBe('开课后可签到')
    expect(actionLabels(before.wrapper.findAll('tbody tr')[1]!)).toEqual([])
    expect(before.wrapper.findAll('tbody tr')[1]!.find('.roster-hint').exists()).toBe(false)
  })

  it('终态预约与已取消、已完成课次不提供任何动作', async () => {
    const { wrapper } = await mountCoachRoster('/coach/sessions/9001/attendees', {
      listSessionBookings: vi.fn().mockResolvedValue(bookingPage([
        booking('completed', { session: session({ startsAt: iso(-120), endsAt: iso(-60) }) }),
        booking('no_show', { id: '8002' }),
        booking('cancelled', { id: '8003' }),
        booking('reserved', { id: '8004', session: session({ status: 'cancelled' }) }),
      ])),
    })
    for (const row of wrapper.findAll('tbody tr')) {
      expect(actionLabels(row)).toEqual([])
      expect(row.find('.roster-hint').exists()).toBe(false)
    }
  })

  it('签到走确认对话框：正文含会员名与编号，确认后才发请求，取消不发', async () => {
    const checkIn = vi.fn().mockResolvedValue(booking('checked_in'))
    const { wrapper, invalidate } = await mountCoachRoster('/coach/sessions/9001/attendees', { checkIn })
    await wrapper.get('.roster-actions button').trigger('click')
    expect(wrapper.get('.dialog__title').text()).toBe('确认为会员签到？')
    expect(wrapper.get('.dialog__message').text()).toContain('测试会员')
    expect(wrapper.get('.dialog__message').text()).toContain('会员编号 12')
    expect(checkIn).not.toHaveBeenCalled()

    // 取消是主按钮（第一个），点它不发请求。
    const dialogButtons = wrapper.get('.dialog__actions').findAll('button')
    expect(dialogButtons[0]!.classes()).toContain('btn-primary')
    await dialogButtons[0]!.trigger('click')
    await flushPromises()
    expect(checkIn).not.toHaveBeenCalled()

    await wrapper.get('.roster-actions button').trigger('click')
    await wrapper.get('.dialog__actions').findAll('button')[1]!.trigger('click')
    await flushPromises()
    expect(checkIn).toHaveBeenCalledTimes(1)
    expect(checkIn).toHaveBeenCalledWith('8001')
    // 成功提示与三个键的失效：名单、课次详情、课表列表。
    expect(wrapper.get('.notice--ok').text()).toContain('已为 测试会员 签到')
    const invalidated = invalidate.mock.calls.map(call => call[0]?.queryKey)
    expect(invalidated).toContainEqual(['sessionBookings', '3', '9001'])
    expect(invalidated).toContainEqual(['courseSession', '3', '9001'])
    expect(invalidated).toContainEqual(['courseSessions', '3'])
  })

  it('消课与缺席的确认是破坏性（实色红），成功文案写明扣 1 节与释放占用', async () => {
    const completeLesson = vi.fn().mockResolvedValue(consumption())
    const { wrapper } = await mountCoachRoster('/coach/sessions/9001/attendees', {
      listSessionBookings: vi.fn().mockResolvedValue(bookingPage([
        booking('checked_in', { session: session({ startsAt: iso(-120), endsAt: iso(-60) }) }),
      ])),
      completeLesson,
    })
    await wrapper.get('.roster-actions button').trigger('click')
    expect(wrapper.get('.dialog__title').text()).toBe('确认消课？')
    expect(wrapper.get('.dialog__message').text()).toContain('课包（编号 55）扣除 1 节')
    const confirmButton = wrapper.get('.dialog__actions').findAll('button')[1]!
    expect(confirmButton.classes()).toContain('btn-danger--solid')
    await confirmButton.trigger('click')
    await flushPromises()
    expect(completeLesson).toHaveBeenCalledWith('8001')
    expect(wrapper.get('.notice--ok').text()).toContain('已完成消课：课包 55 扣除 1 节')

    const markNoShow = vi.fn().mockResolvedValue(booking('no_show'))
    const absent = await mountCoachRoster('/coach/sessions/9001/attendees', {
      listSessionBookings: vi.fn().mockResolvedValue(bookingPage([
        booking('reserved', { session: session({ startsAt: iso(-120), endsAt: iso(-60) }) }),
      ])),
      markNoShow,
    })
    // 课后已预约行的第二个动作是「标记缺席」。
    await absent.wrapper.findAll('.roster-actions > button')[1]!.trigger('click')
    expect(absent.wrapper.get('.dialog__message').text()).toBe('将为 测试会员（会员编号 12）标记缺席：释放 1 节课包占用、不扣除课节；标记后不能再补签。')
    await absent.wrapper.get('.dialog__actions').findAll('button')[1]!.trigger('click')
    await flushPromises()
    expect(markNoShow).toHaveBeenCalledWith('8001')
    expect(absent.wrapper.get('.notice--ok').text()).toContain('已标记缺席')
  })

  it('409 显示后端原句并刷新名单与占用', async () => {
    const checkIn = vi.fn().mockRejectedValue(failure(409, '课次或预约已经关闭', 'InvalidState'))
    const { wrapper, invalidate } = await mountCoachRoster('/coach/sessions/9001/attendees', { checkIn })
    await wrapper.get('.roster-actions button').trigger('click')
    await wrapper.get('.dialog__actions').findAll('button')[1]!.trigger('click')
    await flushPromises()
    await flushPromises()
    expect(wrapper.get('.notice--err').text()).toContain('课次或预约已经关闭')
    const invalidated = invalidate.mock.calls.map(call => call[0]?.queryKey)
    expect(invalidated).toContainEqual(['sessionBookings', '3', '9001'])
    expect(invalidated).toContainEqual(['courseSession', '3', '9001'])
    expect(checkIn).toHaveBeenCalledTimes(1)
  })

  it('403 只显示后端原句，不刷新名单', async () => {
    const checkIn = vi.fn().mockRejectedValue(failure(403, '当前账号不能办理签到。', 'PermissionDenied'))
    const { wrapper, invalidate } = await mountCoachRoster('/coach/sessions/9001/attendees', { checkIn })
    await wrapper.get('.roster-actions button').trigger('click')
    await wrapper.get('.dialog__actions').findAll('button')[1]!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--err').text()).toContain('当前账号不能办理签到。')
    expect(invalidate).not.toHaveBeenCalled()
  })

  it('提交结果未知：面板出现、写请求只发一次、「再查一次」只发名单 GET、核实成功文案只描述服务端记录', async () => {
    const checkIn = vi.fn()
      .mockRejectedValueOnce(failure(503, '请求结果尚未确认，请查询原请求', 'OutcomeUnknownError', 'verify', '8001'))
    const listSessionBookings = vi.fn()
      .mockResolvedValueOnce(bookingPage([booking('reserved')]))
      // 核实重取：服务端已记录签到。
      .mockResolvedValueOnce(bookingPage([booking('checked_in', { checkedInAt: '2026-12-08T10:00:00Z' })]))
      // 再查一次。
      .mockResolvedValueOnce(bookingPage([booking('checked_in', { checkedInAt: '2026-12-08T10:00:00Z' })]))
    const { wrapper } = await mountCoachRoster('/coach/sessions/9001/attendees', { checkIn, listSessionBookings })
    expect(listSessionBookings).toHaveBeenCalledTimes(1)

    await wrapper.get('.roster-actions button').trigger('click')
    await wrapper.get('.dialog__actions').findAll('button')[1]!.trigger('click')
    await flushPromises()
    await flushPromises()
    // 写请求只发一次；核实靠名单重取（第二次 GET）。
    expect(checkIn).toHaveBeenCalledTimes(1)
    expect(listSessionBookings).toHaveBeenCalledTimes(2)
    const panel = wrapper.get('.notice--warn')
    expect(panel.text()).toContain('已核对服务端记录')
    expect(panel.text()).not.toContain('操作结果待核实')
    expect(panel.text()).toContain('服务端记录：这条预约已签到，签到时间')
    expect(panel.text()).toContain('结果以服务端记录为准。')
    // 措辞不声称由本次提交建立。
    expect(panel.text()).not.toContain('已生效')
    // 面板里唯一的动作是「再查一次」，没有对写操作的重发按钮。
    const panelButtons = panel.findAll('button')
    expect(panelButtons).toHaveLength(1)
    expect(panelButtons[0]!.text()).toBe('再查一次')

    await panelButtons[0]!.trigger('click')
    await flushPromises()
    expect(listSessionBookings).toHaveBeenCalledTimes(3)
    expect(checkIn).toHaveBeenCalledTimes(1)
    // 面板内的行状态同步为服务端记录：动作按钮按新状态渲染。
    expect(wrapper.text()).toContain('已签到')
  })

  it('核实未达成：文案说明仍在原状态，重发按钮不存在', async () => {
    const checkIn = vi.fn()
      .mockRejectedValueOnce(failure(503, '请求结果尚未确认，请查询原请求', 'OutcomeUnknownError', 'verify', '8001'))
    const listSessionBookings = vi.fn()
      .mockResolvedValueOnce(bookingPage([booking('reserved')]))
      .mockResolvedValueOnce(bookingPage([booking('reserved')]))
    const { wrapper } = await mountCoachRoster('/coach/sessions/9001/attendees', { checkIn, listSessionBookings })
    await wrapper.get('.roster-actions button').trigger('click')
    await wrapper.get('.dialog__actions').findAll('button')[1]!.trigger('click')
    await flushPromises()
    await flushPromises()
    const panel = wrapper.get('.notice--warn')
    expect(panel.text()).toContain('名单上这条预约仍是已预约，上次的签到可能没有生效，或还在处理中。点「再查一次」只会重新读取名单，不会重复提交上次的操作。')
    expect(panel.findAll('button').map(button => button.text())).toEqual(['再查一次'])
    expect(checkIn).toHaveBeenCalledTimes(1)
  })

  it('名单重取失败时面板停留查询失败提示，可再查一次', async () => {
    const checkIn = vi.fn()
      .mockRejectedValueOnce(failure(503, '请求结果尚未确认，请查询原请求', 'OutcomeUnknownError', 'verify', '8001'))
    const listSessionBookings = vi.fn()
      .mockResolvedValueOnce(bookingPage([booking('reserved')]))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务。'))
      .mockResolvedValueOnce(bookingPage([booking('checked_in', { checkedInAt: '2026-12-08T10:00:00Z' })]))
    const { wrapper } = await mountCoachRoster('/coach/sessions/9001/attendees', { checkIn, listSessionBookings })
    await wrapper.get('.roster-actions button').trigger('click')
    await wrapper.get('.dialog__actions').findAll('button')[1]!.trigger('click')
    await flushPromises()
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('暂时读不到名单。点「再查一次」只会重新读取名单，不会重复提交上次的操作。')
    // 名单区同时显示刷新失败（保留旧表格），重试入口在名单错误卡上。
    expect(wrapper.text()).toContain('学员名单刷新失败')

    await wrapper.get('.notice--warn').get('button').trigger('click')
    await flushPromises()
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('服务端记录：这条预约已签到')
  })

  it('名单里找不到该预约：面板收起，提示条说明可能已被取消', async () => {
    const checkIn = vi.fn()
      .mockRejectedValueOnce(failure(503, '请求结果尚未确认，请查询原请求', 'OutcomeUnknownError', 'verify', '8001'))
    const listSessionBookings = vi.fn()
      .mockResolvedValueOnce(bookingPage([booking('reserved')]))
      .mockResolvedValueOnce(bookingPage([]))
    const { wrapper } = await mountCoachRoster('/coach/sessions/9001/attendees', { checkIn, listSessionBookings })
    await wrapper.get('.roster-actions button').trigger('click')
    await wrapper.get('.dialog__actions').findAll('button')[1]!.trigger('click')
    await flushPromises()
    await flushPromises()
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
    expect(wrapper.get('.notice--info').text()).toContain('这条预约不在当前名单里（可能已被取消），名单已刷新。')
  })

  it('同一时刻只有一个在途动作：提交期间该行按钮禁用', async () => {
    let resolve!: (value: BookingView) => void
    const checkIn = vi.fn().mockReturnValue(new Promise<BookingView>(done => { resolve = done }))
    const { wrapper } = await mountCoachRoster('/coach/sessions/9001/attendees', { checkIn })
    await wrapper.get('.roster-actions button').trigger('click')
    await wrapper.get('.dialog__actions').findAll('button')[1]!.trigger('click')
    expect(checkIn).toHaveBeenCalledTimes(1)
    expect(wrapper.get('.roster-actions button').attributes('disabled')).toBeDefined()
    resolve(booking('checked_in'))
    await flushPromises()
    expect(wrapper.get('.notice--ok').text()).toContain('已为 测试会员 签到')
  })

  it('翻页与换页大小重新发名单请求', async () => {
    const listSessionBookings = vi.fn().mockResolvedValue(bookingPage([booking('reserved')], 40))
    const { wrapper } = await mountCoachRoster('/coach/sessions/9001/attendees', { listSessionBookings })
    await wrapper.get('.pages button:last-child').trigger('click')
    await flushPromises()
    expect(listSessionBookings).toHaveBeenLastCalledWith('9001', { page: 2, pageSize: 20 }, expect.any(AbortSignal))
    await wrapper.get('.pager-size select').setValue('50')
    await flushPromises()
    expect(listSessionBookings).toHaveBeenLastCalledWith('9001', { page: 1, pageSize: 50 }, expect.any(AbortSignal))
  })
})

describe('学员名单页（管理员，模拟响应）', () => {
  it('返回链接指向到课管理，名单动作照常可用（代签到同一路由）', async () => {
    const checkIn = vi.fn().mockResolvedValue(booking('checked_in'))
    const { wrapper } = await mountRoster(AdminRosterPage, '/admin/attendance/sessions/9001', ADMIN, { checkIn })
    expect(wrapper.get('.back').text()).toBe('返回到课管理')
    expect(wrapper.get('.back').attributes('href')).toBe('/admin/attendance')
    await wrapper.get('.roster-actions button').trigger('click')
    await wrapper.get('.dialog__actions').findAll('button')[1]!.trigger('click')
    await flushPromises()
    expect(checkIn).toHaveBeenCalledWith('8001')
    expect(wrapper.get('.notice--ok').text()).toContain('已为 测试会员 签到')
  })
})
