import { expect, test, type Page, type Route } from '@playwright/test'
import { signIn } from './support'

// 体测记录 /measurements 与教练两条路由：用 page.route() 拦截 /api/measurements*，
// 核对列表分页、行内展开、录入回路（UTC 时刻、两位小数、体脂 null、结果未知核实）、对比与 403。
// 响应形状按合同 MeasurementView / MeasurementComparison / 错误体。
const MEMBER = { accountId: '2', role: 'member', memberId: '12', coachId: null }
const COACH = { accountId: '3', role: 'coach', memberId: null, coachId: '13' }
const RECORDED = '2026-10-19T02:00:00Z'
const CREATED = '2026-10-19T03:00:00Z'

function view(id: string, measuredAt: string, overrides: Record<string, unknown> = {}) {
  return {
    id, memberId: '12', coachId: '13', measuredAt, createdAt: CREATED,
    heightCm: '172.00', weightKg: '65.50', bodyFatPct: '21.30', ...overrides,
  }
}
const FIRST = view('7', RECORDED)
const MIDDLE = view('8', '2026-09-19T02:00:00Z', { heightCm: '171.00', weightKg: '66.20', bodyFatPct: null })
const LATEST = view('9', '2026-08-19T02:00:00Z', { heightCm: '173.00', weightKg: '66.90', bodyFatPct: '22.00' })
const PAGE_ONE = { items: [FIRST, MIDDLE, LATEST], total: 3, page: 1, pageSize: 20 }
const EMPTY_PAGE = { items: [], total: 0, page: 1, pageSize: 20 }

const COMPARISON = {
  before: LATEST, after: FIRST,
  heightDeltaCm: '-1.00', weightDeltaKg: '-1.40', bodyFatDeltaPct: '-0.70',
}

function errorPayload(message: string, action: string, errorType: string, extra: Record<string, unknown> = {}) {
  return { message, action, errorType, requestId: null, recordId: null, ...extra }
}

// 列表与对比选项共用 GET /api/measurements，按 pageSize 区分：选项查询固定每页 100 条。
const LIST_URL = /\/api\/measurements(\?|$)/
const COMPARE_URL = /\/api\/measurements\/compare/
const DETAIL_URL = /\/api\/measurements\/\d+$/

interface ListCall { url: string }

/**
 * 拦截列表接口并记录调用；默认按请求里的 memberId 回 PAGE_ONE，选项查询（pageSize=100）同样回。
 * 断言时用 listCalls() 区分列表查询与选项查询。
 */
async function mockList(page: Page, reply: (route: Route) => Promise<void> | void = route => route.fulfill({ json: PAGE_ONE })) {
  const calls: ListCall[] = []
  await page.route(LIST_URL, async route => {
    calls.push({ url: route.request().url() })
    await reply(route)
  })
  return { calls, listCalls: () => calls.filter(call => !call.url.includes('pageSize=100')) }
}

test('mock：会员从导航进入体测页，记分牌、表格与脚注按合同响应渲染', async ({ page }) => {
  await signIn(page, MEMBER)
  const { listCalls } = await mockList(page)
  await page.goto('/sessions')
  await expect(page).toHaveURL(/\/sessions$/)
  const nav0 = page.getByRole('navigation', { name: '功能导航' })
  await nav0.getByRole('link', { name: '我的体测', exact: true }).click()
  await expect(page).toHaveURL(/\/measurements$/)
  await expect(page.getByRole('heading', { level: 1, name: '我的体测' })).toBeVisible()
  await expect(page.locator('.board__big')).toHaveText('3')
  const rows = page.locator('tbody tr:not(.expanded-row)')
  await expect(rows).toHaveCount(3)
  await expect(rows.nth(0)).toContainText('172.00')
  await expect(rows.nth(0)).toContainText('21.30')
  await expect(page.getByText('时间按浏览器时区显示。')).toBeVisible()
  // 会员页没有录入表单。
  await expect(page.locator('form')).toHaveCount(0)
  // 请求带必填的 memberId 与默认分页。
  const listUrl = new URL(listCalls()[0]!.url)
  expect(listUrl.searchParams.get('memberId')).toBe('12')
  expect(listUrl.searchParams.get('page')).toBe('1')
  expect(listUrl.searchParams.get('pageSize')).toBe('20')
  await expect(nav0.getByRole('link', { name: '我的体测', exact: true })).toHaveAttribute('aria-current', 'page')
})

test('mock：点「详情」行内展开键值详情，体脂未测显示「未测」，再点收起', async ({ page }) => {
  await signIn(page, MEMBER)
  await mockList(page)
  await page.goto('/measurements')
  const rows = page.locator('tbody tr:not(.expanded-row)')
  await rows.nth(0).getByRole('button', { name: '详情' }).click()
  const expanded = page.locator('.expanded-row')
  await expect(expanded).toBeVisible()
  await expect(expanded).toContainText('记录编号')
  await expect(expanded).toContainText('21.30 %')
  // 第二条记录体脂未测：展开后显示「未测」。
  await rows.nth(1).getByRole('button', { name: '详情' }).click()
  await expect(expanded).toContainText('未测')
  await rows.nth(1).getByRole('button', { name: '收起' }).click()
  await expect(page.locator('.expanded-row')).toHaveCount(0)
})

test('mock：空库给空态与记分牌 0，提示完成第一次体测后可见变化', async ({ page }) => {
  await signIn(page, MEMBER)
  await mockList(page, route => route.fulfill({ json: EMPTY_PAGE }))
  await page.goto('/measurements')
  await expect(page.getByText('还没有体测记录')).toBeVisible()
  await expect(page.getByText('完成第一次体测后，这里会显示身高、体重和体脂的变化。')).toBeVisible()
  await expect(page.locator('.board__big')).toHaveText('0')
  await expect(page.locator('tbody tr')).toHaveCount(0)
})

test('mock：教练过渡入口在「我的教学」分组可导航，输入会员编号进入完整页面', async ({ page }) => {
  await signIn(page, COACH)
  const { listCalls } = await mockList(page)
  await page.goto('/coach/sessions')
  // 过渡入口在教练分组里可导航（教练课表上线前的临时入口）。
  const nav = page.getByRole('navigation', { name: '功能导航' })
  await nav.getByRole('link', { name: '会员体测', exact: true }).click()
  await expect(page).toHaveURL(/\/coach\/measurements$/)
  await expect(page.getByText('教练课表上线前，请从会员的预约记录中获取会员编号。')).toBeVisible()
  // 入口页没有列表页的脚注说明（页面上没有任何时间）。
  await expect(page.getByText('时间按浏览器时区显示。')).toHaveCount(0)
  await expect(listCalls()).toHaveLength(0)
  // 输入合法编号进入完整页面，列表请求带上这个编号。
  await page.getByRole('textbox', { name: '会员编号' }).fill('12')
  await page.getByRole('button', { name: '进入', exact: true }).click()
  await expect(page).toHaveURL(/\/coach\/members\/12\/measurements$/)
  await expect(page.getByText('会员 12')).toBeVisible()
  await expect(page.locator('tbody tr:not(.expanded-row)')).toHaveCount(3)
  expect(new URL(listCalls()[0]!.url).searchParams.get('memberId')).toBe('12')
})

test('mock：教练录入成功——请求体 UTC 时刻两位小数、体脂 null，成功态记录卡，列表自动刷新', async ({ page }) => {
  await signIn(page, COACH)
  const posts: Record<string, unknown>[] = []
  const { listCalls } = await mockList(page, async route => {
    if (route.request().method() === 'POST') {
      posts.push(route.request().postDataJSON() as Record<string, unknown>)
      await route.fulfill({ json: view('77', '2026-12-06T02:00:00Z') })
      return
    }
    await route.fulfill({ json: PAGE_ONE })
  })
  await page.goto('/coach/members/12/measurements')
  await page.getByLabel('测量时间').fill('2026-12-06T10:00')
  await page.getByLabel('身高').fill('172')
  await page.getByLabel('体重').fill('65.5')
  // 体脂留空表示未测。
  await page.getByRole('button', { name: '保存体测记录' }).click()
  // 请求体：本地时刻转 UTC（+08:00 → 02:00Z），数值规范化两位小数，体脂显式 null。
  expect(posts[0]).toEqual({
    memberId: '12', measuredAt: '2026-12-06T02:00:00.000Z',
    heightCm: '172.00', weightKg: '65.50', bodyFatPct: null,
  })
  // 成功态：成功提示、记录卡、两个动作；表单撤掉。
  await expect(page.getByText('已保存体测记录')).toBeVisible()
  await expect(page.getByText('测量时间 2026-12-06，记录编号 77。')).toBeVisible()
  await expect(page.getByRole('button', { name: '查看对比' })).toBeVisible()
  await expect(page.getByRole('button', { name: '再录一次' })).toBeVisible()
  await expect(page.locator('form')).toHaveCount(0)
  // 成功后列表缓存失效并重取。
  expect(listCalls().length).toBeGreaterThan(1)
})

test('mock：录入结果未知带 recordId——自动按编号核实进成功态，不重发提交', async ({ page }) => {
  await signIn(page, COACH)
  const posts: Record<string, unknown>[] = []
  const verifies: string[] = []
  const { listCalls } = await mockList(page, async route => {
    if (route.request().method() === 'POST') {
      posts.push(route.request().postDataJSON() as Record<string, unknown>)
      await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError', { recordId: '77' }) })
      return
    }
    await route.fulfill({ json: PAGE_ONE })
  })
  await page.route(DETAIL_URL, async route => {
    verifies.push(new URL(route.request().url()).pathname)
    await route.fulfill({ json: view('77', '2026-12-06T02:00:00Z') })
  })
  await page.goto('/coach/members/12/measurements')
  await page.getByLabel('测量时间').fill('2026-12-06T10:00')
  await page.getByLabel('身高').fill('172')
  await page.getByLabel('体重').fill('65.5')
  await page.getByRole('button', { name: '保存体测记录' }).click()
  // 程序自动核实一次：POST 只发一次，核实查的是记录编号。
  await expect(page.getByText('已保存体测记录')).toBeVisible()
  expect(posts).toHaveLength(1)
  expect(verifies).toEqual(['/api/measurements/77'])
  expect(listCalls().length).toBeGreaterThan(0)
})

test('mock：录入结果未知无 recordId——待核实面板给「刷新列表核对」，点击重取列表，不自动重发', async ({ page }) => {
  await signIn(page, COACH)
  let posts = 0
  const { listCalls } = await mockList(page, async route => {
    if (route.request().method() === 'POST') {
      posts += 1
      await route.abort('connectionrefused')
      return
    }
    await route.fulfill({ json: PAGE_ONE })
  })
  await page.goto('/coach/members/12/measurements')
  await page.getByLabel('测量时间').fill('2026-12-06T10:00')
  await page.getByLabel('身高').fill('172')
  await page.getByLabel('体重').fill('65.5')
  await page.getByRole('button', { name: '保存体测记录' }).click()
  // 待核实面板：说明 + 两个动作，输入冻结。
  await expect(page.getByText('保存结果待核实')).toBeVisible()
  await expect(page.getByText('刷新下方列表确认是否已生成记录')).toBeVisible()
  await expect(page.getByRole('button', { name: '刷新列表核对' })).toBeVisible()
  await expect(page.getByRole('button', { name: '重新提交（可能重复）' })).toBeVisible()
  await expect(page.getByLabel('身高')).toBeEditable({ editable: false })
  const before = listCalls().length
  await page.getByRole('button', { name: '刷新列表核对' }).click()
  await expect(listCalls().length).toBeGreaterThan(before)
  // 程序不自动重发 POST。
  expect(posts).toBe(1)
})

test('mock：提交在途时经地址栏换会员，迟到的提交结果不写新页面', async ({ page }) => {
  await signIn(page, COACH)
  let releasePost!: () => void
  const postGate = new Promise<void>(resolve => { releasePost = resolve })
  await mockList(page, async route => {
    if (route.request().method() === 'POST') {
      // 应答挂起直到页面已经离开；整页导航后请求通常已被浏览器取消，fulfill 失败可忽略。
      await postGate
      try {
        await route.fulfill({ json: view('77', '2026-12-06T02:00:00Z') })
      } catch { /* 请求已随导航取消 */ }
      return
    }
    await route.fulfill({ json: PAGE_ONE })
  })
  await page.goto('/coach/members/12/measurements')
  await page.getByLabel('测量时间').fill('2026-12-06T10:00')
  await page.getByLabel('身高').fill('172')
  await page.getByLabel('体重').fill('65.5')
  // 先注册等待再点击：请求可能比点击返回后的注册更快发出。
  const postPromise = page.waitForRequest(request => request.method() === 'POST' && request.url().includes('/api/measurements'))
  await page.getByRole('button', { name: '保存体测记录' }).click()
  // POST 已真实发出并挂在拦截里。
  await postPromise
  // 经地址栏直跳另一名会员：整页导航，旧实例销毁；随后放行迟到的成功应答。
  await page.goto('/coach/members/34/measurements')
  releasePost()
  await expect(page.getByText('会员 34')).toBeVisible()
  // 新页面没有旧提交的成功态、成功提示或待核实面板。
  await expect(page.getByText('已保存体测记录')).toHaveCount(0)
  await expect(page.getByText('测量时间 2026-12-06，记录编号 77。')).toHaveCount(0)
  await expect(page.getByText('保存结果待核实')).toHaveCount(0)
})

test('mock：会员体测页对比区自动选最早最晚发参，结果板展示三格差值', async ({ page }) => {
  await signIn(page, MEMBER)
  const compares: string[][] = []
  await mockList(page)
  await page.route(COMPARE_URL, async route => {
    const params = new URL(route.request().url()).searchParams
    compares.push([params.get('beforeId') ?? '', params.get('afterId') ?? ''])
    await route.fulfill({ json: COMPARISON })
  })
  await page.goto('/measurements')
  // 选项按 (measuredAt, id) 升序后最早 = 2026-08-19（编号 9），最晚 = 2026-10-19（编号 7）。
  // 自动选择要等列表与选项请求都应答后才发出对比请求，断言普通数组必须带轮询重试。
  await expect.poll(() => compares).toEqual([['9', '7']])
  const board = page.locator('[aria-label="对比结果"]')
  await expect(board.locator('.board__cell')).toHaveCount(3)
  await expect(board).toContainText('-1.00')
  await expect(board).toContainText('-1.40')
  await expect(board).toContainText('-0.70')
  await expect(board).toContainText('173.00 cm → 172.00 cm')
})

test('mock：教练对无授权会员查看体测，403 给替换式错误态与返回首页', async ({ page }) => {
  await signIn(page, COACH)
  await mockList(page, route => route.fulfill({
    status: 403, json: errorPayload('没有该会员当前有效的授课预约', 'continue', 'PermissionDeniedError'),
  }))
  await page.goto('/coach/members/99/measurements')
  const alert = page.getByRole('alert')
  await expect(alert).toBeVisible()
  await expect(alert).toContainText('没有该会员当前有效的授课预约')
  await expect(alert.getByRole('link', { name: '返回首页' })).toHaveAttribute('href', '/coach/sessions')
  // 替换式错误态：记分牌与表单之外不再有列表；可编辑的录入表单与主按钮一并撤掉。
  await expect(page.locator('tbody tr')).toHaveCount(0)
  await expect(page.locator('.board')).toHaveCount(0)
  await expect(page.locator('form')).toHaveCount(0)
  await expect(page.locator('.btn-primary')).toHaveCount(0)
})

// 390 窄屏卡片态的网格断言集中在一次 evaluate 里取：行的归属看 computed gridRowStart
// （同一行的格因 align-items: center 包围盒高度不同，y 值不相等），y 只用于跨行排序。
async function readCardCells(page: Page): Promise<{
  height: { content: string; y: number; row: string }
  weight: { content: string; y: number; row: string }
  fat: { content: string; y: number; row: string }
  member: { content: string; y: number; row: string }
  actionRow: string
  idRow: string
  idY: number
}> {
  return page.evaluate(() => {
    const read = (selector: string) => {
      const cell = document.querySelector(selector)!
      const rect = cell.getBoundingClientRect()
      return {
        content: getComputedStyle(cell, '::before').content,
        y: Math.round(rect.y),
        row: getComputedStyle(cell).gridRowStart,
      }
    }
    // 会员页不渲染会员编号列，读到 null 时回一个空值让类型完整。
    const memberCell = document.querySelector('td.c-member')
    const idCell = document.querySelector('td.c-id')!
    return {
      height: read('td.c-height'),
      weight: read('td.c-weight'),
      fat: read('td.c-fat'),
      member: memberCell
        ? { content: getComputedStyle(memberCell, '::before').content, y: Math.round(memberCell.getBoundingClientRect().y), row: getComputedStyle(memberCell).gridRowStart }
        : { content: '', y: -1, row: '' },
      actionRow: getComputedStyle(document.querySelector('td.c-action')!).gridRowStart,
      idRow: getComputedStyle(idCell).gridRowStart,
      idY: Math.round(idCell.getBoundingClientRect().y),
    }
  })
}

test('mock：会员页 390 卡片数值带列名与单位，按钮在第一行，展开详情占满卡片内容宽', async ({ page }) => {
  await signIn(page, MEMBER)
  await mockList(page)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/measurements')
  await expect(page.locator('tbody tr:not(.expanded-row)').first()).toBeVisible()
  const cells = await readCardCells(page)
  // 列名沿用表头文字（含单位），三个数值格各占一行、自上而下排列。
  expect(cells.height.content).toContain('身高 (cm)')
  expect(cells.weight.content).toContain('体重 (kg)')
  expect(cells.fat.content).toContain('体脂率 (%)')
  // 按钮与编号同一行（第一行末列），数值行依次排在其后。
  expect(cells.actionRow).toBe(cells.idRow)
  expect(cells.height.y).toBeGreaterThan(cells.idY)
  expect(cells.weight.y).toBeGreaterThan(cells.height.y)
  expect(cells.fat.y).toBeGreaterThan(cells.weight.y)
  // 展开行不参与卡片列网格：详情块与卡片内容区同宽（卡片盒宽含左右各 1px 边框与 16px 内边距，内容宽从计算样式推导）。
  await page.getByRole('button', { name: '详情' }).first().click()
  const expanded = await page.evaluate(() => {
    const row = document.querySelector('tr.expanded-row')!
    const detail = row.querySelector('.expanded-sheet')!.getBoundingClientRect()
    const card = row.closest('.sheet')!
    const cardRect = card.getBoundingClientRect()
    const cs = getComputedStyle(card)
    const cardContentWidth = Math.round(cardRect.width
      - parseFloat(cs.borderLeftWidth) - parseFloat(cs.borderRightWidth)
      - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight))
    return {
      display: getComputedStyle(row).display,
      detailWidth: Math.round(detail.width),
      cardContentWidth,
    }
  })
  expect(expanded.display).toBe('block')
  expect(expanded.cardContentWidth).toBeGreaterThan(0)
  expect(expanded.detailWidth).toBe(expanded.cardContentWidth)
})

test('mock：教练页 390 卡片补会员编号行，按钮回到第一行', async ({ page }) => {
  await signIn(page, COACH)
  await mockList(page)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/coach/members/12/measurements')
  await expect(page.locator('tbody tr:not(.expanded-row)').first()).toBeVisible()
  const cells = await readCardCells(page)
  // 会员编号行在第一行与数值行之间；按钮与记录编号同一行（第一行末列）。
  expect(cells.member.content).toContain('会员编号')
  expect(cells.actionRow).toBe(cells.idRow)
  expect(cells.member.y).toBeGreaterThan(cells.idY)
  expect(cells.height.y).toBeGreaterThan(cells.member.y)
  expect(cells.weight.y).toBeGreaterThan(cells.height.y)
  expect(cells.fat.y).toBeGreaterThan(cells.weight.y)
})
