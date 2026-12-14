import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import CoachSchedulePage from '../../src/features/courses/sessions/pages/CoachSchedulePage.vue'
import MemberSchedulePage from '../../src/features/courses/sessions/pages/MemberSchedulePage.vue'
import { appContextKey } from '../../src/app/context'
import { courseSessionApiKey, type CourseSessionApi, type CourseSessionView } from '../../src/features/courses/sessions/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor } from '../../src/shared/api/types'

// 单元测试固定在 UTC+8 运行（vitest.config.ts 的 test.env.TZ）；课次放在 2099 年，与「会员只看未开始的课次」的页面含义一致。
const MEMBER: Actor = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const COACH: Actor = { accountId: '3', role: 'coach', memberId: null, coachId: '13' }

function session(overrides: Partial<CourseSessionView> = {}): CourseSessionView {
  return {
    id: '9001',
    course: { id: '21', name: '体态评估体验课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: '2026-11-21T06:30:00Z', updatedAt: '2026-11-21T06:30:00Z' },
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

function reply(items: CourseSessionView[], total = items.length, page = 1, pageSize = 20) {
  return { items, total, page, pageSize }
}

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  listSessions: ReturnType<typeof vi.fn>
}

async function mountPage(
  page: typeof MemberSchedulePage,
  url: string,
  actor: Actor,
  listSessions = vi.fn().mockResolvedValue(reply([session(), session({ id: '9002', courseName: '力量训练入门', coach: { id: '5', name: '王教练', isActive: true, createdAt: '2026-10-01T02:00:00Z', updatedAt: '2026-10-01T02:00:00Z' }, startsAt: '2099-01-06T06:00:00Z', endsAt: '2099-01-06T07:00:00Z', availableCount: 3 })])),
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/sessions', component: MemberSchedulePage },
      { path: '/sessions/:sessionId', component: { template: '<div>详情 {{ $route.params.sessionId }}</div>' } },
      { path: '/coach/sessions', component: CoachSchedulePage },
      { path: '/coach/sessions/:sessionId/attendees', component: { template: '<div>名单 {{ $route.params.sessionId }}</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  const wrapper = mount(page, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [courseSessionApiKey as symbol]: { listSessions, getSession: vi.fn() } as unknown as CourseSessionApi,
        // 列表页从应用上下文取当前账号放进查询键。
        [appContextKey as symbol]: { auth: { actor: ref(actor) }, fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, listSessions }
}

const mountMember = (url = '/sessions', listSessions?: Parameters<typeof mountPage>[3], queryClient?: Parameters<typeof mountPage>[4]) =>
  mountPage(MemberSchedulePage, url, MEMBER, listSessions, queryClient)
const mountCoach = (url = '/coach/sessions', listSessions?: Parameters<typeof mountPage>[3], queryClient?: Parameters<typeof mountPage>[4]) =>
  mountPage(CoachSchedulePage, url, COACH, listSessions, queryClient)

async function go(wrapper: VueWrapper, url: string): Promise<void> {
  await wrapper.vm.$router.replace(url)
  await flushPromises()
}

describe('课表页（会员，模拟响应）', () => {
  it('首次加载显示加载态，完成后渲染时间、课程、教练、场地、余位与状态', async () => {
    let resolve!: (value: ReturnType<typeof reply>) => void
    const pending = new Promise<ReturnType<typeof reply>>(done => { resolve = done })
    const listSessions = vi.fn().mockReturnValue(pending)
    const { wrapper } = await mountMember('/sessions', listSessions)
    expect(listSessions).toHaveBeenCalledWith({ page: 1, pageSize: 20, status: 'scheduled' }, expect.any(AbortSignal))
    expect(wrapper.get('[role="status"]').text()).toBe('正在加载课程安排…')

    resolve(reply([session()]))
    await flushPromises()
    expect(wrapper.find('.loading').exists()).toBe(false)
    const cells = wrapper.findAll('tbody tr')[0]!.findAll('td')
    // 2099-01-05T02:00:00Z 在浏览器时区（UTC+8）显示为 2099-01-05 10:00–11:00。
    expect(cells[0]!.text()).toContain('2099-01-05')
    expect(cells[0]!.text()).toContain('10:00–11:00')
    expect(cells[1]!.text()).toContain('体态评估体验课')
    expect(cells[2]!.text()).toContain('李教练')
    expect(cells[3]!.text()).toContain('私教室 B')
    expect(cells[4]!.text()).toBe('余 1')
    expect(cells[5]!.text()).toContain('已排课')
    // 页面不渲染内嵌对象的启用标记；教练名是按钮不是链接。
    expect(wrapper.text()).not.toContain('启用')
    expect(wrapper.text()).not.toContain('停用')
    expect(wrapper.get('tbody .session-coach-button').text()).toBe('李教练')
    expect(wrapper.get('.name').attributes('href')).toBe('/sessions/9001')
    // 会员课表整行可点：表格带 data--row-click 修饰类（共享规则据此给行手形光标）。
    expect(wrapper.get('table').classes()).toContain('data--row-click')
    expect(wrapper.text()).toContain('共 1 节课次')
    expect(wrapper.text()).toContain('时间按浏览器时区显示；日期筛选按门店营业时区计算。')
  })

  it('已满的课次显示已满徽标', async () => {
    const { wrapper } = await mountMember('/sessions', vi.fn().mockResolvedValue(reply([session({ availableCount: 0 })])))
    const cells = wrapper.findAll('tbody tr')[0]!.findAll('td')
    expect(cells[4]!.get('.badge').text()).toBe('已满')
  })

  it('日期筛选提交后写入地址栏，请求携带前含后不含的窗口', async () => {
    const { wrapper, router, listSessions } = await mountMember('/sessions')
    await wrapper.get('#session-filter-start').setValue('2099-01-05')
    await wrapper.get('#session-filter-end').setValue('2099-01-06')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ start: '2099-01-05', end: '2099-01-06' })
    expect(listSessions).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, status: 'scheduled', start: '2099-01-05', end: '2099-01-07' }, expect.any(AbortSignal))
    expect(wrapper.get('.board__cell--filter .board__text').text()).toBe('2099-01-05 至 2099-01-06')
  })

  it('只填一个日期或结束早于开始时不发请求并提示，输入保留', async () => {
    const { wrapper, router, listSessions } = await mountMember('/sessions')
    await wrapper.get('#session-filter-start').setValue('2099-01-05')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('请同时填写开始日期和结束日期。')
    expect(wrapper.get('#session-filter-start').attributes('aria-invalid')).toBe('true')
    expect(router.currentRoute.value.query).toEqual({})
    expect(listSessions).toHaveBeenCalledTimes(1)
    expect((wrapper.get('#session-filter-start').element as HTMLInputElement).value).toBe('2099-01-05')

    await wrapper.get('#session-filter-end').setValue('2099-01-04')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('结束日期不能早于开始日期。')
    expect(listSessions).toHaveBeenCalledTimes(1)
    expect((wrapper.get('#session-filter-end').element as HTMLInputElement).value).toBe('2099-01-04')

    // 改回合法日期后错误说明消失，可以提交。
    await wrapper.get('#session-filter-end').setValue('2099-01-06')
    expect(wrapper.find('.field__error').exists()).toBe(false)
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ start: '2099-01-05', end: '2099-01-06' })
  })

  it('起止日期都是 9999-12-31 时不发请求并提示，输入保留', async () => {
    const { wrapper, router, listSessions } = await mountMember('/sessions')
    await wrapper.get('#session-filter-start').setValue('9999-12-31')
    await wrapper.get('#session-filter-end').setValue('9999-12-31')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('起止日期不能都是 9999-12-31，请选更早的日期。')
    expect(wrapper.get('#session-filter-start').attributes('aria-invalid')).toBe('true')
    expect(router.currentRoute.value.query).toEqual({})
    expect(listSessions).toHaveBeenCalledTimes(1)
    expect((wrapper.get('#session-filter-start').element as HTMLInputElement).value).toBe('9999-12-31')

    // 改回普通日期后错误说明消失，多日范围到最大日期仍可提交（结束日期原样发送）。
    await wrapper.get('#session-filter-start').setValue('9999-12-30')
    expect(wrapper.find('.field__error').exists()).toBe(false)
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ start: '9999-12-30', end: '9999-12-31' })
    expect(listSessions).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, status: 'scheduled', start: '9999-12-30', end: '9999-12-31' }, expect.any(AbortSignal))
  })

  it('进入时从地址栏还原日期与页码', async () => {
    const { wrapper, listSessions } = await mountMember('/sessions?start=2099-01-05&end=2099-01-06&page=2&pageSize=50')
    expect((wrapper.get('#session-filter-start').element as HTMLInputElement).value).toBe('2099-01-05')
    expect((wrapper.get('#session-filter-end').element as HTMLInputElement).value).toBe('2099-01-06')
    expect(listSessions).toHaveBeenLastCalledWith({ page: 2, pageSize: 50, status: 'scheduled', start: '2099-01-05', end: '2099-01-07' }, expect.any(AbortSignal))
  })

  it('会员页忽略地址栏里的 status；合法的 coachId 写进请求，点教练名筛选并可通过标签移除', async () => {
    const scoped = await mountMember('/sessions?status=completed&coachId=99', vi.fn().mockResolvedValue(reply([], 0)))
    expect(scoped.listSessions).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, status: 'scheduled', coachId: '99' }, expect.any(AbortSignal))
    // 筛选的教练没有可约课次时，标签写不出教练名，用编号兜底；记分牌摘要写「教练：编号 99」，不出现「教练：教练 99」。
    expect(scoped.wrapper.get('.session-coach-tag').text()).toContain('99')
    expect(scoped.wrapper.text()).toContain('教练：编号 99')
    expect(scoped.wrapper.text()).not.toContain('教练：教练 99')

    const filtered = await mountMember('/sessions', vi.fn().mockResolvedValue(reply([session()], 1)))
    await filtered.wrapper.get('tbody .session-coach-button').trigger('click')
    await flushPromises()
    expect(filtered.router.currentRoute.value.query).toEqual({ coachId: '13' })
    expect(filtered.listSessions).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, status: 'scheduled', coachId: '13' }, expect.any(AbortSignal))
    expect(filtered.wrapper.get('.session-coach-tag').text()).toContain('教练：李教练')
    expect(filtered.wrapper.get('.session-coach-button').attributes('aria-label')).toBe('只看 李教练 的课次')

    // 移除标签：教练条件清掉，页码回 1。
    await filtered.wrapper.get('.session-coach-tag__remove').trigger('click')
    await flushPromises()
    expect(filtered.router.currentRoute.value.query).toEqual({})
    expect(filtered.listSessions).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, status: 'scheduled' }, expect.any(AbortSignal))
  })

  it('未筛选为空与筛选无结果用不同文案，后者可清除筛选', async () => {
    const empty = await mountMember('/sessions', vi.fn().mockResolvedValue(reply([], 0)))
    expect(empty.wrapper.text()).toContain('现在没有可约的课次')
    expect(empty.wrapper.text()).toContain('暂时没有未开始的课程，稍后再来看看。')
    expect(empty.wrapper.find('.state button').exists()).toBe(false)

    const filtered = await mountMember('/sessions?start=2099-01-05&end=2099-01-06', vi.fn().mockResolvedValue(reply([], 0)))
    expect(filtered.wrapper.text()).toContain('这个日期范围内没有课次')
    expect(filtered.wrapper.text()).toContain('换个日期再查，或清除筛选查看全部。')
    await filtered.wrapper.get('.state button').trigger('click')
    await flushPromises()
    expect(filtered.router.currentRoute.value.query).toEqual({})

    const coachOnly = await mountMember('/sessions?coachId=13', vi.fn().mockResolvedValue(reply([], 0)))
    expect(coachOnly.wrapper.text()).toContain('这位教练暂时没有可约的课次')
    expect(coachOnly.wrapper.get('.state button').text()).toBe('清除筛选')
  })

  it('只按教练筛选的空结果里点清除筛选，输入框里的日期草稿一并清掉', async () => {
    const { wrapper, router, listSessions } = await mountMember('/sessions?coachId=13', vi.fn().mockResolvedValue(reply([], 0)))
    await wrapper.get('#session-filter-start').setValue('2099-01-05')
    await wrapper.get('#session-filter-end').setValue('2099-01-06')
    // 地址栏的日期本来是空：点空状态的「清除筛选」后，未提交的草稿也要清空，否则再点「查询」会把旧日期重新套上。
    await wrapper.get('.state button').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect((wrapper.get('#session-filter-start').element as HTMLInputElement).value).toBe('')
    expect((wrapper.get('#session-filter-end').element as HTMLInputElement).value).toBe('')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect(listSessions).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, status: 'scheduled' }, expect.any(AbortSignal))
  })

  it('页码超出范围时回到第 1 页', async () => {
    const { wrapper, router, listSessions } = await mountMember('/sessions?page=9', vi.fn().mockResolvedValue(reply([], 40, 9, 20)))
    expect(listSessions).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, status: 'scheduled' }, expect.any(AbortSignal))
    expect(router.currentRoute.value.query).toEqual({})
    // 回到第 1 页后按未筛选的空课表下结论，不再停在越界的空页上。
    expect(wrapper.text()).toContain('现在没有可约的课次')
    expect(listSessions).toHaveBeenCalledTimes(2)
  })

  it('首次加载失败显示替换式错误，重试后恢复', async () => {
    const listSessions = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(reply([session()]))
    const { wrapper } = await mountMember('/sessions', listSessions)
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('课程安排加载失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    expect(wrapper.find('tbody').exists()).toBe(false)
    expect(wrapper.find('.board').exists()).toBe(false)

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
  })

  it('已有结果后的刷新失败保留表格并提示', async () => {
    const listSessions = vi.fn()
      .mockResolvedValueOnce(reply([session()]))
      .mockRejectedValueOnce(failure(403, '当前角色不能查询课表', 'PermissionDenied'))
      .mockResolvedValueOnce(reply([session()]))
    const { wrapper, queryClient } = await mountMember('/sessions', listSessions)
    await queryClient.refetchQueries({ queryKey: ['courseSessions'] })
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('课程安排刷新失败')
    expect(alert.text()).toContain('当前角色不能查询课表')
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('翻页期间保留上一页，不显示空状态，记分牌不显示旧总数', async () => {
    let resolve!: (value: ReturnType<typeof reply>) => void
    const pending = new Promise<ReturnType<typeof reply>>(done => { resolve = done })
    const listSessions = vi.fn()
      .mockResolvedValueOnce(reply([session()], 40))
      .mockReturnValueOnce(pending)
    const { wrapper } = await mountMember('/sessions', listSessions)
    expect(wrapper.get('.board__big').text()).toBe('40')

    await go(wrapper, '/sessions?page=2')
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
    expect(wrapper.find('.state').exists()).toBe(false)
    expect(wrapper.get('.updating').text()).toBe('正在更新…')
    expect(wrapper.findAll('.board .skeleton')).toHaveLength(2)
    expect(wrapper.find('.board__big').exists()).toBe(false)
    expect(listSessions).toHaveBeenLastCalledWith({ page: 2, pageSize: 20, status: 'scheduled' }, expect.any(AbortSignal))

    resolve(reply([session({ id: '9003' })], 40, 2, 20))
    await flushPromises()
    expect(wrapper.get('.board__big').text()).toBe('40')
    expect(wrapper.find('.updating').exists()).toBe(false)
  })

  it('翻页请求失败时按加载失败整页替换，重试后出现第二页', async () => {
    const listSessions = vi.fn()
      .mockResolvedValueOnce(reply([session()], 40))
      .mockRejectedValueOnce(failure(500, '数据库暂时不可用。', 'StorageError'))
      .mockResolvedValueOnce(reply([session({ id: '9003' })], 40, 2, 20))
    const { wrapper } = await mountMember('/sessions', listSessions)
    await go(wrapper, '/sessions?page=2')
    // 失败的查询不带占位数据（与会员列表页一致）：翻页失败按「加载失败」替换整页。
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('课程安排加载失败')
    expect(alert.text()).toContain('数据库暂时不可用。')
    expect(wrapper.find('tbody').exists()).toBe(false)

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.get('tbody .name').attributes('href')).toBe('/sessions/9003')
  })

  it('点行或课程名进入课次详情', async () => {
    const { wrapper, router } = await mountMember('/sessions')
    await wrapper.get('tbody tr').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/sessions/9001')
  })

  it('筛选条的日期输入有可见标签', async () => {
    const { wrapper } = await mountMember('/sessions')
    const labels = wrapper.findAll('.session-filters .field__label').map(label => label.text())
    expect(labels).toEqual(['开始日期', '结束日期'])
    expect(wrapper.get('#session-filter-start').element.getAttribute('id')).toBe('session-filter-start')
    expect(wrapper.find('label[for="session-filter-start"]').exists()).toBe(true)
    expect(wrapper.find('label[for="session-filter-end"]').exists()).toBe(true)
  })

  it('响应体形状不对时按加载失败处理', async () => {
    const { wrapper } = await mountMember('/sessions', vi.fn().mockResolvedValue({ items: [{ id: '9001' }], total: 1, page: 1, pageSize: 20 }))
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('课程安排加载失败')
    expect(alert.text()).toContain('课次数据格式不正确，请稍后重试。')
    expect(wrapper.find('tbody').exists()).toBe(false)
  })
})

describe('教练课表页（模拟响应）', () => {
  const COACH_ROWS = [
    session({ id: '9101', courseName: '体态评估体验课', startsAt: '2099-01-05T02:00:00Z', endsAt: '2099-01-05T03:00:00Z' }),
    session({ id: '9102', courseName: '力量训练入门', status: 'completed', occupiedCount: 1, availableCount: 0, startsAt: '2026-11-05T02:00:00Z', endsAt: '2026-11-05T03:00:00Z' }),
    session({ id: '9103', courseName: '拉伸放松', status: 'cancelled', startsAt: '2026-11-06T02:00:00Z', endsAt: '2026-11-06T03:00:00Z' }),
  ]

  it('教练课表有状态分段与范围说明，请求带 status 不带 coachId', async () => {
    const { wrapper, listSessions } = await mountCoach('/coach/sessions')
    expect(listSessions).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, status: 'scheduled' }, expect.any(AbortSignal))
    expect(wrapper.text()).toContain('只显示本人授课的课次。')
    expect(wrapper.findAll('.seg button').map(button => [button.text(), button.attributes('aria-pressed')]))
      .toEqual([['全部', 'false'], ['已排课', 'true'], ['已完成', 'false'], ['已取消', 'false']])
    // 地址栏里的 coachId 被忽略：教练按可见范围只能看本人课表。
    const ignored = await mountCoach('/coach/sessions?coachId=99')
    expect(ignored.listSessions).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, status: 'scheduled' }, expect.any(AbortSignal))
  })

  it('教练课表的行不可点击，课程名是学员名单链接，教练列不存在', async () => {
    const { wrapper, router } = await mountCoach('/coach/sessions', vi.fn().mockResolvedValue(reply(COACH_ROWS)))
    const headers = wrapper.findAll('thead th').map(th => th.text())
    expect(headers).toEqual(['时间', '课程', '场地', '名额', '状态'])
    // 课程名是指向学员名单的链接（入口已在到课单元接入），行本身仍不可点。
    expect(wrapper.get('tbody .name').attributes('href')).toBe('/coach/sessions/9101/attendees')
    expect(wrapper.find('tbody .session-coach-button').exists()).toBe(false)
    await wrapper.get('tbody tr').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/coach/sessions')
    expect(wrapper.get('table').classes()).toContain('session-table--static')
    // 行不可点是共享规则的默认：教练表不带 data--row-click 修饰类。
    expect(wrapper.get('table').classes()).not.toContain('data--row-click')
  })

  it('教练课表显示名额与三种状态徽标', async () => {
    const { wrapper } = await mountCoach('/coach/sessions?status=all', vi.fn().mockResolvedValue(reply(COACH_ROWS)))
    const rows = wrapper.findAll('tbody tr')
    expect(rows[0]!.findAll('td')[3]!.text()).toBe('0 / 1')
    expect(rows[1]!.findAll('td')[3]!.text()).toBe('1 / 1')
    const badges = wrapper.findAll('tbody .badge').map(badge => badge.text())
    expect(badges).toEqual(['已排课', '已完成', '已取消'])
    expect(rows[2]!.find('.badge')!.classes()).toContain('badge-off')
  })

  it('没有日期时的空课表按状态视图给不同文案，不带清除筛选', async () => {
    const cases: ReadonlyArray<[string, string, string]> = [
      ['/coach/sessions', '现在没有已排课的课次', '有新的排课时会显示在这里。'],
      ['/coach/sessions?status=completed', '没有已完成的课次', '完成的课次会显示在这里。'],
      ['/coach/sessions?status=cancelled', '没有已取消的课次', '被取消的课次会显示在这里。'],
      ['/coach/sessions?status=all', '课表里还没有课次', '有排课时会显示在这里。'],
    ]
    for (const [url, title, message] of cases) {
      const { wrapper } = await mountCoach(url, vi.fn().mockResolvedValue(reply([], 0)))
      expect(wrapper.text(), url).toContain(title)
      expect(wrapper.text(), url).toContain(message)
      expect(wrapper.find('.state button').exists(), url).toBe(false)
    }
  })

  it('默认只看已排课；点全部后地址栏写 status=all，请求不带 status', async () => {
    const { wrapper, router, listSessions } = await mountCoach('/coach/sessions')
    expect(router.currentRoute.value.query).toEqual({})
    await wrapper.findAll('.seg button')[0]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ status: 'all' })
    expect(listSessions).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(wrapper.get('.board__cell--filter .board__text').text()).toBe('状态：全部')

    await wrapper.findAll('.seg button')[2]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ status: 'completed' })
    expect(listSessions).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, status: 'completed' }, expect.any(AbortSignal))
  })

  it('日期与状态筛选共用：填日期后点查询，请求带前含后不含窗口与状态', async () => {
    const { wrapper, router, listSessions } = await mountCoach('/coach/sessions')
    await wrapper.get('#session-filter-start').setValue('2099-01-05')
    await wrapper.get('#session-filter-end').setValue('2099-01-06')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ start: '2099-01-05', end: '2099-01-06' })
    expect(listSessions).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, status: 'scheduled', start: '2099-01-05', end: '2099-01-07' }, expect.any(AbortSignal))
    // 筛选无结果的文案换状态版本。
    const none = await mountCoach('/coach/sessions?status=all&start=2099-01-05&end=2099-01-06', vi.fn().mockResolvedValue(reply([], 0)))
    expect(none.wrapper.text()).toContain('这个日期范围内没有课次')
    expect(none.wrapper.text()).toContain('换个日期或状态再查，或清除筛选查看全部。')
    await none.wrapper.get('.state button').trigger('click')
    await flushPromises()
    // 清除筛选只清日期，状态选择不变（这里状态是 all，清掉日期后仍是 all）。
    expect(none.router.currentRoute.value.query).toEqual({ status: 'all' })
  })
})
