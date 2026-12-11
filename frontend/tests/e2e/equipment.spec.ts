import { expect, test, type Page } from '@playwright/test'
import { signIn } from './support'

// 器械管理页面的浏览器用例（模拟接口）：
// 用 page.route() 拦截 /api/equipment 族接口，核对列表、筛选、详情、建档、修改、报修、完成维修与报废的整条回路。
// 响应形状按合同 EquipmentView / MaintenanceView 与错误体；模拟数据的切换放在触发请求的 route 回调里、fulfill 之后。
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const MEMBER = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const CREATED = '2026-11-30T02:00:00Z'
const UPDATED = '2026-12-01T08:00:00Z'
const REPORTED = '2026-12-02T02:30:00Z'
const RESOLVED = '2026-12-03T09:00:00Z'

// 三件器械：可用、维修中、已报废各一；编号含一个超过 2^53 的（前端按十进制字符串处理）。
const TREADMILL = { id: '9007199254740993', assetCode: 'TM-01', name: '跑步机 01', location: '一楼有氧区', status: 'available', createdAt: CREATED, updatedAt: UPDATED }
const DUMBBELL = { id: '6', assetCode: 'DB-02', name: '可调哑铃架', location: '二楼力量区', status: 'maintenance', createdAt: CREATED, updatedAt: UPDATED }
const BENCH = { id: '11', assetCode: 'BB-07', name: '卧推架', location: '一楼力量区', status: 'retired', createdAt: CREATED, updatedAt: UPDATED }
const EQUIPMENT = [TREADMILL, DUMBBELL, BENCH]

// 两条维修记录：一条未完成（挂在维修中的哑铃架上）、一条已完成。
const OPEN_RECORD = { id: '35', equipmentId: '6', description: '二层托架变形，放不下哑铃。', reportedAt: REPORTED, resolvedAt: null, operatorId: '7', resolvedBy: null }
const DONE_RECORD = { id: '34', equipmentId: '6', description: '调节销卡死。', reportedAt: REPORTED, resolvedAt: RESOLVED, operatorId: '3', resolvedBy: '4' }

const LIST_URL = /\/api\/equipment(\?|$)/
// 详情：/api/equipment/ 后跟编号结尾，不匹配 maintenance、faults、retire 等子路径。
const DETAIL_URL = /\/api\/equipment\/\d+$/
const MAINTENANCE_URL = /\/api\/equipment\/\d+\/maintenance(\?|$)/
const FAULTS_URL = /\/api\/equipment\/\d+\/faults$/
const FINISH_URL = /\/api\/equipment\/\d+\/maintenance\/\d+\/finish$/
const RETIRE_URL = /\/api\/equipment\/\d+\/retire$/
// 按请求编号查报修：/api/equipment/faults/by-request/<UUID>（8-4-4-4-12）。
const BY_REQUEST_URL = /\/api\/equipment\/faults\/by-request\/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/

/**
 * 组装错误体。`requestId` 默认为 null：建档、修改、报废、完成维修的命令本来就不带请求编号；
 * 报修的 503 模拟要带上请求体里的 requestId，依据是后端合同结果未知的响应同时带提交的 requestId。
 */
function errorPayload(message: string, action: string, errorType: string, fields?: string[]) {
  return { message, action, errorType, requestId: null, recordId: null, ...(fields ? { fields } : {}) }
}

function listPage<T>(items: T[], total = items.length, page = 1, pageSize = 20) {
  return { items, total, page, pageSize }
}

function rows(page: Page) {
  return page.locator('tbody tr')
}

/** 拦列表 GET，按 URL 的 keyword 与 status 过滤样例器械（子串匹配，同后端 keyword 语义）；items 用 getter 以便状态翻转后生效。 */
async function mockEquipmentList(page: Page, getItems: () => object[] = () => EQUIPMENT): Promise<void> {
  await page.route(LIST_URL, route => {
    if (route.request().method() !== 'GET') return route.fulfill({ status: 405, json: errorPayload('方法不允许', 'continue', 'HttpError') })
    const url = new URL(route.request().url())
    const keyword = (url.searchParams.get('keyword') ?? '').toLowerCase()
    const status = url.searchParams.get('status')
    const matched = getItems().filter(item => {
      const equipment = item as { assetCode: string; name: string; location: string; status: string }
      return (!keyword || `${equipment.assetCode} ${equipment.name} ${equipment.location}`.toLowerCase().includes(keyword))
        && (!status || equipment.status === status)
    })
    return route.fulfill({ json: listPage(matched) })
  })
}

async function openEquipmentList(page: Page, path: string, actor: object = ADMIN): Promise<void> {
  await signIn(page, actor)
  await mockEquipmentList(page)
  await page.goto(path)
  await expect(rows(page)).toHaveCount(3)
}

test('mock：管理员进入器械管理，按合同响应渲染表格、状态与分页', async ({ page }) => {
  await openEquipmentList(page, '/admin/equipment')
  await expect(page.getByRole('heading', { level: 1, name: '器械管理' })).toBeVisible()
  await expect(page.locator('h1')).toHaveCount(1)
  await expect(rows(page).nth(0)).toContainText('9007199254740993')
  await expect(rows(page).nth(0)).toContainText('TM-01')
  await expect(rows(page).nth(0).locator('.badge')).toHaveText('可用')
  await expect(rows(page).nth(1).locator('.badge')).toHaveText('维修中')
  await expect(rows(page).nth(2).locator('.badge')).toHaveText('已报废')
  await expect(page.getByText('共 3 件器械')).toBeVisible()
  await expect(page.getByText('时间按浏览器时区显示。')).toBeVisible()
  // 管理员有录入入口且是筛选条上的主按钮。
  await expect(page.locator('.filters .btn-primary')).toHaveText('录入器械')
  await expect(page.getByRole('button', { name: '清除筛选' })).toHaveCount(0)
})

test('mock：会员进入器械与报修，没有录入与维修记录入口', async ({ page }) => {
  await openEquipmentList(page, '/equipment', MEMBER)
  await expect(page.getByRole('heading', { level: 1, name: '器械与报修' })).toBeVisible()
  await expect(rows(page)).toHaveCount(3)
  await expect(page.getByRole('link', { name: '录入器械' })).toHaveCount(0)
  await expect(page.locator('.btn-primary:visible')).toHaveCount(0)

  // 会员详情只看资料与报修，不请求维修记录。
  let maintenanceCalls = 0
  await page.route(MAINTENANCE_URL, async route => {
    maintenanceCalls += 1
    await route.fulfill({ json: listPage([OPEN_RECORD]) })
  })
  await page.route(DETAIL_URL, route => route.fulfill({ json: TREADMILL }))
  await rows(page).nth(0).click()
  await expect(page).toHaveURL(/\/equipment\/9007199254740993$/)
  await expect(page.getByText('维修记录')).toHaveCount(0)
  expect(maintenanceCalls).toBe(0)
  await expect(page.locator('.btn-primary')).toHaveText('报修')
})

test('mock：筛选写入地址栏，刷新后还原同一页', async ({ page }) => {
  const searches: string[] = []
  await signIn(page, ADMIN)
  await page.route(LIST_URL, async route => {
    const url = new URL(route.request().url())
    searches.push(url.search)
    const keyword = (url.searchParams.get('keyword') ?? '').toLowerCase()
    const status = url.searchParams.get('status')
    const matched = EQUIPMENT.filter(item =>
      !keyword || `${item.assetCode} ${item.name} ${item.location}`.toLowerCase().includes(keyword))
      .filter(item => !status || item.status === status)
    await route.fulfill({ json: listPage(matched) })
  })
  await page.goto('/admin/equipment')
  await expect(rows(page)).toHaveCount(3)
  expect(searches.at(-1)).toBe('?page=1&pageSize=20')

  await page.getByLabel('关键词', { exact: true }).fill('哑铃')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/admin\/equipment\?keyword=%E5%93%91%E9%93%83$/)
  await expect(rows(page)).toHaveCount(1)
  expect(searches.at(-1)).toBe('?page=1&pageSize=20&keyword=%E5%93%91%E9%93%83')

  await page.getByRole('button', { name: '已报废', exact: true }).click()
  await expect(page).toHaveURL(/status=retired/)
  await expect(page.getByText('没有找到匹配的器械')).toBeVisible()

  await page.reload()
  await expect(page.getByLabel('关键词', { exact: true })).toHaveValue('哑铃')
  await expect(page.getByRole('button', { name: '已报废', exact: true })).toHaveAttribute('aria-pressed', 'true')

  await page.getByRole('button', { name: '清除筛选' }).first().click()
  await expect(page).toHaveURL(/\/admin\/equipment$/)
  await expect(rows(page)).toHaveCount(3)
})

test('mock：空库、筛选无结果与越界页显示各自的空状态', async ({ page }) => {
  await signIn(page, ADMIN)
  // 阶段推进：空库（含筛选无结果）→ 越界页；一个拦截里按阶段回答，避免同一 URL 注册两次。
  let phase = 'empty'
  await page.route(LIST_URL, async route => {
    const pageNo = Number(new URL(route.request().url()).searchParams.get('page') ?? '1')
    if (phase === 'empty') return route.fulfill({ json: listPage([]) })
    return route.fulfill({ json: pageNo > 1 ? listPage([], 3, pageNo) : listPage(EQUIPMENT) })
  })
  await page.goto('/admin/equipment')
  await expect(page.getByText('还没有器械档案')).toBeVisible()
  await expect(page.getByText('录入第一件器械后，会员、教练和前台就能在这里查询和报修。')).toBeVisible()
  await expect(page.locator('.state--empty .btn-primary')).toHaveText('录入器械')
  await expect(page.locator('.filters a.btn')).toHaveClass(/btn-secondary/)

  await page.getByLabel('关键词', { exact: true }).fill('不存在的器械')
  await page.keyboard.press('Enter')
  await expect(page.getByText('没有找到匹配的器械')).toBeVisible()
  await expect(page.getByText('换个关键词或状态再筛，或清除筛选查看全部。')).toBeVisible()

  phase = 'paged'
  await page.goto('/admin/equipment?page=2')
  await expect(rows(page)).toHaveCount(3)
  await expect(page).toHaveURL(/\/admin\/equipment$/)
})

test('mock：列表加载失败显示原因，重试后恢复', async ({ page }) => {
  await signIn(page, ADMIN)
  let attempts = 0
  await page.route(LIST_URL, async route => {
    attempts += 1
    if (attempts === 1) await route.abort()
    else await route.fulfill({ json: listPage(EQUIPMENT) })
  })
  await page.goto('/admin/equipment')
  const alert = page.getByRole('alert')
  await expect(alert.getByRole('heading', { name: '器械列表加载失败' })).toBeVisible()
  await expect(alert).toContainText('暂时无法连接服务。请检查网络后重试。')
  await alert.getByRole('button', { name: '重试', exact: true }).click()
  await expect(rows(page)).toHaveCount(3)
  expect(attempts).toBe(2)
})

test('mock：从列表进入详情，管理员看到资料、维修记录与动作', async ({ page }) => {
  await signIn(page, ADMIN)
  await mockEquipmentList(page)
  // 详情页的器械本身处于维修中，维修记录两条正好覆盖未完成与已完成。
  await page.route(DETAIL_URL, route => route.fulfill({ json: DUMBBELL }))
  await page.route(MAINTENANCE_URL, route => route.fulfill({ json: listPage([OPEN_RECORD, DONE_RECORD]) }))
  await page.goto('/admin/equipment')
  await rows(page).nth(1).click()
  await expect(page).toHaveURL(/\/equipment\/6$/)
  await expect(page.locator('.asset-card__num')).toHaveText('6')
  await expect(page.locator('.asset-card__name')).toHaveText('可调哑铃架')
  await expect(page.locator('dl.kv .badge')).toHaveText('维修中')
  await expect(page.locator('dl.kv')).toContainText('DB-02')
  await expect(rows(page)).toHaveCount(2)
  await expect(rows(page).nth(0)).toContainText('未完成')
  await expect(rows(page).nth(1)).toContainText('已完成')
  // 管理员的动作：修改资料是主按钮；维修中的器械「报修」与「报废」禁用并写明原因；未完成记录行有「完成维修」。
  await expect(page.locator('.btn-primary')).toHaveText('修改资料')
  await expect(page.getByRole('button', { name: '报修', exact: true })).toBeDisabled()
  await expect(page.getByText('维修中：这件器械已有未完成的维修，完成后再报修。')).toBeVisible()
  await expect(page.getByRole('button', { name: '报废', exact: true })).toBeDisabled()
  await expect(page.getByText('器械有未完成的维修，先完成维修再报废。')).toBeVisible()
  await expect(page.getByRole('button', { name: '完成维修', exact: true })).toHaveCount(1)
})

test('mock：会员详情只有报修入口，不请求维修记录', async ({ page }) => {
  await signIn(page, MEMBER)
  await page.route(DETAIL_URL, route => route.fulfill({ json: TREADMILL }))
  let maintenanceCalls = 0
  await page.route(MAINTENANCE_URL, async route => {
    maintenanceCalls += 1
    await route.fulfill({ json: listPage([OPEN_RECORD]) })
  })
  await page.goto('/equipment/9007199254740993')
  await expect(page.locator('.btn-primary')).toHaveText('报修')
  await expect(page.getByText('维修记录')).toHaveCount(0)
  expect(maintenanceCalls).toBe(0)

  await page.getByRole('button', { name: '报修', exact: true }).click()
  await expect(page).toHaveURL(/\/equipment\/9007199254740993\/fault-report$/)
})

test('mock：详情 404 显示没有找到并按角色返回', async ({ page }) => {
  await signIn(page, MEMBER)
  await page.route(DETAIL_URL, route => route.fulfill({ status: 404, json: errorPayload('器械不存在', 'continue', 'NotFoundError') }))
  await page.goto('/equipment/999')
  const alert = page.getByRole('alert')
  await expect(alert).toContainText('没有找到这件器械')
  await expect(alert.getByRole('link', { name: '返回器械列表' })).toHaveAttribute('href', '/equipment')

  await signIn(page, ADMIN)
  // 器械详情页对全部角色都在 /equipment/:id；管理员的 404 返回链接回器械管理。
  await page.goto('/equipment/999')
  await expect(page.getByRole('alert').getByRole('link', { name: '返回器械管理' })).toHaveAttribute('href', '/admin/equipment')
})

test('mock：维修中与已报废的器械显示禁用说明', async ({ page }) => {
  await signIn(page, MEMBER)
  await page.route(DETAIL_URL, route => {
    const id = new URL(route.request().url()).pathname.split('/').pop()
    return route.fulfill({ json: id === '11' ? BENCH : DUMBBELL })
  })
  await page.goto('/equipment/6')
  await expect(page.getByRole('button', { name: '报修', exact: true })).toBeDisabled()
  await expect(page.getByText('维修中：这件器械已有未完成的维修，完成后再报修。')).toBeVisible()

  await page.goto('/equipment/11')
  await expect(page.getByRole('button', { name: '报修', exact: true })).toBeDisabled()
  await expect(page.getByText('已报废的器械不能报修。')).toBeVisible()
})

test('mock：器械建档成功进入详情', async ({ page }) => {
  await signIn(page, ADMIN)
  const posts: object[] = []
  const created = { ...TREADMILL, id: '12', assetCode: 'TM-02', name: '跑步机 02' }
  await page.route(LIST_URL, async route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: listPage(EQUIPMENT) })
    posts.push(route.request().postDataJSON())
    await route.fulfill({ json: created })
  })
  await page.route(DETAIL_URL, route => route.fulfill({ json: created }))
  await page.goto('/admin/equipment/new')
  await expect(page.getByRole('heading', { level: 1, name: '器械建档' })).toBeVisible()
  await page.locator('#equipment-asset-code').fill(' TM-02 ')
  await page.locator('#equipment-name').fill(' 跑步机 02 ')
  await page.locator('#equipment-location').fill(' 一楼有氧区 ')
  await page.getByRole('button', { name: '录入器械', exact: true }).click()
  await expect(page).toHaveURL(/\/equipment\/12$/)
  await expect(page.locator('.asset-card__name')).toHaveText('跑步机 02')
  expect(posts).toEqual([{ assetCode: 'TM-02', name: '跑步机 02', location: '一楼有氧区' }])
})

test('mock：建档重复资产编号返回 409 并保留输入', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, async route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: listPage([TREADMILL]) })
    await route.fulfill({ status: 409, json: errorPayload('资产编号已存在', 'continue', 'ConflictError') })
  })
  await page.route(DETAIL_URL, route => route.fulfill({ json: TREADMILL }))
  await page.goto('/admin/equipment/new')
  await page.locator('#equipment-asset-code').fill('TM-01')
  await page.locator('#equipment-name').fill('跑步机 01')
  await page.locator('#equipment-location').fill('一楼有氧区')
  await page.getByRole('button', { name: '录入器械', exact: true }).click()
  const notice = page.locator('.notice--err')
  await expect(notice).toContainText('资产编号已存在')
  await expect(notice.getByRole('link', { name: /已有器械/ })).toHaveAttribute('href', '/equipment/9007199254740993')
  await expect(page.locator('#equipment-asset-code')).toHaveValue('TM-01')
})

test('mock：建档结果未知核对到同值记录，显示找到面板，点查看进入详情', async ({ page }) => {
  await signIn(page, ADMIN)
  const posts: object[] = []
  const created = { ...TREADMILL, id: '12', assetCode: 'TM-02', name: '跑步机 02' }
  await page.route(LIST_URL, async route => {
    if (route.request().method() !== 'POST') {
      const keyword = new URL(route.request().url()).searchParams.get('keyword')
      return route.fulfill({ json: keyword === 'TM-02' ? listPage([created]) : listPage(EQUIPMENT) })
    }
    posts.push(route.request().postDataJSON())
    await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
  })
  await page.route(DETAIL_URL, route => route.fulfill({ json: created }))
  await page.goto('/admin/equipment/new')
  await page.locator('#equipment-asset-code').fill('TM-02')
  await page.locator('#equipment-name').fill('跑步机 02')
  await page.locator('#equipment-location').fill('一楼有氧区')
  await page.getByRole('button', { name: '录入器械', exact: true }).click()
  // 结果未知后自动按资产编号核对：查到编号、名称与位置都一致的记录时停在找到面板，不自动跳转、不发第二次 POST。
  await expect(page.locator('.notice--warn .notice__title')).toHaveText('找到一件编号、名称与位置都一致的器械')
  await expect(page.locator('.notice--warn')).toContainText('无法区分它是这次提交建立的，还是此前就有的同值记录')
  await expect(page).toHaveURL(/\/admin\/equipment\/new$/)
  await expect(page.locator('#equipment-asset-code')).toBeEditable({ editable: false })
  await page.getByRole('button', { name: '查看该器械' }).click()
  await expect(page).toHaveURL(/\/equipment\/12$/)
  expect(posts).toHaveLength(1)
})

test('mock：建档核对查到异值记录显示冲突，可换编号继续填写', async ({ page }) => {
  await signIn(page, ADMIN)
  // 已有 TM-02 编号的器械，名称与本次提交的不同：编号命中不能当作本次建立。
  const existing = { ...TREADMILL, id: '13', assetCode: 'TM-02', name: '旧跑步机', location: '二楼力量区' }
  await page.route(LIST_URL, async route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: listPage([existing]) })
    await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
  })
  await page.goto('/admin/equipment/new')
  await page.locator('#equipment-asset-code').fill('TM-02')
  await page.locator('#equipment-name').fill('跑步机 02')
  await page.locator('#equipment-location').fill('一楼有氧区')
  await page.getByRole('button', { name: '录入器械', exact: true }).click()
  const notice = page.locator('.notice--err')
  await expect(notice.locator('.notice__title')).toHaveText('这个资产编号已有器械')
  await expect(notice).toContainText('已有同编号的器械（名称「旧跑步机」、位置「二楼力量区」）')
  await expect(page.locator('a.btn-primary')).toHaveAttribute('href', '/equipment/13')
  await expect(page.locator('#equipment-asset-code')).toBeEditable({ editable: false })

  await page.getByRole('button', { name: '换一个资产编号' }).click()
  await expect(page.locator('.notice')).toHaveCount(0)
  await expect(page.locator('#equipment-asset-code')).toBeEditable()
  await expect(page.locator('#equipment-asset-code')).toHaveValue('TM-02')
  await expect(page.locator('#equipment-name')).toHaveValue('跑步机 02')
  await expect(page.locator('#equipment-location')).toHaveValue('一楼有氧区')
  await expect(page.locator('#equipment-asset-code')).toBeFocused()
})

test('mock：建档重发遇 409 先核对，同值记录进找到面板', async ({ page }) => {
  await signIn(page, ADMIN)
  const posts: object[] = []
  const created = { ...TREADMILL, id: '12', assetCode: 'TM-02', name: '跑步机 02' }
  let postCount = 0
  await page.route(LIST_URL, async route => {
    if (route.request().method() !== 'POST') {
      // 第一次核对（结果未知后）查不到；重发被 409 拒后的核对查到首次提交已建立的记录。
      const keyword = new URL(route.request().url()).searchParams.get('keyword')
      return route.fulfill({ json: keyword === 'TM-02' ? listPage(postCount >= 2 ? [created] : []) : listPage(EQUIPMENT) })
    }
    posts.push(route.request().postDataJSON())
    if (postCount === 0) await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
    else await route.fulfill({ status: 409, json: errorPayload('资产编号已存在', 'continue', 'ConflictError') })
    postCount += 1
  })
  await page.goto('/admin/equipment/new')
  await page.locator('#equipment-asset-code').fill('TM-02')
  await page.locator('#equipment-name').fill('跑步机 02')
  await page.locator('#equipment-location').fill('一楼有氧区')
  await page.getByRole('button', { name: '录入器械', exact: true }).click()
  await expect(page.locator('.notice--warn')).toContainText('还没有查到这个资产编号的器械')
  await page.getByRole('button', { name: '重新提交' }).click()
  // 重发的 409 不按冲突关核对：保持冻结再查一次，占用的编号可能正是首次提交建立的那件。
  await expect(page.locator('.notice--warn .notice__title')).toHaveText('找到一件编号、名称与位置都一致的器械')
  await expect(page.locator('#equipment-asset-code')).toBeEditable({ editable: false })
  await expect(page.getByText('请换一个资产编号后再提交。')).toHaveCount(0)
  expect(posts).toHaveLength(2)
})

test('mock：建档结果未知核对不到时停在待核实面板', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(LIST_URL, async route => {
    if (route.request().method() !== 'POST') {
      const keyword = new URL(route.request().url()).searchParams.get('keyword')
      return route.fulfill({ json: keyword === 'TM-02' ? listPage([]) : listPage(EQUIPMENT) })
    }
    await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
  })
  await page.goto('/admin/equipment/new')
  await page.locator('#equipment-asset-code').fill('TM-02')
  await page.locator('#equipment-name').fill('跑步机 02')
  await page.locator('#equipment-location').fill('一楼有氧区')
  await page.getByRole('button', { name: '录入器械', exact: true }).click()
  const notice = page.locator('.notice--warn')
  await expect(notice.locator('.notice__title')).toHaveText('录入结果待核实')
  await expect(page.locator('#equipment-asset-code')).toBeEditable({ editable: false })
  await expect(page.locator('.btn-primary')).toHaveText('刷新核对')
  await expect(page.getByRole('button', { name: '重新提交' })).toBeVisible()
})

test('mock：修改资料回填、失败保留输入、成功显示已保存', async ({ page }) => {
  await signIn(page, ADMIN)
  const posts: object[] = []
  const renamed = { ...TREADMILL, name: '跑步机 01（东）' }
  let updateFails = true
  await page.route(DETAIL_URL, async route => {
    const method = route.request().method()
    if (method === 'GET') return route.fulfill({ json: updateFails ? TREADMILL : renamed })
    if (method === 'PUT') {
      posts.push(route.request().postDataJSON())
      if (updateFails) {
        await route.fulfill({ status: 422, json: errorPayload('名称包含不允许的字符', 'continue', 'ValidationError', ['name']) })
        // 第一次保存被拒后在应答之后翻转：下一次 PUT 成功，随后的 GET 也回新资料。
        updateFails = false
        return
      }
      return route.fulfill({ json: renamed })
    }
    return route.fulfill({ status: 405, json: errorPayload('方法不允许', 'continue', 'HttpError') })
  })
  await page.goto('/admin/equipment/9007199254740993/edit')
  await expect(page.locator('#equipment-name')).toHaveValue('跑步机 01')
  // 资产编号在修改页是只读文本，不是输入框。
  await expect(page.locator('.field__value')).toHaveText('TM-01')
  await page.locator('#equipment-name').fill('跑步机 01（东）')
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.locator('#equipment-name-error')).toBeVisible()
  await expect(page.locator('#equipment-name')).toHaveValue('跑步机 01（东）')

  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.getByRole('region', { name: '保存结果' }).locator('.notice__title')).toHaveText('资料已保存')
  // 第一次 PUT 被 422 拒绝、第二次成功，两次提交体相同。
  expect(posts).toEqual([
    { name: '跑步机 01（东）', location: '一楼有氧区' },
    { name: '跑步机 01（东）', location: '一楼有氧区' },
  ])
})

test('mock：修改页未改动的字段跟随后台刷新的新值，保存时一并提交', async ({ page }) => {
  // 等待要超过详情查询 30 秒的新鲜期（见下方 waitForTimeout 的说明），本条用例单独放宽超时到 60 秒。
  test.setTimeout(60_000)
  await signIn(page, ADMIN)
  const puts: object[] = []
  const saved = { ...TREADMILL, name: '跑步机 01（东）', location: '二楼力量区' }
  let detailServed = false
  await page.route(DETAIL_URL, async route => {
    const method = route.request().method()
    if (method === 'GET') {
      // 首次加载回填旧位置；等待新鲜期过后窗口重新可见触发的刷新返回新位置。
      await route.fulfill({ json: detailServed ? { ...TREADMILL, location: '二楼力量区' } : TREADMILL })
      detailServed = true
      return
    }
    if (method === 'PUT') {
      puts.push(route.request().postDataJSON())
      await route.fulfill({ json: saved })
      return
    }
    return route.fulfill({ status: 405, json: errorPayload('方法不允许', 'continue', 'HttpError') })
  })
  await page.goto('/admin/equipment/9007199254740993/edit')
  await expect(page.locator('#equipment-location')).toHaveValue('一楼有氧区')
  await page.locator('#equipment-name').fill('跑步机 01（东）')
  // 详情查询的新鲜期是 30 秒：过后窗口重新可见触发后台刷新，没改过的位置跟随服务端新值；
  // 等待要超过这 30 秒的新鲜期，所以本条用例在开头单独放宽了超时。
  await page.waitForTimeout(30_500)
  // 真实的 visibilitychange 目标是 document 并会传播到 window；查询库的 focusManager 监听在
  // window 上，所以要带 bubbles 派发，不冒泡的事件到不了那里。
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange', { bubbles: true })))
  await expect(page.locator('#equipment-location')).toHaveValue('二楼力量区')
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.getByRole('region', { name: '保存结果' }).locator('.notice__title')).toHaveText('资料已保存')
  expect(puts).toEqual([{ name: '跑步机 01（东）', location: '二楼力量区' }])
})

test('mock：修改页结果未知后位置被他人改过，重新保存不带旧位置', async ({ page }) => {
  await signIn(page, ADMIN)
  const puts: object[] = []
  // 用户只改名称：结果未知期间他人改了位置。核对取回的视图里这次保存还没有生效（名称仍是旧值），
  // 位置的新值跟随进表单，重新保存带新位置而不是发出提交时的旧位置。
  const othersEdited = { ...TREADMILL, location: '二楼力量区' }
  const saved = { ...othersEdited, name: '跑步机 01（东）' }
  let detailServed = false
  await page.route(DETAIL_URL, async route => {
    const method = route.request().method()
    if (method === 'GET') {
      await route.fulfill({ json: detailServed ? othersEdited : TREADMILL })
      detailServed = true
      return
    }
    if (method === 'PUT') {
      puts.push(route.request().postDataJSON())
      if (puts.length === 1) {
        await route.fulfill({ status: 503, json: errorPayload('保存结果未知，请核实', 'verify', 'OutcomeUnknownError') })
        return
      }
      await route.fulfill({ json: saved })
      return
    }
    return route.fulfill({ status: 405, json: errorPayload('方法不允许', 'continue', 'HttpError') })
  })
  await page.goto('/admin/equipment/9007199254740993/edit')
  await expect(page.locator('#equipment-name')).toHaveValue('跑步机 01')
  await page.locator('#equipment-name').fill('跑步机 01（东）')
  await page.getByRole('button', { name: '保存', exact: true }).click()
  // 结果未知自动核对：名称还是旧值（这次保存还没有生效）、位置被他人改过，停在待核实面板；位置跟随新值。
  await expect(page.locator('.notice--warn')).toContainText('保存结果待核实')
  await expect(page.locator('#equipment-location')).toHaveValue('二楼力量区')
  await expect(page.locator('#equipment-name')).toHaveValue('跑步机 01（东）')
  await page.getByRole('button', { name: '重新保存', exact: true }).click()
  await expect(page.getByRole('region', { name: '保存结果' }).locator('.notice__title')).toHaveText('资料已保存')
  expect(puts).toEqual([
    { name: '跑步机 01（东）', location: '一楼有氧区' },
    { name: '跑步机 01（东）', location: '二楼力量区' },
  ])
})

test('mock：修改页草稿与他人改后的值相同时不提示冲突', async ({ page }) => {
  await signIn(page, ADMIN)
  const puts: object[] = []
  const saved = { ...TREADMILL, name: '跑步机 01（东）', location: '一楼有氧区' }
  let detailServed = false
  await page.route(DETAIL_URL, async route => {
    const method = route.request().method()
    if (method === 'GET') {
      // 核对取回的名称恰好等于草稿：他人改后的值与草稿相同，不算竞争值。
      await route.fulfill({ json: detailServed ? saved : TREADMILL })
      detailServed = true
      return
    }
    if (method === 'PUT') {
      puts.push(route.request().postDataJSON())
      if (puts.length === 1) {
        await route.fulfill({ status: 503, json: errorPayload('保存结果未知，请核实', 'verify', 'OutcomeUnknownError') })
        return
      }
      await route.fulfill({ json: saved })
      return
    }
    return route.fulfill({ status: 405, json: errorPayload('方法不允许', 'continue', 'HttpError') })
  })
  await page.goto('/admin/equipment/9007199254740993/edit')
  await expect(page.locator('#equipment-name')).toHaveValue('跑步机 01')
  await page.locator('#equipment-name').fill('跑步机 01（东）')
  await page.locator('#equipment-location').fill('二楼力量区')
  await page.getByRole('button', { name: '保存', exact: true }).click()
  // 名称与他人改后的值相同（不记冲突），位置还没有生效：停在待核实面板，没有冲突提示条，
  // 「重新保存」可用。
  await expect(page.locator('.notice--warn')).toContainText('保存结果待核实')
  await expect(page.locator('.notice--err')).toHaveCount(0)
  await page.getByRole('button', { name: '重新保存', exact: true }).click()
  await expect(page.getByRole('region', { name: '保存结果' }).locator('.notice__title')).toHaveText('资料已保存')
  expect(puts).toEqual([
    { name: '跑步机 01（东）', location: '二楼力量区' },
    { name: '跑步机 01（东）', location: '二楼力量区' },
  ])
})

test('mock：修改页没有改动时点保存不发请求，只说明没有需要保存的改动', async ({ page }) => {
  await signIn(page, ADMIN)
  const puts: object[] = []
  const saved = { ...TREADMILL, name: '跑步机 02' }
  await page.route(DETAIL_URL, async route => {
    const method = route.request().method()
    if (method === 'GET') return route.fulfill({ json: TREADMILL })
    if (method === 'PUT') {
      puts.push(route.request().postDataJSON())
      return route.fulfill({ json: saved })
    }
    return route.fulfill({ status: 405, json: errorPayload('方法不允许', 'continue', 'HttpError') })
  })
  await page.goto('/admin/equipment/9007199254740993/edit')
  await expect(page.locator('#equipment-name')).toHaveValue('跑步机 01')
  // 名称与位置都还是当前资料：点保存不发请求，不进结果态，表单顶部说明没有需要保存的改动。
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.locator('form .notice--info')).toContainText('名称和位置与当前资料相同，没有需要保存的改动。')
  await expect(page.getByRole('region', { name: '保存结果' })).toHaveCount(0)
  expect(puts).toEqual([])
  // 改动任一字段后说明消失，再保存照常发请求并进入结果态。
  await page.locator('#equipment-name').fill('跑步机 02')
  await expect(page.locator('form .notice--info')).toHaveCount(0)
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.getByRole('region', { name: '保存结果' }).locator('.notice__title')).toHaveText('资料已保存')
  expect(puts).toEqual([{ name: '跑步机 02', location: '一楼有氧区' }])
})

test('mock：修改页待核实时放弃全部冲突修改后，重新保存不发请求并回到表单', async ({ page }) => {
  await signIn(page, ADMIN)
  const puts: object[] = []
  // 用户改了名称和位置；结果未知期间两项都被他人改过，核对后两项都提示冲突。
  const othersEdited = { ...TREADMILL, name: '他人的跑步机', location: '二楼力量区' }
  let detailServed = false
  await page.route(DETAIL_URL, async route => {
    const method = route.request().method()
    if (method === 'GET') {
      await route.fulfill({ json: detailServed ? othersEdited : TREADMILL })
      detailServed = true
      return
    }
    if (method === 'PUT') {
      puts.push(route.request().postDataJSON())
      await route.fulfill({ status: 503, json: errorPayload('保存结果未知，请核实', 'verify', 'OutcomeUnknownError') })
      return
    }
    return route.fulfill({ status: 405, json: errorPayload('方法不允许', 'continue', 'HttpError') })
  })
  await page.goto('/admin/equipment/9007199254740993/edit')
  await expect(page.locator('#equipment-name')).toHaveValue('跑步机 01')
  await page.locator('#equipment-name').fill('跑步机 02')
  await page.locator('#equipment-location').fill('三楼动感单车区')
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.locator('.notice--warn')).toContainText('保存结果待核实')
  await expect(page.locator('.notice--err')).toContainText('名称已被他人改为「他人的跑步机」')
  await expect(page.locator('.notice--err')).toContainText('位置已被他人改为「二楼力量区」')
  await expect(page.getByRole('button', { name: '重新保存', exact: true })).toBeDisabled()
  // 放弃两处修改后表单值全部回到服务端值：点「重新保存」不发请求，面板关闭、输入恢复可编辑。
  await page.getByRole('button', { name: '放弃我的修改', exact: true }).click()
  await expect(page.locator('.notice--err')).toHaveCount(0)
  await expect(page.locator('#equipment-name')).toHaveValue('他人的跑步机')
  await expect(page.locator('#equipment-location')).toHaveValue('二楼力量区')
  await page.getByRole('button', { name: '重新保存', exact: true }).click()
  await expect(page.locator('.notice--warn')).toHaveCount(0)
  await expect(page.locator('form .notice--info')).toContainText('名称和位置与当前资料相同，没有需要保存的改动。')
  await expect(page.locator('#equipment-name')).toBeEditable()
  await expect(page.getByRole('button', { name: '保存', exact: true })).toBeVisible()
  expect(puts).toEqual([{ name: '跑步机 02', location: '三楼动感单车区' }])
})

test('mock：会员提交报修后显示维修记录与状态', async ({ page }) => {
  await signIn(page, MEMBER)
  const record = { ...OPEN_RECORD, id: '36', equipmentId: '9007199254740993', description: '跑带打滑，速度调不上去。' }
  const posts: object[] = []
  await page.route(DETAIL_URL, route => route.fulfill({ json: TREADMILL }))
  await page.route(FAULTS_URL, async route => {
    posts.push(route.request().postDataJSON())
    await route.fulfill({ json: record })
  })
  await page.goto('/equipment/9007199254740993/fault-report')
  await expect(page.getByRole('region', { name: '报修对象' })).toContainText('跑步机 01')
  await page.locator('#equipment-description').fill(' 跑带打滑，速度调不上去。 ')
  await page.getByRole('button', { name: '提交报修', exact: true }).click()
  const result = page.getByRole('region', { name: '报修结果' })
  await expect(result).toContainText('报修已登记')
  await expect(result).toContainText('36')
  await expect(result).toContainText('跑带打滑，速度调不上去。')
  await expect(result).toContainText('未完成')
  // 请求体带 trim 后的描述与新生成的请求编号（小写标准 UUID）。
  expect(posts).toHaveLength(1)
  const requestId = (posts[0] as { requestId: string }).requestId
  expect(requestId).toMatch(UUID_PATTERN)
  expect(posts[0]).toEqual({ description: '跑带打滑，速度调不上去。', requestId })
})

test('mock：维修中的器械提交报修返回 409 并保留描述', async ({ page }) => {
  await signIn(page, MEMBER)
  const posts: object[] = []
  // 详情还是可用（表单才显示）；提交时服务端按已有未完成维修拒绝。
  await page.route(DETAIL_URL, route => route.fulfill({ json: { ...DUMBBELL, status: 'available' } }))
  await page.route(FAULTS_URL, async route => {
    posts.push(route.request().postDataJSON())
    await route.fulfill({ status: 409, json: errorPayload('这件器械已有未完成的维修，不能重复报修', 'continue', 'InvalidState') })
  })
  await page.goto('/equipment/6/fault-report')
  await page.locator('#equipment-description').fill('托架又松了')
  await page.getByRole('button', { name: '提交报修', exact: true }).click()
  const notice = page.locator('.notice--err')
  await expect(notice).toContainText('这件器械已有未完成的维修，不能重复报修')
  await expect(page.locator('#equipment-description')).toHaveValue('托架又松了')
  await expect(page.getByRole('button', { name: '提交报修', exact: true })).toBeDisabled()
  // 被拒的请求同样带描述与请求编号。
  expect(posts).toHaveLength(1)
  const requestId = (posts[0] as { requestId: string }).requestId
  expect(requestId).toMatch(UUID_PATTERN)
  expect(posts[0]).toEqual({ description: '托架又松了', requestId })
})

test('mock：完成维修确认后记录完成且器械恢复可用', async ({ page }) => {
  await signIn(page, ADMIN)
  const finished = { ...OPEN_RECORD, resolvedAt: RESOLVED, resolvedBy: '4' }
  let finishedCount = 0
  // 页面先看到维修中的哑铃架；完成维修后切到可用状态与已完成记录。
  await page.route(DETAIL_URL, async route => {
    await route.fulfill({ json: finishedCount > 0 ? { ...DUMBBELL, status: 'available' } : DUMBBELL })
  })
  await page.route(MAINTENANCE_URL, async route => {
    await route.fulfill({ json: finishedCount > 0 ? listPage([finished, DONE_RECORD]) : listPage([OPEN_RECORD, DONE_RECORD]) })
  })
  await page.route(FINISH_URL, async route => {
    await route.fulfill({ json: finished })
    finishedCount += 1
  })
  // 器械详情页对全部角色都在 /equipment/:id。
  await page.goto('/equipment/6')
  await page.getByRole('button', { name: '完成维修', exact: true }).first().click()
  const dialog = page.getByRole('dialog', { name: '完成维修？' })
  await expect(dialog).toContainText('将把维修记录 35 标记为已完成')
  await dialog.getByRole('button', { name: '完成维修', exact: true }).click()
  await expect(page.locator('.notice--ok')).toContainText('已完成维修')
  // 成功提示只报记录状态；器械当前状态由状态卡显示。
  await expect(page.locator('.notice--ok')).toContainText('维修记录 35 已标记为已完成。')
  await expect(page.locator('.notice--ok')).not.toContainText('恢复为可用')
  await expect(page.locator('dl.kv .badge')).toHaveText('可用')
})

test('mock：完成维修结果未知，重新提交被拒后核对到记录已完成', async ({ page }) => {
  await signIn(page, ADMIN)
  const finished = { ...OPEN_RECORD, resolvedAt: RESOLVED, resolvedBy: '4' }
  let finishCount = 0
  let rejected = false
  // 详情一直是维修中：核对只看维修记录的完成时间，不再由记录状态推断器械状态。
  await page.route(DETAIL_URL, route => route.fulfill({ json: DUMBBELL }))
  await page.route(MAINTENANCE_URL, async route => {
    // 重发被拒绝之后记录翻成已完成：拒绝触发的核对查到的就是已完成。
    await route.fulfill({ json: rejected ? listPage([finished, DONE_RECORD]) : listPage([OPEN_RECORD, DONE_RECORD]) })
  })
  await page.route(FINISH_URL, async route => {
    finishCount += 1
    if (finishCount === 1) await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
    else {
      rejected = true
      await route.fulfill({ status: 409, json: errorPayload('器械已报废，不能完成维修', 'continue', 'InvalidState') })
    }
  })
  await page.goto('/equipment/6')
  await page.getByRole('button', { name: '完成维修', exact: true }).first().click()
  await page.getByRole('dialog', { name: '完成维修？' }).getByRole('button', { name: '完成维修', exact: true }).click()
  // 首次提交结果未知：自动核对到记录仍未完成，停在待核实面板。
  const warn = page.locator('.notice--warn')
  await expect(warn).toContainText('结果待核实')
  await warn.getByRole('button', { name: '重新提交' }).click()
  // 重发被明确拒绝，但原完成可能早已生效：保留待核实并核对原记录，查到已完成按成功展示。
  const ok = page.locator('.notice--ok')
  await expect(ok).toContainText('已完成维修')
  await expect(ok).toContainText('维修记录 35 已标记为已完成。')
  // 核对到已完成就到此为止：没有第三次完成请求，表格记录也翻成已完成。
  expect(finishCount).toBe(2)
  await expect(page.getByRole('button', { name: '完成维修', exact: true })).toHaveCount(0)
})

test('mock：报废确认后详情与列表显示已报废且维修记录仍可查', async ({ page }) => {
  await signIn(page, ADMIN)
  const retired = { ...TREADMILL, status: 'retired', updatedAt: UPDATED }
  let retiredCount = 0
  await page.route(DETAIL_URL, async route => {
    await route.fulfill({ json: retiredCount > 0 ? retired : TREADMILL })
  })
  await page.route(RETIRE_URL, async route => {
    await route.fulfill({ json: retired })
    retiredCount += 1
  })
  await page.route(MAINTENANCE_URL, route => route.fulfill({ json: listPage([DONE_RECORD]) }))
  await mockEquipmentList(page, () => (retiredCount > 0 ? [{ ...retired }, DUMBBELL, BENCH] : EQUIPMENT))
  await page.goto('/equipment/9007199254740993')
  await page.getByRole('button', { name: '报废', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: '报废这件器械？' })
  await expect(dialog).toContainText('将报废「跑步机 01」（资产编号 TM-01）')
  await dialog.getByRole('button', { name: '确认报废' }).click()
  await expect(page.locator('.notice--info')).toContainText('器械已报废')
  await expect(page.locator('dl.kv .badge')).toHaveText('已报废')
  // 报废说明句里也含「维修记录」，这里只认标题；回列表后第一行显示已报废。
  await expect(page.getByRole('heading', { name: '维修记录' })).toBeVisible()
  await page.getByRole('link', { name: '返回器械管理' }).click()
  await expect(page).toHaveURL(/\/admin\/equipment$/)
  await expect(rows(page).nth(0).locator('.badge')).toHaveText('已报废')
})

test('mock：报废结果未知按详情核对后显示已报废', async ({ page }) => {
  await signIn(page, ADMIN)
  const retired = { ...TREADMILL, status: 'retired' }
  let detail = TREADMILL
  await page.route(DETAIL_URL, async route => {
    await route.fulfill({ json: detail })
  })
  // 报废请求答结果未知；应答之后详情切到已报废，随后的自动核对查到的就是已生效。
  await page.route(RETIRE_URL, async route => {
    await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
    detail = retired
  })
  await page.goto('/equipment/9007199254740993')
  await page.getByRole('button', { name: '报废', exact: true }).click()
  await page.getByRole('dialog', { name: '报废这件器械？' }).getByRole('button', { name: '确认报废' }).click()
  await expect(page.locator('.notice--info')).toContainText('器械已报废')
  await expect(page.locator('dl.kv .badge')).toHaveText('已报废')
})

test('mock：详情提交在途与待核实时「修改资料」是禁用按钮并说明原因，核实完成后恢复为链接', async ({ page }) => {
  await signIn(page, ADMIN)
  let detail = TREADMILL
  let releaseRetire!: () => void
  const retireGate = new Promise<void>(resolve => { releaseRetire = resolve })
  await page.route(DETAIL_URL, route => route.fulfill({ json: detail }))
  // 报废请求先挂起（提交在途），放行后答结果未知；应答之后详情仍是可用，自动核对停在待核实面板。
  await page.route(RETIRE_URL, async route => {
    await retireGate
    await route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
  })
  await page.route(MAINTENANCE_URL, route => route.fulfill({ json: listPage([DONE_RECORD]) }))
  await page.goto('/equipment/9007199254740993')
  await expect(page.getByRole('link', { name: '修改资料' })).toHaveAttribute('href', '/admin/equipment/9007199254740993/edit')
  await page.getByRole('button', { name: '报废', exact: true }).click()
  await page.getByRole('dialog', { name: '报废这件器械？' }).getByRole('button', { name: '确认报废' }).click()
  // 提交在途期间「修改资料」先换成禁用按钮，共用说明写的是在途那一句。
  const edit = page.getByRole('button', { name: '修改资料', exact: true })
  await expect(edit).toBeDisabled()
  await expect(edit).toHaveAttribute('aria-describedby', 'equipment-actions-note')
  await expect(page.locator('#equipment-actions-note')).toHaveText('正在提交或核对，完成前不能修改资料、报修或报废。')
  await expect(page.getByRole('link', { name: '修改资料' })).toHaveCount(0)
  releaseRetire()
  await expect(page.locator('.notice--warn')).toContainText('结果待核实')
  // 待核实期间共用说明换成待核实那一句；页面上没有进修改页的链接。
  await expect(edit).toBeDisabled()
  await expect(page.locator('#equipment-actions-note')).toHaveText('上次操作结果待核实，核实完成前不能修改资料、报修或报废，请先刷新核对。')
  await expect(page.getByRole('link', { name: '修改资料' })).toHaveCount(0)
  // 核实到已报废后按报废完成展示，「修改资料」恢复为进入修改页的链接。
  detail = { ...TREADMILL, status: 'retired' }
  await page.getByRole('button', { name: '刷新核对' }).click()
  await expect(page.locator('.notice--info')).toContainText('器械已报废')
  await expect(page.getByRole('link', { name: '修改资料' })).toHaveAttribute('href', '/admin/equipment/9007199254740993/edit')
  await expect(page.getByRole('button', { name: '修改资料', exact: true })).toHaveCount(0)
})

test('mock：报修结果未知自动按请求编号核实，查不到时停在待核实面板', async ({ page }) => {
  await signIn(page, MEMBER)
  const posts: object[] = []
  const verifyIds: string[] = []
  await page.route(DETAIL_URL, route => route.fulfill({ json: TREADMILL }))
  await page.route(FAULTS_URL, async route => {
    const body = route.request().postDataJSON() as { requestId: string }
    posts.push(body)
    await route.fulfill({ status: 503, json: { ...errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError'), requestId: body.requestId } })
  })
  await page.route(BY_REQUEST_URL, async route => {
    verifyIds.push(new URL(route.request().url()).pathname.split('/').pop()!)
    await route.fulfill({ status: 404, json: errorPayload('报修记录不存在', 'continue', 'NotFoundError') })
  })
  await page.goto('/equipment/9007199254740993/fault-report')
  await page.locator('#equipment-description').fill('跑带打滑，速度调不上去。')
  await page.getByRole('button', { name: '提交报修', exact: true }).click()
  const warn = page.locator('.notice--warn')
  await expect(warn).toContainText('报修结果未确认')
  await expect(warn).toContainText('上次提交没有收到明确结果，正在按请求编号核实；核实只查询，不会重复提交。')
  await expect(warn).toContainText('暂时查不到这次报修的结果')
  await expect(warn).toContainText('重试用同一个请求编号，服务端已登记时返回原记录，不会重复报修')
  // 查不到不能证实这次提交：没有结果面板，描述只读，面板提供「再查一次」与「按原内容重试」。
  await expect(page.locator('.result-block')).toHaveCount(0)
  await expect(page.locator('#equipment-description')).toHaveAttribute('readonly')
  await expect(page.getByRole('button', { name: '再查一次', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: '按原内容重试' })).toBeVisible()
  // 自动核实只按提交时的编号发一次 GET；没有第二次 POST。
  expect(posts).toHaveLength(1)
  expect(verifyIds).toEqual([(posts[0] as { requestId: string }).requestId])
})

test('mock：报修结果未知后刷新，详情读取失败而核实查到：结果面板与读取失败提示同时显示', async ({ page }) => {
  await signIn(page, MEMBER)
  const record = { ...OPEN_RECORD, id: '36', equipmentId: '9007199254740993', description: '跑带打滑，速度调不上去。' }
  let detailBroken = false
  let verified = false
  await page.route(DETAIL_URL, async route => {
    // 刷新后详情请求全部失败：核实只按请求编号查询，不依赖器械详情。
    if (detailBroken) return route.abort()
    return route.fulfill({ json: TREADMILL })
  })
  await page.route(FAULTS_URL, async route => {
    const body = route.request().postDataJSON() as { requestId: string }
    await route.fulfill({ status: 503, json: { ...errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError'), requestId: body.requestId } })
  })
  await page.route(BY_REQUEST_URL, async route => {
    // 刷新后的自动核实查到维修记录。
    if (verified) return route.fulfill({ json: record })
    verified = true
    return route.fulfill({ status: 404, json: errorPayload('报修记录不存在', 'continue', 'NotFoundError') })
  })
  await page.goto('/equipment/9007199254740993/fault-report')
  await page.locator('#equipment-description').fill('跑带打滑，速度调不上去。')
  await page.getByRole('button', { name: '提交报修', exact: true }).click()
  await expect(page.locator('.notice--warn')).toContainText('报修结果未确认')
  detailBroken = true
  await page.reload()
  // 核实查到维修记录：结果面板照常显示，器械资料读不到只在上方补失败提示（带重试），报修对象条不显示。
  const result = page.getByRole('region', { name: '报修结果' })
  await expect(result).toContainText('报修已登记')
  await expect(result).toContainText('36')
  const alert = page.getByRole('alert')
  await expect(alert).toContainText('器械资料加载失败')
  await expect(alert.getByRole('button', { name: '重试' })).toBeVisible()
  await expect(page.locator('.fault-target')).toHaveCount(0)
})

test('mock：刷新后详情读取失败且核实 404：待核实面板可见，两个按钮都可用', async ({ page }) => {
  await signIn(page, MEMBER)
  let detailBroken = false
  await page.route(DETAIL_URL, async route => {
    if (detailBroken) return route.abort()
    return route.fulfill({ json: TREADMILL })
  })
  await page.route(FAULTS_URL, async route => {
    const body = route.request().postDataJSON() as { requestId: string }
    await route.fulfill({ status: 503, json: { ...errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError'), requestId: body.requestId } })
  })
  await page.route(BY_REQUEST_URL, route => route.fulfill({ status: 404, json: errorPayload('报修记录不存在', 'continue', 'NotFoundError') }))
  await page.goto('/equipment/9007199254740993/fault-report')
  await page.locator('#equipment-description').fill('跑带打滑，速度调不上去。')
  await page.getByRole('button', { name: '提交报修', exact: true }).click()
  await expect(page.locator('.notice--warn')).toContainText('报修结果未确认')
  detailBroken = true
  await page.reload()
  // 详情读取失败不盖住待核实面板：描述回填只读，再查一次与按原内容重试都可用。
  const warn = page.locator('.notice--warn')
  await expect(warn).toContainText('报修结果未确认')
  await expect(warn).toContainText('暂时查不到这次报修的结果')
  await expect(page.locator('#equipment-description')).toHaveValue('跑带打滑，速度调不上去。')
  await expect(page.locator('#equipment-description')).toHaveAttribute('readonly')
  await expect(page.getByRole('button', { name: '再查一次', exact: true })).toBeEnabled()
  await expect(page.getByRole('button', { name: '按原内容重试' })).toBeEnabled()
  await expect(page.getByRole('alert')).toContainText('器械资料加载失败')
})

test('mock：按原内容重试被 409 拒绝：记录保留、显示拒绝原句，再查 404 后重试入口重新出现', async ({ page }) => {
  await signIn(page, MEMBER)
  let postCount = 0
  let verifyCount = 0
  await page.route(DETAIL_URL, route => route.fulfill({ json: TREADMILL }))
  await page.route(FAULTS_URL, async route => {
    postCount += 1
    const body = route.request().postDataJSON() as { requestId: string }
    // 首次提交结果未知；按原内容重试被 409 明确拒绝。
    if (postCount === 1) {
      return route.fulfill({ status: 503, json: { ...errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError'), requestId: body.requestId } })
    }
    await route.fulfill({ status: 409, json: errorPayload('这件器械已有未完成的维修，不能重复报修', 'continue', 'ConflictError') })
  })
  await page.route(BY_REQUEST_URL, async route => {
    verifyCount += 1
    await route.fulfill({ status: 404, json: errorPayload('报修记录不存在', 'continue', 'NotFoundError') })
  })
  await page.goto('/equipment/9007199254740993/fault-report')
  await page.locator('#equipment-description').fill('跑带打滑，速度调不上去。')
  await page.getByRole('button', { name: '提交报修', exact: true }).click()
  await expect(page.locator('.notice--warn')).toContainText('暂时查不到这次报修的结果')
  await page.getByRole('button', { name: '按原内容重试' }).click()
  // 重试被拒只拒绝这一次重发：最初那次提交的结果仍待核实，记录保留在站点存储里，面板显示拒绝原句并收起重试。
  const warn = page.locator('.notice--warn')
  await expect(warn).toContainText('按原内容重试被拒绝：这件器械已有未完成的维修，不能重复报修')
  await expect(warn).toContainText('最初那次提交的结果仍待核实，可以稍后再查一次')
  await expect(page.getByRole('button', { name: '按原内容重试' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '再查一次', exact: true })).toBeEnabled()
  const pendingKeys = await page.evaluate(() => Object.keys(sessionStorage).filter(key => key.includes('report_fault')))
  expect(pendingKeys).toHaveLength(1)
  // 再查一次仍查不到：面板换回查不到的说明，拒绝原句不再显示，重试入口重新出现。
  await page.getByRole('button', { name: '再查一次', exact: true }).click()
  await expect(warn).toContainText('暂时查不到这次报修的结果')
  await expect(warn).not.toContainText('按原内容重试被拒绝')
  await expect(page.getByRole('button', { name: '按原内容重试' })).toBeVisible()
  expect(postCount).toBe(2)
  expect(verifyCount).toBe(2)
})

test('mock：再查一次失败时面板换成暂时无法查询，再查与按原内容重试都保留', async ({ page }) => {
  await signIn(page, MEMBER)
  let verifyCount = 0
  await page.route(DETAIL_URL, route => route.fulfill({ json: TREADMILL }))
  await page.route(FAULTS_URL, route => {
    const body = route.request().postDataJSON() as { requestId: string }
    return route.fulfill({ status: 503, json: { ...errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError'), requestId: body.requestId } })
  })
  await page.route(BY_REQUEST_URL, async route => {
    verifyCount += 1
    // 自动核实查不到；手动「再查一次」时查询本身失败。
    if (verifyCount === 1) await route.fulfill({ status: 404, json: errorPayload('报修记录不存在', 'continue', 'NotFoundError') })
    else await route.fulfill({ status: 503, json: errorPayload('暂时无法查询', 'continue', 'HttpError') })
  })
  await page.goto('/equipment/9007199254740993/fault-report')
  await page.locator('#equipment-description').fill('跑带打滑，速度调不上去。')
  await page.getByRole('button', { name: '提交报修', exact: true }).click()
  const warn = page.locator('.notice--warn')
  await expect(warn).toContainText('暂时查不到这次报修的结果')
  await page.getByRole('button', { name: '再查一次', exact: true }).click()
  // 查询失败只影响说明：换成暂时无法查询，上一次的查不到结论不再出现，两个动作仍可用。
  await expect(warn).toContainText('暂时无法查询，请稍后再试。')
  await expect(warn).not.toContainText('暂时查不到')
  await expect(page.getByRole('button', { name: '再查一次', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: '按原内容重试' })).toBeVisible()
  expect(verifyCount).toBe(2)
})

test('mock：按原内容重试用同一个请求编号重发，成功后显示结果面板', async ({ page }) => {
  await signIn(page, MEMBER)
  const record = { ...OPEN_RECORD, id: '36', equipmentId: '9007199254740993', description: '跑带打滑，速度调不上去。' }
  const posts: object[] = []
  let fulfilled = false
  await page.route(DETAIL_URL, route => route.fulfill({ json: TREADMILL }))
  await page.route(FAULTS_URL, async route => {
    const body = route.request().postDataJSON() as { requestId: string }
    posts.push(body)
    if (fulfilled) await route.fulfill({ json: record })
    else {
      await route.fulfill({ status: 503, json: { ...errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError'), requestId: body.requestId } })
      fulfilled = true
    }
  })
  await page.route(BY_REQUEST_URL, route => route.fulfill({ status: 404, json: errorPayload('报修记录不存在', 'continue', 'NotFoundError') }))
  await page.goto('/equipment/9007199254740993/fault-report')
  await page.locator('#equipment-description').fill('跑带打滑，速度调不上去。')
  await page.getByRole('button', { name: '提交报修', exact: true }).click()
  await expect(page.locator('.notice--warn')).toContainText('暂时查不到这次报修的结果')
  // 按原内容重试：请求体与首次完全相同（同一描述、同一请求编号），服务端回放原维修记录。
  await page.getByRole('button', { name: '按原内容重试' }).click()
  const result = page.getByRole('region', { name: '报修结果' })
  await expect(result).toContainText('报修已登记')
  await expect(result).toContainText('36')
  await expect(result).toContainText('跑带打滑，速度调不上去。')
  await expect(page.locator('.notice--warn')).toHaveCount(0)
  expect(posts).toHaveLength(2)
  expect(posts[1]).toEqual(posts[0])
})

test('mock：核实返回 409 时清掉记录回到表单，顶部显示后端原句、描述保留', async ({ page }) => {
  await signIn(page, MEMBER)
  await page.route(DETAIL_URL, route => route.fulfill({ json: TREADMILL }))
  await page.route(FAULTS_URL, route => {
    const body = route.request().postDataJSON() as { requestId: string }
    return route.fulfill({ status: 503, json: { ...errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError'), requestId: body.requestId } })
  })
  await page.route(BY_REQUEST_URL, route => route.fulfill({ status: 409, json: errorPayload('请求编号已被其他操作使用', 'continue', 'ConflictError') }))
  await page.goto('/equipment/9007199254740993/fault-report')
  await page.locator('#equipment-description').fill('跑带打滑，速度调不上去。')
  await page.getByRole('button', { name: '提交报修', exact: true }).click()
  // 核实 409：待核实面板消失，记录清掉，表单恢复可编辑，描述保留，顶部显示后端原句。
  const notice = page.locator('.notice--err')
  await expect(notice).toContainText('请求编号已被其他操作使用')
  await expect(page.locator('.notice--warn')).toHaveCount(0)
  await expect(page.locator('#equipment-description')).not.toHaveAttribute('readonly')
  await expect(page.locator('#equipment-description')).toHaveValue('跑带打滑，速度调不上去。')
  await expect(page.getByRole('button', { name: '提交报修', exact: true })).toBeEnabled()
})

test('mock：再次核实进行中只显示查询中的说明，不显示上一次的结论', async ({ page }) => {
  await signIn(page, MEMBER)
  let verifyCount = 0
  let release!: () => void
  const gate = new Promise<void>(resolve => { release = resolve })
  await page.route(DETAIL_URL, route => route.fulfill({ json: TREADMILL }))
  await page.route(FAULTS_URL, route => {
    const body = route.request().postDataJSON() as { requestId: string }
    return route.fulfill({ status: 503, json: { ...errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError'), requestId: body.requestId } })
  })
  await page.route(BY_REQUEST_URL, async route => {
    verifyCount += 1
    // 自动核实查不到；第一次「再查一次」查询失败；第二次挂起到放行为止，放行后查到原维修记录。
    if (verifyCount === 1) return route.fulfill({ status: 404, json: errorPayload('报修记录不存在', 'continue', 'NotFoundError') })
    if (verifyCount === 2) return route.fulfill({ status: 503, json: errorPayload('暂时无法查询', 'continue', 'HttpError') })
    await gate
    return route.fulfill({ json: { ...OPEN_RECORD, id: '36', equipmentId: '9007199254740993', description: '跑带打滑' } })
  })
  await page.goto('/equipment/9007199254740993/fault-report')
  await page.locator('#equipment-description').fill('跑带打滑')
  await page.getByRole('button', { name: '提交报修', exact: true }).click()
  const warn = page.locator('.notice--warn')
  await expect(warn).toContainText('暂时查不到这次报修的结果')
  await page.getByRole('button', { name: '再查一次', exact: true }).click()
  await expect(warn).toContainText('暂时无法查询，请稍后再试。')
  // 再点一次：请求还没返回，面板只显示查询中的说明，不带上一次的失败结论，按钮换成查询中并禁用。
  await page.getByRole('button', { name: '再查一次', exact: true }).click()
  await expect(warn).toContainText('正在按请求编号查询报修结果…')
  await expect(warn).not.toContainText('暂时无法查询')
  await expect(page.getByRole('button', { name: '正在查询…' })).toBeDisabled()
  // 请求返回后查到维修记录，进入结果面板。
  release()
  const result = page.getByRole('region', { name: '报修结果' })
  await expect(result).toContainText('报修已登记')
  await expect(result).toContainText('36')
  await expect(page.locator('.notice--warn')).toHaveCount(0)
  expect(verifyCount).toBe(3)
})

test('mock：报修结果未知后离开，别的页面顶部显示横幅，去处理回到报修页并恢复待核实面板', async ({ page }) => {
  await signIn(page, MEMBER)
  const posts: object[] = []
  let verifyCount = 0
  await page.route(DETAIL_URL, route => route.fulfill({ json: TREADMILL }))
  await page.route(FAULTS_URL, async route => {
    const body = route.request().postDataJSON() as { requestId: string }
    posts.push(body)
    await route.fulfill({ status: 503, json: { ...errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError'), requestId: body.requestId } })
  })
  await page.route(BY_REQUEST_URL, async route => {
    verifyCount += 1
    await route.fulfill({ status: 404, json: errorPayload('报修记录不存在', 'continue', 'NotFoundError') })
  })
  await page.goto('/equipment/9007199254740993/fault-report')
  await page.locator('#equipment-description').fill('跑带打滑，速度调不上去，运转时有异响，需要检修。')
  await page.getByRole('button', { name: '提交报修', exact: true }).click()
  await expect(page.locator('.notice--warn')).toContainText('报修结果未确认')
  // 待核实状态直接离开：器械详情页（别的业务页）顶部显示横幅，按记录里的器械编号给出「去处理」地址。
  await page.getByRole('link', { name: '查看器械详情' }).first().click()
  await expect(page).toHaveURL(/\/equipment\/9007199254740993$/)
  const banner = page.locator('.notice--warn')
  await expect(banner).toContainText('报修结果待核实：器械 9007199254740993的报修（跑带打滑，速度调不上去，运转时有异响，需…）')
  await banner.getByRole('link', { name: '去处理' }).click()
  await expect(page).toHaveURL(/\/equipment\/9007199254740993\/fault-report$/)
  // 回到报修页接管记录：描述回填，待核实面板恢复并自动核实一次；没有第二次 POST。
  await expect(page.locator('.notice--warn')).toContainText('报修结果未确认')
  await expect(page.locator('#equipment-description')).toHaveValue('跑带打滑，速度调不上去，运转时有异响，需要检修。')
  await expect(page.locator('#equipment-description')).toHaveAttribute('readonly')
  // 刷新后记录仍在：面板恢复，再核实一次。
  await page.reload()
  await expect(page.locator('.notice--warn')).toContainText('报修结果未确认')
  await expect(page.locator('#equipment-description')).toHaveValue('跑带打滑，速度调不上去，运转时有异响，需要检修。')
  await expect(page.locator('.notice--warn')).toContainText('暂时查不到这次报修的结果')
  expect(posts).toHaveLength(1)
  expect(verifyCount).toBe(3)
})

test('mock：器械 7 的报修页仍显示器械 6 的待核实横幅，去处理指向器械 6 的报修页', async ({ page }) => {
  await signIn(page, MEMBER)
  // 种子一条挂在器械 6 上的报修待核实记录：报修页只接管本器械的记录，别的器械的横幅照常显示。
  await page.addInitScript(() => {
    const record = {
      requestId: '0b1e8a5e-6f1d-4d2b-9c3a-7e5f1a2b3c4d', operation: 'report_fault',
      input: { equipmentId: '6', description: '托架变形，放不稳。' }, savedAt: '2026-12-02T02:00:00.000Z',
    }
    window.sessionStorage.setItem('gym.pending.7.report_fault.0b1e8a5e-6f1d-4d2b-9c3a-7e5f1a2b3c4d', JSON.stringify(record))
  })
  await page.route(DETAIL_URL, route => route.fulfill({ json: TREADMILL }))
  await page.goto('/equipment/9007199254740993/fault-report')
  const banner = page.locator('.notice--warn')
  await expect(banner).toContainText('报修结果待核实：器械 6的报修（托架变形，放不稳。）')
  await expect(banner.getByRole('link', { name: '去处理' })).toHaveAttribute('href', '/equipment/6/fault-report')
  // 本器械没有待核实记录：表单照常可用，不进待核实面板。
  await expect(page.locator('#equipment-description')).toBeEditable()
  await expect(page.getByRole('button', { name: '提交报修', exact: true })).toBeEnabled()
})

test('mock：报修表单有内容时整页刷新先确认，dismiss 后留在页面且输入保留；表单干净时直接重载', async ({ page }) => {
  await signIn(page, MEMBER)
  await page.route(DETAIL_URL, route => route.fulfill({ json: TREADMILL }))
  await page.goto('/equipment/9007199254740993/fault-report')
  await page.locator('#equipment-description').fill('跑带打滑')

  // 触发刷新并等 beforeunload 对话框；dismiss 表示留在页面，这次导航被浏览器中止。被 beforeunload
  // 中止的导航不会让 Playwright 的 reload 结算，不等它（页面状态由下面的 URL 与输入值断言核对）。
  const dialogPromise = page.waitForEvent('dialog')
  void page.reload().catch(() => {})
  const unloadDialog = await dialogPromise
  expect(unloadDialog.type()).toBe('beforeunload')
  await unloadDialog.dismiss()
  await expect(page).toHaveURL(/\/equipment\/9007199254740993\/fault-report$/)
  await expect(page.locator('#equipment-description')).toHaveValue('跑带打滑')

  // 表单干净后刷新：不再拦，页面直接重载，描述回到空。
  await page.locator('#equipment-description').fill('')
  await page.reload()
  await expect(page.locator('#equipment-description')).toHaveValue('')
  await expect(page).toHaveURL(/\/equipment\/9007199254740993\/fault-report$/)
})

test('mock：表单有内容时离开先确认', async ({ page }) => {
  await signIn(page, MEMBER)
  await page.route(DETAIL_URL, route => route.fulfill({ json: TREADMILL }))
  await page.goto('/equipment/9007199254740993/fault-report')
  await page.locator('#equipment-description').fill('跑带打滑')
  await page.getByRole('link', { name: '返回器械详情' }).click()
  const dialog = page.getByRole('dialog', { name: '放弃已填写的内容？' })
  await expect(dialog).toContainText('故障描述还没有提交，返回后需要重新填写。')
  await expect(page).toHaveURL(/\/equipment\/9007199254740993\/fault-report$/)
  await dialog.getByRole('button', { name: '继续填写' }).click()
  await expect(dialog).toHaveCount(0)
  await page.locator('#equipment-description').fill('')
  await page.getByRole('link', { name: '返回器械详情' }).click()
  await expect(page).toHaveURL(/\/equipment\/9007199254740993$/)
})

test('mock：抽屉打开期间弹出离开确认对话框时，Esc 只关对话框、抽屉不动，再按 Esc 才关抽屉', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await signIn(page, ADMIN)
  // 建档页填了资产编号后离开会弹「放弃已填写的内容？」确认对话框（原生 <dialog> 的模态模式）。
  await page.goto('/admin/equipment/new')
  await page.locator('#equipment-asset-code').fill('TM-02')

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

test('mock：修改页同一路由换器械编号先确认，放弃后回填新器械', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(DETAIL_URL, route => {
    const id = new URL(route.request().url()).pathname.split('/').pop()
    return route.fulfill({ json: id === '6' ? DUMBBELL : TREADMILL })
  })
  // 两个修改页之间没有直达链接：先整页加载器械 6 的修改页，再用 history API 在同一文档里
  // 压入跑步机修改页的历史项并通知路由器（等价于应用内跳转），这样浏览器后退才是同文档的
  // 路由参数更新，而不是重新加载整个页面。
  await page.goto('/admin/equipment/6/edit')
  await expect(page.locator('#equipment-name')).toHaveValue('可调哑铃架')
  await page.evaluate(path => {
    const previous = window.history.state ?? { position: 0 }
    const state = { ...previous, back: window.location.pathname, current: path, forward: null, position: previous.position + 1 }
    window.history.pushState(state, '', path)
    window.dispatchEvent(new PopStateEvent('popstate', { state }))
  }, '/admin/equipment/9007199254740993/edit')
  await expect(page.locator('#equipment-name')).toHaveValue('跑步机 01')
  // 表单没有改动时换器械不弹确认，直接回填新器械。
  await expect(page.getByRole('dialog', { name: '放弃已填写的内容？' })).toHaveCount(0)
  await page.locator('#equipment-name').fill('跑步机 01（东）')

  await page.goBack()
  const dialog = page.getByRole('dialog', { name: '放弃已填写的内容？' })
  await expect(dialog).toContainText('名称和位置还没有保存，返回后需要重新填写。')
  await dialog.getByRole('button', { name: '继续填写' }).click()
  await expect(dialog).toHaveCount(0)
  // 不离开时路由器把地址恢复为弹窗前的修改页，已填的内容不动。
  await expect(page).toHaveURL(/\/equipment\/9007199254740993\/edit$/)
  await expect(page.locator('#equipment-name')).toHaveValue('跑步机 01（东）')

  await page.goBack()
  await expect(page.getByRole('dialog', { name: '放弃已填写的内容？' })).toBeVisible()
  await page.getByRole('dialog', { name: '放弃已填写的内容？' }).getByRole('button', { name: '放弃' }).click()
  await expect(page).toHaveURL(/\/equipment\/6\/edit$/)
  await expect(page.locator('#equipment-name')).toHaveValue('可调哑铃架')
  await expect(page.locator('#equipment-location')).toHaveValue('二楼力量区')
})

test('mock：列表三列取合同上限时 1024～1280 宽不横向滚动，表格只在面板内滚动', async ({ page }) => {
  await signIn(page, ADMIN)
  // 资产编号、名称与位置都取合同上限（50 / 100 / 100 字符）：表格的最小内容宽约 1114px，
  // 比 1280 宽的内容区还宽；页面网格的列可收缩（`.page` 的 `minmax(0, 1fr)`），这份宽度只在面板里滚动。
  const longItems = [0, 1].map(index => ({
    id: String(31 + index), assetCode: 'A'.repeat(50), name: '名'.repeat(100), location: '位'.repeat(100),
    status: 'available', createdAt: CREATED, updatedAt: UPDATED,
  }))
  await page.route(LIST_URL, route => route.fulfill({ json: listPage(longItems, 45) }))
  await page.goto('/admin/equipment')
  await expect(rows(page)).toHaveCount(2)
  for (const width of [1024, 1152, 1280]) {
    await page.setViewportSize({ width, height: 768 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    // 超宽的表只在面板内滚动：面板内容比可见区宽。
    const sheet = page.locator('.equipment-list-sheet')
    const [sheetScroll, sheetClient] = await sheet.evaluate(el => [el.scrollWidth, el.clientWidth])
    expect(sheetScroll, `${width} 宽面板内容`).toBeGreaterThan(sheetClient)
    // 记分牌、筛选条与分页条保持内容区宽度，不被超宽的表一起撑开（1024 下 712）。
    const blockWidths = await page.evaluate(() =>
      ['.board', '.filters', '.pager'].map(selector => Math.round(document.querySelector(selector)!.getBoundingClientRect().width)))
    expect(new Set(blockWidths).size, `${width} 宽三块同宽`).toBe(1)
    expect(blockWidths[0], `${width} 宽不超过视口`).toBeLessThanOrEqual(clientWidth)
    expect(blockWidths[0], `${width} 宽内容区`).toBe(width - 312)
  }
  // 短值数据：三列放得下，面板不再滚动，三块仍是内容区宽度。
  await page.route(LIST_URL, route => route.fulfill({ json: listPage(EQUIPMENT) }))
  await page.reload()
  await expect(rows(page)).toHaveCount(3)
  await page.setViewportSize({ width: 1024, height: 768 })
  const [scrollWidth, clientWidth] = await page.evaluate(() =>
    [document.documentElement.scrollWidth, document.documentElement.clientWidth])
  expect(scrollWidth).toBe(clientWidth)
  const [sheetScroll, sheetClient] = await page.locator('.equipment-list-sheet').evaluate(el => [el.scrollWidth, el.clientWidth])
  expect(sheetScroll).toBe(sheetClient)
})
