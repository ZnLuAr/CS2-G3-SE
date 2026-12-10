import { expect, test } from '@playwright/test'
import { signIn } from './support'

const MEMBER = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const RECEPTIONIST = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const COACH = { accountId: '3', role: 'coach', memberId: null, coachId: '13' }
// 候补接口的路径按用途区分：列表带查询串、加入是裸路径、核实以 by-request 开头、详情与退出带编号。
const LIST_URL = /\/api\/waitlist(\?|$)/
const CREATE_URL = /\/api\/waitlist$/
const BY_REQUEST_URL = /\/api\/waitlist\/by-request\//
const LEAVE_URL = /\/api\/waitlist\/\d+\/leave$/
const DETAIL_URL = /\/api\/waitlist\/\d+$/
// 关联接口：教练页的人数汇总、前台选人、预约与课次详情。
const SUMMARY_URL = /\/api\/sessions\/\d+\/waitlist-summary$/
const SESSION_LIST_URL = /\/api\/sessions(\?|$)/
const SESSION_DETAIL_URL = /\/api\/sessions\/\d+$/
const MEMBER_URL = /\/api\/members\/\d+$/
const BOOKING_CREATE_URL = /\/api\/bookings$/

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

function bookingView(overrides: Record<string, unknown> = {}) {
  return {
    id: '501', memberId: '12', memberName: '顾清言', lessonPackageId: '77',
    session: sessionView(),
    status: 'reserved', bookedAt: '2026-12-01T10:00:00Z', checkedInAt: null, closedAt: null,
    ...overrides,
  }
}

function waitlistView(overrides: Record<string, unknown> = {}) {
  return {
    id: '5001', memberId: '12', sessionId: '9001', lessonPackageId: '34',
    status: 'waiting', bookingId: null, joinedAt: '2026-12-08T09:30:00Z', closedAt: null, queuePosition: 2,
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

test('mock：我的候补列表与状态筛选', async ({ page }) => {
  await signIn(page, MEMBER)
  const searches: string[] = []
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    searches.push(url.search)
    const rows = url.searchParams.get('status') === 'cancelled'
      ? [waitlistView({ id: '5002', status: 'cancelled', queuePosition: null })]
      : [waitlistView(), waitlistView({ id: '5003', status: 'promoted', bookingId: '501', queuePosition: null })]
    await route.fulfill({ json: pageOf(rows) })
  })
  await page.goto('/waitlist')
  await expect(page).toHaveURL(/\/waitlist$/)
  await expect(page.getByRole('heading', { level: 1, name: '我的候补' })).toBeVisible()
  await expect(page.getByRole('banner').getByText('会员', { exact: true })).toBeVisible()
  // 「全部」是默认状态，请求不带 status 参数。
  await expect.poll(() => searches.at(-1)).toBe('?page=1&pageSize=20')
  // 会员视图五列；排队中的行有位置与退出入口，转正行的动作是查看正式预约。
  await expect(page.locator('thead th')).toHaveText(['课次', '加入时刻', '状态', '位置', '操作'])
  await expect(page.locator('tbody tr')).toHaveCount(2)
  await expect(page.locator('tbody .badge')).toHaveText(['排队中', '已转正'])
  await expect(page.locator('tbody tr').nth(0).locator('.c-position')).toHaveText('第 2 位')
  await expect(page.locator('tbody tr').nth(1).locator('.c-position')).toHaveText('—')
  await expect(page.locator('tbody tr').nth(0).getByRole('link', { name: '课次 9001' })).toHaveAttribute('href', '/sessions/9001')
  await expect(page.locator('tbody tr').nth(0).getByRole('button', { name: '退出候补' })).toBeVisible()
  await expect(page.locator('tbody tr').nth(1).getByRole('link', { name: '查看正式预约' })).toHaveAttribute('href', '/bookings')
  await expect(page.getByText('候补期间不占用课包课节，转正为预约时才占用。时间按浏览器时区显示。')).toBeVisible()

  // 点「已退出」：地址栏与请求都带 status=cancelled，记分牌摘要复述条件。
  await page.getByRole('group', { name: '候补状态' }).getByRole('button', { name: '已退出' }).click()
  await expect(page).toHaveURL(/status=cancelled/)
  await expect.poll(() => searches.at(-1)).toBe('?page=1&pageSize=20&status=cancelled')
  await expect(page.locator('tbody .badge')).toHaveText(['已退出'])
  await expect(page.locator('tbody .booking-actions button')).toHaveCount(0)
  await expect(page.getByLabel('列表概览').getByText('状态 已退出')).toBeVisible()

  // 回到「全部」：默认状态不写 status 参数；查询缓存 30 秒内仍新鲜，切回同一条件命中缓存不再发请求。
  await page.getByRole('group', { name: '候补状态' }).getByRole('button', { name: '全部' }).click()
  await expect(page).toHaveURL(/\/waitlist$/)
  await expect.poll(() => searches.length).toBe(2)
  await expect(page.locator('tbody tr')).toHaveCount(2)
})

test('mock：退出候补确认与结果', async ({ page }) => {
  await signIn(page, MEMBER)
  // 退出成功后列表缓存失效并重取：标志在 POST 应答发出后才置位，重取必然看到已退出。
  let left = false
  await page.route(LIST_URL, async route => {
    const row = left ? waitlistView({ status: 'cancelled', queuePosition: null }) : waitlistView()
    await route.fulfill({ json: pageOf([row]) })
  })
  let leavePath = ''
  await page.route(LEAVE_URL, async route => {
    leavePath = new URL(route.request().url()).pathname
    left = true
    await route.fulfill({ json: waitlistView({ status: 'cancelled', queuePosition: null }) })
  })
  await page.goto('/waitlist')
  await expect(page.locator('tbody tr')).toHaveCount(1)

  await page.locator('tbody tr').nth(0).getByRole('button', { name: '退出候补' }).click()
  const dialog = page.getByRole('dialog', { name: '退出候补？' })
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('课次编号 9001')
  await expect(dialog).toContainText('退出后释放候补位置，重新加入将排到队尾。')
  await dialog.getByRole('button', { name: '退出候补' }).click()
  await expect(page.locator('.notice--ok')).toHaveText('已退出候补。')
  expect(leavePath).toBe('/api/waitlist/5001/leave')
  // 重取后的列表：徽标换成已退出，行内不再有动作按钮。
  await expect(page.locator('tbody .badge')).toHaveText(['已退出'])
  await expect(page.locator('tbody .booking-actions button')).toHaveCount(0)
})

test('mock：退出结果未知重读确认', async ({ page }) => {
  await signIn(page, MEMBER)
  let leaves = 0
  await page.route(LEAVE_URL, async route => {
    leaves += 1
    // 退出命令的响应丢失：结果未知，页面不重发，改为按候补编号重读详情比对状态。
    await route.fulfill({ status: 503, json: { message: '提交结果未知，请核实', action: 'verify', errorType: 'OutcomeUnknownError', requestId: null, recordId: null } })
  })
  let reads = 0
  await page.route(DETAIL_URL, async route => {
    reads += 1
    // 第一次重读仍在队列中，第二次已退出：面板先陈述「仍在队列中」，再查一次给成功结论。
    await route.fulfill({ json: reads === 1 ? waitlistView() : waitlistView({ status: 'cancelled', queuePosition: null }) })
  })
  await page.route(LIST_URL, route => route.fulfill({ json: pageOf([waitlistView()]) }))
  await page.goto('/waitlist')
  await expect(page.locator('tbody tr')).toHaveCount(1)

  await page.locator('tbody tr').nth(0).getByRole('button', { name: '退出候补' }).click()
  await page.getByRole('dialog', { name: '退出候补？' }).getByRole('button', { name: '退出候补' }).click()
  const panel = page.locator('.notice--warn', { hasText: '退出结果待核实' })
  await expect(panel).toBeVisible()
  await expect(panel).toContainText('刚刚查询过，这条候补仍在队列中。')
  // 核实面板只有「再查一次」，没有重发退出的入口；对话框已收起。
  await expect(panel.getByRole('button')).toHaveCount(1)
  await expect(panel.getByRole('button', { name: '再查一次' })).toBeVisible()
  await expect(page.getByRole('dialog', { name: '退出候补？' })).toBeHidden()
  await expect.poll(() => reads).toBe(1)

  await panel.getByRole('button', { name: '再查一次' }).click()
  await expect(page.locator('.notice--ok')).toHaveText('服务端记录：已退出候补。')
  await expect(panel).toHaveCount(0)
  // 整个流程只发一次退出命令；重读详情只有查询。
  expect(leaves).toBe(1)
  expect(reads).toBe(2)
})

test('mock：满员课次从预约转候补', async ({ page }) => {
  await signIn(page, MEMBER)
  await page.route(SESSION_DETAIL_URL, route => route.fulfill({ json: sessionView() }))
  let bookBody: Record<string, unknown> | null = null
  await page.route(BOOKING_CREATE_URL, async route => {
    if (route.request().method() !== 'POST') { await route.fulfill({ json: pageOf([]) }); return }
    bookBody = route.request().postDataJSON() as Record<string, unknown>
    await route.fulfill({ status: 409, json: errorPayload('课次剩余名额不足', 'CapacityExceeded') })
  })
  let joinBody: Record<string, unknown> | null = null
  await page.route(CREATE_URL, async route => {
    if (route.request().method() !== 'POST') { await route.fulfill({ json: pageOf([]) }); return }
    joinBody = route.request().postDataJSON() as Record<string, unknown>
    await route.fulfill({ json: waitlistView({ queuePosition: 2 }) })
  })
  await page.goto('/sessions/9001')
  await expect(page.locator('dl.kv')).toBeVisible()

  // 先按预约提交：被满员拒绝后同一对话框切到候补确认态，已选课包保留。
  await page.locator('.booking-panel').getByRole('button', { name: '预约' }).click()
  const bookDialog = page.getByRole('dialog', { name: '确认预约该课次？' })
  await expect(bookDialog).toBeVisible()
  await page.locator('#book-package-id').fill('77')
  await bookDialog.getByRole('button', { name: '确认预约' }).click()
  const waitlistDialog = page.getByRole('dialog', { name: '加入候补队列？' })
  await expect(waitlistDialog).toBeVisible()
  await expect(waitlistDialog).toContainText('该课次已满。')
  await expect(waitlistDialog).toContainText('是否加入候补队列？')
  await expect(waitlistDialog).toContainText('候补期间不占用课包课节，转正为预约时才占用。')
  await expect(page.locator('#book-package-id')).toHaveValue('77')

  // 候补确认用新的请求编号（两步不共享事务，不复用预约提交的编号）。
  await waitlistDialog.getByRole('button', { name: '加入候补' }).click()
  await expect(page.locator('.notice--ok p')).toHaveText('已加入候补，当前第 2 位。')
  await expect(waitlistDialog).toBeHidden()
  expect(bookBody).toMatchObject({ memberId: '12', sessionId: '9001', lessonPackageId: '77' })
  expect(joinBody).toMatchObject({ memberId: '12', sessionId: '9001', lessonPackageId: '77' })
  expect(String(bookBody!.requestId)).toMatch(UUID_RE)
  expect(String(joinBody!.requestId)).toMatch(UUID_RE)
  expect(joinBody!.requestId).not.toBe(bookBody!.requestId)
  // 成功结论带「查看我的候补」入口；入队不占容量，课次余位显示不变。
  await expect(page.getByRole('link', { name: '查看我的候补' })).toHaveAttribute('href', '/waitlist')
})

test('mock：候补加入结果未知待核实面板', async ({ page }) => {
  await signIn(page, MEMBER)
  // 满员课次打开预约对话框直接进入候补确认态。
  await page.route(SESSION_DETAIL_URL, route => route.fulfill({ json: sessionView({ occupiedCount: 1, availableCount: 0 }) }))
  // 列表 route 先注册，后注册的创建 route 才能优先接住 POST（两者都匹配裸 /api/waitlist）。
  await page.route(LIST_URL, route => route.fulfill({ json: pageOf([]) }))
  let queries = 0
  await page.route(BY_REQUEST_URL, async route => {
    queries += 1
    if (queries === 1) await route.fulfill({ status: 404, json: errorPayload('没有找到对应的请求记录', 'NotFound') })
    else await route.fulfill({ json: waitlistView({ queuePosition: 2 }) })
  })
  let writes = 0
  await page.route(CREATE_URL, async route => {
    if (route.request().method() !== 'POST') { await route.fulfill({ json: pageOf([]) }); return }
    writes += 1
    await route.fulfill({ status: 503, json: { message: '提交结果未知，请核实', action: 'verify', errorType: 'OutcomeUnknownError', requestId: null, recordId: null } })
  })
  await page.goto('/sessions/9001')
  await expect(page.locator('dl.kv').getByText('已满')).toBeVisible()

  await page.locator('.booking-panel').getByRole('button', { name: '预约' }).click()
  const dialog = page.getByRole('dialog', { name: '加入候补队列？' })
  await expect(dialog).toBeVisible()
  await page.locator('#book-package-id').fill('77')
  await dialog.getByRole('button', { name: '加入候补' }).click()
  // 结果未知：对话框收起，动作区提示去我的候补页核实，不重发加入。
  await expect(page.locator('.booking-panel .notice--warn p')).toHaveText('候补提交结果还没有核实。请到我的候补页核实结果，不要重复提交。')

  // 去我的候补：页面自己存下的待核实记录在挂载时恢复，自动按编号核实一次，查不到停在待核实面板。
  await page.getByRole('link', { name: '查看我的候补' }).click()
  await expect(page).toHaveURL(/\/waitlist$/)
  const panel = page.locator('.notice--warn', { hasText: '候补结果待核实' })
  await expect(panel).toBeVisible()
  await expect(panel).toContainText('课次 9001的候补提交结果还没有核实')
  await expect(panel).toContainText('刚刚查询过，还没有查到这次提交的结果')
  await expect(panel.getByRole('button', { name: '再查一次' })).toBeVisible()
  await expect.poll(() => queries).toBe(1)

  // 「再查一次」只发 GET；查到后给出结论、清除记录、面板消失。
  await panel.getByRole('button', { name: '再查一次' }).click()
  await expect(page.locator('.notice--ok')).toHaveText('服务端记录：已加入候补，当前第 2 位。')
  await expect(panel).toHaveCount(0)
  expect(queries).toBe(2)
  expect(writes).toBe(1)
})

test('mock：加入候补收到尚有空位引导回预约', async ({ page }) => {
  await signIn(page, MEMBER)
  let sessionReads = 0
  await page.route(SESSION_DETAIL_URL, async route => {
    sessionReads += 1
    await route.fulfill({ json: sessionView() })
  })
  let books = 0
  await page.route(BOOKING_CREATE_URL, async route => {
    if (route.request().method() !== 'POST') { await route.fulfill({ json: pageOf([]) }); return }
    books += 1
    if (books === 1) await route.fulfill({ status: 409, json: errorPayload('课次剩余名额不足', 'CapacityExceeded') })
    else await route.fulfill({ json: bookingView() })
  })
  await page.route(CREATE_URL, async route => {
    if (route.request().method() !== 'POST') { await route.fulfill({ json: pageOf([]) }); return }
    // 空位在提交间隙被释放：服务端按专用错误类型拒绝入队并说明尚有空位。
    await route.fulfill({ status: 409, json: errorPayload('课次尚有空位，可直接预约。', 'SessionNotFull') })
  })
  await page.goto('/sessions/9001')
  await expect(page.locator('dl.kv')).toBeVisible()

  // 预约被满员拒绝进入候补确认；候补又被「尚有空位」拒绝后切回预约态，课次缓存刷新让余位跟上。
  await page.locator('.booking-panel').getByRole('button', { name: '预约' }).click()
  await page.locator('#book-package-id').fill('77')
  await page.getByRole('dialog', { name: '确认预约该课次？' }).getByRole('button', { name: '确认预约' }).click()
  const waitlistDialog = page.getByRole('dialog', { name: '加入候补队列？' })
  await expect(waitlistDialog).toBeVisible()
  await waitlistDialog.getByRole('button', { name: '加入候补' }).click()
  const bookDialog = page.getByRole('dialog', { name: '确认预约该课次？' })
  await expect(bookDialog).toBeVisible()
  await expect(bookDialog.locator('.notice--err')).toHaveText('课次尚有空位，可直接预约。')
  await expect(bookDialog).toContainText('余位 1')
  await expect(page.locator('#book-package-id')).toHaveValue('77')
  expect(sessionReads).toBeGreaterThanOrEqual(2)

  // 切回预约态后可以直接再次预约成功。
  await bookDialog.getByRole('button', { name: '确认预约' }).click()
  await expect(page.locator('.notice--ok p')).toHaveText('已预约。')
  await expect(bookDialog).toBeHidden()
  expect(books).toBe(2)
})

test('mock：前台代候补与队列筛选', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const searches: string[] = []
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    searches.push(url.search)
    await route.fulfill({ json: pageOf([waitlistView()]) })
  })
  await page.route(MEMBER_URL, route => route.fulfill({ json: memberView() }))
  let joinBody: Record<string, unknown> | null = null
  await page.route(CREATE_URL, async route => {
    if (route.request().method() !== 'POST') { await route.fulfill({ json: pageOf([]) }); return }
    joinBody = route.request().postDataJSON() as Record<string, unknown>
    await route.fulfill({ json: waitlistView({ queuePosition: 2 }) })
  })
  await page.goto('/front/waitlist')
  await expect(page).toHaveURL(/\/front\/waitlist$/)
  await expect(page.getByRole('heading', { level: 1, name: '候补办理' })).toBeVisible()
  await expect(page.getByText('为会员查询与办理候补。')).toBeVisible()

  // 左栏选人面板：编号提交后查询会员资料并进入代候补表单；右栏队列自动带上这位会员的筛选。
  await page.locator('#picker-member-id').fill('12')
  await page.getByRole('button', { name: '办理候补' }).click()
  const context = page.locator('.booking-context')
  await expect(context.locator('.num')).toHaveText('12')
  await expect(context).toContainText('顾清言')
  await expect(context.locator('.badge')).toHaveText('有效')
  await expect(page).toHaveURL(/memberId=12/)
  await expect.poll(() => searches.at(-1)).toBe('?page=1&pageSize=20&memberId=12')
  await expect(page.getByLabel('列表概览').getByText('会员 12')).toBeVisible()

  // 代候补表单提交后确认框展示会员、课次与课包摘要。
  await page.locator('#front-waitlist-session-id').fill('9001')
  await page.locator('#front-waitlist-package-id').fill('77')
  await page.getByRole('button', { name: '代候补', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: '为会员加入候补？' })
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('会员 12')
  await expect(dialog).toContainText('课次 9001')
  await expect(dialog).toContainText('课包 77')
  await expect(dialog).toContainText('候补期间不占用课包课节，转正为预约时才占用。')
  await dialog.getByRole('button', { name: '加入候补' }).click()
  await expect(page.locator('.notice--ok')).toHaveText('已加入候补，当前第 2 位。')
  expect(joinBody).toMatchObject({ memberId: '12', sessionId: '9001', lessonPackageId: '77' })
  expect(String(joinBody!.requestId)).toMatch(UUID_RE)
  await expect(page.locator('#front-waitlist-session-id')).toHaveValue('')
  await expect(page.locator('#front-waitlist-package-id')).toHaveValue('')

  // 右栏状态分段：点击立即写地址栏并按新条件重查（会员筛选保留）。
  await page.getByRole('group', { name: '候补状态' }).getByRole('button', { name: '排队中' }).click()
  await expect(page).toHaveURL(/status=waiting/)
  await expect.poll(() => searches.at(-1)).toBe('?page=1&pageSize=20&status=waiting&memberId=12')
})

test('mock：前台代退出', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  let left = false
  await page.route(LIST_URL, async route => {
    const row = left ? waitlistView({ status: 'cancelled', queuePosition: null }) : waitlistView()
    await route.fulfill({ json: pageOf([row]) })
  })
  let leavePath = ''
  await page.route(LEAVE_URL, async route => {
    leavePath = new URL(route.request().url()).pathname
    left = true
    await route.fulfill({ json: waitlistView({ status: 'cancelled', queuePosition: null }) })
  })
  await page.goto('/front/waitlist')
  await expect(page.locator('tbody tr')).toHaveCount(1)
  // 前台视图六列，多一列会员编号。
  await expect(page.locator('thead th')).toHaveText(['会员编号', '课次', '加入时刻', '状态', '位置', '操作'])
  await expect(page.locator('tbody tr').nth(0).locator('.c-member')).toHaveText('12')

  await page.locator('tbody tr').nth(0).getByRole('button', { name: '代退出' }).click()
  const dialog = page.getByRole('dialog', { name: '退出候补？' })
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('会员 12')
  await expect(dialog).toContainText('退出后释放候补位置，重新加入将排到队尾。')
  await dialog.getByRole('button', { name: '代退出' }).click()
  await expect(page.locator('.notice--ok')).toHaveText('已退出候补。')
  expect(leavePath).toBe('/api/waitlist/5001/leave')
  await expect(page.locator('tbody .badge')).toHaveText(['已退出'])
  await expect(page.locator('tbody .booking-actions button')).toHaveCount(0)
})

test('mock：教练课次候补人数列表', async ({ page }) => {
  await signIn(page, COACH)
  await page.route(SESSION_LIST_URL, route => route.fulfill({ json: pageOf([
    sessionView(),
    sessionView({ id: '9002', courseName: '力量训练入门', startsAt: '2099-01-06T06:00:00Z', endsAt: '2099-01-06T07:00:00Z' }),
  ]) }))
  // 两个课次各一个人数查询：一个正常返回，一个失败（课次消失）演示单行降级为「—」。
  const summaries: string[] = []
  await page.route(SUMMARY_URL, async route => {
    const sessionId = new URL(route.request().url()).pathname.split('/')[3]
    summaries.push(sessionId)
    if (sessionId === '9002') await route.fulfill({ status: 404, json: errorPayload('课次不存在', 'NotFound') })
    else await route.fulfill({ json: { sessionId: '9001', waitingCount: 3 } })
  })
  await page.goto('/coach/waitlist')
  await expect(page).toHaveURL(/\/coach\/waitlist$/)
  await expect(page.getByRole('heading', { level: 1, name: '课次候补人数' })).toBeVisible()
  await expect(page.getByRole('banner').getByText('教练', { exact: true })).toBeVisible()
  await expect(page.getByText('只显示本人授课的课次；候补人数是当前排队中的记录数。')).toBeVisible()
  await expect(page.locator('thead th')).toHaveText(['时间', '课程', '场地', '名额', '状态', '候补人数'])
  await expect(page.locator('tbody tr')).toHaveCount(2)
  await expect(page.locator('tbody tr').nth(0).locator('.c-count .num')).toHaveText('3')
  await expect(page.locator('tbody tr').nth(1).locator('.c-count .empty-cell')).toHaveText('—')
  expect([...summaries].sort()).toEqual(['9001', '9002'])
})
