import { expect, test } from '@playwright/test'
import { signIn } from './support'

const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const MEMBER = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const CREATED = '2026-10-19T02:00:00Z'
// 形状按合同 CoachView；电话未填写时为 null。三位固定教练：启用、停用、40 个汉字的姓名。
const LONG_NAME = '龙'.repeat(40)
const COACHES = [
  { id: '5', name: '陈一', phone: '13812345344', isActive: true, createdAt: CREATED, updatedAt: CREATED },
  { id: '7', name: '陈二', phone: null, isActive: false, createdAt: CREATED, updatedAt: CREATED },
  { id: '9', name: LONG_NAME, phone: null, isActive: true, createdAt: CREATED, updatedAt: CREATED },
]
// 第一页 20 行、total 41：前三位是固定教练，其余补足到 20 行。
const FIRST_PAGE = [
  ...COACHES,
  ...Array.from({ length: 17 }, (_, index) => ({
    id: String(20 + index),
    name: `教练${index}`,
    phone: index % 3 === 1 ? null : `1390000${String(1000 + index)}`,
    isActive: index % 4 !== 3,
    createdAt: CREATED,
    updatedAt: CREATED,
  })),
]
// 大多数用例的列表响应：第一页 20 行、total 41。route.fulfill 的参数是普通对象，可以复用。
const LIST_RESPONSE = { json: { items: FIRST_PAGE, total: 41, page: 1, pageSize: 20 } }
const LIST_URL = /\/api\/coaches(\?|$)/
const DETAIL_URL = /\/api\/coaches\//
// 启停 POST 的地址；处理器要注册在通用的列表与详情拦截之后（后注册的先匹配）。
const ACTIVE_URL = /\/api\/coaches\/\d+\/active$/

function errorPayload(message: string, action: string, errorType: string, fields?: string[], recordId: string | null = null) {
  return { message, action, errorType, requestId: null, recordId, ...(fields ? { fields } : {}) }
}

test('mock：列表渲染、联系方式脱敏，翻页写入地址栏', async ({ page }) => {
  const searches: string[] = []
  await signIn(page, ADMIN)
  await page.route(LIST_URL, async route => {
    searches.push(new URL(route.request().url()).search)
    await route.fulfill(LIST_RESPONSE)
  })
  await page.goto('/admin/coaches')
  await expect(page.getByRole('heading', { level: 1, name: '教练管理' })).toBeVisible()
  await expect(page.locator('.board__big')).toHaveText('41')
  const rows = page.locator('tbody tr')
  await expect(rows).toHaveCount(20)
  // 脱敏期望由固定数据推出：列表只显示前 3 位、四个星号、后 4 位；不手写号码，避免抄错位数。
  const phone = COACHES[0].phone ?? ''
  await expect(rows.nth(0).locator('td.c-phone')).toHaveText(`${phone.slice(0, 3)}****${phone.slice(7)}`)
  await expect(rows.nth(0).locator('td.c-phone')).toHaveText(/^\d{3}\*{4}\d{4}$/)
  await expect(rows.nth(0)).not.toContainText(phone)
  // 联系方式未填写显示占位符。
  await expect(rows.nth(1).locator('td.c-phone')).toHaveText('—')
  await expect(page.getByText('共 41 位教练')).toBeVisible()

  // 翻页写入地址栏，接口请求带上新页码。
  await page.getByRole('navigation', { name: '分页' }).getByRole('button', { name: '2', exact: true }).click()
  await expect(page).toHaveURL(/\/admin\/coaches\?page=2$/)
  expect(searches.at(-1)).toBe('?page=2&pageSize=20')
})

test('mock：筛选与分页写入地址栏，刷新后还原', async ({ page }) => {
  const searches: string[] = []
  await signIn(page, ADMIN)
  await page.route(LIST_URL, async route => {
    searches.push(new URL(route.request().url()).search)
    const keyword = new URL(route.request().url()).searchParams.get('keyword') ?? ''
    const items = keyword === '陈一' ? [COACHES[0]] : FIRST_PAGE
    await route.fulfill({ json: { items, total: items.length, page: 1, pageSize: 20 } })
  })
  await page.goto('/admin/coaches')
  await expect(page.locator('tbody tr')).toHaveCount(20)

  await page.getByLabel('姓名', { exact: true }).fill('陈一')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/admin\/coaches\?keyword=%E9%99%88%E4%B8%80$/)
  await expect(page.locator('tbody tr')).toHaveCount(1)
  expect(searches.at(-1)).toBe('?page=1&pageSize=20&keyword=%E9%99%88%E4%B8%80')

  // 「停用」只指分段按钮，与徽标、「停用教练」按钮和提示文字都不同名，用 exact 限定。
  await page.getByRole('button', { name: '停用', exact: true }).click()
  await expect(page).toHaveURL(/isActive=false$/)
  expect(searches.at(-1)).toBe('?page=1&pageSize=20&keyword=%E9%99%88%E4%B8%80&isActive=false')

  // 刷新后地址栏还原筛选条的值与请求参数。
  await page.reload()
  await expect(page.getByLabel('姓名', { exact: true })).toHaveValue('陈一')
  await expect(page.getByRole('button', { name: '停用', exact: true })).toHaveAttribute('aria-pressed', 'true')
  expect(searches.at(-1)).toBe('?page=1&pageSize=20&keyword=%E9%99%88%E4%B8%80&isActive=false')
})

test('mock：列表加载失败时显示错误，重试后恢复', async ({ page }) => {
  await signIn(page, ADMIN)
  let attempts = 0
  await page.route(LIST_URL, async route => {
    attempts += 1
    if (attempts === 1) await route.abort()
    else await route.fulfill(LIST_RESPONSE)
  })
  await page.goto('/admin/coaches')
  const alert = page.getByRole('alert')
  await expect(alert.getByRole('heading', { name: '教练列表加载失败' })).toBeVisible()
  await expect(alert).toContainText('暂时无法连接服务。请检查网络后重试。')
  await alert.getByRole('button', { name: '重试', exact: true }).click()
  await expect(page.locator('tbody tr')).toHaveCount(20)
  expect(attempts).toBe(2)
})

test('mock：空库时主按钮在空状态卡，点它打开新建面板', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, route => route.fulfill({ json: { items: [], total: 0, page: 1, pageSize: 20 } }))
  await page.goto('/admin/coaches')
  await expect(page.getByText('还没有教练档案')).toBeVisible()
  // 一页只有一个主按钮：空库时它在空状态卡里，文字是「新建教练」。
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await expect(page.locator('.state--empty .btn-primary')).toHaveText('新建教练')

  // 点击目标限定为空状态卡里的主按钮：筛选条里还有一个同名次按钮。
  await page.locator('.state--empty .btn-primary').click()
  await expect(page.locator('form.coach-create')).toBeVisible()
  // 面板打开后焦点移到面板标题（标题只读屏可见，仍在文档里可聚焦）。
  await expect(page.locator('form.coach-create h2')).toBeFocused()
})

test('mock：新建的前端校验与提交成功进入详情', async ({ page }) => {
  await signIn(page, ADMIN)
  const posts: unknown[] = []
  await page.route(LIST_URL, async route => {
    if (route.request().method() !== 'POST') {
      await route.fulfill(LIST_RESPONSE)
      return
    }
    posts.push(route.request().postDataJSON())
    await route.fulfill({ json: COACHES[0] })
  })
  await page.goto('/admin/coaches')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.getByRole('button', { name: '新建教练', exact: true }).click()

  // 空提交：前端校验拦下，姓名下出现「请填写姓名。」，没有发出 POST。
  await page.getByRole('button', { name: '创建教练', exact: true }).click()
  await expect(page.locator('form.coach-create .field__error').first()).toContainText('请填写姓名。')
  expect(posts).toEqual([])

  // 填写后提交：请求体是 {name, phone}，成功直接落到这位教练的详情；号码从固定数据取，不手抄。
  const phone = COACHES[0].phone ?? ''
  await page.locator('form.coach-create input[name="name"]').fill('陈一')
  await page.locator('form.coach-create input[name="phone"]').fill(phone)
  await page.getByRole('button', { name: '创建教练', exact: true }).click()
  expect(posts).toEqual([{ name: '陈一', phone }])
  await expect(page.locator('.coach-panel')).toBeVisible()
  await expect(page.locator('.notice--ok')).toContainText('教练已建档')
  await expect(page.locator('.coach-panel')).toContainText('陈一的档案已建立，教练编号 5')
  // 面板是页内的：地址栏不变。
  await expect(page).toHaveURL(/\/admin\/coaches$/)
})

test('mock：新建结果未知停在待核实，重新确认后从列表进入详情', async ({ page }) => {
  await signIn(page, ADMIN)
  let posts = 0
  await page.route(LIST_URL, async route => {
    if (route.request().method() === 'POST') {
      posts += 1
      await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
      return
    }
    const keyword = new URL(route.request().url()).searchParams.get('keyword') ?? ''
    const items = keyword === '陈一' ? [COACHES[0]] : FIRST_PAGE
    await route.fulfill({ json: { items, total: items.length, page: 1, pageSize: 20 } })
  })
  await page.route(DETAIL_URL, route => route.fulfill({ json: COACHES[0] }))
  await page.goto('/admin/coaches')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.getByRole('button', { name: '新建教练', exact: true }).click()
  await page.locator('form.coach-create input[name="name"]').fill('陈一')
  await page.getByRole('button', { name: '创建教练', exact: true }).click()
  // 结果未知：停在待核实，不自动重发第二个 POST。
  await expect(page.locator('form.coach-create .notice--warn')).toContainText('建档结果待核实')
  expect(posts).toBe(1)
  // 提交按钮随待核实态一起消失、焦点已掉到页面：面板把焦点放到「重新确认」。
  await expect(page.getByRole('button', { name: '重新确认', exact: true })).toBeFocused()
  // 没有结论时主按钮是「重新确认」。
  await expect(page.locator('form.coach-create .notice__actions .btn-primary')).toHaveText('重新确认')

  // 点「重新确认」：地址栏换成按姓名筛选，列表按新条件返回这位教练。
  await page.getByRole('button', { name: '重新确认', exact: true }).click()
  await expect(page).toHaveURL(/\/admin\/coaches\?keyword=%E9%99%88%E4%B8%80$/)
  await expect(page.locator('tbody tr')).toHaveCount(1)
  // 核对过（列表已按姓名筛好）：主按钮换成「重新提交」。
  await expect(page.locator('form.coach-create .notice__actions .btn-primary')).toHaveText('重新提交')

  // 点行打开详情面板。
  await page.locator('tbody tr').first().click()
  await expect(page.locator('.coach-panel')).toBeVisible()
})

test('mock：点行打开详情并滚入视口，收起后焦点回到那一行', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, route => route.fulfill(LIST_RESPONSE))
  await page.route(DETAIL_URL, route => route.fulfill({ json: COACHES[0] }))
  await page.goto('/admin/coaches')
  // 点最后一行：它在首屏之外，面板打开后要把它滚进视口。
  const row = page.locator('tbody tr').last()
  await row.click()
  await expect(page.locator('.coach-panel')).toBeVisible()
  await expect(page.locator('.coach-panel h2')).toBeFocused()
  // 面板顶边不低于顶栏底边（getBoundingClientRect，不用 boundingBox）。
  const edges = await page.evaluate(() => {
    const panel = (document.querySelector('.coach-panel') as HTMLElement).getBoundingClientRect()
    const bar = (document.querySelector('.topbar') as HTMLElement).getBoundingClientRect()
    return { panelTop: panel.top, barBottom: bar.bottom }
  })
  expect(edges.panelTop).toBeGreaterThanOrEqual(edges.barBottom - 1)

  await page.getByRole('button', { name: '收起', exact: true }).click()
  await expect(page.locator('.coach-panel')).toHaveCount(0)
  await expect(row).toBeFocused()
})

test('mock：停用需要确认，成功后详情与列表同步刷新', async ({ page }) => {
  await signIn(page, ADMIN)
  const listRequests: string[] = []
  const activeBodies: unknown[] = []
  await page.route(LIST_URL, async route => {
    listRequests.push(new URL(route.request().url()).search)
    await route.fulfill(LIST_RESPONSE)
  })
  await page.route(DETAIL_URL, route => route.fulfill({ json: COACHES[0] }))
  // 后注册的拦截先匹配：启停 POST 的处理器放在通用拦截之后注册。
  await page.route(ACTIVE_URL, async route => {
    activeBodies.push(route.request().postDataJSON())
    await route.fulfill({ json: { ...COACHES[0], isActive: false } })
  })
  await page.goto('/admin/coaches')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.locator('tbody tr').first().click()
  await expect(page.locator('.coach-panel')).toBeVisible()

  // 点「停用教练」先弹确认：正文含姓名与编号；点「取消」不发请求。
  // 页面上的「停用教练」是红字次按钮，实色红只出现在对话框的「确认停用」上。
  const pageStop = page.locator('.coach-panel__actions').getByRole('button', { name: '停用教练', exact: true })
  await expect(pageStop).toHaveClass(/(^|\s)btn-danger(\s|$)/)
  await expect(pageStop).not.toHaveClass(/btn-danger--solid/)
  await pageStop.click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByRole('heading', { name: '停用教练？' })).toBeVisible()
  await expect(dialog).toContainText('将停用陈一（教练编号 5）')
  await expect(dialog.getByRole('button', { name: '确认停用', exact: true })).toHaveClass(/btn-danger--solid/)
  await dialog.getByRole('button', { name: '取消', exact: true }).click()
  expect(activeBodies).toEqual([])

  // 点「确认停用」：请求体 {isActive: false}，徽标变「停用」，提示「教练已停用」，列表重新请求。
  // 计数基线在点击确认之前取：等成功提示出现后列表的重取可能已经完成，之后再取基线就等不到增长。
  const before = listRequests.length
  await page.getByRole('button', { name: '停用教练', exact: true }).click()
  await dialog.getByRole('button', { name: '确认停用', exact: true }).click()
  expect(activeBodies).toEqual([{ isActive: false }])
  await expect(page.locator('.coach-panel .badge')).toHaveText('停用')
  await expect(page.locator('.notice--ok')).toContainText('教练已停用')
  await expect.poll(() => listRequests.length).toBeGreaterThan(before)
})

test('mock：有未结束课次时停用被拒并说明处理要求', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, route => route.fulfill(LIST_RESPONSE))
  await page.route(DETAIL_URL, route => route.fulfill({ json: COACHES[0] }))
  await page.route(ACTIVE_URL, route => route.fulfill({
    status: 409, json: errorPayload('该教练仍有未结束课次，不能停用', 'continue', 'InvalidState'),
  }))
  await page.goto('/admin/coaches')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.locator('tbody tr').first().click()
  await expect(page.locator('.coach-panel')).toBeVisible()
  await page.getByRole('button', { name: '停用教练', exact: true }).click()
  await page.getByRole('dialog').getByRole('button', { name: '确认停用', exact: true }).click()
  // 409：提示说明处理要求，徽标仍是「启用」，确认对话框已经关掉不再出现。
  await expect(page.locator('.coach-panel .notice--err')).toContainText('该教练仍有未结束课次，不能停用。请先到排课管理取消或结束这些课次，再回来停用。')
  await expect(page.locator('.coach-panel .badge')).toHaveText('启用')
  await expect(page.locator('dialog')).toHaveCount(0)
  // 按钮在请求期间被禁用、确认框关闭时焦点已掉到页面；提示出现后焦点回到「停用教练」。
  await expect(page.getByRole('button', { name: '停用教练', exact: true })).toBeFocused()
})

test('mock：恢复需要确认', async ({ page }) => {
  await signIn(page, ADMIN)
  const activeBodies: unknown[] = []
  await page.route(LIST_URL, route => route.fulfill(LIST_RESPONSE))
  await page.route(DETAIL_URL, route => route.fulfill({ json: COACHES[1] }))
  await page.route(ACTIVE_URL, async route => {
    activeBodies.push(route.request().postDataJSON())
    await route.fulfill({ json: { ...COACHES[1], isActive: true } })
  })
  await page.goto('/admin/coaches')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  // 停用教练的详情里主按钮是「恢复教练」。
  await page.locator('tbody tr').nth(1).click()
  await expect(page.locator('.coach-panel')).toBeVisible()
  await expect(page.locator('.coach-panel .btn-primary')).toHaveText('恢复教练')

  await page.getByRole('button', { name: '恢复教练', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByRole('heading', { name: '恢复教练？' })).toBeVisible()
  await expect(dialog).toContainText('将恢复陈二（教练编号 7）')
  await dialog.getByRole('button', { name: '确认恢复', exact: true }).click()
  expect(activeBodies).toEqual([{ isActive: true }])
  await expect(page.locator('.notice--ok')).toContainText('教练已恢复')
})

test('mock：修改资料保存后详情与列表同步刷新', async ({ page }) => {
  await signIn(page, ADMIN)
  const listRequests: string[] = []
  let putBody: unknown
  await page.route(LIST_URL, async route => {
    listRequests.push(new URL(route.request().url()).search)
    await route.fulfill(LIST_RESPONSE)
  })
  await page.route(DETAIL_URL, async route => {
    if (route.request().method() === 'PUT') {
      putBody = route.request().postDataJSON()
      await route.fulfill({ json: { ...COACHES[0], name: '陈一一', updatedAt: '2026-12-07T12:00:00Z' } })
      return
    }
    await route.fulfill({ json: COACHES[0] })
  })
  await page.goto('/admin/coaches')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.locator('tbody tr').first().click()
  await expect(page.locator('.coach-panel')).toBeVisible()

  await page.getByRole('button', { name: '修改资料', exact: true }).click()
  await page.locator('form.coach-edit input[name="name"]').fill('陈一一')
  // 计数基线在点「保存」之前取：等成功提示出现后列表的重取可能已经完成，之后再取基线就等不到增长。
  const before = listRequests.length
  await page.getByRole('button', { name: '保存', exact: true }).click()
  // PUT 请求体是新值；详情显示新姓名与「教练资料已保存」，列表重新请求。
  expect(putBody).toEqual({ name: '陈一一', phone: COACHES[0].phone })
  await expect(page.locator('.coach-panel .kv')).toContainText('陈一一')
  await expect(page.locator('.notice--ok')).toContainText('教练资料已保存')
  await expect.poll(() => listRequests.length).toBeGreaterThan(before)
})

test('mock：详情不存在时提示并返回列表', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, route => route.fulfill(LIST_RESPONSE))
  await page.route(DETAIL_URL, route => route.fulfill({ status: 404, json: errorPayload('教练不存在', 'continue', 'NotFoundError') }))
  await page.goto('/admin/coaches')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.locator('tbody tr').first().click()
  await expect(page.getByRole('heading', { name: '没有找到这位教练' })).toBeVisible()
  await page.getByRole('button', { name: '返回列表', exact: true }).click()
  await expect(page.locator('.coach-panel')).toHaveCount(0)
})

test('mock：非管理员直接访问显示无权访问，不请求教练接口', async ({ page }) => {
  const coachCalls: string[] = []
  page.on('request', request => {
    if (request.url().includes('/api/coaches')) coachCalls.push(request.url())
  })
  await signIn(page, MEMBER)
  await page.goto('/admin/coaches')
  await expect(page).toHaveURL(/\/forbidden$/)
  // 页面有 h1「无权访问」与错误态的 h2「无权访问」两级标题，按基线 shell.spec.ts 的写法限定层级。
  await expect(page.getByRole('heading', { level: 1, name: '无权访问' })).toBeVisible()
  expect(coachCalls).toEqual([])
})

test('mock：新建结果未知带档案编号时按编号核实，一致按成功进入详情', async ({ page }) => {
  await signIn(page, ADMIN)
  let posts = 0
  const detailCalls: string[] = []
  await page.route(LIST_URL, async route => {
    if (route.request().method() === 'POST') {
      posts += 1
      // 提交阶段结果未知：错误体带新建档案的编号。
      await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError', undefined, COACHES[0].id) })
      return
    }
    await route.fulfill(LIST_RESPONSE)
  })
  await page.route(DETAIL_URL, async route => {
    detailCalls.push(`${route.request().method()} ${new URL(route.request().url()).pathname}`)
    await route.fulfill({ json: COACHES[0] })
  })
  await page.goto('/admin/coaches')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.getByRole('button', { name: '新建教练', exact: true }).click()
  await page.locator('form.coach-create input[name="name"]').fill('陈一')
  await page.locator('form.coach-create input[name="phone"]').fill(COACHES[0].phone ?? '')
  await page.getByRole('button', { name: '创建教练', exact: true }).click()
  // 自动按错误体里的编号查详情，返回的档案与提交一致：按成功处理，落到详情并提示已建档。
  await expect(page.locator('.coach-panel')).toBeVisible()
  await expect(page.locator('.notice--ok')).toContainText('教练已建档')
  await expect(page.locator('form.coach-create')).toHaveCount(0)
  expect(posts).toBe(1)
  expect(detailCalls.at(-1)).toBe(`GET /api/coaches/${COACHES[0].id}`)
  // 核实走编号，列表条件不变，地址栏没有被换成按姓名筛选。
  await expect(page).toHaveURL(/\/admin\/coaches$/)
})

test('mock：新建带编号核实不一致时到列表核对收起面板，列表按提交的姓名筛选', async ({ page }) => {
  await signIn(page, ADMIN)
  const searches: string[] = []
  await page.route(LIST_URL, async route => {
    if (route.request().method() === 'POST') {
      // 提交阶段结果未知：错误体带新建档案的编号。
      await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError', undefined, COACHES[0].id) })
      return
    }
    const keyword = new URL(route.request().url()).searchParams.get('keyword') ?? ''
    searches.push(keyword)
    const items = keyword === '陈一' ? [COACHES[0]] : FIRST_PAGE
    await route.fulfill({ json: { items, total: items.length, page: 1, pageSize: 20 } })
  })
  // 第一次核实返回别人的档案（不一致），之后的核实一律 404（查不到）。
  let detailCalls = 0
  await page.route(DETAIL_URL, async route => {
    detailCalls += 1
    if (detailCalls === 1) await route.fulfill({ json: { ...COACHES[0], name: '别人' } })
    else await route.fulfill({ status: 404, json: errorPayload('教练不存在', 'continue', 'NotFoundError') })
  })
  await page.goto('/admin/coaches')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.getByRole('button', { name: '新建教练', exact: true }).click()
  await page.locator('form.coach-create input[name="name"]').fill('陈一')
  await page.getByRole('button', { name: '创建教练', exact: true }).click()
  // 自动按错误体里的编号查详情，返回的档案与提交的姓名不一致：停在待核实并说明。
  await expect(page.locator('form.coach-create .notice--warn')).toContainText('与提交的内容不一致')
  // 不一致的结论：主按钮是「到列表核对」，「重新确认」降为次按钮，「重新提交」禁用并写明原因。
  const actions = page.locator('form.coach-create .notice__actions')
  await expect(actions.locator('.btn-primary')).toHaveText('到列表核对')
  const mismatchedResubmit = actions.getByRole('button', { name: '重新提交', exact: true })
  await expect(mismatchedResubmit).toBeDisabled()
  await expect(mismatchedResubmit).toHaveAttribute('title', '档案不一致，多半已建出另一份，不再提供重新提交')
  // 不一致态已经核对过：点「到列表核对」不弹确认，收起前面板先让列表按提交的姓名筛选。
  await actions.locator('.btn-primary').click()
  await expect(page.locator('form.coach-create')).toHaveCount(0)
  // 面板随收起卸载带走焦点：页面把焦点交还给筛选条的「新建教练」，按钮滚到吸顶顶栏下方（焦点环不被盖住）。
  const createButton = page.locator('.filters').getByRole('button', { name: '新建教练', exact: true })
  await expect(createButton).toBeFocused()
  const belowBar = await page.evaluate(() => {
    const button = [...document.querySelectorAll('.filters button')].find(item => item.textContent.trim() === '新建教练')!
    const bar = document.querySelector('.topbar')!.getBoundingClientRect()
    return button.getBoundingClientRect().top >= bar.bottom - 0.5
  })
  expect(belowBar).toBe(true)
  // 关键词框与地址栏都是提交的姓名，列表按该姓名重新请求。
  await expect(page.getByLabel('姓名', { exact: true })).toHaveValue('陈一')
  await expect(page).toHaveURL(/keyword=%E9%99%88%E4%B8%80$/)
  await expect(page.locator('tbody tr')).toHaveCount(1)
  expect(searches.at(-1)).toBe('陈一')

  // 再提交一次，这次核实查不到（404）：主按钮换成「重新提交」。
  await createButton.click()
  await page.locator('form.coach-create input[name="name"]').fill('陈一')
  await page.getByRole('button', { name: '创建教练', exact: true }).click()
  await expect(page.locator('form.coach-create .notice--warn')).toContainText('这个编号还没有教练档案')
  const notFoundActions = page.locator('form.coach-create .notice__actions')
  await expect(notFoundActions.locator('.btn-primary')).toHaveText('重新提交')
  await expect(notFoundActions.getByRole('button', { name: '重新确认', exact: true })).toBeVisible()
  // 查不到态核对过：点「取消」不弹确认，390 宽下收起后「新建教练」同样回到顶栏下方。
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('button', { name: '取消', exact: true }).click()
  await expect(page.locator('form.coach-create')).toHaveCount(0)
  await expect(createButton).toBeFocused()
  const belowBarNarrow = await page.evaluate(() => {
    const button = [...document.querySelectorAll('.filters button')].find(item => item.textContent.trim() === '新建教练')!
    const bar = document.querySelector('.topbar')!.getBoundingClientRect()
    return button.getBoundingClientRect().top >= bar.bottom - 0.5
  })
  expect(belowBarNarrow).toBe(true)
})

test('mock：待核实的面板点侧栏离开本页，确认后正常到达目标页', async ({ page }) => {
  await signIn(page, ADMIN)
  const searches: string[] = []
  await page.route(LIST_URL, async route => {
    if (route.request().method() === 'POST') {
      await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
      return
    }
    searches.push(new URL(route.request().url()).searchParams.get('keyword') ?? '')
    await route.fulfill(LIST_RESPONSE)
  })
  await page.goto('/admin/coaches')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.getByRole('button', { name: '新建教练', exact: true }).click()
  await page.locator('form.coach-create input[name="name"]').fill('陈一')
  await page.getByRole('button', { name: '创建教练', exact: true }).click()
  await expect(page.locator('form.coach-create .notice--warn')).toContainText('建档结果待核实')

  // 离开本页走侧栏：确认只决定是否离开，说明里让管理员自己回来按姓名核对。
  await page.locator('#app-sidebar').getByRole('link', { name: '课程管理' }).click()
  const dialog = page.locator('dialog[open]')
  await expect(dialog).toContainText('离开后请先在列表里按姓名核对')
  await dialog.getByRole('button', { name: '仍然离开' }).click()
  await expect(page).toHaveURL(/\/admin\/courses$/)
  // 离开的确认不改地址栏筛选：教练列表没有按提交的姓名重新请求。
  expect(searches.every(keyword => keyword === '')).toBe(true)
})

test('mock：新建被 422 拒绝显示行内错误，焦点移到出错的输入', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, async route => {
    if (route.request().method() === 'POST') {
      await route.fulfill({ status: 422, json: errorPayload('教练姓名须为 1 至 100 字', 'continue', 'InvalidInputError', ['name']) })
      return
    }
    await route.fulfill(LIST_RESPONSE)
  })
  await page.goto('/admin/coaches')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.getByRole('button', { name: '新建教练', exact: true }).click()
  await page.locator('form.coach-create input[name="name"]').fill('陈一')
  await page.getByRole('button', { name: '创建教练', exact: true }).click()
  await expect(page.locator('form.coach-create .field__error').first()).toContainText('教练姓名须为 1 至 100 字')
  // 提交按钮在请求期间被禁用、焦点已掉到页面；被拒后焦点移到出错的输入。
  await expect(page.locator('form.coach-create input[name="name"]')).toBeFocused()
})

test('mock：1024 与 1440 下各区块右缘一致且无横向滚动', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, async route => {
    const keyword = new URL(route.request().url()).searchParams.get('keyword') ?? ''
    const items = keyword === '陈一' ? [COACHES[0]] : FIRST_PAGE
    await route.fulfill({ json: { items, total: items.length, page: 1, pageSize: 20 } })
  })
  await page.route(DETAIL_URL, route => route.fulfill({ json: COACHES[0] }))

  // 各区块右缘一致（长姓名行在默认态出现，姓名列省略宽度按断点取，表格不把区块撑出内容区）。
  const readEdges = () => page.evaluate(() => {
    const selectors = ['.board', '.filters', '.table-block', '.pager', '.footnote']
    const rights = selectors.map(selector => {
      const el = document.querySelector(selector)
      return el ? el.getBoundingClientRect().right : null
    })
    const panel = document.querySelector('.coach-panel')
    if (panel) rights.push(panel.getBoundingClientRect().right)
    return {
      rights,
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
    }
  })

  for (const width of [1024, 1440]) {
    await page.setViewportSize({ width, height: 900 })
    await page.goto('/admin/coaches')
    await expect(page.locator('tbody tr')).toHaveCount(20)
    let edges = await readEdges()
    expect(edges.scrollWidth, `${width} 默认态无横向滚动`).toBe(edges.clientWidth)
    expect(Math.max(...edges.rights as number[]) - Math.min(...edges.rights as number[]), `${width} 默认态右缘一致`).toBeLessThanOrEqual(1)

    // 筛选态（筛选条折行、单行结果）再量一次。
    await page.getByLabel('姓名', { exact: true }).fill('陈一')
    await page.keyboard.press('Enter')
    await expect(page.locator('tbody tr')).toHaveCount(1)
    edges = await readEdges()
    expect(edges.scrollWidth, `${width} 筛选态无横向滚动`).toBe(edges.clientWidth)
    expect(Math.max(...edges.rights as number[]) - Math.min(...edges.rights as number[]), `${width} 筛选态右缘一致`).toBeLessThanOrEqual(1)

    // 面板展开在列表上方：右缘与其他区块一致。
    await page.locator('tbody tr').first().click()
    await expect(page.locator('.coach-panel')).toBeVisible()
    edges = await readEdges()
    expect(Math.max(...edges.rights as number[]) - Math.min(...edges.rights as number[]), `${width} 面板右缘一致`).toBeLessThanOrEqual(1)
    await page.getByRole('button', { name: '收起', exact: true }).click()
    await expect(page.locator('.coach-panel')).toHaveCount(0)
  }
})

test('mock：收起新建面板后表头不被吸顶顶栏盖住', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, async route => {
    if (route.request().method() === 'POST') {
      await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
      return
    }
    await route.fulfill(LIST_RESPONSE)
  })
  await page.goto('/admin/coaches')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  // 收起后表格（或筛后的表头）要在吸顶顶栏下方完整可见：无触发行时焦点交还表格本身，
  // 浏览器把表格顶滚到视口顶会连表头带第一行被顶栏盖住，表格取与面板同一组 scroll-margin-top 补偿。
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 844 })
    await page.goto('/admin/coaches')
    await expect(page.locator('tbody tr')).toHaveCount(20)
    await page.getByRole('button', { name: '新建教练', exact: true }).click()
    await expect(page.locator('form.coach-create')).toBeVisible()
    await page.getByRole('button', { name: '取消', exact: true }).click()
    await expect(page.locator('form.coach-create')).toHaveCount(0)
    await expect(page.locator('.filters').getByRole('button', { name: '新建教练', exact: true })).toBeFocused()
    const belowBar = await page.evaluate(() => {
      const thead = document.querySelector('.coach-table thead')!.getBoundingClientRect()
      const bar = document.querySelector('.topbar')!.getBoundingClientRect()
      return thead.top >= bar.bottom - 0.5
    })
    expect(belowBar, `${width} 宽表头上缘不低于顶栏下缘`).toBe(true)
  }
})

test('mock：抽屉打开期间弹出离开确认对话框时，Esc 只关对话框、抽屉不动，再按 Esc 才关抽屉', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await signIn(page, ADMIN)
  await page.route(LIST_URL, async route => {
    if (route.request().method() === 'POST') {
      await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
      return
    }
    await route.fulfill(LIST_RESPONSE)
  })
  // 建档提交后结果未知（不带编号）：面板停在待核实态，此时离开本页先弹「提交结果还没有确认？」对话框（原生 <dialog> 的模态模式）。
  await page.goto('/admin/coaches')
  await page.getByRole('button', { name: '新建教练', exact: true }).click()
  await page.locator('form.coach-create input[name="name"]').fill('陈一')
  await page.getByRole('button', { name: '创建教练', exact: true }).click()
  await expect(page.locator('form.coach-create .notice--warn')).toContainText('建档结果待核实')

  const menu = page.locator('#menu-button')
  const main = page.locator('.app__main')
  const app = page.locator('.app')
  const isOpen = () => app.evaluate(element => element.classList.contains('is-open'))
  const isInert = () => main.evaluate(element => element.hasAttribute('inert'))
  const link = page.locator('#app-sidebar a[href]').nth(1)

  // 抽屉打开后点一条离开本页的侧栏链接：离开确认对话框弹出，路由没变，抽屉还开着。
  await menu.click()
  expect(await isInert()).toBe(true)
  await link.click()
  const dialog = page.getByRole('dialog', { name: '提交结果还没有确认？' })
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
