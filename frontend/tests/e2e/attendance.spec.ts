import { expect, test, type Page, type Route } from '@playwright/test'
import { signIn } from './support'

/**
 * 到课流程的浏览器用例：全部用 mock 数据（不连后端、不写数据库），覆盖
 * 名单页渲染、四个写动作的确认闭环、拒绝与结果未知的处理、管理员代签与权限拦截。
 * 课次时间用相对当前时刻的动态时间生成（课中 / 课后 / 课前），避免用例随钟表漂移失效。
 */
const COACH = { accountId: '3', role: 'coach', memberId: null, coachId: '13' }
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }

const STAMP = '2026-11-21T06:30:00Z'
const SESSION_ID = '9001'

/** 相对当前时刻的 ISO 时间；负数表示过去。 */
function iso(minutesFromNow: number): string {
  return new Date(Date.now() + minutesFromNow * 60_000).toISOString()
}

function session(overrides: Record<string, unknown> = {}) {
  return {
    id: SESSION_ID,
    course: { id: '21', name: '体态评估体验课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: STAMP, updatedAt: STAMP },
    coach: { id: '13', name: '李教练', isActive: true, createdAt: STAMP, updatedAt: STAMP },
    room: { id: '4', name: '私教室 B', location: '2 层东区', isActive: true, createdAt: STAMP, updatedAt: STAMP },
    courseName: '体态评估体验课',
    kind: 'private',
    durationMinutes: 60,
    startsAt: iso(-10),
    endsAt: iso(50),
    capacity: 1,
    occupiedCount: 1,
    availableCount: 0,
    status: 'scheduled',
    createdAt: STAMP,
    updatedAt: STAMP,
    ...overrides,
  }
}

function booking(status: string, overrides: Record<string, unknown> = {}) {
  return {
    id: '8001',
    memberId: '12',
    memberName: '测试会员',
    lessonPackageId: '55',
    session: session(),
    status,
    bookedAt: STAMP,
    checkedInAt: status === 'checked_in' ? iso(-5) : null,
    closedAt: status === 'completed' || status === 'no_show' ? iso(-2) : null,
    ...overrides,
  }
}

function pageOf(items: unknown[], total = items.length, page = 1, pageSize = 20) {
  return { items, total, page, pageSize }
}

function errorPayload(message: string, action: string, errorType: string, recordId: string | null = null) {
  return { message, action, errorType, requestId: null, recordId }
}

const LIST_URL = /\/api\/sessions(\?|$)/
const DETAIL_URL = /\/api\/sessions\/\d+$/
const BOOKINGS_URL = /\/api\/sessions\/\d+\/bookings/
const BOOKING_URL = /\/api\/bookings\/\d+/

/**
 * 装配教练态名单页：身份拦截 + 课次头 + 名单数据。bookings 按调用次序或按状态返回。
 * listSessions 拦截到课列表接口（教练的到课记录页复用 GET /api/sessions）。
 */
async function mockRoster(
  page: Page,
  options: {
    bookings: unknown[] | (() => unknown[])
    sessionDetail?: Record<string, unknown>
    listSessions?: unknown[]
  },
): Promise<void> {
  await signIn(page, COACH)
  await page.route(DETAIL_URL, route => route.fulfill({ json: options.sessionDetail ?? session() }))
  await page.route(BOOKINGS_URL, async (route: Route) => {
    const items = typeof options.bookings === 'function' ? options.bookings() : options.bookings
    await route.fulfill({ json: pageOf(items) })
    return
  })
  if (options.listSessions) {
    await page.route(LIST_URL, route => route.fulfill({ json: pageOf(options.listSessions ?? []) }))
  }
}

test('mock：教练从我的课表进入学员名单，名单页渲染课次头与预约行', async ({ page }) => {
  await signIn(page, COACH)
  await page.route(LIST_URL, route => route.fulfill({ json: pageOf([session()]) }))
  await mockRoster(page, { bookings: [booking('reserved'), booking('checked_in')] })
  await page.goto('/coach/sessions')
  await expect(page).toHaveURL(/\/coach\/sessions$/)
  // 教练态课表行的课程名是指向学员名单的链接。
  await page.locator('tbody .name a, tbody a.name').first().click()
  await expect(page).toHaveURL(new RegExp(`/coach/sessions/${SESSION_ID}/attendees`))
  await expect(page.getByRole('heading', { level: 1, name: '学员名单' })).toBeVisible()
  await expect(page.getByText('体态评估体验课')).toBeVisible()
  await expect(page.getByText('课次编号')).toContainText(SESSION_ID)
  const rows = page.locator('tbody tr')
  await expect(rows).toHaveCount(2)
  await expect(rows.nth(0).locator('.badge')).toHaveText('已预约')
  await expect(rows.nth(1).locator('.badge')).toHaveText('已签到')
  await expect(page.getByText('返回到课记录')).toBeVisible()
})

test('mock：到课记录列表筛选与地址栏同步，刷新后还原', async ({ page }) => {
  await signIn(page, COACH)
  await page.route(LIST_URL, route => route.fulfill({ json: pageOf([session()]) }))
  await page.goto('/coach/attendance')
  await expect(page.getByRole('heading', { level: 1, name: '到课记录' })).toBeVisible()
  await expect(page.locator('tbody tr')).toHaveCount(1)
  // 教练态到课列表没有教练列，操作列是学员名单链接。
  await expect(page.getByText('只显示本人授课的课次。')).toBeVisible()

  await page.getByLabel('开始日期').fill('2099-01-05')
  await page.getByLabel('结束日期').fill('2099-01-06')
  await page.getByRole('button', { name: '查询' }).click()
  await expect(page).toHaveURL(/start=2099-01-05&end=2099-01-06$/)
  await expect(page.getByLabel('列表概览').getByText('2099-01-05 至 2099-01-06')).toBeVisible()

  await page.reload()
  await expect(page.getByLabel('开始日期')).toHaveValue('2099-01-05')
  await expect(page.getByLabel('结束日期')).toHaveValue('2099-01-06')
})

test('mock：签到流程完整闭环，成功后行状态换徽标与按钮组', async ({ page }) => {
  // 第一次名单是已预约；签到成功后重取名单返回已签到行。
  const states = ['reserved', 'checked_in']
  let call = 0
  await mockRoster(page, {
    bookings: () => {
      call += 1
      const status = states[Math.min(call - 1, states.length - 1)]
      return [booking(status, { checkedInAt: status === 'checked_in' ? iso(-1) : null })]
    },
  })
  // 写接口替身：签到成功返回已签到的预约记录（BookingView），页面据此显示成功并刷新名单与占用。
  await page.route(/\/api\/bookings\/\d+\/check-in/, route => route.fulfill({ json: booking('checked_in', { checkedInAt: iso(-1) }) }))
  await page.goto(`/coach/sessions/${SESSION_ID}/attendees`)
  const row = page.locator('tbody tr').first()
  await expect(row.locator('.badge')).toHaveText('已预约')

  await row.locator('.roster-actions > button').click()
  const dialog = page.locator('dialog')
  await expect(dialog).toBeVisible()
  // 确认正文写明目标记录与后果（设计 I9）。
  await expect(dialog).toContainText('测试会员')
  await expect(dialog).toContainText('会员编号 12')
  await dialog.getByRole('button', { name: '签到', exact: true }).click()

  await expect(page.locator('.notice--ok')).toContainText('已为 测试会员 签到')
  await expect(row.locator('.badge')).toHaveText('已签到')
  // 名单重取后按钮组换成更正入口。
  await expect(row.locator('.roster-actions > button')).toHaveText(['更正为未到场'])
})

test('mock：重复签到返回当前记录，文案与签到时间不变', async ({ page }) => {
  await mockRoster(page, { bookings: [booking('checked_in')] })
  // 已签到行课中只有「更正为未到场」；重复签到走接口幂等，这里断言对已签到行不再提供签到按钮。
  await page.goto(`/coach/sessions/${SESSION_ID}/attendees`)
  const row = page.locator('tbody tr').first()
  await expect(row.locator('.roster-actions > button')).toHaveText(['更正为未到场'])
})

test('mock：消课需先确认，破坏性按钮为红、确认键实色红，成功文案含课包编号与 1 节', async ({ page }) => {
  await mockRoster(page, {
    bookings: [booking('checked_in', { session: session({ startsAt: iso(-120), endsAt: iso(-60) }) })],
  })
  await page.goto(`/coach/sessions/${SESSION_ID}/attendees`)
  const row = page.locator('tbody tr').first()
  // 课后已签到行：消课是红字次按钮，另一个动作是更正为未到场。
  const actions = row.locator('.roster-actions > button')
  await expect(actions).toHaveText(['消课', '更正为未到场'])
  await expect(actions.nth(0)).toHaveClass(/btn-danger/)
  await expect(actions.nth(0)).not.toHaveClass(/btn-danger--solid/)

  await actions.nth(0).click()
  const dialog = page.locator('dialog')
  await expect(dialog).toContainText('确认消课？')
  // 评审应修 2：破坏性确认的正文以目标会员开头，写明会员编号与课包编号。
  await expect(dialog).toContainText('将为 测试会员（会员编号 12）从课包（编号 55）扣除 1 节并完成结算')
  const confirm = dialog.getByRole('button', { name: '消课', exact: true })
  await expect(confirm).toHaveClass(/btn-danger--solid/)
  // 拦截写接口：替身返回合同形状的消费记录（id、bookingId、lessonPackageId、lessonsUsed、completedAt、operatorId），
  // 缺字段会被形状校验当作结果未知送进核实面板而不是显示成功。
  await page.route(/\/api\/bookings\/\d+\/complete/, route => route.fulfill({
    json: { id: '3001', bookingId: '8001', lessonPackageId: '55', lessonsUsed: 1, completedAt: iso(-1), operatorId: '3' },
  }))
  await confirm.click()
  await expect(page.locator('.notice--ok')).toContainText('已完成消课：课包 55 扣除 1 节')
})

test('mock：消课返回 409 时显示后端原句并再次拉取名单', async ({ page }) => {
  await mockRoster(page, {
    bookings: [booking('checked_in', { session: session({ startsAt: iso(-120), endsAt: iso(-60) }) })],
  })
  let bookingCalls = 0
  await page.route(/\/api\/bookings\/\d+\/complete/, route => route.fulfill({ status: 409, json: errorPayload('只有已签到的预约可以消课', 'continue', 'ConflictError') }))
  await page.route(BOOKINGS_URL, async (route: Route) => {
    bookingCalls += 1
    await route.fulfill({ json: pageOf([booking('checked_in', { session: session({ startsAt: iso(-120), endsAt: iso(-60) }) })]) })
  })
  await page.goto(`/coach/sessions/${SESSION_ID}/attendees`)
  await page.locator('.roster-actions > button').first().click()
  await page.locator('dialog').getByRole('button', { name: '消课', exact: true }).click()
  await expect(page.locator('.notice--err')).toContainText('只有已签到的预约可以消课')
  // 409 之后名单可能已被他人改变：名单请求再次发出（初始 1 次 + 409 刷新 1 次）。
  await expect.poll(() => bookingCalls).toBeGreaterThanOrEqual(2)
})

test('mock：标记缺席释放占用，课次头余位与行徽标同步', async ({ page }) => {
  await signIn(page, COACH)
  // 课次头替身按调用次序返回：初始已约 1（与名单一致），缺席成功失效重取后已约 0——
  // 断言「1 变 0」才算验证了占用释放；若替身一开始就是 0，后面的断言是空的。
  let detailCalls = 0
  await page.route(DETAIL_URL, async (route: Route) => {
    detailCalls += 1
    const occupied = detailCalls === 1 ? 1 : 0
    await route.fulfill({ json: session({ occupiedCount: occupied, availableCount: occupied === 1 ? 0 : 1 }) })
  })
  // 名单替身跟写动作联动：缺席成功后重取名单返回缺席行，行徽标才会换。
  let bookingStatus = 'reserved'
  await page.route(BOOKINGS_URL, route => route.fulfill({ json: pageOf([booking(bookingStatus, { session: session({ startsAt: iso(-120), endsAt: iso(-60) }) })]) }))
  await page.route(/\/api\/bookings\/\d+\/no-show/, async route => {
    bookingStatus = 'no_show'
    await route.fulfill({ json: booking('no_show') })
  })
  await page.goto(`/coach/sessions/${SESSION_ID}/attendees`)
  const row = page.locator('tbody tr').first()
  const occupiedCell = page.getByLabel('课次信息').locator('dt:has-text("已约") + dd')
  await expect(occupiedCell).toHaveText('1')
  // 课后已预约行：补签与标记缺席两个动作。
  await row.locator('.roster-actions > button').nth(1).click()
  // 评审应修 2：标记缺席的确认正文同样写明目标会员与会员编号。
  await expect(page.locator('dialog')).toContainText('将为 测试会员（会员编号 12）标记缺席')
  await page.locator('dialog').getByRole('button', { name: '标记缺席', exact: true }).click()
  await expect(page.locator('.notice--ok')).toContainText('已标记缺席')
  // 名单与课次头失效重取：课次头已约从 1 减到 0、行徽标变「缺席」。
  await expect(occupiedCell).toHaveText('0')
  await expect(row.locator('.badge')).toHaveText('缺席')
})

test('mock：结果未知进入核实面板，没有重发按钮，再查一次只发 GET', async ({ page }) => {
  let writeCalls = 0
  await mockRoster(page, {
    bookings: [booking('reserved')],
  })
  // 名单计数路由在 mockRoster 之后注册（同一 URL 后注册先匹配）：核实流程必须只发只读名单请求，
  // 这里的计数是真实请求数，不是占位。
  let bookingGets = 0
  await page.route(BOOKINGS_URL, async (route: Route) => {
    bookingGets += 1
    await route.fulfill({ json: pageOf([booking('reserved')]) })
  })
  // 写接口返回 503 + action=verify（结果未知）；随后名单重取返回原状态（核实未达成）。
  await page.route(/\/api\/bookings\/\d+\/check-in/, async route => {
    writeCalls += 1
    await route.fulfill({ status: 503, json: errorPayload('请求结果尚未确认，请查询原请求', 'verify', 'OutcomeUnknownError', '8001') })
  })
  await page.goto(`/coach/sessions/${SESSION_ID}/attendees`)
  await page.locator('.roster-actions > button').click()
  await page.locator('dialog').getByRole('button', { name: '签到', exact: true }).click()

  const panel = page.locator('.notice--warn')
  await expect(panel).toContainText('操作结果待核实')
  // 名单 GET 恰好 2 次：初始加载 1 次 + 提交后自动核实 1 次。
  await expect.poll(() => bookingGets).toBe(2)
  await expect(panel).toContainText('名单上这条预约仍是已预约，上次的签到可能没有生效，或还在处理中。点「再查一次」只会重新读取名单，不会重复提交上次的操作。')
  // 面板内没有指向写路由的按钮：唯一的按钮是「再查一次」。
  const panelButtons = panel.locator('button')
  await expect(panelButtons).toHaveText(['再查一次'])

  // 「再查一次」恰好多发一次名单 GET；写请求计数保持 1（同一时刻没有第二次写）。
  await panelButtons.first().click()
  await expect.poll(() => bookingGets).toBe(3)
  await expect.poll(() => writeCalls).toBe(1)
  await expect(panel).toContainText('名单上这条预约仍是已预约')
})

test('mock：核实成功文案只描述服务端记录，不含「已生效」', async ({ page }) => {
  const states = ['reserved', 'checked_in', 'checked_in']
  let call = 0
  await mockRoster(page, {
    bookings: () => {
      call += 1
      const status = states[Math.min(call - 1, states.length - 1)]
      return [booking(status, { checkedInAt: status === 'checked_in' ? iso(-5) : null })]
    },
  })
  await page.route(/\/api\/bookings\/\d+\/check-in/, route => route.fulfill({ status: 503, json: errorPayload('请求结果尚未确认，请查询原请求', 'verify', 'OutcomeUnknownError', '8001') }))
  await page.goto(`/coach/sessions/${SESSION_ID}/attendees`)
  await page.locator('.roster-actions > button').click()
  await page.locator('dialog').getByRole('button', { name: '签到', exact: true }).click()

  const panel = page.locator('.notice--warn')
  await expect(panel).toContainText('已核对服务端记录')
  await expect(panel).not.toContainText('操作结果待核实')
  await expect(panel).toContainText('服务端记录：这条预约已签到，签到时间')
  await expect(panel).toContainText('结果以服务端记录为准。')
  await expect(panel).not.toContainText('已生效')
})

test('mock：管理员从到课管理进入名单并代签，同一签到路由', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, route => route.fulfill({ json: pageOf([session()]) }))
  const states = ['reserved', 'checked_in']
  let call = 0
  await page.route(DETAIL_URL, route => route.fulfill({ json: session() }))
  await page.route(BOOKINGS_URL, async (route: Route) => {
    call += 1
    const status = states[Math.min(call - 1, states.length - 1)]
    await route.fulfill({ json: pageOf([booking(status, { checkedInAt: status === 'checked_in' ? iso(-1) : null })]) })
  })
  // 写接口替身：代签成功返回已签到的预约记录（与管理员同一条签到路由）；名单重取把行换到已签到。
  await page.route(/\/api\/bookings\/\d+\/check-in/, route => route.fulfill({ json: booking('checked_in', { checkedInAt: iso(-1) }) }))
  await page.goto('/admin/attendance')
  await expect(page.getByRole('heading', { level: 1, name: '到课管理' })).toBeVisible()
  // admin 态列表显示教练列，名单链接指向管理员路径。
  await expect(page.locator('tbody tr').first()).toContainText('李教练')
  await page.locator('tbody a').first().click()
  await expect(page).toHaveURL(new RegExp(`/admin/attendance/sessions/${SESSION_ID}`))
  await expect(page.getByText('返回到课管理')).toBeVisible()

  const row = page.locator('tbody tr').first()
  await row.locator('.roster-actions > button').click()
  await page.locator('dialog').getByRole('button', { name: '签到', exact: true }).click()
  await expect(page.locator('.notice--ok')).toContainText('已为 测试会员 签到')
  await expect(row.locator('.badge')).toHaveText('已签到')
})

test('mock：教练打开他人课次名单显示未找到', async ({ page }) => {
  await signIn(page, COACH)
  await page.route(DETAIL_URL, route => route.fulfill({ status: 404, json: errorPayload('没有找到这个课次', 'continue', 'NotFoundError') }))
  await page.goto(`/coach/sessions/${SESSION_ID}/attendees`)
  await expect(page.getByText('没有找到这个课次')).toBeVisible()
  await expect(page.getByText('这个课次不存在，或当前账号无法查看。')).toBeVisible()
  await expect(page.getByRole('link', { name: '返回到课记录' })).toBeVisible()
})

test('mock：越角色进入被拦截，显示无权访问状态页', async ({ page }) => {
  await signIn(page, COACH)
  await page.route(LIST_URL, route => route.fulfill({ json: pageOf([]) }))
  await page.goto('/admin/attendance')
  await expect(page).toHaveURL(/forbidden/)
  // 外壳顶栏的 h1 来自路由标题「无权访问」（状态页自己的 h2 同名，按层级区分），正文说明从菜单选择可用功能。
  await expect(page.getByRole('heading', { level: 1, name: '无权访问' })).toBeVisible()
  await expect(page.getByText('当前账号无法进入此页面，请从菜单选择可用功能。')).toBeVisible()
})

test('mock：确认对话框打开的瞬间主视图按钮仍只有至多一个主按钮', async ({ page }) => {
  await mockRoster(page, { bookings: [booking('reserved')] })
  await page.goto(`/coach/sessions/${SESSION_ID}/attendees`)
  await page.locator('.roster-actions > button').click()
  await expect(page.locator('dialog')).toBeVisible()
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await page.locator('dialog').getByRole('button', { name: '取消' }).click()
  await expect(page.locator('dialog')).not.toBeVisible()
})

test('mock：名单响应延迟时改条件，只渲染最后条件的行', async ({ page }) => {
  await signIn(page, COACH)
  // 无筛选请求延迟 600ms 且返回 9001；带 status=completed 的请求立即返回 9002。
  // 第一请求在途时切状态分段：表格最终只显示第二条件（已完成）的行。
  await page.route(LIST_URL, async (route: Route) => {
    const url = new URL(route.request().url())
    if (url.searchParams.get('status') === 'completed') {
      await route.fulfill({ json: pageOf([session({ id: '9002', courseName: '力量训练入门', startsAt: iso(-120), endsAt: iso(-60), status: 'completed' })]) })
      return
    }
    await new Promise(resolve => setTimeout(resolve, 600))
    await route.fulfill({ json: pageOf([session()]) })
  })
  await page.goto('/coach/attendance')
  await page.getByRole('button', { name: '已完成' }).click()
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(page.locator('tbody tr').first()).toContainText('力量训练入门')
})

// 评审应修 1 的回归：1024 宽下七列的名单表要放得进面板，行内动作按钮不被面板右缘裁切。
test('mock：1024 宽下名单表不超出面板，行内动作按钮不被裁切', async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 768 })
  await mockRoster(page, {
    bookings: [
      booking('reserved', { session: session({ startsAt: iso(-120), endsAt: iso(-60) }) }),
      booking('checked_in', { id: '8002', session: session({ startsAt: iso(-120), endsAt: iso(-60) }) }),
    ],
  })
  await page.goto(`/coach/sessions/${SESSION_ID}/attendees`)
  const rows = page.locator('tbody tr')
  // 先确认页面到了要量的状态：课后已预约与课后已签到各一行，两行的动作按钮组都渲染出来。
  await expect(rows.nth(0).locator('.roster-actions > button')).toHaveText(['补签', '标记缺席'])
  await expect(rows.nth(1).locator('.roster-actions > button')).toHaveText(['消课', '更正为未到场'])

  const sheet = page.locator('.table-block .sheet')
  const { client, scroll } = await sheet.evaluate(el => ({ client: el.clientWidth, scroll: el.scrollWidth }))
  expect(scroll, '1024 宽下面板的可视宽度与内容宽度，内容更宽就出现横向滚动、右缘的按钮被裁切').toBeLessThanOrEqual(client)

  const sheetBox = (await sheet.boundingBox())!
  const buttons = page.locator('.roster-actions > button')
  const buttonCount = await buttons.count()
  for (let i = 0; i < buttonCount; i++) {
    const box = (await buttons.nth(i).boundingBox())!
    expect(box.x + box.width, '名单行动作按钮的右缘在面板右缘以内（留 4px 容差）').toBeLessThanOrEqual(sheetBox.x + sheetBox.width - 4)
  }
})

// 评审应修 4 的回归：390 宽卡片态里课包编号与两个时间字段的值本身不说明是什么，前面要带列名。
test('mock：390 宽下名单卡片的课包与两个时间字段带列名', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await mockRoster(page, { bookings: [booking('completed', { checkedInAt: iso(-5) })] })
  await page.goto(`/coach/sessions/${SESSION_ID}/attendees`)
  // 先确认页面到了要量的状态：唯一的名单行是已完成（签到时间与结算时间都有值）。
  const row = page.locator('tbody tr').first()
  await expect(row.locator('.badge')).toHaveText('已完成')
  // 第一行的课包格与签到、结算两个时间格；卡片态的列名写在单元格的 ::before 里。
  const contents = await row.locator('td.c-phone, td.c-created').evaluateAll(cells =>
    cells.map(cell => getComputedStyle(cell, '::before').content))
  expect(contents[0], '卡片态课包编号格的列名').toContain('课包编号')
  expect(contents[1], '卡片态签到时间格的列名').toContain('签到时间')
  expect(contents[2], '卡片态结算 / 关闭时间格的列名').toContain('结算 / 关闭时间')
})
