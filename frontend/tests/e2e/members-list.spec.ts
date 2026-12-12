import { expect, test } from '@playwright/test'
import { signIn } from './support'

const RECEPTIONIST = { accountId: '1', role: 'receptionist', memberId: null, coachId: null }
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const CREATED = '2026-10-19T02:00:00Z'
// 形状按合同 MemberView；编号用十进制字符串，可空字段保留 null。
const MEMBERS = [
  { id: '12', name: 'Alice', phone: '18212340014', status: 'active', archivedAt: null, createdAt: CREATED, updatedAt: CREATED },
  { id: '13', name: 'Alice Chen', phone: null, status: 'active', archivedAt: null, createdAt: CREATED, updatedAt: CREATED },
  { id: '14', name: 'Eve', phone: '0591-8800', status: 'archived', archivedAt: CREATED, createdAt: CREATED, updatedAt: CREATED },
]
const LIST_URL = /\/api\/members(\?|$)/

function errorPayload(message: string, action: string, errorType: string) {
  return { message, action, errorType, requestId: null, recordId: null }
}

test('mock：前台首页进入会员列表，按合同响应渲染表格、脱敏和分页', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  await page.route(LIST_URL, route => route.fulfill({ json: { items: MEMBERS, total: 3, page: 1, pageSize: 20 } }))
  await page.goto('/')
  await expect(page).toHaveURL(/\/front\/members$/)
  await expect(page.getByRole('heading', { level: 1, name: '会员资料' })).toBeVisible()
  await expect(page.getByRole('banner').getByText('前台', { exact: true })).toBeVisible()
  await expect(page.getByText('账号 1', { exact: true })).toBeVisible()
  const rows = page.locator('tbody tr')
  await expect(rows).toHaveCount(3)
  await expect(rows.nth(0)).toContainText('182****0014')
  await expect(rows.nth(0)).not.toContainText('18212340014')
  await expect(rows.nth(1)).toContainText('—')
  await expect(rows.nth(2)).toContainText('已归档')
  await expect(page.getByText('共 3 位会员')).toBeVisible()
  await expect(page.getByText('时间按浏览器时区显示。')).toBeVisible()
  // 没有生效的筛选条件时不显示“清除筛选”。
  await expect(page.getByRole('button', { name: '清除筛选' })).toHaveCount(0)

  const nav = page.getByRole('navigation', { name: '功能导航' })
  await expect(nav.getByRole('link', { name: '会员资料', exact: true })).toHaveAttribute('aria-current', 'page')
  await expect(nav.getByRole('link', { name: '销售办理', exact: true })).not.toHaveClass(/todo/)
  await expect(nav.getByRole('heading', { name: '销售与收款' })).toBeVisible()

  await rows.nth(1).click()
  await expect(page).toHaveURL(/\/front\/members\/13$/)
})

test('mock：管理员外壳与账号页入口', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, route => route.fulfill({ json: { items: MEMBERS, total: 3, page: 1, pageSize: 20 } }))
  await page.goto('/')
  await expect(page).toHaveURL(/\/admin\/members$/)
  await expect(page.getByRole('heading', { level: 1, name: '会员管理' })).toBeVisible()
  const nav = page.getByRole('navigation', { name: '功能导航' })
  await expect(nav.getByRole('heading')).toHaveText(['前台业务', '管理配置', '到课与器械', '统计与查询', '公共'])
  await expect(nav.getByRole('link', { name: '会员管理', exact: true })).toHaveAttribute('aria-current', 'page')
  await expect(nav.getByRole('link', { name: '会员资料', exact: true })).not.toHaveAttribute('aria-current', 'page')

  // 账号列表是另一个接口（/api/accounts），这条用例单独给一份空应答，断言空库空态的标题。
  await page.route(/\/api\/accounts(\?|$)/, route => route.fulfill({ json: { items: [], total: 0, page: 1, pageSize: 20 } }))
  await nav.getByRole('link', { name: '账号管理', exact: true }).click()
  await expect(page).toHaveURL(/\/admin\/accounts$/)
  await expect(page.getByRole('heading', { level: 1, name: '账号管理' })).toBeVisible()
  await expect(nav.getByRole('link', { name: '账号管理', exact: true })).toHaveAttribute('aria-current', 'page')
  await expect(page.getByText('还没有账号')).toBeVisible()
})

test('mock：教练首页进入我的课表', async ({ page }) => {
  await signIn(page, { accountId: '3', role: 'coach', memberId: null, coachId: '5' })
  // 课表页现在会请求 /api/sessions，拦下并返回合同形状的空页，让页面走已排课的空态。
  await page.route(/\/api\/sessions(\?|$)/, route => route.fulfill({
    json: { items: [], total: 0, page: 1, pageSize: 20 },
  }))
  await page.goto('/')
  await expect(page).toHaveURL(/\/coach\/sessions$/)
  await expect(page.getByRole('heading', { level: 1, name: '我的课表' })).toBeVisible()
  await expect(page.getByRole('heading', { level: 2, name: '现在没有已排课的课次' })).toBeVisible()
  await expect(page.getByRole('banner').getByText('教练', { exact: true })).toBeVisible()
})

test('mock：筛选写入地址栏，刷新后还原同一页', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const searches: string[] = []
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    searches.push(url.search)
    const keyword = url.searchParams.get('keyword') ?? ''
    const status = url.searchParams.get('status')
    const items = MEMBERS.filter(member =>
      member.name.toLowerCase().includes(keyword.toLowerCase()) && (!status || member.status === status))
    await route.fulfill({ json: { items, total: items.length, page: 1, pageSize: 20 } })
  })
  await page.goto('/front/members')
  await expect(page.locator('tbody tr')).toHaveCount(3)
  // 分页默认值不进地址栏，但接口请求始终带 page 与 pageSize。
  expect(searches.at(-1)).toBe('?page=1&pageSize=20')

  await page.getByLabel('姓名', { exact: true }).fill('alice')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/front\/members\?keyword=alice$/)
  await expect(page.locator('tbody tr')).toHaveCount(2)
  expect(searches.at(-1)).toBe('?page=1&pageSize=20&keyword=alice')

  await page.getByRole('button', { name: '已归档', exact: true }).click()
  await expect(page).toHaveURL(/status=archived/)
  await expect(page.getByText('没有找到匹配的会员')).toBeVisible()

  await page.reload()
  await expect(page.getByLabel('姓名', { exact: true })).toHaveValue('alice')
  await expect(page.getByRole('button', { name: '已归档', exact: true })).toHaveAttribute('aria-pressed', 'true')

  await page.getByRole('button', { name: '清除筛选' }).first().click()
  await expect(page).toHaveURL(/\/front\/members$/)
  await expect(page.locator('tbody tr')).toHaveCount(3)
})

test('mock：列表加载失败显示原因，重试后恢复', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  let attempts = 0
  await page.route(LIST_URL, async route => {
    attempts += 1
    if (attempts === 1) await route.abort()
    else await route.fulfill({ json: { items: MEMBERS, total: 3, page: 1, pageSize: 20 } })
  })
  await page.goto('/front/members')
  const alert = page.getByRole('alert')
  await expect(alert.getByRole('heading', { name: '会员列表加载失败' })).toBeVisible()
  await expect(alert).toContainText('暂时无法连接服务。请检查网络后重试。')
  await alert.getByRole('button', { name: '重试', exact: true }).click()
  await expect(page.locator('tbody tr')).toHaveCount(3)
  expect(attempts).toBe(2)
})

test('mock：服务端拒绝时显示安全消息', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  await page.route(LIST_URL, route => route.fulfill({
    status: 403, json: errorPayload('当前角色不能查询会员列表', 'continue', 'PermissionDenied'),
  }))
  await page.goto('/front/members')
  await expect(page.getByRole('alert')).toContainText('当前角色不能查询会员列表')
})
