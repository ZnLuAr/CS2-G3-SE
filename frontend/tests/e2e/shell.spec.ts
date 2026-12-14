import { expect, test, type Page } from '@playwright/test'
import { signIn } from './support'

test('登录页提供账号密码输入和可访问名称', async ({ page }) => {
  await page.goto('/login')
  await expect(page.getByRole('heading', { name: '登录账号' })).toBeVisible()
  await expect(page.getByLabel('账号', { exact: true })).toHaveAttribute('autocomplete', 'username')
  await expect(page.getByLabel('密码', { exact: true })).toHaveAttribute('type', 'password')
})

test('404页面能返回登录入口', async ({ page }) => {
  await page.goto('/missing-page')
  // 未登录时没有外壳，标题只给读屏软件（sr-only 的 h1），视觉上由状态卡的 h2 承担。
  await expect(page.locator('h1')).toHaveText('页面不存在')
  await expect(page.getByRole('heading', { level: 2, name: '页面不存在' })).toBeVisible()
  await page.getByRole('link', { name: '返回首页' }).click()
  await expect(page).toHaveURL('/login')
})

test('mock：认证、刷新复核、越权导航和退出清理', async ({ page }) => {
  const actor = { accountId: '9007199254740993', role: 'member', memberId: '9223372036854775807', coachId: null }
  let verified = false
  await page.route('**/api/auth/login', async route => {
    const body = route.request().postDataJSON()
    expect(body).toEqual({ username: 'member_7', password: 'Pass_123' })
    await route.fulfill({ json: { accessToken: 'mock-token', tokenType: 'bearer', expiresAt: '2099-01-01T00:00:00Z', actor } })
  })
  await page.route('**/api/auth/me', async route => {
    expect(route.request().headers().authorization).toBe('Bearer mock-token')
    verified = true
    await route.fulfill({ json: actor })
  })
  await page.route('**/api/auth/logout', route => route.fulfill({ json: { loggedOut: true } }))
  // 「我的资料」现在渲染会员详情页，会按账号关联的 memberId 请求 /api/members/{id}，这里拦下并返回本人档案。
  await page.route(/\/api\/members\//, route => route.fulfill({ json: {
    id: actor.memberId, name: '测试会员', phone: null, status: 'active', archivedAt: null,
    createdAt: '2026-10-19T02:00:00Z', updatedAt: '2026-10-19T02:00:00Z',
  } }))
  // 登录后落在课程安排页，会请求 /api/sessions，拦下并返回合同形状的空页（走「现在没有可约的课次」空态）。
  await page.route(/\/api\/sessions(\?|$)/, route => route.fulfill({ json: {
    items: [], total: 0, page: 1, pageSize: 20,
  } }))
  await page.goto('/login')
  await page.getByLabel('账号', { exact: true }).fill('Member_7')
  await page.getByLabel('密码', { exact: true }).fill('Pass_123')
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page).toHaveURL('/sessions')
  await expect(page.getByRole('heading', { name: '课程安排' })).toBeVisible()
  await expect(page.getByRole('heading', { level: 2, name: '现在没有可约的课次' })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: '课程安排' })).toBeVisible()
  expect(verified).toBe(true)
  await expect(page.getByRole('banner').getByText('会员', { exact: true })).toBeVisible()
  await expect(page.getByText('账号 9007199254740993', { exact: true })).toBeVisible()
  await page.getByRole('link', { name: '我的资料', exact: true }).click()
  await expect(page).toHaveURL('/profile')
  await expect(page.getByRole('heading', { name: '我的资料' })).toBeVisible()
  await expect(page.locator('.member-card__name')).toHaveText('测试会员')
  await page.getByRole('link', { name: '我的订单', exact: true }).click()
  await expect(page).toHaveURL('/orders')
  await expect(page.getByRole('heading', { name: '我的订单' })).toBeVisible()
  await page.goto('/admin/accounts')
  // 已登录时状态页走外壳：顶栏 h1 是页面标题，状态卡里是同名的 h2。
  await expect(page.getByRole('heading', { level: 1, name: '无权访问' })).toBeVisible()
  await expect(page.getByRole('heading', { level: 2, name: '无权访问' })).toBeVisible()
  await page.getByRole('button', { name: '退出登录' }).click()
  await expect(page).toHaveURL('/login')
  expect(await page.evaluate(() => sessionStorage.getItem('gym.session'))).toBeNull()
})

test('mock：401身份失效清除凭据并返回登录页', async ({ page }) => {
  await page.addInitScript(() => {
    sessionStorage.setItem('gym.session', JSON.stringify({ accessToken: 'expired-token', expiresAt: '2099-01-01T00:00:00Z' }))
  })
  await page.route('**/api/auth/me', route => route.fulfill({
    status: 401,
    json: { message: '登录已失效', action: 'login', errorType: 'AuthenticationError', requestId: null, recordId: null },
  }))
  await page.goto('/sessions')
  await expect(page).toHaveURL('/login')
  expect(await page.evaluate(() => sessionStorage.getItem('gym.session'))).toBeNull()
})

test('mock：退出返回exit时清理身份并保留服务不可用反馈', async ({ page }) => {
  await page.addInitScript(() => {
    sessionStorage.setItem('gym.session', JSON.stringify({ accessToken: 'mock-token', expiresAt: '2099-01-01T00:00:00Z' }))
  })
  await page.route('**/api/auth/me', route => route.fulfill({
    json: { accountId: '7', role: 'member', memberId: '12', coachId: null },
  }))
  await page.route('**/api/auth/logout', route => route.fulfill({
    status: 503,
    json: { message: '服务正在恢复，请稍后重试。', action: 'exit', errorType: 'StorageError', requestId: null, recordId: null },
  }))
  // 打开的 /sessions 是课表页，会请求 /api/sessions，拦下返回空页，避免真实请求打到本机代理。
  await page.route(/\/api\/sessions(\?|$)/, route => route.fulfill({ json: {
    items: [], total: 0, page: 1, pageSize: 20,
  } }))
  await page.goto('/sessions')
  await page.getByRole('button', { name: '退出登录' }).click()
  await expect(page).toHaveURL('/service-unavailable')
  // 退出时身份已清理，这页没有外壳：h1 只给读屏软件。
  await expect(page.locator('h1')).toHaveText('服务暂时不可用')
  await expect(page.getByRole('heading', { level: 2, name: '服务暂时不可用' })).toBeVisible()
  await expect(page.getByText('服务正在恢复，请稍后重试。')).toBeVisible()
  expect(await page.evaluate(() => sessionStorage.getItem('gym.session'))).toBeNull()
})

test('mock：窄屏抽屉打开期间背景不可聚焦，Tab 与 Shift+Tab 只在抽屉内循环', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await signIn(page, { accountId: '1', role: 'receptionist', memberId: null, coachId: null })
  const created = '2026-10-19T02:00:00Z'
  await page.route(/\/api\/members(\?|$)/, route => route.fulfill({
    json: { items: [{ id: '12', name: 'Alice', phone: '18212340014', status: 'active', archivedAt: null, createdAt: created, updatedAt: created }], total: 1, page: 1, pageSize: 20 },
  }))
  await page.goto('/front/members')
  await expect(page.locator('tbody tr')).toHaveCount(1)

  const menu = page.locator('#menu-button')
  const main = page.locator('.app__main')
  const links = page.locator('#app-sidebar a[href]')
  const count = await links.count()
  expect(count).toBeGreaterThan(1)
  expect(await main.evaluate(element => element.hasAttribute('inert'))).toBe(false)

  await menu.click()
  await expect(links.nth(1)).toBeFocused()
  expect(await main.evaluate(element => element.hasAttribute('inert'))).toBe(true)
  // 背景里的退出按钮即使被脚本调用 focus() 也拿不到焦点，焦点仍留在抽屉里。
  await page.locator('.topbar .btn').evaluate(element => (element as HTMLElement).focus())
  expect(await page.evaluate(() => document.activeElement?.closest('#app-sidebar') !== null)).toBe(true)
  expect(await page.evaluate(() => document.activeElement?.textContent?.trim())).toBe('会员资料')

  // Shift+Tab 从第一个导航项退到品牌链接，再退一次绕到最后一个；Tab 从最后一个绕回品牌链接。
  await page.keyboard.press('Shift+Tab')
  await expect(links.first()).toBeFocused()
  await page.keyboard.press('Shift+Tab')
  await expect(links.last()).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(links.first()).toBeFocused()

  await page.keyboard.press('Escape')
  await expect(menu).toBeFocused()
  expect(await main.evaluate(element => element.hasAttribute('inert'))).toBe(false)
})

test('mock：抽屉打开期间弹出离开确认对话框时，Esc 只关对话框、抽屉不动，再按 Esc 才关抽屉', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await signIn(page, { accountId: '1', role: 'receptionist', memberId: null, coachId: null })
  const created = '2026-10-19T02:00:00Z'
  await page.route(/\/api\/members(\?|$)/, route => route.fulfill({
    json: { items: [{ id: '12', name: 'Alice', phone: '18212340014', status: 'active', archivedAt: null, createdAt: created, updatedAt: created }], total: 1, page: 1, pageSize: 20 },
  }))
  // 建档页填了内容后离开会弹「放弃已填写的内容？」确认对话框（原生 <dialog> 的模态模式）。
  await page.goto('/front/members/new')
  await page.locator('#member-name').fill('林晓棠')

  const menu = page.locator('#menu-button')
  const main = page.locator('.app__main')
  const app = page.locator('.app')
  const isOpen = () => app.evaluate(element => element.classList.contains('is-open'))
  const isInert = () => main.evaluate(element => element.hasAttribute('inert'))
  const link = page.locator('#app-sidebar a[href]').nth(1)

  // 抽屉打开后点一条离开建档页的侧栏链接：离开确认对话框弹出，路由没变，抽屉还开着。
  await menu.click()
  expect(await isInert()).toBe(true)
  await link.click()
  const dialog = page.getByRole('dialog', { name: '放弃已填写的内容？' })
  await expect(dialog).toBeVisible()
  expect(await isOpen()).toBe(true)

  // 第一次 Esc 只关对话框：焦点回到点开它的那条侧栏链接，抽屉与主区 inert 都不动。
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  expect(await isOpen(), '对话框关闭后抽屉仍打开').toBe(true)
  expect(await isInert(), '对话框关闭后主区仍 inert').toBe(true)
  expect(await page.evaluate(() => document.activeElement === document.body), '焦点不在 BODY').toBe(false)
  await expect(link).toBeFocused()

  // 对话框不在时原行为不变：再按一次 Esc 关抽屉，焦点还给菜单按钮。
  await page.keyboard.press('Escape')
  await expect(menu).toBeFocused()
  expect(await isInert()).toBe(false)
  expect(await isOpen()).toBe(false)
})

// 会员列表页通用准备：写登录态、拦会员列表返回 20 条（390/320 宽下足够产生页面滚动）。
async function openMembers(page: Page, options: { width?: number; accountId?: string; role?: string } = {}) {
  const { width = 390, accountId = '3', role = 'receptionist' } = options
  await page.setViewportSize({ width, height: 844 })
  await signIn(page, { accountId, role, memberId: null, coachId: null })
  const created = '2026-10-19T02:00:00Z'
  await page.route(/\/api\/members(\?|$)/, route => route.fulfill({
    json: { items: Array.from({ length: 20 }, (_, i) => ({ id: String(i + 1), name: `会员${i + 1}`, phone: null, status: 'active', archivedAt: null, createdAt: created, updatedAt: created })), total: 20, page: 1, pageSize: 20 },
  }))
  await page.goto('/front/members')
  await expect(page.locator('tbody tr')).toHaveCount(20)
}

// 「跳转到内容」激活的公共步骤：滚下去后 Tab 到跳转链接，回车让主区落点获焦。
async function jumpToContent(page: Page) {
  await page.evaluate(() => window.scrollTo(0, 600))
  await page.keyboard.press('Tab')
  await expect(page.locator('.skip')).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('#main-content')).toBeFocused()
}

// 角色徽章文字的行盒数：Range 取行盒后按顶边去重；文字折行时是 2 个，单行时是 1 个。
function roleLineCount(page: Page) {
  return page.locator('.who .role').evaluate(element => {
    const range = document.createRange()
    range.selectNodeContents(element)
    const tops = new Set<number>()
    for (const rect of Array.from(range.getClientRects())) {
      if (rect.height > 0) tops.add(Math.round(rect.top))
    }
    return tops.size
  })
}

// 第二行的受控行为：三项都落在顶栏盒内（左右缘都在内）、盒子纵横都不溢出、账号由省略号截断、徽章文字单行。
async function expectSecondRowContained(page: Page) {
  const topbar = page.locator('.topbar')
  const overflow = await topbar.evaluate(element => ({
    v: element.scrollHeight - element.clientHeight,
    h: element.scrollWidth - element.clientWidth,
  }))
  expect(overflow.v).toBeLessThanOrEqual(1)
  expect(overflow.h).toBeLessThanOrEqual(1)
  // 左缘单独查：第二行靠右对齐（justify-content: flex-end），溢出会从顶栏左侧超出且不计入
  // scrollWidth，纵横溢出与右缘断言抓不到这个方向；本分支修的正是左侧溢出。
  const inside = await page.evaluate(() => {
    // 与下面几何量测同源：视口宽读布局视口 documentElement.clientWidth，不用含滚动条的 window.innerWidth。
    const width = document.documentElement.clientWidth
    const bar = document.querySelector('.topbar')!
    const box = bar.getBoundingClientRect()
    const style = getComputedStyle(bar)
    // 内容盒左缘：边框盒左缘加左边框宽与左内边距。
    const contentLeft = box.left + parseFloat(style.borderLeftWidth) + parseFloat(style.paddingLeft)
    return ['.who .role', '.who .acct', '.who .btn'].map(selector => {
      const rect = document.querySelector(selector)!.getBoundingClientRect()
      return rect.top >= box.top - 1 && rect.bottom <= box.bottom + 1
        && rect.left >= contentLeft - 1 && rect.right <= width + 1
    })
  })
  expect(inside).toEqual([true, true, true])
  // 账号超出可用宽度，由 .acct 的省略安全网吸收，而不是把第二行的徽章或退出按钮挤出盒子。
  const acctClipped = await page.locator('.who .acct').evaluate(element => element.scrollWidth > element.clientWidth)
  expect(acctClipped).toBe(true)
  expect(await roleLineCount(page)).toBe(1)
  // 退出登录按钮保持完整尺寸，没有被账号挤压变形。
  const btn = await page.locator('.who .btn').evaluate(element => element.getBoundingClientRect())
  expect(btn.width).toBeGreaterThanOrEqual(100)
  expect(btn.height).toBeGreaterThanOrEqual(44)
}

test('mock：390 宽顶栏折两行高113，跳转到内容后主区顶边贴顶栏下沿', async ({ page }) => {
  await openMembers(page)
  const topbar = page.locator('.topbar')
  const main = page.locator('#main-content')
  // 顶栏高度由样式算式确定（height: calc(...)），是精确值：44px 控件两行 + 间距三份 + 1px 底线 = 113px。
  expect(await topbar.evaluate(element => element.getBoundingClientRect().height)).toBe(113)

  await jumpToContent(page)
  const gap = await page.evaluate(() => {
    const bar = document.querySelector('.topbar')!.getBoundingClientRect()
    const mainEl = document.querySelector('#main-content')!.getBoundingClientRect()
    return mainEl.top - bar.bottom
  })
  expect(gap).toBeGreaterThanOrEqual(-1)
  expect(gap).toBeLessThanOrEqual(1)
  expect(await main.evaluate(element => getComputedStyle(element).paddingTop)).toBe('16px')
  // 主区第一个可见块不被吸顶顶栏盖住：它的上沿不低于顶栏下沿。
  const firstTop = await page.evaluate(() => {
    const bar = document.querySelector('.topbar')!.getBoundingClientRect()
    const mainEl = document.querySelector('#main-content')!
    for (const child of Array.from(mainEl.children)) {
      const rect = (child as HTMLElement).getBoundingClientRect()
      if (rect.height > 0) return rect.top - bar.bottom
    }
    return 0
  })
  expect(firstTop).toBeGreaterThanOrEqual(-1)
  // 两行顶栏内容不溢出盒子：折行安全网生效。
  const overflow = await topbar.evaluate(element => ({
    v: element.scrollHeight - element.clientHeight,
    h: element.scrollWidth - element.clientWidth,
  }))
  expect(overflow.v).toBeLessThanOrEqual(1)
  expect(overflow.h).toBeLessThanOrEqual(1)
})

test('mock：1280 宽顶栏72，跳转到内容落点停在顶栏下沿', async ({ page }) => {
  await openMembers(page, { width: 1280 })
  const topbar = page.locator('.topbar')
  const main = page.locator('#main-content')
  // 回归锚点：未滚动时内容区顶边与顶栏下沿重合（sticky 顶栏在流内占位）。
  const restGap = await page.evaluate(() => {
    const bar = document.querySelector('.topbar')!.getBoundingClientRect()
    const mainEl = document.querySelector('#main-content')!.getBoundingClientRect()
    return mainEl.top - bar.bottom
  })
  expect(restGap).toBeGreaterThanOrEqual(-1)
  expect(restGap).toBeLessThanOrEqual(1)
  // 顶栏高度由样式算式确定（height: 72px），不是内容撑出来的，直接比精确值。
  expect(await topbar.evaluate(element => element.getBoundingClientRect().height)).toBe(72)
  expect(await main.evaluate(element => getComputedStyle(element).paddingTop)).toBe('24px')

  await jumpToContent(page)
  // 跳转后主区顶边仍贴住顶栏下沿，与未滚动状态一致。
  const gap = await page.evaluate(() => {
    const bar = document.querySelector('.topbar')!.getBoundingClientRect()
    const mainEl = document.querySelector('#main-content')!.getBoundingClientRect()
    return mainEl.top - bar.bottom
  })
  expect(gap).toBeGreaterThanOrEqual(-1)
  expect(gap).toBeLessThanOrEqual(1)
  expect(await main.evaluate(element => getComputedStyle(element).paddingTop)).toBe('24px')
})

test('mock：320 宽长账号下顶栏第二行省略不溢出', async ({ page }) => {
  await openMembers(page, { width: 320, accountId: '9007199254740993123' })
  await expectSecondRowContained(page)
  // 放宽到 360：徽章仍单行，差值继续由账号省略吸收，退出按钮保持完整。
  await page.setViewportSize({ width: 360, height: 844 })
  await expectSecondRowContained(page)
})

test('mock：360 宽管理员角色下顶栏第二行徽章单行，账号省略吸收差值', async ({ page }) => {
  await openMembers(page, { width: 360, accountId: '9007199254740993123', role: 'admin' })
  await expectSecondRowContained(page)
})
