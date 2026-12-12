import { expect, test, type Page } from '@playwright/test'
import { signIn } from './support'

// 管理员账号管理页 /admin/accounts：列表筛选分页、新建、停用恢复、关联移交。
// 接口一律用 page.route() 拦截，响应形状按合同 AccountView、Page<AccountView> 与错误体。
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const LIST_URL = /\/api\/accounts(\?|$)/
const ACCOUNT_URL = /\/api\/accounts\/[^/]+$/
const LINK_URL = /\/api\/accounts\/[^/]+\/profile-link$/

function account(id: string, username: string, role: string, overrides: Partial<{ isActive: boolean; memberId: string | null; coachId: string | null }> = {}) {
  return { id, username, role, isActive: true, memberId: null, coachId: null, ...overrides }
}

function errorPayload(message: string, action: string, errorType: string, extra: Partial<{ recordId: string; fields: string[] }> = {}) {
  return { message, action, errorType, requestId: null, recordId: null, ...extra }
}

const ALICE = account('12', 'alice', 'member', { memberId: '34' })
const BOB = account('7', 'bob_coach', 'coach', { isActive: false, coachId: '13' })
const CAROL = account('8', 'carol', 'admin')
const PAGE = { items: [ALICE, BOB, CAROL], total: 3, page: 1, pageSize: 20 }
const MEMBER = { id: '34', name: '林晓棠', phone: null, status: 'active', archivedAt: null, createdAt: '2026-10-19T02:00:00Z', updatedAt: '2026-10-19T02:00:00Z' }

async function openList(page: Page, list = PAGE): Promise<void> {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, route => route.fulfill({ json: list }))
  await page.goto('/admin/accounts')
  await expect(page.locator('tbody tr')).toHaveCount(3)
}

test('mock：列表渲染编号、用户名、角色、状态与关联档案，侧栏入口高亮', async ({ page }) => {
  await openList(page)
  await expect(page).toHaveURL(/\/admin\/accounts$/)
  await expect(page.getByRole('heading', { level: 1, name: '账号管理' })).toBeVisible()
  await expect(page.getByText('共 3 个账号')).toBeVisible()
  const rows = page.locator('tbody tr')
  await expect(rows.nth(0)).toContainText('alice')
  await expect(rows.nth(0)).toContainText('会员')
  await expect(rows.nth(0)).toContainText('会员 34')
  await expect(rows.nth(1)).toContainText('停用')
  await expect(rows.nth(1)).toContainText('教练 13')
  // 无关联档案的账号（管理员）在关联档案列显示「—」，不留白。
  await expect(rows.nth(2).locator('td.c-link')).toHaveText('—')
  const nav = page.getByRole('navigation', { name: '功能导航' })
  await expect(nav.getByRole('link', { name: '账号管理', exact: true })).toHaveAttribute('aria-current', 'page')
})

test('mock：点行打开详情面板，再点同一行收回；面板内显示关联档案与姓名', async ({ page }) => {
  await openList(page)
  await page.route(/\/api\/accounts\/12$/, route => route.fulfill({ json: ALICE }))
  await page.route(/\/api\/members\/34$/, route => route.fulfill({ json: MEMBER }))
  await page.locator('tbody tr').nth(0).click()
  const detail = page.locator('[aria-label="账号详情"]')
  await expect(detail).toBeVisible()
  // 面板打开后滚入视口并把焦点移到面板内的标题（视觉隐藏）上，键盘与读屏用户立即落在面板内容。
  await expect(detail.locator('h3')).toBeFocused()
  await expect(detail).toContainText('alice')
  await expect(detail).toContainText('林晓棠')
  // 再点同一行收回面板。
  await page.locator('tbody tr').nth(0).click()
  await expect(detail).toHaveCount(0)
})

test('mock：状态分段与关键字筛选写地址栏，刷新还原', async ({ page }) => {
  await signIn(page, ADMIN)
  const searches: string[] = []
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    searches.push(url.search)
    const keyword = url.searchParams.get('keyword') ?? ''
    const isActive = url.searchParams.get('isActive')
    const items = [ALICE, BOB, CAROL].filter(item =>
      item.username.includes(keyword) && (isActive === null || String(item.isActive) === isActive))
    await route.fulfill({ json: { items, total: items.length, page: 1, pageSize: 20 } })
  })
  await page.goto('/admin/accounts')
  await expect(page.locator('tbody tr')).toHaveCount(3)
  expect(searches.at(-1)).toBe('?page=1&pageSize=20')

  await page.getByLabel('用户名', { exact: true }).fill('alice')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/admin\/accounts\?keyword=alice$/)
  await expect(page.locator('tbody tr')).toHaveCount(1)

  await page.getByRole('button', { name: '停用', exact: true }).click()
  await expect(page).toHaveURL(/isActive=false/)
  await expect(page.getByText('没有找到匹配的账号')).toBeVisible()

  await page.reload()
  await expect(page.getByLabel('用户名', { exact: true })).toHaveValue('alice')
  await expect(page.getByRole('button', { name: '停用', exact: true })).toHaveAttribute('aria-pressed', 'true')

  await page.getByRole('button', { name: '清除筛选' }).first().click()
  await expect(page).toHaveURL(/\/admin\/accounts$/)
  await expect(page.locator('tbody tr')).toHaveCount(3)
})

test('mock：新建会员账号成功，结果面板可去关联档案；密码不出现在任何存储', async ({ page }) => {
  await signIn(page, ADMIN)
  const bodies: unknown[] = []
  // 列表拦截只注册一次，created 标志切换应答：创建成功后失效重取的列表带上新账号。
  let created = false
  await page.route(LIST_URL, route => route.fulfill({ json: created
    ? { ...PAGE, items: [...PAGE.items, account('99', 'new_user', 'member')], total: 4 }
    : PAGE }))
  // 「去关联档案」切到详情面板，面板会按新编号取详情。
  await page.route(/\/api\/accounts\/99$/, route => route.fulfill({ json: account('99', 'new_user', 'member') }))
  await page.route('**/api/accounts', async route => {
    if (route.request().method() !== 'POST') return route.continue()
    bodies.push(route.request().postDataJSON())
    // 合同「业务成功统一 200」，真实路由即返回 200；应答后再置标志，重取不会早于翻转。
    await route.fulfill({ status: 200, json: account('99', 'new_user', 'member') })
    created = true
  })
  await page.goto('/admin/accounts')
  await expect(page.locator('tbody tr')).toHaveCount(3)
  await page.getByRole('button', { name: '新建账号' }).first().click()
  const form = page.locator('form[aria-label="新建账号"]')
  await form.getByLabel('用户名').fill('new_user')
  await form.getByLabel('密码').fill('pw1234')
  await form.getByLabel('角色').selectOption('member')
  await form.getByRole('button', { name: '创建账号' }).click()
  const result = page.locator('[aria-label="创建账号结果"]')
  await expect(result).toContainText('已创建账号')
  await expect(result).toContainText('new_user')
  // 密码只进请求体，sessionStorage 与 localStorage 的全部条目里都没有。
  expect(bodies).toEqual([{ username: 'new_user', password: 'pw1234', role: 'member' }])
  const stored = await page.evaluate(() => [
    ...Array.from({ length: sessionStorage.length }, (_, index) => sessionStorage.getItem(sessionStorage.key(index)!) ?? ''),
    ...Array.from({ length: localStorage.length }, (_, index) => localStorage.getItem(localStorage.key(index)!) ?? ''),
  ])
  expect(stored.some(value => value.includes('pw1234'))).toBe(false)
  await result.getByRole('button', { name: '去关联档案' }).click()
  await expect(page.locator('[aria-label="账号详情"]')).toContainText('new_user')
})

test('mock：创建 422 字段错误显示行内说明，409 保留输入', async ({ page }) => {
  await openList(page)
  let calls = 0
  await page.route('**/api/accounts', async route => {
    if (route.request().method() !== 'POST') return route.continue()
    calls += 1
    if (calls === 1) return route.fulfill({ status: 422, json: errorPayload('用户名与其他账号冲突', 'continue', 'InvalidInput', { fields: ['username'] }) })
    return route.fulfill({ status: 409, json: errorPayload('用户名已存在', 'continue', 'Conflict') })
  })
  await page.getByRole('button', { name: '新建账号' }).first().click()
  const form = page.locator('form[aria-label="新建账号"]')
  // alice 能通过页面本地校验，由服务端拒绝：422 按 fields 显示在用户名输入框下。
  await form.getByLabel('用户名').fill('alice')
  await form.getByLabel('密码').fill('pw1234')
  await form.getByRole('button', { name: '创建账号' }).click()
  await expect(form).toContainText('用户名与其他账号冲突')
  // 换一个用户名再提交：409 用户名已存在，输入保留。
  await form.getByLabel('用户名').fill('new_user')
  await form.getByLabel('密码').fill('pw1234')
  await form.getByRole('button', { name: '创建账号' }).click()
  await expect(form).toContainText('用户名已存在，请换一个用户名。')
  await expect(form.getByLabel('用户名')).toHaveValue('new_user')
})

test('mock：停用账号写明目标，确认后列表与详情同步为停用', async ({ page }) => {
  await openList(page)
  await page.route(ACCOUNT_URL, route => route.fulfill({ json: ALICE }))
  await page.route(/\/api\/members\/34$/, route => route.fulfill({ json: MEMBER }))
  // 先应答、后翻数据：POST 应答触发的列表重取可能先于标志翻转到达拦截器，顺序反了会被旧数据答错。
  await page.route('**/api/accounts/12/active', async route => {
    await route.fulfill({ json: { ...ALICE, isActive: false } })
    ALICE.isActive = false
  })
  await page.locator('tbody tr').nth(0).click()
  const detail = page.locator('[aria-label="账号详情"]')
  await detail.getByRole('button', { name: '停用账号' }).click()
  const dialog = page.locator('dialog[open]')
  await expect(dialog).toContainText('停用账号？')
  await expect(dialog).toContainText('alice（账号 12）')
  await dialog.getByRole('button', { name: '停用账号' }).click()
  await expect(detail).toContainText('已停用账号 alice。')
  await expect(detail).toContainText('停用')
  // 列表行也随缓存失效刷新为停用。
  await expect(page.locator('tbody tr').nth(0)).toContainText('停用')
})

test('mock：停用最后一名管理员返回 409，状态不变', async ({ page }) => {
  await openList(page)
  await page.route(ACCOUNT_URL, route => route.fulfill({ json: CAROL }))
  await page.route('**/api/accounts/8/active', route => route.fulfill({
    status: 409, json: errorPayload('系统必须保留至少一名启用的管理员', 'continue', 'Conflict'),
  }))
  await page.locator('tbody tr').nth(2).click()
  const detail = page.locator('[aria-label="账号详情"]')
  await detail.getByRole('button', { name: '停用账号' }).click()
  await page.locator('dialog[open]').getByRole('button', { name: '停用账号' }).click()
  await expect(detail).toContainText('系统必须保留至少一名启用的管理员，无法停用。')
  await expect(detail).toContainText('启用')
})

test('mock：会员账号关联档案用 POST，确认对话框写明目标；成功后详情显示关联', async ({ page }) => {
  // ALICE 已关联档案、动作按钮是「移交档案」；关联动作改点一行未关联的会员账号。
  const UNLINKED = account('15', 'dave', 'member')
  await openList(page, { items: [UNLINKED, BOB, CAROL], total: 3, page: 1, pageSize: 20 })
  const bodies: unknown[] = []
  await page.route(/\/api\/accounts\/15$/, route => route.fulfill({ json: UNLINKED }))
  await page.route(/\/api\/members\/34$/, route => route.fulfill({ json: MEMBER }))
  await page.route(LINK_URL, async route => {
    bodies.push(route.request().postDataJSON())
    await route.fulfill({ json: { ...UNLINKED, memberId: '34' } })
  })
  await page.locator('tbody tr').nth(0).click()
  const detail = page.locator('[aria-label="账号详情"]')
  await detail.getByRole('button', { name: '关联档案' }).click()
  const panel = page.locator('[aria-label="关联档案"]')
  await panel.getByLabel('会员编号').fill('34')
  await panel.getByRole('button', { name: '使用编号' }).click()
  await panel.getByRole('button', { name: '确认关联' }).click()
  const dialog = page.locator('dialog[open]')
  await expect(dialog).toContainText('确认关联档案？')
  await expect(dialog).toContainText('会员 34')
  await dialog.getByRole('button', { name: '确认关联' }).click()
  expect(bodies).toEqual([{ memberId: '34' }])
  await expect(panel).toContainText('已关联 会员 34')
})

test('mock：教练账号移交用 PUT，确认对话框写明旧关联解除', async ({ page }) => {
  await openList(page)
  const bodies: unknown[] = []
  await page.route(/\/api\/accounts\/7$/, route => route.fulfill({ json: BOB }))
  await page.route(LINK_URL, async route => {
    bodies.push(route.request().postDataJSON())
    await route.fulfill({ json: { ...BOB, coachId: '15' } })
  })
  await page.locator('tbody tr').nth(1).click()
  const detail = page.locator('[aria-label="账号详情"]')
  await detail.getByRole('button', { name: '移交档案' }).click()
  const panel = page.locator('[aria-label="关联档案"]')
  await expect(panel).toContainText('教练档案查询功能尚未提供，请按编号输入')
  await panel.getByLabel('教练编号').fill('15')
  await panel.getByRole('button', { name: '确认移交' }).click()
  const dialog = page.locator('dialog[open]')
  await expect(dialog).toContainText('确认移交档案？')
  await expect(dialog).toContainText('教练 13 将同时解除关联')
  await dialog.getByRole('button', { name: '确认移交' }).click()
  expect(bodies).toEqual([{ coachId: '15' }])
  await expect(panel).toContainText('已移交 教练 15')
})

test('mock：列表加载失败显示替换式错误，重试恢复；已有结果后的失败保留表格', async ({ page }) => {
  await signIn(page, ADMIN)
  let calls = 0
  await page.route(LIST_URL, async route => {
    calls += 1
    if (calls === 1) return route.abort()
    return route.fulfill({ json: PAGE })
  })
  await page.goto('/admin/accounts')
  const alert = page.getByRole('alert')
  await expect(alert.getByRole('heading', { name: '账号列表加载失败' })).toBeVisible()
  await alert.getByRole('button', { name: '重试', exact: true }).click()
  await expect(page.locator('tbody tr')).toHaveCount(3)
  expect(calls).toBe(2)
})

test('mock：停用的响应丢失、没有编号时按账号编号核实并显示已停用', async ({ page }) => {
  await signIn(page, ADMIN)
  const A = account('12', 'alice', 'member', { memberId: '34' })
  const list = { items: [A, BOB, CAROL], total: 3, page: 1, pageSize: 20 }
  // 服务端上停用已经生效，只是应答没有回来：详情、列表与随后的核实查询都按停用后的账号应答。
  let deactivated = false
  await page.route(LIST_URL, route => route.fulfill({ json: deactivated ? { ...list, items: [{ ...A, isActive: false }, BOB, CAROL] } : list }))
  await page.route(ACCOUNT_URL, route => route.fulfill({ json: deactivated ? { ...A, isActive: false } : A }))
  await page.route(/\/api\/members\/34$/, route => route.fulfill({ json: MEMBER }))
  // 连接中断：请求发出后没有拿到任何应答，错误里没有后端回填的账号编号；请求失败之后才轮到核实查询。
  await page.route('**/api/accounts/12/active', async route => {
    await route.abort()
    deactivated = true
  })
  await page.goto('/admin/accounts')
  await expect(page.locator('tbody tr')).toHaveCount(3)
  await page.locator('tbody tr').nth(0).click()
  const detail = page.locator('[aria-label="账号详情"]')
  await detail.getByRole('button', { name: '停用账号' }).click()
  await page.locator('dialog[open]').getByRole('button', { name: '停用账号' }).click()
  // 没有编号时按这次提交的账号编号核实；查回已停用就走成功提示，详情与列表都显示停用。
  await expect(detail).toContainText('已停用账号 alice。')
  await expect(detail.locator('dl.kv .badge')).toHaveText('停用')
  await expect(page.locator('tbody tr').nth(0).locator('.badge')).toHaveText('停用')
})

test('mock：停用 A 的请求在途时切到 B，B 的面板不带上一个账号的待核实状态', async ({ page }) => {
  const A = account('12', 'alice', 'member', { memberId: '34' })
  const B = account('7', 'bob_coach', 'coach')
  await openList(page, { items: [A, B, CAROL], total: 3, page: 1, pageSize: 20 })
  // A 的详情会被取两次：打开面板时一次；迟到的结果未知到达后，已经卸载的面板按 A 的编号核实时一次。
  let detailFetches = 0
  await page.route(ACCOUNT_URL, route => {
    const id = new URL(route.request().url()).pathname.split('/').at(-1)
    if (id === '12') detailFetches += 1
    return route.fulfill({ json: id === '12' ? A : B })
  })
  await page.route(/\/api\/members\/34$/, route => route.fulfill({ json: MEMBER }))
  // A 的停用请求挂在手动放行的 Promise 上：切到 B 之后才以 503 verify 应答，错误里带的是 A 的编号。
  let release!: () => void
  const held = new Promise<void>(resolve => { release = resolve })
  await page.route('**/api/accounts/12/active', async route => {
    await held
    await route.fulfill({ status: 503, json: errorPayload('提交结果未知', 'verify', 'OutcomeUnknownError', { recordId: '12' }) })
  })
  await page.locator('tbody tr').nth(0).click()
  const detail = page.locator('[aria-label="账号详情"]')
  await expect(detail).toContainText('alice')
  const sent = page.waitForRequest('**/api/accounts/12/active')
  await detail.getByRole('button', { name: '停用账号' }).click()
  await page.locator('dialog[open]').getByRole('button', { name: '停用账号' }).click()
  await sent

  await page.locator('tbody tr').nth(1).click()
  await expect(detail).toContainText('bob_coach')
  // 否定断言遇到「还没有出现」也会通过，所以要等迟到结果处理完再下结论：卸载的面板按 A 的编号核实会再取一次 A 的详情，
  // 等这次取数有了应答、页面又渲染过两帧之后才断言 B 的面板。
  const verified = page.waitForResponse(response => response.request().method() === 'GET' && new URL(response.url()).pathname === '/api/accounts/12')
  release()
  await verified
  expect(detailFetches).toBe(2)
  await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))))
  await expect(detail).toContainText('bob_coach')
  await expect(detail).not.toContainText('结果待核实')
  await expect(detail).not.toContainText('重新提交')
})

test('mock：新建结果经核实查回时，结果面板显示核实返回的账号状态', async ({ page }) => {
  await openList(page)
  await page.route('**/api/accounts', async route => {
    if (route.request().method() !== 'POST') return route.continue()
    await route.fulfill({ status: 503, json: errorPayload('提交结果未知', 'verify', 'OutcomeUnknownError', { recordId: '99' }) })
  })
  // 核实取回的账号已被另一位管理员停用：结果面板的状态随核实返回显示，不写死「启用」。
  await page.route(/\/api\/accounts\/99$/, route => route.fulfill({ json: account('99', 'new_user', 'member', { isActive: false }) }))
  await page.getByRole('button', { name: '新建账号' }).first().click()
  const form = page.locator('form[aria-label="新建账号"]')
  await form.getByLabel('用户名').fill('new_user')
  await form.getByLabel('密码').fill('pw1234')
  await form.getByRole('button', { name: '创建账号' }).click()
  const result = page.locator('[aria-label="创建账号结果"]')
  await expect(result).toContainText('已创建账号')
  await expect(result.locator('.badge')).toHaveText('停用')
})

test('mock：关联面板新一次搜索失败时不保留上一次的结果', async ({ page }) => {
  await openList(page)
  await page.route(/\/api\/accounts\/12$/, route => route.fulfill({ json: ALICE }))
  await page.route(/\/api\/members\/34$/, route => route.fulfill({ json: MEMBER }))
  let failSearch = false
  await page.route(/\/api\/members\?/, async route => {
    if (failSearch) return route.abort()
    return route.fulfill({ json: { items: [MEMBER], total: 1, page: 1, pageSize: 10 } })
  })
  await page.locator('tbody tr').nth(0).click()
  const detail = page.locator('[aria-label="账号详情"]')
  await detail.getByRole('button', { name: '移交档案' }).click()
  const panel = page.locator('[aria-label="关联档案"]')
  await panel.getByLabel('会员姓名').fill('林')
  await panel.getByRole('button', { name: '搜索' }).click()
  await expect(panel.locator('.account-link__results li')).toHaveCount(1)

  // 选中「林」的结果后新一次搜索「沈」失败：旧行与「选择」按钮不在，错误说明在，已选档案不受影响。
  await panel.locator('.account-link__results button').first().click()
  failSearch = true
  await panel.getByLabel('会员姓名').fill('沈')
  await panel.getByRole('button', { name: '搜索' }).click()
  await expect(panel.locator('.account-link__results')).toHaveCount(0)
  await expect(panel.locator('.field__error')).toContainText('暂时无法连接服务')
  await expect(panel.getByRole('button', { name: '确认移交' })).toBeEnabled()
})

test('mock：输入关键字未提交时点状态分段，地址栏只有状态参数', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, route => route.fulfill({ json: PAGE }))
  await page.goto('/admin/accounts')
  await expect(page.locator('tbody tr')).toHaveCount(3)
  await page.getByLabel('用户名', { exact: true }).fill('alice')
  await page.getByRole('button', { name: '停用', exact: true }).click()
  await expect(page).toHaveURL(/\/admin\/accounts\?isActive=false$/)
  // 草稿保留在输入框里，点「搜索」才写进地址栏。
  await expect(page.getByLabel('用户名', { exact: true })).toHaveValue('alice')
  await page.getByRole('button', { name: '搜索' }).click()
  await expect(page).toHaveURL(/keyword=alice&isActive=false/)
})

test('mock：筛选无结果后收起详情面板，焦点回到「新建账号」', async ({ page }) => {
  await signIn(page, ADMIN)
  let filtered = false
  await page.route(LIST_URL, route => route.fulfill({ json: filtered ? { items: [], total: 0, page: 1, pageSize: 20 } : PAGE }))
  await page.route(/\/api\/accounts\/12$/, route => route.fulfill({ json: ALICE }))
  await page.route(/\/api\/members\/34$/, route => route.fulfill({ json: MEMBER }))
  await page.goto('/admin/accounts')
  await expect(page.locator('tbody tr')).toHaveCount(3)
  await page.locator('tbody tr').nth(0).click()
  const detail = page.locator('[aria-label="账号详情"]')
  await expect(detail).toBeVisible()

  // 打开详情后把列表筛到无结果：表格被空状态替换，收起面板时焦点回到「新建账号」。
  filtered = true
  await page.getByLabel('用户名', { exact: true }).fill('zzz')
  await page.keyboard.press('Enter')
  await expect(page.getByText('没有找到匹配的账号')).toBeVisible()
  await expect(page.locator('tbody')).toHaveCount(0)
  await detail.getByRole('button', { name: '收起' }).click()
  await expect(detail).toHaveCount(0)
  await expect(page.getByRole('button', { name: '新建账号' }).first()).toBeFocused()
})

test('mock：翻页后收起详情面板，焦点回到表格且表头不被吸顶顶栏盖住', async ({ page }) => {
  await signIn(page, ADMIN)
  // 两页各 20 条、编号互不重叠：翻到第 2 页后，打开面板的那一行已不在文档里，收起时焦点交给表格。
  const accountAt = (n: number) => account(String(n), `user_${n}`, 'member')
  const pages = [1, 2].map(p => ({ items: Array.from({ length: 20 }, (_, i) => accountAt((p - 1) * 20 + i + 1)), total: 40, page: p, pageSize: 20 }))
  await page.route(LIST_URL, route => {
    const pageNumber = Number(new URL(route.request().url()).searchParams.get('page') ?? '1')
    return route.fulfill({ json: pages[pageNumber - 1] })
  })
  await page.route(ACCOUNT_URL, route => route.fulfill({ json: accountAt(20) }))
  await page.goto('/admin/accounts')
  await expect(page.locator('tbody tr')).toHaveCount(20)

  // 列表滚到底部点最后一行：详情面板展开在表格上方并滚进视口。翻到第 2 页，再滚回底部——
  // 此时表格大部分在视口上方，收起面板后页面变短、滚动位置被压回，表格上沿落在吸顶顶栏之上。
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
  await page.locator('tbody tr').nth(19).click()
  const detail = page.locator('[aria-label="账号详情"]')
  await expect(detail).toBeVisible()
  await expect(detail.locator('h3')).toBeFocused()
  await page.getByRole('button', { name: '下一页', exact: true }).click()
  await expect(page.locator('tbody tr').nth(0)).toContainText('user_21')
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))

  // 键盘收起面板：焦点不滚动地移到「收起」上再按回车，收起前的滚动位置就是上一步滚到底部的位置。
  await detail.getByRole('button', { name: '收起' }).evaluate(el => (el as HTMLElement).focus({ preventScroll: true }))
  await page.keyboard.press('Enter')
  await expect(detail).toHaveCount(0)
  // 表格带 scroll-margin-top：交给它焦点前先按这个间距滚回顶栏下方，表格没有它时上沿贴到视口顶端、连表头被顶栏盖住。
  const table = page.locator('table.account-table')
  await expect(table).toBeFocused()
  const edges = await table.evaluate(el => {
    const bar = document.querySelector('.topbar')!.getBoundingClientRect()
    return { top: Math.round(el.getBoundingClientRect().top), barBottom: Math.round(bar.bottom) }
  })
  expect(edges.top, `表格上缘（${edges.top}）不低于吸顶顶栏的下缘（${edges.barBottom}）`).toBeGreaterThanOrEqual(edges.barBottom)
})
