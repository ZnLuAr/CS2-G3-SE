import { expect, test, type Page } from '@playwright/test'
import { signIn } from './support'

// 经营统计页 /admin/reports：用 page.route() 拦 /api/reports/* 与 /api/export/*，
// 核对四张报表的渲染与筛选回路、五类 CSV 导出的提示与文件名。响应形状按合同 §13.8.1/§13.8.2。
// 页面「今天」按浏览器本地日期取，默认范围是最近 7 天；期望的窗口参数在断言里用正则放宽，不写死日期。
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const CREATED = '2026-12-01T02:00:00Z'
const REVENUE_URL = /\/api\/reports\/revenue/
const ENTITLEMENTS_URL = /\/api\/reports\/entitlements/
const SESSIONS_URL = /\/api\/reports\/sessions/
const COACHES_URL = /\/api\/reports\/coaches/
const EXPORT_PAYMENTS_URL = /\/api\/export\/payments/

const REVENUE = {
  window: { start: '2026-11-30T16:00:00Z', end: '2026-12-07T16:00:00Z' },
  totalPaymentCount: 128, totalAmount: '12345.00',
  breakdowns: [
    { saleKind: 'gym_card', paymentCount: 100, totalAmount: '10000.00' },
    { saleKind: 'lesson_package', paymentCount: 28, totalAmount: '2345.00' },
  ],
}
const EMPTY_REVENUE = {
  window: { start: '2026-11-30T16:00:00Z', end: '2026-12-07T16:00:00Z' },
  totalPaymentCount: 0, totalAmount: '0.00',
  breakdowns: [
    { saleKind: 'gym_card', paymentCount: 0, totalAmount: '0.00' },
    { saleKind: 'lesson_package', paymentCount: 0, totalAmount: '0.00' },
  ],
}
const STATS = {
  asOf: '2026-12-06T06:30:00Z', businessDate: '2026-12-06',
  activeMemberProfiles: 120, archivedMemberProfiles: 8, validDurationGymCardCount: 60, usableVisitGymCardCount: 34,
  membersWithGymAccess: 90, futureDurationGymCards: 5, expiredDurationGymCards: 12, exhaustedVisitGymCards: 7,
  voidGymCards: 3, remainingVisitEntries: 210, activeLessonPackageCount: 45, futureLessonPackages: 9,
  expiredLessonPackages: 15, voidLessonPackages: 2, exhaustedLessonPackages: 11, remainingLessons: 180,
  availableLessons: 150, reservedLessons: 30,
}
const SESSION_PAGE = {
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
const COACH_PAGE = {
  items: [{ coachId: '7', coachName: '林教练', completedSessions: 12, attendedMembers: 30 }],
  total: 1, page: 1, pageSize: 20,
}
const CSV_BODY = '﻿收款流水号,会员编号,金额\n1,1062,2345.00\n'
const EXPORT_HEADERS = {
  'content-type': 'text/csv; charset=utf-8',
  'content-disposition': 'attachment; filename="payments.csv"',
}

function errorPayload(message: string, action: string, errorType: string) {
  return { message, action, errorType, requestId: null, recordId: null }
}

/**
 * 拦下四个报表读取接口返回合同形状数据；返回记录到的 revenue 与 sessions 请求查询串。
 * 查询记录都在这里做：同一个 URL 注册第二条 route 时后注册者先匹配，先注册的记录路由会被遮蔽、收不到请求。
 */
async function mockReportsApi(
  page: Page, revenue = REVENUE, sessions = SESSION_PAGE,
): Promise<{ revenueQueries: string[]; sessionQueries: string[] }> {
  const revenueQueries: string[] = []
  const sessionQueries: string[] = []
  await page.route(REVENUE_URL, route => {
    revenueQueries.push(route.request().url().split('?')[1] ?? '')
    route.fulfill({ json: revenue }).catch(() => {})
  })
  await page.route(ENTITLEMENTS_URL, route => route.fulfill({ json: STATS }).catch(() => {}))
  await page.route(SESSIONS_URL, route => {
    sessionQueries.push(route.request().url().split('?')[1] ?? '')
    route.fulfill({ json: sessions }).catch(() => {})
  })
  await page.route(COACHES_URL, route => route.fulfill({ json: COACH_PAGE }).catch(() => {}))
  return { revenueQueries, sessionQueries }
}

/** 打开经营统计页并等四个分区就绪（记分牌金额出现即实收汇总已渲染）；bigTotal 是期望的记分牌大数字。 */
async function openReports(page: Page, bigTotal = '12,345.00'): Promise<void> {
  await page.goto('/admin/reports')
  await expect(page.getByRole('heading', { level: 1, name: '经营统计' })).toBeVisible()
  await expect(page.locator('.board__big')).toHaveText(bigTotal)
}

test('mock：报表页默认范围发出四个读取请求，四张报表与统计时刻都渲染', async ({ page }) => {
  await signIn(page, ADMIN)
  const { revenueQueries } = await mockReportsApi(page)
  await openReports(page)

  // 默认范围：start 是今天往前 6 天、end 是今天加一天（页面含首尾 → 接口前含后不含），只核对形状与先后。
  expect(revenueQueries).toHaveLength(1)
  const params = new URLSearchParams(revenueQueries[0])
  expect(params.get('start')).toMatch(/^\d{4}-\d{2}-\d{2}$/)
  expect(params.get('end')).toMatch(/^\d{4}-\d{2}-\d{2}$/)
  const dayMs = 24 * 60 * 60 * 1000
  expect(Date.parse(`${params.get('end')}T00:00:00Z`)! - Date.parse(`${params.get('start')}T00:00:00Z`)!).toBe(7 * dayMs)

  await expect(page.getByRole('heading', { level: 2, name: '实收汇总' })).toBeVisible()
  await expect(page.getByRole('heading', { level: 2, name: '会员与权益统计' })).toBeVisible()
  await expect(page.getByRole('heading', { level: 2, name: '预约与到课统计' })).toBeVisible()
  await expect(page.getByRole('heading', { level: 2, name: '教练授课统计' })).toBeVisible()
  await expect(page.locator('.board')).toContainText('12,345.00')
  await expect(page.locator('.board')).toContainText('收款笔数')
  // 会员与权益统计：三块指标面板与统计时刻行。
  await expect(page.locator('.stat-grid .sheet.stat')).toHaveCount(3)
  await expect(page.locator('section[aria-labelledby="report-entitlements-title"]')).toContainText('统计时刻')
  await expect(page.locator('section[aria-labelledby="report-entitlements-title"]')).toContainText('120')
  // 课次表 8 列：表头在桌面宽度可见。
  const sessionTable = page.locator('section[aria-labelledby="report-sessions-title"] table')
  await expect(sessionTable.locator('thead th')).toHaveCount(8)
  await expect(sessionTable.locator('tbody tr')).toHaveCount(2)
  // 教练表 4 列。
  const coachTable = page.locator('section[aria-labelledby="report-coaches-title"] table')
  await expect(coachTable.locator('thead th')).toHaveCount(4)
  await expect(coachTable.locator('tbody tr')).toHaveCount(1)
})

test('mock：实收汇总空数据保持固定口径：0.00 元、0 笔、分类两行全零，不出空状态块', async ({ page }) => {
  await signIn(page, ADMIN)
  await mockReportsApi(page, EMPTY_REVENUE)
  await openReports(page, '0.00')

  await expect(page.locator('.board__big')).toHaveText('0.00')
  await expect(page.locator('.board__mid')).toHaveText('0')
  const revenueSection = page.locator('section[aria-labelledby="report-revenue-title"]')
  await expect(revenueSection.locator('.state')).toHaveCount(0)
  const rows = revenueSection.locator('tbody tr')
  await expect(rows).toHaveCount(2)
  await expect(rows.nth(0)).toContainText('健身房卡')
  await expect(rows.nth(0)).toContainText('0.00')
  await expect(rows.nth(1)).toContainText('私教课包')
})

test('mock：课次统计到课率已结算显示百分数、未结算显示破折号，脚注说明口径', async ({ page }) => {
  await signIn(page, ADMIN)
  await mockReportsApi(page)
  await openReports(page)

  const sessionSection = page.locator('section[aria-labelledby="report-sessions-title"]')
  const firstRow = sessionSection.locator('tbody tr').nth(0)
  await expect(firstRow).toContainText('83.33%')
  const secondRow = sessionSection.locator('tbody tr').nth(1)
  await expect(secondRow).toContainText('—')
  await expect(secondRow).not.toContainText('%')
  await expect(sessionSection.locator('.footnote')).toContainText('到课率只在课次已结束')
})

test('mock：课次统计筛选与翻页写回地址栏，后续请求带上筛选参数', async ({ page }) => {
  await signIn(page, ADMIN)
  const { sessionQueries } = await mockReportsApi(page)
  await openReports(page)

  const sessionSection = page.locator('section[aria-labelledby="report-sessions-title"]')
  // 点「已完成」分段并应用：地址栏带 status=completed，下一次请求带同样的筛选。
  await sessionSection.locator('.seg button', { hasText: '已完成' }).click()
  await sessionSection.locator('form[aria-label="筛选课次统计"]').getByRole('button', { name: '应用' }).click()
  await expect(page).toHaveURL(/status=completed/)
  await expect(sessionSection.locator('.pager')).toContainText('共 2 个课次')

  // 在地址栏直接翻页：请求参数带 page=2。
  await page.goto('/admin/reports?status=completed&page=2')
  await expect(sessionSection.locator('.pager')).toBeVisible()
  const last = new URLSearchParams(sessionQueries[sessionQueries.length - 1])
  expect(last.get('status')).toBe('completed')
  expect(last.get('page')).toBe('2')
})

test('mock：导出收款明细保存服务端文件名并显示成功提示条', async ({ page }) => {
  await signIn(page, ADMIN)
  await mockReportsApi(page)
  const downloadPromise = page.waitForEvent('download')
  await page.route(EXPORT_PAYMENTS_URL, route =>
    route.fulfill({ status: 200, body: CSV_BODY, headers: EXPORT_HEADERS }))
  await openReports(page)

  await page.getByRole('button', { name: '导出收款明细' }).click()
  await expect(page.locator('.notice--ok')).toContainText('已导出')
  await expect(page.locator('.notice--ok')).toContainText('payments.csv')
  const download = await downloadPromise
  expect(download.suggestedFilename()).toBe('payments.csv')
  // 下载要消费掉（cancel 不落盘）：Windows + Edge headless 下遗留未处理的 Download 会在 context 关闭时带崩浏览器进程。
  await download.cancel()
  // 成功后按钮恢复可点。
  await expect(page.getByRole('button', { name: '导出收款明细' })).toBeEnabled()
})

test('mock：导出超过上限提示缩小范围，按钮恢复可点后可重试', async ({ page }) => {
  await signIn(page, ADMIN)
  await mockReportsApi(page)
  await page.route(EXPORT_PAYMENTS_URL, route =>
    route.fulfill({ status: 422, json: errorPayload('导出超过 10000 行，请缩小筛选范围', 'continue', 'InvalidInputError') }))
  await openReports(page)

  await page.getByRole('button', { name: '导出收款明细' }).click()
  const notice = page.locator('.notice--warn')
  await expect(notice).toContainText('导出超过 10000 行，请缩小筛选范围')
  // 失败提示带标题写明是哪一种导出失败。
  await expect(page.locator('.notice__title')).toHaveText('导出收款明细失败')
  await expect(page.getByRole('button', { name: '导出收款明细' })).toBeEnabled()
})

test('mock：导出网络失败提示检查网络后重试，按钮恢复可点', async ({ page }) => {
  await signIn(page, ADMIN)
  await mockReportsApi(page)
  // abort 模拟无响应的网络失败：页面应提示「暂时无法连接服务，请检查网络后重试。」（超时映射由 download.test.ts 单测覆盖）。
  await page.route(EXPORT_PAYMENTS_URL, route => route.abort('connectionfailed'))
  await openReports(page)

  await page.getByRole('button', { name: '导出收款明细' }).click()
  await expect(page.locator('.notice--err')).toContainText('暂时无法连接服务，请检查网络后重试。')
  await expect(page.getByRole('button', { name: '导出收款明细' })).toBeEnabled()
  // 恢复网络后重试成功：换成正常响应再点一次。这次会触发真实下载，同样要接住并消费（见上方 cancel 的原因）。
  await page.route(EXPORT_PAYMENTS_URL, route =>
    route.fulfill({ status: 200, body: CSV_BODY, headers: EXPORT_HEADERS }))
  const retryDownload = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出收款明细' }).click()
  await expect(page.locator('.notice--ok')).toContainText('已导出')
  const retriedDownload = await retryDownload
  await retriedDownload.cancel()
})

test('mock：导出无权访问只影响提示条，已加载的四张报表保留', async ({ page }) => {
  await signIn(page, ADMIN)
  await mockReportsApi(page)
  await page.route(EXPORT_PAYMENTS_URL, route =>
    route.fulfill({ status: 403, json: errorPayload('当前角色无权查询此报表', 'continue', 'PermissionDenied') }))
  await openReports(page)

  await page.getByRole('button', { name: '导出收款明细' }).click()
  await expect(page.locator('.notice--err')).toContainText('当前角色无权查询此报表')
  // 四张报表不受影响。
  await expect(page.locator('.board__big')).toHaveText('12,345.00')
  await expect(page.locator('section[aria-labelledby="report-entitlements-title"] .stat-grid .sheet.stat')).toHaveCount(3)
  await expect(page.locator('section[aria-labelledby="report-sessions-title"] tbody tr')).toHaveCount(2)
  await expect(page.locator('section[aria-labelledby="report-coaches-title"] tbody tr')).toHaveCount(1)
})

test('mock：导出教练统计的成功提示显示在教练分区内，页面其他位置没有提示条', async ({ page }) => {
  await signIn(page, ADMIN)
  await mockReportsApi(page)
  await page.route(/\/api\/export\/coaches/, route =>
    route.fulfill({ status: 200, body: '教练编号,教练,完成课次,到课人次\n7,林教练,12,30\n', headers: {
      'content-type': 'text/csv; charset=utf-8',
      'content-disposition': 'attachment; filename="coaches.csv"',
    } }))
  await openReports(page)

  const downloadPromise = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出教练统计' }).click()
  // 提示出现在触发导出的教练分区内：分区里有一条，整页也只这一条。
  await expect(page.locator('section[aria-labelledby="report-coaches-title"] .notice--ok')).toContainText('已导出')
  await expect(page.locator('section[aria-labelledby="report-coaches-title"] .notice--ok')).toContainText('coaches.csv')
  await expect(page.locator('.notice--ok')).toHaveCount(1)
  const download = await downloadPromise
  await download.cancel()
})

test('mock：首次加载失败显示替换式错误态并可重试，其他分区不受影响', async ({ page }) => {
  await signIn(page, ADMIN)
  await mockReportsApi(page)
  // 同一 URL 后注册的 route 先匹配：这条失败/成功分支的路由必须注册在 mockReportsApi 之后，否则被它的固定成功路由遮蔽。
  let failSessions = true
  await page.route(SESSIONS_URL, route => {
    if (failSessions) return route.abort('connectionfailed')
    return route.fulfill({ json: SESSION_PAGE }).catch(() => {})
  })
  await page.goto('/admin/reports')
  await expect(page.getByRole('heading', { level: 1, name: '经营统计' })).toBeVisible()

  const sessionSection = page.locator('section[aria-labelledby="report-sessions-title"]')
  const alert = sessionSection.locator('[role="alert"]')
  await expect(alert).toContainText('预约与到课统计加载失败')
  await expect(alert).toContainText('暂时无法连接服务。请检查网络后重试。')
  // 其他分区正常渲染。
  await expect(page.locator('.board__big')).toHaveText('12,345.00')
  await expect(page.locator('section[aria-labelledby="report-coaches-title"] tbody tr')).toHaveCount(1)

  failSessions = false
  await alert.getByRole('button', { name: '重试' }).click()
  await expect(sessionSection.locator('tbody tr')).toHaveCount(2)
  await expect(alert).toHaveCount(0)
})
