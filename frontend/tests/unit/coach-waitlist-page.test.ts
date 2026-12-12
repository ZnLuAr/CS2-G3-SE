import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createPinia } from 'pinia'
import CoachWaitlistPage from '../../src/features/reservations/waitlist/pages/CoachWaitlistPage.vue'
import { appContextKey } from '../../src/app/context'
import { pendingSpecs } from '../../src/app/pendingOperations'
import { createPendingCommandsStore } from '../../src/shared/pendingCommands'
import { courseSessionApiKey, type CourseSessionApi, type CourseSessionView } from '../../src/features/courses/sessions/api'
import { waitlistApiKey, type WaitlistApi } from '../../src/features/reservations/waitlist/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor } from '../../src/shared/api/types'

const COACH: Actor = { accountId: '7', role: 'coach', memberId: null, coachId: '13' }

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
    occupiedCount: 1,
    availableCount: 0,
    status: 'scheduled',
    createdAt: '2026-11-21T06:30:00Z',
    updatedAt: '2026-11-21T06:30:00Z',
    ...overrides,
  }
}

interface Harness {
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  listSessions: ReturnType<typeof vi.fn>
  getWaitlistSummary: ReturnType<typeof vi.fn>
}

async function mountCoachWaitlist(options: {
  listSessions?: ReturnType<typeof vi.fn>
  getWaitlistSummary?: ReturnType<typeof vi.fn>
  query?: Record<string, string>
} = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/coach/waitlist', component: CoachWaitlistPage }],
  })
  router.push({ path: '/coach/waitlist', query: options.query })
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const pendingCommands = createPendingCommandsStore({ storage: sessionStorage, specs: pendingSpecs })(createPinia())
  const sessionApi = {
    listSessions: options.listSessions ?? vi.fn().mockResolvedValue({ items: [session()], total: 1, page: 1, pageSize: 20 }),
  }
  const waitlistApi = {
    listWaitlist: vi.fn(),
    getWaitlist: vi.fn(),
    getWaitlistSummary: options.getWaitlistSummary ?? vi.fn().mockResolvedValue({ sessionId: '9001', waitingCount: 3 }),
    joinWaitlist: vi.fn(),
    leaveWaitlist: vi.fn(),
    getWaitlistByRequest: vi.fn(),
  }
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [courseSessionApiKey as symbol]: sessionApi as unknown as CourseSessionApi,
        [waitlistApiKey as symbol]: waitlistApi as unknown as WaitlistApi,
        [appContextKey as symbol]: {
          auth: reactive({ actor: COACH }), fatalMessage: ref<string | null>(null), pendingCommands, pendingSpecs,
        },
      },
    },
  })
  await flushPromises()
  await flushPromises()
  return {
    page: wrapper.findComponent(CoachWaitlistPage), router,
    listSessions: sessionApi.listSessions, getWaitlistSummary: waitlistApi.getWaitlistSummary,
  }
}

beforeEach(() => sessionStorage.clear())

describe('课次候补人数页（模拟响应）', () => {
  it('教练默认查已排课的本人课次，逐课次取候补人数：名额、人数与状态渲染在行内', async () => {
    const { page, listSessions, getWaitlistSummary } = await mountCoachWaitlist()
    expect(listSessions.mock.calls[0]![0]).toEqual({ page: 1, pageSize: 20, status: 'scheduled' })
    expect(getWaitlistSummary).toHaveBeenCalledTimes(1)
    expect(getWaitlistSummary.mock.calls[0]![0]).toBe('9001')
    const row = page.get('.waitlist-summary-table tbody tr')
    expect(row.get('.c-seats').text()).toBe('1 / 1')
    expect(row.get('.c-count').text()).toBe('3')
    expect(row.get('.c-status .badge').text()).toBe('已排课')
    expect(page.text()).toContain('只显示本人授课的课次')
  })

  it('人数是辅助信息：单行查询失败或形状不对显示「—」，表格与人数之外的列不受影响', async () => {
    const broken = vi.fn()
      .mockResolvedValueOnce({ sessionId: '9001', waitingCount: 3 })
      .mockRejectedValueOnce(new Error('gone'))
    const { page, getWaitlistSummary } = await mountCoachWaitlist({
      listSessions: vi.fn().mockResolvedValue({
        items: [session(), session({ id: '9002', startsAt: '2099-01-06T02:00:00Z', endsAt: '2099-01-06T03:00:00Z' })],
        total: 2, page: 1, pageSize: 20,
      }),
      getWaitlistSummary: broken,
    })
    expect(getWaitlistSummary).toHaveBeenCalledTimes(2)
    const rows = page.findAll('.waitlist-summary-table tbody tr')
    expect(rows[0]!.get('.c-count').text()).toBe('3')
    expect(rows[1]!.get('.c-count').text()).toContain('—')
    expect(page.find('[role="alert"]').exists()).toBe(false)

    sessionStorage.clear()
    const shaped = await mountCoachWaitlist({
      getWaitlistSummary: vi.fn().mockResolvedValue({ sessionId: '9001', waitingCount: -1 }),
    })
    expect(shaped.page.get('.waitlist-summary-table tbody tr').get('.c-count').text()).toContain('—')
  })

  it('翻页到新一页的课次后按新页的课次编号再取人数', async () => {
    const { page, getWaitlistSummary } = await mountCoachWaitlist({
      // total 给到 21 才有第 2 页：每页 20 条时「下一页」在总数不足时是禁用的。
      listSessions: vi.fn()
        .mockResolvedValueOnce({ items: [session()], total: 21, page: 1, pageSize: 20 })
        .mockResolvedValueOnce({ items: [session({ id: '9003' })], total: 21, page: 2, pageSize: 20 }),
    })
    expect(getWaitlistSummary.mock.calls[0]![0]).toBe('9001')
    await page.findAll('.pages button').find(button => button.text() === '下一页')!.trigger('click')
    // 翻页链路有多跳异步：地址栏 → 课次列表重查 → 数据落定 → 人数查询数组重建，多刷两轮。
    await flushPromises()
    await flushPromises()
    await flushPromises()
    await flushPromises()
    expect(getWaitlistSummary.mock.calls.at(-1)![0]).toBe('9003')
  })

  it('状态分段点击立即写地址栏并按新条件重查；这是纯查询页，没有主按钮', async () => {
    const { page, router, listSessions } = await mountCoachWaitlist()
    await page.findAll('.seg button').find(button => button.text() === '全部')!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ status: 'all' })
    expect(listSessions.mock.calls.at(-1)![0]).toEqual({ page: 1, pageSize: 20 })

    expect(page.find('.btn-primary').exists()).toBe(false)
    expect(page.findAll('button').map(button => button.text())).not.toContain('加入候补')
  })

  it('首次加载失败显示替换式错误态与服务端文案，重试成功后回到表格', async () => {
    const listSessions = vi.fn()
      .mockRejectedValueOnce(new ApiError({ message: '服务维护中', action: 'continue', errorType: 'HttpError', requestId: null, recordId: null }, 500))
      .mockResolvedValueOnce({ items: [session()], total: 1, page: 1, pageSize: 20 })
    const { page } = await mountCoachWaitlist({ listSessions })
    const alert = page.get('[role="alert"]')
    expect(alert.text()).toContain('课次加载失败')
    expect(alert.text()).toContain('服务维护中')
    // 首次加载就失败没有可保留的结果：表格撤掉，换成错误态。
    expect(page.find('.waitlist-summary-table').exists()).toBe(false)
    await alert.get('button').trigger('click')
    await flushPromises()
    await flushPromises()
    expect(listSessions).toHaveBeenCalledTimes(2)
    expect(page.find('.waitlist-summary-table').exists()).toBe(true)
  })

  it('空状态分支：日期筛选无结果按日期范围给说法，状态分支按所选状态给说法', async () => {
    const empty = { items: [], total: 0, page: 1, pageSize: 20 }
    const filtered = await mountCoachWaitlist({
      query: { start: '2099-02-01', end: '2099-02-28' },
      listSessions: vi.fn().mockResolvedValue(empty),
    })
    // 结束日期加一天后含 2 月 28 日当天。
    expect(filtered.listSessions.mock.calls[0]![0]).toMatchObject({ start: '2099-02-01', end: '2099-03-01' })
    const state = filtered.page.get('.state--empty')
    expect(state.text()).toContain('这个日期范围内没有课次')
    expect(state.text()).toContain('换个日期或状态再查，或清除筛选查看全部。')

    sessionStorage.clear()
    const completed = await mountCoachWaitlist({
      query: { status: 'completed' },
      listSessions: vi.fn().mockResolvedValue(empty),
    })
    expect(completed.listSessions.mock.calls[0]![0]).toEqual({ page: 1, pageSize: 20, status: 'completed' })
    const statusState = completed.page.get('.state--empty')
    expect(statusState.text()).toContain('没有已完成的课次')
    expect(statusState.text()).toContain('完成的课次会显示在这里。')
  })
})
