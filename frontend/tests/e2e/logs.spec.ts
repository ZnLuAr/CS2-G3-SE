import { expect, test, type Page } from '@playwright/test'
import { signIn } from './support'

// 日志浏览页的端到端核对：全部用 mock 接口驱动，只核对前端行为，不依赖真实后端。
// 快照是进程内状态，POST /api/log-snapshots 每次返回新标识；条目查询挂在快照标识下。
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const SNAPSHOT_A = {
  snapshotId: 'a'.repeat(32),
  capturedAt: '2026-12-06T02:00:00Z',
  totalCount: 3,
  skippedLines: 0,
  operations: ['attendance.check_in', 'member.create'],
}
const SNAPSHOT_B = { ...SNAPSHOT_A, snapshotId: 'b'.repeat(32), totalCount: 2, operations: ['member.create'] }
const ERROR_ENTRY = {
  timestamp: '2026-12-06T01:30:00Z',
  level: 'ERROR',
  operation: 'attendance.check_in',
  outcome: 'failed',
  actorId: '7',
  requestId: '550e8400-e29b-41d4-a716-446655440000',
  resultId: null,
  errorType: 'ScheduleConflict',
  errorMessage: '该时段已被预约',
  attendanceChange: null,
  frames: [{ filename: 'src/web/routers/logs.py', lineNumber: 42, functionName: 'list_entries' }],
  truncated: true,
}
const INFO_ENTRY = {
  timestamp: '2026-12-06T01:00:00Z',
  level: 'INFO',
  operation: 'member.create',
  outcome: 'success',
  actorId: '1',
  requestId: null,
  resultId: null,
  errorType: null,
  errorMessage: null,
  attendanceChange: null,
  frames: [],
  truncated: false,
}
const PAGE = { items: [ERROR_ENTRY, INFO_ENTRY], total: 3, page: 1, pageSize: 20 }
const SNAPSHOT_URL = /\/api\/log-snapshots$/
const ENTRIES_URL = /\/api\/log-snapshots\/[0-9a-f]{32}\/entries/
// 调用帧路径超过 60 个字符：390 宽下放不下，靠折行验证不溢出。
const LONG_FRAMES_ENTRY = {
  ...ERROR_ENTRY,
  truncated: false,
  frames: [
    { filename: 'src/features/operation-logs/domain/services/audit_log_query_service.py', lineNumber: 128, functionName: 'collect_filtered_entries' },
    { filename: 'src/features/operation-logs/domain/repositories/audit_log_query_repository.py', lineNumber: 64, functionName: 'select_page_by_snapshot' },
  ],
}

function errorPayload(message: string, action: string, errorType: string) {
  return { message, action, errorType, requestId: null, recordId: null }
}

async function openLogs(page: Page, options: { snapshot?: object; entries?: object; url?: string; rowCount?: number } = {}): Promise<void> {
  await signIn(page, ADMIN)
  await page.route(SNAPSHOT_URL, route => route.fulfill({ json: options.snapshot ?? SNAPSHOT_A }))
  await page.route(ENTRIES_URL, route => route.fulfill({ json: options.entries ?? PAGE }))
  await page.goto(options.url ?? '/admin/logs')
  await expect(page.locator('tbody tr:not(.log-detail)')).toHaveCount(options.rowCount ?? 2)
}

test('mock：管理员进入日志页自动创建快照，渲染快照信息、条目表格与展开详情', async ({ page }) => {
  await openLogs(page)
  await expect(page).toHaveURL(/\/admin\/logs$/)
  await expect(page.getByRole('heading', { level: 1, name: '运行日志' })).toBeVisible()
  await expect(page.getByText('2026-12-06 10:00')).toBeVisible()
  await expect(page.getByText('快照内条目3')).toBeVisible()
  await expect(page.getByText('共 3 条日志')).toBeVisible()
  const rows = page.locator('tbody tr:not(.log-detail)')
  await expect(rows.nth(0)).toContainText('ERROR')
  await expect(rows.nth(0)).toContainText('失败')
  await expect(page.getByText('时间按浏览器时区显示。')).toBeVisible()

  await rows.nth(0).click()
  const detail = page.locator('.log-detail')
  await expect(detail).toContainText('ScheduleConflict')
  await expect(detail).toContainText('该时段已被预约')
  await expect(detail).toContainText('src/web/routers/logs.py:42 list_entries')
  await expect(detail).toContainText('该条日志超过大小上限被截断，内容可能不完整。')
})

test('mock：级别与操作下拉立即生效并写地址栏，文本筛选提交后刷新还原', async ({ page }) => {
  await openLogs(page)
  await page.getByLabel('日志级别').selectOption('ERROR')
  await expect(page).toHaveURL(/\/admin\/logs\?level=ERROR$/)
  await page.getByLabel('操作名称').selectOption('member.create')
  await expect(page).toHaveURL(/level=ERROR&operation=member\.create$/)

  await page.getByLabel('操作者编号').fill('7')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect(page).toHaveURL(/actorId=7$/)
  await expect(page.getByRole('button', { name: '清除筛选' })).toBeVisible()

  await page.reload()
  await expect(page.getByLabel('日志级别')).toHaveValue('ERROR')
  await expect(page.getByLabel('操作名称')).toHaveValue('member.create')
  await expect(page.getByLabel('操作者编号')).toHaveValue('7')
})

test('mock：条目 409 提示快照失效，重新创建后沿用筛选恢复列表', async ({ page }) => {
  await signIn(page, ADMIN)
  let snapshotCount = 0
  await page.route(SNAPSHOT_URL, route => {
    snapshotCount += 1
    return route.fulfill({ json: snapshotCount === 1 ? SNAPSHOT_A : SNAPSHOT_B })
  })
  const entries409 = { status: 409, json: errorPayload('日志快照已过期，请重新创建', 'continue', 'ConflictError') }
  await page.route(ENTRIES_URL, route => {
    const snapshotId = new URL(route.request().url()).pathname.split('/')[3]
    if (snapshotId === SNAPSHOT_A.snapshotId) return route.fulfill(entries409)
    return route.fulfill({ json: { items: [INFO_ENTRY], total: 2, page: 1, pageSize: 20 } })
  })
  await page.goto('/admin/logs?level=ERROR')
  const notice = page.locator('.notice--warn')
  await expect(notice).toContainText('日志快照已失效')
  await expect(notice).toContainText('快照创建已超过 10 分钟')
  await expect(page.locator('form.filters')).toBeVisible()
  await expect(page.locator('table')).toHaveCount(0)

  await notice.getByRole('button', { name: '重新创建' }).click()
  await expect(page.locator('.notice--warn')).toHaveCount(0)
  await expect(page.locator('tbody tr:not(.log-detail)')).toHaveCount(1)
  await expect(page.getByLabel('日志级别')).toHaveValue('ERROR')
  expect(snapshotCount).toBe(2)
})

test('mock：「刷新快照」发第二次 POST 回第 1 页，失效操作在新快照中静默回落', async ({ page }) => {
  await openLogs(page, { url: '/admin/logs?operation=attendance.check_in&page=1' })
  await page.route(SNAPSHOT_URL, route => route.fulfill({ json: SNAPSHOT_B }))

  await page.getByRole('button', { name: '刷新快照' }).click()
  await expect(page).toHaveURL(/\/admin\/logs$/)
  await expect(page.getByLabel('操作名称')).toHaveValue('')
  await expect(page.locator('tbody tr:not(.log-detail)')).toHaveCount(2)
})

test('mock：空快照与筛选无结果文案区分；清除筛选还原地址栏', async ({ page }) => {
  await openLogs(page, { entries: { items: [], total: 0, page: 1, pageSize: 20 }, rowCount: 0 })
  await expect(page.getByText('日志还是空的')).toBeVisible()

  await page.goto('/admin/logs?operation=member.create')
  await expect(page.getByText('没有找到匹配的日志条目')).toBeVisible()
  await page.getByRole('button', { name: '清除筛选' }).first().click()
  await expect(page).toHaveURL(/\/admin\/logs$/)
  await expect(page.getByText('日志还是空的')).toBeVisible()
})

test('mock：390 / 1024 宽展开长调用帧的条目，调用帧折行不撑出表格与展开块', async ({ page }) => {
  await openLogs(page, { entries: { items: [LONG_FRAMES_ENTRY, INFO_ENTRY], total: 2, page: 1, pageSize: 20 }, rowCount: 2 })
  for (const width of [390, 1024]) {
    await page.setViewportSize({ width, height: 844 })
    if (await page.locator('.log-detail').count() === 0) await page.locator('tbody tr:not(.log-detail)').first().click()
    await expect(page.locator('.log-detail')).toBeVisible()

    // 页面本身不横向滚动：表格超宽时收进面板（.table-block > .sheet 的 overflow-x: auto）里滚动，单元格内容不被裁掉。
    const [pageScrollWidth, pageClientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth] as const)
    expect(pageScrollWidth, `${width} 宽页面`).toBe(pageClientWidth)
    const [tableScrollWidth, tableClientWidth] = await page.locator('table').evaluate(
      table => [table.scrollWidth, table.clientWidth] as const)
    expect(tableScrollWidth, `${width} 宽展开行不撑出表格`).toBeLessThanOrEqual(tableClientWidth)
    const [sheetScrollWidth, sheetClientWidth] = await page.locator('.table-block > .sheet').evaluate(
      sheet => [sheet.scrollWidth, sheet.clientWidth] as const)
    expect(sheetScrollWidth, `${width} 宽面板内容不超出面板`).toBeLessThanOrEqual(sheetClientWidth)
    // 展开块自身也不产生横向溢出：帧放不下时折行，不允许内部出现被裁掉或可滚动的区域。
    const [tdScrollWidth, tdClientWidth] = await page.locator('.log-detail td').evaluate(
      td => [td.scrollWidth, td.clientWidth] as const)
    expect(tdScrollWidth, `${width} 宽展开块`).toBeLessThanOrEqual(tdClientWidth)
    // 回归锁：块级帧的右缘按定义不超包含块，这条只在调用帧改回 nowrap 或行内显示时失败。
    const [frameRights, tdContentRight] = await page.evaluate(() => {
      const td = document.querySelector('.log-detail td')!
      const tdStyle = getComputedStyle(td)
      const contentRight = td.getBoundingClientRect().right
        - parseFloat(tdStyle.borderRightWidth) - parseFloat(tdStyle.paddingRight)
      const frames = [...document.querySelectorAll('.log-detail__frame')]
      return [frames.map(frame => frame.getBoundingClientRect().right), contentRight] as const
    })
    expect(frameRights.length, `${width} 宽`).toBe(2)
    for (const right of frameRights) expect(right, `${width} 宽帧右缘`).toBeLessThanOrEqual(tdContentRight)
  }
})

test('mock：表格行支持键盘展开，键盘聚焦带焦点环，回车展开、空格收起', async ({ page }) => {
  await openLogs(page)
  const rows = page.locator('tbody tr:not(.log-detail)')
  // 脚本聚焦第二行后按 Shift+Tab：焦点经键盘回到第一行，行获得键盘焦点环。
  await rows.nth(1).focus()
  await page.keyboard.press('Shift+Tab')
  await expect(rows.nth(0)).toBeFocused()

  const focusMetrics = await rows.nth(0).evaluate(row => {
    const style = getComputedStyle(row)
    return { outlineStyle: style.outlineStyle, outlineOffset: style.outlineOffset, focusVisible: row.matches(':focus-visible') }
  })
  expect(focusMetrics.focusVisible).toBe(true)
  expect(focusMetrics.outlineStyle).not.toBe('none')
  expect(focusMetrics.outlineOffset).toBe('-2px')

  await page.keyboard.press('Enter')
  await expect(rows.nth(0)).toHaveAttribute('aria-expanded', 'true')
  await expect(page.locator('.log-detail')).toBeVisible()

  await page.keyboard.press(' ')
  await expect(rows.nth(0)).toHaveAttribute('aria-expanded', 'false')
  await expect(page.locator('.log-detail')).toHaveCount(0)
})

test('mock：快照创建失败显示原因与重试，重试成功后进入列表', async ({ page }) => {
  await signIn(page, ADMIN)
  let attempts = 0
  await page.route(SNAPSHOT_URL, route => {
    attempts += 1
    if (attempts === 1) return route.fulfill({ status: 403, json: errorPayload('只有管理员可以执行该操作', 'continue', 'PermissionDenied') })
    return route.fulfill({ json: SNAPSHOT_A })
  })
  await page.route(ENTRIES_URL, route => route.fulfill({ json: PAGE }))
  await page.goto('/admin/logs')
  const alert = page.getByRole('alert')
  await expect(alert).toContainText('日志快照创建失败')
  await expect(alert).toContainText('只有管理员可以执行该操作')
  await expect(page.locator('form.filters')).toHaveCount(0)

  await alert.getByRole('button', { name: '重试', exact: true }).click()
  await expect(page.locator('tbody tr:not(.log-detail)')).toHaveCount(2)
  expect(attempts).toBe(2)
})
