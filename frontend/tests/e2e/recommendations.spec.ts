import { expect, test } from '@playwright/test'
import { signIn } from './support'

// 课程推荐（会员页 /recommendations 与前台页 /front/recommendations）的浏览器用例：
// 全部走拦截接口的模拟响应，不起真实后端；同一 URL 模式在用例内只注册一次拦截，按请求参数分支应答。
const MEMBER = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const MEMBER_WITHOUT_PROFILE = { accountId: '9', role: 'member', memberId: null, coachId: null }
const RECEPTIONIST = { accountId: '1', role: 'receptionist', memberId: null, coachId: null }

// 列表与详情接口的路径不同：列表不带编号，详情以数字结尾。
const RECO_URL = /\/api\/recommendations(\?|$)/
const MEMBERS_URL = /\/api\/members(\?|$)/
const SESSION_DETAIL_URL = /\/api\/sessions\/\d+$/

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

function recommendation(overrides: Record<string, unknown> = {}) {
  return {
    courseId: '21',
    courseName: '体态评估体验课',
    score: 0.8734,
    reason: '与您上过的课程相似',
    upcomingSessions: [session()],
    ...overrides,
  }
}

function pageOf(items: unknown[], total = items.length, page = 1, pageSize = 3) {
  return { items, total, page, pageSize }
}

function errorPayload(message: string, action: string, errorType: string) {
  return { message, action, errorType, requestId: null, recordId: null }
}

test('mock：会员进入课程推荐，渲染推荐卡、理由、分数与可约课次，链接指向课次详情', async ({ page }) => {
  await signIn(page, MEMBER)
  const searches: string[] = []
  await page.route(RECO_URL, async route => {
    searches.push(new URL(route.request().url()).search)
    await route.fulfill({ json: pageOf([
      recommendation(),
      // 一条没有可约课次的记录验证空课次文案；一条不同的分数验证两位小数。
      recommendation({ courseId: '22', courseName: '力量训练入门', score: 0.42, reason: '暂无足够偏好信号，按热门程度推荐', upcomingSessions: [] }),
    ], 2, 1, 3) })
  })
  await page.goto('/recommendations')
  await expect(page).toHaveURL(/\/recommendations$/)
  await expect(page.getByRole('heading', { level: 1, name: '课程推荐' })).toBeVisible()
  await expect(page.getByRole('banner').getByText('会员', { exact: true })).toBeVisible()
  // 首次请求带本人编号与默认显示数量。
  await expect.poll(() => searches.at(-1)).toBe('?memberId=12&topN=3')

  const cards = page.locator('.rec-card')
  await expect(cards).toHaveCount(2)
  // 摘要行与脚注。
  await expect(page.locator('.rec-summary__total')).toContainText('共 2 门可推荐课程')
  await expect(page.getByText('时间按浏览器时区显示；推荐分数只用于排序（0～1），不代表百分比；推荐结果由系统定期刷新。')).toBeVisible()
  // 第一张卡：课程名与两位小数分数、理由、课次小表（时间 / 教练 / 场地 / 余位）与课次详情链接。
  const first = cards.nth(0)
  await expect(first.locator('.rec-card__name')).toHaveText('体态评估体验课')
  await expect(first.locator('.rec-card__score')).toHaveText('推荐分数 0.87')
  await expect(first.locator('.rec-card__reason')).toHaveText('与您上过的课程相似')
  const row = first.locator('tbody tr').first()
  await expect(row.locator('.rec-card__time .num')).toHaveText('2099-01-05')
  await expect(row.locator('.rec-card__time small')).toHaveText('10:00–11:00')
  await expect(row).toContainText('李教练')
  await expect(row).toContainText('私教室 B')
  await expect(row).toContainText('余 1')
  await expect(row.locator('a.rec-card__view')).toHaveAttribute('href', '/sessions/9001')
  // 第二张卡：没有可约课次时的占位句，分数 0.42 原样两位小数。
  const second = cards.nth(1)
  await expect(second.locator('.rec-card__score')).toHaveText('推荐分数 0.42')
  await expect(second.locator('.rec-card__none')).toHaveText('这门课暂时没有可约课次。')
  await expect(second.locator('a.rec-card__view')).toHaveCount(0)
  // 推荐页没有主按钮（查看课次是链接），也没有「相关功能未实现」占位。
  await expect(page.locator('.btn-primary:visible')).toHaveCount(0)
  await expect(page.getByRole('heading', { name: '相关功能未实现' })).toHaveCount(0)
})

test('mock：推荐为空显示空状态与定期刷新说明', async ({ page }) => {
  await signIn(page, MEMBER)
  await page.route(RECO_URL, route => route.fulfill({ json: pageOf([], 0) }))
  await page.goto('/recommendations')
  const empty = page.locator('.state--empty')
  await expect(empty.getByRole('heading', { level: 2, name: '现在没有可推荐的课程' })).toBeVisible()
  await expect(empty).toContainText('推荐由系统根据上课记录定期刷新，刚启动或暂无可约课时会显示为空，稍后再来看看。')
  // 会员角色的空态给「去看课程安排」的次要链接。
  await expect(empty.getByRole('link', { name: '去看课程安排' })).toHaveAttribute('href', '/sessions')
  // 空态没有重试按钮，也没有推荐卡；没有卡片就不显示摘要行与脚注。
  await expect(empty.getByRole('button')).toHaveCount(0)
  await expect(page.locator('.rec-card')).toHaveCount(0)
  await expect(page.locator('.rec-summary')).toHaveCount(0)
  await expect(page.locator('.footnote')).toHaveCount(0)
})

test('mock：课程推荐加载失败显示替换式错误并可重试，换显示数量后的失败也是替换式（卡片消失）', async ({ page }) => {
  await signIn(page, MEMBER)
  // 同一 URL 只注册一次拦截，按请求次序分支：首载（第 1 次）与切换显示数量（第 3 次）失败，重试（第 2 次）成功。
  let attempts = 0
  await page.route(RECO_URL, async route => {
    attempts += 1
    if (attempts === 1 || attempts === 3) {
      await route.fulfill({ status: 500, json: errorPayload('数据库暂时不可用。', 'continue', 'StorageError') })
    } else {
      await route.fulfill({ json: pageOf([recommendation()], 1) })
    }
  })
  await page.goto('/recommendations')
  // 首载失败：整页替换成加载失败错误态，没有卡片，也没有摘要行与脚注。
  const alert = page.getByRole('alert')
  await expect(alert.getByRole('heading', { name: '课程推荐加载失败' })).toBeVisible()
  await expect(alert).toContainText('数据库暂时不可用。')
  await expect(page.locator('.rec-card')).toHaveCount(0)
  await expect(page.locator('.rec-summary')).toHaveCount(0)
  await expect(page.locator('.footnote')).toHaveCount(0)
  await alert.getByRole('button', { name: '重试', exact: true }).click()
  await expect(page.locator('.rec-card')).toHaveCount(1)

  // 换显示数量是新查询键：新键失败时占位数据不适用，回到替换式错误态（与课表页翻页失败同一口径），卡片消失。
  await page.getByRole('button', { name: '5', exact: true }).click()
  await expect(alert.getByRole('heading', { name: '课程推荐加载失败' })).toBeVisible()
  await expect(alert).toContainText('数据库暂时不可用。')
  await expect(page.locator('.rec-card')).toHaveCount(0)
  // 重试拿到新键的数据。
  await alert.getByRole('button', { name: '重试', exact: true }).click()
  await expect(page.locator('.rec-card')).toHaveCount(1)
})

test('mock：切换显示数量写入地址栏并按新条数重新请求', async ({ page }) => {
  await signIn(page, MEMBER)
  const searches: string[] = []
  await page.route(RECO_URL, async route => {
    const url = new URL(route.request().url())
    searches.push(url.search)
    await route.fulfill({ json: pageOf([recommendation()], 40) })
  })
  await page.goto('/recommendations')
  await expect(page.locator('.rec-card')).toHaveCount(1)
  await expect(page.locator('.rec-summary__total')).toContainText('共 40 门可推荐课程，按推荐顺序显示前 1 门')

  // 分段点选 5：地址栏带 topN=5，下一次请求按 5 请求。
  await page.getByRole('button', { name: '5', exact: true }).click()
  await expect(page).toHaveURL(/topN=5$/)
  await expect.poll(() => searches.at(-1)).toBe('?memberId=12&topN=5')

  // 整页刷新口径（与通知页同一教训：切回还在新鲜期内的查询键时不重取）：地址栏的 topN 在刷新后还原，并按 5 重新请求。
  await page.reload()
  await expect(page).toHaveURL(/topN=5$/)
  await expect.poll(() => searches.at(-1)).toBe('?memberId=12&topN=5')
  await expect(page.locator('.rec-card')).toHaveCount(1)
})

test('mock：前台按姓名搜索会员并选择，查询目标会员的推荐', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const recoSearches: string[] = []
  const memberSearches: string[] = []
  await page.route(RECO_URL, async route => {
    recoSearches.push(new URL(route.request().url()).search)
    await route.fulfill({ json: pageOf([recommendation({ courseId: '31', courseName: '拉伸放松', reason: '暂无足够偏好信号，按热门程度推荐' })], 1) })
  })
  await page.route(MEMBERS_URL, async route => {
    const url = new URL(route.request().url())
    memberSearches.push(url.search)
    const keyword = url.searchParams.get('keyword')
    const rows = keyword
      ? [
          { id: '12', name: '张小', phone: null, status: 'active', archivedAt: null, createdAt: STAMP, updatedAt: STAMP },
          { id: '14', name: '张大名', phone: null, status: 'active', archivedAt: null, createdAt: STAMP, updatedAt: STAMP },
        ]
      : []
    await route.fulfill({ json: pageOf(rows, rows.length, 1, 10) })
  })
  await page.goto('/front/recommendations')
  await expect(page).toHaveURL(/\/front\/recommendations$/)
  await expect(page.getByRole('heading', { level: 1, name: '会员课程推荐' })).toBeVisible()
  // 未选会员：结果区不出现，查询推荐是唯一主按钮，推荐接口没被请求过。
  await expect(page.locator('.member-picker')).toBeVisible()
  await expect(page.locator('.rec')).toHaveCount(0)
  await expect(recoSearches).toHaveLength(0)
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await expect(page.locator('.btn-primary:visible')).toHaveText('查询推荐')

  // 姓名关键字搜索：在关键字框按回车调搜索（不触发「查询推荐」的表单提交），请求带关键字，结果表两名会员。
  await page.getByLabel('姓名关键字').fill('张')
  await page.getByLabel('姓名关键字').press('Enter')
  await expect(page.locator('.member-picker__results tbody tr')).toHaveCount(2)
  await expect.poll(() => memberSearches.at(-1)).toContain('keyword=')

  // 点第二行的「选择」：编号写进地址栏，推荐按该会员请求，面板收起为上下文标签。
  await page.locator('.member-picker__results tbody tr').nth(1).getByRole('button', { name: '选择' }).click()
  await expect(page).toHaveURL(/memberId=14$/)
  await expect.poll(() => recoSearches.at(-1)).toBe('?memberId=14&topN=3')
  await expect(page.locator('.rec-member .plate')).toHaveText('14')
  await expect(page.locator('.member-picker')).not.toBeVisible()
  await expect(page.locator('.btn-primary:visible')).toHaveCount(0)
  await expect(page.locator('.rec-card')).toHaveCount(1)
})

test('mock：前台输入不存在的会员编号显示没有找到这名会员并可重新选择', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  await page.route(RECO_URL, route => route.fulfill({ status: 404, json: errorPayload('会员不存在或不可见', 'continue', 'NotFound') }))
  await page.goto('/front/recommendations?memberId=99')
  const alert = page.getByRole('alert')
  await expect(alert.getByRole('heading', { name: '没有找到这名会员' })).toBeVisible()
  await expect(alert).toContainText('会员编号对应的档案不存在，或当前账号无法查看。')
  // 会员不存在时换会员的出口只留状态卡里的「重新选择会员」，上下文行只报编号。
  await expect(page.locator('.rec-member')).toContainText('99')
  await expect(page.locator('.rec-member button')).toHaveCount(0)
  // 404 没有重试按钮（同键重试必然再 404），出路是重新选择会员。
  await expect(alert.getByRole('button', { name: '重试' })).toHaveCount(0)
  await alert.getByRole('button', { name: '重新选择会员' }).click()
  // 地址栏的会员编号被清掉，回到选会员面板。
  await expect(page).toHaveURL(/\/front\/recommendations$/)
  await expect(page.locator('.member-picker')).toBeVisible()
  await expect(page.locator('.rec')).toHaveCount(0)
})

test('mock：前台查询的会员推荐为空显示前台口吻的空状态，不给动作', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  await page.route(RECO_URL, route => route.fulfill({ json: pageOf([], 0) }))
  await page.goto('/front/recommendations?memberId=12')
  const empty = page.locator('.state--empty')
  await expect(empty.getByRole('heading', { level: 2, name: '这名会员现在没有可推荐的课程' })).toBeVisible()
  await expect(empty).toContainText('推荐由系统根据上课记录定期刷新，刚启动或暂无可约课时会显示为空。')
  // 前台角色的空态不给动作链接，也没有摘要行与脚注。
  await expect(empty.getByRole('link')).toHaveCount(0)
  await expect(empty.getByRole('button')).toHaveCount(0)
  await expect(page.locator('.rec-summary')).toHaveCount(0)
  await expect(page.locator('.footnote')).toHaveCount(0)
})

test('mock：前台从推荐卡进入课次详情并返回课程推荐', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  await page.route(RECO_URL, route => route.fulfill({ json: pageOf([recommendation()], 1) }))
  await page.route(SESSION_DETAIL_URL, route => route.fulfill({ json: session() }))
  await page.goto('/front/recommendations?memberId=12')
  await expect(page.locator('.rec-card')).toHaveCount(1)
  // 课次详情路由对前台放开；推荐卡里的查看课次链接进入详情页。
  await page.locator('.rec-card__view').first().click()
  await expect(page).toHaveURL(/\/sessions\/9001$/)
  await expect(page.getByRole('heading', { level: 1, name: '课次详情' })).toBeVisible()
  // 前台角色的返回链接指向课程推荐页（会员角色才是「返回课程安排」）。
  const back = page.getByRole('link', { name: '返回课程推荐' })
  await expect(back).toBeVisible()
  await expect(back).toHaveAttribute('href', '/front/recommendations')
  await back.click()
  await expect(page).toHaveURL(/\/front\/recommendations$/)
  // 返回后目标会员编号不在地址栏：回到选会员面板重新选择。
  await expect(page.locator('.member-picker')).toBeVisible()
})

test('mock：会员账号无关联档案时不发请求，显示不带错误样式的说明状态卡', async ({ page }) => {
  await signIn(page, MEMBER_WITHOUT_PROFILE)
  let recoRequests = 0
  await page.route(RECO_URL, async route => {
    recoRequests += 1
    await route.fulfill({ json: pageOf([], 0) })
  })
  await page.goto('/recommendations')
  // 预期中的状态而不是故障：状态卡不带 role=alert，也不上错误色。
  await expect(page.getByRole('alert')).toHaveCount(0)
  const state = page.locator('.state')
  await expect(state.getByRole('heading', { level: 2, name: '当前账号没有关联会员档案' })).toBeVisible()
  await expect(state).toContainText('无法查询课程推荐，请联系前台处理。')
  await expect(state.getByRole('button')).toHaveCount(0)
  // 没有编号就无处发起查询：推荐接口没有收到过请求。
  expect(recoRequests).toBe(0)
  await expect(page.locator('.rec')).toHaveCount(0)
})
