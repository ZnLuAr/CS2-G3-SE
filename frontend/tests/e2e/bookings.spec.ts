import { expect, test } from '@playwright/test'
import { signIn } from './support'

const MEMBER = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const RECEPTIONIST = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
// 预约接口的路径按用途区分：列表带查询串、创建是裸路径、核实以 by-request 开头、动作带子路径。
const LIST_URL = /\/api\/bookings(\?|$)/
const CREATE_URL = /\/api\/bookings$/
const BY_REQUEST_URL = /\/api\/bookings\/by-request\//
const CANCEL_URL = /\/api\/bookings\/\d+\/cancel$/
const CHECKIN_URL = /\/api\/bookings\/\d+\/check-in$/
const MEMBER_URL = /\/api\/members\/\d+$/
const SESSION_URL = /\/api\/sessions\/\d+$/

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/
const STAMP = '2026-11-21T06:30:00Z'
const START = '2099-01-05T02:00:00Z'
const END = '2099-01-05T03:00:00Z'

function sessionView(overrides: Record<string, unknown> = {}) {
  return {
    id: '9001',
    course: { id: '21', name: '体态评估体验课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: STAMP, updatedAt: STAMP },
    coach: { id: '13', name: '李教练', isActive: true, createdAt: STAMP, updatedAt: STAMP },
    room: { id: '4', name: '私教室 B', location: '2 层东区', isActive: true, createdAt: STAMP, updatedAt: STAMP },
    courseName: '体态评估体验课',
    kind: 'private',
    durationMinutes: 60,
    startsAt: START,
    endsAt: END,
    capacity: 1,
    occupiedCount: 0,
    availableCount: 1,
    status: 'scheduled',
    createdAt: STAMP,
    updatedAt: STAMP,
    ...overrides,
  }
}

/** 已开课未下课的课次：行内动作按当前时间判定，开始与结束时间围绕 now 取。 */
function ongoingSession(overrides: Record<string, unknown> = {}) {
  const now = Date.now()
  return sessionView({
    startsAt: new Date(now - 10 * 60000).toISOString(),
    endsAt: new Date(now + 50 * 60000).toISOString(),
    ...overrides,
  })
}

function bookingView(overrides: Record<string, unknown> = {}) {
  return {
    id: '501', memberId: '12', memberName: '顾清言', lessonPackageId: '77',
    session: sessionView(),
    status: 'reserved', bookedAt: '2026-12-01T10:00:00Z', checkedInAt: null, closedAt: null,
    ...overrides,
  }
}

function memberView() {
  return { id: '12', name: '顾清言', phone: '13800000000', status: 'active', archivedAt: null, createdAt: STAMP, updatedAt: STAMP }
}

function pageOf(items: unknown[]) {
  return { items, total: items.length, page: 1, pageSize: 20 }
}

function errorPayload(message: string, errorType = 'HttpError') {
  return { message, action: 'continue', errorType, requestId: null, recordId: null }
}

test('mock：我的预约列表与状态筛选', async ({ page }) => {
  await signIn(page, MEMBER)
  const searches: string[] = []
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    searches.push(url.search)
    const rows = url.searchParams.get('status') === 'cancelled'
      ? [bookingView({ id: '502', status: 'cancelled', closedAt: STAMP })]
      : [bookingView(), bookingView({ id: '503', status: 'checked_in', checkedInAt: STAMP })]
    await route.fulfill({ json: pageOf(rows) })
  })
  await page.goto('/bookings')
  await expect(page).toHaveURL(/\/bookings$/)
  await expect(page.getByRole('heading', { level: 1, name: '我的预约' })).toBeVisible()
  await expect(page.getByRole('banner').getByText('会员', { exact: true })).toBeVisible()
  // 「全部」是默认状态，请求不带 status 参数。
  await expect.poll(() => searches.at(-1)).toBe('?page=1&pageSize=20')
  await expect(page.locator('tbody tr')).toHaveCount(2)
  // 时间两行：日期与时分各一段（浏览器时区 UTC+8，2099-01-05T02:00:00Z 显示为 10:00）。
  await expect(page.locator('tbody tr').nth(0).locator('.c-time .num')).toHaveText('2099-01-05')
  await expect(page.locator('tbody tr').nth(0).locator('.c-time small')).toHaveText('10:00–11:00')
  await expect(page.locator('tbody .badge')).toHaveText(['已预约', '已签到'])
  // 会员视图没有会员列；课程名链接到课次详情。
  await expect(page.locator('thead th')).toHaveText(['时间', '课程', '教练', '状态', '操作'])
  await expect(page.locator('tbody tr').nth(0).getByRole('link', { name: '体态评估体验课' })).toHaveAttribute('href', '/sessions/9001')

  // 点「已取消」：地址栏与请求都带 status=cancelled。
  await page.getByRole('group', { name: '预约状态' }).getByRole('button', { name: '已取消' }).click()
  await expect(page).toHaveURL(/status=cancelled/)
  await expect.poll(() => searches.at(-1)).toBe('?page=1&pageSize=20&status=cancelled')
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(page.locator('tbody .badge')).toHaveText(['已取消'])
  await expect(page.getByLabel('列表概览').getByText('状态 已取消')).toBeVisible()

  // 回到「全部」：默认状态不写 status 参数，地址栏回到不带查询串的 /bookings；
  // 挂载时的查询缓存 30 秒内仍新鲜，切回同一条件命中缓存，不再发请求。
  await page.getByRole('group', { name: '预约状态' }).getByRole('button', { name: '全部' }).click()
  await expect(page).toHaveURL(/\/bookings$/)
  await expect.poll(() => searches.length).toBe(2)
  await expect(page.locator('tbody tr')).toHaveCount(2)
  await expect(page.getByText('时间按浏览器时区显示；日期筛选按门店营业时区计算。')).toBeVisible()
})

test('mock：会员从课次详情预约成功', async ({ page }) => {
  await signIn(page, MEMBER)
  // 列表与创建都落在 /api/bookings：列表 route 先注册，后注册的创建 route 才能优先接住 POST。
  await page.route(LIST_URL, route => route.fulfill({ json: pageOf([bookingView()]) }))
  // 详情接口会被预约成功后的缓存失效重新请求：标志在 POST 应答发出后才置位，重取必然看到已满。
  let booked = false
  await page.route(SESSION_URL, async route => {
    await route.fulfill({ json: sessionView(booked ? { occupiedCount: 1, availableCount: 0 } : {}) })
  })
  let createBody: Record<string, unknown> | null = null
  await page.route(CREATE_URL, async route => {
    if (route.request().method() !== 'POST') { await route.fulfill({ json: pageOf([]) }); return }
    createBody = route.request().postDataJSON() as Record<string, unknown>
    booked = true
    await route.fulfill({ json: bookingView() })
  })
  await page.goto('/sessions/9001')
  await expect(page.locator('dl.kv')).toBeVisible()

  // 会员对未开始的已排课课次看到唯一的「预约」主按钮。
  const panel = page.locator('.booking-panel')
  await expect(panel).toBeVisible()
  await expect(panel.getByRole('button', { name: '预约' })).toBeVisible()
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)

  await panel.getByRole('button', { name: '预约' }).click()
  const dialog = page.getByRole('dialog', { name: '确认预约该课次？' })
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('课程《体态评估体验课》')
  await expect(dialog).toContainText('课次编号 9001')
  await expect(dialog).toContainText('余位 1')
  // 不填课包编号不发请求，错误提示在输入框下。
  await dialog.getByRole('button', { name: '确认预约' }).click()
  await expect(page.locator('#book-package-id-error')).toHaveText('请填写课包编号。')
  expect(createBody).toBeNull()

  await page.locator('#book-package-id').fill('77')
  await dialog.getByRole('button', { name: '确认预约' }).click()
  // 正文断言落在提示条的段落上：动作区的「查看我的预约」链接文字不并入 toHaveText 的全文比较。
  await expect(page.locator('.notice--ok p')).toHaveText('已预约。')
  expect(createBody).toMatchObject({ memberId: '12', sessionId: '9001', lessonPackageId: '77' })
  expect(String(createBody!.requestId)).toMatch(UUID_RE)
  // 提交成功后对话框关闭；详情重取后余位 0 且「已满」，预约按钮不再显示。
  await expect(dialog).toBeHidden()
  await expect(page.locator('dl.kv').getByText('已满')).toBeVisible()
  await expect(page.locator('.booking-panel button')).toHaveCount(0)
  await expect(page.locator('.btn-primary:visible')).toHaveCount(0)

  await page.getByRole('link', { name: '查看我的预约' }).click()
  await expect(page).toHaveURL(/\/bookings$/)
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(page.locator('tbody .badge')).toHaveText(['已预约'])
})

test('mock：满员课次显示已满，预约被拒的说明显示在对话框内', async ({ page }) => {
  await signIn(page, MEMBER)
  await page.route(SESSION_URL, route => route.fulfill({ json: sessionView({ occupiedCount: 1, availableCount: 0 }) }))
  let createBody: Record<string, unknown> | null = null
  await page.route(CREATE_URL, async route => {
    if (route.request().method() !== 'POST') { await route.fulfill({ json: pageOf([]) }); return }
    createBody = route.request().postDataJSON() as Record<string, unknown>
    await route.fulfill({ status: 409, json: errorPayload('课次剩余名额不足', 'CapacityExceeded') })
  })
  await page.goto('/sessions/9001')
  await expect(page.locator('dl.kv').getByText('已满')).toBeVisible()
  // 满员的课次仍显示预约入口：提交后由后端拒绝并说明。
  await page.locator('.booking-panel').getByRole('button', { name: '预约' }).click()
  const dialog = page.getByRole('dialog', { name: '确认预约该课次？' })
  await expect(dialog).toBeVisible()
  await page.locator('#book-package-id').fill('77')
  await dialog.getByRole('button', { name: '确认预约' }).click()
  // 409 加 CapacityExceeded 被页面映射为带去向说明的固定文案，不透传服务端原文。
  await expect(dialog.locator('.notice--err')).toHaveText('该课次已满。候补功能随后开放。')
  // 对话框不关闭，输入保留，可以换课包再试。
  await expect(dialog).toBeVisible()
  await expect(page.locator('#book-package-id')).toHaveValue('77')
  expect(createBody).toMatchObject({ memberId: '12', sessionId: '9001', lessonPackageId: '77' })
})

test('mock：重复预约提示已有记录', async ({ page }) => {
  await signIn(page, MEMBER)
  await page.route(SESSION_URL, route => route.fulfill({ json: sessionView() }))
  await page.route(CREATE_URL, async route => {
    if (route.request().method() !== 'POST') { await route.fulfill({ json: pageOf([]) }); return }
    await route.fulfill({ status: 409, json: errorPayload('该课次已有本人的预约记录。', 'DuplicateBooking') })
  })
  await page.goto('/sessions/9001')
  await page.locator('.booking-panel').getByRole('button', { name: '预约' }).click()
  const dialog = page.getByRole('dialog', { name: '确认预约该课次？' })
  await expect(dialog).toBeVisible()
  await page.locator('#book-package-id').fill('77')
  await dialog.getByRole('button', { name: '确认预约' }).click()
  await expect(dialog.locator('.notice--err')).toHaveText('该课次已有本人的预约记录。')
  await expect(dialog).toBeVisible()
  await expect(page.locator('#book-package-id')).toHaveValue('77')
})

test('mock：取消预约确认与结果', async ({ page }) => {
  await signIn(page, MEMBER)
  // 取消成功后列表缓存失效并重取：标志在 POST 应答发出后才置位，重取必然看到已取消。
  let cancelled = false
  await page.route(LIST_URL, async route => {
    const row = cancelled ? bookingView({ status: 'cancelled', closedAt: STAMP }) : bookingView()
    await route.fulfill({ json: pageOf([row]) })
  })
  let cancelPath = ''
  let cancelBody: Record<string, unknown> | null = null
  await page.route(CANCEL_URL, async route => {
    cancelPath = new URL(route.request().url()).pathname
    cancelBody = route.request().postDataJSON() as Record<string, unknown>
    cancelled = true
    await route.fulfill({ json: bookingView({ status: 'cancelled', closedAt: STAMP }) })
  })
  await page.goto('/bookings')
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(page.locator('tbody tr').nth(0).getByRole('button', { name: '取消预约' })).toBeVisible()

  await page.locator('tbody tr').nth(0).getByRole('button', { name: '取消预约' }).click()
  const dialog = page.getByRole('dialog', { name: '取消预约' })
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('课程《体态评估体验课》')
  await expect(dialog).toContainText('取消后释放课包占用，课节不扣除。')
  await dialog.getByRole('button', { name: '取消预约' }).click()
  await expect(page.locator('.notice--ok')).toHaveText('预约已取消。')
  expect(cancelPath).toBe('/api/bookings/501/cancel')
  expect(String(cancelBody!.requestId)).toMatch(UUID_RE)
  // 重取后的列表：徽标换成已取消，行内不再有动作按钮。
  await expect(page.locator('tbody .badge')).toHaveText(['已取消'])
  await expect(page.locator('tbody .booking-actions button')).toHaveCount(0)
})

test('mock：预约结果未知待核实面板', async ({ page }) => {
  const requestId = '3f9d1c2e-8a4b-4c7d-9e2f-1a5b7c9d3e4f'
  await signIn(page, MEMBER)
  // 预置一条预约提交的待核实记录（模拟提交后响应丢失留下的记录）。
  await page.addInitScript(([id]) => {
    sessionStorage.setItem(`gym.pending.7.book.${id}`, JSON.stringify({
      requestId: id, operation: 'book',
      input: { memberId: '12', sessionId: '9001', lessonPackageId: '77' },
      savedAt: '2026-12-09T00:00:00Z',
    }))
  }, [requestId])
  let queries = 0
  await page.route(BY_REQUEST_URL, async route => {
    queries += 1
    if (queries === 1) await route.fulfill({ status: 404, json: errorPayload('没有找到对应的请求记录', 'NotFound') })
    else await route.fulfill({ json: bookingView() })
  })
  let writes = 0
  await page.route(CREATE_URL, async route => {
    if (route.request().method() !== 'POST') { await route.fulfill({ json: pageOf([]) }); return }
    writes += 1
    await route.fulfill({ json: bookingView() })
  })
  await page.route(LIST_URL, route => route.fulfill({ json: pageOf([]) }))
  await page.goto('/bookings')

  // 进入处理页自动按编号核实一次：查不到停在待核实面板，不重发预约。
  const panel = page.locator('.notice--warn', { hasText: '预约结果待核实' })
  await expect(panel).toBeVisible()
  await expect(panel).toContainText('课次 9001，提交结果还没有核实')
  await expect(panel).toContainText('刚刚查询过，还没有查到这次提交的结果')
  await expect(panel.getByRole('button', { name: '再查一次' })).toBeVisible()
  await expect.poll(() => queries).toBe(1)

  // 「再查一次」只发 GET；查到后给出结论、清除记录、面板消失。
  await panel.getByRole('button', { name: '再查一次' }).click()
  await expect(page.locator('.notice--ok')).toHaveText('预约已生效。')
  await expect(panel).toHaveCount(0)
  expect(queries).toBe(2)
  expect(writes).toBe(0)
})

test('mock：前台选会员后代预约与筛选', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const searches: string[] = []
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    searches.push(url.search)
    await route.fulfill({ json: pageOf([]) })
  })
  await page.route(MEMBER_URL, route => route.fulfill({ json: memberView() }))
  let createBody: Record<string, unknown> | null = null
  await page.route(CREATE_URL, async route => {
    if (route.request().method() !== 'POST') { await route.fulfill({ json: pageOf([]) }); return }
    createBody = route.request().postDataJSON() as Record<string, unknown>
    await route.fulfill({ json: bookingView() })
  })
  await page.goto('/front/bookings')
  await expect(page).toHaveURL(/\/front\/bookings$/)
  await expect(page.getByRole('heading', { level: 1, name: '预约办理' })).toBeVisible()

  // 左栏选人面板：编号提交后查询会员资料并进入代预约表单。
  await page.locator('#picker-member-id').fill('12')
  await page.getByRole('button', { name: '查询预约' }).click()
  const context = page.locator('.booking-context')
  await expect(context.locator('.num')).toHaveText('12')
  await expect(context).toContainText('顾清言')
  await expect(context.locator('.badge')).toHaveText('有效')

  // 代预约表单提交后确认框展示会员、课次与课包摘要。
  await page.locator('#front-session-id').fill('9001')
  await page.locator('#front-package-id').fill('77')
  await page.getByRole('button', { name: '代预约' }).click()
  const dialog = page.getByRole('dialog', { name: '确认为该会员预约此课次？' })
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('会员：顾清言（编号 12）')
  await expect(dialog).toContainText('课次编号 9001')
  await expect(dialog).toContainText('课包编号 77')
  await dialog.getByRole('button', { name: '确认预约' }).click()
  await expect(page.locator('.notice--ok')).toHaveText('已预约。')
  expect(createBody).toMatchObject({ memberId: '12', sessionId: '9001', lessonPackageId: '77' })
  await expect(page.locator('#front-session-id')).toHaveValue('')
  await expect(page.locator('#front-package-id')).toHaveValue('')

  // 右栏按会员编号筛选：地址栏与请求都带 memberId，记分牌摘要复述条件。
  await page.locator('#booking-filter-member').fill('12')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect(page).toHaveURL(/memberId=12/)
  await expect.poll(() => searches.at(-1)).toBe('?page=1&pageSize=20&memberId=12')
  await expect(page.getByLabel('列表概览').getByText('会员 12')).toBeVisible()
})

test('mock：前台代取消与代签到', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  // 一条未开课（代取消）、一条已开课未下课（代签到）。
  await page.route(LIST_URL, route => route.fulfill({ json: pageOf([bookingView({ id: '501' }), bookingView({ id: '502', session: ongoingSession() })]) }))
  let cancelPath = ''
  await page.route(CANCEL_URL, async route => {
    cancelPath = new URL(route.request().url()).pathname
    await route.fulfill({ json: bookingView({ id: '501', status: 'cancelled', closedAt: STAMP }) })
  })
  let checkinPath = ''
  await page.route(CHECKIN_URL, async route => {
    checkinPath = new URL(route.request().url()).pathname
    await route.fulfill({ json: bookingView({ id: '502', status: 'checked_in', checkedInAt: STAMP }) })
  })
  await page.goto('/front/bookings')
  await expect(page.locator('tbody tr')).toHaveCount(2)
  await expect(page.locator('thead th')).toHaveText(['时间', '会员', '课程', '教练', '状态', '操作'])

  // 代取消：确认框正文含会员姓名与取消影响。
  await page.locator('tbody tr').nth(0).getByRole('button', { name: '代取消' }).click()
  const cancelDialog = page.getByRole('dialog', { name: '取消预约' })
  await expect(cancelDialog).toBeVisible()
  await expect(cancelDialog).toContainText('会员 顾清言')
  await expect(cancelDialog).toContainText('取消后释放课包占用，课节不扣除。')
  await cancelDialog.getByRole('button', { name: '代取消' }).click()
  await expect(page.locator('.notice--ok')).toHaveText('预约已取消。')
  expect(cancelPath).toBe('/api/bookings/501/cancel')

  // 代签到：确认框正文含会员、课程与时间，确认后调签到路由。
  await page.locator('tbody tr').nth(1).getByRole('button', { name: '代签到' }).click()
  const checkinDialog = page.getByRole('dialog', { name: '确认到场签到？' })
  await expect(checkinDialog).toBeVisible()
  await expect(checkinDialog).toContainText('会员 顾清言')
  await expect(checkinDialog).toContainText('课程《体态评估体验课》')
  await checkinDialog.getByRole('button', { name: '签到', exact: true }).click()
  await expect(page.locator('.notice--ok')).toHaveText('已签到。')
  expect(checkinPath).toBe('/api/bookings/502/check-in')
})

test('mock：会员签到入口', async ({ page }) => {
  await signIn(page, MEMBER)
  // 三条记录覆盖三种入口：未开课（取消预约）、进行中（签到）、已完成（没有动作）。
  await page.route(LIST_URL, route => route.fulfill({ json: pageOf([
    bookingView({ id: '501' }),
    bookingView({ id: '502', session: ongoingSession() }),
    bookingView({ id: '503', status: 'completed', closedAt: STAMP }),
  ]) }))
  let checkinPath = ''
  await page.route(CHECKIN_URL, async route => {
    checkinPath = new URL(route.request().url()).pathname
    await route.fulfill({ json: bookingView({ id: '502', status: 'checked_in', checkedInAt: STAMP }) })
  })
  await page.goto('/bookings')
  await expect(page.locator('tbody tr')).toHaveCount(3)
  await expect(page.locator('tbody tr').nth(0).locator('.booking-actions button')).toHaveText('取消预约')
  await expect(page.locator('tbody tr').nth(1).locator('.booking-actions button')).toHaveText('签到')
  await expect(page.locator('tbody tr').nth(2).locator('.booking-actions button')).toHaveCount(0)
  await expect(page.locator('tbody tr').nth(2).locator('.badge')).toHaveText('已完成')

  await page.locator('tbody tr').nth(1).getByRole('button', { name: '签到' }).click()
  const dialog = page.getByRole('dialog', { name: '确认到场签到？' })
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('课程《体态评估体验课》')
  await dialog.getByRole('button', { name: '签到', exact: true }).click()
  await expect(page.locator('.notice--ok')).toHaveText('已签到。')
  expect(checkinPath).toBe('/api/bookings/502/check-in')
})
