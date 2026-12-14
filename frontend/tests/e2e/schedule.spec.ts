import { expect, test } from '@playwright/test'
import { signIn } from './support'

const MEMBER = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const COACH = { accountId: '3', role: 'coach', memberId: null, coachId: '13' }
// 列表与详情接口的路径不同：列表不带编号，详情以数字结尾。
const LIST_URL = /\/api\/sessions(\?|$)/
const DETAIL_URL = /\/api\/sessions\/\d+$/

const STAMP = '2026-11-21T06:30:00Z'
const START = '2099-01-05T02:00:00Z'
const END = '2099-01-05T03:00:00Z'

function session(overrides: Record<string, unknown> = {}) {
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

function pageOf(items: unknown[], total = items.length, page = 1, pageSize = 20) {
  return { items, total, page, pageSize }
}

function errorPayload(message: string, action: string, errorType: string) {
  return { message, action, errorType, requestId: null, recordId: null }
}

test('mock：会员首页进入课程安排，按合同响应渲染课次、余位、状态与分页', async ({ page }) => {
  await signIn(page, MEMBER)
  const rows = [
    session(),
    session({ id: '9002', courseName: '力量训练入门', coach: { id: '5', name: '王教练', isActive: true, createdAt: STAMP, updatedAt: STAMP }, startsAt: '2099-01-06T06:00:00Z', endsAt: '2099-01-06T07:00:00Z', availableCount: 3 }),
    // 一条课名很长的记录验证单元格内折行；一条已满的记录验证「已满」徽标。
    session({ id: '9003', courseName: '体态评估与训练计划制定的一对一深度体验课程安排', availableCount: 0 }),
  ]
  await page.route(LIST_URL, route => route.fulfill({ json: pageOf(rows, 3) }))
  await page.goto('/')
  await expect(page).toHaveURL(/\/sessions$/)
  await expect(page.getByRole('heading', { level: 1, name: '课程安排' })).toBeVisible()
  await expect(page.getByRole('banner').getByText('会员', { exact: true })).toBeVisible()

  const table = page.locator('tbody tr')
  await expect(table).toHaveCount(3)
  // 时间两行：日期与时分各一段（浏览器时区 Asia/Shanghai，2099-01-05T02:00:00Z 显示为 10:00）。
  await expect(table.nth(0).locator('.c-time .num')).toHaveText('2099-01-05')
  await expect(table.nth(0).locator('.c-time small')).toHaveText('10:00–11:00')
  await expect(table.nth(0)).toContainText('体态评估体验课')
  await expect(table.nth(0)).toContainText('李教练')
  await expect(table.nth(0)).toContainText('私教室 B')
  await expect(table.nth(0)).toContainText('余 1')
  await expect(table.nth(1)).toContainText('余 3')
  await expect(table.nth(2)).toContainText('已满')
  await expect(table.nth(0).locator('.badge')).toHaveText('已排课')
  await expect(page.getByText('共 3 节课次')).toBeVisible()
  await expect(page.getByText('时间按浏览器时区显示；日期筛选按门店营业时区计算。')).toBeVisible()
  await expect(page.getByRole('heading', { name: '相关功能未实现' })).toHaveCount(0)
  await expect(page.locator('.btn-primary:visible')).toHaveCount(0)
})

test('mock：日期筛选写入地址栏，请求携带前含后不含的日期窗口，刷新后还原', async ({ page }) => {
  await signIn(page, MEMBER)
  const searches: string[] = []
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    searches.push(url.search)
    await route.fulfill({ json: pageOf([session()]) })
  })
  await page.goto('/sessions')
  await expect(page.locator('tbody tr')).toHaveCount(1)

  await page.getByLabel('开始日期').fill('2099-01-05')
  await page.getByLabel('结束日期').fill('2099-01-06')
  await page.getByRole('button', { name: '查询' }).click()
  await expect(page).toHaveURL(/start=2099-01-05&end=2099-01-06$/)
  // 发送参数的顺序跟随实现里的对象键序：page、pageSize、start、end、status。
  await expect.poll(() => searches.at(-1)).toBe('?page=1&pageSize=20&start=2099-01-05&end=2099-01-07&status=scheduled')
  // 日期窗口写进记分牌的筛选摘要（限定范围，避免与表格时间列的同段文本混淆）。
  await expect(page.getByLabel('列表概览').getByText('2099-01-05 至 2099-01-06')).toBeVisible()

  await page.reload()
  await expect(page.getByLabel('开始日期')).toHaveValue('2099-01-05')
  await expect(page.getByLabel('结束日期')).toHaveValue('2099-01-06')
})

test('mock：筛选无结果提供清除筛选，空课表与它区分', async ({ page }) => {
  await signIn(page, MEMBER)
  // 同一 URL 只注册一次拦截：前半段带 start 的请求回空页（筛选无结果），清空筛选后 reload
  // 的不带 start 的请求也回空页（真正的空课表）。
  let cleared = false
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    if (cleared || url.searchParams.has('start')) await route.fulfill({ json: pageOf([], 0) })
    else await route.fulfill({ json: pageOf([session(), session({ id: '9002', courseName: '力量训练入门', coach: { id: '5', name: '王教练', isActive: true, createdAt: STAMP, updatedAt: STAMP }, startsAt: '2099-01-06T06:00:00Z', endsAt: '2099-01-06T07:00:00Z', availableCount: 3 })], 2) })
  })
  await page.goto('/sessions')
  await expect(page.locator('tbody tr')).toHaveCount(2)

  await page.getByLabel('开始日期').fill('2099-01-05')
  await page.getByLabel('结束日期').fill('2099-01-06')
  await page.getByRole('button', { name: '查询' }).click()
  await expect(page.getByRole('heading', { level: 2, name: '这个日期范围内没有课次' })).toBeVisible()
  await page.getByRole('button', { name: '清除筛选' }).first().click()
  await expect(page.locator('tbody tr')).toHaveCount(2)

  // 清空筛选后再让接口一律返回空页：这是真正的空课表，没有清除筛选按钮。
  cleared = true
  await page.reload()
  await expect(page.getByRole('heading', { level: 2, name: '现在没有可约的课次' })).toBeVisible()
  await expect(page.getByRole('button', { name: '清除筛选' })).toHaveCount(0)
})

test('mock：只按教练筛选的空结果里清除筛选，未提交的日期草稿一并清掉', async ({ page }) => {
  await signIn(page, MEMBER)
  const searches: string[] = []
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    searches.push(url.search)
    const coachId = url.searchParams.get('coachId')
    await route.fulfill({ json: coachId ? pageOf([], 0) : pageOf([session()], 1) })
  })
  await page.goto('/sessions')
  await expect(page.locator('tbody tr')).toHaveCount(1)

  // 点教练名只看这位教练：筛选无结果，出现空状态；地址栏的日期本来是空。
  await page.getByRole('button', { name: '只看 李教练 的课次' }).click()
  await expect(page.getByRole('heading', { level: 2, name: '这位教练暂时没有可约的课次' })).toBeVisible()

  // 输入未提交的日期草稿后点空状态里的「清除筛选」：输入框一并清空，教练条件也清掉。
  await page.getByLabel('开始日期').fill('2099-01-05')
  await page.getByLabel('结束日期').fill('2099-01-06')
  await page.locator('.state').getByRole('button', { name: '清除筛选' }).click()
  await expect(page.getByLabel('开始日期')).toHaveValue('')
  await expect(page.getByLabel('结束日期')).toHaveValue('')
  await expect(page).toHaveURL(/\/sessions$/)
  await expect(page.locator('tbody tr')).toHaveCount(1)

  // 再点「查询」：旧草稿不会被重新套上——地址栏仍是 /sessions（套上会出现 start=2099-01-05），
  // 且没有发出过带 start 的请求。清除后回到与首次加载相同的查询键，列表直接用缓存，本来就不再发请求。
  await page.getByRole('button', { name: '查询' }).click()
  await expect(page).toHaveURL(/\/sessions$/)
  expect(searches.some(search => search.includes('start='))).toBe(false)
})

test('mock：课表加载失败显示替换式错误并可重试，已有结果后的失败保留表格', async ({ page }) => {
  await signIn(page, MEMBER)
  // 同一 URL 只注册一次拦截，按请求次序与页码分支：首载（第 1 次）与点「下一页」（第 3 次）
  // 回 500，重试（第 2 次第 1 页、第 4 次第 2 页）回成功数据。
  let attempts = 0
  await page.route(LIST_URL, async route => {
    attempts += 1
    const pageNum = Number(new URL(route.request().url()).searchParams.get('page') ?? 1)
    const items = pageNum === 2 ? [session({ id: '9003', courseName: '拉伸放松' })] : [
      session(),
      session({ id: '9002', courseName: '力量训练入门', coach: { id: '5', name: '王教练', isActive: true, createdAt: STAMP, updatedAt: STAMP }, startsAt: '2099-01-06T06:00:00Z', endsAt: '2099-01-06T07:00:00Z', availableCount: 3 }),
    ]
    if (attempts === 1 || attempts === 3) await route.fulfill({ status: 500, json: errorPayload('数据库暂时不可用。', 'continue', 'StorageError') })
    else await route.fulfill({ json: pageOf(items, 40) })
  })
  await page.goto('/sessions')
  const alert = page.getByRole('alert')
  await expect(alert.getByRole('heading', { name: '课程安排加载失败' })).toBeVisible()
  await expect(alert).toContainText('数据库暂时不可用。')
  await alert.getByRole('button', { name: '重试', exact: true }).click()
  await expect(page.locator('tbody tr')).toHaveCount(2)

  // 首页 total 40、每页 20 条，有第二页；点「下一页」时让这次请求失败：失败的查询不带占位数据，
  // 与首载失败同样整页替换成「课程安排加载失败」（与会员列表页行为一致）。
  await page.getByRole('button', { name: '下一页' }).click()
  const alertTwo = page.getByRole('alert')
  await expect(alertTwo.getByRole('heading', { name: '课程安排加载失败' })).toBeVisible()
  await expect(alertTwo).toContainText('数据库暂时不可用。')

  // 重试后出现第二页。
  await alertTwo.getByRole('button', { name: '重试', exact: true }).click()
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(page.getByText('拉伸放松')).toBeVisible()
})

test('mock：从课表点行进入课次详情，按课次视图渲染并可返回', async ({ page }) => {
  await signIn(page, MEMBER)
  await page.route(LIST_URL, route => route.fulfill({ json: pageOf([session()]) }))
  await page.route(DETAIL_URL, route => route.fulfill({ json: session() }))
  await page.goto('/sessions')
  await page.locator('tbody tr').first().click()
  await expect(page).toHaveURL(/\/sessions\/9001$/)
  await expect(page.getByRole('heading', { level: 1, name: '课次详情' })).toBeVisible()
  // 标识区：课程名、日期时段与状态徽标、课次编号辅助行
  const identity = page.locator('.session-identity')
  await expect(identity.locator('.session-identity__name')).toHaveText('体态评估体验课')
  await expect(identity.locator('.session-identity__meta .num')).toHaveText('2099-01-05 10:00–11:00')
  await expect(identity.locator('.session-identity__meta .badge')).toHaveText('已排课')
  await expect(identity.locator('.session-identity__id .num')).toHaveText('9001')
  const panel = page.locator('.sheet.detail')
  await expect(panel).toContainText('体态评估体验课')
  await expect(panel).toContainText('私教课')
  await expect(panel).toContainText('60 分钟')
  await expect(panel).toContainText('李教练')
  await expect(panel).toContainText('私教室 B')
  await expect(panel).toContainText('2 层东区')
  await expect(panel).toContainText('2099-01-05 10:00')
  await expect(panel).toContainText('2099-01-05 11:00')
  await expect(panel).toContainText('容量')
  await expect(panel).toContainText('已约')
  await expect(panel).toContainText('余位')
  // 教练名与场地名是纯文本，不是链接。
  await expect(panel.getByRole('link', { name: '李教练' })).toHaveCount(0)
  await expect(panel.getByRole('link', { name: '私教室 B' })).toHaveCount(0)
  // 会员在可约课次的详情页有且只有一个主按钮「预约」；预约流程本身由 bookings.spec.ts 核对。
  const bookButton = page.locator('.btn-primary:visible')
  await expect(bookButton).toHaveCount(1)
  await expect(bookButton).toHaveText('预约')
  await page.getByRole('link', { name: '返回课程安排' }).click()
  await expect(page).toHaveURL(/\/sessions$/)
})

test('mock：课次详情 404 显示没有找到这个课次，非法编号不发请求', async ({ page }) => {
  await signIn(page, MEMBER)
  let detailRequests = 0
  // 点「返回课程安排」会请求列表接口，拦下返回空页，避免真实请求打到本机代理。
  await page.route(LIST_URL, route => route.fulfill({ json: pageOf([], 0) }))
  await page.route(DETAIL_URL, async route => {
    detailRequests += 1
    await route.fulfill({ status: 404, json: errorPayload('课次不存在', 'continue', 'NotFound') })
  })
  await page.goto('/sessions/9001')
  const alert = page.getByRole('alert')
  await expect(alert.getByRole('heading', { name: '没有找到这个课次' })).toBeVisible()
  await expect(alert).toContainText('这个课次不存在，或当前账号无法查看。')
  await expect(alert.getByRole('button', { name: '重试' })).toHaveCount(0)
  await alert.getByRole('link', { name: '返回课程安排' }).click()
  await expect(page).toHaveURL(/\/sessions$/)

  await page.goto('/sessions/abc')
  await expect(alert.getByRole('heading', { name: '没有找到这个课次' })).toBeVisible()
  await expect(alert).toContainText('课次编号应是不以 0 开头的正整数，请从课表或课程安排重新进入。')
  expect(detailRequests).toBe(1)
})

test('mock：点教练名只看这位教练的课次，移除标签后恢复', async ({ page }) => {
  await signIn(page, MEMBER)
  const searches: string[] = []
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    searches.push(url.search)
    const coachId = url.searchParams.get('coachId')
    const rows = coachId === '13' ? [session()] : [
      session(),
      session({ id: '9002', courseName: '力量训练入门', coach: { id: '5', name: '王教练', isActive: true, createdAt: STAMP, updatedAt: STAMP }, startsAt: '2100-02-05T06:00:00Z', endsAt: '2100-02-05T07:00:00Z', availableCount: 3 }),
    ]
    await route.fulfill({ json: pageOf(rows, rows.length) })
  })
  await page.goto('/sessions')
  await expect(page.locator('tbody tr')).toHaveCount(2)

  await page.getByRole('button', { name: '只看 李教练 的课次' }).click()
  await expect(page).toHaveURL(/coachId=13$/)
  await expect(page.locator('tbody tr')).toHaveCount(1)
  // 教练筛选在筛选条显示可移除标签；记分牌的筛选摘要里有同文本，限定到标签本身。
  await expect(page.locator('.session-coach-tag')).toContainText('教练：李教练')
  await expect.poll(() => searches.at(-1)).toContain('coachId=13')

  // 点标签上的移除按钮：教练条件清掉，两条记录都回来。
  await page.getByRole('button', { name: '移除教练筛选' }).click()
  await expect(page.locator('tbody tr')).toHaveCount(2)
  await expect(page).toHaveURL(/\/sessions$/)
})

test('mock：教练筛选无结果时，摘要与标签用教练编号兜底且不叠字', async ({ page }) => {
  await signIn(page, MEMBER)
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    const coachId = url.searchParams.get('coachId')
    await route.fulfill({ json: coachId ? pageOf([], 0) : pageOf([session()], 1) })
  })
  await page.goto('/sessions')
  await expect(page.locator('tbody tr')).toHaveCount(1)

  await page.getByRole('button', { name: '只看 李教练 的课次' }).click()
  await expect(page).toHaveURL(/coachId=13$/)
  // 无结果拿不到教练名：标签写「教练 13」（设计定案固定的写法），摘要写「教练：编号 13」。
  await expect(page.locator('.session-coach-tag')).toContainText('教练 13')
  await expect(page.getByLabel('列表概览').locator('.board__cell--filter')).toContainText('教练：编号 13')
  await expect(page.getByLabel('列表概览').locator('.board__cell--filter')).not.toContainText('教练：教练')
})

test('mock：教练首页进入我的课表，按状态与日期筛选本人课次，请求不带教练编号', async ({ page }) => {
  await signIn(page, COACH)
  const searches: string[] = []
  const rows = [
    session(),
    // 一条课名很长、一条场地名很长的记录，验证单元格内折行。
    session({ id: '9102', courseName: '针对久坐人群的体态评估与功能性训练课程安排', room: { id: '4', name: '私教室 B（2 层东侧靠窗位置）', location: '2 层东区', isActive: true, createdAt: STAMP, updatedAt: STAMP } }),
    session({ id: '9103', courseName: '拉伸放松', status: 'completed', occupiedCount: 1, availableCount: 0, startsAt: '2026-11-05T02:00:00Z', endsAt: '2026-11-05T03:00:00Z' }),
    session({ id: '9104', courseName: '恢复训练', status: 'cancelled', startsAt: '2026-11-06T02:00:00Z', endsAt: '2026-11-06T03:00:00Z' }),
  ]
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    searches.push(url.search)
    const status = url.searchParams.get('status')
    const filtered = status && status !== 'all' ? rows.filter(row => row.status === status) : rows
    await route.fulfill({ json: pageOf(filtered, filtered.length) })
  })
  await page.goto('/')
  await expect(page).toHaveURL(/\/coach\/sessions$/)
  await expect(page.getByRole('heading', { level: 1, name: '我的课表' })).toBeVisible()
  await expect(page.getByRole('banner').getByText('教练', { exact: true })).toBeVisible()
  await expect(page.getByText('只显示本人授课的课次。')).toBeVisible()
  // 首屏：请求带 status=scheduled 且不带 coachId；记录里只有已排课徽标，没有教练列。
  await expect.poll(() => searches.at(-1)).toBe('?page=1&pageSize=20&status=scheduled')
  await expect(page.locator('tbody tr')).toHaveCount(2)
  await expect(page.locator('tbody .badge')).toHaveText(['已排课', '已排课'])
  // 教练课表没有教练列，名额是「已约数 / 容量」（限定到名额列，记分牌页码也是「N / M」形）。
  await expect(page.locator('thead th')).toHaveText(['时间', '课程', '场地', '名额', '状态'])
  await expect(page.locator('tbody td.c-seats').first()).toHaveText('0 / 1')
  await expect(page.getByRole('heading', { name: '相关功能未实现' })).toHaveCount(0)

  // 点「已完成」：地址栏与请求都带 status=completed。
  await page.getByRole('button', { name: '已完成' }).click()
  await expect(page).toHaveURL(/status=completed/)
  await expect(page.locator('tbody .badge')).toHaveText(['已完成'])
  await expect.poll(() => searches.at(-1)).toContain('status=completed')

  // 点「全部」：地址栏写 status=all，请求不带 status，三种徽标各出现一次。
  await page.getByRole('button', { name: '全部' }).click()
  await expect(page).toHaveURL(/status=all/)
  await expect.poll(() => searches.at(-1)).toBe('?page=1&pageSize=20')
  await expect(page.locator('tbody .badge')).toHaveText(['已排课', '已排课', '已完成', '已取消'])
  // 已完成课次的名额「1 / 1」：限定到名额列，避免与记分牌页码「1 / 1」同时命中。
  await expect(page.locator('tbody td.c-seats', { hasText: '1 / 1' })).toHaveText('1 / 1')

  // 填日期后点查询：请求的 end 比地址栏大一天（前含后不含）。
  await page.getByLabel('开始日期').fill('2099-01-05')
  await page.getByLabel('结束日期').fill('2099-01-06')
  await page.getByRole('button', { name: '查询' }).click()
  await expect(page).toHaveURL(/start=2099-01-05&end=2099-01-06/)
  await expect.poll(() => searches.at(-1)).toContain('end=2099-01-07')

  // 教练课表的行不可点：点行后地址栏不变。query 键序跟随 toSessionLocationQuery：start、end、status。
  await page.locator('tbody tr').first().click()
  await expect(page).toHaveURL(/start=2099-01-05&end=2099-01-06&status=all$/)
  // 带 ?coachId=99 进入：请求仍不带 coachId。
  await page.goto('/coach/sessions?coachId=99')
  await expect.poll(() => searches.at(-1)).toBe('?page=1&pageSize=20&status=scheduled')
})
