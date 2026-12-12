import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import SessionDetailPage from '../../src/features/courses/sessions/pages/SessionDetailPage.vue'
import { appContextKey } from '../../src/app/context'
import { courseSessionApiKey, type CourseSessionApi, type CourseSessionView } from '../../src/features/courses/sessions/api'
import { reservationApiKey, type ReservationsApi } from '../../src/features/reservations/api'
import { waitlistApiKey, type WaitlistApi } from '../../src/features/reservations/waitlist/api'
import type { PendingCommandsStore } from '../../src/shared/pendingCommands'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor } from '../../src/shared/api/types'

const MEMBER: Actor = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const RECEPTIONIST: Actor = { accountId: '1', role: 'receptionist', memberId: null, coachId: null }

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

async function mountDetail(
  sessionId: string,
  getSession = vi.fn().mockResolvedValue(session()),
  actor: Actor = MEMBER,
): Promise<{ wrapper: VueWrapper; router: ReturnType<typeof createRouter>; queryClient: QueryClient; getSession: typeof getSession }> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/sessions', component: { template: '<div>列表页</div>' } },
      { path: '/sessions/:sessionId', component: SessionDetailPage },
    ],
  })
  router.push(`/sessions/${sessionId}`)
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const pendingCommands = { save: vi.fn(), remove: vi.fn(), listFor: () => [] } as unknown as PendingCommandsStore
  const wrapper = mount(SessionDetailPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [courseSessionApiKey as symbol]: { listSessions: vi.fn(), getSession } as unknown as CourseSessionApi,
        [reservationApiKey as symbol]: { book: vi.fn() } as unknown as ReservationsApi,
        [waitlistApiKey as symbol]: { joinWaitlist: vi.fn(), getWaitlistByRequest: vi.fn() } as unknown as WaitlistApi,
        [appContextKey as symbol]: {
          auth: reactive({ actor }), fatalMessage: ref<string | null>(null), pendingCommands,
        },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, getSession }
}

function kv(wrapper: VueWrapper): Record<string, string> {
  // 键值面板是 dt/dd 交替的 dl，按索引配对；value 取整段文本（余位格可能带徽标）。
  const terms = wrapper.findAll('.kv dt')
  const values = wrapper.findAll('.kv dd')
  const map: Record<string, string> = {}
  terms.forEach((term, index) => {
    map[term.text()] = values[index]?.text() ?? ''
  })
  return map
}

describe('课次详情页（模拟响应）', () => {
  it('渲染课次的标识区与键值面板：状态徽标、时间按浏览器时区、位置为空显示 —', async () => {
    const { wrapper } = await mountDetail('9001')
    const values = kv(wrapper)
    expect(wrapper.get('.session-identity__name').text()).toContain('体态评估体验课')
    expect(wrapper.get('.session-identity__meta').text()).toContain('2099-01-05 10:00–11:00')
    expect(wrapper.get('.session-identity__meta .badge').text()).toBe('已排课')
    expect(wrapper.get('.session-identity__id').text()).toContain('课次编号')
    expect(wrapper.get('.session-identity__id .num').text()).toBe('9001')
    expect(values['课次编号']).toBeUndefined()
    expect(values['状态']).toBeUndefined()
    expect(values['课程']).toBeUndefined()
    expect(values['类型']).toBe('私教课')
    expect(values['时长']).toBe('60 分钟')
    expect(values['教练']).toContain('李教练')
    expect(values['场地']).toContain('私教室 B')
    expect(values['位置']).toBe('2 层东区')
    expect(values['开始时间']).toContain('2099-01-05 10:00')
    expect(values['结束时间']).toContain('2099-01-05 11:00')
    expect(values['容量']).toBe('1')
    expect(values['已约']).toBe('0')
    expect(values['余位']).toBe('1')
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('时间按浏览器时区显示。')
  })

  it('位置为空时显示 —；余位为 0 时显示已满徽标', async () => {
    const { wrapper } = await mountDetail('9001', vi.fn().mockResolvedValue(session({
      room: { id: '4', name: '私教室 B', location: null, isActive: true, createdAt: '2026-10-01T02:00:00Z', updatedAt: '2026-10-01T02:00:00Z' },
      availableCount: 0,
    })))
    const values = kv(wrapper)
    expect(values['位置']).toBe('—')
    expect(values['余位']).toContain('已满')
    expect(wrapper.findAll('.kv .badge').map(badge => badge.text())).toContain('已满')
  })

  it('没有找到课次时（404）显示错误态与返回链接，不带重试按钮', async () => {
    const { wrapper } = await mountDetail('8888', vi.fn().mockRejectedValue(new ApiError({ message: '课次不存在', action: 'continue', errorType: 'NotFound', requestId: null, recordId: null }, 404)))
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('没有找到这个课次')
    expect(alert.text()).toContain('这个课次不存在，或当前账号无法查看。')
    expect(alert.find('button').exists()).toBe(false)
    expect(alert.get('a[href="/sessions"]').text()).toBe('返回课程安排')
  })

  it('编号不是不以 0 开头的正整数时不发请求并提示', async () => {
    const { wrapper, getSession } = await mountDetail('0abc')
    expect(getSession).not.toHaveBeenCalled()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('没有找到这个课次')
    expect(alert.text()).toContain('课次编号应是不以 0 开头的正整数，请从课表或课程安排重新进入。')
    expect(alert.get('a[href="/sessions"]').text()).toBe('返回课程安排')
  })

  it('前台角色编号非法的提示指向课程推荐页', async () => {
    const { wrapper, getSession } = await mountDetail('0abc', vi.fn().mockResolvedValue(session()), RECEPTIONIST)
    expect(getSession).not.toHaveBeenCalled()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('课次编号应是不以 0 开头的正整数，请从课程推荐重新进入。')
    expect(alert.get('a[href="/front/recommendations"]').text()).toBe('返回课程推荐')
  })

  it('首次加载失败显示替换式错误，重试后恢复', async () => {
    const getSession = vi.fn()
      .mockRejectedValueOnce(new ApiError({ message: '暂时无法连接服务，请稍后重试。', action: 'continue', errorType: 'NetworkError', requestId: null, recordId: null }, null))
      .mockResolvedValueOnce(session())
    const { wrapper } = await mountDetail('9001', getSession)
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('课次详情加载失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    expect(wrapper.find('.kv').exists()).toBe(false)
    expect(alert.get('button').text()).toBe('重试')
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('.kv').exists()).toBe(true)
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('已有结果后的刷新失败保留面板并提示，可重试清除', async () => {
    const getSession = vi.fn()
      .mockResolvedValueOnce(session())
      .mockRejectedValueOnce(new ApiError({ message: '读取课次失败，请稍后重试。', action: 'continue', errorType: 'Unavailable', requestId: null, recordId: null }, 503))
      .mockResolvedValueOnce(session())
    const { wrapper, queryClient } = await mountDetail('9001', getSession)
    await queryClient.refetchQueries({ queryKey: ['courseSession'] })
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('课次详情刷新失败')
    expect(alert.text()).toContain('读取课次失败，请稍后重试。')
    expect(wrapper.find('.kv').exists()).toBe(true)
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('刷新后变成 404 时换成没找到的错误态', async () => {
    const getSession = vi.fn()
      .mockResolvedValueOnce(session())
      .mockRejectedValueOnce(new ApiError({ message: '课次不存在', action: 'continue', errorType: 'NotFound', requestId: null, recordId: null }, 404))
    const { wrapper, queryClient } = await mountDetail('9001', getSession)
    await queryClient.refetchQueries({ queryKey: ['courseSession'] })
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('没有找到这个课次')
    expect(alert.find('button').exists()).toBe(false)
    expect(wrapper.find('.kv').exists()).toBe(false)
  })

  it('已下课的课次没有预约主按钮，课程与教练名称不是链接', async () => {
    const { wrapper } = await mountDetail('9001', vi.fn().mockResolvedValue(session({ status: 'completed', occupiedCount: 1, availableCount: 0 })))
    expect(wrapper.find('.btn-primary').exists()).toBe(false)
    expect(wrapper.find('.booking-panel').exists()).toBe(false)
    expect(wrapper.find('.kv a').exists()).toBe(false)
    expect(wrapper.find('.session-identity__name a').exists()).toBe(false)
    expect(wrapper.find('a.btn').exists()).toBe(false)
  })
})
