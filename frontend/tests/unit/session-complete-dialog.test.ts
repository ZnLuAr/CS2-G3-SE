import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount, type DOMWrapper, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createPinia } from 'pinia'
import SessionCompleteDialog from '../../src/features/courses/scheduling/components/SessionCompleteDialog.vue'
import { appContextKey } from '../../src/app/context'
import { pendingSpecs } from '../../src/app/pendingOperations'
import { createPendingCommandsStore } from '../../src/shared/pendingCommands'
import { schedulingApiKey, type SchedulingApi } from '../../src/features/courses/scheduling/api'
import type { CourseSessionView } from '../../src/features/courses/sessions/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor } from '../../src/shared/api/types'

/**
 * 结束课次确认对话框的单元测试，全部用模拟响应。
 * 对话框直接挂载：页面用 v-model:open 接它发出的 update:open，这里照页面的做法把 open 改回 false。
 * 结束课次没有请求编号：结果未知时按课次编号重读详情，这里断言整个流程只发一次写请求、「再查一次」只发 GET。
 * 单元测试固定在 UTC+8 运行（vitest.config.ts 的 test.env.TZ）。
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
beforeEach(() => sessionStorage.clear())

const STAMP = '2026-11-21T06:30:00Z'
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const COACH: Actor = { accountId: '6', role: 'coach', memberId: null, coachId: '13' }
// 课次放在 2020 年：正文里的时间按浏览器时区（UTC+8）显示。
const TARGET = '课次编号 9001，体态评估体验课，2020-01-05 10:00–11:00。'
const PENDING_LEAD = '上次提交没有收到明确结果。这里只查询服务端记录，不会重新提交。'
const PENDING_MISSING = '核实不到该请求的结果，请稍后再查或刷新列表。'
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

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>(done => { resolve = done })
  return { promise, resolve }
}

type Mock = ReturnType<typeof vi.fn>

interface MountOptions {
  open?: boolean
  actor?: Actor
  completeSession?: Mock
  getSession?: Mock
  /** 事件的监听：卸载后 emitted 的记录会被测试工具清掉，卸载后的断言用监听函数。 */
  onConfirmed?: (session: CourseSessionView) => void
}

async function mountDialog(options: MountOptions = {}) {
  // 提示里的入口是 RouterLink：给它两个名单页的占位路由，链接的地址才有对照。
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/coach/sessions/:sessionId/attendees', component: { template: '<div>学员名单</div>' } },
      { path: '/admin/attendance/sessions/:sessionId', component: { template: '<div>名单页</div>' } },
    ],
  })
  router.push('/admin/attendance/sessions/9001')
  await router.isReady()
  const actor = options.actor ?? ADMIN
  const pendingCommands = createPendingCommandsStore({ storage: sessionStorage, specs: pendingSpecs })(createPinia())
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const completeSession = options.completeSession ?? vi.fn().mockResolvedValue(completed())
  const getSession = options.getSession ?? vi.fn().mockResolvedValue(completed())
  const wrapper = mount(SessionCompleteDialog, {
    props: { open: options.open ?? true, session: session(), onConfirmed: options.onConfirmed },
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [schedulingApiKey as symbol]: { completeSession, getSession } as unknown as SchedulingApi,
        [appContextKey as symbol]: {
          auth: reactive({ actor }), fatalMessage: ref<string | null>(null), pendingCommands, pendingSpecs,
        },
      },
    },
  })
  await flushPromises()
  return { wrapper, queryClient, completeSession, getSession }
}

/** 对话框按钮点过之后等它自己关闭，再照页面 v-model 的做法把 open 改成 false（对话框随之撤掉）。 */
async function settleOpen(wrapper: VueWrapper): Promise<void> {
  await flushPromises()
  await wrapper.setProps({ open: false })
}

const confirmButton = (wrapper: VueWrapper) => wrapper.get('dialog .btn-secondary')
/** 在一块内容（对话框、面板或整个对话框组件）里按文字找按钮。 */
const buttonNamed = (scope: Pick<DOMWrapper<Element>, 'findAll'>, text: string) => scope.findAll('button').find(button => button.text() === text)!

function storedKeys(): string[] {
  return Array.from({ length: sessionStorage.length }, (_, index) => sessionStorage.key(index) ?? '')
}

describe('结束课次确认对话框（模拟响应）', () => {
  it('正文写明课次与结束后不能再预约或签到；点「不结束」只关闭对话框，不发请求', async () => {
    const { wrapper, completeSession } = await mountDialog()
    expect(wrapper.get('dialog').attributes('open')).toBeDefined()
    expect(wrapper.get('dialog .dialog__title').text()).toBe('结束课次')
    expect(wrapper.get('dialog .dialog__message').text()).toBe(`${TARGET}结束后不能再预约或签到。`)
    // 取消是主按钮；结束课次不按危险操作处理，确认是普通次按钮。
    expect(wrapper.get('dialog .btn-primary').text()).toBe('不结束')
    expect(confirmButton(wrapper).text()).toBe('确认结束')
    expect(wrapper.find('dialog .btn-danger').exists()).toBe(false)

    await wrapper.get('dialog .btn-primary').trigger('click')
    await settleOpen(wrapper)
    expect(wrapper.emitted('update:open')).toEqual([[false]])
    expect(wrapper.find('dialog').exists()).toBe(false)
    expect(wrapper.find('.notice').exists()).toBe(false)
    expect(completeSession).not.toHaveBeenCalled()
    expect(storedKeys()).toEqual([])
  })

  it('确认：只发一次请求，不写待核实记录；成功后显示「已结束课次」并发出 confirmed，详情换成返回的课次，列表与详情缓存失效', async () => {
    const pending = deferred<CourseSessionView>()
    const completeSession = vi.fn((_sessionId: string) => {
      // 结束课次没有请求编号：请求发出前后 sessionStorage 里都没有记录。
      expect(storedKeys()).toEqual([])
      return pending.promise
    })
    const { wrapper, queryClient } = await mountDialog({ completeSession })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    const write = vi.spyOn(queryClient, 'setQueryData')
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    expect(completeSession).toHaveBeenCalledTimes(1)
    expect(completeSession.mock.calls[0]![0]).toBe('9001')
    // 对话框已撤掉；提交中的提示接在原来的位置，还没有结果说明。
    expect(wrapper.find('dialog').exists()).toBe(false)
    expect(wrapper.get('.scheduling-hint').text()).toBe('正在结束课次…')
    expect(wrapper.find('.notice').exists()).toBe(false)

    pending.resolve(completed())
    await flushPromises()
    expect(storedKeys()).toEqual([])
    expect(wrapper.get('.notice--ok').text()).toBe('已结束课次')
    expect(wrapper.find('.scheduling-hint').exists()).toBe(false)
    expect(wrapper.emitted('confirmed')).toEqual([[completed()]])
    // 详情缓存直接换成服务端返回的课次；列表与详情再重新读取。取消才会改动课次名单，这里不碰。
    expect(write).toHaveBeenCalledWith(['courseSession', '4', '9001'], completed())
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '4', '9001'] })
    expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ['sessionBookings'] })
    expect(invalidate).toHaveBeenCalledTimes(2)
  })

  it('已完成后再调用：返回的课次已是已结束，按成功处理', async () => {
    const { wrapper } = await mountDialog({ completeSession: vi.fn().mockResolvedValue(completed()) })
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    expect(wrapper.get('.notice--ok').text()).toBe('已结束课次')
    expect(wrapper.emitted('confirmed')).toHaveLength(1)
  })

  it.each([
    ['课次已取消，不能结束', null],
    ['课次尚未下课，不能结束', null],
    [UNSETTLED, { label: '去名单页结算', href: '/admin/attendance/sessions/9001' }],
  ])('被拒绝（409 %s）：显示后端说明，列表与详情重新读取，不重发', async (message, link) => {
    const { wrapper, completeSession, queryClient } = await mountDialog({ completeSession: vi.fn().mockRejectedValue(failure(409, message, 'InvalidState')) })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    expect(completeSession).toHaveBeenCalledTimes(1)
    const notice = wrapper.get('.notice--err')
    expect(notice.get('.notice__title').text()).toBe('没有结束课次')
    expect(notice.attributes('role')).toBe('alert')
    expect(notice.text()).toContain(message)
    expect(wrapper.emitted('confirmed')).toBeUndefined()
    // 仍有学员没结算时才附名单页的入口。
    if (link) {
      expect(notice.get('a.btn').text()).toBe(link.label)
      expect(notice.get('a.btn').attributes('href')).toBe(link.href)
    } else {
      expect(notice.find('a').exists()).toBe(false)
    }
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '4', '9001'] })
  })

  it('课次不存在（404）：显示后端说明，不带入口', async () => {
    const { wrapper, completeSession, queryClient } = await mountDialog({ completeSession: vi.fn().mockRejectedValue(failure(404, '课次不存在', 'NotFoundError')) })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    expect(completeSession).toHaveBeenCalledTimes(1)
    const notice = wrapper.get('.notice--err')
    expect(notice.text()).toBe('没有结束课次课次不存在')
    expect(notice.find('a').exists()).toBe(false)
    expect(invalidate).toHaveBeenCalledTimes(2)
  })

  it('教练结束本课时仍有学员没结算：入口是「去学员名单」，到本课的学员名单页', async () => {
    const { wrapper } = await mountDialog({ actor: COACH, completeSession: vi.fn().mockRejectedValue(failure(409, UNSETTLED, 'InvalidState')) })
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    const link = wrapper.get('.notice--err a.btn')
    expect(link.text()).toBe('去学员名单')
    expect(link.attributes('href')).toBe('/coach/sessions/9001/attendees')
  })

  it.each([
    ['网络错误', () => failure(null, '网络连接中断')],
    ['5xx 要求核实', () => failure(503, '服务暂时不可用，请稍后核实结果。', 'OutcomeUnknownError', 'verify')],
    ['登录失效（401）', () => failure(401, '登录已失效，请重新登录。', 'HttpError', 'login')],
    ['2xx 但响应体不是课次视图', (): unknown => ({})],
    ['2xx 但课次不是已结束', (): unknown => session()],
  ])('结果未知（%s）：只发一次写请求，出现待核实面板并自动按课次编号查一次', async (_name, outcome) => {
    const completeSession = vi.fn((_sessionId: string) => {
      const value = outcome()
      return value instanceof ApiError ? Promise.reject(value) : Promise.resolve(value as CourseSessionView)
    })
    const pending = deferred<CourseSessionView>()
    const { wrapper, getSession, queryClient } = await mountDialog({ completeSession, getSession: vi.fn().mockReturnValue(pending.promise) })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    expect(completeSession).toHaveBeenCalledTimes(1)
    // 自动核实：只发一次 GET；查询期间「再查一次」不可点。
    expect(getSession).toHaveBeenCalledTimes(1)
    expect(getSession.mock.calls[0]![0]).toBe('9001')
    const panel = wrapper.get('.notice--warn')
    expect(panel.get('.notice__title').text()).toBe('结束课次结果待核实')
    expect(panel.text()).toContain(`${TARGET}提交于 `)
    expect(panel.text()).toContain(PENDING_LEAD)
    expect(panel.text()).toContain('正在查询服务端记录…')
    expect(panel.findAll('button').map(button => button.text())).toEqual(['正在查询…', '去列表查看'])
    expect(buttonNamed(panel, '正在查询…').attributes('disabled')).toBeDefined()
    expect(wrapper.find('.notice--ok').exists()).toBe(false)
    expect(invalidate).not.toHaveBeenCalled()

    // 查到课次已结束：显示服务端记录，缓存失效；写请求仍然只有一次。
    const write = vi.spyOn(queryClient, 'setQueryData')
    pending.resolve(completed())
    await flushPromises()
    expect(completeSession).toHaveBeenCalledTimes(1)
    expect(getSession).toHaveBeenCalledTimes(1)
    expect(wrapper.get('.notice--ok').text()).toBe('服务端记录：课次已结束。')
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
    expect(write).toHaveBeenCalledWith(['courseSession', '4', '9001'], completed())
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '4', '9001'] })
    expect(wrapper.emitted('confirmed')).toEqual([[completed()]])
  })

  it.each([
    ['仍已排课', session(), '服务端记录：课次尚未结束。'],
    ['已取消', session({ status: 'cancelled' }), '服务端记录：课次已取消。'],
    ['已结束', completed(), '服务端记录：课次已结束。'],
  ])('「再查一次」只发 GET：课次%s时显示「%s」', async (_name, current, title) => {
    const completeSession = vi.fn().mockRejectedValue(failure(null, '网络连接中断'))
    // 第一次自动核实失败，点「再查一次」才拿到结论。
    const getSession = vi.fn().mockRejectedValueOnce(failure(500, '服务暂时不可用。')).mockResolvedValue(current)
    const { wrapper } = await mountDialog({ completeSession, getSession })
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    expect(getSession).toHaveBeenCalledTimes(1)
    expect(wrapper.get('.notice--warn').text()).toContain(PENDING_FAILED)
    expect(buttonNamed(wrapper.get('.notice--warn'), '再查一次').attributes('disabled')).toBeUndefined()

    await buttonNamed(wrapper.get('.notice--warn'), '再查一次').trigger('click')
    await flushPromises()
    expect(getSession).toHaveBeenCalledTimes(2)
    expect(completeSession).toHaveBeenCalledTimes(1)
    // 还没结束的两种情况是提醒（说明服务端现状），已结束是成功提示；都不带入口。
    expect(wrapper.find('.notice--warn').exists()).toBe(current.status !== 'completed')
    expect(wrapper.find('.notice--ok').exists()).toBe(current.status === 'completed')
    const notice = wrapper.get('.notice')
    expect(notice.get('.notice__title').text()).toBe(title)
    expect(notice.find('a').exists()).toBe(false)
    expect(wrapper.find('.scheduling-hint').exists()).toBe(false)
    expect(wrapper.emitted('confirmed') ?? []).toHaveLength(current.status === 'completed' ? 1 : 0)
  })

  it('核实查询遇到 404：面板说明核实不到，留着等再查，不重发', async () => {
    const { wrapper, completeSession, getSession } = await mountDialog({
      completeSession: vi.fn().mockRejectedValue(failure(null, '网络连接中断')),
      getSession: vi.fn().mockRejectedValue(failure(404, '课次不存在', 'NotFoundError')),
    })
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    expect(wrapper.get('.notice--warn').text()).toContain(PENDING_MISSING)
    expect(wrapper.get('.notice--warn').findAll('button').map(button => button.text())).toEqual(['再查一次', '去列表查看'])
    expect(completeSession).toHaveBeenCalledTimes(1)
    expect(getSession).toHaveBeenCalledTimes(1)
  })

  it('「去列表查看」：发出 browse，交给页面回到列表；不发任何请求', async () => {
    const { wrapper, completeSession, getSession } = await mountDialog({
      completeSession: vi.fn().mockRejectedValue(failure(null, '网络连接中断')),
      getSession: vi.fn().mockRejectedValue(failure(500, '服务暂时不可用。')),
    })
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    await buttonNamed(wrapper.get('.notice--warn'), '去列表查看').trigger('click')
    expect(wrapper.emitted('browse')).toHaveLength(1)
    expect(completeSession).toHaveBeenCalledTimes(1)
    expect(getSession).toHaveBeenCalledTimes(1)
    // 记录面板留着：结果还没有结论。
    expect(wrapper.find('.notice--warn').exists()).toBe(true)
  })

  it('重新打开时撤掉上一次的结论', async () => {
    const completeSession = vi.fn()
      .mockResolvedValueOnce(completed())
      .mockRejectedValueOnce(failure(409, '课次已取消，不能结束', 'InvalidState'))
    const { wrapper } = await mountDialog({ completeSession })
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    expect(wrapper.get('.notice--ok').text()).toBe('已结束课次')

    await wrapper.setProps({ open: true })
    expect(wrapper.find('.notice').exists()).toBe(false)
    expect(wrapper.get('dialog').attributes('open')).toBeDefined()
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    expect(wrapper.get('.notice--err').text()).toBe('没有结束课次课次已取消，不能结束')
    expect(completeSession).toHaveBeenCalledTimes(2)
  })

  it('请求返回前页面已卸载：缓存照样失效，不再对界面发事件', async () => {
    const pending = deferred<CourseSessionView>()
    const onConfirmed = vi.fn()
    const { wrapper, queryClient } = await mountDialog({ completeSession: vi.fn().mockReturnValue(pending.promise), onConfirmed })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    wrapper.unmount()
    pending.resolve(completed())
    await flushPromises()
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '4', '9001'] })
    expect(onConfirmed).not.toHaveBeenCalled()
  })
})
