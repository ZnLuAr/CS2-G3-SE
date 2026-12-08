import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount, type DOMWrapper, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createPinia } from 'pinia'
import AdminSchedulePage from '../../src/features/courses/scheduling/pages/AdminSchedulePage.vue'
import { appContextKey } from '../../src/app/context'
import { pendingSpecs } from '../../src/app/pendingOperations'
import { createPendingCommandsStore, pendingKey, type PendingCommand, type PendingCommandsStore } from '../../src/shared/pendingCommands'
import { schedulingApiKey, type SchedulingApi, type SessionCreateInput } from '../../src/features/courses/scheduling/api'
import { COMPLETE_LEAVE } from '../../src/features/courses/scheduling/sessionActions'
import type { CourseSessionView } from '../../src/features/courses/sessions/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor } from '../../src/shared/api/types'

/**
 * 排课管理页（课次列表、创建课次表单、取消与结束课次、结果待核实面板、离开确认）的单元测试，全部用模拟响应。
 * 挂载方式沿用建档页测试：内存路由经 RouterView 渲染页面（离开守卫才挂得到路由上），接口用 vi.fn 模拟。
 * 单元测试固定在 UTC+8 运行（vitest.config.ts 的 test.env.TZ）；默认的课次放在 2099 年，保证开始时间晚于当前时间，
 * 取消与结束课次的部分另用 2020 年的课次（已经下课，结束课次的入口才可用）。
 */

// jsdom 没有实现 <dialog> 的 showModal / close：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件，和浏览器一致。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
})
// 页面在卸载时才撤掉整页刷新的监听：每个用例结束时卸载挂过的页面，监听不带到下一个用例。
enableAutoUnmount(afterEach)

const STAMP = '2026-11-21T06:30:00Z'
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const REQUEST_ID = '550e8400-e29b-41d4-a716-446655440000'
// 浏览器时区（UTC+8）2099-01-05 10:00 开始、60 分钟课次的提交内容。
const INPUT: SessionCreateInput = {
  courseId: '21', coachId: '13', roomId: '4', startsAt: '2099-01-05T02:00:00.000Z', endsAt: '2099-01-05T03:00:00.000Z',
}
const STORED: PendingCommand = { requestId: REQUEST_ID, operation: 'create_session', input: INPUT, savedAt: '2026-12-08T06:32:00.000Z' }
const STORED_KEY = `gym.pending.4.create_session.${REQUEST_ID}`
const PENDING_LEAD = '上次提交没有收到明确结果。这里只查询服务端记录，不会重新提交。'
const PENDING_MISSING = '核实不到该请求的结果，请稍后再查或刷新列表。'
const CONFLICT = '教练或场地在该时段已有课次，请调整时间。'
const STORAGE_ERROR = '浏览器存储不可用，无法记录本次排课的请求编号。请允许本站使用站点存储后刷新页面再试。'

function session(overrides: Partial<CourseSessionView> = {}): CourseSessionView {
  return {
    id: '9001',
    course: { id: '21', name: '体态评估体验课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: STAMP, updatedAt: STAMP },
    coach: { id: '13', name: '李教练', isActive: true, createdAt: STAMP, updatedAt: STAMP },
    room: { id: '4', name: '私教室 B', location: '2 层东区', isActive: true, createdAt: STAMP, updatedAt: STAMP },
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

const SECOND = session({
  id: '9002', courseName: '力量训练入门',
  coach: { id: '5', name: '王教练', isActive: true, createdAt: STAMP, updatedAt: STAMP },
  room: { id: '5', name: '团课教室', location: null, isActive: true, createdAt: STAMP, updatedAt: STAMP },
  startsAt: '2099-01-06T06:00:00Z', endsAt: '2099-01-06T07:00:00Z', capacity: 8, occupiedCount: 3, availableCount: 5, status: 'completed',
})

const TEMPLATE = { id: '21', name: '体态评估体验课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: STAMP, updatedAt: STAMP }
const GROUP_TEMPLATE = { id: '22', name: '燃脂团课', description: null, kind: 'group', durationMinutes: 45, isActive: true, createdAt: STAMP, updatedAt: STAMP }
const LONG_TEMPLATE = { id: '23', name: '全天集训', description: null, kind: 'private', durationMinutes: 180, isActive: true, createdAt: STAMP, updatedAt: STAMP }
const COACH = { id: '13', name: '李教练', isActive: true, createdAt: STAMP, updatedAt: STAMP }
const COACH_2 = { id: '5', name: '王教练', isActive: true, createdAt: STAMP, updatedAt: STAMP }
const ROOM = { id: '4', name: '私教室 B', location: '2 层东区', isActive: true, createdAt: STAMP, updatedAt: STAMP }

interface PageOf<T> {
  items: T[]
  total: number
  page: number
  pageSize: number
}

const reply = <T>(items: T[], total = items.length, page = 1, pageSize = 100): PageOf<T> => ({ items, total, page, pageSize })

function failure(
  status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', fields?: string[],
) {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null, fields }, status)
}

const byRequestMissing = () => failure(404, '该请求编号没有对应的课次结果', 'NotFoundError')
const serverDown = () => failure(500, '服务暂时不可用，请稍后重试。', 'HttpError')

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason: unknown) => void
  const promise = new Promise<T>((done, fail) => { resolve = done; reject = fail })
  return { promise, resolve, reject }
}

/** 只实现 Storage 接口，setItem 可以按需抛错。 */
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

interface Mocks {
  listSessions: Mock
  getSession: Mock
  getSessionByRequest: Mock
  createSession: Mock
  cancelSession: Mock
  completeSession: Mock
  listCourseTemplates: Mock
  listCoaches: Mock
  listRooms: Mock
  countSessionBookings: Mock
}

interface Harness {
  /** 挂载 RouterView 的宿主组件；页面卸载再进入后要从它重新 findComponent。 */
  root: VueWrapper
  /** 刚挂载时的页面；页面离开再进入后换成 pageOf(h) 重新取。 */
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  pendingCommands: PendingCommandsStore
  mocks: Mocks
}

interface MountOptions {
  url?: string
  actor?: Actor
  mocks?: Partial<Mocks>
  /** 进入页面前已经在存储里的待核实记录。 */
  seed?: PendingCommand[]
  /** 默认用 jsdom 的 sessionStorage；要模拟存储写入失败时换成自己的实现。 */
  storage?: Storage
}

/** 默认的课次列表：两节课次，共 2 节。 */
const LIST = reply([session(), SECOND], 2, 1, 20)

function defaultMocks(): Mocks {
  return {
    listSessions: vi.fn().mockResolvedValue(LIST),
    getSession: vi.fn().mockResolvedValue(session()),
    getSessionByRequest: vi.fn().mockResolvedValue(session()),
    createSession: vi.fn().mockResolvedValue(session()),
    cancelSession: vi.fn().mockResolvedValue(session({ status: 'cancelled' })),
    completeSession: vi.fn().mockResolvedValue(session({ status: 'completed' })),
    listCourseTemplates: vi.fn().mockResolvedValue(reply([TEMPLATE, GROUP_TEMPLATE, LONG_TEMPLATE])),
    listCoaches: vi.fn().mockResolvedValue(reply([COACH, COACH_2])),
    listRooms: vi.fn().mockResolvedValue(reply([ROOM])),
    countSessionBookings: vi.fn().mockResolvedValue(0),
  }
}

async function mountPage(options: MountOptions = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/sessions', component: AdminSchedulePage },
      { path: '/admin/members', component: { template: '<div>会员管理</div>' } },
      { path: '/admin/attendance/sessions/:sessionId', component: { template: '<div>到课管理</div>' } },
      // 全局处理器在登录失效 / 服务不可用时跳去的两页，带路由名，用来核对离开守卫对它们放行。
      { path: '/login', name: 'login', component: { template: '<div>登录页</div>' } },
      { path: '/service-unavailable', name: 'unavailable', component: { template: '<div>服务暂时不可用</div>' } },
    ],
  })
  router.push(options.url ?? '/admin/sessions')
  await router.isReady()
  // 页面要经 RouterView 渲染，onBeforeRouteLeave 才会挂到这条路由上。
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  // 种子记录在 store 创建前写进存储，模拟刷新或从横幅进来时已经有待核实记录。
  const actor = options.actor ?? ADMIN
  const storage = options.storage ?? sessionStorage
  for (const record of options.seed ?? []) storage.setItem(pendingKey(actor.accountId, record), JSON.stringify(record))
  const pendingCommands = createPendingCommandsStore({ storage, specs: pendingSpecs })(createPinia())
  const mocks = { ...defaultMocks(), ...options.mocks }
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [schedulingApiKey as symbol]: mocks as unknown as SchedulingApi,
        [appContextKey as symbol]: {
          auth: reactive({ actor }), fatalMessage: ref<string | null>(null), pendingCommands, pendingSpecs,
        },
      },
    },
  })
  await flushPromises()
  return { root: wrapper, page: wrapper.findComponent(AdminSchedulePage), router, queryClient, pendingCommands, mocks }
}

function storedKeys(): string[] {
  return Array.from({ length: sessionStorage.length }, (_, index) => sessionStorage.key(index) ?? '')
}

/**
 * 页面、页面里的一块（如创建课次表单）或单个元素：助手函数只用查子元素、读文字、触发事件这几样，
 * 类型上取 DOM 包装器的这部分成员，页面（组件包装器）与页面里的元素都能传。
 */
type Wrapper = Pick<DOMWrapper<Element>, 'get' | 'find' | 'findAll' | 'text' | 'trigger'>

const pageOf = (h: Harness): VueWrapper => h.root.findComponent(AdminSchedulePage)
const formOf = (page: Wrapper): ReturnType<Wrapper['get']> => page.get('form[aria-label="创建课次"]')
const lastCall = (mock: Mock) => mock.mock.calls[mock.mock.calls.length - 1]![0]
const rowCells = (page: Wrapper, index = 0) => page.findAll('tbody tr')[index]!.findAll('td')
const optionTexts = (page: Wrapper, selector: string) => page.get(selector).findAll('option').map(option => option.text())
const buttonNamed = (scope: Wrapper, text: string) => scope.findAll('button').find(button => button.text() === text)!

/** 标题为 title 的课次键值卡。 */
function cardTitled(page: Wrapper, title: string): DOMWrapper<Element> {
  const card = page.findAll('.scheduling-card').find(item => item.get('h2').text() === title)
  if (!card) throw new Error(`没有标题为「${title}」的卡片`)
  return card
}

interface Fill {
  course?: string
  coach?: string
  room?: string
  start?: string
}

async function fill(page: Wrapper, values: Fill = {}): Promise<void> {
  const { course = '21', coach = '13', room = '4', start = '2099-01-05T10:00' } = values
  await page.get('#session-create-course').setValue(course)
  await page.get('#session-create-coach').setValue(coach)
  await page.get('#session-create-room').setValue(room)
  if (start !== '') await page.get('#session-create-start').setValue(start)
}

async function submit(page: Wrapper): Promise<void> {
  await formOf(page).trigger('submit')
  await flushPromises()
}

/** 派发一次可取消的 beforeunload 事件并返回它：断言看 defaultPrevented。 */
function fireBeforeUnload(): Event {
  const event = new Event('beforeunload', { cancelable: true })
  window.dispatchEvent(event)
  return event
}

/** 按对话框按钮的文字回答离开确认（如「放弃」「继续填写」），并等导航收尾。 */
async function answerDialog(page: Wrapper, leaving: Promise<unknown>, answer: string): Promise<void> {
  await buttonNamed(page.get('dialog'), answer).trigger('click')
  await leaving
  await flushPromises()
}

beforeEach(() => sessionStorage.clear())

describe('排课管理页：课次列表', () => {
  it('首次加载显示加载态；完成后是筛选条、六列课次表与分页，默认查全部状态；页面没有 h1，只有创建课次一个主按钮', async () => {
    const pending = deferred<PageOf<CourseSessionView>>()
    const h = await mountPage({ mocks: { listSessions: vi.fn().mockReturnValue(pending.promise) } })
    const page = h.page
    expect(h.mocks.listSessions).toHaveBeenCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(page.get('[role="status"]').text()).toBe('正在加载课次列表…')

    pending.resolve(LIST)
    await flushPromises()
    expect(page.find('.loading').exists()).toBe(false)
    expect(page.find('form[aria-label="筛选课次"]').exists()).toBe(true)
    expect(optionTexts(page, '#schedule-filter-coach')).toEqual(['全部教练', '李教练', '王教练'])
    expect(optionTexts(page, '#schedule-filter-room')).toEqual(['全部场地', '私教室 B'])
    expect(page.get('[aria-label="课次状态"] [aria-pressed="true"]').text()).toBe('全部')
    expect(page.findAll('thead th').map(cell => cell.text())).toEqual(['时间', '课程', '教练', '场地', '名额', '状态'])
    const cells = rowCells(page)
    // 2099-01-05T02:00:00Z 在浏览器时区（UTC+8）显示为 2099-01-05 10:00–11:00。
    expect(cells[0]!.text()).toContain('2099-01-05')
    expect(cells[0]!.text()).toContain('10:00–11:00')
    expect(cells[1]!.text()).toBe('体态评估体验课')
    expect(cells[2]!.text()).toBe('李教练')
    expect(cells[3]!.text()).toBe('私教室 B')
    expect(cells[4]!.text()).toBe('0 / 1')
    expect(cells[5]!.text()).toContain('已排课')
    expect(rowCells(page, 1)[4]!.text()).toBe('3 / 8')
    expect(page.text()).toContain('共 2 节课次')
    expect(page.text()).toContain('时间按浏览器时区显示；日期筛选按门店营业时区计算。')
    expect(page.get('.board').text()).toContain('未筛选')
    expect(page.findAll('h1')).toHaveLength(0)
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['创建课次'])
    // 候选列表：筛选条与创建表单共用同一份缓存，教练与场地各请求一次。
    expect(h.mocks.listCoaches).toHaveBeenCalledTimes(1)
    expect(h.mocks.listRooms).toHaveBeenCalledTimes(1)
    expect(h.mocks.listCourseTemplates).toHaveBeenCalledTimes(1)
    // 还没点任何一行时，操作区说明点行可以看详情。
    expect(page.get('.scheduling-hint').text()).toBe('点列表里的课次，这里会显示它的详细信息。')
  })

  it('地址栏里的筛选与分页还原到筛选条并发给接口：结束日期加一天，选中的教练与场地有名字', async () => {
    const h = await mountPage({ url: '/admin/sessions?start=2099-01-05&end=2099-01-06&status=cancelled&coachId=13&roomId=4&page=2&pageSize=50' })
    const page = h.page
    expect(h.mocks.listSessions).toHaveBeenCalledWith({
      page: 2, pageSize: 50, start: '2099-01-05', end: '2099-01-07', status: 'cancelled', coachId: '13', roomId: '4',
    }, expect.any(AbortSignal))
    expect((page.get('#schedule-filter-start').element as HTMLInputElement).value).toBe('2099-01-05')
    expect((page.get('#schedule-filter-end').element as HTMLInputElement).value).toBe('2099-01-06')
    expect(page.get('[aria-label="课次状态"] [aria-pressed="true"]').text()).toBe('已取消')
    expect((page.get('#schedule-filter-coach').element as HTMLSelectElement).value).toBe('13')
    expect((page.get('#schedule-filter-room').element as HTMLSelectElement).value).toBe('4')
    const board = page.get('.board').text()
    expect(board).toContain('2099-01-05 至 2099-01-06')
    expect(board).toContain('状态：已取消')
    expect(board).toContain('教练：李教练')
    expect(board).toContain('场地：私教室 B')
    expect(page.get('.scheduling-filters').text()).toContain('清除筛选')
  })

  it('日期草稿点「查询」才生效；状态分段与教练、场地下拉立即生效；任何变化回到第 1 页；清除筛选回到默认', async () => {
    const h = await mountPage({ url: '/admin/sessions?page=2' })
    const page = h.page

    await page.get('#schedule-filter-start').setValue('2099-01-05')
    await page.get('#schedule-filter-end').setValue('2099-01-05')
    // 只改输入框不发请求。
    expect(h.mocks.listSessions).toHaveBeenCalledTimes(1)
    await page.get('form[aria-label="筛选课次"]').trigger('submit')
    await flushPromises()
    expect(h.mocks.listSessions).toHaveBeenCalledTimes(2)
    expect(lastCall(h.mocks.listSessions)).toEqual({ page: 1, pageSize: 20, start: '2099-01-05', end: '2099-01-06' })

    await buttonNamed(page.get('[aria-label="课次状态"]'), '已排课').trigger('click')
    await flushPromises()
    expect(lastCall(h.mocks.listSessions)).toEqual({ page: 1, pageSize: 20, start: '2099-01-05', end: '2099-01-06', status: 'scheduled' })
    expect(h.router.currentRoute.value.query).toEqual({ start: '2099-01-05', end: '2099-01-05', status: 'scheduled' })

    await page.get('#schedule-filter-coach').setValue('13')
    await page.get('#schedule-filter-room').setValue('4')
    await flushPromises()
    expect(lastCall(h.mocks.listSessions)).toEqual({ page: 1, pageSize: 20, start: '2099-01-05', end: '2099-01-06', status: 'scheduled', coachId: '13', roomId: '4' })
    expect(h.router.currentRoute.value.query).toEqual({ start: '2099-01-05', end: '2099-01-05', status: 'scheduled', coachId: '13', roomId: '4' })

    await buttonNamed(page.get('.scheduling-filters'), '清除筛选').trigger('click')
    await flushPromises()
    expect(lastCall(h.mocks.listSessions)).toEqual({ page: 1, pageSize: 20 })
    expect(h.router.currentRoute.value.query).toEqual({})
    expect((page.get('#schedule-filter-start').element as HTMLInputElement).value).toBe('')
    expect((page.get('#schedule-filter-coach').element as HTMLSelectElement).value).toBe('')
    expect(page.get('[aria-label="课次状态"] [aria-pressed="true"]').text()).toBe('全部')
  })

  it('日期只填一边：提示并保留输入，查询、状态分段与下拉都不发请求', async () => {
    const h = await mountPage()
    const page = h.page
    await page.get('#schedule-filter-start').setValue('2099-01-05')
    expect(page.get('#schedule-filter-date-error').text()).toBe('请同时填写开始日期和结束日期。')
    expect(page.get('#schedule-filter-start').attributes('aria-describedby')).toBe('schedule-filter-date-error')
    await page.get('form[aria-label="筛选课次"]').trigger('submit')
    await buttonNamed(page.get('[aria-label="课次状态"]'), '已完成').trigger('click')
    await page.get('#schedule-filter-coach').setValue('13')
    await flushPromises()
    expect(h.mocks.listSessions).toHaveBeenCalledTimes(1)
    // 下拉被改回地址栏里的值（未筛选）。
    expect((page.get('#schedule-filter-coach').element as HTMLSelectElement).value).toBe('')
    expect((page.get('#schedule-filter-start').element as HTMLInputElement).value).toBe('2099-01-05')
    await page.get('#schedule-filter-end').setValue('2099-01-04')
    expect(page.get('#schedule-filter-date-error').text()).toBe('结束日期不能早于开始日期。')
  })

  it('地址栏里的教练不在启用名单里时，下拉单独补一项，选中的值仍有说明', async () => {
    const h = await mountPage({ url: '/admin/sessions?coachId=77' })
    const page = h.page
    expect((page.get('#schedule-filter-coach').element as HTMLSelectElement).value).toBe('77')
    expect(optionTexts(page, '#schedule-filter-coach')).toEqual(['全部教练', '编号 77', '李教练', '王教练'])
    expect(page.get('.board').text()).toContain('教练：编号 77')
  })

  it('空状态区分「还没有课次」与「没有符合条件的课次」，后者可以直接清除筛选', async () => {
    const empty = await mountPage({ mocks: { listSessions: vi.fn().mockResolvedValue(reply([], 0, 1, 20)) } })
    expect(empty.page.get('.state--empty').text()).toContain('还没有课次')
    expect(empty.page.get('.state--empty').text()).toContain('创建课次后，课次会显示在这里。')
    expect(empty.page.get('.state--empty').find('button').exists()).toBe(false)

    const filtered = await mountPage({ url: '/admin/sessions?status=scheduled', mocks: { listSessions: vi.fn().mockResolvedValue(reply([], 0, 1, 20)) } })
    expect(filtered.page.get('.state--empty').text()).toContain('没有符合条件的课次')
    await filtered.page.get('.state--empty').get('button').trigger('click')
    await flushPromises()
    expect(filtered.router.currentRoute.value.query).toEqual({})
    expect(lastCall(filtered.mocks.listSessions)).toEqual({ page: 1, pageSize: 20 })
  })

  it('首次加载失败是替换式错误态，重试后恢复；已有数据后的刷新失败保留表格与分页', async () => {
    // 第一次读取失败，点「重试」后的第二次读取成功。
    const h = await mountPage({ mocks: { listSessions: vi.fn().mockResolvedValue(LIST).mockRejectedValueOnce(serverDown()) } })
    const page = h.page
    expect(page.get('.state-err').text()).toContain('课次列表加载失败')
    expect(page.findAll('tbody tr')).toHaveLength(0)
    await page.get('.state-err').get('button').trigger('click')
    await flushPromises()
    expect(page.findAll('tbody tr')).toHaveLength(2)

    h.mocks.listSessions.mockRejectedValueOnce(serverDown())
    await h.queryClient.invalidateQueries({ queryKey: ['courseSessions'] })
    await flushPromises()
    expect(page.get('.state-err').text()).toContain('课次列表刷新失败')
    expect(page.findAll('tbody tr')).toHaveLength(2)
    expect(page.find('.pager').exists()).toBe(true)
  })

  it('点行选中课次：右侧显示完整键值卡，地址不变；点另一行切换；课程名按钮是键盘可达的入口', async () => {
    const h = await mountPage()
    const page = h.page
    await page.findAll('tbody tr')[0]!.trigger('click')
    await flushPromises()
    const card = cardTitled(page, '所选课次')
    expect(card.text()).toContain('体态评估体验课')
    for (const text of ['编号', '9001', '开始时间', '2099-01-05 10:00', '结束时间', '2099-01-05 11:00', '时长', '60 分钟', '李教练', '私教室 B（2 层东区）', '名额', '0 / 1', '余位', '1']) {
      expect(card.text(), text).toContain(text)
    }
    expect(page.find('.scheduling-hint').exists()).toBe(false)
    expect(page.findAll('tbody tr')[0]!.classes()).toContain('is-selected')
    expect(h.router.currentRoute.value.path).toBe('/admin/sessions')

    await rowCells(page, 1)[1]!.get('button').trigger('click')
    await flushPromises()
    expect(cardTitled(page, '所选课次').text()).toContain('9002')
    expect(cardTitled(page, '所选课次').text()).toContain('团课教室')
    expect(page.findAll('tbody tr')[0]!.classes()).not.toContain('is-selected')
    expect(page.findAll('tbody tr')[1]!.classes()).toContain('is-selected')
    expect(rowCells(page, 1)[1]!.get('button').attributes('aria-pressed')).toBe('true')
    expect(h.router.currentRoute.value.path).toBe('/admin/sessions')
  })
})

describe('排课管理页：创建课次表单', () => {
  it('候选下拉：只列启用记录，文案是「名称（编号）」，非私教课模板不出现', async () => {
    const h = await mountPage()
    const page = h.page
    expect(h.mocks.listCourseTemplates).toHaveBeenCalledWith(expect.any(AbortSignal))
    expect(optionTexts(page, '#session-create-course')).toEqual(['请选择课程模板', '体态评估体验课（21）', '全天集训（23）'])
    expect(optionTexts(page, '#session-create-coach')).toEqual(['请选择教练', '李教练（13）', '王教练（5）'])
    expect(optionTexts(page, '#session-create-room')).toEqual(['请选择场地', '私教室 B（4）'])
    expect(formOf(page).text()).toContain('课次时长取自课程模板。时间按浏览器时区输入，提交时换算成 UTC。')
  })

  it('候选列表读取失败：字段下说明并给重试，这一项选不了；重试成功后恢复', async () => {
    // 第一次读取失败，点「重试」后的第二次读取成功。
    const h = await mountPage({
      mocks: { listCoaches: vi.fn().mockResolvedValue(reply([COACH, COACH_2])).mockRejectedValueOnce(serverDown()) },
    })
    const page = h.page
    expect(page.get('#session-create-coach-load-error').text()).toBe('教练暂时无法加载。重试')
    expect(page.get('#session-create-coach').attributes('disabled')).toBeDefined()
    expect(page.get('#session-create-coach').attributes('aria-describedby')).toBe('session-create-coach-load-error')
    expect(optionTexts(page, '#session-create-coach')).toEqual(['暂时无法加载'])
    await submit(page)
    expect(page.get('#session-create-coach-error').text()).toBe('请选择教练')
    expect(h.mocks.createSession).not.toHaveBeenCalled()

    await page.get('#session-create-coach-load-error').get('button').trigger('click')
    await flushPromises()
    expect(h.mocks.listCoaches).toHaveBeenCalledTimes(2)
    expect(page.find('#session-create-coach-load-error').exists()).toBe(false)
    expect(page.get('#session-create-coach').attributes('disabled')).toBeUndefined()
    expect(optionTexts(page, '#session-create-coach')).toEqual(['请选择教练', '李教练（13）', '王教练（5）'])
  })

  it('前端校验：每项错误显示在字段下，不发请求、不写记录；改动的字段错误随之消失', async () => {
    const h = await mountPage()
    const page = h.page
    await submit(page)
    expect(page.get('#session-create-course-error').text()).toBe('请选择课程模板')
    expect(page.get('#session-create-coach-error').text()).toBe('请选择教练')
    expect(page.get('#session-create-room-error').text()).toBe('请选择场地')
    expect(page.get('#session-create-start-error').text()).toBe('请选择开始时间')
    expect(page.get('#session-create-course').attributes('aria-invalid')).toBe('true')
    expect(page.get('#session-create-course').attributes('aria-describedby')).toBe('session-create-course-error')
    expect(h.mocks.createSession).not.toHaveBeenCalled()
    expect(storedKeys()).toEqual([])

    await page.get('#session-create-course').setValue('23')
    expect(page.find('#session-create-course-error').exists()).toBe(false)
    await page.get('#session-create-coach').setValue('13')
    await page.get('#session-create-room').setValue('4')
    // 输入框按分钟填写，带秒的值只能来自粘贴或脚本赋值；解析时秒与毫秒照算，由整分钟校验拦下。
    await page.get('#session-create-start').setValue('2099-01-05T10:00:30')
    await submit(page)
    expect(page.get('#session-create-course-error').text()).toBe('课次时长不能超过 150 分钟')
    expect(page.get('#session-create-start-error').text()).toBe('开始时间应当是整分钟。')
    await page.get('#session-create-start').setValue('2020-01-01T10:00')
    expect(page.find('#session-create-start-error').exists()).toBe(false)
    await submit(page)
    expect(page.get('#session-create-start-error').text()).toBe('开始时间不能早于当前时间。')
    expect(h.mocks.createSession).not.toHaveBeenCalled()
    expect(storedKeys()).toEqual([])
  })

  it('结束时间由开始时间与课程模板时长推算，只读展示，不是可以单独填写的输入框', async () => {
    const h = await mountPage()
    const page = h.page
    expect(page.get('#session-create-end').text()).toBe('结束时间 先选择课程模板和开始时间')
    expect(page.findAll('input[type="datetime-local"]')).toHaveLength(1)
    await fill(page, { start: '' })
    await page.get('#session-create-start').setValue('2099-01-05T10:00')
    expect(page.get('#session-create-end').text()).toBe('结束时间 2099-01-05 11:00')
    expect(page.get('#session-create-start').attributes('aria-describedby')).toBe('session-create-start-hint session-create-end')
    expect(page.get('#session-create-start').attributes('min')).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/)
  })

  it('提交：POST 发出时记录已写入；提交中只读；成功后显示「已创建课次」与新课次卡，列表与详情缓存失效，时间清空、三项选择保留', async () => {
    const pending = deferred<CourseSessionView>()
    const createSession = vi.fn(async (_input: SessionCreateInput, requestId: string) => {
      // POST 发出时记录已经写进 sessionStorage，键里带的就是这次请求的编号。
      expect(storedKeys()).toEqual([`gym.pending.4.create_session.${requestId}`])
      return pending.promise
    })
    const h = await mountPage({ mocks: { createSession } })
    const page = h.page
    const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
    await fill(page)
    formOf(page).trigger('submit')
    await flushPromises()
    expect(createSession).toHaveBeenCalledTimes(1)
    // 浏览器时区 2099-01-05 10:00 换算成 UTC 的带时区字符串；结束时间加上模板的 60 分钟。
    expect(createSession.mock.calls[0]![0]).toEqual({
      courseId: '21', coachId: '13', roomId: '4', startsAt: '2099-01-05T02:00:00.000Z', endsAt: '2099-01-05T03:00:00.000Z',
    })
    expect(createSession.mock.calls[0]![1]).toMatch(/^[0-9a-f-]{36}$/)
    // 提交按钮在创建课次表单里；筛选条上的「查询」也是 submit 类型，这里限定范围。
    const createButton = formOf(page).get('button[type="submit"]')
    expect(createButton.text()).toBe('正在创建…')
    expect(createButton.attributes('disabled')).toBeDefined()
    // 请求还在途：记录虽然已经写入，但还没有结果，不显示待核实面板。
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(page.get('#session-create-start').attributes('readonly')).toBeDefined()
    expect(page.get('#session-create-course').attributes('disabled')).toBeDefined()

    pending.resolve(session())
    await flushPromises()
    expect(storedKeys()).toEqual([])
    expect(formOf(page).get('.notice--ok').text()).toBe('已创建课次')
    const card = cardTitled(page, '新课次')
    for (const text of ['体态评估体验课', '编号', '9001', '2099-01-05 10:00', '李教练', '私教室 B']) {
      expect(card.text(), text).toContain(text)
    }
    expect(card.text()).not.toContain('时长')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '4', '9001'] })
    // 表单重置：时间清空，三项选择保留。
    expect((page.get('#session-create-start').element as HTMLInputElement).value).toBe('')
    expect((page.get('#session-create-course').element as HTMLSelectElement).value).toBe('21')
    expect((page.get('#session-create-coach').element as HTMLSelectElement).value).toBe('13')
    expect((page.get('#session-create-room').element as HTMLSelectElement).value).toBe('4')
    expect(createButton.text()).toBe('创建课次')

    // 下一次提交用新的请求编号。
    await page.get('#session-create-start').setValue('2099-01-06T10:00')
    await submit(page)
    expect(createSession).toHaveBeenCalledTimes(2)
    expect(createSession.mock.calls[1]![1]).not.toBe(createSession.mock.calls[0]![1])
    expect(h.mocks.getSessionByRequest).not.toHaveBeenCalled()
  })

  it('撞期（409）：表单顶部提示并保留输入，记录清除；改时间后提示消失，修正后可以再提交', async () => {
    const createSession = vi.fn()
      .mockRejectedValueOnce(failure(409, '教练或场地在该时段已有课次', 'ScheduleConflict'))
      .mockResolvedValueOnce(session())
    const h = await mountPage({ mocks: { createSession } })
    const page = h.page
    await fill(page)
    await submit(page)
    expect(formOf(page).get('.notice--err').text()).toBe(CONFLICT)
    expect((page.get('#session-create-start').element as HTMLInputElement).value).toBe('2099-01-05T10:00')
    expect((page.get('#session-create-course').element as HTMLSelectElement).value).toBe('21')
    expect(storedKeys()).toEqual([])
    expect(page.get('#session-create-start').attributes('readonly')).toBeUndefined()

    await page.get('#session-create-start').setValue('2099-01-05T14:00')
    expect(formOf(page).find('.notice--err').exists()).toBe(false)
    await submit(page)
    expect(createSession).toHaveBeenCalledTimes(2)
    expect(formOf(page).get('.notice--ok').text()).toBe('已创建课次')
  })

  it('422：字段错误显示在对应字段下（指向结束时间的也显示在开始时间下）；对不上输入框或没有 fields 时显示后端说明', async () => {
    const createSession = vi.fn()
      .mockRejectedValueOnce(failure(422, '开始时间格式不正确', 'RequestValidationError', 'continue', ['endsAt']))
      .mockRejectedValueOnce(failure(422, '请求字段格式不正确', 'RequestValidationError', 'continue', ['requestId']))
      .mockRejectedValueOnce(failure(422, '课次信息不完整'))
      .mockRejectedValueOnce(failure(403, '当前账号无法排课', 'PermissionDenied'))
    const h = await mountPage({ mocks: { createSession } })
    const page = h.page
    await fill(page)
    await submit(page)
    expect(page.get('#session-create-start-error').text()).toBe('开始时间格式不正确')
    expect(page.get('#session-create-start').attributes('aria-describedby')).toBe('session-create-start-error session-create-end')
    expect(formOf(page).find('.notice--err').exists()).toBe(false)
    expect((page.get('#session-create-start').element as HTMLInputElement).value).toBe('2099-01-05T10:00')
    expect(storedKeys()).toEqual([])

    await submit(page)
    expect(formOf(page).get('.notice--err').text()).toBe('请求字段格式不正确')
    await submit(page)
    expect(formOf(page).get('.notice--err').text()).toBe('课次信息不完整')
    await submit(page)
    expect(formOf(page).get('.notice--err').text()).toBe('当前账号无法排课')
    expect(page.find('#session-create-start-error').exists()).toBe(false)
    expect(storedKeys()).toEqual([])
  })

  it('浏览器存储不可用：说明原因，不发请求，输入保留', async () => {
    const h = await mountPage({ storage: throwingStorage() })
    const page = h.page
    await fill(page)
    await submit(page)
    expect(formOf(page).get('.notice--err').text()).toBe(STORAGE_ERROR)
    expect(h.mocks.createSession).not.toHaveBeenCalled()
    expect((page.get('#session-create-start').element as HTMLInputElement).value).toBe('2099-01-05T10:00')
  })

  it.each([
    ['网络错误', () => failure(null, '网络连接中断')],
    ['5xx', () => failure(503, '服务暂时不可用，请稍后用请求编号核实结果。', 'OutcomeUnknownError', 'verify')],
    ['登录失效（401）', () => failure(401, '登录已失效，请重新登录。', 'HttpError', 'login')],
    ['2xx 但响应体不是课次视图', () => ({})],
  ])('结果未知（%s）：记录保留、不重发，自动按请求编号核实一次；查不到时面板只给「再查一次」与「去列表查看」', async (_name, outcome) => {
    const createSession = vi.fn((_input: SessionCreateInput, _requestId: string) => {
      const value = outcome()
      return value instanceof ApiError ? Promise.reject(value) : Promise.resolve(value)
    })
    const h = await mountPage({ mocks: { createSession, getSessionByRequest: vi.fn().mockRejectedValue(byRequestMissing()) } })
    const page = h.page
    await fill(page)
    await submit(page)
    expect(createSession).toHaveBeenCalledTimes(1)
    const requestId = createSession.mock.calls[0]![1]
    expect(h.mocks.getSessionByRequest).toHaveBeenCalledTimes(1)
    expect(h.mocks.getSessionByRequest).toHaveBeenCalledWith(requestId)
    expect(storedKeys()).toEqual([`gym.pending.4.create_session.${requestId}`])
    const panel = page.get('.notice--warn')
    expect(panel.get('.notice__title').text()).toBe('排课结果待核实')
    expect(panel.text()).toContain('01-05 10:00 开始的课次，提交于 ')
    expect(panel.text()).toContain(PENDING_LEAD)
    expect(panel.text()).toContain(PENDING_MISSING)
    expect(panel.findAll('button').map(button => button.text())).toEqual(['再查一次', '去列表查看'])
    // 时间已清掉，同一份内容不会因为再点一次就发出去。
    expect((page.get('#session-create-start').element as HTMLInputElement).value).toBe('')
    expect(formOf(page).get('button[type="submit"]').text()).toBe('创建课次')
  })

  it('「再查一次」只发 GET：查到课次后显示「服务端记录：课次已创建。」与新课次卡，记录清除，列表缓存失效', async () => {
    const h = await mountPage({
      // 第一次核实查不到，第二次（「再查一次」）查到课次。
      mocks: {
        createSession: vi.fn().mockRejectedValue(failure(null, '网络连接中断')),
        getSessionByRequest: vi.fn().mockResolvedValue(session()).mockRejectedValueOnce(byRequestMissing()),
      },
    })
    const page = h.page
    const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
    await fill(page)
    await submit(page)
    expect(page.get('.notice--warn').text()).toContain(PENDING_MISSING)

    await buttonNamed(page.get('.notice--warn'), '再查一次').trigger('click')
    await flushPromises()
    expect(h.mocks.createSession).toHaveBeenCalledTimes(1)
    expect(h.mocks.getSessionByRequest).toHaveBeenCalledTimes(2)
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(storedKeys()).toEqual([])
    expect(formOf(page).get('.notice--ok').text()).toBe('服务端记录：课次已创建。')
    expect(cardTitled(page, '新课次').text()).toContain('9001')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '4', '9001'] })
  })

  it('核实查询本身失败：面板说明暂时无法查询，记录保留；再查一次可以得出结论', async () => {
    const h = await mountPage({
      mocks: {
        createSession: vi.fn().mockRejectedValue(failure(null, '网络连接中断')),
        getSessionByRequest: vi.fn()
          .mockRejectedValueOnce(byRequestMissing())
          .mockRejectedValueOnce(serverDown()),
      },
    })
    const page = h.page
    await fill(page)
    await submit(page)
    await buttonNamed(page.get('.notice--warn'), '再查一次').trigger('click')
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('暂时无法查询，请稍后再试。')
    expect(page.get('.notice--warn').text()).not.toContain(PENDING_MISSING)
    expect(storedKeys()).toHaveLength(1)
  })

  it('核实遇到 409 或 422：这条记录已无法核实，清除并提示从列表核对；面板撤掉，也不重发', async () => {
    const taken = await mountPage({
      seed: [STORED], mocks: { getSessionByRequest: vi.fn().mockRejectedValue(failure(409, '该请求编号对应其他操作', 'ConflictError')) },
    })
    expect(taken.mocks.getSessionByRequest).toHaveBeenCalledWith(REQUEST_ID)
    expect(taken.page.get('.notice--err').text()).toBe('请求编号已被其他操作使用，请从列表核对这次操作是否已生效。')
    expect(taken.page.find('.notice--warn').exists()).toBe(false)
    expect(storedKeys()).toEqual([])
    expect(taken.mocks.createSession).not.toHaveBeenCalled()

    sessionStorage.clear()
    const invalid = await mountPage({ seed: [STORED], mocks: { getSessionByRequest: vi.fn().mockRejectedValue(failure(422, '请求编号格式不正确', 'RequestValidationError')) } })
    expect(invalid.page.get('.notice--err').text()).toBe('请求编号格式不对，请从列表核对这次操作是否已生效。')
    expect(invalid.page.find('.notice--warn').exists()).toBe(false)
    expect(storedKeys()).toEqual([])
    expect(invalid.mocks.createSession).not.toHaveBeenCalled()
  })

  it('进入页面时已有待核实记录：自动核实一次；查到后清记录、显示服务端结果并让缓存失效', async () => {
    // 自动核实从页面创建时就发出，结果由这里控制：返回前装上监视，才能看到核实成功后的缓存失效。
    const answer = deferred<CourseSessionView>()
    const h = await mountPage({ seed: [STORED], mocks: { getSessionByRequest: vi.fn().mockReturnValue(answer.promise) } })
    const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
    answer.resolve(session())
    await flushPromises()
    expect(h.mocks.getSessionByRequest).toHaveBeenCalledTimes(1)
    expect(h.mocks.getSessionByRequest).toHaveBeenCalledWith(REQUEST_ID)
    expect(h.mocks.createSession).not.toHaveBeenCalled()
    expect(h.page.find('.notice--warn').exists()).toBe(false)
    expect(h.page.get('.notice--ok').text()).toBe('服务端记录：课次已创建。')
    expect(cardTitled(h.page, '新课次').text()).toContain('9001')
    expect(storedKeys()).toEqual([])
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '4', '9001'] })
  })

  it('别的操作的待核实记录不在这一页核实', async () => {
    const other: PendingCommand = { requestId: '0b1e8a5e-6f1d-4d2b-9c3a-7e5f1a2b3c4d', operation: 'create_member', input: { name: '顾清言', phone: null }, savedAt: '2026-11-27T06:40:00.000Z' }
    const h = await mountPage({ seed: [other] })
    expect(h.mocks.getSessionByRequest).not.toHaveBeenCalled()
    expect(h.page.find('.notice--warn').exists()).toBe(false)
    expect(h.page.find('.notice--err').exists()).toBe(false)
  })

  it('「去列表查看」：列表重新拉取，并按那次提交的日期与教练筛选；记录保留', async () => {
    const h = await mountPage({
      mocks: { createSession: vi.fn().mockRejectedValue(failure(null, '网络连接中断')), getSessionByRequest: vi.fn().mockRejectedValue(byRequestMissing()) },
    })
    const page = h.page
    await fill(page)
    await submit(page)
    const before = h.mocks.listSessions.mock.calls.length
    await buttonNamed(page.get('.notice--warn'), '去列表查看').trigger('click')
    await flushPromises()
    // 让列表重新拉取一次，再按新的筛选条件取数。
    expect(h.mocks.listSessions.mock.calls.length).toBeGreaterThan(before)
    expect(lastCall(h.mocks.listSessions)).toEqual({ page: 1, pageSize: 20, start: '2099-01-05', end: '2099-01-06', coachId: '13' })
    expect(h.router.currentRoute.value.query).toEqual({ start: '2099-01-05', end: '2099-01-05', coachId: '13' })
    expect((page.get('#schedule-filter-start').element as HTMLInputElement).value).toBe('2099-01-05')
    expect(page.find('.notice--warn').exists()).toBe(true)
    expect(h.mocks.createSession).toHaveBeenCalledTimes(1)
    expect(storedKeys()).toHaveLength(1)
  })
})

describe('排课管理页：离开确认与整页刷新', () => {
  it('有未提交内容时离开先确认：取消留在页面并保留输入，确认后离开；内容与上次提交相同时不确认', async () => {
    const h = await mountPage()
    // 空表单：直接离开，不弹确认。
    await h.router.push('/admin/members')
    await flushPromises()
    expect(h.router.currentRoute.value.path).toBe('/admin/members')

    await h.router.push('/admin/sessions')
    await flushPromises()
    let page = pageOf(h)
    await page.get('#session-create-start').setValue('2099-01-05T10:00')
    const staying = h.router.push('/admin/members')
    await flushPromises()
    expect(page.get('dialog').text()).toContain('放弃已填写的内容？')
    expect(page.get('dialog').text()).toContain('排课内容还没有提交，离开后需要重新填写。')
    await answerDialog(page, staying, '继续填写')
    expect(h.router.currentRoute.value.path).toBe('/admin/sessions')
    expect(page.find('dialog').exists()).toBe(false)
    expect((page.get('#session-create-start').element as HTMLInputElement).value).toBe('2099-01-05T10:00')

    const leaving = h.router.push('/admin/members')
    await flushPromises()
    await answerDialog(page, leaving, '放弃')
    expect(h.router.currentRoute.value.path).toBe('/admin/members')
    expect(page.exists()).toBe(false)

    // 提交成功后时间清空、三项选择与提交时相同：不算未提交内容，离开不确认。
    await h.router.push('/admin/sessions')
    await flushPromises()
    page = pageOf(h)
    await fill(page)
    await submit(page)
    expect(formOf(page).get('.notice--ok').text()).toBe('已创建课次')
    await h.router.push('/admin/members')
    await flushPromises()
    expect(h.router.currentRoute.value.path).toBe('/admin/members')
    expect(h.root.find('dialog').exists()).toBe(false)
  })

  it('有待核实记录或提交在途时离开先确认：说明离开后不再跟进核实；表单里另有内容时一并说明', async () => {
    const h = await mountPage({ seed: [STORED], mocks: { getSessionByRequest: vi.fn().mockRejectedValue(byRequestMissing()) } })
    const page = pageOf(h)
    expect(page.find('.notice--warn').exists()).toBe(true)
    const staying = h.router.push('/admin/members')
    await flushPromises()
    expect(page.get('dialog').text()).toContain('离开排课管理？')
    expect(page.get('dialog').text()).toContain('有提交还没有确认结果。离开后页面不再跟进核实；重新进入排课管理时会继续核实。')
    await answerDialog(page, staying, '留在这页')
    expect(h.router.currentRoute.value.path).toBe('/admin/sessions')
    // 记录还在，下次进入页面时继续核实。
    expect(storedKeys()).toEqual([STORED_KEY])

    const leaving = h.router.push('/admin/members')
    await flushPromises()
    await answerDialog(page, leaving, '离开')
    expect(h.router.currentRoute.value.path).toBe('/admin/members')
    expect(storedKeys()).toEqual([STORED_KEY])
  })

  it('提交在途时离开先确认：记录已写入，表单里还有这次的内容', async () => {
    const pending = deferred<CourseSessionView>()
    const h = await mountPage({ mocks: { createSession: vi.fn().mockReturnValue(pending.promise) } })
    const page = pageOf(h)
    await fill(page)
    formOf(page).trigger('submit')
    await flushPromises()
    expect(h.mocks.createSession).toHaveBeenCalledTimes(1)
    const staying = h.router.push('/admin/members')
    await flushPromises()
    expect(page.get('dialog').text()).toContain('离开排课管理？')
    expect(page.get('dialog').text()).toContain('有提交还没有确认结果，表单里也有未提交的内容。离开后页面不再跟进核实，返回时需要重新填写。')
    await answerDialog(page, staying, '留在这页')
    expect(h.router.currentRoute.value.path).toBe('/admin/sessions')
    pending.resolve(session())
    await flushPromises()
    expect(storedKeys()).toEqual([])
    expect(formOf(page).get('.notice--ok').text()).toBe('已创建课次')
  })

  it('整页刷新：有未提交内容或待核实记录时拦截；卸载后不再拦截', async () => {
    const h = await mountPage()
    expect(fireBeforeUnload().defaultPrevented).toBe(false)
    await h.page.get('#session-create-coach').setValue('5')
    expect(fireBeforeUnload().defaultPrevented).toBe(true)
    h.root.unmount()
    expect(fireBeforeUnload().defaultPrevented).toBe(false)

    const pending = await mountPage({ seed: [STORED], mocks: { getSessionByRequest: vi.fn().mockRejectedValue(byRequestMissing()) } })
    expect(fireBeforeUnload().defaultPrevented).toBe(true)
    pending.root.unmount()
    expect(fireBeforeUnload().defaultPrevented).toBe(false)
  })

  it('全局跳转不弹离开确认：有未提交内容时 push 到 login / unavailable 直接放行', async () => {
    for (const name of ['login', 'unavailable']) {
      const h = await mountPage()
      await h.page.get('#session-create-coach').setValue('5')
      await h.router.push({ name })
      await flushPromises()
      expect(h.router.currentRoute.value.name, name).toBe(name)
      expect(h.page.find('dialog').exists(), name).toBe(false)
      expect(h.page.exists(), name).toBe(false)
    }
  })
})

describe('排课管理页：取消与结束课次', () => {
  // 已经下课的已排课课次：结束课次的入口才可用。
  const PAST = session({ startsAt: '2020-01-05T02:00:00Z', endsAt: '2020-01-05T03:00:00Z' })
  const UNSETTLED = '仍有已预约或已签到的学员，结算后才能结束课次'
  const side = (page: Wrapper) => page.get('.scheduling-side__selected')
  const selectedCard = (page: Wrapper) => cardTitled(page, '所选课次')
  const buttonsOf = (scope: Wrapper) => scope.findAll('button').map(button => button.text())
  const statusBadge = (card: Wrapper) => card.get('.scheduling-card__name .badge').text()

  async function selectRow(page: Wrapper, index: number): Promise<void> {
    await page.findAll('tbody tr')[index]!.trigger('click')
    await flushPromises()
  }

  /** 打开取消课次的确认对话框并点「确认取消」。 */
  async function confirmCancel(page: Wrapper): Promise<void> {
    await buttonNamed(selectedCard(page), '取消课次').trigger('click')
    await flushPromises()
    await buttonNamed(page.get('dialog'), '确认取消').trigger('click')
    await flushPromises()
  }

  /** 打开结束课次的确认对话框并点「确认结束」。 */
  async function confirmComplete(page: Wrapper): Promise<void> {
    await buttonNamed(selectedCard(page), '结束课次').trigger('click')
    await flushPromises()
    await buttonNamed(page.get('dialog'), '确认结束').trigger('click')
    await flushPromises()
  }

  it('选中已排课的课次：卡片上有学员名单与取消、结束课次入口；还没下课时结束不可用并说明原因；其他状态的课次没有这两个入口', async () => {
    const h = await mountPage()
    const page = h.page
    expect(page.find('.scheduling-actions').exists()).toBe(false)
    await selectRow(page, 0)
    const card = selectedCard(page)
    expect(card.get('a.btn').text()).toBe('学员名单')
    expect(card.get('a.btn').attributes('href')).toBe('/admin/attendance/sessions/9001')
    expect(buttonsOf(card)).toEqual(['结束课次', '取消课次'])
    const end = buttonNamed(card, '结束课次')
    expect(end.attributes('disabled')).toBeDefined()
    expect(end.attributes('aria-describedby')).toBe('schedule-end-hint')
    expect(card.get('#schedule-end-hint').text()).toBe('下课后才能结束课次。')
    expect(buttonNamed(card, '取消课次').attributes('disabled')).toBeUndefined()
    // 页面仍然只有创建课次一个主按钮；没有点确认就不发请求。
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['创建课次'])
    expect(page.find('h1').exists()).toBe(false)
    expect(h.mocks.cancelSession).not.toHaveBeenCalled()
    expect(h.mocks.completeSession).not.toHaveBeenCalled()

    await selectRow(page, 1)
    const done = selectedCard(page)
    expect(done.get('a.btn').attributes('href')).toBe('/admin/attendance/sessions/9002')
    expect(buttonsOf(done)).toEqual([])
    expect(done.find('#schedule-end-hint').exists()).toBe(false)
  })

  it('已下课的已排课课次：结束课次可用；取消课次的确认对话框写明课次与已约人数，点「不取消」什么都不发', async () => {
    const h = await mountPage({
      mocks: { listSessions: vi.fn().mockResolvedValue(reply([PAST], 1, 1, 20)), countSessionBookings: vi.fn().mockResolvedValue(2) },
    })
    const page = h.page
    await selectRow(page, 0)
    const card = selectedCard(page)
    expect(buttonNamed(card, '结束课次').attributes('disabled')).toBeUndefined()
    expect(buttonNamed(card, '结束课次').attributes('aria-describedby')).toBeUndefined()
    expect(card.find('#schedule-end-hint').exists()).toBe(false)
    expect(h.mocks.countSessionBookings).not.toHaveBeenCalled()

    await buttonNamed(card, '取消课次').trigger('click')
    await flushPromises()
    expect(h.mocks.countSessionBookings).toHaveBeenCalledTimes(1)
    expect(page.get('dialog .dialog__title').text()).toBe('取消课次')
    expect(page.get('dialog .dialog__message').text()).toBe(
      '课次编号 9001，体态评估体验课，2020-01-05 10:00–11:00。该课次当前已约 2 人。取消后：预约将被取消并释放课包占用，候补队列将关闭。',
    )
    expect(page.get('dialog .btn-primary').text()).toBe('不取消')
    expect(buttonNamed(page.get('dialog'), '确认取消').classes()).toContain('btn-danger')
    await buttonNamed(page.get('dialog'), '不取消').trigger('click')
    await flushPromises()
    expect(page.find('dialog').exists()).toBe(false)
    expect(h.mocks.cancelSession).not.toHaveBeenCalled()
    expect(storedKeys()).toEqual([])
    expect(side(page).find('.notice').exists()).toBe(false)
    expect(buttonNamed(selectedCard(page), '取消课次').attributes('disabled')).toBeUndefined()
  })

  it('取消课次：确认后只发一次请求；成功后卡片与这一行显示已取消、入口撤掉，「已取消课次」，列表、详情与课次名单缓存失效', async () => {
    const cancelled = session({ status: 'cancelled' })
    const h = await mountPage({
      mocks: { listSessions: vi.fn().mockResolvedValueOnce(LIST).mockResolvedValue(reply([cancelled, SECOND], 2, 1, 20)) },
    })
    const page = h.page
    await selectRow(page, 0)
    const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
    await confirmCancel(page)
    expect(h.mocks.cancelSession).toHaveBeenCalledTimes(1)
    expect(h.mocks.cancelSession.mock.calls[0]![0]).toBe('9001')
    expect(h.mocks.cancelSession.mock.calls[0]![1]).toMatch(/^[0-9a-f-]{36}$/)
    expect(storedKeys()).toEqual([])
    expect(side(page).get('.notice--ok').text()).toBe('已取消课次')
    // 卡片与这一行立刻换成服务端返回的状态；取消、结束入口随状态撤掉。
    const card = selectedCard(page)
    expect(statusBadge(card)).toBe('已取消')
    expect(buttonsOf(card)).toEqual([])
    expect(card.get('a.btn').attributes('href')).toBe('/admin/attendance/sessions/9001')
    expect(rowCells(page)[5]!.text()).toBe('已取消')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '4', '9001'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['sessionBookings'] })
    expect(h.mocks.listSessions).toHaveBeenCalledTimes(2)
    expect(h.mocks.getSessionByRequest).not.toHaveBeenCalled()
  })

  it('取消课次请求在途：入口暂停、不能换选课次，也不显示待核实面板；结果未知后才出现面板并自动按请求编号核实，「再查一次」只发 GET', async () => {
    const pending = deferred<CourseSessionView>()
    const cancelled = session({ status: 'cancelled' })
    const h = await mountPage({
      mocks: {
        cancelSession: vi.fn().mockReturnValue(pending.promise),
        // 自动核实先查不到（404），点「再查一次」才查到课次已取消。
        getSessionByRequest: vi.fn().mockRejectedValueOnce(byRequestMissing()).mockResolvedValue(cancelled),
        listSessions: vi.fn().mockResolvedValueOnce(LIST).mockResolvedValue(reply([cancelled, SECOND], 2, 1, 20)),
      },
    })
    const page = h.page
    await selectRow(page, 0)
    const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
    await confirmCancel(page)
    // 在途：原位置显示提交中的提示，两个入口暂停，课程名按钮也暂不可点；换选另一行不起作用。
    expect(h.mocks.cancelSession).toHaveBeenCalledTimes(1)
    expect(side(page).get('[role="status"]').text()).toBe('正在取消课次…')
    expect(buttonNamed(selectedCard(page), '结束课次').attributes('disabled')).toBeDefined()
    expect(buttonNamed(selectedCard(page), '取消课次').attributes('disabled')).toBeDefined()
    expect(page.findAll('.scheduling-row-button').every(button => button.attributes('disabled') !== undefined)).toBe(true)
    await selectRow(page, 1)
    expect(selectedCard(page).text()).toContain('9001')
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(fireBeforeUnload().defaultPrevented).toBe(true)

    // 结果未知（网络错误）：记录保留，面板出现在表单按钮下方；自动核实一次，查不到时面板只给「再查一次」与「去列表查看」。
    pending.reject(failure(null, '网络连接中断'))
    await flushPromises()
    const requestId = h.mocks.cancelSession.mock.calls[0]![1]
    expect(storedKeys()).toEqual([`gym.pending.4.cancel_session.${requestId}`])
    expect(h.mocks.getSessionByRequest).toHaveBeenCalledTimes(1)
    expect(h.mocks.getSessionByRequest).toHaveBeenCalledWith(requestId)
    const panel = formOf(page).get('.notice--warn')
    expect(panel.get('.notice__title').text()).toBe('取消课次结果待核实')
    expect(panel.text()).toContain('课次 9001，提交于 ')
    expect(panel.text()).toContain(PENDING_LEAD)
    expect(panel.text()).toContain(PENDING_MISSING)
    expect(panel.findAll('button').map(button => button.text())).toEqual(['再查一次', '去列表查看'])

    // 「再查一次」只发 GET：查到课次已取消后显示服务端记录，记录清除，缓存失效（含课次名单）。
    await buttonNamed(panel, '再查一次').trigger('click')
    await flushPromises()
    expect(h.mocks.cancelSession).toHaveBeenCalledTimes(1)
    expect(h.mocks.getSessionByRequest).toHaveBeenCalledTimes(2)
    expect(storedKeys()).toEqual([])
    expect(formOf(page).get('.notice--ok').text()).toBe('服务端记录：课次已取消。')
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(statusBadge(selectedCard(page))).toBe('已取消')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '4', '9001'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['sessionBookings'] })
    // 课次已取消：入口随状态撤掉，可以换选课次。
    expect(buttonsOf(selectedCard(page))).toEqual([])
    await selectRow(page, 1)
    expect(selectedCard(page).text()).toContain('9002')
  })

  it('取消课次被拒绝（409）：卡片下方说明后端原因，列表重新读取，记录清除', async () => {
    const h = await mountPage({
      mocks: { cancelSession: vi.fn().mockRejectedValue(failure(409, '课次已完成，不能取消', 'InvalidState')) },
    })
    const page = h.page
    await selectRow(page, 0)
    await confirmCancel(page)
    expect(h.mocks.cancelSession).toHaveBeenCalledTimes(1)
    expect(storedKeys()).toEqual([])
    const notice = side(page).get('.notice--err')
    expect(notice.get('.notice__title').text()).toBe('没有取消课次')
    expect(notice.text()).toContain('课次已完成，不能取消')
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(h.mocks.getSessionByRequest).not.toHaveBeenCalled()
    expect(h.mocks.listSessions).toHaveBeenCalledTimes(2)
    expect(buttonNamed(selectedCard(page), '取消课次').attributes('disabled')).toBeUndefined()
  })

  it('结束课次：确认对话框写明课次与结束后不能再预约或签到；确认后只发一次请求，卡片与这一行显示已完成、入口撤掉，列表与详情缓存失效', async () => {
    const completed = session({ status: 'completed' })
    const h = await mountPage({
      mocks: { listSessions: vi.fn().mockResolvedValueOnce(reply([PAST], 1, 1, 20)).mockResolvedValue(reply([completed], 1, 1, 20)) },
    })
    const page = h.page
    await selectRow(page, 0)
    const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
    await buttonNamed(selectedCard(page), '结束课次').trigger('click')
    await flushPromises()
    expect(h.mocks.completeSession).not.toHaveBeenCalled()
    expect(page.get('dialog .dialog__title').text()).toBe('结束课次')
    expect(page.get('dialog .dialog__message').text()).toBe('课次编号 9001，体态评估体验课，2020-01-05 10:00–11:00。结束后不能再预约或签到。')
    // 取消是主按钮；结束课次不按危险操作处理。
    expect(page.get('dialog .btn-primary').text()).toBe('不结束')
    expect(page.get('dialog').find('.btn-danger').exists()).toBe(false)
    await buttonNamed(page.get('dialog'), '确认结束').trigger('click')
    await flushPromises()

    expect(h.mocks.completeSession).toHaveBeenCalledTimes(1)
    expect(h.mocks.completeSession.mock.calls[0]![0]).toBe('9001')
    // 结束课次没有请求编号：不写记录。
    expect(storedKeys()).toEqual([])
    expect(page.find('dialog').exists()).toBe(false)
    expect(side(page).get('.notice--ok').text()).toBe('已结束课次')
    expect(statusBadge(selectedCard(page))).toBe('已完成')
    expect(buttonsOf(selectedCard(page))).toEqual([])
    expect(rowCells(page)[5]!.text()).toBe('已完成')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '4', '9001'] })
    // 结束课次不改动课次名单。
    expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ['sessionBookings'] })
    expect(h.mocks.listSessions).toHaveBeenCalledTimes(2)
    expect(h.mocks.getSession).not.toHaveBeenCalled()
  })

  it('结束课次被拒绝：显示后端说明；仍有学员没结算时附「去名单页结算」，其他原因不带入口', async () => {
    const h = await mountPage({
      mocks: {
        listSessions: vi.fn().mockResolvedValue(reply([PAST], 1, 1, 20)),
        completeSession: vi.fn()
          .mockRejectedValueOnce(failure(409, UNSETTLED, 'InvalidState'))
          .mockRejectedValueOnce(failure(409, '课次尚未下课，不能结束', 'InvalidState')),
      },
    })
    const page = h.page
    await selectRow(page, 0)
    const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
    await confirmComplete(page)
    let notice = side(page).get('.notice--err')
    expect(notice.get('.notice__title').text()).toBe('没有结束课次')
    expect(notice.text()).toContain(UNSETTLED)
    expect(notice.get('a.btn').text()).toBe('去名单页结算')
    expect(notice.get('a.btn').attributes('href')).toBe('/admin/attendance/sessions/9001')
    expect(invalidate).toHaveBeenCalledTimes(2)
    expect(storedKeys()).toEqual([])

    await confirmComplete(page)
    notice = side(page).get('.notice--err')
    expect(notice.text()).toContain('课次尚未下课，不能结束')
    expect(notice.find('a').exists()).toBe(false)
    expect(h.mocks.completeSession).toHaveBeenCalledTimes(2)
    // 课次还是已排课：入口留着。
    expect(buttonNamed(selectedCard(page), '结束课次').attributes('disabled')).toBeUndefined()
  })

  it('结束课次结果未知：面板出现在卡片下方并自动按课次编号查一次，入口暂停；「再查一次」只发 GET，「去列表查看」让列表重新拉取', async () => {
    const completed = session({ status: 'completed' })
    const h = await mountPage({
      mocks: {
        listSessions: vi.fn().mockResolvedValueOnce(reply([PAST], 1, 1, 20)).mockResolvedValue(reply([completed], 1, 1, 20)),
        completeSession: vi.fn().mockRejectedValue(failure(null, '网络连接中断')),
        getSession: vi.fn().mockRejectedValueOnce(failure(500, '服务暂时不可用。')).mockResolvedValue(completed),
      },
    })
    const page = h.page
    await selectRow(page, 0)
    await confirmComplete(page)
    // 整个流程只发过一次写请求；自动核实只发 GET。
    expect(h.mocks.completeSession).toHaveBeenCalledTimes(1)
    expect(h.mocks.getSession).toHaveBeenCalledTimes(1)
    expect(h.mocks.getSession.mock.calls[0]![0]).toBe('9001')
    expect(storedKeys()).toEqual([])
    const panel = side(page).get('.notice--warn')
    expect(panel.get('.notice__title').text()).toBe('结束课次结果待核实')
    expect(panel.text()).toContain('课次编号 9001，体态评估体验课，2020-01-05 10:00–11:00。提交于 ')
    expect(panel.text()).toContain(PENDING_LEAD)
    expect(panel.text()).toContain('暂时无法查询，请稍后再试。')
    expect(panel.findAll('button').map(button => button.text())).toEqual(['再查一次', '去列表查看'])
    expect(buttonNamed(selectedCard(page), '结束课次').attributes('disabled')).toBeDefined()
    expect(buttonNamed(selectedCard(page), '取消课次').attributes('disabled')).toBeDefined()

    // 「去列表查看」：只让列表重新拉取，面板留着。
    await buttonNamed(panel, '去列表查看').trigger('click')
    await flushPromises()
    expect(h.mocks.listSessions).toHaveBeenCalledTimes(2)
    expect(h.mocks.getSession).toHaveBeenCalledTimes(1)
    expect(side(page).find('.notice--warn').exists()).toBe(true)

    // 「再查一次」：查到课次已结束后显示服务端记录，入口随状态撤掉。
    await buttonNamed(side(page).get('.notice--warn'), '再查一次').trigger('click')
    await flushPromises()
    expect(h.mocks.getSession).toHaveBeenCalledTimes(2)
    expect(h.mocks.completeSession).toHaveBeenCalledTimes(1)
    expect(side(page).get('.notice--ok').text()).toBe('服务端记录：课次已结束。')
    expect(statusBadge(selectedCard(page))).toBe('已完成')
    expect(buttonsOf(selectedCard(page))).toEqual([])
  })

  it('结束课次的结果待核实时离开先确认：说明离开后不再核实、以列表为准；整页刷新也拦', async () => {
    const h = await mountPage({
      mocks: {
        listSessions: vi.fn().mockResolvedValue(reply([PAST], 1, 1, 20)),
        completeSession: vi.fn().mockRejectedValue(failure(null, '网络连接中断')),
        getSession: vi.fn().mockRejectedValue(failure(500, '服务暂时不可用。')),
      },
    })
    const page = h.page
    await selectRow(page, 0)
    await confirmComplete(page)
    expect(fireBeforeUnload().defaultPrevented).toBe(true)
    const staying = h.router.push('/admin/members')
    await flushPromises()
    expect(page.get('dialog').text()).toContain('离开排课管理？')
    expect(page.get('dialog').text()).toContain(COMPLETE_LEAVE)
    await answerDialog(page, staying, '留在这页')
    expect(h.router.currentRoute.value.path).toBe('/admin/sessions')
    // 结束课次没有记录可留：重新进入页面不会再核实这一笔。
    expect(storedKeys()).toEqual([])
  })

  it('进入页面时已有取消课次的待核实记录：自动核实一次；查到后清记录，显示「服务端记录：课次已取消。」并让列表、详情与课次名单缓存失效', async () => {
    const stored: PendingCommand = { requestId: REQUEST_ID, operation: 'cancel_session', input: { sessionId: '9001' }, savedAt: '2026-12-08T06:32:00.000Z' }
    // 自动核实从页面创建时就发出，结果由这里控制：返回前装上监视，才能看到核实成功后的缓存失效。
    const answer = deferred<CourseSessionView>()
    const h = await mountPage({ seed: [stored], mocks: { getSessionByRequest: vi.fn().mockReturnValue(answer.promise) } })
    const page = pageOf(h)
    const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
    expect(page.get('.notice--warn').text()).toContain('正在查询服务端记录…')

    answer.resolve(session({ status: 'cancelled' }))
    await flushPromises()
    expect(h.mocks.getSessionByRequest).toHaveBeenCalledTimes(1)
    expect(h.mocks.getSessionByRequest).toHaveBeenCalledWith(REQUEST_ID)
    expect(storedKeys()).toEqual([])
    expect(formOf(page).get('.notice--ok').text()).toBe('服务端记录：课次已取消。')
    expect(page.find('.notice--warn').exists()).toBe(false)
    // 列表重新拉取；详情与课次名单的缓存一并失效。没有重发过取消请求。
    expect(h.mocks.listSessions).toHaveBeenCalledTimes(2)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSessions'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['courseSession', '4', '9001'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['sessionBookings'] })
    expect(h.mocks.cancelSession).not.toHaveBeenCalled()
  })
})
