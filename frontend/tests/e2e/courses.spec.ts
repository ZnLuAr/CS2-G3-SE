import { expect, test, type Page, type Route } from '@playwright/test'
import { signIn } from './support'

// 课程管理页 /admin/courses（仅管理员）：列表、新建面板、详情面板与归档恢复都在同一页内完成。
// 数据全部用 page.route() 拦截；五类地址互不重叠，列表与创建共用地址、按请求方法区分。
const ADMIN = { accountId: '1', role: 'admin', memberId: null, coachId: null }
const RECEPTIONIST = { accountId: '2', role: 'receptionist', memberId: null, coachId: null }
const CREATED = '2026-10-19T02:00:00Z'
const UPDATED = '2026-10-26T02:00:00Z'
// 形状按合同 CourseView；编号用十进制字符串，说明可空。
const ACTIVE = { id: '7', name: '体态纠正私教课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: CREATED, updatedAt: UPDATED }
const ARCHIVED = { ...ACTIVE, id: '12', name: '减脂体能课', isActive: false }
const COURSES = [ACTIVE, ARCHIVED, { ...ACTIVE, id: '15', name: '产后修复私教课' }]

const LIST_URL = /\/api\/courses(\?|$)/
const DETAIL_URL = /\/api\/courses\/\d+$/
const ACTIVE_URL = /\/api\/courses\/\d+\/active$/
const TAGS_URL = /\/api\/courses\/\d+\/tags(\?|$)/
const TAG_REMOVE_URL = /\/api\/courses\/\d+\/tags\/remove$/

type CourseRecord = typeof ACTIVE

function errorPayload(message: string, action: string, errorType: string, recordId: string | null = null, fields?: string[]) {
  return { message, action, errorType, requestId: null, recordId, ...(fields ? { fields } : {}) }
}

/** 列表拦截按地址栏参数过滤，让关键词与状态分段在页面上真实生效。 */
async function mockList(page: Page, options: { searches?: string[] } = {}): Promise<void> {
  await page.route(LIST_URL, async route => {
    // 创建模板与读取共用地址：写请求让给先注册的用例替身（Playwright 后注册的拦截先匹配），这里只应答读取。
    if (route.request().method() !== 'GET') return route.fallback()
    const url = new URL(route.request().url())
    options.searches?.push(url.search)
    const keyword = url.searchParams.get('keyword') ?? ''
    const isActive = url.searchParams.get('isActive')
    const items = COURSES.filter(course =>
      course.name.toLowerCase().includes(keyword.toLowerCase()) && (isActive === null || String(course.isActive) === isActive))
    await route.fulfill({ json: { items, total: items.length, page: Number(url.searchParams.get('page') ?? 1), pageSize: 20 } })
  })
}

async function openCourses(page: Page): Promise<void> {
  await signIn(page, ADMIN)
  await mockList(page)
  await page.goto('/admin/courses')
  await expect(page.locator('tbody tr')).toHaveCount(COURSES.length)
}

const primaryButton = (page: Page) => page.locator('.btn-primary:visible')

test('mock：列表渲染编号、名称、类型、默认时长、状态与创建时间，侧栏入口高亮', async ({ page }) => {
  await openCourses(page)
  await expect(page.getByRole('heading', { level: 1, name: '课程管理' })).toBeVisible()
  await expect(page.getByText('共 3 个模板')).toBeVisible()
  const header = page.locator('thead th')
  await expect(header).toHaveText(['模板编号', '名称', '类型', '默认时长', '状态', '创建时间'])
  const rows = page.locator('tbody tr')
  await expect(rows.nth(0)).toContainText('7')
  await expect(rows.nth(0)).toContainText('体态纠正私教课')
  await expect(rows.nth(0)).toContainText('私教')
  await expect(rows.nth(0)).toContainText('60 分钟')
  await expect(rows.nth(0)).toContainText('启用')
  await expect(rows.nth(1)).toContainText('已归档')
  const nav = page.getByRole('navigation', { name: '功能导航' })
  await expect(nav.getByRole('link', { name: '课程管理', exact: true })).toHaveAttribute('aria-current', 'page')
})

test('mock：名称关键词与状态分段写地址栏，刷新还原；清除筛选一并清掉草稿', async ({ page }) => {
  await signIn(page, ADMIN)
  const searches: string[] = []
  await mockList(page, { searches })
  await page.goto('/admin/courses')
  await expect(page.locator('tbody tr')).toHaveCount(3)
  expect(searches.at(-1)).toBe('?page=1&pageSize=20')

  await page.getByLabel('模板名称', { exact: true }).fill('减脂')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/keyword=/)
  await expect(page.locator('tbody tr')).toHaveCount(1)
  expect(searches.at(-1)).toContain('keyword=%E5%87%8F%E8%84%82')

  await page.getByRole('button', { name: '已归档', exact: true }).click()
  await expect(page).toHaveURL(/isActive=false/)
  await expect(page.locator('tbody tr')).toHaveCount(1)

  await page.reload()
  await expect(page.getByLabel('模板名称', { exact: true })).toHaveValue('减脂')
  await expect(page.getByRole('button', { name: '已归档', exact: true })).toHaveAttribute('aria-pressed', 'true')

  // 清除筛选前先留一个没提交的草稿，一并清掉。
  await page.getByLabel('模板名称', { exact: true }).fill('没提交的草稿')
  await page.getByRole('button', { name: '清除筛选', exact: true }).click()
  await expect(page).toHaveURL(/\/admin\/courses$/)
  await expect(page.getByLabel('模板名称', { exact: true })).toHaveValue('')
  await expect(page.locator('tbody tr')).toHaveCount(3)
})

test('mock：页码超出范围回到第 1 页并提示', async ({ page }) => {
  await signIn(page, ADMIN)
  // 第 99 页给一张越界空页；回第 1 页的请求先扣住，让「正在回到第 1 页」的提示稳定可见。
  let release!: () => void
  const gate = new Promise<void>(resolve => { release = resolve })
  await page.route(LIST_URL, async route => {
    const page_ = Number(new URL(route.request().url()).searchParams.get('page') ?? 1)
    if (page_ === 99) await route.fulfill({ json: { items: [], total: 40, page: 99, pageSize: 20 } })
    else {
      await gate
      await route.fulfill({ json: { items: COURSES, total: 40, page: 1, pageSize: 20 } })
    }
  })
  await page.goto('/admin/courses?page=99')
  await expect(page).toHaveURL(/\/admin\/courses$/)
  await expect(page.getByText('这一页没有课程模板记录')).toBeVisible()
  await expect(page.getByText('页码超出了范围，正在回到第 1 页。')).toBeVisible()
  release()
  await expect(page.locator('tbody tr')).toHaveCount(3)
})

test('mock：列表加载失败显示替换式错误，重试恢复；已有结果后的失败保留表格', async ({ page }) => {
  await signIn(page, ADMIN)
  let attempts = 0
  await page.route(LIST_URL, async route => {
    attempts += 1
    // 第 1 次：首次加载失败 → 替换式错误态；第 2 次：点「重试」恢复。
    // 第 3 次：打开详情后点「新建模板」让列表缓存失效的重新验证失败 → 保留表格的刷新失败态；第 4 次：点「重试」恢复。
    if (attempts === 1 || attempts === 3) return route.abort()
    await route.fulfill({ json: { items: COURSES, total: 3, page: 1, pageSize: 20 } })
  })
  await page.route(DETAIL_URL, route => route.fulfill({ json: ACTIVE }))
  await page.goto('/admin/courses')
  // 错误态的标题是 <h2>，按标题层级取。
  const alert = page.getByRole('alert')
  await expect(alert.locator('h2', { hasText: '课程模板加载失败' })).toBeVisible()
  await expect(alert).toContainText('暂时无法连接服务。请检查网络后重试。')
  await expect(page.locator('tbody')).toHaveCount(0)
  await alert.getByRole('button', { name: '重试', exact: true }).click()
  await expect(page.locator('tbody tr')).toHaveCount(3)

  // 已有结果后的后台刷新失败：换面板动作（详情开着点「新建模板」）让列表缓存失效重新验证，这次让它失败，
  // 表格与分页保留并在上方提示。（切分段是换查询键，占位数据下失败走的是替换式加载失败分支，到不了这一分支。）
  await page.locator('tbody tr').nth(0).click()
  await expect(page.locator('.course-panel')).toBeVisible()
  await page.getByRole('button', { name: '新建模板', exact: true }).click()
  const refresh = page.getByRole('alert')
  await expect(refresh.locator('h2', { hasText: '课程模板刷新失败' })).toBeVisible()
  await expect(page.locator('tbody tr')).toHaveCount(3)
  await expect(page.getByText('共 3 个模板')).toBeVisible()
  await refresh.getByRole('button', { name: '重试', exact: true }).click()
  await expect(page.locator('tbody tr')).toHaveCount(3)
})

test('mock：空库时主按钮在空状态卡，筛选无结果时给「清除筛选」', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, route => route.fulfill({ json: { items: [], total: 0, page: 1, pageSize: 20 } }))
  await page.goto('/admin/courses')
  await expect(page.getByText('还没有课程模板')).toBeVisible()
  await expect(primaryButton(page)).toHaveText('新建模板')
  await expect(page.locator('.state .btn-primary')).toHaveText('新建模板')

  await page.getByLabel('模板名称', { exact: true }).fill('zzz')
  await page.keyboard.press('Enter')
  await expect(page.getByText('没有找到匹配的课程模板')).toBeVisible()
  await expect(primaryButton(page)).toHaveText('新建模板')
  // 「清除筛选」有两个（筛选条与空状态卡）：点空状态卡里的那一个。
  await page.getByRole('status').getByRole('button', { name: '清除筛选', exact: true }).click()
  await expect(page.getByText('还没有课程模板')).toBeVisible()
})

test('mock：新建模板：前端校验不发请求，创建成功进入详情面板并刷新列表', async ({ page }) => {
  await signIn(page, ADMIN)
  const posts: Record<string, unknown>[] = []
  let listFetches = 0
  await page.route(LIST_URL, async route => {
    if (route.request().method() !== 'POST') {
      listFetches += 1
      await route.fulfill({ json: { items: COURSES, total: COURSES.length, page: 1, pageSize: 20 } })
      return
    }
    const body = route.request().postDataJSON() as Record<string, unknown>
    posts.push(body)
    await route.fulfill({ json: { ...ACTIVE, id: '21', name: String(body.name), durationMinutes: body.durationMinutes } })
  })
  await page.route(DETAIL_URL, route => route.fulfill({ json: { ...ACTIVE, id: '21' } }))
  await page.goto('/admin/courses')
  await expect(page.locator('tbody tr')).toHaveCount(3)
  const listBefore = listFetches

  await page.getByRole('button', { name: '新建模板', exact: true }).click()
  const form = page.locator('form.course-create')
  await expect(form).toBeVisible()
  // 前端校验不通过不发请求：空表单直接提交。
  await form.getByRole('button', { name: '创建模板', exact: true }).click()
  await expect(page.getByText('请填写课程名称。')).toBeVisible()
  await expect(page.getByText('请填写默认时长。')).toBeVisible()
  expect(posts).toHaveLength(0)

  // 校验失败后的滚动把出错字段所在的整块带到视口中部：两种宽度下第一个出错输入框都不被吸顶顶栏盖住。
  for (const [width, height] of [[1440, 900], [390, 844]] as const) {
    await page.setViewportSize({ width, height })
    await page.getByRole('textbox', { name: '课程名称', exact: true }).fill('')
    await page.getByRole('spinbutton', { name: '默认时长', exact: true }).fill('')
    await form.getByRole('button', { name: '创建模板', exact: true }).click()
    await expect(page.getByText('请填写课程名称。')).toBeVisible()
    const nameCenterHit = await page.getByRole('textbox', { name: '课程名称', exact: true })
      .evaluate((el) => {
        const box = el.getBoundingClientRect()
        return document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2) === el
      })
    expect(nameCenterHit, `${width} 宽下名称输入框中心不被吸顶顶栏盖住`).toBe(true)
    const [errorTop, topbarBottom] = await page.getByText('请填写课程名称。').evaluate((el) => {
      const topbar = document.querySelector('.topbar')
      return [el.getBoundingClientRect().top, topbar ? topbar.getBoundingClientRect().bottom : 0]
    })
    expect(errorTop, `${width} 宽下第一条错误说明在顶栏之下`).toBeGreaterThanOrEqual(topbarBottom)
  }
  await page.setViewportSize({ width: 1280, height: 720 })

  await page.getByRole('textbox', { name: '课程名称', exact: true }).fill('体态纠正私教课')
  await page.getByRole('spinbutton', { name: '默认时长', exact: true }).fill('60')
  await form.getByRole('button', { name: '创建模板', exact: true }).click()
  // 详情面板的标题是模板名。
  await expect(page.getByRole('heading', { name: '体态纠正私教课', exact: true })).toBeVisible()
  expect(posts).toHaveLength(1)
  expect(posts[0]).toEqual({ name: '体态纠正私教课', description: null, kind: 'private', durationMinutes: 60 })
  await expect(page.locator('.notice--ok')).toContainText('「体态纠正私教课」已建立，模板编号 21。')
  await expect(listFetches).toBeGreaterThan(listBefore)
})

test('mock：创建 422 字段错误显示行内说明，输入保留；修正后重新提交成功', async ({ page }) => {
  await signIn(page, ADMIN)
  let rejects = true
  await page.route(LIST_URL, async route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: { items: COURSES, total: COURSES.length, page: 1, pageSize: 20 } })
    return rejects
      ? route.fulfill({ status: 422, json: errorPayload('默认时长须为 1 至 150 的整数分钟', 'continue', 'ValidationError', null, ['durationMinutes']) })
      : route.fulfill({ json: { ...ACTIVE, id: '22', name: '拉伸放松私教课' } })
  })
  // 新建成功后面板按编号 22 拉详情：替身返回与服务端一致的资料，面板能渲染出来。
  await page.route(DETAIL_URL, route => route.fulfill({ json: { ...ACTIVE, id: '22', name: '拉伸放松私教课' } }))
  await openCourses(page)
  await page.getByRole('button', { name: '新建模板', exact: true }).click()
  await page.getByRole('textbox', { name: '课程名称', exact: true }).fill('拉伸放松私教课')
  await page.getByRole('spinbutton', { name: '默认时长', exact: true }).fill('500')
  await page.locator('form.course-create').getByRole('button', { name: '创建模板', exact: true }).click()
  // 行内错误显示在默认时长字段下，输入保留。
  await expect(page.getByText('默认时长须为 1 至 150 的整数分钟')).toBeVisible()
  await expect(page.getByRole('textbox', { name: '课程名称', exact: true })).toHaveValue('拉伸放松私教课')

  rejects = false
  await page.getByRole('spinbutton', { name: '默认时长', exact: true }).fill('45')
  await page.locator('form.course-create').getByRole('button', { name: '创建模板', exact: true }).click()
  await expect(page.getByRole('heading', { name: '拉伸放松私教课', exact: true })).toBeVisible()
  await expect(page.locator('.course-panel')).toContainText('拉伸放松私教课')
})

test('mock：创建结果待核实：重新确认按名称筛选列表，重新提交成功进入详情', async ({ page }) => {
  await signIn(page, ADMIN)
  const posts: Record<string, unknown>[] = []
  const searches: string[] = []
  await page.route(LIST_URL, async route => {
    if (route.request().method() !== 'POST') {
      const url = new URL(route.request().url())
      searches.push(url.search)
      const keyword = url.searchParams.get('keyword') ?? ''
      const items = COURSES.filter(course => course.name.toLowerCase().includes(keyword.toLowerCase()))
      await route.fulfill({ json: { items, total: items.length, page: 1, pageSize: 20 } })
      return
    }
    const body = route.request().postDataJSON() as Record<string, unknown>
    posts.push(body)
    if (posts.length === 1) await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
    else await route.fulfill({ json: { ...ACTIVE, id: '23', name: String(body.name) } })
  })
  await page.route(DETAIL_URL, route => route.fulfill({ json: { ...ACTIVE, id: '23' } }))
  await page.goto('/admin/courses')
  await expect(page.locator('tbody tr')).toHaveCount(3)
  await page.getByRole('button', { name: '新建模板', exact: true }).click()
  await page.getByRole('textbox', { name: '课程名称', exact: true }).fill('体态纠正私教课')
  await page.getByRole('spinbutton', { name: '默认时长', exact: true }).fill('60')
  await page.locator('form.course-create').getByRole('button', { name: '创建模板', exact: true }).click()
  await expect(page.getByText('创建结果待核实')).toBeVisible()
  await expect(page.getByText('上次提交没有收到明确结果，模板可能已经建立。点「重新确认」把列表按名称筛选，或点「取消」收起表单，列表同样按名称筛选；确认没有再重新填写，重复提交会建出两份同名模板。')).toBeVisible()
  await expect(page.getByRole('textbox', { name: '课程名称', exact: true })).toHaveValue('体态纠正私教课')

  // 重新确认：地址栏改成按提交名称筛选，列表真的按关键词重新请求。
  await page.getByRole('button', { name: '重新确认', exact: true }).click()
  await expect(page).toHaveURL(/keyword=/)
  await expect(page.getByText('下方列表已按名称「体态纠正私教课」筛选。列表里有这个模板就点开查看；确认没有，再用「重新提交」按原内容再提交一次。')).toBeVisible()
  expect(searches.at(-1)).toContain('keyword=')

  await page.getByRole('button', { name: '重新提交', exact: true }).click()
  await expect(page.getByRole('heading', { name: '体态纠正私教课', exact: true })).toBeVisible()
  expect(posts).toHaveLength(2)
})

test('mock：创建结果待核实未核对时离开本页：对话框是离开口径，「仍然离开」到目标页，回来后地址栏无筛选、面板不再出现', async ({ page }) => {
  await signIn(page, ADMIN)
  const posts: Record<string, unknown>[] = []
  await page.route(LIST_URL, async route => {
    if (route.request().method() !== 'POST') {
      await route.fulfill({ json: { items: COURSES, total: COURSES.length, page: 1, pageSize: 20 } })
      return
    }
    posts.push(route.request().postDataJSON() as Record<string, unknown>)
    await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
  })
  await page.goto('/admin/courses')
  await expect(page.locator('tbody tr')).toHaveCount(3)
  await page.getByRole('button', { name: '新建模板', exact: true }).click()
  await page.getByRole('textbox', { name: '课程名称', exact: true }).fill('体态纠正私教课')
  await page.getByRole('spinbutton', { name: '默认时长', exact: true }).fill('60')
  await page.locator('form.course-create').getByRole('button', { name: '创建模板', exact: true }).click()
  await expect(page.getByText('创建结果待核实')).toBeVisible()

  // 点侧栏另一个入口离开本页：对话框说明是离开口径，不再提「列表会按名称筛选」。
  await page.getByRole('link', { name: '排课管理' }).click()
  const dialog = page.locator('dialog')
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('离开后请先在列表里按名称核对，再决定是否重新提交。')
  await expect(dialog).not.toContainText('离开后列表会按这个模板的名称筛选')
  await dialog.getByRole('button', { name: '仍然离开', exact: true }).click()
  await expect(page).toHaveURL(/\/admin\/sessions$/)

  // 回到课程管理页：地址栏没有关键词筛选，待核实的面板不再出现。
  await page.getByRole('link', { name: '课程管理' }).click()
  await expect(page).toHaveURL(/\/admin\/courses$/)
  await expect(page.locator('tbody tr')).toHaveCount(3)
  await expect(page.locator('form.course-create')).toHaveCount(0)
  expect(posts).toHaveLength(1)
})

test('mock：创建结果未知带模板编号：按编号查详情比对，不一致停在待核实，一致按成功进详情', async ({ page }) => {
  await signIn(page, ADMIN)
  const posts: Record<string, unknown>[] = []
  await page.route(LIST_URL, async route => {
    if (route.request().method() !== 'POST') {
      await route.fulfill({ json: { items: COURSES, total: COURSES.length, page: 1, pageSize: 20 } })
      return
    }
    posts.push(route.request().postDataJSON() as Record<string, unknown>)
    // 提交阶段失败的 503 verify 带回新模板的编号：两次提交各带回一个。
    await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError', posts.length === 1 ? '23' : '24') })
  })
  await page.route(DETAIL_URL, async route => {
    const id = route.request().url().match(/\/api\/courses\/(\d+)$/)![1]!
    // 编号 23 的资料与提交的名称不一致；编号 24 的与提交一致。
    await route.fulfill({ json: id === '23' ? { ...ACTIVE, id: '23', name: '体态纠正私教课' } : { ...ACTIVE, id: '24', name: '拉伸放松私教课' } })
  })
  await page.goto('/admin/courses')
  await expect(page.locator('tbody tr')).toHaveCount(3)
  await page.getByRole('button', { name: '新建模板', exact: true }).click()
  await page.getByRole('textbox', { name: '课程名称', exact: true }).fill('拉伸放松私教课')
  await page.getByRole('spinbutton', { name: '默认时长', exact: true }).fill('60')
  await page.locator('form.course-create').getByRole('button', { name: '创建模板', exact: true }).click()

  // 自动按编号核实：查到的模板与提交内容不一致，停在待核实，不进详情；不一致时主按钮是「去列表核对」，「重新提交」不可用（置 aria-disabled，不用 disabled）。
  await expect(page.getByText('按模板编号 23 查到的模板与提交的内容不一致。点「去列表核对」收起表单，列表按提交的名称筛选；在列表里核对，确认没有再重新填写提交；重复提交会建出两份同名模板。')).toBeVisible()
  await expect(page.getByRole('heading', { name: '拉伸放松私教课', exact: true })).toHaveCount(0)
  await expect(page.locator('form.course-create').getByRole('button', { name: '重新提交', exact: true })).toHaveAttribute('aria-disabled', 'true')
  const goCheck = page.getByRole('button', { name: '去列表核对', exact: true })
  await expect(goCheck).toHaveClass(/btn-primary/)
  await expect(page.getByRole('button', { name: '重新确认', exact: true })).toHaveClass(/btn-secondary/)

  // 「重新确认」再查一次：编号 23 的资料仍与提交不一致，停在同一个结论。
  await page.getByRole('button', { name: '重新确认', exact: true }).click()
  await expect(page.getByText(/按模板编号 23 查到的模板与提交的内容不一致/).first()).toBeVisible()

  // 「去列表核对」收起表单并把列表按提交的名称筛选（不弹确认）；清除筛选后重新打开面板再提交，这次带回的编号查到一致的内容，按成功处理进入详情面板。
  await goCheck.click()
  await expect(page.locator('form.course-create')).toHaveCount(0)
  await expect(page).toHaveURL(/keyword=/)
  await page.getByRole('button', { name: '清除筛选', exact: true }).click()
  await expect(page.locator('tbody tr')).toHaveCount(3)
  await page.getByRole('button', { name: '新建模板', exact: true }).click()
  await page.getByRole('textbox', { name: '课程名称', exact: true }).fill('拉伸放松私教课')
  await page.getByRole('spinbutton', { name: '默认时长', exact: true }).fill('60')
  await page.locator('form.course-create').getByRole('button', { name: '创建模板', exact: true }).click()
  await expect(page.getByRole('heading', { name: '拉伸放松私教课', exact: true })).toBeVisible()
  await expect(page.locator('.notice--ok')).toContainText('「拉伸放松私教课」已建立，模板编号 24。')
  expect(posts).toHaveLength(2)
  expect(posts[0]).toEqual({ name: '拉伸放松私教课', description: null, kind: 'private', durationMinutes: 60 })
  expect(posts[1]).toEqual(posts[0])
})

test('mock：点行打开详情面板再收起，焦点回到原来那一行；详情 404 显示「没有找到这个模板」', async ({ page }) => {
  await openCourses(page)
  await page.route(DETAIL_URL, route => route.fulfill({ json: ARCHIVED }))
  await page.locator('tbody tr').nth(1).click()
  const panel = page.locator('.course-panel')
  await expect(panel).toBeVisible()
  await expect(panel).toContainText('减脂体能课')

  await panel.getByRole('button', { name: '收起', exact: true }).click()
  await expect(panel).toHaveCount(0)
  await expect(page.locator('tbody tr').nth(1)).toBeFocused()

  // 下一次详情请求 404：替换成「没有找到这个模板」。
  await page.route(DETAIL_URL, route => route.fulfill({ status: 404, json: errorPayload('课程模板不存在', 'continue', 'NotFoundError') }))
  await page.locator('tbody tr').nth(0).click()
  const alert = page.getByRole('alert')
  await expect(alert.getByRole('heading', { name: '没有找到这个模板' })).toBeVisible()
  await expect(alert).toContainText('这个课程模板不存在，请从列表重新进入。')
  await alert.getByRole('button', { name: '返回列表', exact: true }).click()
  await expect(page.locator('.course-panel')).toHaveCount(0)
})

test('mock：归档模板：确认对话框写明目标与后果，成功后详情与列表同步为已归档', async ({ page }) => {
  await signIn(page, ADMIN)
  const activeCalls: unknown[] = []
  let listFetches = 0
  await page.route(LIST_URL, async route => {
    if (route.request().method() !== 'POST') {
      listFetches += 1
      await route.fulfill({ json: { items: COURSES, total: COURSES.length, page: 1, pageSize: 20 } })
      return
    }
    await route.abort()
  })
  await page.route(DETAIL_URL, route => route.fulfill({ json: ACTIVE }))
  await page.route(ACTIVE_URL, async route => {
    activeCalls.push(route.request().postDataJSON())
    await route.fulfill({ json: { ...ACTIVE, isActive: false } })
  })
  await page.goto('/admin/courses')
  await expect(page.locator('tbody tr')).toHaveCount(3)
  const listBefore = listFetches

  await page.locator('tbody tr').nth(0).click()
  const panel = page.locator('.course-panel')
  await expect(panel).toBeVisible()
  await panel.getByRole('button', { name: '归档模板', exact: true }).click()
  const dialog = page.locator('dialog')
  await expect(dialog.getByRole('heading', { name: '归档模板？' })).toBeVisible()
  await expect(dialog).toContainText('将归档「体态纠正私教课」（模板编号 7）。归档后不能再据此新排课，已有课次与预约保留；之后可以恢复。')
  await dialog.getByRole('button', { name: '确认归档', exact: true }).click()

  await expect(activeCalls).toEqual([{ isActive: false }])
  await expect(page.locator('.notice--ok')).toContainText('「体态纠正私教课」已归档，不能再据此新排课；之后可以恢复。')
  await expect(panel).toContainText('已归档')
  await expect(primaryButton(page)).toHaveText('恢复模板')
  // 详情的成功处理让列表缓存失效并重取。
  await expect(listFetches).toBeGreaterThan(listBefore)
})

test('mock：恢复模板：确认后恢复，主按钮随状态切换', async ({ page }) => {
  await signIn(page, ADMIN)
  const activeCalls: unknown[] = []
  await page.route(LIST_URL, route => route.fulfill({ json: { items: COURSES, total: COURSES.length, page: 1, pageSize: 20 } }))
  await page.route(DETAIL_URL, route => route.fulfill({ json: ARCHIVED }))
  await page.route(ACTIVE_URL, async route => {
    activeCalls.push(route.request().postDataJSON())
    await route.fulfill({ json: { ...ARCHIVED, isActive: true } })
  })
  await page.goto('/admin/courses')
  await page.locator('tbody tr').nth(1).click()
  const panel = page.locator('.course-panel')
  await expect(panel).toBeVisible()
  await expect(primaryButton(page)).toHaveText('恢复模板')

  await panel.getByRole('button', { name: '恢复模板', exact: true }).click()
  const dialog = page.locator('dialog')
  await expect(dialog.getByRole('heading', { name: '恢复模板？' })).toBeVisible()
  await expect(dialog).toContainText('将恢复「减脂体能课」（模板编号 12）。恢复后可以重新据此排课。')
  await dialog.getByRole('button', { name: '确认恢复', exact: true }).click()

  await expect(activeCalls).toEqual([{ isActive: true }])
  await expect(page.locator('.notice--ok')).toContainText('「减脂体能课」已恢复，可以重新据此排课。')
  await expect(panel).toContainText('启用')
  // 启用模板的查看态没有主按钮。
  await expect(primaryButton(page)).toHaveCount(0)
})

test('mock：修改模板：保存后回到查看态并刷新详情与列表；有改动时取消先弹确认', async ({ page }) => {
  await signIn(page, ADMIN)
  const puts: Record<string, unknown>[] = []
  let listFetches = 0
  await page.route(LIST_URL, async route => {
    listFetches += 1
    await route.fulfill({ json: { items: COURSES, total: COURSES.length, page: 1, pageSize: 20 } })
  })
  // 详情与保存共用地址（保存是 PUT /courses/7）：服务端保存后返回自己的 View（用例里时长被服务端改写为 90），
  // 面板渲染的是服务端返回的资料而不是本地输入；详情缓存由面板自己写入这份返回。
  const detail = { ...ACTIVE }
  await page.route(DETAIL_URL, async route => {
    if (route.request().method() === 'PUT') {
      const body = route.request().postDataJSON() as Record<string, unknown>
      puts.push(body)
      Object.assign(detail, body, { durationMinutes: 90, updatedAt: '2026-11-02T02:00:00Z' })
      await route.fulfill({ json: detail })
      return
    }
    await route.fulfill({ json: detail })
  })
  await page.goto('/admin/courses')
  await page.locator('tbody tr').nth(0).click()
  const panel = page.locator('.course-panel')
  await expect(panel).toBeVisible()
  const listBefore = listFetches

  await panel.getByRole('button', { name: '修改模板', exact: true }).click()
  const form = page.locator('form.course-edit')
  await expect(form).toBeVisible()
  await page.getByRole('textbox', { name: '课程名称', exact: true }).fill('体态纠正强化课')

  // 有未保存的改动：取消先弹确认，「取消」留在编辑态。
  await form.getByRole('button', { name: '取消', exact: true }).click()
  const dialog = page.locator('dialog')
  await expect(dialog.getByRole('heading', { name: '放弃已修改的内容？' })).toBeVisible()
  await dialog.getByRole('button', { name: '取消', exact: true }).click()
  await expect(form).toBeVisible()

  await form.getByRole('button', { name: '保存', exact: true }).click()
  expect(puts).toEqual([{ name: '体态纠正强化课', description: null, kind: 'private', durationMinutes: 60 }])
  await expect(page.locator('.notice--ok')).toContainText('「体态纠正强化课」的资料已保存。之后的排课按新的内容，已有课次的时间与时长不变。')
  await expect(panel).toContainText('体态纠正强化课')
  await expect(panel).toContainText('90 分钟')
  await expect(listFetches).toBeGreaterThan(listBefore)
})

test('mock：归档结果待核实：按模板编号核实，与目标一致按成功处理，不一致停在待核实', async ({ page }) => {
  await signIn(page, ADMIN)
  const activeCalls: unknown[] = []
  // 详情按调用次数给不同状态：初始是启用，之后的核实都返回已归档。
  let detailCalls = 0
  await page.route(LIST_URL, route => route.fulfill({ json: { items: COURSES, total: COURSES.length, page: 1, pageSize: 20 } }))
  await page.route(DETAIL_URL, async route => {
    detailCalls += 1
    await route.fulfill({ json: detailCalls === 1 ? ACTIVE : { ...ACTIVE, isActive: false } })
  })
  await page.route(ACTIVE_URL, async route => {
    activeCalls.push(route.request().postDataJSON())
    // 503 verify：recordId 由后端事务回填为模板编号。
    await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError', '7') })
  })
  await page.goto('/admin/courses')
  await page.locator('tbody tr').nth(0).click()
  const panel = page.locator('.course-panel')
  await expect(panel).toBeVisible()

  // 归档：结果未知后按编号自动核实，核实结果与目标一致 → 按成功处理。
  await panel.getByRole('button', { name: '归档模板', exact: true }).click()
  await page.locator('dialog').getByRole('button', { name: '确认归档', exact: true }).click()
  await expect(page.locator('.notice--ok')).toContainText('已归档')
  await expect(page.locator('.notice--warn')).toHaveCount(0)
  expect(activeCalls).toHaveLength(1)

  // 恢复：核实结果仍是已归档（没恢复成）→ 停在待核实；不一致时主按钮跟着结论走，「重新提交」升为主。
  // 提示条标题是 <p class="notice__title"> 不是 heading，按文字断言。
  await panel.getByRole('button', { name: '恢复模板', exact: true }).click()
  await page.locator('dialog').getByRole('button', { name: '确认恢复', exact: true }).click()
  await expect(page.locator('.notice--warn .notice__title')).toHaveText('恢复结果待核实')
  await expect(page.getByText('刚刚查询过，这个模板仍是已归档状态。要恢复就点「重新提交」。')).toBeVisible()
  const resubmitBtn = panel.getByRole('button', { name: '重新提交', exact: true })
  await expect(resubmitBtn).toBeVisible()
  await expect(resubmitBtn).toHaveClass(/btn-primary/)
  await expect(panel.getByRole('button', { name: '重新确认', exact: true })).toHaveClass(/btn-secondary/)
  expect(activeCalls).toEqual([{ isActive: false }, { isActive: true }])
})

test('mock：非管理员直接访问转到无权访问页，不发课程接口请求', async ({ page }) => {
  const courseRequests: string[] = []
  page.on('request', request => {
    if (/\/api\/courses/.test(request.url())) courseRequests.push(request.url())
  })
  await signIn(page, RECEPTIONIST)
  await page.goto('/admin/courses')
  await expect(page).toHaveURL(/\/forbidden$/)
  await expect(page.getByRole('heading', { level: 1, name: '无权访问' })).toBeVisible()
  await expect(page.getByText('当前账号无法进入此页面，请从菜单选择可用功能。')).toBeVisible()
  expect(courseRequests).toEqual([])
})

// ===== 课程标签分区（详情面板内） =====

const tagOf = (tag: string) => ({ courseId: '7', tag, createdAt: CREATED })

/** 标签分页拦截：模板 7 给 25 个标签（两页），其他模板给空页；全量核实（pageSize=100）同样走这里。 */
async function mockTags(page: Page, options: { addReplies?: Array<unknown>; removeReplies?: Array<unknown> } = {}): Promise<{ adds: string[]; removes: string[]; tagSearches: string[] }> {
  const adds: string[] = []
  const removes: string[] = []
  const tagSearches: string[] = []
  let addIndex = 0
  let removeIndex = 0
  await page.route(TAGS_URL, async route => {
    const request = route.request()
    const url = new URL(request.url())
    const courseId = url.pathname.match(/\/api\/courses\/(\d+)\/tags/)![1]!
    if (request.method() === 'POST') {
      const body = request.postDataJSON() as { tag: string }
      adds.push(body.tag)
      const reply = options.addReplies?.[addIndex]
      addIndex += 1
      // Response 只用来表达「带状态的失败」，错误体给一份通用说明。
      if (reply instanceof Response) return route.fulfill({ status: reply.status, json: { message: '请求被拒绝。', action: 'continue', errorType: 'RequestRejectedError', requestId: null, recordId: null } })
      if (reply) return route.fulfill({ json: reply })
      return route.fulfill({ json: { courseId, tag: body.tag, createdAt: CREATED } })
    }
    tagSearches.push(url.search)
    const pageNumber = Number(url.searchParams.get('page') ?? 1)
    const pageSize = Number(url.searchParams.get('pageSize') ?? 20)
    if (courseId !== '7') return route.fulfill({ json: { items: [], total: 0, page: pageNumber, pageSize } })
    const all = Array.from({ length: 25 }, (_, index) => tagOf(`tag-${String(index).padStart(2, '0')}`))
    const items = all.slice((pageNumber - 1) * pageSize, pageNumber * pageSize)
    return route.fulfill({ json: { items, total: all.length, page: pageNumber, pageSize } })
  })
  await page.route(TAG_REMOVE_URL, async route => {
    const body = route.request().postDataJSON() as { tag: string }
    removes.push(body.tag)
    const reply = options.removeReplies?.[removeIndex]
    removeIndex += 1
    if (reply instanceof Response) return route.fulfill({ status: reply.status, json: { message: '只有管理员可以维护课程标签。', action: 'continue', errorType: 'PermissionDeniedError', requestId: null, recordId: null } })
    if (reply) return route.fulfill({ json: reply })
    return route.fulfill({ json: { courseId: '7', tag: body.tag, removed: true } })
  })
  return { adds, removes, tagSearches }
}

test('mock：标签分区翻页留在面板内，换目标模板回到第 1 页', async ({ page }) => {
  await page.route(DETAIL_URL, async route => {
    const id = route.request().url().match(/\/api\/courses\/(\d+)$/)![1]!
    await route.fulfill({ json: id === '7' ? ACTIVE : { ...ACTIVE, id: '15', name: '产后修复私教课' } })
  })
  const { tagSearches } = await mockTags(page)
  await openCourses(page)

  await page.locator('tbody tr').nth(0).click()
  const panel = page.locator('.course-panel')
  const tags = panel.locator('.course-tags')
  await expect(tags).toBeVisible()
  await expect(page.getByRole('heading', { level: 3, name: '课程标签' })).toBeVisible()
  await expect(tags.locator('tbody tr')).toHaveCount(20)
  await expect(tags).toContainText('共 25 个标签')

  // 翻到第 2 页：请求带 page=2，面板内渲染 5 行。
  await tags.getByRole('button', { name: '下一页', exact: true }).click()
  await expect(tags.locator('tbody tr')).toHaveCount(5)
  expect(tagSearches.at(-1)).toContain('page=2')

  // 换目标模板：面板按编号整建重建，模板 15 的标签查询直接成功；分区回到第 1 页重新请求，显示空列表。
  // 行选择限定在课程表格：面板里的标签表格也有 tbody，不限定会点进标签行。
  await page.locator('.course-table tbody tr').nth(2).click()
  await expect(panel).toContainText('产后修复私教课')
  await expect(tags.locator('tbody tr')).toHaveCount(0)
  expect(tagSearches.at(-1)).toContain('page=1')
})

test('mock：添加标签：格式不合法不发请求；成功后清空输入、显示提示并刷新列表', async ({ page }) => {
  await page.route(DETAIL_URL, route => route.fulfill({ json: ACTIVE }))
  const { adds } = await mockTags(page)
  await openCourses(page)
  await page.locator('tbody tr').nth(0).click()
  const tags = page.locator('.course-tags')
  await expect(tags).toBeVisible()

  const input = page.getByLabel('新标签', { exact: true })
  await input.fill('Bad Tag')
  await tags.getByRole('button', { name: '添加标签', exact: true }).click()
  await expect(page.getByText('标签须为 1～32 位小写字母、数字、下划线或短横线，并以字母开头。')).toBeVisible()
  expect(adds).toEqual([])

  await input.fill('core-strength')
  await tags.getByRole('button', { name: '添加标签', exact: true }).click()
  expect(adds).toEqual(['core-strength'])
  await expect(page.locator('.course-tags .notice--ok')).toContainText('「core-strength」已添加到「体态纠正私教课」。')
  await expect(input).toHaveValue('')
  // 列表缓存失效后重取：新标签出现在表格里。
  await expect(tags.locator('tbody tr').first()).toContainText('tag-00')
})

test('mock：添加标签 409：提示重复并刷新列表，输入保留方便对照', async ({ page }) => {
  await page.route(DETAIL_URL, route => route.fulfill({ json: ACTIVE }))
  const { adds, tagSearches } = await mockTags(page, {
    addReplies: [new Response(null, { status: 409 }), { message: '该课程已存在相同标签。', action: 'continue', errorType: 'ConflictError', requestId: null, recordId: null } as never],
  })
  await openCourses(page)
  await page.locator('tbody tr').nth(0).click()
  const tags = page.locator('.course-tags')
  await expect(tags).toBeVisible()
  const searchesBefore = tagSearches.length

  await page.getByLabel('新标签', { exact: true }).fill('tag-00')
  await tags.getByRole('button', { name: '添加标签', exact: true }).click()
  expect(adds).toEqual(['tag-00'])
  await expect(page.locator('.course-tags .notice--err')).toContainText('该课程已存在相同标签。列表已刷新，可以直接使用已有标签。')
  await expect(page.getByLabel('新标签', { exact: true })).toHaveValue('tag-00')
  // 失效重取：标签请求比打开面板时多。
  expect(tagSearches.length).toBeGreaterThan(searchesBefore)
})

test('mock：移除标签：确认对话框写明后果；removed=false 按信息提示；失败保留列表', async ({ page }) => {
  await page.route(DETAIL_URL, route => route.fulfill({ json: ACTIVE }))
  const { removes } = await mockTags(page, {
    removeReplies: [
      { courseId: '7', tag: 'tag-00', removed: true } as never,
      { courseId: '7', tag: 'tag-01', removed: false } as never,
      new Response(null, { status: 403 }),
    ],
  })
  await openCourses(page)
  await page.locator('tbody tr').nth(0).click()
  const tags = page.locator('.course-tags')
  await expect(tags).toBeVisible()

  // 行内移除按钮的可访问名称带标签名（aria-label），多行之间可以区分。
  const removeButtonOf = (tag: string) =>
    tags.locator('tbody tr').filter({ hasText: tag }).getByRole('button', { name: `移除标签 ${tag}` })

  // 移除成功：对话框写明标签与后果。
  await removeButtonOf('tag-00').click()
  const dialog = page.locator('dialog')
  await expect(dialog.getByRole('heading', { name: '移除标签？' })).toBeVisible()
  await expect(dialog).toContainText('将从「体态纠正私教课」移除标签「tag-00」。移除后推荐课程时不再按这个标签匹配；之后可以重新添加。')
  await dialog.getByRole('button', { name: '确认移除', exact: true }).click()
  await expect(page.locator('.course-tags .notice--ok')).toContainText('「tag-00」已从「体态纠正私教课」移除。')

  // 标签已经不在（removed=false）：按信息提示条说明并刷新。
  await removeButtonOf('tag-01').click()
  await dialog.getByRole('button', { name: '确认移除', exact: true }).click()
  await expect(page.locator('.course-tags .notice--info')).toContainText('标签「tag-01」已经不在这个模板上，列表已刷新。')

  // 403：分区提示条显示后端说明原文，列表保留。
  await removeButtonOf('tag-02').click()
  await dialog.getByRole('button', { name: '确认移除', exact: true }).click()
  await expect(page.locator('.course-tags .notice--err')).toBeVisible()
  await expect(tags.locator('tbody tr')).toHaveCount(20)
  expect(removes).toEqual(['tag-00', 'tag-01', 'tag-02'])
})

test('mock：添加结果待核实：自动按全量列表比对，一致按成功；不一致停在待核实，重新提交遇 409 退出', async ({ page }) => {
  await page.route(DETAIL_URL, route => route.fulfill({ json: ACTIVE }))
  const adds: string[] = []
  let verifyCalls = 0
  await page.route(TAGS_URL, async route => {
    const request = route.request()
    const url = new URL(request.url())
    if (request.method() === 'POST') {
      adds.push((request.postDataJSON() as { tag: string }).tag)
      // 两次「添加标签」都提交结果未知（503 verify）分别走向一致与不一致；「重新提交」是第三次，返回 409（上一次已生效）。
      if (adds.length < 3) return route.fulfill({ status: 503, json: { message: '提交结果未知，请核实', action: 'verify', errorType: 'OutcomeUnknownError', requestId: null, recordId: null } })
      return route.fulfill({ status: 409, json: { message: '该课程已存在相同标签。', action: 'continue', errorType: 'ConflictError', requestId: null, recordId: null } })
    }
    // 自动核实走全量（pageSize=100）：第一次查到目标标签（比对一致），第二次查不到（停在待核实）。
    if (url.searchParams.get('pageSize') === '100') {
      verifyCalls += 1
      const present = verifyCalls === 1
      return route.fulfill({ json: { items: present ? [tagOf('fresh-tag')] : [], total: present ? 1 : 0, page: 1, pageSize: 100 } })
    }
    return route.fulfill({ json: { items: [], total: 0, page: Number(url.searchParams.get('page') ?? 1), pageSize: 20 } })
  })
  await openCourses(page)
  await page.locator('tbody tr').nth(0).click()
  const tags = page.locator('.course-tags')
  await expect(tags).toBeVisible()

  // 第一次添加：503 → 待核实 → 全量比对一致 → 按成功处理并提示经核实确认。
  await page.getByLabel('新标签', { exact: true }).fill('fresh-tag')
  await tags.getByRole('button', { name: '添加标签', exact: true }).click()
  await expect(page.locator('.course-tags .notice--ok')).toContainText('结果经重新确认核实')
  await expect(page.locator('.course-tags .notice--warn')).toHaveCount(0)
  expect(adds).toEqual(['fresh-tag'])

  // 第二次添加：503 → 待核实 → 全量比对不一致 → 停在待核实，主按钮让渡且跟着结论走：「重新提交」升为主。
  await page.getByLabel('新标签', { exact: true }).fill('missing-tag')
  await tags.getByRole('button', { name: '添加标签', exact: true }).click()
  // 待核实提示条的标题是 <p class="notice__title">，不是 heading。
  await expect(page.locator('.course-tags .notice--warn .notice__title')).toHaveText('添加结果待核实')
  await expect(page.getByText('刚刚查询过，这个模板上还没有标签「missing-tag」。要添加就点「重新提交」。')).toBeVisible()
  const resubmitTag = tags.getByRole('button', { name: '重新提交', exact: true })
  await expect(resubmitTag).toBeVisible()
  await expect(resubmitTag).toHaveClass(/btn-primary/)
  await expect(tags.getByRole('button', { name: '重新确认', exact: true })).toHaveClass(/btn-secondary/)

  // 重新提交：409（上一次已生效）→ 退出待核实，显示重复提示。
  await tags.getByRole('button', { name: '重新提交', exact: true }).click()
  await expect(page.locator('.course-tags .notice--err')).toContainText('该课程已存在相同标签。列表已刷新，可以直接使用已有标签。')
  await expect(page.locator('.course-tags .notice--warn')).toHaveCount(0)
})

test('mock：课程标签分区窄屏卡片布局——390 时间不被「移除」盖住、无横向滚动，1440 三列对齐且操作列固定 120', async ({ page }) => {
  // 标签允许 1～32 位：一条普通标签加一条最长的标签，验证折卡片后两种行的时间文字都完整可见。
  const longTag = 'abcdefghijklmnopqrstuvwxyz-abcde'
  await signIn(page, ADMIN)
  await mockList(page)
  await page.route(DETAIL_URL, route => route.fulfill({ json: ACTIVE }))
  await page.route(TAGS_URL, route => route.fulfill({
    json: { items: [{ tag: 'fat-loss', createdAt: CREATED }, { tag: longTag, createdAt: CREATED }], total: 2, page: 1, pageSize: 20 },
  }))
  await page.goto('/admin/courses')
  await page.locator('tbody tr').nth(0).click()
  const tags = page.locator('.course-tags')
  await expect(tags).toBeVisible()

  // 390：每行折成两排——标签独占第一排，添加时间与「移除」并排在第二排；「移除」不压到时间文字上，时间不截断，页面无横向滚动。
  await page.setViewportSize({ width: 390, height: 844 })
  const rows = page.locator('.course-tag-table tbody tr')
  await expect(rows).toHaveCount(2)
  const checked = await page.evaluate(() =>
    [...document.querySelectorAll('.course-tag-table tbody tr')].map(tr => {
      const time = tr.querySelector('td.c-tagged') as HTMLElement
      const button = tr.querySelector('td.c-act button')!
      return {
        clear: button.getBoundingClientRect().left >= time.getBoundingClientRect().right - 1,
        fit: time.scrollWidth <= time.clientWidth + 1,
      }
    }))
  expect(checked, '普通行与长标签行的时间都不被「移除」盖住且文字完整').toEqual([
    { clear: true, fit: true },
    { clear: true, fit: true },
  ])
  const [scrollWidth, clientWidth] = await page.evaluate(() =>
    [document.documentElement.scrollWidth, document.documentElement.clientWidth])
  expect(scrollWidth, '390 无页面级横向滚动').toBe(clientWidth)

  // 1440：仍是表格——表头与两行数据的同列左缘一致（三列对齐），「操作」列固定 120。
  await page.setViewportSize({ width: 1440, height: 900 })
  const layout = await page.evaluate(() => {
    const table = document.querySelector('.course-tag-table')!
    const head = [...table.querySelectorAll('thead th')].map(cell => cell.getBoundingClientRect().left)
    const rows = [...table.querySelectorAll('tbody tr')].map(tr =>
      [...tr.querySelectorAll('td')].map(cell => cell.getBoundingClientRect().left))
    const actions = [...table.querySelectorAll('tbody td:last-child')].map(cell => cell.getBoundingClientRect().width)
    return { head, rows, actions }
  })
  for (const rowLefts of layout.rows) {
    for (const [column, left] of rowLefts.entries()) {
      expect(Math.abs(left - layout.head[column]!), `1440 第 ${column + 1} 列表头与数据行对齐`).toBeLessThanOrEqual(1)
    }
  }
  for (const actionWidth of layout.actions) {
    expect(actionWidth, '1440 操作列固定 120').toBeGreaterThanOrEqual(110)
    expect(actionWidth, '1440 操作列固定 120').toBeLessThanOrEqual(125)
  }
})

test('mock：抽屉打开期间弹出课程建档的离开确认对话框时，Esc 只关对话框、抽屉不动，再按 Esc 才关抽屉', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await signIn(page, ADMIN)
  await mockList(page)
  // 提交得到 503 verify 且不带编号：停在待核实（没有可核实的编号），此时经侧栏离开会弹确认对话框。
  await page.route(LIST_URL, async route => {
    if (route.request().method() !== 'POST') return route.fallback()
    await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
  })
  await openCourses(page)
  // 新建面板提交一次进入「创建结果待核实」；填写态离开本页不弹确认（只有待核实态拦）。
  await page.getByRole('button', { name: '新建模板', exact: true }).click()
  await page.getByRole('textbox', { name: '课程名称', exact: true }).fill('拉伸放松私教课')
  await page.getByRole('spinbutton', { name: '默认时长', exact: true }).fill('60')
  await page.locator('form.course-create').getByRole('button', { name: '创建模板', exact: true }).click()
  await expect(page.locator('.course-create .notice--warn')).toBeVisible()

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

test('mock：390 已滚动的列表进入编辑态：焦点在名称输入框，输入框与标签都不被吸顶顶栏盖住', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.route(DETAIL_URL, route => route.fulfill({ json: ACTIVE }))
  await openCourses(page)

  // 列表滚到底部点最后一行：面板展开在表格上方，编辑表单随后替换查看态——名称输入框可能已在视口内但被吸顶顶栏盖住，浏览器的聚焦滚动这时不滚。
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
  await page.locator('tbody tr').nth(COURSES.length - 1).click()
  const panel = page.locator('.course-panel')
  await expect(panel).toBeVisible()
  await panel.getByRole('button', { name: '修改模板', exact: true }).click()
  await expect(page.locator('form.course-edit')).toBeVisible()

  const read = await page.evaluate(() => {
    const topbar = document.querySelector('.topbar')
    const input = document.querySelector<HTMLElement>('form.course-edit input[name="name"]')
    const label = [...document.querySelectorAll('form.course-edit label')].find(el => el.textContent?.includes('课程名称'))
    const box = (el: Element) => el.getBoundingClientRect()
    // 中心点的命中测试：元素被吸顶顶栏盖住时，命中的是顶栏里的元素而不是它自身。
    const hitSelf = (el: Element) => {
      const b = box(el)
      const seen = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2)
      return seen !== null && (seen === el || el.contains(seen))
    }
    return {
      focused: input !== null && document.activeElement === input,
      inputTop: input ? box(input).top : -1,
      topbarBottom: topbar ? box(topbar).bottom : -1,
      inputHit: input ? hitSelf(input) : false,
      labelHit: label ? hitSelf(label) : false,
    }
  })
  expect(read.focused, '进入编辑态后焦点在名称输入框').toBe(true)
  expect(read.inputTop, '名称输入框的上缘不低于吸顶顶栏的下缘').toBeGreaterThanOrEqual(read.topbarBottom)
  expect(read.inputHit, '名称输入框中心命中自身（不被顶栏盖住）').toBe(true)
  expect(read.labelHit, '「课程名称」标签中心命中自身（不被顶栏盖住）').toBe(true)
})
