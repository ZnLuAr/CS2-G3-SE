import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import FrontWaitlistPage from '../../src/features/reservations/waitlist/pages/FrontWaitlistPage.vue'
import { appContextKey } from '../../src/app/context'
import { pendingSpecs } from '../../src/app/pendingOperations'
import { createPendingCommandsStore, type PendingCommandsStore } from '../../src/shared/pendingCommands'
import { waitlistApiKey, type WaitlistApi, type WaitlistView } from '../../src/features/reservations/waitlist/api'
import { memberApiKey, type MemberApi, type MemberView } from '../../src/features/members/api'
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
  listMembers: ReturnType<typeof vi.fn>
  getMember: ReturnType<typeof vi.fn>
  listWaitlist: ReturnType<typeof vi.fn>
  getWaitlist: ReturnType<typeof vi.fn>
  joinWaitlist: ReturnType<typeof vi.fn>
  leaveWaitlist: ReturnType<typeof vi.fn>
  getWaitlistByRequest: ReturnType<typeof vi.fn>
  queryClient: QueryClient
}

/** 前台代操作不进全局待核实记录，用空壳店替身断言没有写入。 */
function emptyPendingStore(): PendingCommandsStore {
  return { records: ref({}), listFor: () => [], save: () => {}, remove: () => {} } as unknown as PendingCommandsStore
}

async function mountFront(options: {
  getMember?: ReturnType<typeof vi.fn>
  listWaitlist?: ReturnType<typeof vi.fn>
  joinWaitlist?: ReturnType<typeof vi.fn>
  leaveWaitlist?: ReturnType<typeof vi.fn>
  getWaitlist?: ReturnType<typeof vi.fn>
  getWaitlistByRequest?: ReturnType<typeof vi.fn>
  query?: Record<string, string>
} = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/front/waitlist', component: FrontWaitlistPage },
      { path: '/front/bookings', component: { template: '<div>预约办理</div>' } },
      { path: '/sessions/:sessionId', component: { template: '<div>课次详情</div>' } },
      { path: '/login', name: 'login', component: { template: '<div>登录</div>' } },
      { path: '/service-unavailable', name: 'unavailable', component: { template: '<div>服务暂时不可用</div>' } },
    ],
  })
  router.push({ path: '/front/waitlist', query: options.query })
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const memberApi = {
    listMembers: vi.fn().mockResolvedValue({ items: [MEMBER], total: 1, page: 1, pageSize: 10 }),
    getMember: options.getMember ?? vi.fn().mockResolvedValue(MEMBER),
  }
  const api = {
    listWaitlist: options.listWaitlist ?? vi.fn().mockResolvedValue(pageOf([entry()])),
    getWaitlist: options.getWaitlist ?? vi.fn().mockResolvedValue(entry()),
    getWaitlistSummary: vi.fn().mockResolvedValue({ sessionId: '9001', waitingCount: 3 }),
    joinWaitlist: options.joinWaitlist ?? vi.fn().mockResolvedValue(entry()),
    leaveWaitlist: options.leaveWaitlist ?? vi.fn().mockResolvedValue(entry({ status: 'cancelled', queuePosition: null })),
    getWaitlistByRequest: options.getWaitlistByRequest ?? vi.fn().mockRejectedValue(failure(404, '未找到', 'continue', 'NotFound')),
  }
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [waitlistApiKey as symbol]: api as unknown as WaitlistApi,
        [memberApiKey as symbol]: memberApi as unknown as MemberApi,
        [appContextKey as symbol]: {
          auth: reactive({ actor: RECEPTIONIST }), fatalMessage: ref<string | null>(null),
          pendingCommands: emptyPendingStore(), pendingSpecs,
        },
      },
    },
  })
  await flushPromises()
  return {
    page: wrapper.findComponent(FrontWaitlistPage), router,
    listMembers: memberApi.listMembers, getMember: memberApi.getMember,
    listWaitlist: api.listWaitlist, getWaitlist: api.getWaitlist,
    joinWaitlist: api.joinWaitlist, leaveWaitlist: api.leaveWaitlist,
    getWaitlistByRequest: api.getWaitlistByRequest,
    queryClient,
  }
}

/** 通过选人面板的编号提交选中会员。 */
async function selectMember(page: VueWrapper, memberId = '12'): Promise<void> {
  await page.get('#picker-member-id').setValue(memberId)
  await page.get('.member-picker form').trigger('submit')
  await flushPromises()
}

const dialogButton = (page: VueWrapper, text: string) =>
  page.get('dialog[open]').findAll('button').find(button => button.text() === text)!

beforeEach(() => sessionStorage.clear())

describe('候补办理页（模拟响应）', () => {
  it('未选会员时只有选人面板，右侧队列照常渲染；列表参数不带编号筛选', async () => {
    const { page, listWaitlist } = await mountFront()
    expect(listWaitlist.mock.calls[0]![0]).toEqual({ page: 1, pageSize: 20 })
    expect(page.get('.member-picker form').attributes('aria-label')).toBe('选择会员')
    expect(page.get('.member-picker__btns .btn-primary').text()).toBe('办理候补')
    const row = page.get('.waitlist-table tbody tr')
    expect(row.get('.c-member').text()).toBe('12')
    expect(row.findAll('button').map(button => button.text())).toEqual(['代退出'])
    expect(page.text()).toContain('为会员查询与办理候补。')
  })

  it('编号选中会员后显示上下文行与代候补表单，右栏队列跟随会员筛选；404 提示档案不存在', async () => {
    const ok = await mountFront()
    await selectMember(ok.page)
    const context = ok.page.get('.booking-context')
    expect(context.get('.num').text()).toBe('12')
    expect(context.text()).toContain('顾清言')
    expect(ok.page.find('form[aria-label="代候补"]').exists()).toBe(true)
    expect(ok.router.currentRoute.value.query).toMatchObject({ memberId: '12' })
    expect(ok.listWaitlist.mock.calls.at(-1)![0]).toMatchObject({ memberId: '12' })

    sessionStorage.clear()
    const missing = await mountFront({ getMember: vi.fn().mockRejectedValue(failure(404, '会员不存在', 'continue', 'NotFound')) })
    await selectMember(missing.page, '999')
    expect(missing.page.get('.notice--err').text()).toBe('会员档案不存在，请核对编号。')
    expect(missing.page.find('form[aria-label="代候补"]').exists()).toBe(false)
  })

  it('代候补：确认框正文带会员、课次、课包与课节说明，确认后发加入命令并失效缓存，成功后清空输入并提示当前位置', async () => {
    const { page, joinWaitlist, queryClient } = await mountFront()
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await selectMember(page)
    await page.get('#front-waitlist-session-id').setValue('9001')
    await page.get('#front-waitlist-package-id').setValue('34')
    await page.get('form[aria-label="代候补"]').trigger('submit')
    await flushPromises()
    const dialog = page.get('dialog[open]')
    expect(dialog.get('.dialog__title').text()).toBe('为会员加入候补？')
    expect(dialog.text()).toContain('会员 12')
    expect(dialog.text()).toContain('课次 9001')
    expect(dialog.text()).toContain('课包 34')
    expect(dialog.text()).toContain('候补期间不占用课包课节，转正为预约时才占用。')
    await dialogButton(page, '加入候补').trigger('click')
    await flushPromises()
    expect(joinWaitlist).toHaveBeenCalledTimes(1)
    expect(joinWaitlist.mock.calls[0]![0]).toEqual({ memberId: '12', sessionId: '9001', lessonPackageId: '34' })
    expect(joinWaitlist.mock.calls[0]![1]).toMatch(/^[0-9a-f-]{36}$/)
    expect(page.get('.notice--ok').text()).toBe('已加入候补，当前第 2 位。')
    expect((page.get('#front-waitlist-session-id').element as HTMLInputElement).value).toBe('')
    expect((page.get('#front-waitlist-package-id').element as HTMLInputElement).value).toBe('')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['waitlist'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['waitlistEntry', '3', '5001'] })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['sessionWaitlistSummary', '3', '9001'] })
  })

  it('表单校验：必填与编号格式在字段下提示，不发加入命令', async () => {
    const { page, joinWaitlist } = await mountFront()
    await selectMember(page)
    await page.get('form[aria-label="代候补"]').trigger('submit')
    await flushPromises()
    expect(page.get('#front-waitlist-session-id-error').text()).toBe('请填写课次编号。')
    expect(page.get('#front-waitlist-package-id-error').text()).toBe('请填写课包编号。')
    expect(joinWaitlist).not.toHaveBeenCalled()
  })

  it('409 SessionNotFull：收起对话框并提示去预约办理页；其余 409 的服务端文案显示在对话框内', async () => {
    const { page, joinWaitlist } = await mountFront({
      joinWaitlist: vi.fn().mockRejectedValue(failure(409, '该课次尚有空位，请直接预约', 'continue', 'SessionNotFull')),
    })
    await selectMember(page)
    await page.get('#front-waitlist-session-id').setValue('9001')
    await page.get('#front-waitlist-package-id').setValue('34')
    await page.get('form[aria-label="代候补"]').trigger('submit')
    await flushPromises()
    await dialogButton(page, '加入候补').trigger('click')
    await flushPromises()
    expect(joinWaitlist).toHaveBeenCalledTimes(1)
    expect(page.get('.notice--warn').text()).toContain('该课次尚有空位，请直接预约')
    expect(page.get('.notice--warn').text()).toContain('预约办理页')
    expect(page.find('dialog[open]').exists()).toBe(false)

    sessionStorage.clear()
    const conflict = await mountFront({
      joinWaitlist: vi.fn().mockRejectedValue(failure(409, '该会员已在候补队列中', 'continue', 'ConflictError')),
    })
    await selectMember(conflict.page)
    await conflict.page.get('#front-waitlist-session-id').setValue('9001')
    await conflict.page.get('#front-waitlist-package-id').setValue('34')
    await conflict.page.get('form[aria-label="代候补"]').trigger('submit')
    await flushPromises()
    await dialogButton(conflict.page, '加入候补').trigger('click')
    await flushPromises()
    expect(conflict.page.get('dialog[open]').get('.notice--err').text()).toBe('该会员已在候补队列中')
  })

  it('409 但错误类型不是 SessionNotFull（文案恰好含「尚有空位」）按普通拒绝显示在对话框内，不收起也不引导去预约', async () => {
    const { page, joinWaitlist } = await mountFront({
      joinWaitlist: vi.fn().mockRejectedValue(failure(409, '该课次尚有空位，请直接预约', 'continue', 'InvalidState')),
    })
    await selectMember(page)
    await page.get('#front-waitlist-session-id').setValue('9001')
    await page.get('#front-waitlist-package-id').setValue('34')
    await page.get('form[aria-label="代候补"]').trigger('submit')
    await flushPromises()
    await dialogButton(page, '加入候补').trigger('click')
    await flushPromises()
    expect(joinWaitlist).toHaveBeenCalledTimes(1)
    expect(page.get('dialog[open]').get('.notice--err').text()).toBe('该课次尚有空位，请直接预约')
    expect(page.find('.notice--warn').exists()).toBe(false)
  })

  it('加入结果未知：整个流程只发一次加入命令，内联面板按请求编号核实；404 时停在未确认，再查一次只发 GET；查到给结论', async () => {
    const joinWaitlist = vi.fn().mockRejectedValue(new TypeError('adapter crashed'))
    const getWaitlistByRequest = vi.fn().mockRejectedValue(failure(404, '没有对应的候补结果', 'continue', 'NotFound'))
    const { page } = await mountFront({ joinWaitlist, getWaitlistByRequest })
    await selectMember(page)
    await page.get('#front-waitlist-session-id').setValue('9001')
    await page.get('#front-waitlist-package-id').setValue('34')
    await page.get('form[aria-label="代候补"]').trigger('submit')
    await flushPromises()
    await dialogButton(page, '加入候补').trigger('click')
    await flushPromises()
    await flushPromises()
    expect(joinWaitlist).toHaveBeenCalledTimes(1)
    const requestId = joinWaitlist.mock.calls[0]![1] as string
    expect(getWaitlistByRequest).toHaveBeenCalledTimes(1)
    expect(getWaitlistByRequest.mock.calls[0]![0]).toBe(requestId)
    const panel = page.get('.notice--warn')
    expect(panel.text()).toContain('候补结果待核实')
    expect(panel.text()).toContain('还没有查到这次提交的结果')
    // 面板动作只有查询与去队列查看，没有重发加入的入口。
    expect(panel.findAll('button').map(button => button.text())).toEqual(['再查一次', '去队列查看'])
    expect(page.find('dialog[open]').exists()).toBe(false)

    await panel.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    expect(getWaitlistByRequest).toHaveBeenCalledTimes(2)
    expect(joinWaitlist).toHaveBeenCalledTimes(1)

    sessionStorage.clear()
    const settled = await mountFront({
      joinWaitlist: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify')),
      getWaitlistByRequest: vi.fn().mockResolvedValue(entry()),
    })
    await selectMember(settled.page)
    await settled.page.get('#front-waitlist-session-id').setValue('9001')
    await settled.page.get('#front-waitlist-package-id').setValue('34')
    await settled.page.get('form[aria-label="代候补"]').trigger('submit')
    await flushPromises()
    await dialogButton(settled.page, '加入候补').trigger('click')
    await flushPromises()
    await flushPromises()
    expect(settled.page.get('.notice--ok').text()).toBe('服务端记录：已加入候补，当前第 2 位。')
    expect(settled.page.find('.notice--warn').exists()).toBe(false)
  })

  it('右栏筛选：编号与状态写地址栏并按新条件重查；清除筛选恢复默认', async () => {
    const { page, router, listWaitlist } = await mountFront()
    await page.get('#waitlist-filter-member').setValue('12')
    await page.get('#waitlist-filter-session').setValue('9001')
    await page.get('form.booking-filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ memberId: '12', sessionId: '9001' })
    expect(listWaitlist.mock.calls.at(-1)![0]).toMatchObject({ memberId: '12', sessionId: '9001' })

    await page.findAll('.seg button').find(button => button.text() === '排队中')!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ status: 'waiting' })
    expect(listWaitlist.mock.calls.at(-1)![0]).toMatchObject({ status: 'waiting' })

    await page.findAll('button').find(button => button.text() === '清除筛选')!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect(listWaitlist.mock.calls.at(-1)![0]).toEqual({ page: 1, pageSize: 20 })
  })

  it('代退出：确认后发退出命令并失效缓存；结果未知时只发一次退出，按候补编号重读，仍在队列只陈述结论', async () => {
    const { page, leaveWaitlist, queryClient } = await mountFront()
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.get('.waitlist-table tbody tr').get('button').trigger('click')
    const dialog = page.get('dialog[open]')
    expect(dialog.get('.dialog__title').text()).toBe('退出候补？')
    expect(dialog.text()).toContain('会员 12')
    expect(dialog.text()).toContain('退出后释放候补位置，重新加入将排到队尾。')
    await dialog.findAll('button').find(button => button.text() === '代退出')!.trigger('click')
    await flushPromises()
    expect(leaveWaitlist).toHaveBeenCalledTimes(1)
    expect(leaveWaitlist.mock.calls[0]![0]).toBe('5001')
    expect(page.get('.notice--ok').text()).toBe('已退出候补。')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['waitlist'] })

    sessionStorage.clear()
    const unknown = await mountFront({
      leaveWaitlist: vi.fn().mockRejectedValue(new TypeError('adapter crashed')),
      getWaitlist: vi.fn().mockResolvedValue(entry()),
    })
    await unknown.page.get('.waitlist-table tbody tr').get('button').trigger('click')
    await unknown.page.get('dialog[open]').findAll('button').find(button => button.text() === '代退出')!.trigger('click')
    await flushPromises()
    await flushPromises()
    expect(unknown.page.get('.notice--warn').text()).toContain('退出结果待核实')
    expect(unknown.page.get('.notice--warn').text()).toContain('这条候补仍在队列中')
    expect(unknown.leaveWaitlist).toHaveBeenCalledTimes(1)
    expect(unknown.getWaitlist).toHaveBeenCalledTimes(1)
    expect(unknown.getWaitlist.mock.calls[0]![0]).toBe('5001')
  })

  it('转正行的动作是查看关联预约（前台预约页链接），退出与关闭没有动作', async () => {
    const rows = [
      entry({ id: '5002', status: 'promoted', bookingId: '501', queuePosition: null }),
      entry({ id: '5003', status: 'closed', closedAt: '2026-12-08T11:00:00Z', queuePosition: null }),
    ]
    const { page } = await mountFront({ listWaitlist: vi.fn().mockResolvedValue(pageOf(rows)) })
    const elements = page.findAll('.waitlist-table tbody tr')
    expect(elements[0]!.get('a.btn-secondary').attributes('href')).toBe('/front/bookings')
    expect(elements[0]!.get('a.btn-secondary').text()).toContain('501')
    expect(elements[1]!.find('button').exists()).toBe(false)
  })

  it('前台模式下课次编号渲染为纯文本不是链接（课次详情页只允许会员进入）', async () => {
    const { page } = await mountFront()
    const cell = page.get('.waitlist-table tbody .c-session')
    expect(cell.text()).toBe('课次 9001')
    expect(cell.find('a').exists()).toBe(false)
  })

  it('选会员的资料在途时离开：离开确认先拦（资料在途也算没办完的事），确认放弃后卸载，迟到的返回不改写地址栏', async () => {
    let resolveMember: (view: MemberView) => void = () => {}
    const getMember = vi.fn().mockImplementation(() => new Promise<MemberView>((resolve) => { resolveMember = resolve }))
    const harness = await mountFront({ getMember })
    await harness.page.get('#picker-member-id').setValue('12')
    await harness.page.get('.member-picker form').trigger('submit')
    // 资料查询在途计入离开确认：站内离开先弹对话框，点「放弃」才放行。
    const leaving = harness.router.push('/front/bookings')
    await flushPromises()
    expect(harness.router.currentRoute.value.path).toBe('/front/waitlist')
    const dialog = harness.page.get('dialog[open]')
    expect(dialog.get('.dialog__title').text()).toBe('放弃已填写的内容？')
    expect(dialog.get('.dialog__message').text()).toBe('返回后未提交的代候补内容与待核实的记录会丢失。')
    await dialogButton(harness.page, '放弃').trigger('click')
    await leaving
    await flushPromises()
    expect(harness.router.currentRoute.value.path).toBe('/front/bookings')
    expect(harness.page.exists()).toBe(false)
    const replace = vi.spyOn(harness.router, 'replace')
    const push = vi.spyOn(harness.router, 'push')
    resolveMember(MEMBER)
    await flushPromises()
    expect(replace).not.toHaveBeenCalled()
    expect(push).not.toHaveBeenCalled()
    expect(harness.router.currentRoute.value.path).toBe('/front/bookings')
    expect(harness.router.currentRoute.value.query).toEqual({})
  })

  it('资料查询在途时改选另一名会员：迟到的旧结果不覆盖新选择', async () => {
    const deferred: Array<(view: MemberView) => void> = []
    const getMember = vi.fn().mockImplementation(() => new Promise<MemberView>((resolve) => { deferred.push(resolve) }))
    const other: MemberView = { ...MEMBER, id: '13', name: '沈静仪' }
    const { page, router, listWaitlist } = await mountFront({ getMember })
    await page.get('#picker-member-id').setValue('12')
    await page.get('.member-picker form').trigger('submit')
    // 第一次查询还没回来就改选另一名会员：选人面板还在，可以再提交。
    await page.get('#picker-member-id').setValue('13')
    await page.get('.member-picker form').trigger('submit')
    expect(getMember).toHaveBeenCalledTimes(2)
    deferred[0]!(MEMBER)
    await flushPromises()
    // 旧选择的迟到返回被丢弃：地址栏与上下文都不落会员 12，右栏也不按会员 12 重查。
    expect(router.currentRoute.value.query).toEqual({})
    expect(page.find('.booking-context').exists()).toBe(false)
    expect(listWaitlist).toHaveBeenCalledTimes(1)
    expect(listWaitlist.mock.calls.at(-1)![0]).toEqual({ page: 1, pageSize: 20 })
    deferred[1]!(other)
    await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ memberId: '13' })
    const context = page.get('.booking-context')
    expect(context.get('.num').text()).toBe('13')
    expect(context.text()).toContain('沈静仪')
  })
})
