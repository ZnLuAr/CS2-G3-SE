import { expect, test, type Page } from '@playwright/test'
import { signIn } from './support'

// 会员详情页：/front/members/:memberId（前台、管理员）与 /profile（会员）共用，用 page.route() 拦截 GET /api/members/<id> 返回合同形状的 MemberView。
const RECEPTIONIST = { accountId: '1', role: 'receptionist', memberId: null, coachId: null }
const MEMBER_ACTOR = { accountId: '7', role: 'member', memberId: '1043', coachId: null }
const CREATED = '2026-10-19T02:00:00Z'
// 形状按合同 MemberView；编号用十进制字符串，可空字段保留 null。浏览器测试固定在 UTC+8（playwright.config.ts 的 timezoneId），02:00Z 在这个时区是 10-19 10:00。
const MEMBER = { id: '1043', name: '林晓棠', phone: '13900000002', status: 'active', archivedAt: null, createdAt: CREATED, updatedAt: CREATED }
// 形状按合同 GymMembershipView；详情页的成功态会另查一次健身资格摘要。
const MEMBERSHIP = { memberId: '1043', businessDate: '2026-12-09', isMember: true, eligibleCardIds: ['31'] }
const LIST_URL = /\/api\/members(\?|$)/
// 只匹配详情（/api/members/ 后面跟编号，$ 锚定），不匹配列表，也不匹配资格摘要接口。
const DETAIL_URL = /\/api\/members\/\d+$/
const MEMBERSHIP_URL = /\/api\/members\/\d+\/gym-membership$/
const LIST_PAGE = {
  items: [MEMBER, { ...MEMBER, id: '1044', name: '顾清清' }, { ...MEMBER, id: '1045', name: 'Bob', status: 'archived', archivedAt: CREATED }],
  total: 3, page: 1, pageSize: 20,
}

function errorPayload(message: string, action: string, errorType: string) {
  return { message, action, errorType, requestId: null, recordId: null }
}

/** 详情页的成功态还会请求健身资格摘要；各用例统一拦下，避免落到真实网络。 */
async function mockMembership(page: Page): Promise<void> {
  await page.route(MEMBERSHIP_URL, route => route.fulfill({ json: MEMBERSHIP }))
}

test('mock：从列表点行进入详情，渲染会员卡、键值与关联业务；浏览器后退回列表后地址栏筛选仍在', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const requested: string[] = []
  await page.route(LIST_URL, route => route.fulfill({ json: LIST_PAGE }))
  await page.route(DETAIL_URL, route => {
    requested.push(new URL(route.request().url()).pathname)
    const id = new URL(route.request().url()).pathname.split('/').pop()
    route.fulfill({ json: { ...MEMBER, id } })
  })
  await mockMembership(page)
  await page.goto('/front/members?status=active')
  await expect(page.locator('tbody tr')).toHaveCount(3)

  await page.locator('tbody tr').first().click()
  await expect(page).toHaveURL(/\/front\/members\/1043$/)
  expect(requested).toEqual(['/api/members/1043'])
  await expect(page.getByRole('heading', { level: 1, name: '会员详情' })).toBeVisible()

  // 会员卡：编号、姓名、建档日期与挂牌徽章。
  const card = page.locator('.member-card')
  await expect(card.locator('.member-card__label')).toHaveText('会员编号')
  await expect(card.locator('.member-card__num')).toHaveText('1043')
  await expect(card.locator('.member-card__name')).toHaveText('林晓棠')
  await expect(card.locator('.member-card__since')).toHaveText('建档于 2026-10-19')
  await expect(card.locator('.badge')).toHaveText('有效')
  // 键值：完整号码（不脱敏）、状态、建档与更新时间；有效会员没有归档时间。
  const kv = page.locator('dl.kv')
  await expect(kv).toBeVisible()
  await expect(kv.locator('dt')).toHaveText(['联系方式', '状态', '建档时间', '更新时间'])
  await expect(kv.locator('dd').nth(0)).toHaveText('13900000002')
  await expect(kv.locator('dd').nth(1)).toHaveText('有效')
  await expect(page.getByText('时间按浏览器时区显示。')).toBeVisible()
  // 关联业务八行：权益两行换成链接（员工视角带会员编号），其余六行仍是占位；资格摘要是上方的一行数据摘要。
  await expect(page.getByRole('heading', { level: 2, name: '关联业务' })).toBeVisible()
  await expect(page.locator('.related__row')).toHaveCount(8)
  await expect(page.locator('.related__todo')).toHaveCount(6)
  await expect(page.locator('.related a')).toHaveCount(2)
  await expect(page.locator('.related a').first()).toHaveAttribute('href', '/entitlements/cards?memberId=1043')
  await expect(page.locator('.entitlement-summary')).toContainText('健身资格：生效中（可用来源 1 张）')
  await expect(page.locator('.btn-primary')).toHaveCount(1)
  await expect(page.getByRole('link', { name: '修改资料', exact: true })).toHaveAttribute('href', '/front/members/1043/edit')
  // 侧栏仍高亮「会员资料」（详情页属于它）。
  await expect(page.getByRole('navigation', { name: '功能导航' }).getByRole('link', { name: '会员资料', exact: true })).toHaveAttribute('aria-current', 'page')

  // 浏览器后退：筛选条件在地址栏里，回到列表后原样还原。
  await page.goBack()
  await expect(page).toHaveURL(/\/front\/members\?status=active$/)
  await expect(page.getByRole('button', { name: '有效', exact: true })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('tbody tr')).toHaveCount(3)

  // 页面上的「返回会员列表」是固定链接，落到不带筛选的列表入口。
  await page.locator('tbody tr').first().click()
  await expect(page).toHaveURL(/\/front\/members\/1043$/)
  await page.getByRole('link', { name: '返回会员列表', exact: true }).click()
  await expect(page).toHaveURL(/\/front\/members$/)
})

test('mock：详情 404 显示「没有找到这名会员」，不带重试，可返回会员列表', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  await page.route(DETAIL_URL, route => route.fulfill({ status: 404, json: errorPayload('会员不存在', 'continue', 'NotFoundError') }))
  await mockMembership(page)
  await page.route(LIST_URL, route => route.fulfill({ json: LIST_PAGE }))
  await page.goto('/front/members/999')
  const alert = page.getByRole('alert')
  await expect(alert.getByRole('heading', { name: '没有找到这名会员' })).toBeVisible()
  await expect(alert).toContainText('这名会员的档案不存在，或当前账号无法查看。')
  await expect(alert.getByRole('button')).toHaveCount(0)
  await expect(page.locator('.member-card')).toHaveCount(0)
  await expect(page.locator('.btn-primary')).toHaveCount(0)
  await alert.getByRole('link', { name: '返回会员列表', exact: true }).click()
  await expect(page).toHaveURL(/\/front\/members$/)
  await expect(page.locator('tbody tr')).toHaveCount(3)
})

test('mock：详情加载失败显示原因，重试后恢复', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  let attempts = 0
  await page.route(DETAIL_URL, async route => {
    attempts += 1
    if (attempts === 1) await route.abort()
    else await route.fulfill({ json: MEMBER })
  })
  await mockMembership(page)
  await page.goto('/front/members/1043')
  const alert = page.getByRole('alert')
  await expect(alert.getByRole('heading', { name: '会员资料加载失败' })).toBeVisible()
  await expect(alert).toContainText('暂时无法连接服务。请检查网络后重试。')
  await alert.getByRole('button', { name: '重试', exact: true }).click()
  await expect(page.locator('.member-card__name')).toHaveText('林晓棠')
  expect(attempts).toBe(2)
})

test('mock：资料已加载且过期后窗口重新可见触发后台刷新，刷新失败保留资料并在上方提示，重试后撤掉', async ({ page }) => {
  // 用假时钟推进时间：应用给查询设了 30 秒的过期时间，30 秒内窗口重新可见不会刷新。
  await page.clock.install()
  await signIn(page, RECEPTIONIST)
  let attempts = 0
  await page.route(DETAIL_URL, async route => {
    attempts += 1
    if (attempts === 2) await route.abort()
    else await route.fulfill({ json: MEMBER })
  })
  await mockMembership(page)
  await page.goto('/front/members/1043')
  await expect(page.locator('.member-card__name')).toHaveText('林晓棠')
  expect(attempts).toBe(1)

  await page.clock.fastForward(31_000)
  await page.evaluate(() => window.dispatchEvent(new Event('visibilitychange')))
  const alert = page.getByRole('alert')
  await expect(alert.getByRole('heading', { name: '会员资料刷新失败' })).toBeVisible()
  await expect(alert).toContainText('暂时无法连接服务。请检查网络后重试。')
  // 会员卡、键值、返回链接与「修改资料」都还在，提示不是替换式的错误态。
  await expect(page.locator('.member-card__name')).toHaveText('林晓棠')
  await expect(page.locator('dl.kv dd').nth(0)).toHaveText('13900000002')
  await expect(page.getByRole('link', { name: '返回会员列表', exact: true })).toBeVisible()
  await expect(page.locator('.btn-primary')).toHaveCount(1)

  await alert.getByRole('button', { name: '重试', exact: true }).click()
  await expect(alert).toHaveCount(0)
  await expect(page.locator('.member-card__name')).toHaveText('林晓棠')
  expect(attempts).toBe(3)
})

test('mock：会员在 /profile 只看本人档案，没有修改资料入口', async ({ page }) => {
  await signIn(page, MEMBER_ACTOR)
  const requested: string[] = []
  await page.route(DETAIL_URL, route => {
    requested.push(new URL(route.request().url()).pathname)
    route.fulfill({ json: MEMBER })
  })
  await mockMembership(page)
  await page.goto('/profile')
  await expect(page.getByRole('heading', { level: 1, name: '我的资料' })).toBeVisible()
  await expect(page.locator('.member-card__num')).toHaveText('1043')
  expect(requested).toEqual(['/api/members/1043'])
  await expect(page.locator('dl.kv dd').nth(0)).toHaveText('13900000002')
  // 会员本人的权益入口不带 memberId：查的就是本人。
  await expect(page.locator('.related a').first()).toHaveAttribute('href', '/entitlements/cards')
  await expect(page.locator('.btn-primary')).toHaveCount(0)
  await expect(page.getByRole('link', { name: '修改资料', exact: true })).toHaveCount(0)
  await expect(page.getByRole('link', { name: '返回会员列表', exact: true })).toHaveCount(0)
  await expect(page.getByRole('navigation', { name: '功能导航' }).getByRole('link', { name: '我的资料', exact: true })).toHaveAttribute('aria-current', 'page')
})

test('mock：地址栏编号不合法时不发请求，提示编号格式', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  let detailRequests = 0
  await page.route(DETAIL_URL, route => {
    detailRequests += 1
    route.fulfill({ json: MEMBER })
  })
  for (const id of ['abc', '012']) {
    await page.goto(`/front/members/${id}`)
    const alert = page.getByRole('alert')
    await expect(alert.getByRole('heading', { name: '没有找到这名会员' })).toBeVisible()
    await expect(alert).toContainText('会员编号应是不以 0 开头的正整数')
    await expect(page.locator('.loading')).toHaveCount(0)
  }
  expect(detailRequests).toBe(0)
  await page.getByRole('alert').getByRole('link', { name: '返回会员列表', exact: true }).click()
  await expect(page).toHaveURL(/\/front\/members$/)
})
