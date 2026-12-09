import { expect, test } from '@playwright/test'
import { signIn } from './support'

// 形状按合同的 SaleOrder / SaleOrderDetail；编号用十进制字符串，金额两位小数，时间 UTC。
const RECEPTIONIST = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const MEMBER = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const SOLD_AT = '2026-12-01T02:30:00Z'
const LIST_URL = /\/api\/sale-orders(\?|$)/
const DETAIL_URL = /\/api\/sale-orders\//

function order(id: string, kind: 'gym_card' | 'lesson_package', memberId: string): {
  id: string; memberId: string; kind: 'gym_card' | 'lesson_package'; totalAmount: string; soldAt: string; operatorId: string
} {
  return { id, memberId, kind, totalAmount: kind === 'gym_card' ? '1280.00' : '3200.00', soldAt: SOLD_AT, operatorId: '3' }
}

// 22 张健身房卡订单加 3 个课包订单：健身房卡一档能翻到第 2 页。
const ORDERS = [
  ...Array.from({ length: 22 }, (_, index) => order(String(301 + index), 'gym_card', '12')),
  order('401', 'lesson_package', '12'),
  order('402', 'lesson_package', '14'),
  order('403', 'lesson_package', '12'),
]

const DETAIL = {
  order: { id: '301', memberId: '12', kind: 'lesson_package', totalAmount: '4480.00', soldAt: SOLD_AT, operatorId: '3' },
  items: [
    { id: '351', saleOrderId: '301', kind: 'lesson_package', productId: '21', productName: '体态改善 10 节私教课包', quantity: 1, unitPrice: '3200.00', lineAmount: '3200.00' },
    { id: '352', saleOrderId: '301', kind: 'gym_card', productId: '11', productName: '单月健身卡', quantity: 1, unitPrice: '1280.00', lineAmount: '1280.00' },
  ],
  payment: { id: '401', saleOrderId: '301', memberId: '12', amount: '4480.00', method: 'transfer', paidAt: SOLD_AT, operatorId: '3' },
  gymCards: [
    {
      kind: 'duration', id: '501', memberId: '12', productId: '11', name: '单月健身卡',
      validDays: 30, startPolicy: 'append', validFrom: '2026-12-06', validUntil: '2027-01-05', status: 'active',
      origin: { originKind: 'purchase', saleOrderId: '301', saleItemId: '352' }, createdAt: SOLD_AT, updatedAt: SOLD_AT,
    },
    {
      kind: 'visit', id: '502', memberId: '12', productId: '12', name: '十次入场卡（赠）',
      totalEntries: 10, remainingEntries: 10, status: 'active',
      origin: { originKind: 'gift', giftGrantId: '601', triggerSaleOrderId: '301', triggerSaleItemId: '351', giftRuleId: '71' },
      createdAt: SOLD_AT, updatedAt: SOLD_AT,
    },
  ],
  lessonPackages: [
    {
      id: '801', memberId: '12', productId: '21', saleOrderId: '301', saleItemId: '351', name: '体态改善 10 节私教课包',
      totalLessons: 10, remainingLessons: 10, reservedLessons: 0, validFrom: '2026-12-06', validUntil: null, status: 'active',
      createdAt: SOLD_AT, updatedAt: SOLD_AT,
    },
  ],
  giftGrants: [
    { id: '601', memberId: '12', triggerSaleOrderId: '301', triggerSaleItemId: '351', giftRuleId: '71', sequence: 1, gymCardId: '502', grantedAt: SOLD_AT },
  ],
}

function errorPayload(message: string, action: string, errorType: string) {
  return { message, action, errorType, requestId: null, recordId: null }
}

test('mock：员工订单查询按种类与日期筛选并同步地址栏，发出的结束日期加一天，翻页写回页码', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const searches: string[] = []
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    searches.push(url.search)
    const kind = url.searchParams.get('kind')
    const page_ = Number(url.searchParams.get('page') ?? '1')
    const pageSize = Number(url.searchParams.get('pageSize') ?? '20')
    const filtered = ORDERS.filter(item => !kind || item.kind === kind)
    await route.fulfill({ json: { items: filtered.slice((page_ - 1) * pageSize, page_ * pageSize), total: filtered.length, page: page_, pageSize } })
  })
  await page.goto('/front/orders')
  await expect(page.getByRole('heading', { level: 1, name: '订单查询' })).toBeVisible()
  await expect(page.locator('tbody tr')).toHaveCount(20)
  expect(searches.at(-1)).toBe('?page=1&pageSize=20')

  await page.getByRole('button', { name: '健身房卡', exact: true }).click()
  await expect(page).toHaveURL(/\/front\/orders\?kind=gym_card$/)
  await expect(page.getByText('共 22 笔订单')).toBeVisible()

  await page.getByLabel('会员编号', { exact: true }).fill('12')
  await page.getByLabel('开始日期', { exact: true }).fill('2026-12-01')
  await page.getByLabel('结束日期', { exact: true }).fill('2026-12-05')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  // 地址栏存用户填的原值（含首尾的自然日区间），请求的结束日期是后一天、对齐前含后不含。
  await expect(page).toHaveURL(/\/front\/orders\?memberId=12&kind=gym_card&start=2026-12-01&end=2026-12-05$/)
  expect(searches.at(-1)).toBe('?page=1&pageSize=20&memberId=12&kind=gym_card&start=2026-12-01&end=2026-12-06')

  await page.reload()
  await expect(page.getByLabel('会员编号', { exact: true })).toHaveValue('12')
  await page.getByRole('button', { name: '下一页', exact: true }).click()
  await expect(page).toHaveURL(/\/front\/orders\?page=2&memberId=12&kind=gym_card&start=2026-12-01&end=2026-12-05$/)
  await expect(page.getByText('第2 / 2页')).toBeVisible()
  expect(searches.at(-1)).toBe('?page=2&pageSize=20&memberId=12&kind=gym_card&start=2026-12-01&end=2026-12-06')
})

test('mock：订单详情串联付款、销售项目、产生的卡、课包与赠送记录', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  await page.route(DETAIL_URL, route => route.fulfill({ json: DETAIL }))
  await page.goto('/front/orders/301')
  await expect(page.getByRole('heading', { level: 1, name: '订单详情' })).toBeVisible()

  const head = page.locator('dl.kv').first()
  await expect(head).toContainText('4480.00')
  await expect(head).toContainText('私教课包')
  await expect(head).toContainText('2026-12-01 10:30')

  await expect(page.getByRole('heading', { level: 2, name: '销售项目' })).toBeVisible()
  await expect(page.locator('table.order-items tbody tr')).toHaveCount(2)
  await expect(page.locator('table.order-items tbody tr').first()).toContainText('体态改善 10 节私教课包')

  await expect(page.getByRole('heading', { level: 2, name: '付款' })).toBeVisible()
  await expect(page.locator('section', { has: page.getByRole('heading', { name: '付款' }) })).toContainText('转账')

  const cards = page.locator('table.order-cards tbody tr')
  await expect(cards).toHaveCount(2)
  await expect(cards.nth(0)).toContainText('2026-12-06 至 2027-01-05（并入现有有效期）')
  await expect(cards.nth(0)).toContainText('购买自本订单')
  await expect(cards.nth(1)).toContainText('共 10 次，剩余 10 次')
  await expect(cards.nth(1)).toContainText('赠送')

  await expect(page.locator('table.order-packages tbody tr')).toContainText('长期（自 2026-12-06 起）')

  await expect(page.locator('table.order-grants tbody tr')).toContainText('502')
  await expect(page.locator('table.order-grants tbody tr')).toContainText('十次入场卡（赠）')

  // 前台可以顺着订单查会员档案；权益只显示摘要，不做跳转链接。
  await expect(page.getByRole('link', { name: '查看会员档案' })).toHaveAttribute('href', '/front/members/12')
  await expect(page.getByRole('link', { name: '返回订单查询' })).toHaveAttribute('href', '/front/orders')
})

test('mock：会员从我的订单进入，只见本人列表与详情，没有员工筛选与档案入口', async ({ page }) => {
  await signIn(page, MEMBER)
  const searches: string[] = []
  await page.route(LIST_URL, async route => {
    searches.push(new URL(route.request().url()).search)
    await route.fulfill({ json: { items: [order('301', 'gym_card', '12'), order('302', 'lesson_package', '12')], total: 2, page: 1, pageSize: 20 } })
  })
  await page.route(DETAIL_URL, route => route.fulfill({ json: DETAIL }))
  await page.goto('/orders')
  await expect(page.getByRole('heading', { level: 1, name: '我的订单' })).toBeVisible()
  // 会员态没有会员与操作者编号筛选；服务端自动只查本人，请求不带编号参数。
  await expect(page.getByLabel('会员编号', { exact: true })).toHaveCount(0)
  await expect(page.getByLabel('操作者编号', { exact: true })).toHaveCount(0)
  expect(searches.at(-1)).toBe('?page=1&pageSize=20')
  await expect(page.locator('tbody tr')).toHaveCount(2)
  await expect(page.getByText('共 2 笔订单')).toBeVisible()

  await page.locator('tbody tr').first().getByRole('link', { name: '详情' }).click()
  await expect(page).toHaveURL(/\/orders\/301$/)
  await expect(page.getByRole('heading', { level: 1, name: '订单详情' })).toBeVisible()
  await expect(page.getByRole('link', { name: '查看会员档案' })).toHaveCount(0)
  await expect(page.getByRole('link', { name: '返回我的订单' })).toHaveAttribute('href', '/orders')
})

test('mock：订单不存在显示空态并返回列表', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  await page.route(DETAIL_URL, route => route.fulfill({ status: 404, json: errorPayload('订单不存在', 'continue', 'NotFoundError') }))
  await page.goto('/front/orders/999')
  await expect(page.getByRole('heading', { level: 2, name: '订单不存在' })).toBeVisible()
  await expect(page.getByText('这笔订单不存在，或当前账号无法查看。')).toBeVisible()
  await page.getByRole('link', { name: '返回订单查询' }).click()
  await expect(page).toHaveURL(/\/front\/orders$/)
})
