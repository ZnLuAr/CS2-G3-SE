import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createPinia } from 'pinia'
import SessionCancelDialog from '../../src/features/courses/scheduling/components/SessionCancelDialog.vue'
import { appContextKey } from '../../src/app/context'
import { pendingSpecs } from '../../src/app/pendingOperations'
import { createPendingCommandsStore, type PendingCommandsStore } from '../../src/shared/pendingCommands'
import { schedulingApiKey, type SchedulingApi } from '../../src/features/courses/scheduling/api'
import type { CourseSessionView } from '../../src/features/courses/sessions/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor } from '../../src/shared/api/types'

/**
 * 取消课次确认对话框的单元测试，全部用模拟响应。
 * 对话框直接挂载：页面用 v-model:open 接它发出的 update:open，这里照页面的做法把 open 改回 false。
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
const TARGET = '课次编号 9001，体态评估体验课，2099-01-05 10:00–11:00。'
const RELEASE = '取消后：预约将被取消并释放课包占用，候补队列将关闭。'
const STORAGE_ERROR = '浏览器存储不可用，无法记录本次取消的请求编号。请允许本站使用站点存储后刷新页面再试。'

function session(overrides: Partial<CourseSessionView> = {}): CourseSessionView {
  return {
    id: '9001',
    course: { id: '21', name: '体态评估体验课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: STAMP, updatedAt: STAMP },
    coach: { id: '13', name: '李教练', isActive: true, createdAt: STAMP, updatedAt: STAMP },
    room: { id: '4', name: '私教室 B', location: null, isActive: true, createdAt: STAMP, updatedAt: STAMP },
    courseName: '体态评估体验课',
    kind: 'private',
    durationMinutes: 60,
    startsAt: '2099-01-05T02:00:00Z',
    endsAt: '2099-01-05T03:00:00Z',
    capacity: 1,
    occupiedCount: 0,
    availableCount: 1,
    status: 'scheduled',
    createdAt: STAMP,
    updatedAt: STAMP,
    ...overrides,
  }
}

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason: unknown) => void
  const promise = new Promise<T>((done, fail) => { resolve = done; reject = fail })
  return { promise, resolve, reject }
}

/** 只实现 Storage 接口，setItem 抛错。 */
function throwingStorage(): Storage {
  const map = new Map<string, string>()
  return {
    get length() { return map.size },
    key: index => [...map.keys()][index] ?? null,
    getItem: key => map.get(key) ?? null,
    setItem: () => { throw new DOMException('QuotaExceededError') },
    removeItem: key => { map.delete(key) },
    clear: () => { map.clear() },
  }
}

type Mock = ReturnType<typeof vi.fn>

interface MountOptions {
  open?: boolean
  session?: CourseSessionView
  cancelSession?: Mock
  countSessionBookings?: Mock
  storage?: Storage
  /** 事件的监听：卸载后 emitted 的记录会被测试工具清掉，卸载后的断言用监听函数。 */
  onConfirmed?: (session: CourseSessionView) => void
  onUnknown?: (requestId: string) => void
}

async function mountDialog(options: MountOptions = {}) {
  const storage = options.storage ?? sessionStorage
  const pendingCommands = createPendingCommandsStore({ storage, specs: pendingSpecs })(createPinia())
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const cancelSession = options.cancelSession ?? vi.fn().mockResolvedValue(session({ status: 'cancelled' }))
  const countSessionBookings = options.countSessionBookings ?? vi.fn().mockResolvedValue(0)
  const wrapper = mount(SessionCancelDialog, {
    props: { open: options.open ?? true, session: options.session ?? session(), onConfirmed: options.onConfirmed, onUnknown: options.onUnknown },
    global: {
      plugins: [[VueQueryPlugin, { queryClient }]],
      provide: {
        [schedulingApiKey as symbol]: { cancelSession, countSessionBookings } as unknown as SchedulingApi,
        [appContextKey as symbol]: {
          auth: reactive({ actor: ADMIN }), fatalMessage: ref<string | null>(null), pendingCommands, pendingSpecs,
        },
      },
    },
  })
  await flushPromises()
  return { wrapper, queryClient, pendingCommands, cancelSession, countSessionBookings }
}

/** 对话框按钮点过之后等它自己关闭，再照页面 v-model 的做法把 open 改成 false（对话框随之撤掉）。 */
async function settleOpen(wrapper: VueWrapper): Promise<void> {
  await flushPromises()
  await wrapper.setProps({ open: false })
}

const confirmButton = (wrapper: VueWrapper) => wrapper.get('dialog .btn-danger')
const messageOf = (wrapper: VueWrapper) => wrapper.get('dialog .dialog__message').text()

function storedKeys(): string[] {
  return Array.from({ length: sessionStorage.length }, (_, index) => sessionStorage.key(index) ?? '')
}

describe('取消课次确认对话框（模拟响应）', () => {
  it('打开时查已约人数并写进正文，连同取消后的影响；点「不取消」只关闭对话框，不发请求、不写记录', async () => {
    const countSessionBookings = vi.fn().mockResolvedValue(3)
    const { wrapper, cancelSession } = await mountDialog({ countSessionBookings })
    expect(countSessionBookings).toHaveBeenCalledTimes(1)
    expect(countSessionBookings.mock.calls[0]![0]).toBe('9001')
    expect(wrapper.get('dialog').attributes('open')).toBeDefined()
    expect(wrapper.get('dialog .dialog__title').text()).toBe('取消课次')
    expect(messageOf(wrapper)).toBe(`${TARGET}该课次当前已约 3 人。${RELEASE}`)
    // 取消是主按钮，确认是实色红的危险按钮。
    expect(wrapper.get('dialog .btn-primary').text()).toBe('不取消')
    expect(confirmButton(wrapper).text()).toBe('确认取消')

    await wrapper.get('dialog .btn-primary').trigger('click')
    await settleOpen(wrapper)
    expect(wrapper.emitted('update:open')).toEqual([[false]])
    expect(wrapper.find('dialog').exists()).toBe(false)
    expect(wrapper.find('.notice').exists()).toBe(false)
    expect(cancelSession).not.toHaveBeenCalled()
    expect(storedKeys()).toEqual([])
  })

  it('人数还没读到或读取失败：正文只写取消后的影响，不带人数那一句，照常可以确认', async () => {
    const pending = deferred<number>()
    const first = await mountDialog({ countSessionBookings: vi.fn().mockReturnValue(pending.promise) })
    expect(messageOf(first.wrapper)).toBe(TARGET + RELEASE)
    pending.resolve(5)
    await flushPromises()
    expect(messageOf(first.wrapper)).toBe(`${TARGET}该课次当前已约 5 人。${RELEASE}`)

    const second = await mountDialog({ countSessionBookings: vi.fn().mockRejectedValue(failure(500, '服务暂时不可用。')) })
    expect(messageOf(second.wrapper)).toBe(TARGET + RELEASE)
    expect(second.wrapper.get('dialog').attributes('open')).toBeDefined()
    await confirmButton(second.wrapper).trigger('click')
    await settleOpen(second.wrapper)
    expect(second.cancelSession).toHaveBeenCalledTimes(1)
  })

  it('确认：请求发出时记录已写入；成功后显示「已取消课次」并发出 confirmed，记录清除，列表、详情与课次名单缓存失效', async () => {
    const pending = deferred<CourseSessionView>()
    const cancelSession = vi.fn((_sessionId: string, requestId: string) => {
      // POST 发出时记录已经写进 sessionStorage，键里带的就是这次请求的编号。
      expect(storedKeys()).toEqual([`gym.pending.4.cancel_session.${requestId}`])
      return pending.promise
    })
    const { wrapper, queryClient, pendingCommands } = await mountDialog({ cancelSession })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    const write = vi.spyOn(queryClient, 'setQueryData')
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    expect(cancelSession).toHaveBeenCalledTimes(1)
    expect(cancelSession.mock.calls[0]![0]).toBe('9001')
    const requestId = cancelSession.mock.calls[0]![1]
    expect(requestId).toMatch(/^[0-9a-f-]{36}$/)
    expect(pendingCommands.listFor('4').map(record => [record.operation, record.input])).toEqual([['cancel_session', { sessionId: '9001' }]])
    // 对话框已撤掉；提交中的提示接在原来的位置，还没有结果说明。
    expect(wrapper.find('dialog').exists()).toBe(false)
    expect(wrapper.get('.scheduling-hint').text()).toBe('正在取消课次…')
    expect(wrapper.find('.notice').exists()).toBe(false)
    expect(wrapper.emitted('sent')).toEqual([[requestId]])

    const cancelled = session({ status: 'cancelled' })
    pending.resolve(cancelled)
    await flushPromises()
    expect(storedKeys()).toEqual([])
    expect(wrapper.get('.notice--ok').text()).toBe('已取消课次')
    expect(wrapper.find('.scheduling-hint').exists()).toBe(false)
    expect(wrapper.emitted('confirmed')).toEqual([[cancelled]])
    // 详情缓存直接换成服务端返回的课次；列表、详情、课次名单再重新读取。
    expect(write).toHaveBeenCalledWith(['courseSession', '4', '9001'], cancelled)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '4', '9001'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['sessionBookings'] })
  })

  it.each([
    ['网络错误', () => failure(null, '网络连接中断')],
    ['5xx 要求核实', () => failure(503, '服务暂时不可用，请稍后用请求编号核实结果。', 'OutcomeUnknownError', 'verify')],
    ['登录失效（401）', () => failure(401, '登录已失效，请重新登录。', 'HttpError', 'login')],
    ['2xx 但响应体不是课次视图', (): unknown => ({})],
    ['2xx 但课次不是已取消', (): unknown => session()],
  ])('结果未知（%s）：整个流程只发一次请求，记录保留并发出 unknown，没有结果说明', async (_name, outcome) => {
    const cancelSession = vi.fn((_sessionId: string, _requestId: string) => {
      const value = outcome()
      return value instanceof ApiError ? Promise.reject(value) : Promise.resolve(value as CourseSessionView)
    })
    const { wrapper, queryClient } = await mountDialog({ cancelSession })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    expect(cancelSession).toHaveBeenCalledTimes(1)
    const requestId = cancelSession.mock.calls[0]![1]
    expect(storedKeys()).toEqual([`gym.pending.4.cancel_session.${requestId}`])
    expect(wrapper.emitted('unknown')).toEqual([[requestId]])
    expect(wrapper.emitted('confirmed')).toBeUndefined()
    expect(wrapper.find('.notice').exists()).toBe(false)
    expect(wrapper.find('.scheduling-hint').exists()).toBe(false)
    expect(invalidate).not.toHaveBeenCalled()
  })

  it.each([
    [409, '课次已完成，不能取消', 'InvalidState', true],
    [409, '课次已取消', 'InvalidState', true],
    [404, '课次不存在', 'NotFoundError', true],
    [403, '只有管理员可以取消课次', 'PermissionDenied', false],
    [422, '请求编号格式不正确', 'RequestValidationError', false],
  ])('被拒绝（%i %s）：显示后端说明，记录清除，不重发', async (status, message, errorType, refresh) => {
    const cancelSession = vi.fn().mockRejectedValue(failure(status, message, errorType))
    const { wrapper, queryClient } = await mountDialog({ cancelSession })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    expect(cancelSession).toHaveBeenCalledTimes(1)
    expect(storedKeys()).toEqual([])
    const notice = wrapper.get('.notice--err')
    expect(notice.get('.notice__title').text()).toBe('没有取消课次')
    expect(notice.attributes('role')).toBe('alert')
    expect(notice.text()).toContain(message)
    expect(wrapper.emitted('confirmed')).toBeUndefined()
    expect(wrapper.emitted('unknown')).toBeUndefined()
    if (refresh) {
      // 课次状态已经变了或课次不存在：列表与详情按服务端现状重新读取。
      expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
      expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '4', '9001'] })
      expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ['sessionBookings'] })
    } else {
      expect(invalidate).not.toHaveBeenCalled()
    }
  })

  it('浏览器存储不可用：说明原因，不发请求', async () => {
    const { wrapper, cancelSession } = await mountDialog({ storage: throwingStorage() })
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    expect(cancelSession).not.toHaveBeenCalled()
    expect(wrapper.get('.notice--err').text()).toBe(`没有取消课次${STORAGE_ERROR}`)
    expect(wrapper.emitted('sent')).toBeUndefined()
  })

  it('重新打开时撤掉上一次的结果说明', async () => {
    const cancelSession = vi.fn()
      .mockResolvedValueOnce(session({ status: 'cancelled' }))
      .mockRejectedValueOnce(failure(409, '课次已取消', 'InvalidState'))
    const { wrapper } = await mountDialog({ cancelSession })
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    expect(wrapper.get('.notice--ok').text()).toBe('已取消课次')

    await wrapper.setProps({ open: true })
    expect(wrapper.find('.notice').exists()).toBe(false)
    expect(wrapper.get('dialog').attributes('open')).toBeDefined()
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    expect(wrapper.get('.notice--err').text()).toBe('没有取消课次课次已取消')
    expect(cancelSession).toHaveBeenCalledTimes(2)
  })

  it('请求返回前页面已卸载：成功时记录照样清除、缓存照样失效，不再对界面发事件', async () => {
    const pending = deferred<CourseSessionView>()
    const onConfirmed = vi.fn()
    const { wrapper, queryClient } = await mountDialog({
      cancelSession: vi.fn().mockReturnValue(pending.promise), onConfirmed,
    })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    wrapper.unmount()
    pending.resolve(session({ status: 'cancelled' }))
    await flushPromises()
    expect(storedKeys()).toEqual([])
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
    expect(onConfirmed).not.toHaveBeenCalled()
  })

  it('请求返回前页面已卸载，结果未知：记录保留，留给下次进入页面时核实', async () => {
    const pending = deferred<CourseSessionView>()
    const onUnknown = vi.fn()
    const { wrapper } = await mountDialog({ cancelSession: vi.fn().mockReturnValue(pending.promise), onUnknown })
    await confirmButton(wrapper).trigger('click')
    await settleOpen(wrapper)
    wrapper.unmount()
    pending.reject(failure(null, '网络连接中断'))
    await flushPromises()
    expect(storedKeys()).toHaveLength(1)
    expect(storedKeys()[0]).toMatch(/^gym\.pending\.4\.cancel_session\./)
    expect(onUnknown).not.toHaveBeenCalled()
  })
})
