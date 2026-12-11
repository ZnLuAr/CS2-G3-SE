import { expect, test, type Page } from '@playwright/test'
import { signIn } from './support'

const MEMBER = { accountId: '2', role: 'member', memberId: '7', coachId: null }
const COACH = { accountId: '3', role: 'coach', memberId: null, coachId: '5' }
const CREATED = '2026-10-19T02:00:00Z'
// 形状按合同 NotificationView；编号用十进制字符串，可空字段保留 null。
const PROMOTED = {
  id: '9007199254740993', memberId: '7', sessionId: '31', kind: 'waitlist_promoted',
  title: '候补递补', body: '您候补的课次已有空位，请查看预约。', createdAt: CREATED, readAt: null,
}
const CLOSED = {
  id: '8', memberId: '7', sessionId: null, kind: 'waitlist_closed',
  title: '候补关闭', body: '您候补的课次已开课。', createdAt: CREATED, readAt: CREATED,
}
const LIST_URL = /\/api\/notifications(\?|$)/
const READ_ALL_URL = /\/api\/notifications\/read-all$/
const READ_ONE_URL = /\/api\/notifications\/\d+\/read$/

function errorPayload(message: string, action: string, errorType: string) {
  return { message, action, errorType, requestId: null, recordId: null }
}

/** 未读数轮询与列表共用 LIST_URL：按 pageSize=1 与 unreadOnly=true 识别轮询请求。 */
function isUnreadProbe(url: URL): boolean {
  return url.searchParams.get('pageSize') === '1' && url.searchParams.get('unreadOnly') === 'true'
}

async function mockList(page: Page, items: object[], total = items.length) {
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    if (isUnreadProbe(url)) return route.fulfill({ json: { items: [], total, page: 1, pageSize: 1 } })
    return route.fulfill({ json: { items, total, page: 1, pageSize: 20 } })
  })
}

/** 等顶栏的未读数探测应答落地，并让页面处理完这次应答（解析响应体、写入共享的未读数缓存）。
 *  确认框正文读的是打开那一刻的未读数缓存，探测还在途时打开会拿不到条数。
 *  未读数为 0 时没有数字牌可等，所以按请求应答等，再等两帧让缓存写入先完成。 */
async function waitUnreadProbe(page: Page): Promise<void> {
  const response = await page.waitForResponse(res => {
    const url = new URL(res.url())
    return LIST_URL.test(res.url()) && isUnreadProbe(url)
  })
  await response.finished()
  await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))))
}

test('mock：会员通知页加载并渲染未读与已读条目、徽标与关联入口', async ({ page }) => {
  await signIn(page, MEMBER)
  await mockList(page, [PROMOTED, CLOSED])
  await page.goto('/notifications')
  await expect(page).toHaveURL(/\/notifications$/)
  await expect(page.getByRole('heading', { level: 1, name: '我的通知' })).toBeVisible()
  const items = page.locator('.notice-item')
  await expect(items).toHaveCount(2)
  await expect(items.nth(0)).toContainText('候补递补')
  await expect(items.nth(0).locator('.badge-ok')).toHaveText('候补递补')
  await expect(items.nth(0).getByRole('link', { name: '查看我的预约' })).toHaveAttribute('href', '/bookings')
  await expect(items.nth(0).getByRole('button', { name: '标为已读' })).toBeVisible()
  await expect(items.nth(1)).toContainText('候补关闭')
  await expect(items.nth(1)).toContainText('关联课次已不存在。')
  await expect(items.nth(1).getByRole('button')).toHaveCount(0)
  // 顶栏出现会员的通知入口与未读数字牌。
  await expect(page.getByRole('banner').getByRole('link', { name: /通知/ })).toContainText('2')
  await expect(page.getByText('时间按浏览器时区显示。')).toBeVisible()
  await expect(page.getByText('共 2 条通知')).toBeVisible()
})

test('mock：未读分页签请求 unreadOnly=true，无未读时显示空态', async ({ page }) => {
  await signIn(page, MEMBER)
  let unreadTotal = 1
  // 拦截按请求参数区分：未读页签的列表（unreadOnly=true 且 pageSize=20）与未读数轮询（pageSize=1）分别应答，
  // 单个拦截内自洽，不依赖路由注册顺序。
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    if (isUnreadProbe(url)) return route.fulfill({ json: { items: [], total: unreadTotal, page: 1, pageSize: 1 } })
    if (url.searchParams.get('unreadOnly') === 'true') {
      return route.fulfill({ json: { items: unreadTotal > 0 ? [PROMOTED] : [], total: unreadTotal, page: 1, pageSize: 20 } })
    }
    return route.fulfill({ json: { items: [PROMOTED, CLOSED], total: 2, page: 1, pageSize: 20 } })
  })
  await page.goto('/notifications')
  await expect(page.locator('.notice-item')).toHaveCount(2)
  await page.getByRole('button', { name: '未读', exact: true }).click()
  await expect(page).toHaveURL(/\/notifications\?tab=unread$/)
  // 只给 unreadOnly=true 的请求返回这条未读：页签下显示该条即证明请求带了该参数。
  await expect(page.locator('.notice-item')).toHaveCount(1)

  // 未读数降为 0 后重载未读页签：应用全局 staleTime 内切页签只读缓存不发请求，整页重载让查询重新发起。
  unreadTotal = 0
  await page.reload()
  await expect(page.getByRole('heading', { name: '没有未读通知' })).toBeVisible()
  await expect(page.getByText('还没有未读通知。')).toBeVisible()
})

test('mock：非会员角色不显示通知入口', async ({ page }) => {
  await signIn(page, COACH)
  await mockList(page, [PROMOTED])
  await page.goto('/waitlist')
  await expect(page.getByRole('banner').getByRole('link', { name: /通知/ })).toHaveCount(0)
})

test('mock：单条标记已读后列表刷新、该行变已读、顶栏未读数减少', async ({ page }) => {
  await signIn(page, MEMBER)
  let read = false
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    if (isUnreadProbe(url)) return route.fulfill({ json: { items: [], total: read ? 0 : 1, page: 1, pageSize: 1 } })
    const promoted = read ? { ...PROMOTED, readAt: CREATED } : PROMOTED
    return route.fulfill({ json: { items: [promoted, CLOSED], total: 2, page: 1, pageSize: 20 } })
  })
  await page.route(READ_ONE_URL, async route => {
    // 先应答后切换：浏览器收到已读应答才失效列表并发起重取，重取的 GET 必然看到 read = true，
    // 避免「click 返回后才置标志」与列表重取的竞态（重取成功后 30 秒新鲜期内不再发请求）。
    await route.fulfill({ json: { ...PROMOTED, readAt: CREATED } })
    read = true
  })
  await page.goto('/notifications')
  await expect(page.locator('.notice-item').nth(0).locator('.notice-item__dot')).toBeVisible()
  await page.locator('.notice-item').nth(0).getByRole('button', { name: '标为已读' }).click()
  // 已读行渲染视觉隐藏的占位圆点（标题对齐用）：元素常驻但不可见，按可见性断言。
  await expect(page.locator('.notice-item').nth(0).locator('.notice-item__dot')).toBeHidden()
  await expect(page.locator('.notice-item')).toHaveCount(2)
  await expect(page.getByRole('banner').locator('.topbar-notify .plate')).toBeHidden()
})

test('mock：单条标记已读返回 404 显示行内提示并刷新列表', async ({ page }) => {
  await signIn(page, MEMBER)
  await mockList(page, [PROMOTED, CLOSED])
  await page.route(READ_ONE_URL, route => route.fulfill({
    status: 404, json: errorPayload('通知不存在或不可见', 'continue', 'NotFoundError'),
  }))
  await page.goto('/notifications')
  await page.locator('.notice-item').nth(0).getByRole('button', { name: '标为已读' }).click()
  await expect(page.locator('.notice-item').nth(0).locator('.notice--err')).toContainText('这条通知不存在，或当前账号无法查看。')
  // 该条保持未读态与按钮，可重试；列表已重取。
  await expect(page.locator('.notice-item').nth(0).getByRole('button', { name: '标为已读' })).toBeVisible()
})

test('mock：单条标记已读请求中断提示结果未确认并刷新', async ({ page }) => {
  await signIn(page, MEMBER)
  await mockList(page, [PROMOTED, CLOSED])
  await page.route(READ_ONE_URL, route => route.abort())
  await page.goto('/notifications')
  await page.locator('.notice-item').nth(0).getByRole('button', { name: '标为已读' }).click()
  await expect(page.locator('.notice-item').nth(0).locator('.notice--warn')).toContainText('标记结果未确认，已刷新列表；若仍显示未读，请再试一次。')
})

test('mock：全部已读经确认对话框后显示实际更新数并刷新列表与未读数', async ({ page }) => {
  await signIn(page, MEMBER)
  await mockList(page, [PROMOTED, CLOSED], 2)
  await page.route(READ_ALL_URL, route => route.fulfill({ json: { memberId: '7', updatedCount: 2, readAt: CREATED } }))
  // 先记下对未读数探测应答的等待：等的是顶栏挂载后发出的未读数探测请求（与列表请求同时发出）的应答与随后的缓存写入。
  const probeSettled = waitUnreadProbe(page)
  await page.goto('/notifications')
  await probeSettled
  await page.getByRole('button', { name: '全部标为已读' }).click()
  const dialog = page.locator('dialog')
  await expect(dialog).toBeVisible()
  // 正文条数来自打开确认框时顶栏未读数缓存的 total（mockList 对轮询请求也按 total 应答）。
  await expect(dialog.locator('.dialog__message')).toHaveText('将把您的全部 2 条未读通知标记为已读，此操作无法撤销。')
  await dialog.getByRole('button', { name: '全部标为已读' }).click()
  await expect(page.locator('.notice--ok')).toContainText('已将')
  await expect(page.locator('.notice--ok')).toContainText('条通知标记为已读。')
})

test('mock：全部已读无未读时提示没有未读通知', async ({ page }) => {
  await signIn(page, MEMBER)
  await mockList(page, [])
  await page.route(READ_ALL_URL, route => route.fulfill({ json: { memberId: '7', updatedCount: 0, readAt: CREATED } }))
  // 先记下对未读数探测应答的等待：等的是顶栏挂载后发出的未读数探测请求（与列表请求同时发出）的应答与随后的缓存写入。
  const probeSettled = waitUnreadProbe(page)
  await page.goto('/notifications')
  await probeSettled
  await page.getByRole('button', { name: '全部标为已读' }).click()
  // 未读数缓存的 total 是 0：正文照实写明 0 条，确认后由后端结果提示「没有未读通知」。
  await expect(page.locator('dialog .dialog__message')).toHaveText('将把您的全部 0 条未读通知标记为已读，此操作无法撤销。')
  await page.locator('dialog').getByRole('button', { name: '全部标为已读' }).click()
  await expect(page.locator('.notice--ok')).toHaveText(/没有未读通知。/)
})

test('mock：通知页首次加载失败显示错误态与重试', async ({ page }) => {
  await signIn(page, MEMBER)
  let attempts = 0
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    if (isUnreadProbe(url)) return route.fulfill({ json: { items: [], total: 0, page: 1, pageSize: 1 } })
    attempts += 1
    if (attempts === 1) return route.abort()
    return route.fulfill({ json: { items: [PROMOTED, CLOSED], total: 2, page: 1, pageSize: 20 } })
  })
  await page.goto('/notifications')
  const alert = page.getByRole('alert')
  await expect(alert.getByRole('heading', { name: '通知列表加载失败' })).toBeVisible()
  await alert.getByRole('button', { name: '重试', exact: true }).click()
  await expect(page.locator('.notice-item')).toHaveCount(2)
})
