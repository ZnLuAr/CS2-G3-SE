import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount, type DOMWrapper, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import SessionDetailPage from '../../src/features/courses/sessions/pages/SessionDetailPage.vue'
import { appContextKey } from '../../src/app/context'
import { courseSessionApiKey, type CourseSessionApi, type CourseSessionView } from '../../src/features/courses/sessions/api'
import { schedulingApiKey, type SchedulingApi } from '../../src/features/courses/scheduling/api'
import { reservationApiKey, type ReservationsApi } from '../../src/features/reservations/api'
import { waitlistApiKey, type WaitlistApi } from '../../src/features/reservations/waitlist/api'
import { COMPLETE_LEAVE } from '../../src/features/courses/scheduling/sessionActions'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor } from '../../src/shared/api/types'

/**
 * 课次详情页的动作区（本课教练可见：学员名单、结束课次）与按角色返回的单元测试，全部用模拟响应。
 * 挂载方式沿用排课管理页测试：内存路由经 RouterView 渲染页面，接口用 vi.fn 模拟。
 * 课次放在 2020 年（已经下课），结束课次的入口才可用；单元测试固定在 UTC+8 运行（vitest.config.ts 的 test.env.TZ）。
 */

// jsdom 没有实现 <dialog> 的 showModal / close：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件，和浏览器一致。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
})
enableAutoUnmount(afterEach)

const STAMP = '2026-11-21T06:30:00Z'
const MEMBER: Actor = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const COACH: Actor = { accountId: '6', role: 'coach', memberId: null, coachId: '13' }
const COACH_OTHER: Actor = { accountId: '8', role: 'coach', memberId: null, coachId: '5' }
const PENDING_FAILED = '暂时无法查询，请稍后再试。'
const UNSETTLED = '仍有已预约或已签到的学员，结算后才能结束课次'

function session(overrides: Partial<CourseSessionView> = {}): CourseSessionView {
  return {
    id: '9001',
    course: { id: '21', name: '体态评估体验课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: STAMP, updatedAt: STAMP },
    coach: { id: '13', name: '李教练', isActive: true, createdAt: STAMP, updatedAt: STAMP },
    room: { id: '4', name: '私教室 B', location: null, isActive: true, createdAt: STAMP, updatedAt: STAMP },
    courseName: '体态评估体验课',
    kind: 'private',
    durationMinutes: 60,
    startsAt: '2020-01-05T02:00:00Z',
    endsAt: '2020-01-05T03:00:00Z',
    capacity: 1,
    occupiedCount: 1,
    availableCount: 0,
    status: 'scheduled',
    createdAt: STAMP,
    updatedAt: STAMP,
    ...overrides,
  }
}

const completed = () => session({ status: 'completed' })

function failure(status: number | null, message: string, errorType = 'NetworkError') {
  return new ApiError({ message, action: 'continue', errorType, requestId: null, recordId: null }, status)
}

type Mock = ReturnType<typeof vi.fn>

interface Harness {
  root: VueWrapper
  /** 当前路由上的页面。 */
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  /** 页面自己读详情用的接口（课程与课次接口）。 */
  getSession: Mock
  /** 结束课次对话框核实结果时读详情用的接口（排课接口）。 */
  recheckGet: Mock
  completeSession: Mock
}

interface MountOptions {
  actor?: Actor
  /** 页面读详情的返回；可以按次给出不同的结果。 */
  getSession?: Mock
  recheckGet?: Mock
  completeSession?: Mock
}

async function mountDetail(options: MountOptions = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/sessions', component: { template: '<div>课程安排</div>' } },
      { path: '/coach/sessions', component: { template: '<div>我的课表</div>' } },
      { path: '/sessions/:sessionId', component: SessionDetailPage },
      { path: '/coach/sessions/:sessionId/attendees', component: { template: '<div>学员名单</div>' } },
      // 全局处理器在登录失效 / 服务不可用时跳去的两页，带路由名，用来核对离开守卫对它们放行。
      { path: '/login', name: 'login', component: { template: '<div>登录页</div>' } },
      { path: '/service-unavailable', name: 'unavailable', component: { template: '<div>服务暂时不可用</div>' } },
    ],
  })
  router.push('/sessions/9001')
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const getSession = options.getSession ?? vi.fn().mockResolvedValue(session())
  const recheckGet = options.recheckGet ?? vi.fn().mockResolvedValue(completed())
  const completeSession = options.completeSession ?? vi.fn().mockResolvedValue(completed())
  const root = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [courseSessionApiKey as symbol]: { listSessions: vi.fn(), getSession } as unknown as CourseSessionApi,
        [schedulingApiKey as symbol]: { completeSession, getSession: recheckGet } as unknown as SchedulingApi,
        // 页面在装配时就取预约与候补接口（会员的预约动作区）；动作区用例不触发它们，给空桩即可。
        [reservationApiKey as symbol]: { book: vi.fn() } as unknown as ReservationsApi,
        [waitlistApiKey as symbol]: { joinWaitlist: vi.fn(), getWaitlistByRequest: vi.fn() } as unknown as WaitlistApi,
        [appContextKey as symbol]: { auth: reactive({ actor: options.actor ?? MEMBER }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { root, page: root.findComponent(SessionDetailPage), router, queryClient, getSession, recheckGet, completeSession }
}

/**
 * 页面、页面里的一块（如动作区）或单个元素：助手函数只用查子元素、读文字、触发事件这几样，
 * 类型上取 DOM 包装器的这部分成员，页面（组件包装器）与页面里的元素都能传。
 */
type Wrapper = Pick<DOMWrapper<Element>, 'get' | 'find' | 'findAll' | 'text' | 'trigger'>

/** 动作区（课次操作）：存在时用这个取；判断存不存在用 actionAreaExists。 */
const actionArea = (page: Wrapper) => page.get('section[aria-label="课次操作"]')
const actionAreaExists = (page: Wrapper) => page.find('section[aria-label="课次操作"]').exists()
const buttonNamed = (scope: Wrapper, text: string) => scope.findAll('button').find(button => button.text() === text)!

/** 打开结束课次的确认对话框并点「确认结束」，等对话框自己关闭。 */
async function confirmComplete(page: Wrapper): Promise<void> {
  await buttonNamed(page, '结束课次').trigger('click')
  await flushPromises()
  await buttonNamed(page.get('dialog'), '确认结束').trigger('click')
  await flushPromises()
}

/** 派发一次可取消的 beforeunload 事件并返回它：断言看 defaultPrevented。 */
function fireBeforeUnload(): Event {
  const event = new Event('beforeunload', { cancelable: true })
  window.dispatchEvent(event)
  return event
}

describe('课次详情页：教练本课的动作区（模拟响应）', () => {
  it('本课教练看到动作区：学员名单链接到自己的名单页，返回链接回到自己的课次列表', async () => {
    const actor = COACH
    const roster = '/coach/sessions/9001/attendees'
    const back = '/coach/sessions'
    const h = await mountDetail({ actor })
    // get 取不到会直接报错：动作区存在。
    const area = actionArea(h.page)
    expect(area.get('a.btn').text()).toBe('学员名单')
    expect(area.get('a.btn').attributes('href')).toBe(roster)
    expect(area.findAll('.btn-secondary').map(item => item.text())).toEqual(['学员名单', '结束课次'])
    expect(h.page.get('a.back').text()).toBe('返回课程安排')
    expect(h.page.get('a.back').attributes('href')).toBe(back)
    // 页面没有主按钮，动作区都是次按钮。
    expect(h.page.find('.btn-primary').exists()).toBe(false)
    expect(h.completeSession).not.toHaveBeenCalled()
  })

  it.each([
    ['别的课的教练', COACH_OTHER, '/coach/sessions'],
    ['会员', MEMBER, '/sessions'],
  ])('%s看不到动作区，返回链接仍按角色', async (_name, actor, back) => {
    const h = await mountDetail({ actor })
    expect(actionAreaExists(h.page)).toBe(false)
    expect(h.page.find('a.btn').exists()).toBe(false)
    expect(h.page.find('button.btn').exists()).toBe(false)
    expect(h.page.get('a.back').attributes('href')).toBe(back)
  })

  it('找不到课次时：状态卡里的返回链接也按角色', async () => {
    const h = await mountDetail({ actor: COACH, getSession: vi.fn().mockRejectedValue(failure(404, '课次不存在', 'NotFoundError')) })
    const link = h.page.get('[role="alert"] a.btn')
    expect(link.text()).toBe('返回课程安排')
    expect(link.attributes('href')).toBe('/coach/sessions')
    expect(actionAreaExists(h.page)).toBe(false)
  })

  it('结束课次的入口：已排课且已下课才可用；没下课时禁用并说明原因；已完成或已取消的课次没有入口', async () => {
    const future = await mountDetail({
      actor: COACH,
      getSession: vi.fn().mockResolvedValue(session({ startsAt: '2099-01-05T02:00:00Z', endsAt: '2099-01-05T03:00:00Z' })),
    })
    const disabled = buttonNamed(future.page, '结束课次')
    expect(disabled.attributes('disabled')).toBeDefined()
    expect(disabled.attributes('aria-describedby')).toBe('session-end-hint')
    expect(future.page.get('#session-end-hint').text()).toBe('下课后才能结束课次。')

    const past = await mountDetail({ actor: COACH })
    expect(buttonNamed(past.page, '结束课次').attributes('disabled')).toBeUndefined()
    expect(buttonNamed(past.page, '结束课次').attributes('aria-describedby')).toBeUndefined()
    expect(past.page.find('#session-end-hint').exists()).toBe(false)

    for (const status of ['completed', 'cancelled'] as const) {
      const other = await mountDetail({ actor: COACH, getSession: vi.fn().mockResolvedValue(session({ status })) })
      expect(other.page.findAll('button').map(button => button.text()), status).toEqual([])
      expect(actionArea(other.page).get('a.btn').text()).toBe('学员名单')
    }
  })

  it('页脚说明排在最后，动作区在页脚说明之前', async () => {
    const { page } = await mountDetail({ actor: COACH })
    const footnotes = page.findAll('.footnote')
    expect(footnotes).toHaveLength(1)
    expect(footnotes[0]!.text()).toBe('时间按浏览器时区显示。')
    // 动作区在页脚说明之前。
    expect(footnotes[0]!.element.compareDocumentPosition(actionArea(page).element) & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy()
    expect(page.text().trim().endsWith('时间按浏览器时区显示。')).toBe(true)
  })

  it('结束课次：确认对话框写明课次与结束后不能再预约或签到；确认后只发一次请求，详情换成已结束、入口撤掉，列表与详情缓存失效', async () => {
    // 页面自己的详情在缓存失效后重新读取，读到服务端现状（已结束）。
    const h = await mountDetail({ actor: COACH, getSession: vi.fn().mockResolvedValueOnce(session()).mockResolvedValue(completed()) })
    const page = h.page
    const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
    const write = vi.spyOn(h.queryClient, 'setQueryData')
    await buttonNamed(page, '结束课次').trigger('click')
    await flushPromises()
    expect(h.completeSession).not.toHaveBeenCalled()
    expect(page.get('dialog .dialog__title').text()).toBe('结束课次')
    expect(page.get('dialog .dialog__message').text()).toBe('课次编号 9001，体态评估体验课，2020-01-05 10:00–11:00。结束后不能再预约或签到。')
    expect(page.get('dialog .btn-primary').text()).toBe('不结束')
    await buttonNamed(page.get('dialog'), '确认结束').trigger('click')
    await flushPromises()

    expect(h.completeSession).toHaveBeenCalledTimes(1)
    expect(h.completeSession.mock.calls[0]![0]).toBe('9001')
    expect(page.find('dialog').exists()).toBe(false)
    expect(actionArea(page).get('.notice--ok').text()).toBe('已结束课次')
    // 详情缓存换成服务端返回的课次：状态已是已完成，结束入口撤掉，学员名单入口还在。
    expect(write).toHaveBeenCalledWith(['courseSession', '6', '9001'], completed())
    expect(page.get('.session-identity__meta .badge').text()).toBe('已完成')
    expect(page.findAll('button').map(button => button.text())).toEqual([])
    expect(actionArea(page).get('a.btn').attributes('href')).toBe('/coach/sessions/9001/attendees')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '6', '9001'] })
    // 重新读取完成后详情仍是已完成。
    expect(h.getSession).toHaveBeenCalledTimes(2)
    expect(page.get('.session-identity__meta .badge').text()).toBe('已完成')
  })

  it('教练结束本课被拒绝（仍有学员没结算）：显示后端说明并附「去学员名单」', async () => {
    const h = await mountDetail({ actor: COACH, completeSession: vi.fn().mockRejectedValue(failure(409, UNSETTLED, 'InvalidState')) })
    await confirmComplete(h.page)
    expect(h.completeSession).toHaveBeenCalledTimes(1)
    const notice = actionArea(h.page).get('.notice--err')
    expect(notice.get('.notice__title').text()).toBe('没有结束课次')
    expect(notice.text()).toContain(UNSETTLED)
    expect(notice.get('a.btn').text()).toBe('去学员名单')
    expect(notice.get('a.btn').attributes('href')).toBe('/coach/sessions/9001/attendees')
    // 课次还是已排课：入口留着，可以结算后再结束。
    expect(buttonNamed(h.page, '结束课次').attributes('disabled')).toBeUndefined()
    expect(h.page.get('.session-identity__meta .badge').text()).toBe('已排课')
  })

  it('结果未知：出现待核实面板并自动按课次编号查一次；「再查一次」只发 GET，查到已结束后显示服务端记录、详情跟着更新', async () => {
    const h = await mountDetail({
      actor: COACH,
      completeSession: vi.fn().mockRejectedValue(failure(null, '网络连接中断')),
      // 第一次自动核实失败，点「再查一次」才查到。
      recheckGet: vi.fn().mockRejectedValueOnce(failure(500, '服务暂时不可用。')).mockResolvedValue(completed()),
      // 页面自己的详情在缓存失效后重新读取，读到服务端现状。
      getSession: vi.fn().mockResolvedValueOnce(session()).mockResolvedValue(completed()),
    })
    const page = h.page
    await confirmComplete(page)
    expect(h.completeSession).toHaveBeenCalledTimes(1)
    expect(h.recheckGet).toHaveBeenCalledTimes(1)
    expect(h.recheckGet.mock.calls[0]![0]).toBe('9001')
    const panel = actionArea(page).get('.notice--warn')
    expect(panel.get('.notice__title').text()).toBe('结束课次结果待核实')
    expect(panel.text()).toContain(PENDING_FAILED)
    // 结果没确认前不重发：结束入口暂停。
    expect(buttonNamed(page, '结束课次').attributes('disabled')).toBeDefined()

    await buttonNamed(panel, '再查一次').trigger('click')
    await flushPromises()
    expect(h.recheckGet).toHaveBeenCalledTimes(2)
    expect(h.completeSession).toHaveBeenCalledTimes(1)
    expect(actionArea(page).get('.notice--ok').text()).toBe('服务端记录：课次已结束。')
    expect(page.get('.session-identity__meta .badge').text()).toBe('已完成')
    expect(page.findAll('button').map(button => button.text())).toEqual([])
  })

  it('核实到课次还没结束：说明服务端现状，不重发，入口恢复可用', async () => {
    const h = await mountDetail({
      actor: COACH,
      completeSession: vi.fn().mockRejectedValue(failure(null, '网络连接中断')),
      recheckGet: vi.fn().mockResolvedValue(session()),
    })
    await confirmComplete(h.page)
    expect(h.completeSession).toHaveBeenCalledTimes(1)
    expect(actionArea(h.page).get('.notice--warn .notice__title').text()).toBe('服务端记录：课次尚未结束。')
    expect(buttonNamed(h.page, '结束课次').attributes('disabled')).toBeUndefined()
  })

  it('待核实面板的「去列表查看」：回到当前角色的课次列表，列表与详情缓存失效', async () => {
    const h = await mountDetail({
      actor: COACH,
      completeSession: vi.fn().mockRejectedValue(failure(null, '网络连接中断')),
      recheckGet: vi.fn().mockRejectedValue(failure(500, '服务暂时不可用。')),
    })
    const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
    await confirmComplete(h.page)
    await buttonNamed(actionArea(h.page).get('.notice--warn'), '去列表查看').trigger('click')
    await flushPromises()
    expect(h.router.currentRoute.value.path).toBe('/coach/sessions')
    expect(h.root.text()).toBe('我的课表')
    // 核实失败不下结论、不失效缓存：列表与详情的失效来自「去列表查看」这次点击，回到列表后会重新取数。
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '6', '9001'] })
  })
})

describe('课次详情页：离开确认与整页刷新', () => {
  /** 建一个「结束课次结果待核实」的页面：确认结束的请求以网络错误收场，自动核实也失败，面板保持待核实。 */
  async function mountPending(): Promise<Harness> {
    const h = await mountDetail({
      actor: COACH,
      completeSession: vi.fn().mockRejectedValue(failure(null, '网络连接中断')),
      recheckGet: vi.fn().mockRejectedValue(failure(500, '服务暂时不可用。')),
    })
    await confirmComplete(h.page)
    // 待核实面板在：结束入口暂停，说明守卫依赖的「待核实」状态成立。
    expect(buttonNamed(h.page, '结束课次').attributes('disabled')).toBeDefined()
    return h
  }

  it('结束课次待核实时点页头返回链接：先弹确认，确认后离开', async () => {
    const h = await mountPending()
    await h.page.get('a.back').trigger('click')
    await flushPromises()
    expect(h.page.get('dialog').text()).toContain('离开课次详情？')
    expect(h.page.get('dialog').text()).toContain(COMPLETE_LEAVE)
    await buttonNamed(h.page.get('dialog'), '离开').trigger('click')
    await flushPromises()
    await flushPromises()
    expect(h.router.currentRoute.value.path).toBe('/coach/sessions')
    expect(h.page.exists()).toBe(false)
  })

  it('结束课次待核实时切到另一条课次（同一路由、参数不同）：先弹确认，留在当前课次', async () => {
    const h = await mountPending()
    const staying = h.router.push('/sessions/9002')
    await flushPromises()
    expect(h.page.get('dialog').text()).toContain('离开课次详情？')
    await buttonNamed(h.page.get('dialog'), '留在这页').trigger('click')
    await staying
    await flushPromises()
    expect(h.router.currentRoute.value.params.sessionId).toBe('9001')
    expect(h.page.find('dialog').exists()).toBe(false)
  })

  it('待核实面板的「去列表查看」不弹离开确认：直接回到课次列表', async () => {
    const h = await mountPending()
    await buttonNamed(actionArea(h.page).get('.notice--warn'), '去列表查看').trigger('click')
    await flushPromises()
    expect(h.router.currentRoute.value.path).toBe('/coach/sessions')
    expect(h.page.find('dialog').exists()).toBe(false)
    expect(h.page.exists()).toBe(false)
  })

  it('整页刷新：结束课次待核实时拦截；卸载后与没有待核实时不拦截', async () => {
    const h = await mountPending()
    expect(fireBeforeUnload().defaultPrevented).toBe(true)
    h.root.unmount()
    expect(fireBeforeUnload().defaultPrevented).toBe(false)

    await mountDetail({ actor: COACH })
    expect(fireBeforeUnload().defaultPrevented).toBe(false)
  })

  it('没有待核实时站内离开不弹确认', async () => {
    const h = await mountDetail({ actor: COACH })
    await h.router.push('/coach/sessions')
    await flushPromises()
    expect(h.router.currentRoute.value.path).toBe('/coach/sessions')
    expect(h.root.find('dialog').exists()).toBe(false)
  })

  it('全局跳转不弹离开确认：结束课次待核实时 push 到 login / unavailable 直接放行', async () => {
    for (const name of ['login', 'unavailable']) {
      const h = await mountPending()
      await h.router.push({ name })
      await flushPromises()
      expect(h.router.currentRoute.value.name, name).toBe(name)
      expect(h.page.find('dialog').exists(), name).toBe(false)
      expect(h.page.exists(), name).toBe(false)
    }
  })
})
