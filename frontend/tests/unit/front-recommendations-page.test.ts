import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import FrontRecommendationsPage from '../../src/features/recommendations/pages/FrontRecommendationsPage.vue'
import RecommendationsView from '../../src/features/recommendations/components/RecommendationsView.vue'
import { appContextKey } from '../../src/app/context'
import { memberApiKey, type MemberApi } from '../../src/features/members/api'
import { recommendationApiKey, type RecommendationApi, type RecommendedCourseView } from '../../src/features/recommendations/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor, Page } from '../../src/shared/api/types'

const RECEPTIONIST: Actor = { accountId: '1', role: 'receptionist', memberId: null, coachId: null }

function recommendation(): RecommendedCourseView {
  return {
    courseId: '21',
    courseName: '体态评估体验课',
    score: 0.42,
    reason: '暂无足够偏好信号，按热门程度推荐',
    upcomingSessions: [],
  }
}

function replyRecommendations(items: RecommendedCourseView[]): Page<RecommendedCourseView> {
  return { items, total: items.length, page: 1, pageSize: 3 }
}

function member(id: string, name: string): Record<string, unknown> {
  return { id, name, phone: null, status: 'active', archivedAt: null, createdAt: '2026-10-01T02:00:00Z', updatedAt: '2026-10-01T02:00:00Z' }
}

function replyMembers(items: Array<Record<string, unknown>>): Page<unknown> {
  return { items, total: items.length, page: 1, pageSize: 10 }
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  listRecommendations: ReturnType<typeof vi.fn>
  listMembers: ReturnType<typeof vi.fn>
}

async function mountPage(
  url: string,
  listRecommendations = vi.fn().mockResolvedValue(replyRecommendations([recommendation()])),
  listMembers = vi.fn().mockResolvedValue(replyMembers([member('12', '张小'), member('14', '张大名')])),
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/front/recommendations', component: FrontRecommendationsPage },
      { path: '/sessions/:sessionId', component: { template: '<div>详情 {{ $route.params.sessionId }}</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  const wrapper = mount(FrontRecommendationsPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [recommendationApiKey as symbol]: { listRecommendations } as unknown as RecommendationApi,
        [memberApiKey as symbol]: { listMembers } as unknown as MemberApi,
        [appContextKey as symbol]: { auth: { actor: RECEPTIONIST }, fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  await flushPromises()
  return { wrapper, router, queryClient, listRecommendations, listMembers }
}

describe('前台课程推荐页（模拟响应）', () => {
  it('未选会员时只渲染选会员面板，结果区不出现，查询推荐是唯一主按钮', async () => {
    const { wrapper, listRecommendations } = await mountPage('/front/recommendations')
    expect(wrapper.find('.member-picker').exists()).toBe(true)
    expect(wrapper.findComponent(RecommendationsView).exists()).toBe(false)
    expect(listRecommendations).not.toHaveBeenCalled()
    expect(wrapper.findAll('.btn-primary')).toHaveLength(1)
    expect(wrapper.get('.btn-primary').text()).toBe('查询推荐')
  })

  it('选会员面板按表单工作面排布：必填图例、编号输入不带占位符、候选表带列类与号牌', async () => {
    const { wrapper } = await mountPage('/front/recommendations')
    // 外层是普通容器，表单自己是纸面工作面（sheet form），带必填图例。
    expect(wrapper.find('div.member-picker > form[aria-label="选择会员"].form').exists()).toBe(true)
    expect(wrapper.get('form .form__legend').text()).toBe('带 * 的为必填项')
    // 标签已写「会员编号」，编号没有格式可示例，输入框不带占位符；姓名占位符与标签不同，保留。
    expect(wrapper.get('#picker-member-id').attributes('placeholder')).toBeUndefined()
    expect(wrapper.get('#picker-keyword').attributes('placeholder')).toBe('按姓名搜索')
    await wrapper.get('.member-picker__btns .btn-secondary').trigger('click')
    await flushPromises()
    const row = wrapper.get('.member-picker__results tbody tr')
    expect(row.get('td.c-id .plate').text()).toBe('12')
    expect(row.get('td.c-name').text()).toBe('张小')
    expect(row.get('td.c-status .badge').classes()).toContain('badge-ok')
    expect(row.get('td.member-picker__action button').text()).toBe('选择')
  })

  it('编号非法时查询推荐禁用且字段下提示；空编号只禁用不提示', async () => {
    const { wrapper } = await mountPage('/front/recommendations')
    const queryButton = wrapper.get('.btn-primary')
    expect(queryButton.attributes('disabled')).toBeDefined()
    expect(wrapper.find('.field__error').exists()).toBe(false)
    const idInput = wrapper.get('#picker-member-id')
    // 输入框在 input 事件里剥掉非数字字符，字段校验只对「纯数字但不规范」的值生效（如以 0 开头）。
    await idInput.setValue('0')
    expect(queryButton.attributes('disabled')).toBeDefined()
    expect(wrapper.get('.field__error').text()).toBe('会员编号应是不以 0 开头的正整数。')
    await idInput.setValue('12')
    expect(queryButton.attributes('disabled')).toBeUndefined()
    expect(wrapper.find('.field__error').exists()).toBe(false)
  })

  it('输入合法编号点查询推荐：地址栏 memberId 生效、面板收起为上下文标签并加载推荐', async () => {
    const { wrapper, router, listRecommendations } = await mountPage('/front/recommendations')
    await wrapper.get('#picker-member-id').setValue('12')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    await flushPromises()
    expect(router.currentRoute.value.query.memberId).toBe('12')
    expect(wrapper.get('.rec-member .plate.num').text()).toBe('12')
    expect(wrapper.findComponent(RecommendationsView).exists()).toBe(true)
    expect(listRecommendations).toHaveBeenCalledWith({ memberId: '12', topN: 3 }, expect.anything())
    expect(wrapper.find('.member-picker').isVisible()).toBe(false)
    // 面板是 v-show 隐藏，查询推荐按钮还在 DOM 里，只是不可见
    expect(wrapper.find('.btn-primary').isVisible()).toBe(false)
  })

  it('姓名搜索走会员列表接口，关键字按码点截到 100，点选择把编号写进地址栏', async () => {
    const { wrapper, router, listMembers, listRecommendations } = await mountPage('/front/recommendations')
    const longKeyword = '🏋'.repeat(60) + 'a'.repeat(50)
    await wrapper.get('#picker-keyword').setValue(longKeyword)
    await wrapper.get('.member-picker__btns .btn-secondary').trigger('click')
    await flushPromises()
    expect(listMembers).toHaveBeenCalledWith({ page: 1, pageSize: 10, keyword: '🏋'.repeat(60) + 'a'.repeat(40) })
    const rows = wrapper.findAll('.member-picker__results tbody tr')
    expect(rows).toHaveLength(2)
    await rows[1].get('button').trigger('click')
    await flushPromises()
    await flushPromises()
    expect(router.currentRoute.value.query.memberId).toBe('14')
    expect(listRecommendations).toHaveBeenCalledWith({ memberId: '14', topN: 3 }, expect.anything())
  })

  it('编号框留有草稿时在关键字框按回车只调搜索：不发出选择，地址栏不变', async () => {
    const { wrapper, router, listMembers, listRecommendations } = await mountPage('/front/recommendations')
    await wrapper.get('#picker-member-id').setValue('12')
    await wrapper.get('#picker-keyword').setValue('张')
    // 输入法组合期间的上屏回车（isComposing）不触发搜索。
    await wrapper.get('#picker-keyword').trigger('keydown', { key: 'Enter', isComposing: true })
    expect(listMembers).not.toHaveBeenCalled()
    await wrapper.get('#picker-keyword').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(listMembers).toHaveBeenCalledTimes(1)
    expect(listMembers).toHaveBeenCalledWith({ page: 1, pageSize: 10, keyword: '张' })
    expect(listRecommendations).not.toHaveBeenCalled()
    expect(router.currentRoute.value.query.memberId).toBeUndefined()
    expect(wrapper.findAll('.member-picker__results tbody tr')).toHaveLength(2)
  })

  it('按姓名选中会员后编号草稿同步：更换会员回到面板时编号框是所选会员', async () => {
    const { wrapper, router } = await mountPage('/front/recommendations')
    await wrapper.get('#picker-member-id').setValue('12')
    await wrapper.get('.member-picker__btns .btn-secondary').trigger('click')
    await flushPromises()
    await wrapper.findAll('.member-picker__results tbody tr')[1].get('button').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query.memberId).toBe('14')
    await wrapper.get('.rec-member .btn-secondary').trigger('click')
    await flushPromises()
    expect(wrapper.get('.member-picker').isVisible()).toBe(true)
    expect(wrapper.get('#picker-member-id').element as HTMLInputElement).toHaveProperty('value', '14')
  })

  it('搜索没有结果时提示换个关键字，失败时收在面板内并可重新搜索', async () => {
    const listMembers = vi.fn()
      .mockResolvedValueOnce(replyMembers([]))
      .mockRejectedValueOnce(new ApiError({ message: '查询会员列表失败', action: 'continue', errorType: 'Unavailable', requestId: null, recordId: null }, 503))
      .mockResolvedValueOnce(replyMembers([member('12', '张小')]))
    const { wrapper } = await mountPage('/front/recommendations', vi.fn(), listMembers)
    await wrapper.get('.member-picker__btns .btn-secondary').trigger('click')
    await flushPromises()
    expect(wrapper.get('.member-picker__search-state').text()).toContain('没有找到匹配的会员')
    expect(wrapper.get('.member-picker__search-state').text()).toContain('换个关键字再搜。')

    await wrapper.get('.member-picker__btns .btn-secondary').trigger('click')
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('搜索会员失败')
    expect(alert.text()).toContain('查询会员列表失败')
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.member-picker__results tbody tr')).toHaveLength(1)
  })

  it('搜索期间按钮不可再点且显示加载提示', async () => {
    let resolveSearch: (value: Page<unknown>) => void = () => {}
    const listMembers = vi.fn().mockImplementation(() => new Promise<Page<unknown>>((resolve) => { resolveSearch = resolve }))
    const { wrapper } = await mountPage('/front/recommendations', vi.fn(), listMembers)
    const searchButton = wrapper.get('.member-picker__btns .btn-secondary')
    await searchButton.trigger('click')
    expect(wrapper.get('.member-picker__search-state').text()).toContain('正在搜索会员…')
    expect(searchButton.attributes('disabled')).toBeDefined()
    resolveSearch(replyMembers([]))
    await flushPromises()
    expect(wrapper.get('.member-picker__search-state').text()).toContain('没有找到匹配的会员')
  })

  it('更换会员回面板态且编号草稿保留', async () => {
    const { wrapper, router } = await mountPage('/front/recommendations')
    await wrapper.get('#picker-member-id').setValue('12')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    await wrapper.get('.rec-member .btn-secondary').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query.memberId).toBeUndefined()
    const picker = wrapper.get('.member-picker')
    expect(picker.isVisible()).toBe(true)
    expect(wrapper.get('#picker-member-id').element as HTMLInputElement).toHaveProperty('value', '12')
    expect(wrapper.findComponent(RecommendationsView).exists()).toBe(false)
  })

  it('推荐查询 404 显示没有找到这名会员，重新选择会员清地址栏回面板', async () => {
    const listRecommendations = vi.fn().mockRejectedValue(new ApiError({ message: '会员不存在或不可见', action: 'continue', errorType: 'NotFound', requestId: null, recordId: null }, 404))
    const { wrapper, router } = await mountPage('/front/recommendations?memberId=99', listRecommendations)
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.get('h2').text()).toBe('没有找到这名会员')
    expect(alert.text()).toContain('会员编号对应的档案不存在，或当前账号无法查看。')
    // 会员不存在时上下文行只报编号：换会员的出口只留状态卡里的「重新选择会员」。
    expect(wrapper.find('.rec-member button').exists()).toBe(false)
    expect(wrapper.get('.rec-member .num').text()).toBe('99')
    expect(wrapper.find('.rec-summary').exists()).toBe(false)
    expect(wrapper.find('.footnote').exists()).toBe(false)
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query.memberId).toBeUndefined()
    expect(wrapper.get('.member-picker').isVisible()).toBe(true)
    expect(wrapper.findComponent(RecommendationsView).exists()).toBe(false)
    // 回面板后再查同一个不存在的会员：404 结论再次下给页面，按钮再次让位。
    await wrapper.get('#picker-member-id').setValue('99')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    await flushPromises()
    expect(wrapper.get('.rec-member .num').text()).toBe('99')
    expect(wrapper.find('.rec-member button').exists()).toBe(false)
    expect(wrapper.get('[role="alert"]').get('h2').text()).toBe('没有找到这名会员')
  })

  it('目标会员的推荐为空显示前台口吻的空状态：不给动作，不显示摘要行与脚注', async () => {
    const { wrapper } = await mountPage('/front/recommendations?memberId=12', vi.fn().mockResolvedValue(replyRecommendations([])))
    const empty = wrapper.get('.state--empty')
    expect(empty.get('h2').text()).toBe('这名会员现在没有可推荐的课程')
    expect(empty.text()).toContain('推荐由系统根据上课记录定期刷新，刚启动或暂无可约课时会显示为空。')
    expect(empty.find('a').exists()).toBe(false)
    expect(empty.find('button').exists()).toBe(false)
    expect(wrapper.find('.rec-summary').exists()).toBe(false)
    expect(wrapper.find('.footnote').exists()).toBe(false)
  })

  it('地址栏已选会员时直接加载该会员的推荐，显示数量沿用地址栏', async () => {
    const { listRecommendations } = await mountPage('/front/recommendations?memberId=12&topN=5')
    expect(listRecommendations).toHaveBeenCalledWith({ memberId: '12', topN: 5 }, expect.anything())
  })
})
