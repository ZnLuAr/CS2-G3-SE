import { expect, test } from '@playwright/test'
import { signIn } from './support'

// 员工视角办理入场：账号是前台；会员 12 有期限卡与次卡各一张，次卡剩余 27 次。
const RECEPTIONIST = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const STAMP = '2026-12-10T01:30:00Z'
const MEMBER = { id: '12', name: '顾清言', phone: '13800000001', status: 'active', archivedAt: null, createdAt: STAMP, updatedAt: STAMP }
const MEMBERSHIP = { memberId: '12', businessDate: '2026-12-10', isMember: true, eligibleCardIds: ['31', '32'] }
const NO_MEMBERSHIP = { memberId: '12', businessDate: '2026-12-10', isMember: false, eligibleCardIds: [] }
const DURATION_CARD = {
  kind: 'duration', id: '31', memberId: '12', productId: '5', name: '标准年卡',
  validDays: 365, startPolicy: 'immediate', validFrom: '2026-11-01', validUntil: '2027-10-31', status: 'active',
  origin: { originKind: 'purchase', saleOrderId: '88', saleItemId: '101' }, createdAt: STAMP, updatedAt: STAMP,
}
const VISIT_CARD = {
  kind: 'visit', id: '32', memberId: '12', productId: '6', name: '30 次卡',
  totalEntries: 30, remainingEntries: 27, status: 'active',
  origin: { originKind: 'purchase', saleOrderId: '89', saleItemId: '102' }, createdAt: STAMP, updatedAt: STAMP,
}
const CARDS = { items: [DURATION_CARD, VISIT_CARD], total: 2, page: 1, pageSize: 100 }

// 形状按合同 EntryView：次卡来源，扣减 1 次后剩余 26。
const VISIT_ENTRY = {
  id: '61', memberId: '12', businessDate: '2026-12-10', enteredAt: STAMP, operatorId: '3',
  authorization: {
    kind: 'visit_gym_card', entryId: '61', memberId: '12',
    businessDate: '2026-12-10', gymCardId: '32', remainingEntries: 26, authorizedAt: STAMP,
  },
}

const MEMBER_DETAIL_URL = /\/api\/members\/\d+$/
const MEMBERSHIP_URL = /\/api\/members\/\d+\/gym-membership$/
const CARDS_URL = /\/api\/gym-cards(\?|$)/
const ENTRY_POST_URL = /\/api\/entries$/
const TODAY_URL = /\/api\/entries\/today/
const BY_REQUEST_URL = /\/api\/entries\/by-request\//
const REQUEST_ID = '550e8400-e29b-41d4-a716-446655440000'

function errorPayload(message: string, action: 'continue' | 'verify' = 'continue', errorType = 'HttpError') {
  return { message, action, errorType, requestId: REQUEST_ID, recordId: null }
}

/** 拦下入场页初始加载需要的四个接口；POST 与核实由各用例自己覆盖。 */
async function mockEntryPage(page: import('@playwright/test').Page, options: { membership?: object; todayStatus?: number } = {}) {
  await page.route(MEMBER_DETAIL_URL, route => route.fulfill({ json: MEMBER }))
  await page.route(MEMBERSHIP_URL, route => route.fulfill({ json: options.membership ?? MEMBERSHIP }))
  await page.route(CARDS_URL, route => route.fulfill({ json: CARDS }))
  await page.route(TODAY_URL, route => route.fulfill(
    options.todayStatus === 404
      ? { status: 404, json: errorPayload('该会员今日尚无入场记录') }
      : { json: VISIT_ENTRY },
  ))
}

test('mock：入场登记选择次卡并显示扣减后余额', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  await mockEntryPage(page, { todayStatus: 404 })
  const registered: string[] = []
  await page.route(ENTRY_POST_URL, async route => {
    registered.push(route.request().method())
    await route.fulfill({ json: VISIT_ENTRY })
  })
  await page.goto('/front/entries?memberId=12')
  await expect(page.getByRole('heading', { level: 1, name: '入场登记' })).toBeVisible()
  await expect(page.getByText('顾清言（编号 12）')).toBeVisible()
  await expect(page.getByText('健身资格：生效中（可用来源 2 张）')).toBeVisible()
  // 选好来源前「登记入场」保持禁用。
  const submit = page.getByRole('button', { name: '登记入场' })
  await expect(submit).toBeDisabled()
  await page.getByLabel('30 次卡').check()
  await expect(page.getByText('入场将扣减 1 次')).toBeVisible()
  await expect(submit).toBeEnabled()
  await submit.click()
  await expect(page.locator('.entry-outcome__title')).toHaveText('登记成功')
  await expect(page.locator('.kv')).toContainText('次卡 30 次卡（编号 32）')
  await expect(page.locator('.kv')).toContainText('26 次')
  expect(registered).toEqual(['POST'])
})

test('mock：同日重复入场展示首次记录', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  await mockEntryPage(page)
  const posts: string[] = []
  await page.route(ENTRY_POST_URL, async route => {
    posts.push(route.request().method())
    await route.fulfill({ json: VISIT_ENTRY })
  })
  await page.goto('/front/entries?memberId=12')
  await expect(page.locator('.entry-outcome__title')).toHaveText('今日已入场')
  await expect(page.locator('.kv')).toContainText('26 次')
  await expect(page.locator('input[name="entry-source"]')).toHaveCount(0)
  await expect(page.getByRole('button', { name: '登记入场' })).toHaveCount(0)
  expect(posts).toEqual([])
})

test('mock：入场结果未知按请求编号核实找到记录', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  await mockEntryPage(page, { todayStatus: 404 })
  await page.route(ENTRY_POST_URL, route => route.fulfill({
    status: 503,
    json: { message: '登记结果未知，请按请求编号核实。', action: 'verify', errorType: 'ServiceUnavailable', requestId: REQUEST_ID, recordId: '61' },
  }))
  const verified: string[] = []
  await page.route(BY_REQUEST_URL, async route => {
    verified.push(new URL(route.request().url()).pathname)
    await route.fulfill({ json: VISIT_ENTRY })
  })
  await page.goto('/front/entries?memberId=12')
  await page.getByLabel('30 次卡').check()
  await page.getByRole('button', { name: '登记入场' }).click()
  // 结果未知后自动按请求编号核实一次，查到记录显示「找到入场记录」；编号是页面新生成的标准 UUID。
  await expect(page.locator('.entry-outcome__title')).toHaveText('找到入场记录')
  await expect(page.locator('.entry-outcome__hint')).toContainText('核实结果')
  expect(verified).toHaveLength(1)
  expect(verified[0]).toMatch(/^\/api\/entries\/by-request\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/)
})

test('mock：入场核实未建立后允许重新登记', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  await mockEntryPage(page, { todayStatus: 404 })
  let postCount = 0
  await page.route(ENTRY_POST_URL, async route => {
    postCount += 1
    if (postCount === 1) {
      await route.fulfill({
        status: 503,
        json: { message: '登记结果未知，请按请求编号核实。', action: 'verify', errorType: 'ServiceUnavailable', requestId: REQUEST_ID, recordId: null },
      })
    } else {
      await route.fulfill({ json: VISIT_ENTRY })
    }
  })
  await page.route(BY_REQUEST_URL, route => route.fulfill({ status: 404, json: errorPayload('该请求编号没有对应的入场结果') }))
  await page.goto('/front/entries?memberId=12')
  await page.getByLabel('30 次卡').check()
  await page.getByRole('button', { name: '登记入场' }).click()
  // 核实 404：本次登记未建立，回到表单重新选择来源，再次登记成功。
  await expect(page.locator('.notice--err')).toContainText('本次登记未建立')
  await expect(page.locator('input[name="entry-source"]')).toHaveCount(2)
  await page.getByLabel('标准年卡').check()
  await page.getByRole('button', { name: '登记入场' }).click()
  await expect(page.locator('.entry-outcome__title')).toHaveText('登记成功')
  expect(postCount).toBe(2)
})

test('mock：无可用来源时显示空态', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  await mockEntryPage(page, { membership: NO_MEMBERSHIP, todayStatus: 404 })
  await page.goto('/front/entries?memberId=12')
  await expect(page.getByText('健身资格：无（没有可作为入场来源的健身卡）')).toBeVisible()
  await expect(page.getByText('今天没有可用的入场来源')).toBeVisible()
  await expect(page.getByText('当日预约来源需要预约查询接口（相关功能未实现），暂不能选择。')).toBeVisible()
  await expect(page.locator('input[name="entry-source"]')).toHaveCount(0)
})

test('mock：横幅在其他页面提示待核实，跳转处理页后对准记录里的会员并显示核实结果', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  // 刷新场景：进入前就有一条本账号的待核实记录（提交后结果未知时离开页面）。
  const record = {
    requestId: REQUEST_ID, operation: 'register_entry',
    input: { memberId: '12', source: { kind: 'visit_gym_card', gymCardId: '32' } },
    savedAt: '2026-12-10T01:20:00.000Z',
  }
  await page.addInitScript(value => {
    sessionStorage.setItem(`gym.pending.3.register_entry.${value.requestId}`, JSON.stringify(value))
  }, record)
  await page.route(/\/api\/members(\?|$)/, route => route.fulfill({ json: { items: [], total: 0, page: 1, pageSize: 20 } }))
  // 处理页对准记录里的会员后要加载该会员的初始数据；核实成功走 by-request。
  await mockEntryPage(page, { todayStatus: 404 })
  const verified: string[] = []
  await page.route(BY_REQUEST_URL, async route => {
    verified.push(route.request().method())
    await route.fulfill({ json: VISIT_ENTRY })
  })
  await page.goto('/front/members')
  const banner = page.locator('.notice--warn')
  await expect(banner).toContainText('入场登记结果待核实：会员 12')
  await banner.getByRole('link', { name: '去处理' }).click()
  // 进入处理页：地址栏带上记录里的会员编号，自动核实一次并查到记录，横幅随之消失。
  await expect(page).toHaveURL(/\/front\/entries\?memberId=12$/)
  await expect(verified).toEqual(['GET'])
  await expect(page.locator('.entry-outcome__title')).toHaveText('找到入场记录')
  await expect(page.getByText('顾清言（编号 12）')).toBeVisible()
  await expect(banner).toHaveCount(0)
})
