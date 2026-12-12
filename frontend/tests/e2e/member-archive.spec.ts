import { expect, test, type Page } from '@playwright/test'
import { signIn } from './support'

// 会员归档与恢复（FE-MEM-06）：管理员在详情页确认归档或恢复，POST /api/members/<id>/status 返回 MemberView。
// 用 page.route() 拦截详情与命令接口返回合同形状的数据；用例名以 mock 开头。
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const RECEPTIONIST = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const MEMBER_ACTOR = { accountId: '7', role: 'member', memberId: '1043', coachId: null }
const CREATED = '2026-10-19T02:00:00Z'
// 形状按合同 MemberView；archivedAt 归档时为本次时刻、恢复时为 null。
const ACTIVE = { id: '1043', name: '林晓棠', phone: '13800000000', status: 'active', archivedAt: null, createdAt: CREATED, updatedAt: CREATED }
const ARCHIVED = { ...ACTIVE, status: 'archived', archivedAt: '2026-12-07T02:00:00Z' }
// 只匹配详情（/api/members/ 后跟编号），与建档核实的 by-request、命令的 /status 互不匹配。
const DETAIL_URL = /\/api\/members\/\d+$/
const STATUS_URL = /\/api\/members\/\d+\/status$/

function errorPayload(message: string, action: string, errorType: string, recordId: string | null = null) {
  return { message, action, errorType, requestId: null, recordId }
}

/** 以指定身份打开会员详情页；详情接口统一返回给定档案。 */
async function openDetail(page: Page, detail: object, actor: object = ADMIN): Promise<void> {
  await signIn(page, actor)
  await page.route(DETAIL_URL, route => route.fulfill({ json: detail }))
  await page.goto(`/front/members/${(detail as { id: string }).id}`)
  await expect(page.locator('dl.kv')).toBeVisible()
}

test('mock：管理员归档会员的确认与更新', async ({ page }) => {
  await openDetail(page, ACTIVE)
  const statusRequests: string[] = []
  await page.route(STATUS_URL, route => {
    statusRequests.push(route.request().postData() ?? '')
    return route.fulfill({ json: ARCHIVED })
  })
  // 归档按钮是危险色；「修改资料」是唯一可见的主按钮（确认对话框未打开时它的取消按钮被浏览器隐藏）。
  const archive = page.getByRole('button', { name: '归档档案', exact: true })
  await expect(archive).toHaveClass(/btn-danger/)
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await expect(page.locator('.btn-primary:visible')).toHaveText('修改资料')

  await archive.click()
  const dialog = page.locator('dialog')
  await expect(dialog).toBeVisible()
  await expect(dialog.locator('.dialog__title')).toHaveText('归档档案？')
  await expect(dialog.locator('.dialog__message')).toContainText('林晓棠')
  await expect(dialog.locator('.dialog__message')).toContainText('1043')
  await expect(dialog.locator('.dialog__message')).toContainText('保留全部历史与账号关联')
  await expect(dialog.locator('.dialog__message')).toContainText('不能再购买产品或新建预约')
  await dialog.getByRole('button', { name: '归档档案', exact: true }).click()
  // 返回归档 View：徽标与归档时间随之更新，成功提示出现，不进入待核实态。
  await expect(page.locator('.member-card .badge')).toHaveText('已归档')
  await expect(page.locator('dl.kv dt')).toContainText(['归档时间'])
  await expect(page.locator('.notice--ok')).toContainText('已归档 林晓棠。')
  // 命令请求体严格只有 status；路由回调异步执行，成功提示出现后再核对，避免回调未跑就拿空数组比较。
  expect(statusRequests).toEqual(['{"status":"archived"}'])
  await expect(page.locator('.notice--warn')).toHaveCount(0)
  // 对话框已关闭：「修改资料」仍是唯一可见主按钮。
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
})

test('mock：已归档会员的恢复', async ({ page }) => {
  await openDetail(page, ARCHIVED)
  const statusRequests: string[] = []
  await page.route(STATUS_URL, route => {
    statusRequests.push(route.request().postData() ?? '')
    return route.fulfill({ json: { ...ACTIVE, updatedAt: '2026-12-07T03:00:00Z' } })
  })
  const restore = page.getByRole('button', { name: '恢复档案', exact: true })
  await expect(restore).toHaveClass(/btn-secondary/)
  await restore.click()
  const dialog = page.locator('dialog')
  await expect(dialog).toBeVisible()
  await expect(dialog.locator('.dialog__title')).toHaveText('恢复档案？')
  await expect(dialog.locator('.dialog__message')).toContainText('恢复后可以重新购买产品与预约')
  await dialog.getByRole('button', { name: '恢复档案', exact: true }).click()
  // 返回有效 View：徽标变回「有效」，归档时间行消失。
  await expect(page.locator('.member-card .badge')).toHaveText('有效')
  await expect(page.locator('dl.kv dt')).toHaveText(['联系方式', '状态', '建档时间', '更新时间'])
  await expect(page.locator('.notice--ok')).toContainText('已恢复 林晓棠。')
  // 成功提示出现后再核对请求体，理由同归档用例。
  expect(statusRequests).toEqual(['{"status":"active"}'])
})

test('mock：前台与会员看不到归档入口', async ({ page }) => {
  await openDetail(page, ACTIVE, RECEPTIONIST)
  await expect(page.getByRole('button', { name: '归档档案', exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '恢复档案', exact: true })).toHaveCount(0)
  await expect(page.locator('dialog')).toHaveCount(0)

  // 同一浏览器会话换成会员身份看 /profile：也没有归档入口（服务端 403 兜底不在此页验证）。
  await page.route('**/api/auth/me', route => route.fulfill({ json: MEMBER_ACTOR }))
  await page.goto('/profile')
  await expect(page.locator('.member-card__name')).toHaveText('林晓棠')
  await expect(page.getByRole('button', { name: '归档档案', exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '恢复档案', exact: true })).toHaveCount(0)
})

test('mock：结果未知后自动核实', async ({ page }) => {
  await signIn(page, ADMIN)
  let statusRequests = 0
  // 详情接口单个拦截按调用序应答：第 1 次是初始加载（有效档案），第 2 次是命令结果未知后的自动核实（已归档）。
  let detailRequests = 0
  await page.route(DETAIL_URL, route => {
    detailRequests += 1
    return route.fulfill({ json: detailRequests === 1 ? ACTIVE : ARCHIVED })
  })
  await page.route(STATUS_URL, route => {
    statusRequests += 1
    return route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError', '1043') })
  })
  await page.goto('/front/members/1043')
  await expect(page.locator('dl.kv')).toBeVisible()
  await page.getByRole('button', { name: '归档档案', exact: true }).click()
  await page.locator('dialog').getByRole('button', { name: '归档档案', exact: true }).click()
  // 503 verify 带 recordId：自动按编号核实一次，查到目标状态按成功处理，不自动重发命令。
  await expect(page.locator('.notice--ok')).toContainText('已归档 林晓棠。')
  await expect(page.locator('.member-card .badge')).toHaveText('已归档')
  await expect(page.locator('.notice--warn')).toHaveCount(0)
  expect(statusRequests).toBe(1)
  // 命令之后恰好多出一次详情 GET：初始加载 1 次 + 自动核实 1 次。
  expect(detailRequests).toBe(2)
})

test('mock：核实仍是原状态时给出两个动作，重新提交安全', async ({ page }) => {
  await openDetail(page, ACTIVE)
  let statusRequests = 0
  await page.route(STATUS_URL, route => {
    statusRequests += 1
    if (statusRequests === 1) return route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError', '1043') })
    return route.fulfill({ json: ARCHIVED })
  })
  // 核实拿到的是原状态（仍有效）：停在「暂时无法确认」，说明指向「刷新核对」按钮。
  await page.getByRole('button', { name: '归档档案', exact: true }).click()
  await page.locator('dialog').getByRole('button', { name: '归档档案', exact: true }).click()
  const warn = page.locator('.notice--warn')
  await expect(warn).toContainText('暂时无法确认这次归档是否成功，请点“刷新核对”核对结果后再决定是否重新归档。')
  await expect(warn.getByRole('button', { name: '刷新核对', exact: true })).toBeVisible()
  // 「重新归档」固定重发原目标（后端幂等）：第二次命令成功收敛到归档。
  await warn.getByRole('button', { name: '重新归档', exact: true }).click()
  await expect(page.locator('.notice--ok')).toContainText('已归档 林晓棠。')
  await expect(page.locator('.member-card .badge')).toHaveText('已归档')
  expect(statusRequests).toBe(2)
})

test('mock：归档失败显示后端说明', async ({ page }) => {
  await openDetail(page, ACTIVE)
  await page.route(STATUS_URL, route =>
    route.fulfill({ status: 403, json: errorPayload('当前角色不能归档或恢复会员', 'continue', 'PermissionDenied') }))
  await page.getByRole('button', { name: '归档档案', exact: true }).click()
  await page.locator('dialog').getByRole('button', { name: '归档档案', exact: true }).click()
  await expect(page.locator('.notice--err')).toContainText('当前角色不能归档或恢复会员')
  // 页面数据与状态不变。
  await expect(page.locator('.member-card__name')).toHaveText('林晓棠')
  await expect(page.locator('.member-card .badge')).toHaveText('有效')
  await expect(page.getByRole('button', { name: '归档档案', exact: true })).toBeEnabled()
})

test('mock：320 宽下待核实提示条的两个按钮各自不超出提示条，最小宽 120、高 44', async ({ page }) => {
  // 320 宽时提示条的可用宽度放不下并排的两枚 120px 按钮：动作组折行后各自保持最小宽与高度，不再伸出
  // 提示条；390 宽并排放得下，同一用例里再量一遍确认折行没有改坏这一档。
  await page.setViewportSize({ width: 320, height: 720 })
  await openDetail(page, ACTIVE)
  await page.route(STATUS_URL, route =>
    route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError', '1043') }))
  await page.getByRole('button', { name: '归档档案', exact: true }).click()
  await page.locator('dialog').getByRole('button', { name: '归档档案', exact: true }).click()
  const warn = page.locator('.member-status-pending')
  await expect(warn).toContainText('暂时无法确认这次归档是否成功，请点“刷新核对”核对结果后再决定是否重新归档。')

  for (const width of [320, 390]) {
    await page.setViewportSize({ width, height: 720 })
    const notice = (await warn.boundingBox())!
    for (const name of ['刷新核对', '重新归档']) {
      const button = (await warn.getByRole('button', { name, exact: true }).boundingBox())!
      expect(button.x, `${width} 宽：「${name}」左边缘不小于提示条盒子的左边缘`).toBeGreaterThanOrEqual(notice.x)
      expect(button.x + button.width, `${width} 宽：「${name}」右边缘不大于提示条盒子的右边缘`)
        .toBeLessThanOrEqual(notice.x + notice.width)
      expect(button.width, `${width} 宽：「${name}」的宽度 ≥ 120（量到 ${button.width}）`).toBeGreaterThanOrEqual(119.5)
      expect(button.height, `${width} 宽：「${name}」的高度 ≥ 44（量到 ${button.height}）`).toBeGreaterThanOrEqual(43.5)
    }
  }
})
