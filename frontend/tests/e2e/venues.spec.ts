import { expect, test } from '@playwright/test'
import { signIn } from './support'

const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const MEMBER = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const CREATED = '2026-10-19T02:00:00Z'
// 形状按合同 RoomView；位置未填写时为 null。四位固定场地：启用、位置空、停用、合同上限文本（名称 100 字、位置 200 字）。
const LONG_NAME = '渤'.repeat(100)
const LONG_LOCATION = '栖'.repeat(200)
const ROOMS = [
  { id: '1', name: '操房 A', location: '3 层东侧', isActive: true, createdAt: CREATED, updatedAt: CREATED },
  { id: '2', name: '泳池', location: null, isActive: true, createdAt: CREATED, updatedAt: CREATED },
  { id: '3', name: '瑜伽室', location: '2 层西侧', isActive: false, createdAt: CREATED, updatedAt: CREATED },
  { id: '4', name: LONG_NAME, location: LONG_LOCATION, isActive: true, createdAt: CREATED, updatedAt: CREATED },
]
// 第一页 20 行、total 41：前四位是固定场地，其余补足到 20 行。
const FIRST_PAGE = [
  ...ROOMS,
  ...Array.from({ length: 16 }, (_, index) => ({
    id: String(10 + index),
    name: `场地${index}`,
    location: index % 3 === 1 ? null : `${(index % 8) + 1} 层`,
    isActive: index % 4 !== 3,
    createdAt: CREATED,
    updatedAt: CREATED,
  })),
]
// 大多数用例的列表响应：第一页 20 行、total 41。route.fulfill 的参数是普通对象，可以复用。
const LIST_RESPONSE = { json: { items: FIRST_PAGE, total: 41, page: 1, pageSize: 20 } }
const LIST_URL = /\/api\/rooms(\?|$)/
// 详情接口：/api/rooms/ 后面跟编号；与列表的 LIST_URL 互不匹配。
const DETAIL_URL = /\/api\/rooms\/\d+$/
// 启停 POST 的地址；处理器要注册在通用的列表与详情拦截之后（后注册的先匹配）。
const ACTIVE_URL = /\/api\/rooms\/\d+\/active$/

function errorPayload(message: string, action: string, errorType: string) {
  return { message, action, errorType, requestId: null, recordId: null }
}

test('mock：列表渲染名称、位置与状态，翻页写入地址栏', async ({ page }) => {
  const searches: string[] = []
  await signIn(page, ADMIN)
  await page.route(LIST_URL, async route => {
    searches.push(new URL(route.request().url()).search)
    await route.fulfill(LIST_RESPONSE)
  })
  await page.goto('/admin/venues')
  await expect(page.getByRole('heading', { level: 1, name: '场地管理' })).toBeVisible()
  await expect(page.locator('.board__big')).toHaveText('41')
  const rows = page.locator('tbody tr')
  await expect(rows).toHaveCount(20)
  await expect(rows.nth(0).locator('td.c-name')).toHaveText('操房 A')
  await expect(rows.nth(0).locator('td.c-location')).toHaveText('3 层东侧')
  // 位置未填写显示占位符。
  await expect(rows.nth(1).locator('td.c-name')).toHaveText('泳池')
  await expect(rows.nth(1).locator('td.c-location')).toHaveText('—')
  await expect(rows.nth(2).locator('.badge')).toHaveText('停用')
  await expect(page.getByText('共 41 间场地')).toBeVisible()
  // 整行可点开详情：表格带 data--row-click 修饰类，行是手形光标。
  await expect(rows.nth(0)).toHaveCSS('cursor', 'pointer')

  // 翻页写入地址栏，接口请求带上新页码。
  await page.getByRole('navigation', { name: '分页' }).getByRole('button', { name: '2', exact: true }).click()
  await expect(page).toHaveURL(/\/admin\/venues\?page=2$/)
  expect(searches.at(-1)).toBe('?page=2&pageSize=20')
})

test('mock：筛选与分页写入地址栏，刷新后还原', async ({ page }) => {
  const searches: string[] = []
  await signIn(page, ADMIN)
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    searches.push(url.search)
    const keyword = url.searchParams.get('keyword') ?? ''
    const isActive = url.searchParams.get('isActive')
    const items = FIRST_PAGE.filter(room =>
      room.name.includes(keyword)
      && (isActive === null || String(room.isActive) === isActive))
    await route.fulfill({ json: { items, total: items.length, page: 1, pageSize: 20 } })
  })
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(20)

  await page.getByLabel('名称关键词', { exact: true }).fill('操房')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/admin\/venues\?keyword=%E6%93%8D%E6%88%BF$/)
  await expect(page.locator('tbody tr')).toHaveCount(1)
  expect(searches.at(-1)).toBe('?page=1&pageSize=20&keyword=%E6%93%8D%E6%88%BF')

  // 「停用」只指分段按钮，与徽标、「停用场地」按钮和提示文字都不同名，用 exact 限定。
  await page.getByRole('button', { name: '停用', exact: true }).click()
  await expect(page).toHaveURL(/isActive=false$/)
  expect(searches.at(-1)).toBe('?page=1&pageSize=20&keyword=%E6%93%8D%E6%88%BF&isActive=false')

  // 刷新后地址栏还原筛选条的值与请求参数。
  await page.reload()
  await expect(page.getByLabel('名称关键词', { exact: true })).toHaveValue('操房')
  await expect(page.getByRole('button', { name: '停用', exact: true })).toHaveAttribute('aria-pressed', 'true')
  expect(searches.at(-1)).toBe('?page=1&pageSize=20&keyword=%E6%93%8D%E6%88%BF&isActive=false')
})

test('mock：列表加载失败时显示错误，重试后恢复', async ({ page }) => {
  await signIn(page, ADMIN)
  let attempts = 0
  await page.route(LIST_URL, async route => {
    attempts += 1
    if (attempts === 1) await route.abort()
    else await route.fulfill(LIST_RESPONSE)
  })
  await page.goto('/admin/venues')
  const alert = page.getByRole('alert')
  await expect(alert.getByRole('heading', { name: '场地列表加载失败' })).toBeVisible()
  await expect(alert).toContainText('暂时无法连接服务。请检查网络后重试。')
  await alert.getByRole('button', { name: '重试', exact: true }).click()
  await expect(page.locator('tbody tr')).toHaveCount(20)
  expect(attempts).toBe(2)
})

test('mock：空库时主按钮在空状态卡，点它打开新建面板', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, route => route.fulfill({ json: { items: [], total: 0, page: 1, pageSize: 20 } }))
  await page.goto('/admin/venues')
  await expect(page.getByText('还没有场地档案')).toBeVisible()
  // 一页只有一个主按钮：空库时它在空状态卡里，文字是「新建场地」。
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await expect(page.locator('.state--empty .btn-primary')).toHaveText('新建场地')

  // 「新建场地」在筛选条与空状态卡里各有一个，按容器限定再点。
  await page.locator('.state--empty').getByRole('button', { name: '新建场地' }).click()
  await expect(page.locator('form.room-create')).toBeVisible()
  // 面板打开后焦点移到面板标题（标题只读屏可见，仍在文档里可聚焦）。
  await expect(page.locator('form.room-create h2')).toBeFocused()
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
    // 按提交的名称应答：建档成功落到详情面板，面板显示的是服务端返回的档案。
    await route.fulfill({ json: { ...ROOMS[0], name: '壁球馆' } })
  })
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.getByRole('button', { name: '新建场地', exact: true }).click()
  await expect(page.locator('form.room-create')).toBeVisible()
  // 面板在列表上方：面板顶边高于表格顶边。
  const createTops = await page.evaluate(() => ({
    panel: (document.querySelector('form.room-create') as HTMLElement).getBoundingClientRect().top,
    table: (document.querySelector('.table-block') as HTMLElement).getBoundingClientRect().top,
  }))
  expect(createTops.panel).toBeLessThan(createTops.table)

  // 空提交：前端校验拦下，名称下出现「请填写名称。」，没有发出 POST。
  await page.getByRole('button', { name: '创建场地', exact: true }).click()
  await expect(page.locator('form.room-create .field__error').first()).toContainText('请填写名称。')
  expect(posts).toEqual([])

  // 位置留空提交：请求体 location 是 null，成功直接落到这个场地的详情。
  await page.locator('form.room-create input[name="name"]').fill('壁球馆')
  await page.getByRole('button', { name: '创建场地', exact: true }).click()
  expect(posts).toEqual([{ name: '壁球馆', location: null }])
  await expect(page.locator('.room-panel')).toBeVisible()
  await expect(page.locator('.notice--ok')).toContainText('场地已建档')
  // 详情显示的是服务端返回的档案（mock 按提交的名称应答）；名称带引号，与「的」不贴连。
  await expect(page.locator('.room-panel')).toContainText('「壁球馆」的档案已建立，场地编号 1')
  // 面板是页内的：地址栏不变。
  await expect(page).toHaveURL(/\/admin\/venues$/)
})

test('mock：新建结果未知不带编号，停在待核实，重新确认后从列表进入详情', async ({ page }) => {
  await signIn(page, ADMIN)
  const created = { ...ROOMS[0], name: '壁球馆' }
  let posts = 0
  await page.route(LIST_URL, async route => {
    if (route.request().method() === 'POST') {
      posts += 1
      await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
      return
    }
    const keyword = new URL(route.request().url()).searchParams.get('keyword') ?? ''
    const items = keyword === '壁球馆' ? [created] : FIRST_PAGE
    await route.fulfill({ json: { items, total: items.length, page: 1, pageSize: 20 } })
  })
  await page.route(DETAIL_URL, route => route.fulfill({ json: created }))
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.getByRole('button', { name: '新建场地', exact: true }).click()
  await page.locator('form.room-create input[name="name"]').fill('壁球馆')
  await page.getByRole('button', { name: '创建场地', exact: true }).click()
  // 结果未知且错误体不带编号：停在待核实，不自动重发第二个 POST，也不按编号查详情。
  await expect(page.locator('form.room-create .notice--warn')).toContainText('建档结果待核实')
  expect(posts).toBe(1)

  // 点「重新确认」：地址栏换成按名称筛选，列表按新条件返回这个场地。
  await page.getByRole('button', { name: '重新确认', exact: true }).click()
  await expect(page).toHaveURL(/\/admin\/venues\?keyword=%E5%A3%81%E7%90%83%E9%A6%86$/)
  await expect(page.locator('tbody tr')).toHaveCount(1)

  // 点行打开详情面板。
  await page.locator('tbody tr').first().click()
  await expect(page.locator('.room-panel')).toBeVisible()
})

test('mock：新建结果未知带编号，自动按编号核实一致后直接进入详情', async ({ page }) => {
  await signIn(page, ADMIN)
  // 用例只填名称、位置留空：查到的档案位置也要是 null 才算一致（ROOMS[0] 的位置非空）。
  const created = { ...ROOMS[1], id: '9', name: '壁球馆' }
  let posts = 0
  await page.route(LIST_URL, async route => {
    if (route.request().method() === 'POST') {
      posts += 1
      await route.fulfill({ status: 503, json: { ...errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError'), recordId: '9' } })
      return
    }
    await route.fulfill(LIST_RESPONSE)
  })
  await page.route(DETAIL_URL, route => route.fulfill({ json: created }))
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.getByRole('button', { name: '新建场地', exact: true }).click()
  await page.locator('form.room-create input[name="name"]').fill('壁球馆')
  await page.getByRole('button', { name: '创建场地', exact: true }).click()
  // 错误体带回编号 9：面板自动按编号查详情，与提交内容一致，按成功处理——一个 POST，不重发，不按名称筛列表。
  await expect(page.locator('.room-panel')).toBeVisible()
  expect(posts).toBe(1)
  await expect(page.locator('.notice--ok')).toContainText('「壁球馆」的档案已建立，场地编号 9')
  await expect(page).toHaveURL(/\/admin\/venues$/)
})

test('mock：新建结果未知带编号但核实查不到，重新提交（主按钮）后核实一致进入详情', async ({ page }) => {
  await signIn(page, ADMIN)
  let posts = 0
  let missing = true
  await page.route(LIST_URL, async route => {
    if (route.request().method() === 'POST') {
      posts += 1
      await route.fulfill({ status: 503, json: { ...errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError'), recordId: '9' } })
      return
    }
    await route.fulfill(LIST_RESPONSE)
  })
  await page.route(DETAIL_URL, async route => {
    // 第一次核实查不到（提交没有落地）；重新提交后的核实返回提交的内容（位置 null 与留空一致）。
    await route.fulfill(missing
      ? { status: 404, json: errorPayload('场地不存在', 'continue', 'NotFoundError') }
      : { json: { ...ROOMS[1], id: '9', name: '壁球馆' } })
  })
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.getByRole('button', { name: '新建场地', exact: true }).click()
  await page.locator('form.room-create input[name="name"]').fill('壁球馆')
  await page.getByRole('button', { name: '创建场地', exact: true }).click()
  // 自动按编号核实查不到：停在「还没有场地档案」，查不到说明提交没有落地，重新提交做主按钮。
  await expect(page.locator('form.room-create .notice--warn')).toContainText('这个编号还没有场地档案')
  await expect(page.locator('form.room-create .notice--warn .btn-primary')).toHaveText('重新提交')
  expect(posts).toBe(1)

  // 「重新提交」按原内容再发一次，之后再次按编号核实：这次一致，落到详情。
  missing = false
  await page.getByRole('button', { name: '重新提交', exact: true }).click()
  await expect(page.locator('.room-panel')).toBeVisible()
  expect(posts).toBe(2)
  await expect(page.locator('.notice--ok')).toContainText('场地已建档')
})

test('mock：新建结果未知带编号且不一致时点「到列表核对」（主按钮），面板收起且列表按提交的名称筛选', async ({ page }) => {
  await signIn(page, ADMIN)
  const listSearches: string[] = []
  await page.route(LIST_URL, async route => {
    if (route.request().method() === 'POST') {
      await route.fulfill({ status: 503, json: { ...errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError'), recordId: '9' } })
      return
    }
    listSearches.push(new URL(route.request().url()).search)
    await route.fulfill(LIST_RESPONSE)
  })
  // 编号 9 查到的是别的场地：核实不一致，停在待核实；这个结论下主按钮是「到列表核对」。
  await page.route(DETAIL_URL, route => route.fulfill({ json: { ...ROOMS[1], id: '9' } }))
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.getByRole('button', { name: '新建场地', exact: true }).click()
  await page.locator('form.room-create input[name="name"]').fill('壁球馆')
  await page.getByRole('button', { name: '创建场地', exact: true }).click()
  await expect(page.locator('form.room-create .notice--warn')).toContainText('与提交的内容不一致')
  await expect(page.locator('form.room-create .notice--warn .btn-primary')).toHaveText('到列表核对')

  // 点「到列表核对」：面板自己的收起路径，不弹确认对话框，地址栏与列表都按提交的名称筛选。
  await page.locator('form.room-create').getByRole('button', { name: '到列表核对', exact: true }).click()
  await expect(page.locator('form.room-create')).toHaveCount(0)
  await expect(page.locator('dialog')).toHaveCount(0)
  const query = new URL(page.url()).searchParams
  expect(query.get('keyword')).toBe('壁球馆')
  expect(query.get('page')).toBeNull()
  await expect.poll(() => new URLSearchParams(listSearches.at(-1)).get('keyword')).toBe('壁球馆')
})

test('mock：待核实未核对时点侧栏另一入口，仍然离开后跳到目标页，列表没有按名称筛选', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, async route => {
    if (route.request().method() === 'POST') {
      // 错误体不带回编号（recordId 为 null）：面板停在待核实，靠人工按名称核对。
      await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
      return
    }
    await route.fulfill(LIST_RESPONSE)
  })
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.getByRole('button', { name: '新建场地', exact: true }).click()
  await page.locator('form.room-create input[name="name"]').fill('壁球馆')
  await page.getByRole('button', { name: '创建场地', exact: true }).click()
  await expect(page.locator('form.room-create .notice--warn')).toContainText('上次提交没有收到明确结果')

  // 点侧栏另一入口：离开确认弹出，正文是离开路径的说明，按钮是「留在此页」与「仍然离开」。
  await page.getByRole('navigation', { name: '功能导航' }).getByRole('link', { name: '排课管理', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('离开后请先在列表里按名称核对，再决定是否重新提交。')
  await expect(dialog).not.toContainText('离开后列表会按这个场地的名称筛选')
  await dialog.getByRole('button', { name: '仍然离开', exact: true }).click()
  // 正常跳到目标页：离开守卫等待期间不改地址栏，这次导航不会被取消。
  await expect(page).toHaveURL(/\/admin\/sessions$/)

  // 回到场地页：没有残留的名称筛选，待核实面板也不再出现。
  await page.getByRole('navigation', { name: '功能导航' }).getByRole('link', { name: '场地管理', exact: true }).click()
  await expect(page).toHaveURL(/\/admin\/venues$/)
  await expect(page.locator('tbody tr')).toHaveCount(20)
  expect(new URL(page.url()).searchParams.get('keyword')).toBeNull()
  await expect(page.locator('form.room-create')).toHaveCount(0)
})

test('mock：页码越界回到第 1 页并提示，翻页后提示消失', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, async route => {
    const requested = Number(new URL(route.request().url()).searchParams.get('page') ?? '1')
    // 第 7 页超出 41 条的 3 页范围，返回空页；其余页返回固定数据。
    await route.fulfill({
      json: requested === 7
        ? { items: [], total: 41, page: 7, pageSize: 20 }
        : { items: FIRST_PAGE, total: 41, page: requested, pageSize: 20 },
    })
  })
  await page.goto('/admin/venues?page=7')
  // 守卫回写页码后提示可见，地址栏的 page 已去掉，列表显示第 1 页。
  await expect(page.locator('.notice--info')).toContainText('这一页没有场地记录，已回到第 1 页。')
  await expect(page).toHaveURL(/\/admin\/venues$/)
  await expect(page.locator('tbody tr')).toHaveCount(20)

  // 翻到第 2 页后提示清除。
  await page.getByRole('navigation', { name: '分页' }).getByRole('button', { name: '2', exact: true }).click()
  await expect(page).toHaveURL(/\/admin\/venues\?page=2$/)
  await expect(page.locator('.notice--info')).toHaveCount(0)
})

test('mock：点行打开详情并滚入视口，收起后焦点回到那一行', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, route => route.fulfill(LIST_RESPONSE))
  await page.route(DETAIL_URL, route => route.fulfill({ json: ROOMS[0] }))
  await page.goto('/admin/venues')
  // 点最后一行：它在首屏之外，面板打开后要把它滚进视口。
  const row = page.locator('tbody tr').last()
  await row.click()
  await expect(page.locator('.room-panel')).toBeVisible()
  await expect(page.locator('.room-panel h2')).toBeFocused()
  // 打开的行带展开状态标记。
  await expect(row).toHaveAttribute('aria-expanded', 'true')
  // 面板顶边不低于顶栏底边（getBoundingClientRect，不用 boundingBox）。
  const panelEdges = await page.evaluate(() => {
    const panel = (document.querySelector('.room-panel') as HTMLElement).getBoundingClientRect()
    const bar = (document.querySelector('.topbar') as HTMLElement).getBoundingClientRect()
    return { panelTop: panel.top, barBottom: bar.bottom }
  })
  expect(panelEdges.panelTop).toBeGreaterThanOrEqual(panelEdges.barBottom - 1)
  // 面板在列表上方：面板顶边高于表格顶边。
  const detailTops = await page.evaluate(() => ({
    panel: (document.querySelector('.room-panel') as HTMLElement).getBoundingClientRect().top,
    table: (document.querySelector('.table-block') as HTMLElement).getBoundingClientRect().top,
  }))
  expect(detailTops.panel).toBeLessThan(detailTops.table)

  await page.getByRole('button', { name: '收起', exact: true }).click()
  await expect(page.locator('.room-panel')).toHaveCount(0)
  await expect(row).toBeFocused()
  // 收起后该行不再带展开状态标记：属性整个移除，而不是置 "false"。
  await expect(row.evaluate(el => el.getAttribute('aria-expanded'))).resolves.toBeNull()
})

test('mock：720～1151 名称列上限 240，位置列让出宽度，表格无横向滚动', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, route => route.fulfill(LIST_RESPONSE))
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  // 名称列 4 号是 100 字的长名称：只有它触得上限，其余行名称更短。
  for (const width of [760, 1024, 1151]) {
    await page.setViewportSize({ width, height: 900 })
    await expect(page.locator('tbody tr')).toHaveCount(20)
    const widths = await page.evaluate(() => {
      const table = document.querySelector('.room-table') as HTMLTableElement
      // 量第 4 行：它的名称是 100 字的合同上限文本，只有这行触得上限；位置列的宽度整列相同。
      const name = document.querySelector('.room-table tbody tr:nth-child(4) td.c-name') as HTMLTableCellElement
      const location = document.querySelector('.room-table tbody tr:nth-child(4) td.c-location') as HTMLTableCellElement
      return {
        nameWidth: name.getBoundingClientRect().width,
        locationWidth: location.getBoundingClientRect().width,
        scrollWidth: table.scrollWidth,
        clientWidth: table.clientWidth,
      }
    })
    // 240 上限留 0.5px 的取整容差；长名称在表格态单行省略，位置列拿到让出的宽度。
    expect(widths.nameWidth).toBeLessThanOrEqual(240.5)
    expect(widths.scrollWidth).toBeLessThanOrEqual(widths.clientWidth)
    console.log(`[列宽量测] 视口 ${width}px：名称列 ${widths.nameWidth.toFixed(2)}，位置列 ${widths.locationWidth.toFixed(2)}，表格 scrollWidth=${widths.scrollWidth} clientWidth=${widths.clientWidth}`)
  }
})

test('mock：停用需要确认，成功后详情与列表同步刷新', async ({ page }) => {
  await signIn(page, ADMIN)
  const listRequests: string[] = []
  const activeBodies: unknown[] = []
  await page.route(LIST_URL, async route => {
    listRequests.push(new URL(route.request().url()).search)
    await route.fulfill(LIST_RESPONSE)
  })
  await page.route(DETAIL_URL, route => route.fulfill({ json: ROOMS[0] }))
  // 后注册的拦截先匹配：启停 POST 的处理器放在通用拦截之后注册。
  await page.route(ACTIVE_URL, async route => {
    activeBodies.push(route.request().postDataJSON())
    await route.fulfill({ json: { ...ROOMS[0], isActive: false } })
  })
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.locator('tbody tr').first().click()
  await expect(page.locator('.room-panel')).toBeVisible()

  // 「停用场地」是红字次按钮（btn-danger），实色红只出现在确认对话框里。
  const stopButton = page.getByRole('button', { name: '停用场地', exact: true })
  await expect(stopButton).toHaveClass(/btn-danger/)
  await expect(stopButton).not.toHaveClass(/btn-danger--solid/)

  // 点「停用场地」先弹确认：正文含名称与编号；点「取消」不发请求。
  await stopButton.click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByRole('heading', { name: '停用场地？' })).toBeVisible()
  await expect(dialog).toContainText('将停用操房 A（场地编号 1）')
  // 确认按钮是实色红（btn-danger--solid）。
  await expect(dialog.getByRole('button', { name: '确认停用', exact: true })).toHaveClass(/btn-danger--solid/)
  await dialog.getByRole('button', { name: '取消', exact: true }).click()
  expect(activeBodies).toEqual([])

  // 点「确认停用」：请求体 {isActive: false}，徽标变「停用」，提示「场地已停用」，列表重新请求。
  // 计数基准放在触发动作之前：列表重取通常在等提示条的断言期间就完成了，之后再取基准会错过这次请求。
  const before = listRequests.length
  await page.getByRole('button', { name: '停用场地', exact: true }).click()
  await dialog.getByRole('button', { name: '确认停用', exact: true }).click()
  expect(activeBodies).toEqual([{ isActive: false }])
  await expect(page.locator('.room-panel .badge')).toHaveText('停用')
  await expect(page.locator('.notice--ok')).toContainText('「操房 A」已停用')
  await expect.poll(() => listRequests.length).toBeGreaterThan(before)
  // 停用与恢复是同一个按钮元素：请求返回后焦点仍留在它上面，文案换成「恢复场地」，不丢回页面。
  await expect(page.locator(':focus')).toHaveText('恢复场地')
  // 恢复是正向动作，做主按钮，不实色红。
  const recoverButton = page.getByRole('button', { name: '恢复场地', exact: true })
  await expect(recoverButton).toHaveClass(/btn-primary/)
  await expect(recoverButton).not.toHaveClass(/btn-danger--solid/)
})

test('mock：有未结束课次时停用被拒并说明处理要求', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, route => route.fulfill(LIST_RESPONSE))
  await page.route(DETAIL_URL, route => route.fulfill({ json: ROOMS[0] }))
  await page.route(ACTIVE_URL, route => route.fulfill({
    status: 409, json: errorPayload('该场地仍有未结束课次，不能停用', 'continue', 'InvalidState'),
  }))
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.locator('tbody tr').first().click()
  await expect(page.locator('.room-panel')).toBeVisible()
  await page.getByRole('button', { name: '停用场地', exact: true }).click()
  await page.getByRole('dialog').getByRole('button', { name: '确认停用', exact: true }).click()
  // 409：提示说明处理要求，徽标仍是「启用」，确认对话框已经关掉不再出现。
  await expect(page.locator('.room-panel .notice--err')).toContainText('该场地仍有未结束课次，不能停用。请先到排课管理取消或结束这些课次，再回来停用。')
  await expect(page.locator('.room-panel .badge')).toHaveText('启用')
  await expect(page.locator('dialog')).toHaveCount(0)
})

test('mock：恢复需要确认', async ({ page }) => {
  await signIn(page, ADMIN)
  const activeBodies: unknown[] = []
  await page.route(LIST_URL, route => route.fulfill(LIST_RESPONSE))
  await page.route(DETAIL_URL, route => route.fulfill({ json: ROOMS[2] }))
  await page.route(ACTIVE_URL, async route => {
    activeBodies.push(route.request().postDataJSON())
    await route.fulfill({ json: { ...ROOMS[2], isActive: true } })
  })
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  // 停用场地的详情里主按钮是「恢复场地」。
  await page.locator('tbody tr').nth(2).click()
  await expect(page.locator('.room-panel')).toBeVisible()
  await expect(page.locator('.room-panel .btn-primary')).toHaveText('恢复场地')

  await page.getByRole('button', { name: '恢复场地', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByRole('heading', { name: '恢复场地？' })).toBeVisible()
  await expect(dialog).toContainText('将恢复瑜伽室（场地编号 3）')
  await dialog.getByRole('button', { name: '确认恢复', exact: true }).click()
  expect(activeBodies).toEqual([{ isActive: true }])
  await expect(page.locator('.notice--ok')).toContainText('「瑜伽室」已恢复')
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
      await route.fulfill({ json: { ...ROOMS[0], name: '操房 A2', updatedAt: '2026-12-07T12:00:00Z' } })
      return
    }
    await route.fulfill({ json: ROOMS[0] })
  })
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.locator('tbody tr').first().click()
  await expect(page.locator('.room-panel')).toBeVisible()

  await page.getByRole('button', { name: '修改资料', exact: true }).click()
  // 计数基准放在触发动作之前：列表重取通常在等提示条的断言期间就完成了，之后再取基准会错过这次请求。
  const before = listRequests.length
  await page.locator('form.room-edit input[name="name"]').fill('操房 A2')
  await page.getByRole('button', { name: '保存', exact: true }).click()
  // PUT 请求体是新值；详情显示新名称与「场地资料已保存」，列表重新请求。
  expect(putBody).toEqual({ name: '操房 A2', location: '3 层东侧' })
  await expect(page.locator('.room-panel .kv')).toContainText('操房 A2')
  await expect(page.locator('.notice--ok')).toContainText('场地资料已保存')
  await expect.poll(() => listRequests.length).toBeGreaterThan(before)
})

test('mock：详情不存在时提示并返回列表', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, route => route.fulfill(LIST_RESPONSE))
  await page.route(DETAIL_URL, route => route.fulfill({ status: 404, json: errorPayload('场地不存在', 'continue', 'NotFoundError') }))
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.locator('tbody tr').first().click()
  await expect(page.getByRole('heading', { name: '没有找到这个场地' })).toBeVisible()
  await page.getByRole('button', { name: '返回列表', exact: true }).click()
  await expect(page.locator('.room-panel')).toHaveCount(0)
})

test('mock：非管理员直接访问显示无权访问，不请求场地接口', async ({ page }) => {
  const roomCalls: string[] = []
  page.on('request', request => {
    if (request.url().includes('/api/rooms')) roomCalls.push(request.url())
  })
  await signIn(page, MEMBER)
  await page.goto('/admin/venues')
  await expect(page).toHaveURL(/\/forbidden$/)
  // 页面标题（h1）与错误态标题（h2）同名，按层级限定只取 h1。
  await expect(page.getByRole('heading', { level: 1, name: '无权访问' })).toBeVisible()
  expect(roomCalls).toEqual([])
})

test('mock：收起面板后表格与首卡的上沿不被吸顶顶栏盖住', async ({ page }) => {
  await signIn(page, ADMIN)
  // 按提交的名称区分应答：壁球馆不带编号（停在未核实的待核实，收起要经确认对话框）；
  // 排球场带回编号 9 且详情查到的是别的场地（核实不一致，「到列表核对」做主按钮）。
  await page.route(LIST_URL, async route => {
    if (route.request().method() === 'POST') {
      const name = (route.request().postDataJSON() as { name: string }).name
      await route.fulfill({
        status: 503,
        json: name === '排球场'
          ? { ...errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError'), recordId: '9' }
          : errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError'),
      })
      return
    }
    await route.fulfill(LIST_RESPONSE)
  })
  await page.route(DETAIL_URL, route => route.fulfill({ json: { ...ROOMS[1], id: '9', name: '别的场地' } }))
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(20)

  // 三条收起路径：待核实未核实时点「取消」再确认「仍然离开」；核实不一致后点「到列表核对」；普通表单态点「取消」。
  // 收起时触发行不在文档里（面板不是从行打开的），页面把表格上沿保持在吸顶顶栏下方，再把焦点交给表格容器；
  // 量测核对表格上沿落在吸顶顶栏下沿之下（390 的卡片态量第一张卡）。
  async function submitPending(name: string): Promise<void> {
    await page.getByRole('button', { name: '新建场地', exact: true }).click()
    await page.locator('form.room-create input[name="name"]').fill(name)
    await page.getByRole('button', { name: '创建场地', exact: true }).click()
  }
  const paths: Array<{ label: string; close: () => Promise<void> }> = [
    {
      label: '确认收起',
      close: async () => {
        await submitPending('壁球馆')
        await expect(page.locator('form.room-create .notice--warn')).toContainText('上次提交没有收到明确结果')
        await page.locator('form.room-create').getByRole('button', { name: '取消', exact: true }).click()
        await page.getByRole('dialog').getByRole('button', { name: '仍然离开', exact: true }).click()
      },
    },
    {
      label: '到列表核对',
      close: async () => {
        await submitPending('排球场')
        await expect(page.locator('form.room-create .notice--warn')).toContainText('与提交的内容不一致')
        await page.locator('form.room-create').getByRole('button', { name: '到列表核对', exact: true }).click()
      },
    },
    {
      label: '普通取消',
      close: async () => {
        await page.getByRole('button', { name: '新建场地', exact: true }).click()
        await page.locator('form.room-create').getByRole('button', { name: '取消', exact: true }).click()
      },
    },
  ]
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await expect(page.locator('tbody tr')).toHaveCount(20)
    for (const path of paths) {
      await path.close()
      await expect(page.locator('form.room-create')).toHaveCount(0)
      await expect(page.locator('.room-panel')).toHaveCount(0)
      // 焦点退回表格容器后量它的位置：交给浏览器自己的聚焦滚动时，持续集成的 Chromium 会把表格上沿贴到视口顶端。
      await expect(page.locator('.room-table')).toBeFocused()
      const edges = await page.evaluate(width => {
        const bar = (document.querySelector('.topbar') as HTMLElement).getBoundingClientRect()
        const table = document.querySelector('.room-table') as HTMLElement
        // 390 折卡片后表格变成卡片组，量第一张卡（tbody 的第一行）的上沿。
        const top = (width <= 719
          ? (table.querySelector('tbody tr') as HTMLElement)
          : table).getBoundingClientRect().top
        return { top, barBottom: bar.bottom }
      }, width)
      expect(edges.top, `视口 ${width} 路径「${path.label}」：列表上沿 ${edges.top} 应不低于顶栏下沿 ${edges.barBottom}`)
        .toBeGreaterThanOrEqual(edges.barBottom - 1)
    }
  }
})

test('mock：390 抽屉打开期间弹出离开确认对话框时，Esc 只关对话框、抽屉不动，再按 Esc 才关抽屉', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await signIn(page, ADMIN)
  await page.route(LIST_URL, async route => {
    if (route.request().method() === 'POST') {
      await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
      return
    }
    await route.fulfill(LIST_RESPONSE)
  })
  // 建档提交后停在待核实：离开本页会弹「提交结果还没有确认？」确认对话框（原生 <dialog> 的模态模式）。
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.getByRole('button', { name: '新建场地', exact: true }).click()
  await page.locator('form.room-create input[name="name"]').fill('壁球馆')
  await page.getByRole('button', { name: '创建场地', exact: true }).click()
  await expect(page.locator('form.room-create .notice--warn')).toContainText('上次提交没有收到明确结果')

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
