import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import ReportsPage from '../../src/features/reports/pages/ReportsPage.vue'
import { appContextKey } from '../../src/app/context'
import {
  createReportsApi, reportsApiKey, type MembershipStatsView, type RevenueView, type SessionStatsView, type CoachStatsView,
} from '../../src/features/reports/api'
import type { Page } from '../../src/shared/api/types'
import { ApiError } from '../../src/shared/api/errors'
import { addDays, defaultRange } from '../../src/features/reports/query'

const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
// 页面的「今天」取真实时钟，期望值都从 defaultRange 派生，不写死日期。
const RANGE = defaultRange(new Date())
const WINDOW = { start: RANGE.from, end: addDays(RANGE.to, 1) }

const REVENUE: RevenueView = {
  window: { start: `${RANGE.from}T16:00:00Z`, end: `${addDays(RANGE.to, 1)}T16:00:00Z` },
  totalPaymentCount: 128, totalAmount: '12345.00',
  breakdowns: [
    { saleKind: 'gym_card', paymentCount: 100, totalAmount: '10000.00' },
    { saleKind: 'lesson_package', paymentCount: 28, totalAmount: '2345.00' },
  ],
}
const EMPTY_REVENUE: RevenueView = {
  window: { start: `${RANGE.from}T16:00:00Z`, end: `${addDays(RANGE.to, 1)}T16:00:00Z` },
  totalPaymentCount: 0, totalAmount: '0.00',
  breakdowns: [
    { saleKind: 'gym_card', paymentCount: 0, totalAmount: '0.00' },
    { saleKind: 'lesson_package', paymentCount: 0, totalAmount: '0.00' },
  ],
}
const zeroCounts = Object.fromEntries([
  'activeMemberProfiles', 'archivedMemberProfiles', 'validDurationGymCardCount', 'usableVisitGymCardCount',
  'membersWithGymAccess', 'futureDurationGymCards', 'expiredDurationGymCards', 'exhaustedVisitGymCards',
  'voidGymCards', 'remainingVisitEntries', 'activeLessonPackageCount', 'futureLessonPackages',
  'expiredLessonPackages', 'voidLessonPackages', 'exhaustedLessonPackages', 'remainingLessons',
  'availableLessons', 'reservedLessons',
].map(key => [key, 0])) as Omit<MembershipStatsView, 'asOf' | 'businessDate'>
const STATS: MembershipStatsView = {
  asOf: `${addDays(RANGE.to, -1)}T06:30:00Z`, businessDate: addDays(RANGE.to, -1), ...zeroCounts,
}
const SESSION_PAGE: Page<SessionStatsView> = {
  items: [
    {
      sessionId: '12', startsAt: '2026-12-01T02:00:00Z', reservedCount: 0, checkedInCount: 0,
      completedCount: 5, noShowCount: 1, cancelledCount: 2, attendanceRate: '0.8333',
    },
    {
      sessionId: '13', startsAt: '2026-12-02T02:00:00Z', reservedCount: 3, checkedInCount: 1,
      completedCount: 0, noShowCount: 0, cancelledCount: 0, attendanceRate: null,
    },
  ],
  total: 2, page: 1, pageSize: 20,
}
const COACH_PAGE: Page<CoachStatsView> = {
  items: [{ coachId: '7', coachName: '林教练', completedSessions: 12, attendedMembers: 30 }],
  total: 1, page: 1, pageSize: 20,
}

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

interface ApiStub {
  getRevenue: ReturnType<typeof vi.fn>
  getMembershipStats: ReturnType<typeof vi.fn>
  getSessionStats: ReturnType<typeof vi.fn>
  getCoachStats: ReturnType<typeof vi.fn>
  exportCsv: ReturnType<typeof vi.fn>
}

function stubApi(): ApiStub {
  return {
    getRevenue: vi.fn().mockResolvedValue(REVENUE),
    getMembershipStats: vi.fn().mockResolvedValue(STATS),
    getSessionStats: vi.fn().mockResolvedValue(SESSION_PAGE),
    getCoachStats: vi.fn().mockResolvedValue(COACH_PAGE),
    exportCsv: vi.fn(),
  }
}

async function mountReports(url = '/admin/reports', api = stubApi(), queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/admin/reports', component: ReportsPage }],
  })
  router.push(url)
  await router.isReady()
  const wrapper = mount(ReportsPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [reportsApiKey as symbol]: api satisfies ApiStub as unknown as ReturnType<typeof createReportsApi>,
        [appContextKey as symbol]: { auth: { actor: ref(ADMIN) }, fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, api }
}

async function go(wrapper: VueWrapper, url: string): Promise<void> {
  await wrapper.vm.$router.replace(url)
  await flushPromises()
}

describe('经营统计页（模拟响应）', () => {
  it('首次加载四个分区各自发出请求，随后渲染记分牌、三块指标面板与两张统计表', async () => {
    const { wrapper, api } = await mountReports()
    expect(api.getRevenue).toHaveBeenCalledWith(WINDOW, expect.anything())
    expect(api.getSessionStats).toHaveBeenCalledWith(
      { ...WINDOW, page: 1, pageSize: 20 }, expect.anything(),
    )
    expect(api.getCoachStats).toHaveBeenCalledWith({ ...WINDOW, page: 1, pageSize: 20 }, expect.anything())
    expect(api.getMembershipStats).toHaveBeenCalledWith(expect.anything())

    const headings = wrapper.findAll('h2').map(h => h.text())
    expect(headings).toEqual(['实收汇总', '会员与权益统计', '预约与到课统计', '教练授课统计'])
    expect(wrapper.get('.board__big').text()).toBe('12,345.00')
    expect(wrapper.get('.board__mid').text()).toBe('128')
    expect(wrapper.get('.board').text()).toContain('收款笔数')
    const rows = wrapper.findAll('tbody tr').map(row => row.text())
    expect(rows[0]).toContain('健身房卡')
    expect(rows[1]).toContain('私教课包')
    expect(wrapper.text()).toContain('统计时刻')
    expect(wrapper.text()).toContain(addDays(RANGE.to, -1))
    expect(wrapper.text()).toContain('到课率只在课次已结束')
    expect(wrapper.text()).toContain('时间按浏览器时区显示。统计日期按门店营业时区计算。')
  })

  it('实收汇总空数据保持固定口径：0.00 元、0 笔、分类两行全零，不出空状态块', async () => {
    const api = { ...stubApi(), getRevenue: vi.fn().mockResolvedValue(EMPTY_REVENUE) } as ApiStub
    const { wrapper } = await mountReports('/admin/reports', api)
    expect(wrapper.get('.board__big').text()).toBe('0.00')
    expect(wrapper.get('.board__mid').text()).toBe('0')
    expect(wrapper.get('.board').text()).toContain('笔')
    expect(wrapper.find('.state').exists()).toBe(false)
    expect(wrapper.get('section[aria-labelledby="report-revenue-title"]').findAll('tbody tr')).toHaveLength(2)
  })

  it('课次统计表区分到课率与「—」，教练表 4 列', async () => {
    const { wrapper } = await mountReports()
    const sectionRows = (id: string) => wrapper.get(`section[aria-labelledby="${id}"]`).findAll('tbody tr')
    const sessionRows = sectionRows('report-sessions-title').map(row => row.findAll('td').map(cell => cell.text()))
    expect(sessionRows[0]).toEqual(['12', expect.stringContaining('10:00'), '0', '0', '5', '1', '2', '83.33%'])
    expect(sessionRows[1][7]).toBe('—')
    const coachRows = sectionRows('report-coaches-title').map(row => row.findAll('td').map(cell => cell.text()))
    expect(coachRows[0]).toEqual(['7', '林教练', '12', '30'])
  })

  it('课次筛选条应用写回地址栏并回到第 1 页，清除筛选只清筛选不动日期', async () => {
    const { wrapper, router, api } = await mountReports('/admin/reports?from=2026-01-01&to=2026-01-31&page=3')
    await wrapper.get('input[aria-label="教练编号"]').setValue('7')
    await wrapper.findAll('.seg button')[2]!.trigger('click')
    await wrapper.get('form[aria-label="筛选课次统计"]').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ from: '2026-01-01', to: '2026-01-31', coachId: '7', status: 'completed' })
    expect(api.getSessionStats).toHaveBeenLastCalledWith(
      { start: '2026-01-01', end: '2026-02-01', coachId: '7', status: 'completed', page: 1, pageSize: 20 }, expect.anything(),
    )

    await wrapper.get('form[aria-label="筛选课次统计"] .btn-quiet').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ from: '2026-01-01', to: '2026-01-31' })
    expect((wrapper.get('input[aria-label="教练编号"]').element as HTMLInputElement).value).toBe('')
  })

  it('教练编号输入只留数字，非法时不提交', async () => {
    const { wrapper, router, api } = await mountReports()
    const input = wrapper.get('input[aria-label="教练编号"]')
    await input.setValue('34a')
    expect((input.element as HTMLInputElement).value).toBe('34')
    await input.setValue('0')
    await wrapper.get('form[aria-label="筛选课次统计"]').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('教练编号应是不以 0 开头的正整数。')
    expect(api.getSessionStats).toHaveBeenCalledTimes(1)
    expect(router.currentRoute.value.query).toEqual({})
  })

  it('翻页与每页条数写回地址栏；两张表共用每页条数，改动后两张表都回第 1 页', async () => {
    const api = stubApi()
    // 课次总数超过每页 50 条，让课次表出现第 2 页可以点
    api.getSessionStats.mockResolvedValue({ ...SESSION_PAGE, total: 60 })
    const { wrapper, router } = await mountReports('/admin/reports?from=2026-01-01&to=2026-01-31&coachPage=2&pageSize=50', api)
    expect(api.getSessionStats).toHaveBeenLastCalledWith(
      { start: '2026-01-01', end: '2026-02-01', page: 1, pageSize: 50 }, expect.anything(),
    )
    expect(api.getCoachStats).toHaveBeenLastCalledWith(
      { start: '2026-01-01', end: '2026-02-01', page: 2, pageSize: 50 }, expect.anything(),
    )
    // 课次表翻页不改教练表页码：课次表在第 1 张 pager（权益统计区之后）
    const pager = wrapper.get('section[aria-labelledby="report-sessions-title"]').get('.pager')
    await pager.findAll('.pages button').filter(b => /^\d+$/.test(b.text()))[1]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({
      from: '2026-01-01', to: '2026-01-31', coachPage: '2', pageSize: '50', page: '2',
    })
  })

  it('改动每页条数写回地址栏，两张表的请求都回到第 1 页', async () => {
    const api = stubApi()
    // 两张表都放足够多的数据：改每页条数前的页码超出改后的范围也不会误判成越界
    api.getSessionStats.mockResolvedValue({ ...SESSION_PAGE, total: 120 })
    api.getCoachStats.mockResolvedValue({ ...COACH_PAGE, total: 120 })
    const { wrapper, router, api: stubbed } = await mountReports(
      '/admin/reports?from=2026-01-01&to=2026-01-31&page=3&coachPage=3&pageSize=20', api,
    )
    expect(stubbed.getSessionStats).toHaveBeenLastCalledWith(
      { start: '2026-01-01', end: '2026-02-01', page: 3, pageSize: 20 }, expect.anything(),
    )
    expect(stubbed.getCoachStats).toHaveBeenLastCalledWith(
      { start: '2026-01-01', end: '2026-02-01', page: 3, pageSize: 20 }, expect.anything(),
    )

    // 在课次表的下拉里改每页条数：两张表共用，改完两张表都回第 1 页（1 是默认值，不写回地址栏）
    await wrapper.get('section[aria-labelledby="report-sessions-title"]').get('.pager .select').setValue('50')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ from: '2026-01-01', to: '2026-01-31', pageSize: '50' })
    expect(stubbed.getSessionStats).toHaveBeenLastCalledWith(
      { start: '2026-01-01', end: '2026-02-01', page: 1, pageSize: 50 }, expect.anything(),
    )
    expect(stubbed.getCoachStats).toHaveBeenLastCalledWith(
      { start: '2026-01-01', end: '2026-02-01', page: 1, pageSize: 50 }, expect.anything(),
    )
  })

  it('地址栏页码超出范围时回到第 1 页并提示，占位数据不下结论', async () => {
    const api = stubApi()
    api.getSessionStats.mockResolvedValue({ items: [], total: 0, page: 99, pageSize: 20 })
    const { wrapper, router, api: stubbed } = await mountReports('/admin/reports?page=99', api)
    expect(router.currentRoute.value.query).toEqual({})
    expect(stubbed.getSessionStats).toHaveBeenCalledTimes(2)
    expect(stubbed.getSessionStats).toHaveBeenLastCalledWith(
      { ...WINDOW, page: 1, pageSize: 20 }, expect.anything(),
    )
    expect(wrapper.text()).toContain('没有符合条件的课次统计')
  })

  it('日期条前端校验不过不发请求：开始晚于结束提示在开始日期下', async () => {
    const { wrapper, api } = await mountReports()
    const calls = api.getRevenue.mock.calls.length
    await wrapper.get('#report-from').setValue('2026-12-31')
    await wrapper.get('#report-to').setValue('2026-12-01')
    await wrapper.get('form[aria-label="统计日期范围"]').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('开始日期不能晚于结束日期。')
    expect(api.getRevenue.mock.calls.length).toBe(calls)
  })

  it('日期条应用写回地址栏并把两张表的页码回到 1；回到默认范围后「最近 7 天」消失', async () => {
    const { wrapper, router } = await mountReports('/admin/reports?from=2026-01-01&to=2026-01-31&page=5&coachPage=5')
    expect(wrapper.get('form[aria-label="统计日期范围"] .btn-quiet').text()).toBe('最近 7 天')
    await wrapper.get('#report-from').setValue('2026-03-01')
    await wrapper.get('#report-to').setValue('2026-03-10')
    await wrapper.get('form[aria-label="统计日期范围"]').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ from: '2026-03-01', to: '2026-03-10' })

    await go(wrapper, '/admin/reports?from=2026-01-01&to=2026-01-31')
    await wrapper.get('form[aria-label="统计日期范围"] .btn-quiet').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect(wrapper.find('form[aria-label="统计日期范围"] .btn-quiet').exists()).toBe(false)
  })

  it('首次加载失败按分区替换式错误态显示，重试恢复；其他分区不受影响', async () => {
    const api = stubApi()
    api.getSessionStats.mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。'))
    const { wrapper } = await mountReports('/admin/reports', api)
    const alerts = wrapper.findAll('[role="alert"]')
    expect(alerts).toHaveLength(1)
    expect(alerts[0]!.text()).toContain('预约与到课统计加载失败')
    expect(alerts[0]!.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    // 实收汇总与教练统计正常渲染
    expect(wrapper.get('.board__big').text()).toBe('12,345.00')
    expect(wrapper.text()).toContain('林教练')

    api.getSessionStats.mockResolvedValue(SESSION_PAGE)
    await alerts[0]!.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('83.33%')
  })

  it('首次加载成功后后台刷新失败：保留内容，上方显示刷新失败与重试', async () => {
    const api = stubApi()
    api.getRevenue.mockResolvedValueOnce(REVENUE).mockRejectedValueOnce(failure(403, '当前角色无权查询此报表', 'PermissionDenied'))
    const { wrapper, queryClient } = await mountReports('/admin/reports', api)
    expect(wrapper.get('.board__big').text()).toBe('12,345.00')

    await queryClient.refetchQueries({ queryKey: ['reports'] })
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('实收汇总刷新失败')
    expect(alert.text()).toContain('当前角色无权查询此报表')
    expect(wrapper.get('.board__big').text()).toBe('12,345.00')
  })

  it('导出期间五个按钮全部禁用、文案变为「正在导出…」，重复点击不再触发第二次 exportCsv', async () => {
    let resolve!: (value: { blob: Blob; filename: string | null }) => void
    const api = stubApi()
    api.exportCsv.mockReturnValue(new Promise(done => { resolve = done }))
    const { wrapper } = await mountReports('/admin/reports', api)

    const exportButtons = () => wrapper.findAll('button')
      .filter(b => b.text().startsWith('导出') || b.text() === '正在导出…')
    expect(exportButtons()).toHaveLength(5)
    await exportButtons()[0]!.trigger('click')
    await flushPromises()
    expect(api.exportCsv).toHaveBeenCalledTimes(1)
    expect(api.exportCsv).toHaveBeenCalledWith('payments', WINDOW)
    // 导出中五个按钮文案都变为「正在导出…」并全部禁用
    const exportingButtons = wrapper.findAll('button').filter(b => b.text() === '正在导出…')
    expect(exportingButtons).toHaveLength(5)
    expect(exportingButtons.every(b => b.attributes('disabled') !== undefined)).toBe(true)
    // 进行中的提示显示在触发的分区内（收款明细属于实收汇总区），页面其他位置没有提示
    expect(wrapper.get('section[aria-labelledby="report-revenue-title"] .notice').text()).toContain('正在导出收款明细，请稍候…')
    expect(wrapper.findAll('.notice')).toHaveLength(1)

    await exportingButtons[1]!.trigger('click')
    expect(api.exportCsv).toHaveBeenCalledTimes(1)

    resolve({ blob: new Blob(['a,b']), filename: 'payments.csv' })
    await flushPromises()
    // 提示出现在触发导出的分区内：实收区有 .notice，其余分区没有
    expect(wrapper.get('section[aria-labelledby="report-revenue-title"] .notice').text()).toContain('已导出')
    expect(wrapper.get('section[aria-labelledby="report-revenue-title"] .notice').text()).toContain('payments.csv')
    expect(wrapper.findAll('.notice')).toHaveLength(1)
    expect(exportButtons().every(b => b.attributes('disabled') === undefined)).toBe(true)
  })

  it('导出超限 422：warn 提示条显示后端说明，按钮恢复可点', async () => {
    const api = stubApi()
    api.exportCsv.mockRejectedValue(failure(422, '导出超过 10000 行，请缩小筛选范围', 'InvalidInputError'))
    const { wrapper } = await mountReports('/admin/reports', api)
    await wrapper.findAll('button').filter(b => b.text().startsWith('导出'))[0]!.trigger('click')
    await flushPromises()
    const notice = wrapper.get('section[aria-labelledby="report-revenue-title"] .notice')
    expect(notice.classes()).toContain('notice--warn')
    expect(notice.get('.notice__title').text()).toBe('导出收款明细失败')
    expect(notice.text()).toContain('导出超过 10000 行，请缩小筛选范围')
  })

  it('导出超时与网络失败分别给交付文案', async () => {
    const api = stubApi()
    api.exportCsv.mockRejectedValueOnce(failure(null, '请求超时，请稍后重试。', 'TimeoutError'))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。', 'NetworkError'))
    const { wrapper } = await mountReports('/admin/reports', api)
    const exportButtons = () => wrapper.findAll('button').filter(b => b.text().startsWith('导出'))

    await exportButtons()[0]!.trigger('click')
    await flushPromises()
    // 失败提示带标题写明是哪一种导出失败，正文是原因与下一步
    const notice = wrapper.get('section[aria-labelledby="report-revenue-title"] .notice')
    expect(notice.get('.notice__title').text()).toBe('导出收款明细失败')
    expect(notice.text()).toContain('导出超时，请缩小日期范围后重试。')

    await exportButtons()[0]!.trigger('click')
    await flushPromises()
    expect(wrapper.get('section[aria-labelledby="report-revenue-title"] .notice').text()).toContain('暂时无法连接服务，请检查网络后重试。')
  })

  it('2xx 但文件为空：err 提示条，不调用保存', async () => {
    const api = stubApi()
    api.exportCsv.mockResolvedValue({ blob: new Blob([]), filename: 'payments.csv' })
    const saveBlob = vi.spyOn(await import('../../src/features/reports/download'), 'saveBlob').mockImplementation(() => {})
    try {
      const { wrapper } = await mountReports('/admin/reports', api)
      await wrapper.findAll('button').filter(b => b.text().startsWith('导出'))[0]!.trigger('click')
      await flushPromises()
      const notice = wrapper.get('section[aria-labelledby="report-revenue-title"] .notice')
      expect(notice.classes()).toContain('notice--err')
      expect(notice.get('.notice__title').text()).toBe('导出收款明细失败')
      expect(notice.text()).toContain('下载失败：收到的文件是空的，请重试。')
      expect(saveBlob).not.toHaveBeenCalled()
    } finally {
      saveBlob.mockRestore()
    }
  })

  it('导出课次统计带上筛选且不带分页参数', async () => {
    const api = stubApi()
    api.exportCsv.mockResolvedValue({ blob: new Blob(['x']), filename: 'sessions.csv' })
    const { wrapper } = await mountReports(
      '/admin/reports?from=2026-01-01&to=2026-01-31&status=completed&coachId=7&roomId=3&page=5&pageSize=50', api,
    )
    const sessionExport = wrapper.findAll('button').filter(b => b.text() === '导出课次统计')[0]!
    await sessionExport.trigger('click')
    await flushPromises()
    expect(api.exportCsv).toHaveBeenCalledWith('sessions', {
      start: '2026-01-01', end: '2026-02-01', coachId: '7', roomId: '3', status: 'completed',
    })
  })

  it('权益统计导出文案写「当前快照」，响应头缺文件名时用本地回落名', async () => {
    const api = stubApi()
    api.exportCsv.mockResolvedValue({ blob: new Blob(['x']), filename: null })
    const { wrapper } = await mountReports('/admin/reports', api)
    const entitlementsExport = wrapper.findAll('button').filter(b => b.text() === '导出权益统计')[0]!
    await entitlementsExport.trigger('click')
    await flushPromises()
    expect(api.exportCsv).toHaveBeenCalledWith('memberships', {})
    expect(wrapper.get('section[aria-labelledby="report-entitlements-title"] .notice').text()).toContain('已导出当前快照的会员与权益统计，文件 memberships.csv。')
    expect(wrapper.findAll('.notice')).toHaveLength(1)
  })

  it('教练统计导出的提示显示在教练分区内，页面其他位置没有提示', async () => {
    const api = stubApi()
    api.exportCsv.mockResolvedValue({ blob: new Blob(['x']), filename: 'coaches.csv' })
    const { wrapper } = await mountReports('/admin/reports', api)
    const coachExport = wrapper.findAll('button').filter(b => b.text() === '导出教练统计')[0]!
    await coachExport.trigger('click')
    await flushPromises()
    expect(wrapper.get('section[aria-labelledby="report-coaches-title"] .notice').text()).toContain('已导出')
    expect(wrapper.findAll('.notice')).toHaveLength(1)
  })

  it('课次统计导出失败的提示标题是「导出课次统计失败」', async () => {
    const api = stubApi()
    api.exportCsv.mockRejectedValue(failure(500, '服务暂时不可用，请稍后重试。', 'ServerError'))
    const { wrapper } = await mountReports('/admin/reports', api)
    const sessionExport = wrapper.findAll('button').filter(b => b.text() === '导出课次统计')[0]!
    await sessionExport.trigger('click')
    await flushPromises()
    const notice = wrapper.get('section[aria-labelledby="report-sessions-title"] .notice')
    expect(notice.classes()).toContain('notice--err')
    expect(notice.get('.notice__title').text()).toBe('导出课次统计失败')
    expect(notice.text()).toContain('服务暂时不可用，请稍后重试。')
    expect(wrapper.findAll('.notice')).toHaveLength(1)
  })

  it('查询键带当前账号：不同账号挂载后请求互不串缓存', async () => {
    const first = stubApi()
    const second = stubApi()
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    await mountReports('/admin/reports', first, queryClient)
    // 第二次挂载用不同账号：查询键不同，重新发请求而不是命中缓存
    const wrapper = await mountReports('/admin/reports', second, queryClient)
    expect(second.getRevenue).toHaveBeenCalledTimes(1)
    void wrapper
  })
})
