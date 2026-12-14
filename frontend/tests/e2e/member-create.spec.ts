import { expect, test, type Page, type Route } from '@playwright/test'
import { signIn } from './support'

// 会员建档页 /front/members/new：用 page.route() 拦截 POST /api/members 与 GET /api/members/by-request/{requestId}，
// 核对请求编号从生成、写入 sessionStorage 到核实与重试的整条回路。响应形状按合同 MemberView 与错误体。
const RECEPTIONIST = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const CREATED = '2026-11-30T02:00:00Z'
const MEMBER = { id: '1062', name: '顾清言', phone: '13800000001', status: 'active', archivedAt: null, createdAt: CREATED, updatedAt: CREATED }
const LIST_PAGE = {
  items: [MEMBER, { ...MEMBER, id: '1063', name: '沈一心', phone: null }],
  total: 2, page: 1, pageSize: 20,
}
const CREATE_PATH = '/front/members/new'
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/
// 列表（GET）与建档（POST）共用 /api/members，拦截后按方法区分。
const COLLECTION_URL = /\/api\/members(\?|$)/
const BY_REQUEST_URL = /\/api\/members\/by-request\//
// 只匹配详情（/api/members/ 后面跟编号），不匹配 by-request。
const DETAIL_URL = /\/api\/members\/\d+$/

interface CreateBody { name: string; phone: string | null; requestId: string }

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
 * 拦截建档涉及的接口并记录请求。POST 默认按请求体回一份已建档的档案（编号按次数递增），核实默认 404。
 */
async function mockMembersApi(page: Page, handle: {
  create?: (route: Route, index: number, body: CreateBody) => Promise<void>
  verify?: (route: Route, index: number) => Promise<void>
} = {}) {
  const posts: CreateBody[] = []
  const verifies: string[] = []
  await page.route(COLLECTION_URL, async route => {
    if (route.request().method() !== 'POST') {
      await route.fulfill({ json: LIST_PAGE })
      return
    }
    const body = route.request().postDataJSON() as CreateBody
    posts.push(body)
    if (handle.create) {
      await handle.create(route, posts.length - 1, body)
      return
    }
    await route.fulfill({ json: { ...MEMBER, id: String(1062 + posts.length - 1), name: body.name, phone: body.phone } })
  })
  await page.route(BY_REQUEST_URL, async route => {
    verifies.push(new URL(route.request().url()).pathname)
    if (handle.verify) {
      await handle.verify(route, verifies.length - 1)
      return
    }
    await route.fulfill(NOT_FOUND)
  })
  return { posts, verifies }
}

async function openCreate(page: Page): Promise<void> {
  await page.goto(CREATE_PATH)
  await expect(page.getByRole('heading', { level: 1, name: '会员建档' })).toBeVisible()
}

const resultBlock = (page: Page) => page.getByRole('region', { name: '建档结果' })

test('mock：建档成功：POST 带请求编号与修剪后的输入，结果面板显示会员卡；「继续建档」回到空表单并用新编号，「查看详情」进详情页', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockMembersApi(page)
  await page.route(DETAIL_URL, route => route.fulfill({ json: MEMBER }))
  await openCreate(page)
  await page.locator('#member-name').fill('  顾清言 ')
  await page.locator('#member-phone').fill('13800000001')
  await page.getByRole('button', { name: '建档', exact: true }).click()

  const result = resultBlock(page)
  await expect(result).toBeVisible()
  await expect(result.locator('.notice--ok .notice__title')).toHaveText('已建档')
  await expect(result).toContainText('顾清言的档案已建立，会员编号 1062。')
  await expect(result.locator('.member-card__num')).toHaveText('1062')
  await expect(result.locator('.member-card__name')).toHaveText('顾清言')
  await expect(page.locator('.btn-primary')).toHaveText('查看详情')
  await expect(page.getByRole('link', { name: '查看详情' })).toHaveAttribute('href', '/front/members/1062')
  // 明确成功：没有发过核实请求，也不留下待核实记录。
  expect(api.posts).toEqual([{ name: '顾清言', phone: '13800000001', requestId: expect.stringMatching(UUID) }])
  expect(api.verifies).toEqual([])
  expect(await pendingKeys(page)).toEqual([])

  // 继续建档：回到空表单，电话留空时显式发送 null；下一次提交用新的编号。
  await page.getByRole('button', { name: '继续建档' }).click()
  await expect(page.locator('#member-name')).toHaveValue('')
  await expect(page.locator('#member-phone')).toHaveValue('')
  await expect(page.locator('.btn-primary')).toHaveText('建档')
  await page.locator('#member-name').fill('沈一心')
  await page.getByRole('button', { name: '建档', exact: true }).click()
  await expect(result).toContainText('沈一心的档案已建立，会员编号 1063。')
  expect(api.posts).toHaveLength(2)
  expect(api.posts[1]).toEqual({ name: '沈一心', phone: null, requestId: expect.stringMatching(UUID) })
  expect(api.posts[1]!.requestId).not.toBe(api.posts[0]!.requestId)
  expect(api.verifies).toEqual([])

  // 查看详情进入会员详情页。
  await page.getByRole('link', { name: '查看详情' }).click()
  await expect(page).toHaveURL(/\/front\/members\/1063$/)
  await expect(page.getByRole('heading', { level: 1, name: '会员详情' })).toBeVisible()
})

test('mock：422 字段错误显示在对应输入框下并保留输入，不留下待核实记录；修正后用新编号重新提交成功', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockMembersApi(page, {
    create: (route, index) => index === 0
      ? route.fulfill({ status: 422, json: errorPayload('请求字段格式不正确', 'continue', 'ValidationError', ['phone']) })
      : route.fulfill({ json: { ...MEMBER, name: '顾清言', phone: null } }),
  })
  await openCreate(page)
  await page.locator('#member-name').fill('顾清言')
  await page.locator('#member-phone').fill('abc')
  await page.getByRole('button', { name: '建档', exact: true }).click()
  await expect(page.locator('#member-phone-error')).toHaveText('请求字段格式不正确')
  await expect(page.locator('#member-phone')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#member-phone')).toHaveAttribute('aria-describedby', 'member-phone-error')
  // 帮助文字让位给错误说明；姓名没有错误；表单顶部不重复提示。
  await expect(page.locator('#member-phone-hint')).toHaveCount(0)
  await expect(page.locator('#member-name-error')).toHaveCount(0)
  await expect(page.locator('.notice--err')).toHaveCount(0)
  await expect(page.locator('#member-name')).toHaveValue('顾清言')
  await expect(page.locator('#member-phone')).toHaveValue('abc')
  await expect(page.locator('.btn-primary')).toHaveText('建档')
  expect(await pendingKeys(page)).toEqual([])

  // 修正后重新提交：记录已清除，这次是全新的提交。
  await page.locator('#member-phone').fill('')
  await page.getByRole('button', { name: '建档', exact: true }).click()
  await expect(resultBlock(page)).toBeVisible()
  expect(api.posts).toHaveLength(2)
  expect(api.posts[1]).toEqual({ name: '顾清言', phone: null, requestId: expect.stringMatching(UUID) })
  expect(api.posts[1]!.requestId).not.toBe(api.posts[0]!.requestId)
  expect(api.verifies).toEqual([])
  expect(await pendingKeys(page)).toEqual([])
})

test('mock：POST 返回 503 verify 时自动按同一请求编号核实，查到后进结果面板并清除记录', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockMembersApi(page, {
    create: route => route.fulfill({ status: 503, json: VERIFY_ERROR }),
    verify: route => route.fulfill({ json: MEMBER }),
  })
  await openCreate(page)
  await page.locator('#member-name').fill('顾清言')
  await page.getByRole('button', { name: '建档', exact: true }).click()
  await expect(resultBlock(page)).toContainText('顾清言的档案已建立，会员编号 1062。')
  // 只发了一次 POST，核实用的就是 POST 带的编号。
  expect(api.posts).toHaveLength(1)
  expect(api.verifies).toEqual([`/api/members/by-request/${api.posts[0]!.requestId}`])
  expect(await pendingKeys(page)).toEqual([])
})

test('mock：POST 结果未知且核实 404：停在待核实面板，输入只读、记录保留；「按原内容重试」用同一编号与请求体再提交，成功后清除记录', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockMembersApi(page, {
    create: (route, index) => index === 0 ? route.abort() : route.fulfill({ json: MEMBER }),
  })
  await openCreate(page)
  await page.locator('#member-name').fill('顾清言')
  await page.locator('#member-phone').fill('13800000001')
  await page.getByRole('button', { name: '建档', exact: true }).click()

  const notice = page.locator('.notice--warn')
  await expect(notice.locator('.notice__title')).toHaveText('建档结果待核实')
  await expect(notice).toContainText('查询或重试都使用同一个编号，不会重复建档。')
  await expect(notice).toContainText('刚刚查询过，还没有查到这次提交的结果')
  await expect(page.locator('#member-name')).toHaveValue('顾清言')
  await expect(page.locator('#member-phone')).toHaveValue('13800000001')
  await expect(page.locator('#member-name')).toBeEditable({ editable: false })
  await expect(page.locator('#member-phone')).toBeEditable({ editable: false })
  await expect(page.locator('#member-name-hint')).toHaveText('核实期间这两项不能修改。')
  await expect(page.locator('.btn-primary')).toHaveText('查询建档结果')
  await expect(page.getByRole('button', { name: '按原内容重试' })).toBeVisible()
  await expect(page.getByRole('link', { name: '取消' })).toHaveCount(0)
  expect(api.posts).toHaveLength(1)
  expect(api.verifies).toEqual([`/api/members/by-request/${api.posts[0]!.requestId}`])
  expect(await pendingKeys(page)).toEqual([`gym.pending.3.create_member.${api.posts[0]!.requestId}`])

  // 重试：同一编号、同一请求体；成功后记录清除。
  await page.getByRole('button', { name: '按原内容重试' }).click()
  await expect(resultBlock(page)).toContainText('顾清言的档案已建立，会员编号 1062。')
  expect(api.posts).toHaveLength(2)
  expect(api.posts[1]).toEqual(api.posts[0])
  expect(await pendingKeys(page)).toEqual([])
})

test('mock：结果未知的建档在刷新后仍由横幅提示：列表页顶部显示待核实条，「去处理」回到建档页自动核实，核实成功后横幅消失', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  let verified = false
  const api = await mockMembersApi(page, {
    create: route => route.fulfill({ status: 503, json: VERIFY_ERROR }),
    verify: route => route.fulfill(verified ? { json: MEMBER } : NOT_FOUND),
  })
  await openCreate(page)
  await page.locator('#member-name').fill('顾清言')
  await page.getByRole('button', { name: '建档', exact: true }).click()
  await expect(page.locator('.notice--warn')).toContainText('刚刚查询过')
  // 建档页自己有待核实面板，不再重复显示横幅。
  await expect(page.getByRole('link', { name: '去处理' })).toHaveCount(0)
  const requestId = api.posts[0]!.requestId

  // 刷新后进入列表页：记录还在 sessionStorage，横幅说明是哪笔业务与提交时间，并提供去处理入口。
  await page.goto('/front/members')
  await expect(page.locator('tbody tr')).toHaveCount(2)
  const banner = page.locator('#main-content > .notice--warn')
  await expect(banner).toHaveAttribute('role', 'status')
  await expect(banner).toContainText('建档结果待核实：顾清言，提交于')
  await expect(banner).toContainText(/\d{2}-\d{2} \d{2}:\d{2}/)
  await expect(banner.getByRole('link', { name: '去处理' })).toHaveAttribute('href', CREATE_PATH)
  expect(await pendingKeys(page)).toEqual([`gym.pending.3.create_member.${requestId}`])

  // 390 宽：共享提示条的文字列保底 18em 后，「去处理」链接折到说明文字下方（横幅变高是接受的变化），
  // 链接仍可见、可用、高度不小于触控目标，页面不出现横向滚动。通用布局用例的触控口径开着没有待处理
  // 记录的页面（横幅不渲染），覆盖不到横幅里的链接，这里补上。
  const originalViewport = page.viewportSize()
  await page.setViewportSize({ width: 390, height: 844 })
  const handleLink = banner.getByRole('link', { name: '去处理' })
  await expect(handleLink).toBeVisible()
  await expect(handleLink).toBeEnabled()
  expect((await handleLink.boundingBox())!.height).toBeGreaterThanOrEqual(44)
  const [bannerScrollWidth, bannerClientWidth] = await page.evaluate(() =>
    [document.documentElement.scrollWidth, document.documentElement.clientWidth])
  expect(bannerScrollWidth).toBe(bannerClientWidth)

  // 去处理：建档页接管记录并自动核实，这次查到结果。整个过程中只发过一次 POST。
  verified = true
  await handleLink.click()
  await page.setViewportSize(originalViewport!)
  await expect(page).toHaveURL(new RegExp(`${CREATE_PATH}$`))
  await expect(resultBlock(page)).toContainText('顾清言的档案已建立，会员编号 1062。')
  // 两次核实：提交后的自动核实一次，从横幅回到建档页后一次；都用同一个编号。
  expect(api.verifies).toHaveLength(2)
  expect(api.verifies).toEqual([`/api/members/by-request/${requestId}`, `/api/members/by-request/${requestId}`])
  expect(api.posts).toHaveLength(1)
  expect(await pendingKeys(page)).toEqual([])

  // 记录已清除，回到列表页不再显示横幅。
  await page.getByRole('link', { name: '返回会员列表' }).click()
  await expect(page).toHaveURL(/\/front\/members$/)
  await expect(page.locator('tbody tr')).toHaveCount(2)
  await expect(page.locator('#main-content > .notice--warn')).toHaveCount(0)
})

test('mock：核实返回 409（编号已被其他操作使用）：表单顶部提示重新提交，输入恢复可编辑，记录清除', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockMembersApi(page, {
    create: route => route.fulfill({ status: 503, json: VERIFY_ERROR }),
    verify: route => route.fulfill({ status: 409, json: errorPayload('请求编号已被其他操作使用', 'continue', 'ConflictError') }),
  })
  await openCreate(page)
  await page.locator('#member-name').fill('顾清言')
  await page.getByRole('button', { name: '建档', exact: true }).click()
  const alert = page.locator('form .notice--err')
  await expect(alert).toHaveAttribute('role', 'alert')
  await expect(alert).toHaveText('请求编号已被其他操作使用，请重新提交。')
  await expect(page.locator('.notice--warn')).toHaveCount(0)
  await expect(page.locator('#member-name')).toBeEditable()
  await expect(page.locator('#member-name')).toHaveValue('顾清言')
  await expect(page.locator('#member-name-hint')).toHaveCount(0)
  await expect(page.getByRole('link', { name: '取消', exact: true })).toBeVisible()
  await expect(page.locator('.btn-primary')).toHaveText('建档')
  expect(api.posts).toHaveLength(1)
  expect(await pendingKeys(page)).toEqual([])
})

test('mock：空姓名提交只提示必填、不发请求；表单有内容时离开先弹确认，「继续填写」与 Esc 留在页面，「放弃」才返回列表', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockMembersApi(page)
  await openCreate(page)
  await page.getByRole('button', { name: '建档', exact: true }).click()
  await expect(page.locator('#member-name-error')).toHaveText('请填写姓名。')
  await expect(page.locator('#member-name')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#member-phone-error')).toHaveCount(0)
  expect(api.posts).toEqual([])
  expect(await pendingKeys(page)).toEqual([])

  // 修正错误后表单有了内容：点「返回会员列表」先弹确认对话框，页面不动。
  await page.locator('#member-name').fill('顾清言')
  await expect(page.locator('#member-name-error')).toHaveCount(0)
  await page.getByRole('link', { name: '返回会员列表' }).click()
  const dialog = page.getByRole('dialog', { name: '放弃已填写的内容？' })
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('姓名和联系方式还没有建立档案，返回后需要重新填写。')
  await expect(dialog.getByRole('button', { name: '继续填写' })).toHaveClass(/btn-primary/)
  await expect(dialog.getByRole('button', { name: '放弃' })).toHaveClass(/btn-danger/)
  await expect(page).toHaveURL(new RegExp(`${CREATE_PATH}$`))
  await dialog.getByRole('button', { name: '继续填写' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(page.locator('#member-name')).toHaveValue('顾清言')

  // 「取消」同样触发离开确认；Esc 关闭对话框视为不离开。
  await page.getByRole('link', { name: '取消', exact: true }).click()
  await expect(dialog).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(page).toHaveURL(new RegExp(`${CREATE_PATH}$`))
  await expect(page.locator('#member-name')).toHaveValue('顾清言')

  // 放弃：回到会员列表。
  await page.getByRole('link', { name: '返回会员列表' }).click()
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: '放弃' }).click()
  await expect(page).toHaveURL(/\/front\/members$/)
  await expect(page.locator('tbody tr')).toHaveCount(2)
  await expect(dialog).toHaveCount(0)
})

test('mock：填了姓名后刷新页面：浏览器弹出 beforeunload 确认，选「留在页面」（dismiss）后导航被中止、输入仍是填过的值；清空姓名后刷新不再拦、页面重载', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockMembersApi(page)
  await openCreate(page)
  await page.locator('#member-name').fill('顾清言')

  // 触发刷新并等 beforeunload 对话框；dismiss 表示留在页面，这次导航被浏览器中止。被 beforeunload
  // 中止的导航不会让 Playwright 的 reload 结算，不等它（页面状态由下面的 URL 与输入值断言核对）。
  const dialogPromise = page.waitForEvent('dialog')
  void page.reload().catch(() => {})
  const unloadDialog = await dialogPromise
  expect(unloadDialog.type()).toBe('beforeunload')
  await unloadDialog.dismiss()
  await expect(page).toHaveURL(new RegExp(`${CREATE_PATH}$`))
  await expect(page.locator('#member-name')).toHaveValue('顾清言')
  expect(api.posts).toEqual([])

  // 表单清空后刷新：不再拦，页面直接重载并回到空表单。
  await page.locator('#member-name').fill('')
  await page.reload()
  await expect(page.getByRole('heading', { level: 1, name: '会员建档' })).toBeVisible()
  await expect(page.locator('#member-name')).toHaveValue('')
})

test('mock：管理员从会员管理点「建档」进入建档页，返回与取消都回会员管理；结果未知时记录归属管理员账号', async ({ page }) => {
  await signIn(page, ADMIN)
  const api = await mockMembersApi(page, { create: route => route.fulfill({ status: 503, json: VERIFY_ERROR }) })
  await page.goto('/admin/members')
  await expect(page.getByRole('heading', { level: 1, name: '会员管理' })).toBeVisible()
  await page.locator('.filters .btn-primary').click()
  await expect(page).toHaveURL(new RegExp(`${CREATE_PATH}$`))
  await expect(page.getByRole('heading', { level: 1, name: '会员建档' })).toBeVisible()
  await expect(page.locator('.back')).toHaveAttribute('href', '/admin/members')
  await expect(page.getByRole('link', { name: '取消', exact: true })).toHaveAttribute('href', '/admin/members')

  await page.locator('#member-name').fill('顾清言')
  await page.getByRole('button', { name: '建档', exact: true }).click()
  await expect(page.locator('.notice--warn')).toContainText('建档结果待核实')
  expect(await pendingKeys(page)).toEqual([`gym.pending.4.create_member.${api.posts[0]!.requestId}`])
})
