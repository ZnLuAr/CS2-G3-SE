import { expect, test, type Page, type Route } from '@playwright/test'
import { signIn } from './support'

// 会员资料修改页 /front/members/:memberId/edit：用 page.route() 拦截 GET / PUT /api/members/<id>，
// 核对进入、保存成功回详情页、422 行内错误、结果未知后的三方比较与离开确认。响应形状按合同 MemberView 与错误体。
const RECEPTIONIST = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const CREATED = '2026-10-19T02:00:00Z'
const UPDATED = '2026-10-26T02:00:00Z'
const MEMBER = { id: '1043', name: '林晓棠', phone: '13900000002', status: 'active', archivedAt: null, createdAt: CREATED, updatedAt: UPDATED }
/** 保存成功后服务器返回的档案：姓名已改。 */
const RENAMED = { ...MEMBER, name: '林晓棠（已更新）' }
/** 其他人先改过的情况：核实取回的第三方值。 */
const OTHER = { ...MEMBER, name: '顾清清', phone: '13800000000' }
const LIST_PAGE = { items: [MEMBER, { ...MEMBER, id: '1044', name: '顾清清' }], total: 2, page: 1, pageSize: 20 }
const EDIT_PATH = '/front/members/1043/edit'
const DETAIL_PATH = '/front/members/1043'
const LIST_URL = /\/api\/members(\?|$)/
// 详情与修改共用 /api/members/<id>：GET 取档案，PUT 保存。
const MEMBER_URL = /\/api\/members\/\d+$/
const SAVED_NOTICE = '资料已保存'

function errorPayload(message: string, action: string, errorType: string, fields?: string[]) {
  return { message, action, errorType, requestId: null, recordId: null, ...(fields ? { fields } : {}) }
}

const VERIFY_ERROR = errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError')

interface PutBody { name: string; phone: string | null }

/**
 * 拦截修改页涉及的接口并记录请求。GET 默认返回原值，PUT 默认按请求体回一份已更新的档案；调用方可按次覆盖。
 */
async function mockMembersApi(page: Page, handle: {
  get?: (route: Route, index: number) => Promise<void>
  put?: (route: Route, index: number, body: PutBody) => Promise<void>
} = {}) {
  const gets: string[] = []
  const puts: PutBody[] = []
  await page.route(MEMBER_URL, async route => {
    if (route.request().method() === 'PUT') {
      const body = route.request().postDataJSON() as PutBody
      puts.push(body)
      if (handle.put) {
        await handle.put(route, puts.length - 1, body)
        return
      }
      await route.fulfill({ json: { ...MEMBER, name: body.name, phone: body.phone } })
      return
    }
    gets.push(new URL(route.request().url()).pathname)
    if (handle.get) {
      await handle.get(route, gets.length - 1)
      return
    }
    await route.fulfill({ json: MEMBER })
  })
  await page.route(LIST_URL, route => route.fulfill({ json: LIST_PAGE }))
  return { gets, puts }
}

async function openEdit(page: Page): Promise<void> {
  await page.goto(EDIT_PATH)
  await expect(page.getByRole('heading', { level: 1, name: '修改资料' })).toBeVisible()
  await expect(page.locator('#member-name')).toHaveValue('林晓棠')
}

const saveButton = (page: Page) => page.getByRole('button', { name: '保存修改', exact: true })

test('mock：从列表进入详情再点「修改资料」：地址为 /front/members/1043/edit，标题「修改资料」，表单回填原值并在上下文行显示号牌与姓名；未修改时「保存修改」禁用，改了姓名才可点；「返回详情」指回详情；详情与修改页共用同一次 GET', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockMembersApi(page)
  await page.goto('/front/members')
  await expect(page.locator('tbody tr')).toHaveCount(2)
  await page.locator('tbody tr').first().click()
  await expect(page).toHaveURL(new RegExp(`${DETAIL_PATH}$`))
  await page.getByRole('link', { name: '修改资料', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`${EDIT_PATH}$`))
  await expect(page.getByRole('heading', { level: 1, name: '修改资料' })).toBeVisible()
  const form = page.getByRole('form', { name: '修改资料' })
  await expect(form).toBeVisible()
  await expect(page.locator('#member-name')).toHaveValue('林晓棠')
  await expect(page.locator('#member-phone')).toHaveValue('13900000002')
  await expect(page.locator('#member-name')).toHaveAttribute('aria-required', 'true')
  await expect(page.locator('.form__context .plate')).toHaveText('1043')
  await expect(page.locator('.form__context')).toContainText('林晓棠')
  await expect(page.locator('.form__legend')).toHaveText('带 * 的为必填项')
  // 页面自己不带 h1，标题与唯一的主按钮来自外壳与表单。
  await expect(page.locator('h1')).toHaveCount(1)
  await expect(page.locator('.btn-primary')).toHaveText('保存修改')
  // 详情页查过一次，修改页直接用缓存里的原值，没有再发 GET。
  expect(api.gets).toEqual(['/api/members/1043'])
  expect(api.puts).toEqual([])

  // 未修改时按钮禁用；改了姓名才可点，改回去再次禁用。
  await expect(saveButton(page)).toBeDisabled()
  await page.locator('#member-name').fill('林晓棠（已更新）')
  await expect(saveButton(page)).toBeEnabled()
  await page.locator('#member-name').fill('林晓棠')
  await expect(saveButton(page)).toBeDisabled()
  await expect(page.locator('.back')).toHaveText('返回详情')
  await expect(page.locator('.back')).toHaveAttribute('href', DETAIL_PATH)
  expect(api.puts).toEqual([])
})

test('mock：保存成功：只发一次 PUT /api/members/1043，请求体只有 name 与 phone（修剪首尾空白、没有 requestId 与 id）；回到详情页显示一次「资料已保存」并用新姓名渲染，刷新后提示不再出现', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockMembersApi(page)
  await openEdit(page)
  await page.locator('#member-name').fill(' 林晓棠（已更新） ')
  await saveButton(page).click()
  await expect(page).toHaveURL(new RegExp(`${DETAIL_PATH}$`))
  await expect(page.getByRole('heading', { level: 1, name: '会员详情' })).toBeVisible()
  const notice = page.locator('.notice--ok')
  await expect(notice).toHaveText(SAVED_NOTICE)
  await expect(page.locator('.notice--ok')).toHaveCount(1)
  await expect(page.locator('.member-card__name')).toHaveText('林晓棠（已更新）')
  // 保存后「修改资料」仍是详情页唯一的主按钮；详情用 PUT 返回的档案渲染，没有再发 GET。
  await expect(page.locator('.btn-primary')).toHaveText('修改资料')
  expect(api.puts).toEqual([{ name: '林晓棠（已更新）', phone: '13900000002' }])
  expect(api.gets).toEqual(['/api/members/1043'])

  // 标记只显示一次：刷新后不再出现。
  await page.reload()
  await expect(page.locator('.member-card__name')).toBeVisible()
  await expect(page.locator('.notice--ok')).toHaveCount(0)
  expect(api.puts).toHaveLength(1)
})

test('mock：422 字段错误显示在对应输入框下并保留输入，表单顶部不重复提示；修正后重新提交成功回详情页', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockMembersApi(page, {
    put: (route, index) => index === 0
      ? route.fulfill({ status: 422, json: errorPayload('请求字段格式不正确', 'continue', 'ValidationError', ['phone']) })
      : route.fulfill({ json: { ...MEMBER, name: '林晓棠（已更新）', phone: null } }),
  })
  await openEdit(page)
  await page.locator('#member-name').fill('林晓棠（已更新）')
  await page.locator('#member-phone').fill('abc')
  await saveButton(page).click()
  await expect(page.locator('#member-phone-error')).toHaveText('请求字段格式不正确')
  await expect(page.locator('#member-phone')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#member-phone')).toHaveAttribute('aria-describedby', 'member-phone-error')
  await expect(page.locator('#member-phone-hint')).toHaveCount(0)
  await expect(page.locator('#member-name-error')).toHaveCount(0)
  await expect(page.locator('.notice')).toHaveCount(0)
  await expect(page.locator('#member-name')).toHaveValue('林晓棠（已更新）')
  await expect(page.locator('#member-phone')).toHaveValue('abc')
  await expect(saveButton(page)).toBeEnabled()
  await expect(page).toHaveURL(new RegExp(`${EDIT_PATH}$`))
  expect(api.puts).toHaveLength(1)

  // 修正后重新提交：联系方式留空时显式发送 null；成功后回详情页。
  await page.locator('#member-phone').fill('')
  await saveButton(page).click()
  await expect(page).toHaveURL(new RegExp(`${DETAIL_PATH}$`))
  await expect(page.locator('.notice--ok')).toHaveText(SAVED_NOTICE)
  expect(api.puts).toEqual([
    { name: '林晓棠（已更新）', phone: 'abc' },
    { name: '林晓棠（已更新）', phone: null },
  ])
})

test('mock：PUT 返回 503 verify 时自动 GET 核实：取回提交值视为已保存，回详情页显示「资料已保存」，不再发 PUT', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockMembersApi(page, {
    put: route => route.fulfill({ status: 503, json: VERIFY_ERROR }),
    get: (route, index) => route.fulfill({ json: index === 0 ? MEMBER : RENAMED }),
  })
  await openEdit(page)
  await page.locator('#member-name').fill('林晓棠（已更新）')
  await saveButton(page).click()
  await expect(page).toHaveURL(new RegExp(`${DETAIL_PATH}$`))
  await expect(page.locator('.notice--ok')).toHaveText(SAVED_NOTICE)
  await expect(page.locator('.member-card__name')).toHaveText('林晓棠（已更新）')
  expect(api.puts).toHaveLength(1)
  // 载入一次、核实一次，都按会员编号。
  expect(api.gets).toEqual(['/api/members/1043', '/api/members/1043'])
})

test('mock：核实取回原值：留在修改页提示「保存没有成功」，输入保留、不发第二次 PUT；再点「保存修改」成功后回详情页', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockMembersApi(page, {
    put: (route, index) => index === 0 ? route.fulfill({ status: 503, json: VERIFY_ERROR }) : route.fulfill({ json: RENAMED }),
  })
  await openEdit(page)
  await page.locator('#member-name').fill('林晓棠（已更新）')
  await saveButton(page).click()
  const alert = page.locator('form .notice--err')
  await expect(alert).toHaveAttribute('role', 'alert')
  await expect(alert).toHaveText('保存没有成功，修改过的内容还在，改好后请再保存。')
  await expect(alert.locator('button')).toHaveCount(0)
  await expect(page.locator('#member-name')).toHaveValue('林晓棠（已更新）')
  await expect(page.locator('#member-phone')).toHaveValue('13900000002')
  await expect(page.locator('#member-name')).toBeEnabled()
  await expect(saveButton(page)).toBeEnabled()
  await expect(page).toHaveURL(new RegExp(`${EDIT_PATH}$`))
  await expect(page.locator('.notice--ok')).toHaveCount(0)
  expect(api.puts).toHaveLength(1)
  expect(api.gets).toEqual(['/api/members/1043', '/api/members/1043'])

  // 再保存是一次全新的 PUT，成功后回详情页并提示。
  await saveButton(page).click()
  await expect(page).toHaveURL(new RegExp(`${DETAIL_PATH}$`))
  await expect(page.locator('.notice--ok')).toHaveText(SAVED_NOTICE)
  expect(api.puts).toHaveLength(2)
  expect(api.puts[1]).toEqual(api.puts[0])
})

test('mock：PUT 网络失败后核实取回第三方值：留在修改页提示「保存结果未能确认，这份档案刚被其他人修改。」，输入仍是用户改过的值；「载入最新值」回填最新值并清掉提示，不发第二次 PUT', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockMembersApi(page, {
    put: route => route.abort(),
    get: (route, index) => route.fulfill({ json: index === 0 ? MEMBER : OTHER }),
  })
  await openEdit(page)
  await page.locator('#member-name').fill('林晓棠（已更新）')
  await saveButton(page).click()
  const notice = page.locator('form .notice--warn')
  await expect(notice).toHaveAttribute('role', 'status')
  await expect(notice.locator('.notice__body')).toHaveText('保存结果未能确认，这份档案刚被其他人修改。')
  await expect(notice.getByRole('button', { name: '载入最新值' })).toBeVisible()
  await expect(page.locator('#member-name')).toHaveValue('林晓棠（已更新）')
  await expect(page.locator('#member-phone')).toHaveValue('13900000002')
  await expect(page.locator('.form__context')).toContainText('林晓棠')
  await expect(page).toHaveURL(new RegExp(`${EDIT_PATH}$`))
  expect(api.puts).toHaveLength(1)

  // 载入最新值：输入框与上下文行都换成服务器上的值，提示条消失。
  await notice.getByRole('button', { name: '载入最新值' }).click()
  await expect(page.locator('#member-name')).toHaveValue('顾清清')
  await expect(page.locator('#member-phone')).toHaveValue('13800000000')
  await expect(page.locator('.form__context')).toContainText('顾清清')
  await expect(page.locator('.notice')).toHaveCount(0)
  await expect(page).toHaveURL(new RegExp(`${EDIT_PATH}$`))
  expect(api.puts).toHaveLength(1)
  expect(api.gets).toHaveLength(2)
})

test('mock：离开确认（页面上的「返回详情」）：未修改时直接回详情；改了姓名后先弹对话框「放弃已修改的内容？」，「继续修改」与 Esc 留在页面且输入保留，「放弃」才回详情，全程不发 PUT', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockMembersApi(page)
  await openEdit(page)

  // 未修改：直接回详情，不弹对话框，也没有「资料已保存」提示。
  await page.locator('.back').click()
  await expect(page).toHaveURL(new RegExp(`${DETAIL_PATH}$`))
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.locator('.notice--ok')).toHaveCount(0)

  // 浏览器后退回到修改页（重新挂载，表单干净）：改姓名后点「返回详情」先弹确认，页面不动。
  // 焦点在「返回详情」上用键盘打开对话框：初始焦点落在「继续修改」（安全的那个），关掉后焦点回到「返回详情」。
  await page.goBack()
  await expect(page).toHaveURL(new RegExp(`${EDIT_PATH}$`))
  await expect(page.locator('#member-name')).toHaveValue('林晓棠')
  await page.locator('#member-name').fill('林晓棠（已更新）')
  await page.locator('.back').focus()
  await page.locator('.back').press('Enter')
  const dialog = page.getByRole('dialog', { name: '放弃已修改的内容？' })
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('返回后这次修改不会保存。')
  await expect(dialog.getByRole('button', { name: '继续修改' })).toHaveClass(/btn-primary/)
  await expect(dialog.getByRole('button', { name: '放弃' })).toHaveClass(/btn-danger/)
  await expect(dialog.getByRole('button', { name: '继续修改' })).toBeFocused()
  await expect(page).toHaveURL(new RegExp(`${EDIT_PATH}$`))
  await dialog.getByRole('button', { name: '继续修改' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(page.locator('#member-name')).toHaveValue('林晓棠（已更新）')
  await expect(page.locator('.back')).toBeFocused()

  // Esc 关闭对话框视为不离开：焦点同样先在「继续修改」上，关掉后回到「返回详情」。
  await page.locator('.back').focus()
  await page.locator('.back').press('Enter')
  await expect(dialog).toBeVisible()
  await expect(dialog.getByRole('button', { name: '继续修改' })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(page).toHaveURL(new RegExp(`${EDIT_PATH}$`))
  await expect(page.locator('#member-name')).toHaveValue('林晓棠（已更新）')
  await expect(page.locator('.back')).toBeFocused()

  // 放弃：回到详情页，这次没有保存，没有提示。
  await page.locator('.back').click()
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: '放弃' }).click()
  await expect(page).toHaveURL(new RegExp(`${DETAIL_PATH}$`))
  await expect(dialog).toHaveCount(0)
  await expect(page.locator('.member-card__name')).toHaveText('林晓棠')
  await expect(page.locator('.notice--ok')).toHaveCount(0)
  expect(api.puts).toEqual([])
})

test('mock：浏览器后退同样先确认：从详情点「修改资料」进入，改了姓名后后退弹对话框，「继续修改」留在修改页且输入保留；再次后退点「放弃」回到详情', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockMembersApi(page)
  await page.goto(DETAIL_PATH)
  await page.getByRole('link', { name: '修改资料', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`${EDIT_PATH}$`))
  await page.locator('#member-name').fill('林晓棠（已更新）')

  const dialog = page.getByRole('dialog', { name: '放弃已修改的内容？' })
  await page.goBack()
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: '继续修改' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(page).toHaveURL(new RegExp(`${EDIT_PATH}$`))
  await expect(page.locator('#member-name')).toHaveValue('林晓棠（已更新）')

  await page.goBack()
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: '放弃' }).click()
  await expect(page).toHaveURL(new RegExp(`${DETAIL_PATH}$`))
  await expect(dialog).toHaveCount(0)
  await expect(page.locator('.member-card__name')).toHaveText('林晓棠')
  await expect(page.locator('.notice--ok')).toHaveCount(0)
  expect(api.puts).toEqual([])
})

test('mock：改了姓名后刷新页面：浏览器弹出 beforeunload 确认，选「留在页面」（dismiss）后导航被中止、输入仍是改过的值；改回原值后刷新不再拦、页面重载', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  const api = await mockMembersApi(page)
  await openEdit(page)
  await page.locator('#member-name').fill('林晓棠（已更新）')

  // 触发刷新并等 beforeunload 对话框；dismiss 表示留在页面，这次导航被浏览器中止。被 beforeunload
  // 中止的导航不会让 Playwright 的 reload 结算，不等它（页面状态由下面的 URL 与输入值断言核对）。
  const dialogPromise = page.waitForEvent('dialog')
  void page.reload().catch(() => {})
  const unloadDialog = await dialogPromise
  expect(unloadDialog.type()).toBe('beforeunload')
  await unloadDialog.dismiss()
  await expect(page).toHaveURL(new RegExp(`${EDIT_PATH}$`))
  await expect(page.locator('#member-name')).toHaveValue('林晓棠（已更新）')
  expect(api.puts).toEqual([])

  // 表单干净（改回原值）后刷新：不再拦，页面直接重载并回填原值。
  await page.locator('#member-name').fill('林晓棠')
  await page.reload()
  await expect(page.locator('#member-name')).toHaveValue('林晓棠')
  await expect(page).toHaveURL(new RegExp(`${EDIT_PATH}$`))
})
