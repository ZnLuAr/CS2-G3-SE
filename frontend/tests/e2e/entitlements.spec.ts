import { expect, test } from '@playwright/test'
import { signIn } from './support'

// 会员视角查本人（账号关联会员 12）；员工视角在会员详情用例里单独构造。
const MEMBER = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const COACH = { accountId: '3', role: 'coach', memberId: null, coachId: '5' }
const RECEPTIONIST = { accountId: '1', role: 'receptionist', memberId: null, coachId: null }
const STAMP = '2026-10-19T02:00:00Z'

// 形状按合同 GymCardView（HTTP 层的 camelCase 别名）；期限卡购买、次卡购买与期限卡赠送三形各一。
// `as const` 保住判别键的字面量类型，模拟筛选时才能按 kind 收窄到期限卡形。
const DURATION_PURCHASE = {
  kind: 'duration', id: '31', memberId: '12', productId: '3', name: '季卡',
  validDays: 90, startPolicy: 'immediate', validFrom: '2026-11-01', validUntil: '2027-01-30', status: 'active',
  origin: { originKind: 'purchase', saleOrderId: '88', saleItemId: '101' }, createdAt: STAMP, updatedAt: STAMP,
} as const
const VISIT_PURCHASE = {
  kind: 'visit', id: '32', memberId: '12', productId: '4', name: '十次卡',
  totalEntries: 10, remainingEntries: 8, status: 'active',
  origin: { originKind: 'purchase', saleOrderId: '89', saleItemId: '102' }, createdAt: STAMP, updatedAt: STAMP,
} as const
const GIFTED = {
  kind: 'duration', id: '35', memberId: '12', productId: '5', name: '赠月卡',
  validDays: 30, startPolicy: 'append', validFrom: '2027-01-31', validUntil: '2027-03-02', status: 'active',
  origin: { originKind: 'gift', giftGrantId: '61', triggerSaleOrderId: '77', triggerSaleItemId: '78', giftRuleId: '9' },
  createdAt: STAMP, updatedAt: STAMP,
} as const
const CARDS: ReadonlyArray<typeof DURATION_PURCHASE | typeof VISIT_PURCHASE | typeof GIFTED> = [DURATION_PURCHASE, VISIT_PURCHASE, GIFTED]

const PACKAGE = {
  id: '41', memberId: '12', productId: '7', saleOrderId: '91', saleItemId: '104', name: '私教 10 节',
  totalLessons: 10, remainingLessons: 8, reservedLessons: 2, availableLessons: 6,
  validFrom: '2026-11-01', validUntil: null, status: 'active', createdAt: STAMP, updatedAt: STAMP,
}
const DETAIL_MEMBER = { id: '1043', name: '林晓棠', phone: '13800000000', status: 'active', archivedAt: null, createdAt: STAMP, updatedAt: STAMP }
const MEMBERSHIP = { memberId: '1043', businessDate: '2026-12-09', isMember: true, eligibleCardIds: ['31', '32'] }

// 列表、详情与作废各是独立的接口路径；`$` 锚定避免详情的正则匹配到作废路径。
const CARDS_LIST_URL = /\/api\/gym-cards(\?|$)/
const CARD_DETAIL_URL = /\/api\/gym-cards\/\d+$/
const CARD_VOID_URL = /\/api\/gym-cards\/\d+\/void$/
const PACKAGES_LIST_URL = /\/api\/lesson-packages(\?|$)/
const PACKAGE_DETAIL_URL = /\/api\/lesson-packages\/\d+$/
const PACKAGE_VOID_URL = /\/api\/lesson-packages\/\d+\/void$/
const MEMBER_DETAIL_URL = /\/api\/members\/\d+$/
const MEMBERSHIP_URL = /\/api\/members\/\d+\/gym-membership$/

function errorPayload(message: string, errorType: string) {
  return { message, action: 'continue', errorType, requestId: null, recordId: null }
}

test('mock：会员卡列表按种类与日期筛选，条件写入地址栏与接口请求', async ({ page }) => {
  await signIn(page, MEMBER)
  const searches: string[] = []
  await page.route(CARDS_LIST_URL, async route => {
    const url = new URL(route.request().url())
    searches.push(url.search)
    const kind = url.searchParams.get('kind')
    const validOn = url.searchParams.get('validOn')
    // 模拟服务端筛选：种类按判别键，生效日期落在期限卡的日历窗口内。
    const items = CARDS.filter(card => {
      if (kind && card.kind !== kind) return false
      if (validOn && card.kind === 'duration' && !(card.validFrom <= validOn && validOn <= card.validUntil)) return false
      return true
    })
    await route.fulfill({ json: { items, total: items.length, page: 1, pageSize: 20 } })
  })
  await page.goto('/entitlements/cards')
  await expect(page.getByRole('heading', { level: 1, name: '我的健身卡' })).toBeVisible()
  const rows = page.locator('tbody tr')
  await expect(rows).toHaveCount(3)
  // 默认条件：接口只带分页，地址栏不带默认值。
  expect(searches.at(-1)).toBe('?page=1&pageSize=20')
  await expect(page).toHaveURL(/\/entitlements\/cards$/)

  // 分段条件点击立即生效。
  await page.getByRole('group', { name: '卡种类' }).getByRole('button', { name: '期限卡', exact: true }).click()
  await expect(rows).toHaveCount(2)
  expect(searches.at(-1)).toBe('?page=1&pageSize=20&kind=duration')
  await expect(page).toHaveURL(/kind=duration/)

  // 日期条件在点「查询」提交时生效。
  await page.getByLabel('生效日期').fill('2026-11-15')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect(rows).toHaveCount(1)
  expect(searches.at(-1)).toBe('?page=1&pageSize=20&kind=duration&validOn=2026-11-15')
  await expect(page).toHaveURL(/validOn=2026-11-15/)
  // 表格内容与记分牌的筛选摘要。
  await expect(rows.first()).toContainText('季卡')
  await expect(rows.first()).toContainText('2026-11-01 ～ 2027-01-30')
  await expect(page.getByText('种类：期限卡')).toBeVisible()
  await expect(page.getByText('生效于 2026-11-15')).toBeVisible()
})

test('mock：次卡显示剩余次数，课包列表显示余额三分类与无截止日期', async ({ page }) => {
  await signIn(page, MEMBER)
  await page.route(CARDS_LIST_URL, route => route.fulfill({ json: { items: [VISIT_PURCHASE, GIFTED], total: 2, page: 1, pageSize: 20 } }))
  await page.goto('/entitlements/cards')
  const visitRow = page.locator('tbody tr', { hasText: '十次卡' })
  await expect(visitRow).toContainText('次卡')
  await expect(visitRow).toContainText('8/10 次')
  await expect(visitRow).toContainText('购买')
  await expect(page.locator('tbody tr', { hasText: '赠月卡' })).toContainText('赠送')

  await page.route(PACKAGES_LIST_URL, route => route.fulfill({ json: { items: [PACKAGE], total: 1, page: 1, pageSize: 20 } }))
  await page.goto('/entitlements/packages')
  await expect(page.getByRole('heading', { level: 1, name: '我的课包' })).toBeVisible()
  const row = page.locator('tbody tr').first()
  await expect(row).toContainText('私教 10 节')
  // 余额三分类：可用 6、占用 2、已消耗 2（总数 10 减剩余 8）。
  await expect(row).toContainText('6 可用')
  await expect(row).toContainText('2 占用')
  await expect(row).toContainText('2 已消耗')
  await expect(row).toContainText('2026-11-01 起，无截止日期')
  await expect(row.locator('.badge')).toHaveText('生效中')
  await expect(page.getByText('共 1 个课包')).toBeVisible()
})

test('mock：卡详情显示期限与来源明细，购买与赠送两形各一', async ({ page }) => {
  await signIn(page, MEMBER)
  await page.route(CARD_DETAIL_URL, async route => {
    const id = route.request().url().match(/\/gym-cards\/(\d+)$/)![1]
    await route.fulfill({ json: id === '35' ? GIFTED : DURATION_PURCHASE })
  })
  await page.goto('/entitlements/cards/31')
  await expect(page.getByRole('heading', { level: 1, name: '健身卡详情' })).toBeVisible()
  const kv = page.locator('dl.kv')
  await expect(kv).toContainText('期限卡')
  await expect(kv).toContainText('2026-11-01 ～ 2027-01-30')
  await expect(kv).toContainText('90 天')
  await expect(kv).toContainText('立即生效')
  await expect(kv).toContainText('购买')
  await expect(kv).toContainText('88（明细 101）')
  // 会员不作废：纸面里没有作废按钮。
  await expect(page.locator('.sheet .btn-danger')).toHaveCount(0)
  // 持卡会员链接到本人的资料页。
  await expect(kv.getByRole('link', { name: '会员 12' })).toHaveAttribute('href', '/profile')

  await page.goto('/entitlements/cards/35')
  const giftKv = page.locator('dl.kv')
  await expect(giftKv).toContainText('赠送')
  await expect(giftKv).toContainText('61')
  await expect(giftKv).toContainText('77（明细 78）')
  await expect(giftKv).toContainText('顺延生效')
})

test('mock：管理员经确认对话框作废健身卡，成功后显示已作废', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(CARD_DETAIL_URL, route => route.fulfill({ json: DURATION_PURCHASE }))
  // 员工视角的详情页按持卡人编号另查会员详情：作废正文因此带姓名。
  await page.route(MEMBER_DETAIL_URL, route => route.fulfill({ json: { ...DETAIL_MEMBER, id: '12' } }))
  const voidCalls: Array<{ url: string; method: string }> = []
  await page.route(CARD_VOID_URL, async route => {
    voidCalls.push({ url: route.request().url(), method: route.request().method() })
    await route.fulfill({ json: { ...DURATION_PURCHASE, status: 'void' } })
  })
  await page.goto('/entitlements/cards/31')
  // 作废走既有确认对话框：正文写明会员、卡与影响，不需要输入卡编号。
  await page.getByRole('button', { name: '作废这张卡' }).click()
  const dialog = page.locator('dialog')
  await expect(dialog).toBeVisible()
  await expect(dialog.locator('.dialog__title')).toHaveText('作废健身卡')
  await expect(dialog.locator('.dialog__message')).toContainText('林晓棠（编号 12）的「季卡」')
  await expect(dialog.locator('.dialog__message')).toContainText('编号 31')
  await expect(dialog.locator('.dialog__message')).toContainText('2026-11-01～2027-01-30')
  await expect(dialog.locator('.dialog__message')).toContainText('不能再作为入场来源')
  await dialog.getByRole('button', { name: '确认作废' }).click()
  await expect(page.locator('.notice--ok')).toHaveText('已作废。')
  await expect(page.locator('.sheet .badge')).toHaveText('已作废')
  await expect(page.getByRole('button', { name: '作废这张卡' })).toBeDisabled()
  await expect(page.getByText('这张卡已作废，不能再作废。')).toBeVisible()
  expect(voidCalls).toHaveLength(1)
  expect(voidCalls[0]!.method).toBe('POST')
  expect(voidCalls[0]!.url).toMatch(/\/api\/gym-cards\/31\/void$/)
})

test('mock：作废被预约占用的课包被拒（409），显示服务原句且状态不变', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(PACKAGE_DETAIL_URL, route => route.fulfill({ json: PACKAGE }))
  await page.route(PACKAGE_VOID_URL, route => route.fulfill({
    status: 409, json: errorPayload('课包尚有预约占用的课节，不能作废', 'InvalidState'),
  }))
  await page.goto('/entitlements/packages/41')
  await page.getByRole('button', { name: '作废这个课包' }).click()
  const dialog = page.locator('dialog')
  await expect(dialog).toBeVisible()
  await expect(dialog.locator('.dialog__title')).toHaveText('作废课包')
  await expect(dialog.locator('.dialog__message')).toContainText('剩余 6 节可用课节')
  await dialog.getByRole('button', { name: '确认作废' }).click()
  await expect(page.locator('.notice--err')).toContainText('作废没有完成：课包尚有预约占用的课节，不能作废')
  await expect(page.locator('.sheet .badge')).toHaveText('生效中')
})

test('mock：教练访问健身卡列表被路由门槛拦下，不发出权益请求', async ({ page }) => {
  await signIn(page, COACH)
  let entitlementRequests = 0
  await page.route(/\/api\/(gym-cards|lesson-packages)/, route => {
    entitlementRequests += 1
    return route.fulfill({ json: {} })
  })
  await page.goto('/entitlements/cards')
  await expect(page).toHaveURL(/\/forbidden$/)
  await expect(page.getByRole('heading', { level: 1, name: '无权访问' })).toBeVisible()
  await expect(page.getByText('当前账号无法进入此页面，请从菜单选择可用功能。')).toBeVisible()
  // 路由门槛在页面挂载前拦下，权益接口一次都不该被请求。
  expect(entitlementRequests).toBe(0)
})

test('mock：会员详情显示资格摘要与权益入口，进入后按会员定位', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  await page.route(MEMBER_DETAIL_URL, route => route.fulfill({ json: DETAIL_MEMBER }))
  await page.route(MEMBERSHIP_URL, route => route.fulfill({ json: MEMBERSHIP }))
  const searches: string[] = []
  await page.route(CARDS_LIST_URL, async route => {
    searches.push(new URL(route.request().url()).search)
    await route.fulfill({ json: { items: [DURATION_PURCHASE, VISIT_PURCHASE], total: 2, page: 1, pageSize: 20 } })
  })
  await page.goto('/front/members/1043')
  await expect(page.locator('.entitlement-summary')).toHaveText('健身资格：生效中（可用来源 2 张）')
  const relatedLinks = page.locator('.related').getByRole('link', { name: '查看' })
  await expect(relatedLinks).toHaveCount(2)
  await expect(relatedLinks.first()).toHaveAttribute('href', '/entitlements/cards?memberId=1043')
  await expect(relatedLinks.nth(1)).toHaveAttribute('href', '/entitlements/packages?memberId=1043')

  await relatedLinks.first().click()
  await expect(page).toHaveURL(/\/entitlements\/cards\?memberId=1043$/)
  // 员工视角的顶栏标题取路由声明的员工词，不带「我的」（exact 排除「我的健身卡」误匹配）。
  await expect(page.getByRole('heading', { level: 1, name: '健身卡', exact: true })).toBeVisible()
  // 员工视角的上下文条写明定位的会员；接口请求带 memberId。
  await expect(page.locator('.entitlements-context')).toContainText('林晓棠（编号 1043）')
  expect(searches.at(-1)).toBe('?page=1&pageSize=20&memberId=1043')
  await expect(page.locator('tbody tr')).toHaveCount(2)
})

test('mock：员工视角的课包标题不带「我的」，卡详情返回仍定位同一会员', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  // 卡与课包的 mock 数据都挂在会员 12 名下：员工按同一会员定位，返回链接取详情数据里的会员编号。
  await page.route(MEMBER_DETAIL_URL, route => route.fulfill({ json: { ...DETAIL_MEMBER, id: '12' } }))
  await page.route(CARDS_LIST_URL, route => route.fulfill({ json: { items: [DURATION_PURCHASE], total: 1, page: 1, pageSize: 20 } }))
  await page.route(CARD_DETAIL_URL, route => route.fulfill({ json: DURATION_PURCHASE }))
  await page.route(PACKAGES_LIST_URL, route => route.fulfill({ json: { items: [PACKAGE], total: 1, page: 1, pageSize: 20 } }))

  await page.goto('/entitlements/packages?memberId=12')
  await expect(page.getByRole('heading', { level: 1, name: '课包', exact: true })).toBeVisible()

  // 从列表进详情，返回入口带定位的会员编号回同一会员的列表，不用重新选人。
  await page.goto('/entitlements/cards?memberId=12')
  await page.locator('tbody .name').click()
  await expect(page).toHaveURL(/\/entitlements\/cards\/31$/)
  // 详情页的持卡人一栏同样另查会员详情：文字带姓名，链接仍指向同一会员的详情页。
  await expect(page.locator('dl.kv').getByRole('link', { name: '林晓棠（编号 12）' })).toHaveAttribute('href', '/front/members/12')
  await page.getByRole('link', { name: '返回健身卡' }).click()
  await expect(page).toHaveURL(/\/entitlements\/cards\?memberId=12$/)
})
