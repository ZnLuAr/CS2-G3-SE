import { expect, test, type Page } from '@playwright/test'
import { signIn } from './support'

// 产品管理页 /admin/products：用 page.route() 拦截 /api/gym-card-products 与 /api/lesson-package-products
// 两个域的列表、详情、编辑与启停接口，按合同形状返回数据（GymCardProductView / LessonPackageProductView）。
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const MEMBER = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const STAMP = '2026-12-01T02:00:00Z'

const DURATION = {
  kind: 'duration', id: '12', name: '30 天期限卡', price: '399.00', validDays: 30,
  startPolicy: 'immediate', isSaleEnabled: true, isGiftEnabled: true, createdAt: STAMP, updatedAt: STAMP,
}
const VISIT = {
  kind: 'visit', id: '13', name: '30 次入场卡', price: '599.00', totalEntries: 30,
  isSaleEnabled: false, createdAt: STAMP, updatedAt: STAMP,
}
const PACKAGE = {
  id: '21', name: '10 节私教课包', price: '2999.00', lessonCredits: 10, validDays: null,
  isSaleEnabled: true, createdAt: STAMP, updatedAt: STAMP,
}

const GYM_LIST_URL = /\/api\/gym-card-products(\?|$)/
const PACKAGE_LIST_URL = /\/api\/lesson-package-products(\?|$)/
// 详情、编辑共用编号路径，启停在编号下的动作子路径；列表不带编号。
const GYM_DETAIL_URL = /\/api\/gym-card-products\/\d+$/
const GYM_SALE_URL = /\/api\/gym-card-products\/\d+\/sale-enabled$/
const GYM_GIFT_URL = /\/api\/gym-card-products\/\d+\/gift-enabled$/

function gymPage(items: unknown[], total = items.length) {
  return { items, total, page: 1, pageSize: 20 }
}

function errorPayload(message: string, action: string, errorType: string) {
  return { message, action, errorType, requestId: null, recordId: null }
}

/** 打开产品列表并拦截健身房卡列表接口，返回收到的查询参数序列。 */
async function openGymList(page: Page, items: unknown[] = [DURATION, VISIT]) {
  const queries: URLSearchParams[] = []
  await signIn(page, ADMIN)
  await page.route(GYM_LIST_URL, route => {
    queries.push(new URL(route.request().url()).searchParams)
    route.fulfill({ json: gymPage(items) })
  })
  await page.goto('/admin/products')
  await expect(page.getByRole('heading', { level: 1, name: '产品管理' })).toBeVisible()
  await expect(page.locator('tbody tr')).toHaveCount(items.length)
  return queries
}

test('mock：管理员查看健身房卡产品列表，筛选写进地址栏并作为请求参数，刷新还原', async ({ page }) => {
  const queries = await openGymList(page)
  expect(queries[0]!.get('page')).toBe('1')
  expect(queries[0]!.get('pageSize')).toBe('20')
  // 默认不带未填写的筛选参数。
  expect(queries[0]!.has('keyword')).toBe(false)
  expect(queries[0]!.has('isActive')).toBe(false)

  const rows = page.locator('tbody tr')
  await expect(rows.nth(0).locator('.c-name')).toHaveText('30 天期限卡')
  await expect(rows.nth(0)).toContainText('期限卡')
  await expect(rows.nth(0)).toContainText('399.00')
  await expect(rows.nth(0)).toContainText('有效 30 天 · 立即生效')
  await expect(rows.nth(0)).toContainText('销售中')
  await expect(rows.nth(1)).toContainText('次卡')
  await expect(rows.nth(1)).toContainText('30 次入场')
  await expect(rows.nth(1)).toContainText('已停售')

  // 关键词是草稿：回车才生效并写进地址栏；销售状态下拉立即生效。
  await page.getByLabel('产品名称').fill('  期限卡  ')
  await page.getByLabel('产品名称').press('Enter')
  await expect(page).toHaveURL(/\/admin\/products\?keyword=%E6%9C%9F%E9%99%90%E5%8D%A1$/)
  await expect(queries.at(-1)!.get('keyword')).toBe('期限卡')
  await page.getByLabel('销售状态').selectOption('false')
  await expect(page).toHaveURL(/keyword=%E6%9C%9F%E9%99%90%E5%8D%A1&isActive=false$/)
  await expect(queries.at(-1)!.get('isActive')).toBe('false')
  await expect(queries.at(-1)!.get('page')).toBe('1')

  // 刷新还原筛选，再点「清除筛选」还原地址栏。
  await page.reload()
  await expect(page.getByLabel('产品名称')).toHaveValue('期限卡')
  await page.getByRole('button', { name: '清除筛选' }).click()
  await expect(page).toHaveURL(/\/admin\/products$/)
  await expect(page.getByLabel('产品名称')).toHaveValue('')
})

test('mock：切到私教课包页签走课包接口，条款列显示「长期有效」，页码回 1 且关键词保留', async ({ page }) => {
  const queries = await openGymList(page, [DURATION])
  await page.route(PACKAGE_LIST_URL, route => {
    queries.push(new URL(route.request().url()).searchParams)
    route.fulfill({ json: gymPage([PACKAGE]) })
  })
  await page.getByLabel('产品名称').fill('课包')
  await page.getByLabel('产品名称').press('Enter')
  await expect(page).toHaveURL(/keyword=/)

  // 两级分段：先切类别（健身房卡 → 私教课包）。
  await page.locator('.product-type-seg .seg button', { hasText: '私教课包' }).click()
  await expect(page).toHaveURL(/type=lesson-package/)
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(page.locator('tbody tr').first()).toContainText('私教课包')
  await expect(page.locator('tbody tr').first()).toContainText('10 节 · 长期有效')
  expect(queries.at(-1)!.get('page')).toBe('1')
  expect(queries.at(-1)!.get('keyword')).toBe('课包')

  // 切回健身房卡：地址栏不再带 type。
  await page.locator('.product-type-seg .seg button', { hasText: '健身房卡' }).click()
  await expect(page).not.toHaveURL(/type=lesson-package/)
})

test('mock：列表行没有单独的详情按钮，点名称与点行都能进入详情', async ({ page }) => {
  await openGymList(page)
  await page.route(GYM_DETAIL_URL, route => route.fulfill({ json: DURATION }))
  // 每行只有名称一个链接，表格没有「操作」列与「详情」按钮。
  await expect(page.locator('thead th')).toHaveCount(5)
  await expect(page.locator('tbody .btn')).toHaveCount(0)
  await expect(page.locator('tbody a')).toHaveCount(2)

  // 点整行进入详情。
  await page.locator('tbody tr').first().click()
  await expect(page).toHaveURL(/\/admin\/products\/gym-card\/12$/)
  await expect(page.getByRole('heading', { level: 1, name: '产品详情' })).toBeVisible()

  // 回列表后点名称链接同样进入详情。
  await page.goBack()
  await expect(page.locator('tbody tr')).toHaveCount(2)
  await page.locator('tbody tr .name').first().click()
  await expect(page).toHaveURL(/\/admin\/products\/gym-card\/12$/)
  await expect(page.getByRole('heading', { level: 1, name: '产品详情' })).toBeVisible()
})

test('mock：打开期限卡产品详情，条款含赠送状态行，操作区有销售与赠送两个开关', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(GYM_DETAIL_URL, route => route.fulfill({ json: DURATION }))
  await page.goto('/admin/products/gym-card/12')
  await expect(page.getByRole('heading', { level: 1, name: '产品详情' })).toBeVisible()
  await expect(page.locator('.product-identity__name')).toHaveText('30 天期限卡')
  await expect(page.locator('.product-identity__id')).toContainText('12')
  const kv = page.locator('dl.kv')
  await expect(kv).toContainText('399.00')
  await expect(kv).toContainText('有效 30 天 · 立即生效')
  await expect(kv).toContainText('赠送状态')
  await expect(kv).toContainText('可赠送')
  await expect(page.locator('.product-action')).toHaveCount(2)
  await expect(page.locator('.product-action button', { hasText: '停售' })).toBeVisible()
  await expect(page.locator('.product-action button', { hasText: '停用赠送' })).toBeVisible()
  await expect(page.getByRole('link', { name: '修改条款' })).toHaveAttribute('href', '/admin/products/gym-card/12/edit')
  // 正常态「修改条款」是本页唯一的主按钮。
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await expect(page.locator('.btn-primary:visible')).toHaveText('修改条款')
})

test('mock：打开次卡产品详情，没有赠送状态行，只有销售一个开关', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(GYM_DETAIL_URL, route => route.fulfill({ json: VISIT }))
  await page.goto('/admin/products/gym-card/13')
  await expect(page.getByRole('heading', { level: 1, name: '产品详情' })).toBeVisible()
  const kv = page.locator('dl.kv')
  await expect(kv).toContainText('30 次入场')
  await expect(kv).not.toContainText('赠送状态')
  await expect(kv).toContainText('已停售')
  await expect(page.locator('.product-action')).toHaveCount(1)
  // 已停售的产品按钮是「恢复销售」的次按钮样式。
  await expect(page.locator('.product-action button', { hasText: '恢复销售' })).toBeVisible()
})

test('mock：新建期限卡产品，价格补足两位小数发送，成功后进详情页', async ({ page }) => {
  await signIn(page, ADMIN)
  const bodies: Record<string, unknown>[] = []
  // 列表（GET）与建档（POST）共用 /api/gym-card-products，拦截后按方法区分。
  await page.route(GYM_LIST_URL, async route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: gymPage([]) })
    bodies.push(route.request().postDataJSON() as Record<string, unknown>)
    await route.fulfill({ json: DURATION })
  })
  await page.route(GYM_DETAIL_URL, route => route.fulfill({ json: DURATION }))
  await page.goto('/admin/products/new')
  await expect(page.getByRole('heading', { level: 1, name: '新建产品' })).toBeVisible()
  await page.locator('#product-name').fill('30 天期限卡')
  await page.locator('#product-price').fill('399')
  await page.locator('#product-valid-days').fill('30')
  await page.getByRole('button', { name: '创建产品' }).click()

  await expect(page).toHaveURL(/\/admin\/products\/gym-card\/12$/)
  await expect(page.getByRole('heading', { level: 1, name: '产品详情' })).toBeVisible()
  expect(bodies).toEqual([{ kind: 'duration', name: '30 天期限卡', price: '399.00', validDays: 30, startPolicy: 'immediate' }])
})

test('mock：新建私教课包产品，有效天数留空按 null 发送，成功后进课包详情', async ({ page }) => {
  await signIn(page, ADMIN)
  const bodies: Record<string, unknown>[] = []
  await page.route(PACKAGE_LIST_URL, async route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: gymPage([]) })
    bodies.push(route.request().postDataJSON() as Record<string, unknown>)
    await route.fulfill({ json: PACKAGE })
  })
  await page.route(/\/api\/lesson-package-products\/\d+$/, route => route.fulfill({ json: PACKAGE }))
  await page.goto('/admin/products/new?type=lesson-package')
  await expect(page.getByRole('heading', { level: 1, name: '新建产品' })).toBeVisible()
  // 初始分段来自地址参数：健身卡种类分段不出现。
  await expect(page.locator('.product-type-seg .seg button', { hasText: '期限卡' })).toHaveCount(0)
  await page.locator('#product-name').fill('10 节私教课包')
  await page.locator('#product-price').fill('2999')
  await page.locator('#product-lesson-credits').fill('10')
  // 有效天数留空表示长期有效。
  await expect(page.locator('#product-package-valid-days')).toHaveValue('')
  await page.getByRole('button', { name: '创建产品' }).click()

  await expect(page).toHaveURL(/\/admin\/products\/lesson-package\/21$/)
  expect(bodies).toEqual([{ name: '10 节私教课包', price: '2999.00', lessonCredits: 10, validDays: null }])
})

test('mock：修改期限卡条款，保存后结果块展示新条款，PUT 请求体只带条款字段', async ({ page }) => {
  await signIn(page, ADMIN)
  const UPDATED = { ...DURATION, name: '60 天期限卡', price: '699.00', validDays: 60, startPolicy: 'append' }
  const puts: Record<string, unknown>[] = []
  await page.route(GYM_DETAIL_URL, async route => {
    if (route.request().method() === 'PUT') {
      puts.push(route.request().postDataJSON() as Record<string, unknown>)
      await route.fulfill({ json: UPDATED })
      return
    }
    await route.fulfill({ json: DURATION })
  })
  await page.goto('/admin/products/gym-card/12/edit')
  await expect(page.getByRole('heading', { level: 1, name: '修改条款' })).toBeVisible()
  await expect(page.locator('#product-name')).toHaveValue('30 天期限卡')
  await expect(page.locator('#product-start-policy')).toHaveValue('immediate')
  await page.locator('#product-name').fill('60 天期限卡')
  await page.locator('#product-price').fill('699')
  await page.locator('#product-valid-days').fill('60')
  await page.locator('#product-start-policy').selectOption('append')
  await page.getByRole('button', { name: '保存修改' }).click()

  await expect(page.getByText('条款已保存')).toBeVisible()
  await expect(page.locator('.result-block')).toContainText('有效 60 天 · 并入当前有效期')
  expect(puts).toEqual([{ kind: 'duration', name: '60 天期限卡', price: '699.00', validDays: 60, startPolicy: 'append' }])
})

test('mock：停售产品先弹确认对话框写明后果，确认后显示成功提示并更新状态徽标，只有一次请求', async ({ page }) => {
  await signIn(page, ADMIN)
  const calls: unknown[] = []
  // 停售成功后页面会失效并重新拉取详情，GET 的应答跟随停售状态，否则键值面板被刷回销售中。
  let saleStopped = false
  await page.route(GYM_DETAIL_URL, route => route.fulfill({ json: saleStopped ? { ...DURATION, isSaleEnabled: false } : DURATION }))
  await page.route(GYM_SALE_URL, async route => {
    calls.push(route.request().postDataJSON())
    saleStopped = true
    await route.fulfill({ json: { ...DURATION, isSaleEnabled: false } })
  })
  await page.goto('/admin/products/gym-card/12')
  await expect(page.locator('dl.kv')).toContainText('销售中')

  await page.locator('.product-action button', { hasText: '停售' }).click()
  const dialog = page.locator('dialog')
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('不再出现在可销售产品里')
  await dialog.getByRole('button', { name: '停售' }).click()

  await expect(page.locator('.notice--ok')).toContainText('已停售')
  await expect(page.locator('dl.kv')).toContainText('已停售')
  expect(calls).toEqual([{ enabled: false }])
})

test('mock：停用赠送被赠卡规则拒绝（409），保留原状态并显示后端原句', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(GYM_DETAIL_URL, route => route.fulfill({ json: DURATION }))
  await page.route(GYM_GIFT_URL, route => route.fulfill({ status: 409, json: errorPayload('该产品被启用中的赠卡规则引用，不能停用赠送', 'continue', 'InvalidState') }))
  await page.goto('/admin/products/gym-card/12')
  await expect(page.locator('dl.kv')).toContainText('可赠送')

  await page.locator('.product-action button', { hasText: '停用赠送' }).click()
  const dialog = page.locator('dialog')
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('如被启用中的赠卡规则引用，后端会拒绝这次变更')
  await dialog.getByRole('button', { name: '停用赠送' }).click()

  await expect(page.locator('.notice--err')).toContainText('该产品被启用中的赠卡规则引用，不能停用赠送')
  await expect(page.locator('dl.kv')).toContainText('可赠送')
})

test('mock：填写产品条款后刷新页面触发浏览器确认，选「留在页面」保留输入；清空后刷新不再拦', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.goto('/admin/products/new')
  await expect(page.getByRole('heading', { level: 1, name: '新建产品' })).toBeVisible()
  await page.locator('#product-name').fill('30 天期限卡')

  // 触发刷新并等 beforeunload 对话框；dismiss 表示留在页面，这次导航被浏览器中止。被 beforeunload
  // 中止的导航不会让 Playwright 的 reload 结算，不等它（页面状态由下面的 URL 与输入值断言核对）。
  const dialogPromise = page.waitForEvent('dialog')
  void page.reload().catch(() => {})
  const unloadDialog = await dialogPromise
  expect(unloadDialog.type()).toBe('beforeunload')
  await unloadDialog.dismiss()
  await expect(page).toHaveURL(/\/admin\/products\/new$/)
  await expect(page.locator('#product-name')).toHaveValue('30 天期限卡')

  // 表单清空且空闲后刷新：不再拦，页面直接重载并回到空表单。
  await page.locator('#product-name').fill('')
  await page.reload()
  await expect(page.getByRole('heading', { level: 1, name: '新建产品' })).toBeVisible()
  await expect(page.locator('#product-name')).toHaveValue('')
})

test('mock：创建结果未知（网络中断）停在待核对面板，再查一次按名称查到同值记录进 found 面板，查看该产品进详情，全程一次 POST', async ({ page }) => {
  await signIn(page, ADMIN)
  // found 面板「查看该产品」跳详情，详情页会按编号拉取。
  await page.route(GYM_DETAIL_URL, route => route.fulfill({ json: DURATION }))
  const posts: Record<string, unknown>[] = []
  await page.route(GYM_LIST_URL, async route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: gymPage([DURATION]) })
    posts.push(route.request().postDataJSON() as Record<string, unknown>)
    return route.abort('connectionfailed')
  })
  await page.goto('/admin/products/new')
  await page.locator('#product-name').fill('30 天期限卡')
  await page.locator('#product-price').fill('399.00')
  await page.locator('#product-valid-days').fill('30')
  await page.getByRole('button', { name: '创建产品' }).click()

  // 网络中断没有服务端回填的编号：停在未核对面板，输入冻结（文本输入用 readonly 冻结，断言不可编辑）。
  await expect(page.locator('.notice--warn')).toContainText('创建结果待核实')
  await expect(page.locator('#product-name')).not.toBeEditable()
  expect(posts).toHaveLength(1)

  // 再查一次按名称查询（不重发 POST），查到名称与条款都一致的记录：found 面板。
  await page.getByRole('button', { name: '再查一次' }).click()
  await expect(page.locator('.notice--warn')).toContainText('查到一条名称与条款都一致的产品')
  expect(posts).toHaveLength(1)

  // found 面板不提供「返回修改」：给出「查看该产品」与「返回产品列表」；「返回修改后再次提交是新的
  // 一条」在单元测试的 notFound 面板用例里核对（面板结构见单测同场景断言）。
  await expect(page.locator('.btn-primary')).toHaveText('查看该产品')
  await expect(page.getByRole('form', { name: '新建产品' }).getByRole('link', { name: '返回产品列表' })).toHaveText('返回产品列表')
  await page.getByRole('button', { name: '查看该产品' }).click()
  await expect(page).toHaveURL(/\/admin\/products\/gym-card\/12$/)
  expect(posts).toHaveLength(1)
})

test('mock：创建结果未知（503 verify 带新产品编号）自动按编号核对，读数一致进确认面板，全程只有一次 POST', async ({ page }) => {
  await signIn(page, ADMIN)
  const NEW_PRODUCT = { ...DURATION, id: '34' }
  const posts: Record<string, unknown>[] = []
  const detailPaths: string[] = []
  await page.route(GYM_LIST_URL, async route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: gymPage([]) })
    posts.push(route.request().postDataJSON() as Record<string, unknown>)
    await route.fulfill({ status: 503, json: { ...errorPayload('服务暂时不可用，请核实', 'verify', 'OutcomeUnknownError'), recordId: '34' } })
  })
  await page.route(GYM_DETAIL_URL, route => {
    detailPaths.push(new URL(route.request().url()).pathname)
    route.fulfill({ json: NEW_PRODUCT })
  })
  await page.goto('/admin/products/new')
  await page.locator('#product-name').fill('30 天期限卡')
  await page.locator('#product-price').fill('399.00')
  await page.locator('#product-valid-days').fill('30')
  await page.getByRole('button', { name: '创建产品' }).click()

  // 服务端回填了新产品编号：自动按编号重读详情，读数与提交一致，确认面板写明「产品已创建」。
  await expect(page.locator('.notice--ok')).toContainText('产品已创建')
  await expect(page.locator('.notice--ok')).toContainText('34')
  expect(detailPaths.some(path => path.endsWith('/34'))).toBe(true)
  expect(posts).toHaveLength(1)

  await page.getByRole('button', { name: '查看该产品' }).click()
  await expect(page).toHaveURL(/\/admin\/products\/gym-card\/34$/)
  expect(posts).toHaveLength(1)
})

test('mock：非管理员不能进产品管理，路由守卫挡回：已登录会员见无权访问页', async ({ page }) => {
  // 已登录会员：越出角色范围，转到无权访问状态页。未登录转登录页的行为由外壳用例与导航单元测试
  // 覆盖；本用例的登录替身经 addInitScript 在每次导航时重写会话，清空存储也构造不出未登录态。
  await signIn(page, MEMBER)
  await page.goto('/admin/products')
  await expect(page.getByRole('heading', { level: 1, name: '无权访问' })).toBeVisible()
})
