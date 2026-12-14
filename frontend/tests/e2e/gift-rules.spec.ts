import { expect, test, type Page } from '@playwright/test'
import { signIn } from './support'

// 赠卡规则页 /admin/gift-rules 族：用 page.route() 拦截 /api/gift-rules 与两类产品列表接口，
// 按合同形状返回数据（GiftRuleView / GymCardProductView / LessonPackageProductView）。
// 产品列表接口同时服务名称聚合（列表与详情页）与候选选择（新建与替换页）。
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const MEMBER = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const STAMP = '2026-12-01T02:00:00Z'

// 期限卡：在售可赠、在售停赠各一张，加一张次卡（次卡不出现在奖励候选里）。
const DURATION = {
  kind: 'duration', id: '12', name: '30 天期限卡', price: '399.00', validDays: 30,
  startPolicy: 'immediate', isSaleEnabled: true, isGiftEnabled: true, createdAt: STAMP, updatedAt: STAMP,
}
const REWARD_CARD = {
  kind: 'duration', id: '13', name: '90 天期限卡', price: '899.00', validDays: 90,
  startPolicy: 'append', isSaleEnabled: true, isGiftEnabled: true, createdAt: STAMP, updatedAt: STAMP,
}
const GIFT_OFF = { ...DURATION, id: '14', name: '季卡体验装', isGiftEnabled: false }
const VISIT = {
  kind: 'visit', id: '15', name: '30 次入场卡', price: '599.00', totalEntries: 30,
  isSaleEnabled: true, createdAt: STAMP, updatedAt: STAMP,
}
// 课包：在售与停售各一个（停售课包在触发候选里禁选）。
const PACKAGE = {
  id: '21', name: '10 节私教课包', price: '2999.00', lessonCredits: 10, validDays: null,
  isSaleEnabled: true, createdAt: STAMP, updatedAt: STAMP,
}
const PACKAGE_STOPPED = { ...PACKAGE, id: '22', name: '20 节私教课包', price: '4999.00', lessonCredits: 20, isSaleEnabled: false }

const RULE = {
  id: '31', triggerProductId: '21', rewardGymCardProductId: '12',
  rewardQuantity: 1, activationPolicy: 'immediate', version: 2, isActive: true,
  createdAt: STAMP, updatedAt: STAMP,
}
const RULE_V1 = {
  ...RULE, id: '30', rewardQuantity: 2, activationPolicy: 'append', version: 1, isActive: false,
}
const CREATED = {
  ...RULE, id: '40', version: 1,
}
const NEW_VERSION = {
  ...RULE, id: '33', rewardGymCardProductId: '13', rewardQuantity: 3,
  activationPolicy: 'append', version: 3,
}

const RULES_LIST_URL = /\/api\/gift-rules(\?|$)/
// 详情、替换与启停在编号路径下的不同子路径；列表不带编号，互不匹配。
const RULE_DETAIL_URL = /\/api\/gift-rules\/\d+$/
const RULE_REPLACE_URL = /\/api\/gift-rules\/\d+\/replace$/
const RULE_ACTIVE_URL = /\/api\/gift-rules\/\d+\/active$/
const GYM_LIST_URL = /\/api\/gym-card-products(\?|$)/
const PACKAGE_LIST_URL = /\/api\/lesson-package-products(\?|$)/

function rulePage(items: unknown[], total = items.length) {
  return { items, total, page: 1, pageSize: 20 }
}

function errorPayload(message: string, action: string, errorType: string, recordId: string | null = null) {
  return { message, action, errorType, requestId: null, recordId }
}

/** 拦截两类产品列表：翻页读目录的查询用 pageSize=100，一页内 total 即全部。 */
async function routeDirectory(page: Page, cards: unknown[] = [DURATION, REWARD_CARD, GIFT_OFF, VISIT], packages: unknown[] = [PACKAGE, PACKAGE_STOPPED]) {
  await page.route(GYM_LIST_URL, route => route.fulfill({ json: { items: cards, total: cards.length, page: 1, pageSize: 100 } }))
  await page.route(PACKAGE_LIST_URL, route => route.fulfill({ json: { items: packages, total: packages.length, page: 1, pageSize: 100 } }))
}

/** 打开规则列表并拦截列表接口，返回收到的查询参数序列。 */
async function openRulesList(page: Page, items: unknown[] = [RULE, RULE_V1]) {
  const queries: URLSearchParams[] = []
  await signIn(page, ADMIN)
  await page.route(RULES_LIST_URL, route => {
    queries.push(new URL(route.request().url()).searchParams)
    route.fulfill({ json: rulePage(items) })
  })
  await routeDirectory(page)
  await page.goto('/admin/gift-rules')
  await expect(page.getByRole('heading', { level: 1, name: '赠卡规则' })).toBeVisible()
  await expect(page.locator('tbody tr')).toHaveCount(items.length)
  return queries
}

test('mock：管理员查看规则列表，各版本一行，名称从产品目录聚合，筛选写进地址栏并作为请求参数', async ({ page }) => {
  const queries = await openRulesList(page)
  expect(queries[0]!.get('page')).toBe('1')
  expect(queries[0]!.get('pageSize')).toBe('20')
  expect(queries[0]!.has('triggerProductId')).toBe(false)
  expect(queries[0]!.has('isActive')).toBe(false)

  const rows = page.locator('tbody tr')
  await expect(rows.nth(0)).toContainText('10 节私教课包')
  await expect(rows.nth(0)).toContainText('30 天期限卡')
  await expect(rows.nth(0)).toContainText('1 张 · 立即生效')
  await expect(rows.nth(0).locator('.badge-ok')).toHaveText('启用中')
  await expect(rows.nth(1)).toContainText('2 张 · 顺序接续')
  await expect(rows.nth(1).locator('.badge-off')).toHaveText('已停用')
  // 产品名称链接到对应产品详情。
  await expect(rows.nth(0).locator('a.name').first()).toHaveAttribute('href', '/admin/products/lesson-package/21')
  await expect(rows.nth(0).locator('a.name').nth(1)).toHaveAttribute('href', '/admin/products/gym-card/12')

  // 编号筛选是草稿：回车才生效并写进地址栏；启用状态下拉立即生效。
  await page.getByLabel('触发产品编号').fill('21')
  await page.getByLabel('触发产品编号').press('Enter')
  await expect(page).toHaveURL(/\/admin\/gift-rules\?triggerProductId=21$/)
  await expect(queries.at(-1)!.get('triggerProductId')).toBe('21')
  expect(queries.at(-1)!.get('page')).toBe('1')
  await page.getByLabel('启用状态').selectOption('false')
  await expect(page).toHaveURL(/triggerProductId=21&isActive=false$/)
  await expect(queries.at(-1)!.get('isActive')).toBe('false')
  // 记分牌复述地址栏条件。
  await expect(page.locator('.board')).toContainText('触发产品 21')
  await expect(page.locator('.board')).toContainText('已停用')

  // 点「详情」进入规则详情。
  await page.locator('tbody tr').first().getByRole('link', { name: '详情' }).click()
  await expect(page).toHaveURL(/\/admin\/gift-rules\/31$/)
  await expect(page.getByRole('heading', { level: 1, name: '赠卡规则详情' })).toBeVisible()
})

test('mock：空库提示还没有规则并提供「新建规则」入口', async ({ page }) => {
  await openRulesList(page, [])
  await expect(page.getByText('还没有赠卡规则')).toBeVisible()
  await expect(page.locator('.btn-primary')).toHaveText('新建规则')
})

test('mock：新建规则，候选只列课包与可赠期限卡（停售、停赠禁选），提交成功进版本 1 详情', async ({ page }) => {
  await signIn(page, ADMIN)
  const bodies: Record<string, unknown>[] = []
  await page.route(RULES_LIST_URL, async route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: rulePage([CREATED]) })
    bodies.push(route.request().postDataJSON() as Record<string, unknown>)
    await route.fulfill({ json: CREATED })
  })
  await page.route(RULE_DETAIL_URL, route => route.fulfill({ json: CREATED }))
  await routeDirectory(page)
  await page.goto('/admin/gift-rules/new')
  await expect(page.getByRole('heading', { level: 1, name: '新建赠卡规则' })).toBeVisible()

  // 触发候选只列课包：停售的 20 节课包禁选并标注；健身卡不出现在触发候选里。
  const triggerRows = page.locator('.gift-terms > .field').nth(0).locator('.gift-picker__row')
  await expect(triggerRows).toHaveCount(2)
  await expect(triggerRows.nth(1).locator('input')).toBeDisabled()
  await expect(triggerRows.nth(1)).toContainText('已停售')
  // 关键字在候选列表上即时过滤。
  await page.locator('#gift-trigger-keyword').fill('10 节')
  await expect(triggerRows).toHaveCount(1)
  await page.locator('#gift-trigger-keyword').fill('')

  // 奖励候选只列期限卡：停赠的禁选并标注；次卡不出现。
  const rewardRows = page.locator('.gift-terms > .field').nth(1).locator('.gift-picker__row')
  await expect(rewardRows).toHaveCount(3)
  await expect(rewardRows.filter({ hasText: '30 次入场卡' })).toHaveCount(0)
  const giftOffRow = rewardRows.filter({ hasText: '季卡体验装' })
  await expect(giftOffRow.locator('input')).toBeDisabled()
  await expect(giftOffRow).toContainText('已停赠')

  await triggerRows.filter({ hasText: '10 节私教课包' }).locator('input').check()
  await rewardRows.filter({ hasText: '30 天期限卡' }).locator('input').check()
  // 立即生效策略下数量固定为 1（输入框禁用），提交体也带 1。
  await expect(page.locator('#gift-quantity')).toBeDisabled()
  await page.getByRole('button', { name: '创建规则' }).click()

  await expect(page).toHaveURL(/\/admin\/gift-rules\/40$/)
  await expect(page.getByRole('heading', { level: 1, name: '赠卡规则详情' })).toBeVisible()
  await expect(page.locator('.product-identity__id')).toContainText('编号 40')
  await expect(page.locator('.product-identity__id')).toContainText('版本 1')
  await expect(page.locator('.product-identity__meta .badge-ok')).toHaveText('启用中')
  expect(bodies).toEqual([{ triggerProductId: '21', rewardGymCardProductId: '12', rewardQuantity: 1, activationPolicy: 'immediate' }])
})

test('mock：新建遇「已存在版本」409，表单保留已选内容并显示后端原句', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(RULES_LIST_URL, route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: rulePage([RULE]) })
    return route.fulfill({ status: 409, json: errorPayload('该课包产品已有启用的赠卡规则版本', 'continue', 'InvalidState') })
  })
  await routeDirectory(page)
  await page.goto('/admin/gift-rules/new')

  await page.locator('.gift-picker__row', { hasText: '10 节私教课包' }).locator('input').check()
  await page.locator('.gift-picker__row', { hasText: '30 天期限卡' }).locator('input').check()
  await page.getByRole('button', { name: '创建规则' }).click()

  await expect(page.locator('.notice--err')).toContainText('该课包产品已有启用的赠卡规则版本')
  // 表单恢复可编辑，已选内容保留。
  await expect(page.getByRole('button', { name: '创建规则' })).toBeVisible()
  await expect(page.locator('[data-testid="gift-picker-selected"]')).toHaveCount(2)
  await expect(page.locator('[data-testid="gift-picker-selected"]').first()).toContainText('10 节私教课包')
})

test('mock：创建结果未知（503 无编号）停在待核对面板，「返回修改」后再次提交收到明确 409，全程只有两次用户提交', async ({ page }) => {
  await signIn(page, ADMIN)
  const posts: Record<string, unknown>[] = []
  await page.route(RULES_LIST_URL, async route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: rulePage([]) })
    posts.push(route.request().postDataJSON() as Record<string, unknown>)
    return posts.length === 1
      ? route.fulfill({ status: 503, json: errorPayload('请求结果尚未确认，请查询原请求', 'verify', 'OutcomeUnknownError') })
      : route.fulfill({ status: 409, json: errorPayload('该课包产品已有启用的赠卡规则版本', 'continue', 'InvalidState') })
  })
  await routeDirectory(page)
  await page.goto('/admin/gift-rules/new')

  await page.locator('.gift-picker__row', { hasText: '10 节私教课包' }).locator('input').check()
  await page.locator('.gift-picker__row', { hasText: '30 天期限卡' }).locator('input').check()
  await page.getByRole('button', { name: '创建规则' }).click()

  // 没有服务端回填编号：停在待核对面板，说明核对不会重复提交。
  await expect(page.locator('.notice--warn')).toContainText('创建结果待核实')
  await expect(page.locator('.notice--warn')).toContainText('不会重复提交')
  expect(posts).toHaveLength(1)

  // 「返回修改」退出面板，表单恢复可编辑；再次点击「创建规则」是用户显式的新提交，收到明确 409。
  await page.getByRole('button', { name: '返回修改' }).click()
  await expect(page.locator('.notice--warn')).toHaveCount(0)
  await page.getByRole('button', { name: '创建规则' }).click()
  await expect(page.locator('.notice--err')).toContainText('该课包产品已有启用的赠卡规则版本')
  expect(posts).toHaveLength(2)
})

test('mock：打开规则详情，条款与产品链接齐全，历史版本倒序且当前行标注「本版本」', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(RULE_DETAIL_URL, route => route.fulfill({ json: RULE }))
  await page.route(RULES_LIST_URL, route => route.fulfill({ json: rulePage([RULE, RULE_V1]) }))
  await routeDirectory(page)
  await page.goto('/admin/gift-rules/31')
  await expect(page.getByRole('heading', { level: 1, name: '赠卡规则详情' })).toBeVisible()

  const kv = page.locator('dl.kv')
  await expect(kv).toContainText('10 节私教课包')
  await expect(kv).toContainText('30 天期限卡')
  await expect(kv).toContainText('购买触发课包时附赠 1 张 · 立即生效')
  await expect(kv.getByRole('link', { name: '10 节私教课包' })).toHaveAttribute('href', '/admin/products/lesson-package/21')
  await expect(kv.getByRole('link', { name: '30 天期限卡' })).toHaveAttribute('href', '/admin/products/gym-card/12')
  await expect(page.getByText('激活策略：赠卡从购买当天起算有效期。')).toBeVisible()

  // 历史版本：版本倒序，当前行标注，其他行可进对应详情。
  const historyRows = page.locator('.gift-history-table tbody tr')
  await expect(historyRows).toHaveCount(2)
  await expect(historyRows.nth(0)).toContainText('本版本')
  await expect(historyRows.nth(1).locator('.badge-off')).toHaveText('已停用')
  await expect(historyRows.nth(1).getByRole('link', { name: '详情' })).toHaveAttribute('href', '/admin/gift-rules/30')

  // 正常态「替换出新版本」是本页唯一的主按钮。
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await expect(page.locator('.btn-primary:visible')).toHaveText('替换出新版本')
})

test('mock：替换规则，触发课包只读回填，提交体不带触发产品，成功进新版本详情且原版本停用', async ({ page }) => {
  await signIn(page, ADMIN)
  const bodies: Record<string, unknown>[] = []
  // 详情按编号区分：/31 是替换前的当前版本，/33 是替换建立的新版本。
  await page.route(RULE_DETAIL_URL, route => {
    const id = new URL(route.request().url()).pathname.split('/').pop()
    route.fulfill({ json: id === '33' ? NEW_VERSION : RULE })
  })
  await page.route(RULE_REPLACE_URL, async route => {
    bodies.push(route.request().postDataJSON() as Record<string, unknown>)
    await route.fulfill({ json: NEW_VERSION })
  })
  await page.route(RULES_LIST_URL, route => route.fulfill({ json: rulePage([{ ...RULE, isActive: false }, NEW_VERSION]) }))
  await routeDirectory(page)
  await page.goto('/admin/gift-rules/31/replace')
  await expect(page.getByRole('heading', { level: 1, name: '替换赠卡规则' })).toBeVisible()

  // 回填：触发课包只读展示，不能改选；奖励字段按当前版本。
  await expect(page.getByText('10 节私教课包（编号 21）')).toBeVisible()
  await expect(page.getByText('替换沿原规则的触发课包产品，不能改选。')).toBeVisible()
  await expect(page.locator('input[name="gift-trigger-options"]')).toHaveCount(0)
  await expect(page.locator('#gift-quantity')).toBeDisabled()

  // 改奖励为 90 天期限卡、顺序接续、3 张后提交。
  await page.locator('.gift-picker__row', { hasText: '90 天期限卡' }).locator('input').check()
  await page.locator('input[name="gift-policy"][value="append"]').check()
  await expect(page.locator('#gift-quantity')).toBeEnabled()
  await page.locator('#gift-quantity').fill('3')
  await page.getByRole('button', { name: '替换出新版本' }).click()

  await expect(page).toHaveURL(/\/admin\/gift-rules\/33$/)
  await expect(page.locator('.product-identity__id')).toContainText('版本 3')
  await expect(page.locator('.product-identity__meta .badge-ok')).toHaveText('启用中')
  expect(bodies).toEqual([{ rewardGymCardProductId: '13', rewardQuantity: 3, activationPolicy: 'append' }])
  // 新版本的详情页里，历史版本表倒序：第一行是新版本（本版本），第二行原版本是停用状态。
  await expect(page.locator('.gift-history-table tbody tr').nth(0)).toContainText('本版本')
  await expect(page.locator('.gift-history-table tbody tr').nth(1).locator('.badge-off')).toHaveText('已停用')
})

test('mock：替换结果未知（503 带新版本编号）自动按编号核对，条款一致进「新版本已建立」面板，全程一次提交', async ({ page }) => {
  await signIn(page, ADMIN)
  const posts: unknown[] = []
  const detailPaths: string[] = []
  await page.route(RULE_REPLACE_URL, async route => {
    posts.push(route.request().postDataJSON())
    await route.fulfill({ status: 503, json: errorPayload('请求结果尚未确认，请查询原请求', 'verify', 'OutcomeUnknownError', '33') })
  })
  await page.route(RULE_DETAIL_URL, route => {
    const path = new URL(route.request().url()).pathname
    detailPaths.push(path)
    // /31 是替换前的当前版本，/33 是服务端回填的新版本编号。
    route.fulfill({ json: path.endsWith('/33') ? NEW_VERSION : RULE })
  })
  await routeDirectory(page)
  await page.goto('/admin/gift-rules/31/replace')

  await page.locator('.gift-picker__row', { hasText: '90 天期限卡' }).locator('input').check()
  await page.locator('input[name="gift-policy"][value="append"]').check()
  await page.locator('#gift-quantity').fill('3')
  await page.getByRole('button', { name: '替换出新版本' }).click()

  // 服务端回填了新版本编号：自动按编号重读详情核对，条款一致确认新版本已建立。
  await expect(page.locator('.notice--ok')).toContainText('新版本已建立')
  await expect(page.locator('.notice--ok')).toContainText('33')
  expect(detailPaths.some(path => path.endsWith('/33'))).toBe(true)
  expect(posts).toHaveLength(1)

  await page.getByRole('button', { name: '查看该版本' }).click()
  await expect(page).toHaveURL(/\/admin\/gift-rules\/33$/)
  expect(posts).toHaveLength(1)
})

test('mock：启用停用版本撞并存（409），保留原状态并显示后端原句', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(RULE_DETAIL_URL, route => route.fulfill({ json: RULE_V1 }))
  await page.route(RULES_LIST_URL, route => route.fulfill({ json: rulePage([RULE, RULE_V1]) }))
  await page.route(RULE_ACTIVE_URL, route => route.fulfill({ status: 409, json: errorPayload('该课包产品已有启用的赠卡规则版本', 'continue', 'InvalidState') }))
  await routeDirectory(page)
  await page.goto('/admin/gift-rules/30')
  await expect(page.locator('.product-identity__meta .badge-off')).toHaveText('已停用')

  // 启用的确认正文写明同一课包同时只有一个启用的版本。
  await page.locator('.gift-actions button', { hasText: '启用' }).click()
  const dialog = page.locator('dialog')
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('同一课包同时只有一个启用的版本')
  await dialog.getByRole('button', { name: '启用' }).click()

  await expect(page.locator('.notice--err')).toContainText('变更被拒绝')
  await expect(page.locator('.notice--err')).toContainText('该课包产品已有启用的赠卡规则版本')
  await expect(page.locator('.product-identity__meta .badge-off')).toHaveText('已停用')
})

test('mock：停用规则先弹确认对话框写明后果，确认后显示成功提示并更新状态徽标，只有一次请求', async ({ page }) => {
  await signIn(page, ADMIN)
  const calls: unknown[] = []
  // 停用成功后页面会失效并重新拉取详情，GET 的应答跟随停用状态。
  let stopped = false
  await page.route(RULE_DETAIL_URL, route => route.fulfill({ json: stopped ? { ...RULE, isActive: false } : RULE }))
  await page.route(RULE_ACTIVE_URL, async route => {
    calls.push(route.request().postDataJSON())
    stopped = true
    await route.fulfill({ json: { ...RULE, isActive: false } })
  })
  await page.route(RULES_LIST_URL, route => route.fulfill({ json: rulePage([{ ...RULE, isActive: false }]) }))
  await routeDirectory(page)
  await page.goto('/admin/gift-rules/31')
  await expect(page.locator('.product-identity__meta .badge-ok')).toHaveText('启用中')

  await page.locator('.gift-actions button', { hasText: '停用' }).click()
  const dialog = page.locator('dialog')
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('已发放的赠卡不受影响')
  await dialog.getByRole('button', { name: '停用' }).click()

  await expect(page.locator('.notice--ok')).toContainText('这条规则已停用')
  await expect(page.locator('.product-identity__meta .badge-off')).toHaveText('已停用')
  expect(calls).toEqual([{ active: false }])
})

test('mock：停用结果未知（503 verify）自动按编号核对，读数一致按成功处理，全程一次请求', async ({ page }) => {
  await signIn(page, ADMIN)
  const calls: unknown[] = []
  let gets = 0
  await page.route(RULE_ACTIVE_URL, async route => {
    calls.push(route.request().postDataJSON())
    await route.fulfill({ status: 503, json: errorPayload('请求结果尚未确认，请查询原请求', 'verify', 'OutcomeUnknownError', '31') })
  })
  await page.route(RULE_DETAIL_URL, route => {
    gets += 1
    route.fulfill({ json: gets === 1 ? RULE : { ...RULE, isActive: false } })
  })
  await page.route(RULES_LIST_URL, route => route.fulfill({ json: rulePage([{ ...RULE, isActive: false }]) }))
  await routeDirectory(page)
  await page.goto('/admin/gift-rules/31')
  await expect(page.locator('.product-identity__meta .badge-ok')).toHaveText('启用中')

  await page.locator('.gift-actions button', { hasText: '停用' }).click()
  await page.locator('dialog').getByRole('button', { name: '停用' }).click()

  // 核对读数与目标一致：面板退出，显示成功提示与停用后的状态。
  await expect(page.locator('.notice--ok')).toContainText('这条规则已停用')
  await expect(page.locator('.product-identity__meta .badge-off')).toHaveText('已停用')
  await expect(page.getByText('启用状态待核实')).toHaveCount(0)
  expect(calls).toEqual([{ active: false }])
})

test('mock：非管理员不能进赠卡规则管理，路由守卫挡回：已登录会员见无权访问页', async ({ page }) => {
  await signIn(page, MEMBER)
  await page.goto('/admin/gift-rules')
  await expect(page.getByRole('heading', { level: 1, name: '无权访问' })).toBeVisible()
})
