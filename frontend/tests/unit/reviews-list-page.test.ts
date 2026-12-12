import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import CoachReviewsPage from '../../src/features/reviews/pages/CoachReviewsPage.vue'
import AdminReviewsPage from '../../src/features/reviews/pages/AdminReviewsPage.vue'
import { appContextKey } from '../../src/app/context'
import { reviewApiKey, type ReviewApi, type ReviewView } from '../../src/features/reviews/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor } from '../../src/shared/api/types'

const CREATED = '2026-10-19T02:00:00Z'
const COACH: Actor = { accountId: '3', role: 'coach', memberId: null, coachId: '13' }
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const REVIEW: ReviewView = {
  id: '1062', bookingId: '8', memberId: '11', sessionId: '5', coachId: '13',
  rating: 4, comment: '教练很专业', createdAt: CREATED,
}

function reply(items: ReviewView[], total = items.length, page = 1, pageSize = 20) {
  return { items, total, page, pageSize }
}

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  listReviews: ReturnType<typeof vi.fn>
}

async function mountList(url: string, page: typeof CoachReviewsPage | typeof AdminReviewsPage, actor: Actor, listReviews = vi.fn().mockResolvedValue(reply([REVIEW])), queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/coach/reviews', component: CoachReviewsPage },
      { path: '/admin/reviews', component: AdminReviewsPage },
    ],
  })
  router.push(url)
  await router.isReady()
  const wrapper = mount(page, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [reviewApiKey as symbol]: { listReviews, getReview: vi.fn(), createReview: vi.fn() } as unknown as ReviewApi,
        [appContextKey as symbol]: { auth: reactive({ actor }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, listReviews }
}

async function go(harness: Harness, url: string): Promise<void> {
  await harness.wrapper.vm.$router.replace(url)
  await flushPromises()
}

describe('教练课次评价页（模拟响应）', () => {
  it('无筛选条，加载后渲染评价与会员列，加载中文案对准本页', async () => {
    let resolve!: (value: ReturnType<typeof reply>) => void
    const pending = new Promise<ReturnType<typeof reply>>(done => { resolve = done })
    const { wrapper } = await mountList('/coach/reviews', CoachReviewsPage, COACH, vi.fn().mockReturnValue(pending))
    expect(wrapper.get('[role="status"]').text()).toBe('正在加载课次评价…')
    expect(wrapper.find('form.filters').exists()).toBe(false)

    resolve(reply([REVIEW]))
    await flushPromises()
    const rows = wrapper.findAll('tbody tr').map(row => row.text())
    expect(rows[0]).toContain('11')
    expect(rows[0]).toContain('★')
    expect(wrapper.text()).toContain('会员')
    expect(wrapper.text()).toContain('共 1 条评价')
    // 三个编号格带窄屏卡片的可见列名（data-label）；会员列与课次、教练列都用号牌。
    expect(wrapper.get('td.c-member').attributes('data-label')).toBe('会员')
    expect(wrapper.get('td.c-session').attributes('data-label')).toBe('课次')
    expect(wrapper.get('td.c-coach').attributes('data-label')).toBe('教练')
    expect(wrapper.find('td.c-member .plate').exists()).toBe(true)
    expect(wrapper.find('td.c-session .plate').exists()).toBe(true)
    expect(wrapper.find('td.c-coach .plate').exists()).toBe(true)
  })

  it('空库与错误文案；后台刷新失败保留表格', async () => {
    const empty = await mountList('/coach/reviews', CoachReviewsPage, COACH, vi.fn().mockResolvedValue(reply([], 0)))
    expect(empty.wrapper.text()).toContain('还没有收到课次评价')
    expect(empty.wrapper.text()).toContain('会员完成并结课后可以评价这节课。')

    const failing = await mountList('/coach/reviews', CoachReviewsPage, COACH, vi.fn().mockRejectedValue(failure(403, '当前角色无权查看评价', 'PermissionDenied')))
    expect(failing.wrapper.text()).toContain('课次评价加载失败')
    expect(failing.wrapper.text()).toContain('当前角色无权查看评价')
  })
})

describe('管理员评价查询页（模拟响应）', () => {
  it('筛选条两个编号输入框；非法编号提示且不发请求', async () => {
    const { wrapper, router, listReviews } = await mountList('/admin/reviews', AdminReviewsPage, ADMIN)
    expect(wrapper.find('form.filters').exists()).toBe(true)
    await wrapper.get('input[aria-label="会员编号"]').setValue('01')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(wrapper.get('#review-member-id-error').text()).toBe('编号应是不以 0 开头的正整数。')
    expect(router.currentRoute.value.query).toEqual({})
    expect(listReviews).toHaveBeenCalledTimes(1)
  })

  it('合法筛选写入地址栏并回到第 1 页，请求只带填写了的编号；「清除筛选」只在有条件时出现', async () => {
    const { wrapper, router, listReviews } = await mountList('/admin/reviews?page=3', AdminReviewsPage, ADMIN)
    expect(listReviews).toHaveBeenLastCalledWith({ page: 3, pageSize: 20 }, expect.any(AbortSignal))
    expect(wrapper.find('.btn-quiet').exists()).toBe(false)

    await wrapper.get('input[aria-label="会员编号"]').setValue('11')
    await wrapper.get('input[aria-label="教练编号"]').setValue('13')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ memberId: '11', coachId: '13' })
    expect(listReviews).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, memberId: '11', coachId: '13' }, expect.any(AbortSignal))
    expect(wrapper.get('.btn-quiet').text()).toBe('清除筛选')
    expect(wrapper.text()).toContain('会员 11')
    expect(wrapper.text()).toContain('教练 13')
  })

  it('空库与筛选无结果的文案区分；地址栏页码超出范围时回到第 1 页', async () => {
    const empty = await mountList('/admin/reviews', AdminReviewsPage, ADMIN, vi.fn().mockResolvedValue(reply([], 0)))
    expect(empty.wrapper.text()).toContain('还没有评价记录')
    expect(empty.wrapper.text()).toContain('会员完成预约后可以提交评价。')

    const none = await mountList('/admin/reviews?memberId=11', AdminReviewsPage, ADMIN, vi.fn().mockResolvedValue(reply([], 0)))
    expect(none.wrapper.text()).toContain('没有找到匹配的评价')
    expect(none.wrapper.text()).toContain('换个编号再查，或清除筛选查看全部。')

    const beyond = await mountList('/admin/reviews?page=99', AdminReviewsPage, ADMIN, vi.fn().mockResolvedValue(reply([], 128, 99, 20)))
    expect(beyond.router.currentRoute.value.query).toEqual({})
    expect(beyond.listReviews).toHaveBeenCalledTimes(2)
  })

  it('后台刷新失败保留表格与分页，只在上方补错误提示，重试成功后撤掉', async () => {
    const listReviews = vi.fn()
      .mockResolvedValueOnce(reply([REVIEW]))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务。请检查网络后重试。'))
      .mockResolvedValueOnce(reply([REVIEW]))
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const { wrapper } = await mountList('/admin/reviews', AdminReviewsPage, ADMIN, listReviews, queryClient)
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)

    await queryClient.refetchQueries({ queryKey: ['reviews'] })
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('评价查询刷新失败')
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
    expect(listReviews).toHaveBeenCalledTimes(3)
  })
})
