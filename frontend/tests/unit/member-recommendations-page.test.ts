import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import MemberRecommendationsPage from '../../src/features/recommendations/pages/MemberRecommendationsPage.vue'
import { appContextKey } from '../../src/app/context'
import { courseSessionApiKey, type CourseSessionApi } from '../../src/features/courses/sessions/api'
import { recommendationApiKey, type RecommendationApi, type RecommendedCourseView } from '../../src/features/recommendations/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor, Page } from '../../src/shared/api/types'

// 单元测试固定在 UTC+8 运行（vitest.config.ts 的 test.env.TZ）；课次放在 2099 年，与课表页的既有用例一致。
const MEMBER: Actor = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const MEMBER_WITHOUT_PROFILE: Actor = { accountId: '9', role: 'member', memberId: null, coachId: null }

function session(overrides: Partial<Record<string, unknown>> = {}): Record<string, unknown> {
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

function recommendation(overrides: Partial<RecommendedCourseView> = {}): RecommendedCourseView {
  return {
    courseId: '21',
    courseName: '体态评估体验课',
    score: 0.8734,
    reason: '与您上过的课程相似',
    upcomingSessions: [session() as never],
    ...overrides,
  }
}

function reply(items: RecommendedCourseView[], total = items.length, page = 1, pageSize = 3): Page<RecommendedCourseView> {
  return { items, total, page, pageSize }
}

function failure(status: number | null, message: string, errorType = 'NetworkError'): ApiError {
  return new ApiError({ message, action: 'continue', errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  listRecommendations: ReturnType<typeof vi.fn>
}

async function mountPage(
  url: string,
  actor: Actor = MEMBER,
  listRecommendations = vi.fn().mockResolvedValue(reply([recommendation(), recommendation({ courseId: '22', courseName: '力量训练入门', score: 0.5 })])),
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/recommendations', component: MemberRecommendationsPage },
      { path: '/sessions/:sessionId', component: { template: '<div>详情 {{ $route.params.sessionId }}</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  const wrapper = mount(MemberRecommendationsPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [recommendationApiKey as symbol]: { listRecommendations } as unknown as RecommendationApi,
        [courseSessionApiKey as symbol]: { listSessions: vi.fn(), getSession: vi.fn() } as unknown as CourseSessionApi,
        [appContextKey as symbol]: { auth: { actor }, fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  await flushPromises()
  return { wrapper, router, queryClient, listRecommendations }
}

describe('会员课程推荐页（模拟响应）', () => {
  it('渲染摘要行、推荐卡、理由、两位小数分数与课次行，链接指向课次详情', async () => {
    const { wrapper, listRecommendations } = await mountPage('/recommendations')
    expect(listRecommendations).toHaveBeenCalledWith({ memberId: '12', topN: 3 }, expect.anything())
    expect(wrapper.find('.rec-summary__total').text()).toBe('共 2 门可推荐课程')
    const card = wrapper.get('.rec-card')
    expect(card.get('.rec-card__name').text()).toBe('体态评估体验课')
    expect(card.get('.rec-card__score').text()).toBe('推荐分数 0.87')
    expect(card.get('.rec-card__reason').text()).toBe('与您上过的课程相似')
    const row = card.get('tbody tr')
    expect(row.find('.rec-card__time .num').text()).toBe('2099-01-05')
    expect(row.text()).toContain('李教练')
    expect(row.text()).toContain('私教室 B')
    expect(row.text()).toContain('余 1')
    expect(row.get('a.rec-card__view').attributes('href')).toBe('/sessions/9001')
    // 页面没有主按钮（查看课次是链接），分数不是百分比
    expect(wrapper.find('.btn-primary').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('%')
    expect(wrapper.text()).toContain('时间按浏览器时区显示；推荐分数只用于排序（0～1），不代表百分比；推荐结果由系统定期刷新。')
  })

  it('总数大于显示条数时摘要行写「显示前 M 门」', async () => {
    const { wrapper } = await mountPage('/recommendations', MEMBER, vi.fn().mockResolvedValue(reply([recommendation()], 7)))
    expect(wrapper.get('.rec-summary__total').text()).toBe('共 7 门可推荐课程，按推荐顺序显示前 1 门')
  })

  it('空结果显示空状态：标题与说明句可区分（不互为子串），提供去看课程安排的次要链接', async () => {
    const { wrapper } = await mountPage('/recommendations', MEMBER, vi.fn().mockResolvedValue(reply([], 0)))
    const empty = wrapper.get('.state--empty')
    expect(empty.get('h2').text()).toBe('现在没有可推荐的课程')
    expect(empty.text()).toContain('推荐由系统根据上课记录定期刷新，刚启动或暂无可约课时会显示为空，稍后再来看看。')
    const link = empty.get('a.btn-secondary')
    expect(link.text()).toBe('去看课程安排')
    expect(link.attributes('href')).toBe('/sessions')
    // 没有推荐卡时不显示摘要行与脚注：分段控件与分数说明对空结果没有意义。
    expect(wrapper.find('.rec-summary').exists()).toBe(false)
    expect(wrapper.find('.footnote').exists()).toBe(false)
  })

  it('首次加载失败显示替换式错误态并可重试', async () => {
    const listRecommendations = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(reply([recommendation()]))
    const { wrapper } = await mountPage('/recommendations', MEMBER, listRecommendations)
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('课程推荐加载失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    expect(wrapper.find('.rec-card').exists()).toBe(false)
    expect(wrapper.find('.rec-summary').exists()).toBe(false)
    expect(wrapper.find('.footnote').exists()).toBe(false)
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('.rec-card').exists()).toBe(true)
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('2xx 响应体不是合同形状的推荐分页时按加载失败处理，不渲染残缺内容，重试可恢复', async () => {
    // 缺 reason 与 upcomingSessions 的记录过不了形状校验（HTTP 层是成功，类型只是标注）。
    const malformed = { items: [{ courseId: '21', courseName: '体态评估体验课', score: 0.87 }], total: 1, page: 1, pageSize: 3 }
    const listRecommendations = vi.fn()
      .mockResolvedValueOnce(malformed as never)
      .mockResolvedValueOnce(reply([recommendation()]))
    const { wrapper } = await mountPage('/recommendations', MEMBER, listRecommendations)
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('课程推荐加载失败')
    expect(alert.text()).toContain('推荐数据格式不正确，请稍后重试。')
    expect(wrapper.find('.rec-card').exists()).toBe(false)
    expect(wrapper.find('.rec-summary').exists()).toBe(false)
    expect(wrapper.find('.footnote').exists()).toBe(false)
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('.rec-card').exists()).toBe(true)
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('已有结果后的刷新失败保留卡片并在上方提示', async () => {
    const listRecommendations = vi.fn()
      .mockResolvedValueOnce(reply([recommendation()]))
      .mockRejectedValueOnce(failure(503, '服务暂时不可用，请稍后重试。', 'Unavailable'))
    const { wrapper, queryClient } = await mountPage('/recommendations', MEMBER, listRecommendations)
    await queryClient.refetchQueries({ queryKey: ['recommendations'] })
    await flushPromises()
    expect(wrapper.find('.rec-card').exists()).toBe(true)
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('课程推荐刷新失败')
    expect(alert.text()).toContain('服务暂时不可用，请稍后重试。')
  })

  it('404 显示「没有找到本人会员档案」，不带重试按钮', async () => {
    const { wrapper } = await mountPage('/recommendations', MEMBER, vi.fn().mockRejectedValue(failure(404, '会员不存在或不可见', 'NotFound')))
    const alert = wrapper.get('[role="alert"]')
    expect(alert.get('h2').text()).toBe('没有找到本人会员档案')
    expect(alert.text()).toContain('当前账号关联的会员档案不存在或不可见，请联系前台处理。')
    expect(alert.find('button').exists()).toBe(false)
    expect(wrapper.find('.rec-summary').exists()).toBe(false)
    expect(wrapper.find('.footnote').exists()).toBe(false)
  })

  it('账号没有关联会员档案时不发请求，用不带错误样式的状态卡说明', async () => {
    const { wrapper, listRecommendations } = await mountPage('/recommendations', MEMBER_WITHOUT_PROFILE)
    expect(listRecommendations).not.toHaveBeenCalled()
    // 预期中的状态而不是故障：状态卡不带 role=alert，也不上错误色。
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    const state = wrapper.get('.state')
    expect(state.classes()).toEqual(['state'])
    expect(state.get('h2').text()).toBe('当前账号没有关联会员档案')
    expect(state.get('p').text()).toBe('无法查询课程推荐，请联系前台处理。')
    expect(state.find('button').exists()).toBe(false)
  })

  it('分段点选把显示数量写进地址栏并按新条数重新请求', async () => {
    const { wrapper, router, listRecommendations } = await mountPage('/recommendations', MEMBER)
    listRecommendations.mockClear()
    const seg = wrapper.get('.rec-summary__control .seg')
    await seg.findAll('button')[1].trigger('click')
    await flushPromises()
    await flushPromises()
    expect(router.currentRoute.value.query.topN).toBe('5')
    expect(listRecommendations).toHaveBeenCalledWith({ memberId: '12', topN: 5 }, expect.anything())
  })

  it('改显示数量的读取期间分段控件保留：上一查询的结果作占位，不闪空态', async () => {
    let resolveSecond: (value: Page<RecommendedCourseView>) => void = () => {}
    const listRecommendations = vi.fn()
      .mockResolvedValueOnce(reply([recommendation()]))
      .mockImplementation(() => new Promise<Page<RecommendedCourseView>>(resolve => { resolveSecond = resolve }))
    const { wrapper } = await mountPage('/recommendations', MEMBER, listRecommendations)
    expect(wrapper.get('.rec-summary__total').text()).toBe('共 1 门可推荐课程')
    await wrapper.get('.rec-summary__control .seg').findAll('button')[1].trigger('click')
    await flushPromises()
    await flushPromises()
    // 新查询键还在读取：data 是上一查询的占位，摘要行与分段控件、推荐卡都保留。
    expect(wrapper.find('.rec-summary__control .seg').exists()).toBe(true)
    expect(wrapper.find('.rec-card').exists()).toBe(true)
    expect(wrapper.find('.state--empty').exists()).toBe(false)
    resolveSecond(reply([recommendation()]))
    await flushPromises()
    await flushPromises()
    expect(wrapper.get('.rec-summary__total').text()).toBe('共 1 门可推荐课程')
  })

  it('地址栏里的其他 1～20 值被接受（快捷档之外不回落 3）', async () => {
    const { listRecommendations } = await mountPage('/recommendations?topN=7', MEMBER, vi.fn().mockResolvedValue(reply([], 0)))
    expect(listRecommendations).toHaveBeenCalledWith({ memberId: '12', topN: 7 }, expect.anything())
  })

  it('地址栏里的非法 topN 回落 3', async () => {
    const { listRecommendations } = await mountPage('/recommendations?topN=99', MEMBER, vi.fn().mockResolvedValue(reply([], 0)))
    expect(listRecommendations).toHaveBeenCalledWith({ memberId: '12', topN: 3 }, expect.anything())
  })
})
