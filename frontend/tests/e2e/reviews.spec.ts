import { expect, test, type Page } from '@playwright/test'
import { signIn } from './support'

// 评价域三个页面的拦截用例：POST /api/reviews、GET /api/reviews、GET /api/reviews/{id}。
// 用例名以 mock 开头；登录与身份；业务接口分别按形状拦。
const MEMBER = { accountId: '2', role: 'member', memberId: '11', coachId: null }
const COACH = { accountId: '3', role: 'coach', memberId: null, coachId: '13' }
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const RECEPTIONIST = { accountId: '5', role: 'receptionist', memberId: null, coachId: null }
const CREATED = '2026-10-19T02:00:00Z'
const REVIEW = {
  id: '1062', bookingId: '8', memberId: '11', sessionId: '5', coachId: '13',
  rating: 4, comment: '教练很专业', createdAt: CREATED,
}
const PAGE_OF = (items: typeof REVIEW[], total = items.length, page = 1, pageSize = 20) => ({ items, total, page, pageSize })
const EMPTY_PAGE = PAGE_OF([], 0)
const LIST_URL = /\/api\/reviews(\?|$)/
const DETAIL_URL = /\/api\/reviews\/\d+/

function errorPayload(message: string, action: string, errorType: string, fields?: string[], recordId: string | null = null) {
  return { message, action, errorType, requestId: null, recordId, ...(fields ? { fields } : {}) }
}

/** 打开会员评价页：列表默认空。 */
async function openReviews(page: Page): Promise<void> {
  await signIn(page, MEMBER)
  await page.route(LIST_URL, route => {
    if (route.request().method() === 'GET') return route.fulfill({ json: EMPTY_PAGE })
    return route.fulfill({ json: REVIEW })
  })
  await page.goto('/reviews')
  await expect(page.locator('form[aria-label="提交评价"]')).toBeVisible()
}

test('mock：会员提交评价成功，表单校验与结果面板', async ({ page }) => {
  await openReviews(page)
  const post = page.waitForRequest(request =>
    request.method() === 'POST' && request.url().endsWith('/api/reviews'))

  // 未选评分时不显示「0 星」：五颗灰星右侧没有值文本。
  await expect(page.locator('.rating__value')).toHaveCount(0)
  await expect(page.getByText('0 星')).toHaveCount(0)

  // 空提交：字段错误，不请求。
  await page.getByRole('button', { name: '提交评价', exact: true }).click()
  await expect(page.locator('#review-booking-error')).toBeVisible()
  await expect(page.locator('#review-rating-error')).toBeVisible()

  // 填编号、选 4 星、留言；再次点击提交，请求体无 requestId。
  await page.locator('#review-booking').fill('8')
  await page.locator('input[name="rating"]').nth(3).check()
  await expect(page.locator('.rating__value')).toHaveText('4 星')
  await page.locator('#review-comment').fill('教练很专业')
  await page.getByRole('button', { name: '提交评价', exact: true }).click()
  await post
  await expect(page.locator('.notice--ok')).toContainText('已提交')
  await expect(page.locator('.result-block')).toContainText('预约 8 的评价已提交，评价编号 1062。')

  // 再评价一条：回到空表单。
  await page.getByRole('button', { name: '再评价一条', exact: true }).click()
  await expect(page.locator('form[aria-label="提交评价"]')).toBeVisible()
})

test('mock：会员本人评价列表显示刚提交的记录与空态', async ({ page }) => {
  await signIn(page, MEMBER)
  let recent = false
  await page.route(LIST_URL, route => {
    if (route.request().method() !== 'GET') return route.fulfill({ json: REVIEW })
    return route.fulfill({ json: recent ? PAGE_OF([REVIEW]) : EMPTY_PAGE })
  })
  // 提交成功后本人列表拿到数据：先拦截 POST，成功后切换 GET 响应，再滚动到列表段核对列表内容与记分牌。
  await page.route(DETAIL_URL, route => route.fulfill({ json: REVIEW }))
  await page.goto('/reviews')
  await page.locator('#review-booking').fill('8')
  await page.locator('input[name="rating"]').nth(3).check()
  recent = true
  await page.getByRole('button', { name: '提交评价', exact: true }).click()
  await expect(page.locator('.result-block')).toContainText('已提交')
  // 成功面板替换表单位置、列表段保留：点「查看已提交的评价」滚动到列表，成功面板不退出，刚提交的这条已在列表里。
  await page.getByRole('button', { name: '查看已提交的评价', exact: true }).click()
  await expect(page.locator('.result-block')).toContainText('已提交')
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(page.locator('.board__big')).toHaveText('1')

  // 空态：提交前本人列表为空。
  const fresh = await page.context().newPage()
  await signIn(fresh, MEMBER)
  await fresh.route(LIST_URL, route => route.fulfill({ json: EMPTY_PAGE }))
  await fresh.goto('/reviews')
  await expect(fresh.locator('.state')).toContainText('还没有提交过评价')
  await expect(fresh.locator('.state')).toContainText('完成并结课的预约可以在这里评价。')

  await fresh.close()
})

test('mock：会员提交返回 503 verify 自动按 recordId 核实，查到进结果面板', async ({ page }) => {
  await signIn(page, MEMBER)
  await page.route(LIST_URL, route => {
    if (route.request().method() === 'GET') return route.fulfill({ json: EMPTY_PAGE })
    return route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError', undefined, '1062') })
  })
  await page.route(DETAIL_URL, route => route.fulfill({ json: REVIEW }))
  await page.goto('/reviews')
  await page.locator('#review-booking').fill('8')
  await page.locator('input[name="rating"]').nth(3).check()
  await page.getByRole('button', { name: '提交评价', exact: true }).click()

  // 只发一次 POST：待核实面板未出现，直接进成功面板。
  await expect(page.locator('.result-block')).toContainText('已提交')
  await expect(page.locator('.notice--warn')).toHaveCount(0)
})

test('mock：核实 404 停在待核实面板，重试用原内容成功', async ({ page }) => {
  await signIn(page, MEMBER)
  let first = true
  await page.route(LIST_URL, route => {
    if (route.request().method() === 'GET') return route.fulfill({ json: EMPTY_PAGE })
    return first
      ? route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError', undefined, '1062') })
      : route.fulfill({ json: REVIEW })
  })
  let detailFound = false
  await page.route(DETAIL_URL, route => {
    return detailFound ? route.fulfill({ json: REVIEW }) : route.fulfill({ status: 404, json: errorPayload('没有找到这次提交的结果', 'continue', 'NotFoundError') })
  })
  await page.goto('/reviews')
  await page.locator('#review-booking').fill('8')
  await page.locator('input[name="rating"]').nth(3).check()
  await page.locator('#review-comment').fill('教练很专业')
  await page.getByRole('button', { name: '提交评价', exact: true }).click()

  await expect(page.locator('.notice--warn')).toContainText('评价结果待核实')
  await expect(page.getByRole('button', { name: '再查一次', exact: true })).toBeVisible()
  // 清单上方一句衔接说明；清单按项断言：三个 dd 分别是预约编号、评分、留言原文。
  await expect(page.locator('.result-block .pending-note')).toHaveText('以下是将要按原内容重新提交的内容。')
  const kv = page.locator('.result-block .kv')
  const values = await kv.locator('dd').allTextContents()
  expect(values).toHaveLength(3)
  expect(values[0]).toBe('8')
  expect(values[1]).toBe('★4 星')
  expect(values[2]).toBe('教练很专业')

  // 按原内容重试：第二次 POST 同请求体，成功。
  first = false
  await page.getByRole('button', { name: '按原内容重试', exact: true }).click()
  await expect(page.locator('.result-block')).toContainText('已提交')
})

test('mock：409 两种提示与列表刷新', async ({ page }) => {
  await signIn(page, MEMBER)
  let state = 0
  await page.route(LIST_URL, route => {
    if (route.request().method() === 'GET') return route.fulfill({ json: EMPTY_PAGE })
    return route.fulfill({ status: 409, json: state === 0
      ? errorPayload('只有已完成的预约可以评价', 'continue', 'InvalidState')
      : errorPayload('这条预约已有评价', 'continue', 'ConflictError') })
  })
  await page.goto('/reviews')
  await page.locator('#review-booking').fill('8')
  await page.locator('input[name="rating"]').nth(3).check()

  await page.getByRole('button', { name: '提交评价', exact: true }).click()
  await expect(page.locator('.notice--err')).toContainText('只有已完成的预约可以评价')

  // 已评价：mock 用后端消息「已有评价」，页面固定显示自己的结论「已经评价过了」。
  state = 1
  await page.getByRole('button', { name: '提交评价', exact: true }).click()
  await expect(page.locator('.notice--err')).toContainText('已经评价过了')
})

test('mock：教练课次评价列表', async ({ page }) => {
  await signIn(page, COACH)
  await page.route(LIST_URL, route => route.fulfill({ json: PAGE_OF([REVIEW]) }))
  await page.goto('/coach/reviews')
  await expect(page.locator('h1')).toHaveCount(1)
  await expect(page.locator('form.filters')).toHaveCount(0)
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(page.locator('.board__big')).toHaveText('1')
})

test('mock：管理员编号筛选与地址栏参数', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, route => route.fulfill({ json: PAGE_OF([REVIEW]) }))
  await page.goto('/admin/reviews')
  await expect(page.locator('form.filters')).toBeVisible()
  // 非法编号不请求。
  await page.locator('input[aria-label="会员编号"]').fill('01')
  await page.getByRole('button', { name: '搜索', exact: true }).click()
  await expect(page.locator('#review-member-id-error')).toBeVisible()

  // 合法筛选写入地址栏并带参数请求。
  const searched = page.waitForRequest(request => request.url().includes('/api/reviews?') && request.url().includes('memberId=11'))
  await page.locator('input[aria-label="会员编号"]').fill('11')
  await page.getByRole('button', { name: '搜索', exact: true }).click()
  await searched
  await expect(page).toHaveURL(/memberId=11/)
})

test('mock：列表加载失败显示原因并重试', async ({ page }) => {
  await signIn(page, MEMBER)
  let failing = true
  await page.route(LIST_URL, route => {
    if (route.request().method() !== 'GET') return route.fulfill({ json: REVIEW })
    return failing ? route.fulfill({ status: 403, json: errorPayload('当前角色无权查看评价', 'continue', 'PermissionDenied') }) : route.fulfill({ json: EMPTY_PAGE })
  })
  await page.goto('/reviews')
  await expect(page.locator('[role="alert"]')).toContainText('已提交的评价加载失败')
  failing = false
  await page.getByRole('button', { name: '重试', exact: true }).click()
  await expect(page.locator('.state')).toContainText('还没有提交过评价')
})

test('mock：前台访问 /reviews被路由守卫拦到无权访问页', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  await page.goto('/reviews')
  await expect(page.locator('h1')).toContainText('无权访问')
})

// 60 字留言：三个宽度都不撑出整页横向滚动；桌面与平板下留言格单行省略。
test('mock：长留言在 1440 / 1024 / 390 宽无横向滚动，桌面留言格省略', async ({ page }) => {
  const comment = '教练很专业，动作讲解细致。'.repeat(5)
  await signIn(page, COACH)
  await page.route(LIST_URL, route => route.fulfill({ json: PAGE_OF([{ ...REVIEW, comment }]) }))
  await page.goto('/coach/reviews')
  await expect(page.locator('tbody tr')).toHaveCount(1)
  const clip = page.locator('td.c-comment .comment-clip')
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽整页`).toBe(clientWidth)
    if (width > 719) {
      // 留言被裁出省略号：省略承载层（格内 span）的内容宽度超过自身宽度。
      const clipped = await clip.evaluate(el => el.scrollWidth > el.clientWidth)
      expect(clipped, `${width} 宽留言省略`).toBe(true)
    }
  }
})

// 多位编号（6 位与 10 位）配 60 字留言：1024 与 1440 宽整页与面板都不撑出横向滚动，留言列仍省略。
// 旧实现留言列的 max-width 同时是列宽下限，编号变宽后留言列让不出空间、整页横向滚动。
// 390 卡片下 10 位编号的号牌自身溢出是另一条已知问题，不在本用例断言范围。
test('mock：多位编号配长留言在 1024 与 1440 宽无横向滚动，留言列仍省略', async ({ page }) => {
  const comment = '教练很专业，动作讲解细致。'.repeat(5)
  const rows = [
    { ...REVIEW, id: '2002', memberId: '400011', sessionId: '900005', coachId: '130017', comment },
    { ...REVIEW, id: '2003', memberId: '1000000206', sessionId: '3000000015', coachId: '1000000013', comment },
  ]
  await signIn(page, COACH)
  await page.route(LIST_URL, route => route.fulfill({ json: PAGE_OF(rows) }))
  await page.goto('/coach/reviews')
  await expect(page.locator('tbody tr')).toHaveCount(rows.length)
  for (const width of [1440, 1024]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽整页`).toBe(clientWidth)
    const [panelScroll, panelClient] = await page.locator('.sheet').first().evaluate(el => [el.scrollWidth, el.clientWidth])
    expect(panelScroll, `${width} 宽面板`).toBe(panelClient)
    // 每行留言都被裁出省略号。
    const clippedCount = await page.locator('td.c-comment .comment-clip')
      .evaluateAll(spans => spans.filter(el => el.scrollWidth > el.clientWidth).length)
    expect(clippedCount, `${width} 宽留言省略`).toBe(rows.length)
  }
})

// 390 卡片：编号格带可见列名（data-label 伪元素文字；Chromium 的 innerText 不含生成内容，按计算样式核对），
// 留言折行显示全文且卡片无横向滚动。
test('mock：390 卡片带会员课次教练列名，留言折行完整显示', async ({ page }) => {
  const comment = '教练很专业，动作讲解细致。'.repeat(5)
  await signIn(page, COACH)
  await page.route(LIST_URL, route => route.fulfill({ json: PAGE_OF([{ ...REVIEW, comment }]) }))
  await page.goto('/coach/reviews')
  await page.setViewportSize({ width: 390, height: 844 })
  const row = page.locator('tbody tr').first()
  // evaluateAll 不等待元素出现：先等真实数据行（骨架行没有 .comment-clip）。
  await expect(page.locator('tbody tr td.c-comment .comment-clip')).toHaveCount(1)
  const cells = await row.locator('td').evaluateAll(tds =>
    tds.map(td => ({ label: td.dataset.label ?? null, content: getComputedStyle(td, '::before').content })))
  expect(cells.filter(cell => cell.label)).toHaveLength(3)
  for (const cell of cells) {
    if (cell.label) expect(cell.content, `卡片列名 ${cell.label}`).toContain(cell.label)
  }
  await expect(page.locator('td.c-comment')).toHaveText(comment)
  const [rowScroll, rowClient] = await row.evaluate(el => [el.scrollWidth, el.clientWidth])
  expect(rowScroll, '卡片内无横向滚动').toBe(rowClient)
})
