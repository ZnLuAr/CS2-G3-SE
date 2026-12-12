import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import AttendanceCoachListPage from '../../src/features/attendance/pages/AttendanceCoachListPage.vue'
import AttendanceAdminListPage from '../../src/features/attendance/pages/AttendanceAdminListPage.vue'
import { appContextKey } from '../../src/app/context'
import { courseSessionApiKey, createCourseSessionApi, type CourseSessionApi, type CourseSessionView } from '../../src/features/courses/sessions/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor, Page } from '../../src/shared/api/types'

// 单元测试固定在 UTC+8 运行（vitest.config.ts 的 test.env.TZ）。
const COACH: Actor = { accountId: '3', role: 'coach', memberId: null, coachId: '13' }
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }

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

function reply(items: CourseSessionView[], total = items.length, page = 1, pageSize = 20): Page<CourseSessionView> {
  return { items, total, page, pageSize }
}

function failure(status: number | null, message: string, errorType = 'NetworkError'): ApiError {
  return new ApiError({ message, action: 'continue', errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  listSessions: ReturnType<typeof vi.fn>
}

async function mountPage(
  page: typeof AttendanceCoachListPage | typeof AttendanceAdminListPage,
  url: string,
  actor: Actor,
  listSessions = vi.fn().mockResolvedValue(reply([session()])),
): Promise<Harness> {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/coach/attendance', component: page },
      { path: '/admin/attendance', component: page },
      { path: '/coach/sessions/:sessionId/attendees', component: { template: '<div>名单 {{ $route.params.sessionId }}</div>' } },
      { path: '/admin/attendance/sessions/:sessionId', component: { template: '<div>名单 {{ $route.params.sessionId }}</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  const wrapper = mount(page, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [courseSessionApiKey as symbol]: { listSessions, getSession: vi.fn() } as unknown as CourseSessionApi,
        // auth 是 Pinia store：实例上的 actor 是解包后的值，这里按同形状提供。
        [appContextKey as symbol]: { auth: { actor }, fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, listSessions }
}

const mountCoach = (url = '/coach/attendance', listSessions?: Parameters<typeof mountPage>[3]) =>
  mountPage(AttendanceCoachListPage, url, COACH, listSessions)
const mountAdmin = (url = '/admin/attendance', listSessions?: Parameters<typeof mountPage>[3]) =>
  mountPage(AttendanceAdminListPage, url, ADMIN, listSessions)

describe('到课列表页（教练，模拟响应）', () => {
  it('默认状态「全部」：请求不带 status，说明行与表格渲染', async () => {
    const { wrapper, listSessions } = await mountCoach('/coach/attendance')
    expect(listSessions).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(wrapper.text()).toContain('只显示本人授课的课次。')
    // 到课列表的默认状态视图是「全部」：与课表页（默认已排课）不同。
    expect(wrapper.findAll('.seg button').map(button => button.attributes('aria-pressed')))
      .toEqual(['true', 'false', 'false', 'false'])
    const cells = wrapper.findAll('tbody tr')[0]!.findAll('td')
    expect(cells[1]!.text()).toContain('体态评估体验课')
    // 教练态没有教练列：时间 / 课程 / 场地 / 名额 / 状态 / 操作共 6 列；操作列是学员名单链接。
    expect(cells.map(cell => cell.text())).not.toContain('李教练')
    expect(cells[3]!.text()).toBe('0 / 1')
    expect(cells[4]!.find('.badge').text()).toBe('已排课')
    expect(cells[5]!.get('a').text()).toBe('学员名单')
    expect(cells[5]!.get('a').attributes('href')).toBe('/coach/sessions/9001/attendees')
  })

  it('状态分段点击立即生效并写地址栏；点全部后请求不带 status', async () => {
    const { wrapper, router, listSessions } = await mountCoach('/coach/attendance')
    await wrapper.findAll('.seg button')[2]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ status: 'completed' })
    expect(listSessions).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, status: 'completed' }, expect.any(AbortSignal))
    expect(wrapper.get('.board__cell--filter .board__text').text()).toBe('状态：已完成')

    await wrapper.findAll('.seg button')[0]!.trigger('click')
    await flushPromises()
    // 「全部」是默认状态视图：写回地址栏时不带 status 参数（与请求同口径）。
    expect(router.currentRoute.value.query).toEqual({})
    expect(listSessions).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
  })

  it('日期筛选提交后写地址栏，请求带前含后不含窗口；页码回 1', async () => {
    const { wrapper, router, listSessions } = await mountCoach('/coach/attendance')
    await wrapper.get('#attendance-filter-start').setValue('2099-01-05')
    await wrapper.get('#attendance-filter-end').setValue('2099-01-06')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ start: '2099-01-05', end: '2099-01-06' })
    expect(listSessions).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, start: '2099-01-05', end: '2099-01-07' }, expect.any(AbortSignal))
    expect(wrapper.get('.board__cell--filter .board__text').text()).toBe('2099-01-05 至 2099-01-06')
  })

  it('起止都是 9999-12-31 的单日窗口不发请求并提示', async () => {
    const { wrapper, router, listSessions } = await mountCoach('/coach/attendance')
    await wrapper.get('#attendance-filter-start').setValue('9999-12-31')
    await wrapper.get('#attendance-filter-end').setValue('9999-12-31')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('起止日期不能都是 9999-12-31，请选更早的日期。')
    expect(router.currentRoute.value.query).toEqual({})
    expect(listSessions).toHaveBeenCalledTimes(1)
  })

  it('未筛选空与筛选无结果用不同文案，后者可清除筛选（草稿一并清掉）', async () => {
    const empty = await mountCoach('/coach/attendance', vi.fn().mockResolvedValue(reply([], 0)))
    expect(empty.wrapper.text()).toContain('课表里还没有课次')
    expect(empty.wrapper.text()).toContain('有排课时会显示在这里。')
    expect(empty.wrapper.find('.state button').exists()).toBe(false)

    const filtered = await mountCoach('/coach/attendance?status=completed', vi.fn().mockResolvedValue(reply([], 0)))
    expect(filtered.wrapper.text()).toContain('没有已完成的课次')
    expect(filtered.wrapper.text()).toContain('换个日期或状态再查，或清除筛选查看全部。')
    await filtered.wrapper.get('#attendance-filter-start').setValue('2099-01-05')
    await filtered.wrapper.get('.state button').trigger('click')
    await flushPromises()
    // 清除筛选后地址栏回到默认（状态是已写进地址栏的 completed，一并清掉），草稿清空。
    expect(filtered.router.currentRoute.value.query).toEqual({})
    expect((filtered.wrapper.get('#attendance-filter-start').element as HTMLInputElement).value).toBe('')
  })

  it('页码越界时回到第 1 页', async () => {
    const { wrapper, router, listSessions } = await mountCoach('/coach/attendance?page=9', vi.fn().mockResolvedValue(reply([], 40, 9, 20)))
    expect(listSessions).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(router.currentRoute.value.query).toEqual({})
    expect(wrapper.text()).toContain('课表里还没有课次')
    expect(listSessions).toHaveBeenCalledTimes(2)
  })

  it('首次加载失败显示替换式错误，重试后恢复', async () => {
    const listSessions = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(reply([session()]))
    const { wrapper } = await mountCoach('/coach/attendance', listSessions)
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('到课记录加载失败')
    expect(wrapper.find('tbody').exists()).toBe(false)
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
  })

  it('已有结果后的刷新失败保留表格并提示「到课记录刷新失败」', async () => {
    const listSessions = vi.fn()
      .mockResolvedValueOnce(reply([session()]))
      .mockRejectedValueOnce(failure(403, '当前账号不能查看到课列表。', 'PermissionDenied'))
      .mockResolvedValueOnce(reply([session()]))
    const { wrapper, queryClient } = await mountCoach('/coach/attendance', listSessions)
    await queryClient.refetchQueries({ queryKey: ['courseSessions'] })
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('到课记录刷新失败')
    expect(alert.text()).toContain('当前账号不能查看到课列表。')
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('响应体形状不对时按加载失败处理', async () => {
    const { wrapper } = await mountCoach('/coach/attendance', vi.fn().mockResolvedValue({ items: [{ id: '9001' }], total: 1, page: 1, pageSize: 20 }))
    // 到课列表复用课表域查询与校验，坏形状文案与课表页一致。
    expect(wrapper.get('[role="alert"]').text()).toContain('课次数据格式不正确，请稍后重试。')
  })
})

describe('到课列表页（管理员，模拟响应）', () => {
  it('加载文案是「到课管理」，显示教练列，名单链接指向管理员路径', async () => {
    const { wrapper } = await mountAdmin('/admin/attendance')
    expect(wrapper.findAll('thead th').map(th => th.text())).toEqual(['时间', '课程', '教练', '场地', '名额', '状态', '操作'])
    expect(wrapper.text()).not.toContain('只显示本人授课的课次。')
    const cells = wrapper.findAll('tbody tr')[0]!.findAll('td')
    expect(cells[2]!.text()).toBe('李教练')
    expect(cells[6]!.get('a').attributes('href')).toBe('/admin/attendance/sessions/9001')
    expect(wrapper.text()).toContain('时间按浏览器时区显示；日期筛选按门店营业时区计算。')
  })
})
