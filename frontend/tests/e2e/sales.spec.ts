import { expect, test, type Page, type Route } from '@playwright/test'
import { signIn } from './support'

// 销售办理页 /front/sales：用 page.route() 拦截候选产品、所选会员与销售命令接口，
// 核对从选会员、选产品、确认到提交的整条回路，以及结果未知时按编号核实与按原内容重试。
// 响应形状按合同 GymCardSaleResultView / LessonPackageSaleResultView 与错误体。
const RECEPTIONIST = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const STAMP = '2026-12-08T06:30:00Z'
const MEMBER_VIEW = { id: '12', name: '顾清言', phone: '13800000000', status: 'active', archivedAt: null, createdAt: STAMP, updatedAt: STAMP }
const MEMBER_LIST_PAGE = { items: [MEMBER_VIEW], total: 1, page: 1, pageSize: 20 }
const DESK_PATH = '/front/sales'
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/

// 会员集合（搜索）与详情共用 /api/members 前缀，按后面是否跟编号区分。
const MEMBER_LIST_URL = /\/api\/members(\?|$)/
const MEMBER_DETAIL_URL = /\/api\/members\/\d+$/
// 两个候选产品接口带查询串；提交与核实按产品种类落在不同的路径下。
const GYM_PRODUCT_URL = /\/api\/gym-card-products(\?|$)/
const LESSON_PRODUCT_URL = /\/api\/lesson-package-products(\?|$)/
const GYM_POST_URL = /\/api\/sales\/gym-cards$/
const GYM_VERIFY_URL = /\/api\/sales\/gym-cards\/by-request\//
const LESSON_POST_URL = /\/api\/sales\/lesson-packages$/
const LESSON_VERIFY_URL = /\/api\/sales\/lesson-packages\/by-request\//

// 候选的健身房卡产品：一条期限卡、一条次卡，条款摘要分别按天数与生效策略、次数显示。
const CARD_PRODUCTS = {
  items: [
    { kind: 'duration', id: '201', name: '季卡', price: '1500.00', validDays: 90, startPolicy: 'immediate', isSaleEnabled: true, isGiftEnabled: false, createdAt: STAMP, updatedAt: STAMP },
    { kind: 'visit', id: '202', name: '十次入场卡', price: '1280.00', totalEntries: 10, isSaleEnabled: true, createdAt: STAMP, updatedAt: STAMP },
  ],
  total: 2, page: 1, pageSize: 100,
}
const LESSON_PRODUCTS = {
  items: [
    { id: '301', name: '体态改善 12 节私教课包', price: '3200.00', lessonCredits: 12, validDays: 180, isSaleEnabled: true, createdAt: STAMP, updatedAt: STAMP },
  ],
  total: 1, page: 1, pageSize: 100,
}

/** 售卡结果：生效期是服务端算出的值，页面只原样展示。 */
const CARD_RESULT = {
  order: { id: '5001', memberId: '12', kind: 'gym_card', totalAmount: '1500.00', soldAt: STAMP, operatorId: '3' },
  item: { id: '351', saleOrderId: '5001', kind: 'gym_card', productId: '201', productName: '季卡', quantity: 1, unitPrice: '1500.00', lineAmount: '1500.00' },
  payment: { id: '401', saleOrderId: '5001', memberId: '12', amount: '1500.00', method: 'cash', paidAt: STAMP, operatorId: '3' },
  card: {
    kind: 'duration', id: '501', memberId: '12', productId: '201', name: '季卡',
    origin: { originKind: 'purchase', saleOrderId: '5001', saleItemId: '351' },
    status: 'active', validDays: 90, startPolicy: 'immediate',
    validFrom: '2026-12-10', validUntil: '2027-03-09', createdAt: STAMP, updatedAt: STAMP,
  },
}

/** 售课包结果：附两张先后生效的赠周卡，用来核对逐张列出生效期。 */
const LESSON_RESULT = {
  order: { id: '5002', memberId: '12', kind: 'lesson_package', totalAmount: '3200.00', soldAt: STAMP, operatorId: '3' },
  item: { id: '361', saleOrderId: '5002', kind: 'lesson_package', productId: '301', productName: '体态改善 12 节私教课包', quantity: 1, unitPrice: '3200.00', lineAmount: '3200.00' },
  payment: { id: '402', saleOrderId: '5002', memberId: '12', amount: '3200.00', method: 'transfer', paidAt: STAMP, operatorId: '3' },
  package: {
    id: '801', memberId: '12', productId: '301', saleOrderId: '5002', saleItemId: '361', name: '体态改善 12 节私教课包',
    totalLessons: 12, remainingLessons: 12, reservedLessons: 0,
    validFrom: '2026-12-10', validUntil: '2027-06-08', status: 'active', createdAt: STAMP, updatedAt: STAMP,
  },
  giftGrants: [
    { id: '601', memberId: '12', triggerSaleOrderId: '5002', triggerSaleItemId: '361', giftRuleId: '71', sequence: 1, gymCardId: '8201', grantedAt: STAMP },
    { id: '602', memberId: '12', triggerSaleOrderId: '5002', triggerSaleItemId: '361', giftRuleId: '72', sequence: 2, gymCardId: '8202', grantedAt: STAMP },
  ],
  giftedCards: [
    { kind: 'duration', id: '8201', memberId: '12', productId: '11', name: '赠周卡', origin: { originKind: 'gift', giftGrantId: '601', triggerSaleOrderId: '5002', triggerSaleItemId: '361', giftRuleId: '71' }, status: 'active', validDays: 7, startPolicy: 'immediate', validFrom: '2026-12-10', validUntil: '2026-12-17', createdAt: STAMP, updatedAt: STAMP },
    { kind: 'duration', id: '8202', memberId: '12', productId: '11', name: '赠周卡', origin: { originKind: 'gift', giftGrantId: '602', triggerSaleOrderId: '5002', triggerSaleItemId: '361', giftRuleId: '72' }, status: 'active', validDays: 7, startPolicy: 'immediate', validFrom: '2026-12-17', validUntil: '2026-12-24', createdAt: STAMP, updatedAt: STAMP },
  ],
}

/** 售卡与售课包提交共用的请求体形状；产品编号的键按种类二选一。 */
interface SalePostBody { memberId: string; gymCardProductId?: string; lessonPackageProductId?: string; method: string; requestId: string }

function errorPayload(message: string, action: string, errorType: string, fields?: string[]) {
  return { message, action, errorType, requestId: null, recordId: null, ...(fields ? { fields } : {}) }
}

const VERIFY_ERROR = errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError')
const NOT_FOUND = { status: 404, json: errorPayload('没有找到这次提交的结果', 'continue', 'NotFoundError') }

/** 当前页面 sessionStorage 里的待核实记录键名。 */
function pendingKeys(page: Page): Promise<string[]> {
  return page.evaluate(() => Object.keys(sessionStorage).filter(key => key.startsWith('gym.pending.')))
}

/**
 * 拦截办理页涉及的接口并记录请求：售卡与售课包的提交、核实分开记录。
 * 提交默认成功返回对应结果，核实默认 404；需要别的走向时传入对应 handle。
 */
async function mockSalesApi(page: Page, handle: {
  gymCreate?: (route: Route, index: number, body: SalePostBody) => Promise<void>
  gymVerify?: (route: Route, index: number) => Promise<void>
  lessonCreate?: (route: Route, index: number, body: SalePostBody) => Promise<void>
} = {}) {
  const posts: SalePostBody[] = []
  const verifies: string[] = []
  await page.route(MEMBER_LIST_URL, route => route.fulfill({ json: MEMBER_LIST_PAGE }))
  await page.route(MEMBER_DETAIL_URL, route => route.fulfill({ json: MEMBER_VIEW }))
  await page.route(GYM_PRODUCT_URL, route => route.fulfill({ json: CARD_PRODUCTS }))
  await page.route(LESSON_PRODUCT_URL, route => route.fulfill({ json: LESSON_PRODUCTS }))
  await page.route(GYM_POST_URL, async route => {
    const body = route.request().postDataJSON() as SalePostBody
    posts.push(body)
    if (handle.gymCreate) {
      await handle.gymCreate(route, posts.length - 1, body)
      return
    }
    await route.fulfill({ json: CARD_RESULT })
  })
  await page.route(GYM_VERIFY_URL, async route => {
    verifies.push(new URL(route.request().url()).pathname)
    if (handle.gymVerify) {
      await handle.gymVerify(route, verifies.length - 1)
      return
    }
    await route.fulfill(NOT_FOUND)
  })
  await page.route(LESSON_POST_URL, async route => {
    const body = route.request().postDataJSON() as SalePostBody
    posts.push(body)
    if (handle.lessonCreate) {
      await handle.lessonCreate(route, posts.length - 1, body)
      return
    }
    await route.fulfill({ json: LESSON_RESULT })
  })
  await page.route(LESSON_VERIFY_URL, async route => {
    verifies.push(new URL(route.request().url()).pathname)
    await route.fulfill(NOT_FOUND)
  })
  return { posts, verifies }
}

async function openDesk(page: Page): Promise<void> {
  await page.goto(DESK_PATH)
  await expect(page.getByRole('heading', { level: 1, name: '销售办理' })).toBeVisible()
}

/** 第一步：输入会员编号提交，等第二步出现。 */
async function pickMember(page: Page): Promise<void> {
  await page.locator('#picker-member-id').fill('12')
  await page.getByRole('button', { name: '选择会员', exact: true }).click()
  await expect(page.getByRole('heading', { name: '2 · 选择产品' })).toBeVisible()
}

/** 第二步：单选第 index 个候选产品，等第三步出现。 */
async function chooseProduct(page: Page, index = 0): Promise<void> {
  await page.locator('input[name="sales-product"]').nth(index).check()
  await expect(page.getByRole('heading', { name: '3 · 金额与付款方式' })).toBeVisible()
}

/** 确认销售：点页面主按钮弹出对话框，再点对话框里的「确认」。 */
async function confirmSale(page: Page): Promise<void> {
  await page.getByRole('button', { name: '确认销售', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: '确认销售？' })
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: '确认', exact: true }).click()
}

const pendingBlock = (page: Page) => page.locator('.sale-pending')
const resultBlock = (page: Page) => page.locator('.sale-result')

test('mock：办理期限卡全流程：确认对话框带摘要，POST 带请求编号与所选内容，结果面板原样显示服务端算出的生效期', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockSalesApi(page)
  await openDesk(page)
  await pickMember(page)
  await expect(page.locator('.sales-member__line')).toContainText('顾清言（编号 12）')

  // 候选两条：期限卡显示天数与生效策略，次卡显示次数。
  const items = page.locator('.sales-products__item')
  await expect(items).toHaveCount(2)
  await expect(items.nth(0)).toContainText('季卡')
  await expect(items.nth(0)).toContainText('90 天 · 立即生效')
  await expect(items.nth(0)).toContainText('1500.00 元')
  await expect(items.nth(1)).toContainText('十次入场卡')
  await expect(items.nth(1)).toContainText('共 10 次')
  await chooseProduct(page, 0)
  await expect(page.locator('.sales-amount')).toContainText('1500.00 元')
  await page.getByRole('button', { name: '现金', exact: true }).click()

  // 辅列摘要复述所选内容；待核实 0 笔。
  const aside = page.locator('.sales-aside')
  await expect(aside).toContainText('顾清言（编号 12）')
  await expect(aside).toContainText('90 天 · 立即生效')
  await expect(aside).toContainText('现金')
  await expect(aside).toContainText('当前待核实 0 笔')

  // 确认对话框：一句摘要列出会员、产品（条款）、单价、数量、合计与付款方式。
  await page.getByRole('button', { name: '确认销售', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: '确认销售？' })
  await expect(dialog).toContainText('为会员 顾清言（编号 12） 办理：季卡（90 天 · 立即生效），单价 1500.00 元，数量 1，合计 1500.00 元；付款方式：现金。')
  await dialog.getByRole('button', { name: '确认', exact: true }).click()

  const result = resultBlock(page)
  await expect(result).toBeVisible()
  await expect(result.locator('.notice--ok .notice__title')).toHaveText('已办理')
  await expect(result).toContainText('健身房卡已售出。')
  await expect(result).toContainText('5001')
  await expect(result).toContainText('2026-12-10 至 2027-03-09')
  await expect(result).toContainText('立即生效')
  await expect(page.getByRole('link', { name: '查看订单详情' })).toHaveAttribute('href', '/front/orders/5001')

  // 明确成功：没有发过核实请求，也不留下待核实记录。
  expect(api.posts).toEqual([{ memberId: '12', gymCardProductId: '201', method: 'cash', requestId: expect.stringMatching(UUID) }])
  expect(api.verifies).toEqual([])
  expect(await pendingKeys(page)).toEqual([])

  // 再办一笔：回到空表单，从选会员重新开始。
  await page.getByRole('button', { name: '再办一笔' }).click()
  await expect(page.locator('#picker-member-id')).toBeVisible()
})

test('mock：提交结果未知时自动按编号核实：核实 404 停在待核实面板并保留记录，手动再查到结果；全程只发过一次提交', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockSalesApi(page, {
    gymCreate: route => route.fulfill({ status: 503, json: VERIFY_ERROR }),
    gymVerify: (route, index) => route.fulfill(index === 0 ? NOT_FOUND : { json: CARD_RESULT }),
  })
  await openDesk(page)
  await pickMember(page)
  await chooseProduct(page, 0)
  await page.getByRole('button', { name: '现金', exact: true }).click()
  await confirmSale(page)

  const pending = pendingBlock(page)
  await expect(pending).toBeVisible()
  const notice = pending.locator('.notice--warn')
  await expect(notice.locator('.notice__title')).toHaveText('销售结果待核实')
  await expect(notice).toContainText('上次提交没有收到明确结果')
  await expect(notice).toContainText('刚刚查询过，还没有查到这次提交的结果')
  // 冻结摘要：会员编号、产品（按种类带编号）、付款方式与请求编号。
  const summary = pending.locator('.sale-summary')
  await expect(summary).toContainText('健身房卡 201')
  await expect(summary).toContainText('现金')
  const requestId = api.posts[0]!.requestId
  await expect(summary).toContainText(requestId)
  expect(await pendingKeys(page)).toEqual([`gym.pending.3.sell_gym_card.${requestId}`])

  // 手动再查：这次查到结果，进结果面板并清除记录。
  await page.getByRole('button', { name: '查询销售结果', exact: true }).click()
  const result = resultBlock(page)
  await expect(result).toContainText('5001')
  await expect(result).toContainText('2026-12-10 至 2027-03-09')
  // 两次核实（提交后的自动核实与手动查询）都用同一个编号；提交只发过一次。
  expect(api.posts).toHaveLength(1)
  expect(api.verifies).toEqual([`/api/sales/gym-cards/by-request/${requestId}`, `/api/sales/gym-cards/by-request/${requestId}`])
  expect(await pendingKeys(page)).toEqual([])
})

test('mock：提交网络错误同样按结果未知处理：自动核实 404 后停在待核实面板，「按原内容重试」以同一编号与同一请求体重发', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockSalesApi(page, {
    gymCreate: (route, index) => index === 0 ? route.abort() : route.fulfill({ json: CARD_RESULT }),
  })
  await openDesk(page)
  await pickMember(page)
  await chooseProduct(page, 0)
  await page.getByRole('button', { name: '现金', exact: true }).click()
  await confirmSale(page)

  // 网络错误也算结果未知：自动核实一次，404 后面板显示「还没有查到」，记录保留。
  const pending = pendingBlock(page)
  await expect(pending).toBeVisible()
  await expect(pending.locator('.notice--warn')).toContainText('上次提交没有收到明确结果')
  await expect(pending.locator('.notice--warn')).toContainText('刚刚查询过，还没有查到这次提交的结果')
  await expect(pending.locator('.notice--warn')).toContainText('查询或重试都使用同一个编号')
  expect(api.verifies).toEqual([`/api/sales/gym-cards/by-request/${api.posts[0]!.requestId}`])
  expect(await pendingKeys(page)).toEqual([`gym.pending.3.sell_gym_card.${api.posts[0]!.requestId}`])

  await page.getByRole('button', { name: '按原内容重试', exact: true }).click()
  await expect(resultBlock(page)).toContainText('5001')
  // 重发的是同一编号与同一载荷，服务端已受理时返回原结果，不会产生第二笔销售。
  expect(api.posts).toHaveLength(2)
  expect(api.posts[1]).toEqual(api.posts[0])
  expect(await pendingKeys(page)).toEqual([])
})

test('mock：售课包带两张赠卡：结果面板列出课包条款，并逐张显示赠卡序号、名称与生效期', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockSalesApi(page)
  await openDesk(page)
  await pickMember(page)

  // 切到私教课包种类：候选换成课包，条款摘要显示课节数与有效期天数。
  await page.getByRole('button', { name: '私教课包', exact: true }).click()
  const items = page.locator('.sales-products__item')
  await expect(items).toHaveCount(1)
  await expect(items.nth(0)).toContainText('体态改善 12 节私教课包')
  await expect(items.nth(0)).toContainText('12 节 · 有效期 180 天')
  await chooseProduct(page, 0)
  await expect(page.locator('.sales-amount')).toContainText('3200.00 元')
  await page.getByRole('button', { name: '转账', exact: true }).click()
  await confirmSale(page)

  const result = resultBlock(page)
  await expect(result).toBeVisible()
  await expect(result.locator('.notice--ok')).toContainText('私教课包已售出。')
  await expect(result).toContainText('5002')
  await expect(result).toContainText('体态改善 12 节私教课包')
  await expect(result).toContainText('2027-06-08')
  // 两张赠周卡先后生效：逐张列出序号与各自的生效期。
  const gifts = result.locator('.gift-list li')
  await expect(gifts).toHaveCount(2)
  await expect(gifts.nth(0)).toHaveText('1赠周卡2026-12-10 至 2026-12-17')
  await expect(gifts.nth(1)).toHaveText('2赠周卡2026-12-17 至 2026-12-24')
  expect(api.posts).toEqual([{ memberId: '12', lessonPackageProductId: '301', method: 'transfer', requestId: expect.stringMatching(UUID) }])
  expect(api.verifies).toEqual([])
  expect(await pendingKeys(page)).toEqual([])
})

test('mock：结果未知的售卡在整页跳转后仍由横幅提示：列表页显示待核实条，「去处理」回到办理页自动核实并清除', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  let verified = false
  const api = await mockSalesApi(page, {
    gymCreate: route => route.fulfill({ status: 503, json: VERIFY_ERROR }),
    gymVerify: route => route.fulfill(verified ? { json: CARD_RESULT } : NOT_FOUND),
  })
  await openDesk(page)
  await pickMember(page)
  await chooseProduct(page, 0)
  await page.getByRole('button', { name: '现金', exact: true }).click()
  await confirmSale(page)
  await expect(pendingBlock(page).locator('.notice--warn')).toContainText('刚刚查询过')
  const requestId = api.posts[0]!.requestId

  // 整页跳到会员列表：记录还在 sessionStorage，横幅说明是哪笔业务与提交时间，并提供去处理入口。
  await page.goto('/front/members')
  await expect(page.locator('tbody tr')).toHaveCount(1)
  const banner = page.locator('#main-content > .notice--warn')
  await expect(banner).toHaveAttribute('role', 'status')
  await expect(banner).toContainText('售卡结果待核实：会员 12 的健身房卡，提交于')
  await expect(banner).toContainText(/\d{2}-\d{2} \d{2}:\d{2}/)
  await expect(banner.getByRole('link', { name: '去处理' })).toHaveAttribute('href', DESK_PATH)
  expect(await pendingKeys(page)).toEqual([`gym.pending.3.sell_gym_card.${requestId}`])

  // 去处理：办理页收养记录并自动核实，这次仍查不到结果（记录保留），由页面的待核实面板接手。
  await banner.getByRole('link', { name: '去处理' }).click()
  await expect(page).toHaveURL(new RegExp(`${DESK_PATH}$`))
  await expect(pendingBlock(page).locator('.notice--warn')).toContainText('刚刚查询过')
  // 办理页自己接管本账号的销售待核实记录：内容区顶部不再重复显示这条的横幅（其他页面上横幅照常，见上）。
  await expect(page.locator('#main-content > .notice--warn')).toHaveCount(0)

  // 用户点「查询销售结果」，这次查到结果；整个过程中只发过一次提交。
  verified = true
  await page.getByRole('button', { name: '查询销售结果' }).click()
  const result = resultBlock(page)
  await expect(result).toContainText('5001')
  await expect(result).toContainText('2026-12-10 至 2027-03-09')
  // 三次核实：提交后的自动核实、从横幅回到办理页后的自动核实、用户点击的查询；都用同一个编号。
  expect(api.verifies).toEqual([`/api/sales/gym-cards/by-request/${requestId}`, `/api/sales/gym-cards/by-request/${requestId}`, `/api/sales/gym-cards/by-request/${requestId}`])
  expect(api.posts).toHaveLength(1)
  expect(await pendingKeys(page)).toEqual([])

  // 记录已清除，再回列表页不再显示横幅。
  await page.goto('/front/members')
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(page.locator('#main-content > .notice--warn')).toHaveCount(0)
})
