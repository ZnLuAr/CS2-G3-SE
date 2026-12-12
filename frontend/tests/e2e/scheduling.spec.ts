import { expect, test, type Page } from '@playwright/test'
import { signIn } from './support'

/**
 * 排课管理页（管理员）与取消、结束课次的浏览器用例，全部用 page.route 拦截接口、给模拟响应。
 * 登录态与角色照 schedule.spec.ts 的做法写进 sessionStorage；浏览器时区固定 UTC+8（见 playwright.config.ts）。
 */

const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }

// 列表与创建接口的路径不带编号，名单接口带 /bookings。
const LIST_URL = /\/api\/sessions(\?|$)/
const CREATE_URL = /\/api\/sessions$/
const BOOKINGS_URL = /\/api\/sessions\/\d+\/bookings(\?|$)/
const CANCEL_URL = /\/api\/sessions\/\d+\/cancel$/
const COMPLETE_URL = /\/api\/sessions\/\d+\/complete$/
const BY_REQUEST_URL = /\/api\/sessions\/by-request\//
// 创建课次表单的三个候选下拉各自的接口；筛选条的教练与场地下拉也用教练、场地这两个接口。
const COURSE_URL = /\/api\/courses(\?|$)/
const COACH_URL = /\/api\/coaches(\?|$)/
const ROOM_URL = /\/api\/rooms(\?|$)/

const STAMP = '2026-11-21T06:30:00Z'
// 已经下课的课次（UTC+8 显示为 2020-01-05 10:00–11:00）：取消与结束课次的入口对它可用。
const PAST_START = '2020-01-05T02:00:00Z'
const PAST_END = '2020-01-05T03:00:00Z'
const FUTURE_START = '2099-01-05T02:00:00Z'
const FUTURE_END = '2099-01-05T03:00:00Z'
const CONFLICT = '教练或场地在该时段已有课次，请调整时间。'
const UNSETTLED = '仍有已预约或已签到的学员，结算后才能结束课次'

/** 一条候选记录（课程模板、教练、场地共用 id、name、isActive 与时间戳，差异字段用 extra 覆盖）。 */
function option(id: string, name: string, extra: Record<string, unknown> = {}) {
  return { id, name, isActive: true, createdAt: STAMP, updatedAt: STAMP, ...extra }
}

const COURSE = option('21', '体态评估体验课', { description: null, kind: 'private', durationMinutes: 60 })
const COACHES = [option('13', '李教练'), option('5', '王教练')]
const ROOMS = [option('4', '私教室 B', { location: '2 层东区' }), option('7', '私教室 A', { location: null })]

function session(overrides: Record<string, unknown> = {}) {
  return {
    id: '9001',
    course: { id: '21', name: '体态评估体验课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: STAMP, updatedAt: STAMP },
    coach: COACHES[0],
    room: ROOMS[0],
    courseName: '体态评估体验课',
    kind: 'private',
    durationMinutes: 60,
    startsAt: PAST_START,
    endsAt: PAST_END,
    capacity: 1,
    occupiedCount: 1,
    availableCount: 0,
    status: 'scheduled',
    createdAt: STAMP,
    updatedAt: STAMP,
    ...overrides,
  }
}

// 排课管理页的三条记录：一条已经下课、一条还没上课、一条已完成（教练与场地各不相同，供筛选分支用）。
const PAST = session()
const FUTURE = session({ id: '9002', startsAt: FUTURE_START, endsAt: FUTURE_END })
const DONE = session({ id: '9003', status: 'completed', coach: COACHES[1], room: ROOMS[1] })

function pageOf(items: unknown[], total = items.length) {
  return { items, total, page: 1, pageSize: 20 }
}

function errorPayload(message: string, action: string, errorType: string) {
  return { message, action, errorType, requestId: null, recordId: null }
}

/** 拦下创建课次表单要用的三个候选下拉接口：课程模板、教练、场地。 */
async function stubCandidates(page: Page): Promise<void> {
  await page.route(COURSE_URL, route => route.fulfill({ json: pageOf([COURSE], 1) }))
  await page.route(COACH_URL, route => route.fulfill({ json: pageOf(COACHES, 2) }))
  await page.route(ROOM_URL, route => route.fulfill({ json: pageOf(ROOMS, 2) }))
}

/** 填好创建课次表单的三项选择与开始时间（datetime-local 按浏览器时区 UTC+8 解释），不提交。
 *  候选下拉的选项文字是「名称（编号）」，value 是编号，这里按编号选。 */
async function fillCreateForm(page: Page): Promise<void> {
  await page.locator('#session-create-course').selectOption('21')
  await page.locator('#session-create-coach').selectOption('13')
  await page.locator('#session-create-room').selectOption('4')
  await page.locator('#session-create-start').fill('2099-01-05T10:00')
}

test('mock 管理员排课列表与筛选', async ({ page }) => {
  await signIn(page, ADMIN)
  // 筛选条的教练与场地下拉也读候选接口，进页面前一并拦下，否则读取失败、下拉没有选项。
  await stubCandidates(page)
  const searches: string[] = []
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    searches.push(url.search)
    const status = url.searchParams.get('status')
    const coachId = url.searchParams.get('coachId')
    const roomId = url.searchParams.get('roomId')
    const start = url.searchParams.get('start')
    const end = url.searchParams.get('end')
    let rows = [PAST, FUTURE, DONE]
    if (status) rows = rows.filter(row => row.status === status)
    if (coachId) rows = rows.filter(row => row.coach.id === coachId)
    if (roomId) rows = rows.filter(row => row.room.id === roomId)
    // 日期窗口前含后不含：按开始时间的日期落在 [start, end) 内过滤，模拟记录的日期与窗口同为 UTC 日期。
    if (start) rows = rows.filter(row => row.startsAt.slice(0, 10) >= start)
    if (end) rows = rows.filter(row => row.startsAt.slice(0, 10) < end)
    await route.fulfill({ json: pageOf(rows) })
  })
  await page.goto('/admin/sessions')

  // 默认查全部状态：地址栏不带参数，请求也不带 status；页面是六列表格与记分牌。
  await expect(page).toHaveURL(/\/admin\/sessions$/)
  await expect.poll(() => searches.at(-1)).toBe('?page=1&pageSize=20')
  await expect(page.getByRole('heading', { level: 1, name: '排课管理' })).toBeVisible()
  await expect(page.locator('thead th')).toHaveText(['时间', '课程', '教练', '场地', '名额', '状态'])
  await expect(page.locator('tbody tr')).toHaveCount(3)
  await expect(page.locator('tbody tr').nth(0).locator('td.c-seats')).toHaveText('1 / 1')
  await expect(page.locator('tbody .badge')).toHaveText(['已排课', '已排课', '已完成'])
  await expect(page.getByText('共 3 节课次')).toBeVisible()

  // 点「已完成」：地址栏与请求都带 status=completed，表格只剩已完成的一条。
  await page.getByRole('button', { name: '已完成' }).click()
  await expect(page).toHaveURL(/status=completed/)
  await expect(page.locator('tbody .badge')).toHaveText(['已完成'])
  await expect.poll(() => searches.at(-1)).toBe('?page=1&pageSize=20&status=completed')

  // 回到全部，选教练：下拉选中后立即生效，请求带 coachId。选项文字是教练姓名、value 是编号。
  await page.getByRole('button', { name: '全部' }).click()
  await expect(page.locator('tbody tr')).toHaveCount(3)
  await page.locator('#schedule-filter-coach').selectOption('13')
  await expect(page).toHaveURL(/coachId=13/)
  await expect(page.locator('tbody tr')).toHaveCount(2)
  await expect.poll(() => searches.at(-1)).toBe('?page=1&pageSize=20&coachId=13')

  // 选场地：排课管理页比课表多这一个筛选，请求带 roomId。
  await page.locator('#schedule-filter-room').selectOption('4')
  await expect(page).toHaveURL(/roomId=4/)
  await expect(page.locator('tbody tr')).toHaveCount(2)
  await expect.poll(() => searches.at(-1)).toBe('?page=1&pageSize=20&coachId=13&roomId=4')

  // 填日期窗口点查询：请求的结束日期比地址栏大一天（前含后不含），三项条件一起生效。
  await page.getByLabel('开始日期').fill('2020-01-05')
  await page.getByLabel('结束日期').fill('2020-01-06')
  await page.getByRole('button', { name: '查询' }).click()
  await expect(page).toHaveURL(/start=2020-01-05&end=2020-01-06/)
  await expect.poll(() => searches.at(-1))
    .toBe('?page=1&pageSize=20&start=2020-01-05&end=2020-01-07&coachId=13&roomId=4')
  await expect(page.locator('tbody tr')).toHaveCount(1)
})

test('mock 创建课次成功刷新列表', async ({ page }) => {
  await signIn(page, ADMIN)
  const bodies: string[] = []
  let listLoads = 0
  await page.route(LIST_URL, async route => {
    listLoads += 1
    await route.fulfill({ json: pageOf([]) })
  })
  await stubCandidates(page)
  await page.route(CREATE_URL, async route => {
    bodies.push(route.request().postData() ?? '')
    await route.fulfill({ json: session({ id: '9010', courseName: '拉伸放松', startsAt: FUTURE_START, endsAt: FUTURE_END }) })
  })
  await page.goto('/admin/sessions')
  await expect(page.getByRole('heading', { level: 2, name: '还没有课次' })).toBeVisible()
  expect(listLoads).toBe(1)

  await fillCreateForm(page)
  await page.getByRole('button', { name: '创建课次' }).click()

  // 请求体带请求编号，起止时间按 UTC+8 换算成 UTC（2099-01-05 10:00 本地时间是 02:00Z）。
  await expect.poll(() => bodies.length).toBe(1)
  const body = JSON.parse(bodies[0]!) as Record<string, unknown>
  expect(body.startsAt).toBe('2099-01-05T02:00:00.000Z')
  expect(body.endsAt).toBe('2099-01-05T03:00:00.000Z')
  expect(typeof body.requestId).toBe('string')

  // 创建成功：说明与新课次卡出现，列表缓存失效后重新读取。
  await expect(page.getByText('已创建课次')).toBeVisible()
  await expect(page.getByText('新课次')).toBeVisible()
  await expect.poll(() => listLoads).toBeGreaterThan(1)
})

test('mock 创建课次撞期展示错误', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, route => route.fulfill({ json: pageOf([]) }))
  await stubCandidates(page)
  await page.route(CREATE_URL, route => route.fulfill({ status: 409, json: errorPayload('教练时间冲突', 'continue', 'ScheduleConflict') }))
  await page.goto('/admin/sessions')
  await expect(page.locator('#session-create-course')).toBeVisible()

  await fillCreateForm(page)
  await page.getByRole('button', { name: '创建课次' }).click()

  // 撞期用固定的说明显示在表单顶部，已填内容保留；改了时间说明撤掉，可以再次提交。
  const form = page.locator('form[aria-label="创建课次"]')
  await expect(form.locator('.notice--err')).toContainText(CONFLICT)
  expect(await page.locator('#session-create-start').inputValue()).toBe('2099-01-05T10:00')
  await page.locator('#session-create-start').fill('2099-01-06T10:00')
  await expect(form.locator('.notice--err')).toHaveCount(0)
})

test('mock 创建课次结果未知进入待核实面板', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, route => route.fulfill({ json: pageOf([]) }))
  await stubCandidates(page)
  await page.route(CREATE_URL, route => route.abort())
  await page.goto('/admin/sessions')
  await expect(page.locator('#session-create-course')).toBeVisible()

  await fillCreateForm(page)
  await page.getByRole('button', { name: '创建课次' }).click()

  // 结果未知：待核实面板出现，只提供再查一次与去列表查看，不重新提交。
  const panel = page.locator('.notice--warn')
  await expect(panel).toContainText('排课结果待核实')
  // 面板摘要用短时间格式（MM-DD HH:mm）：2099-01-05 10:00（UTC+8）显示为 01-05 10:00。
  await expect(panel).toContainText('01-05 10:00 开始的课次')
  await expect(panel.getByRole('button', { name: '再查一次' })).toBeVisible()
  await expect(panel.getByRole('button', { name: '去列表查看' })).toBeVisible()

  // 「再查一次」按请求编号查询，查不到（404）时说明改从列表核对。
  await page.route(BY_REQUEST_URL, route => route.fulfill({ status: 404, json: errorPayload('查不到该请求', 'continue', 'NotFound') }))
  await panel.getByRole('button', { name: '再查一次' }).click()
  await expect(panel).toContainText('核实不到该请求的结果，请稍后再查或刷新列表。')
})

test('mock 取消课次确认对话框含已约人数', async ({ page }) => {
  await signIn(page, ADMIN)
  let cancelLoads = 0
  await page.route(LIST_URL, async route => {
    cancelLoads += 1
    await route.fulfill({ json: pageOf([PAST]) })
  })
  await page.route(BOOKINGS_URL, route => route.fulfill({ json: { items: [], total: 2, page: 1, pageSize: 1 } }))
  await page.route(CANCEL_URL, route => route.fulfill({ json: session({ status: 'cancelled' }) }))
  await page.goto('/admin/sessions')
  await page.locator('tbody tr').first().click()

  await page.getByRole('button', { name: '取消课次' }).click()
  const dialog = page.locator('dialog')
  await expect(dialog).toBeVisible()
  await expect(dialog.locator('.dialog__title')).toHaveText('取消课次')
  // 正文写明是哪节课次、当前已约多少人（打开对话框时读名单接口的总数）与取消后的影响。
  await expect(dialog.locator('.dialog__message')).toHaveText(
    '课次编号 9001，体态评估体验课，2020-01-05 10:00–11:00。该课次当前已约 2 人。取消后：预约将被取消并释放课包占用，候补队列将关闭。')

  await dialog.getByRole('button', { name: '确认取消' }).click()
  await expect(page.getByText('已取消课次')).toBeVisible()
  await expect(page.locator('dialog')).toHaveCount(0)
  // 服务端确认取消后列表缓存失效，重新读取。
  await expect.poll(() => cancelLoads).toBeGreaterThan(1)
})

test('mock 结束课次仍有学员时提示去结算', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, route => route.fulfill({ json: pageOf([PAST]) }))
  await page.route(COMPLETE_URL, route => route.fulfill({ status: 409, json: errorPayload(UNSETTLED, 'continue', 'InvalidState') }))
  await page.goto('/admin/sessions')
  await page.locator('tbody tr').first().click()

  await page.getByRole('button', { name: '结束课次' }).click()
  const dialog = page.locator('dialog')
  await expect(dialog.locator('.dialog__title')).toHaveText('结束课次')
  await expect(dialog.locator('.dialog__message'))
    .toHaveText('课次编号 9001，体态评估体验课，2020-01-05 10:00–11:00。结束后不能再预约或签到。')
  await dialog.getByRole('button', { name: '确认结束' }).click()

  // 被拒绝：错误说明带后端原因，管理员在到课管理的名单页办理结算。
  const notice = page.locator('.notice--err')
  await expect(notice.locator('.notice__title')).toHaveText('没有结束课次')
  await expect(notice).toContainText(UNSETTLED)
  await expect(notice.getByRole('link', { name: '去名单页结算' })).toHaveAttribute('href', '/admin/attendance/sessions/9001')
})
