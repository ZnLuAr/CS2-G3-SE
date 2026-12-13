import { expect, test, type Locator, type Page } from '@playwright/test'
import { signIn } from './support'

// 设计系统（方向 A「运动表现 / 记分牌」，令牌与样式类见 src/app/styles.css）在真实渲染结果上的核对：
// 布局尺寸、触控目标、记分牌、一页一个主按钮、焦点环、对比度、减少动效、深色主题、抽屉、字体随包。
const RECEPTIONIST = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const CREATED = '2026-10-19T02:00:00Z'
// 形状按合同 AccountView；三条覆盖会员、停用教练、管理员三种行。
const ACCOUNTS = [
  { id: '12', username: 'alice', role: 'member', isActive: true, memberId: '34', coachId: null },
  { id: '7', username: 'bob_coach', role: 'coach', isActive: false, memberId: null, coachId: '13' },
  { id: '8', username: 'carol', role: 'admin', isActive: true, memberId: null, coachId: null },
]
const ACCOUNT_PAGE = { items: ACCOUNTS, total: 3, page: 1, pageSize: 20 }
const ACCOUNTS_URL = /\/api\/accounts(\?|$)/
// 形状按合同 MemberView；20 条正好一页。
const MEMBERS = Array.from({ length: 20 }, (_, index) => ({
  id: String(1042 + index),
  name: `会员${index}`,
  phone: index % 4 === 2 ? null : `1380000${String(index).padStart(4, '0')}`,
  status: index % 5 === 4 ? 'archived' : 'active',
  archivedAt: null,
  createdAt: CREATED,
  updatedAt: CREATED,
}))
const PAGE = { items: MEMBERS, total: 128, page: 1, pageSize: 20 }
const EMPTY_PAGE = { items: [], total: 0, page: 1, pageSize: 20 }
const LIST_URL = /\/api\/members(\?|$)/
// 详情接口：/api/members/ 后面跟编号；与列表的 LIST_URL 互不匹配。
const DETAIL_URL = /\/api\/members\//
// 建档结果核实接口；建档 POST 与列表共用 LIST_URL，按请求方法区分。
const BY_REQUEST_URL = /\/api\/members\/by-request\//
// 详情页会员卡与键值的样例，形状按合同 MemberView。
const DETAIL_MEMBER = { id: '1043', name: '林晓棠', phone: '13800000000', status: 'active', archivedAt: null, createdAt: CREATED, updatedAt: CREATED }
// 评价页样例，形状按合同 ReviewView。
const REVIEW = { id: '1062', bookingId: '8', memberId: '11', sessionId: '5', coachId: '13', rating: 4, comment: '教练很专业', createdAt: CREATED }
const LIME = 'rgb(198, 240, 0)'
const BONE = 'rgb(243, 242, 238)'

async function openList(page: Page, path = '/front/members'): Promise<void> {
  await signIn(page, RECEPTIONIST)
  await page.route(LIST_URL, route => route.fulfill({ json: PAGE }))
  await page.goto(path)
  await expect(page.locator('tbody tr')).toHaveCount(20)
}

async function openDetail(page: Page, path = '/front/members/1043'): Promise<void> {
  await signIn(page, RECEPTIONIST)
  await page.route(DETAIL_URL, route => route.fulfill({ json: DETAIL_MEMBER }))
  await page.goto(path)
  await expect(page.locator('dl.kv')).toBeVisible()
}

/** 管理员账号列表初始态：有数据的列表页，新建按钮是次按钮，页面上没有打开的面板。 */
async function openAccounts(page: Page): Promise<void> {
  await signIn(page, ADMIN)
  await page.route(ACCOUNTS_URL, route => route.fulfill({ json: ACCOUNT_PAGE }))
  await page.goto('/admin/accounts')
  await expect(page.locator('tbody tr')).toHaveCount(3)
}

// 经营统计页的四个读取接口样例（形状按合同 §13.8.1），供报表页布局核对项使用。
const REPORT_REVENUE = {
  window: { start: '2026-11-30T16:00:00Z', end: '2026-12-07T16:00:00Z' },
  totalPaymentCount: 128, totalAmount: '12345.00',
  breakdowns: [
    { saleKind: 'gym_card', paymentCount: 100, totalAmount: '10000.00' },
    { saleKind: 'lesson_package', paymentCount: 28, totalAmount: '2345.00' },
  ],
}
const REPORT_STATS = {
  asOf: '2026-12-06T06:30:00Z', businessDate: '2026-12-06',
  activeMemberProfiles: 120, archivedMemberProfiles: 8, validDurationGymCardCount: 60, usableVisitGymCardCount: 34,
  membersWithGymAccess: 90, futureDurationGymCards: 5, expiredDurationGymCards: 12, exhaustedVisitGymCards: 7,
  voidGymCards: 3, remainingVisitEntries: 210, activeLessonPackageCount: 45, futureLessonPackages: 9,
  expiredLessonPackages: 15, voidLessonPackages: 2, exhaustedLessonPackages: 11, remainingLessons: 180,
  availableLessons: 150, reservedLessons: 30,
}
const REPORT_SESSION_PAGE = {
  items: [{
    sessionId: '12', startsAt: '2026-12-01T02:00:00Z', reservedCount: 0, checkedInCount: 0,
    completedCount: 5, noShowCount: 1, cancelledCount: 2, attendanceRate: '0.8333',
  }],
  total: 1, page: 1, pageSize: 20,
}
const REPORT_COACH_PAGE = {
  items: [{ coachId: '7', coachName: '林教练', completedSessions: 12, attendedMembers: 30 }],
  total: 1, page: 1, pageSize: 20,
}

async function openReports(page: Page): Promise<void> {
  await signIn(page, ADMIN)
  await page.route(/\/api\/reports\/revenue/, route => route.fulfill({ json: REPORT_REVENUE }))
  await page.route(/\/api\/reports\/entitlements/, route => route.fulfill({ json: REPORT_STATS }))
  await page.route(/\/api\/reports\/sessions/, route => route.fulfill({ json: REPORT_SESSION_PAGE }))
  await page.route(/\/api\/reports\/coaches/, route => route.fulfill({ json: REPORT_COACH_PAGE }))
  await page.goto('/admin/reports')
  await expect(page.locator('.board__big')).toHaveText('12,345.00')
}

/** 一组元素外框的某个边（CSS 像素），用来核对是否并排或对齐。 */
async function edges(page: Page, selector: string, side: 'top' | 'left'): Promise<number[]> {
  return page.locator(selector).evaluateAll((elements, side) =>
    elements.map(element => (element as HTMLElement).getBoundingClientRect()[side]), side)
}

/** 一组元素的外框高度（CSS 像素）。 */
async function heights(page: Page, selector: string): Promise<number[]> {
  return page.locator(selector).evaluateAll(elements =>
    elements.map(element => (element as HTMLElement).getBoundingClientRect().height))
}

/**
 * 量场地待核实提示条的正文列与按钮行位置：纵向排布的验收线是按钮行上沿不低于正文下沿；
 * 量到的数字打进测试输出，供开发记录按实际值引用。
 */
async function measureNotice(page: Page, label: string, scope: string): Promise<void> {
  const measured = await page.locator(`${scope} .notice--warn`).evaluate(element => {
    const root = element as HTMLElement
    const text = root.querySelector('.notice__text')!.getBoundingClientRect()
    const actions = root.querySelector('.notice__actions')!.getBoundingClientRect()
    return { textWidth: text.width, textBottom: text.bottom, actionsTop: actions.top, actionsHeight: actions.height }
  })
  expect(measured.actionsTop, `${label} 按钮行在正文下方`).toBeGreaterThanOrEqual(measured.textBottom)
  console.log(`[量测] ${label}：正文列宽 ${Math.round(measured.textWidth)}px，按钮行上沿 ${Math.round(measured.actionsTop)}px（正文下沿 ${Math.round(measured.textBottom)}px，间隔 ${Math.round(measured.actionsTop - measured.textBottom)}px，按钮行高 ${Math.round(measured.actionsHeight)}px）`)
}

/** 按 WCAG 2.x 公式算两个元素的计算样式颜色对比度；前后景可以是同一个元素。 */
async function contrast(page: Page, foreground: string, background: string): Promise<number> {
  return page.evaluate(([fgSelector, bgSelector]) => {
    const channels = (css: string) => css.match(/[\d.]+/g)!.slice(0, 3).map(Number)
    const luminance = ([r, g, b]: number[]) => {
      const linear = (v: number) => {
        const s = v / 255
        return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
      }
      return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b)
    }
    const fg = channels(getComputedStyle(document.querySelector(fgSelector)!).color)
    const bg = channels(getComputedStyle(document.querySelector(bgSelector)!).backgroundColor)
    const a = luminance(fg)
    const b = luminance(bg)
    return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
  }, [foreground, background] as const)
}

/** 元素绘制出来的文字对底色对比度：在计算样式的颜色之上再乘它自己的 `filter: brightness(k)`——它同时压暗文字与底色，计算样式里的颜色不体现。 */
async function paintedContrast(page: Page, selector: string): Promise<number> {
  return page.locator(selector).first().evaluate(element => {
    const style = getComputedStyle(element)
    const channels = (css: string) => css.match(/[\d.]+/g)!.slice(0, 3).map(Number)
    const factor = Number(style.filter.match(/brightness\(([\d.]+)\)/)?.[1] ?? 1)
    const luminance = ([r, g, b]: number[]) => {
      const linear = (v: number) => {
        const s = v / 255
        return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
      }
      return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b)
    }
    const a = luminance(channels(style.color).map(value => value * factor))
    const b = luminance(channels(style.backgroundColor).map(value => value * factor))
    return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
  })
}

async function outline(page: Page, selector: string): Promise<[string, string, string]> {
  return page.locator(selector).first().evaluate(element => {
    const style = getComputedStyle(element)
    return [style.outlineStyle, style.outlineWidth, style.outlineColor]
  })
}

/** 焦点环颜色对元素自身底色的对比度（WCAG 2.x 公式），图形要求 ≥ 3:1。 */
async function outlineContrast(page: Page, selector: string): Promise<number> {
  return page.locator(selector).first().evaluate(element => {
    const style = getComputedStyle(element)
    const channels = (css: string) => css.match(/[\d.]+/g)!.slice(0, 3).map(Number)
    const luminance = ([r, g, b]: number[]) => {
      const linear = (v: number) => {
        const s = v / 255
        return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
      }
      return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b)
    }
    const a = luminance(channels(style.outlineColor))
    const b = luminance(channels(style.backgroundColor))
    return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
  })
}

/** 焦点环颜色对另一个元素底色的对比度：给自身背景透明、底色来自祖先的元素用（如表格行压在 .sheet 上）。 */
async function outlineContrastAgainst(page: Page, outlineSelector: string, backgroundSelector: string): Promise<number> {
  return page.evaluate(([fgSelector, bgSelector]) => {
    const channels = (css: string) => css.match(/[\d.]+/g)!.slice(0, 3).map(Number)
    const luminance = ([r, g, b]: number[]) => {
      const linear = (v: number) => {
        const s = v / 255
        return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
      }
      return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b)
    }
    const fg = channels(getComputedStyle(document.querySelector(fgSelector)!).outlineColor)
    const bg = channels(getComputedStyle(document.querySelector(bgSelector)!).backgroundColor)
    const a = luminance(fg)
    const b = luminance(bg)
    return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
  }, [outlineSelector, backgroundSelector] as const)
}

// 浅色与深色主题共用同一组配对：正文类要求 ≥ 4.5:1。
const CONTRAST_PAIRS: ReadonlyArray<[foreground: string, background: string]> = [
  ['tbody tr td.c-name', '.sheet'],
  ['tbody tr td.c-created', '.sheet'],
  ['.badge-ok', '.sheet'],
  ['.badge-muted', '.sheet'],
  ['.data th', '.data th'],
  ['.board__label', '.board'],
  ['.board__text', '.board'],
  ['.rail a[aria-current="page"]', '.rail'],
  ['.rail a.todo', '.rail'],
  ['.btn-primary', '.btn-primary'],
  ['.btn-secondary', '.btn-secondary'],
  ['.pages button[aria-current="page"]', '.pages button[aria-current="page"]'],
  ['.footnote', 'body'],
  ['.topbar .role', '.topbar'],
]

for (const [width, height] of [[1440, 900], [1024, 768], [390, 844]] as const) {
  test(`布局 ${width} 宽：无横向滚动、一页一个 h1、行高与触控尺寸`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await openList(page)
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)

    const rows = await heights(page, 'tbody tr')
    expect(rows).toHaveLength(20)
    if (width >= 720) {
      expect(rows).toEqual(rows.map(() => 48))
      expect(await heights(page, 'thead th')).toEqual([40, 40, 40, 40, 40])
    } else {
      for (const row of rows) expect(row).toBeGreaterThanOrEqual(48)
      await expect(page.locator('thead')).toBeHidden()
      // 表头只是视觉隐藏：读屏软件仍能按列名读值，按角色还能找到列标题。
      await expect(page.getByRole('columnheader', { name: '姓名' })).toHaveCount(1)
    }

    // 触控目标：按钮、输入框、下拉、分页按钮、导航项 44px；分段项 42px 加 1px 外框。
    for (const selector of ['.btn:not(.btn-quiet)', '.input', '.select', '.pages button', '#app-sidebar nav a']) {
      for (const value of await heights(page, selector)) expect(value, selector).toBeGreaterThanOrEqual(44)
    }
    for (const value of await heights(page, '.seg button')) expect(value).toBeGreaterThanOrEqual(42)
    expect((await heights(page, '.seg'))[0]).toBeGreaterThanOrEqual(44)

    // 侧栏：≥1024px 常驻且没有菜单按钮；更窄时收进抽屉（完全在视口外、不可聚焦），顶栏出现菜单按钮。
    if (width >= 1024) {
      await expect(page.locator('#menu-button')).toBeHidden()
      expect((await page.locator('#app-sidebar').boundingBox())!.x).toBe(0)
    } else {
      await expect(page.locator('#menu-button')).toBeVisible()
      expect((await heights(page, '#menu-button'))[0]).toBe(44)
      await expect(page.locator('#app-sidebar')).toBeHidden()
    }
    // 触屏宽度下不显示「回车」键帽。
    if (width < 768) await expect(page.locator('.search kbd')).toBeHidden()
    else await expect(page.locator('.search kbd')).toBeVisible()
  })
}

// 平板宽度（720～1023px）下记分牌折成两行网格：条纹跑道贯穿两行，成员格独占第一行，
// 「每页」与「筛选」并排在第二行；三格都落在第 2 列起，修复前「每页」曾被自动放置进
// 16px 的第 1 列逐字换行、整条被撑到 369px 高。格宽下限 320px 与高度上限 210px 的依据
// 是实测，三档宽度的数值相同：Windows 的 Edge 上两行合计 195px（第一行 103px、第二行
// 92px），深色主题多一圈 1px 边框是 197px，720 档第二行每格 336px；持续集成的 Linux
// Chromium 上行框略高，720 档两行合计 199px、深色主题 201px。上限给字体差异留出余量，
// 369px 的回归值仍会被拦下。
// 条纹占位必须与整条同高：网格没有显式的行模板时，`grid-row: 1 / -1` 的 `-1` 只到第
// 1 条行线，条纹会退成只盖第一行、第二行左侧露出底色，所以样式用 `1 / span 2` 并在这里核对。
test('布局 720～1023 宽：记分牌条两行排布，三格避开条纹列且高度紧凑', async ({ page }) => {
  const setTheme = (theme: 'light' | 'dark') => page.evaluate(value => {
    if (value === 'dark') document.documentElement.dataset.theme = 'dark'
    else delete document.documentElement.dataset.theme
  }, theme)
  for (const width of [720, 768, 1023] as const) {
    await page.setViewportSize({ width, height: 900 })
    await openList(page)
    const boardHeights: Record<'light' | 'dark', number> = { light: 0, dark: 0 }
    for (const theme of ['light', 'dark'] as const) {
      await setTheme(theme)
      const [scrollWidth, clientWidth] = await page.evaluate(() =>
        [document.documentElement.scrollWidth, document.documentElement.clientWidth])
      expect(scrollWidth, `${width} 宽${theme}`).toBe(clientWidth)

      const board = (await page.locator('.board').boundingBox())!
      boardHeights[theme] = board.height
      expect(board.height, `${width} 宽${theme} 记分牌高度`).toBeLessThanOrEqual(210)
      const stripeHeight = await page.locator('.board').evaluate(element =>
        parseFloat(getComputedStyle(element, '::before').height))
      expect(stripeHeight, `${width} 宽${theme} 条纹占位贯穿两行`).toBeGreaterThanOrEqual(board.height - 2)
      const cells = await page.locator('.board__cell').evaluateAll(elements =>
        elements.map(element => (element as HTMLElement).getBoundingClientRect()))
      expect(cells).toHaveLength(3)
      for (const cell of cells) {
        expect(cell.x, `${width} 宽${theme} 格左缘避开 16px 条纹列`).toBeGreaterThanOrEqual(board.x + 16)
        expect(cell.width, `${width} 宽${theme} 格宽`).toBeGreaterThanOrEqual(320)
      }
      // 「每页」格与成员格的内容行是单行量级（32px / 48px 字号的 1.5 倍行框上限），不再逐字换行。
      const pageRow = (await page.locator('.board__cell--page .board__row').boundingBox())!
      const membersRow = (await page.locator('.board__cell--members .board__row').boundingBox())!
      expect(pageRow.height, `${width} 宽${theme} 页码行`).toBeLessThanOrEqual(48)
      expect(membersRow.height, `${width} 宽${theme} 总数行`).toBeLessThanOrEqual(72)
    }
    // 深色只给记分牌多一圈 1px 边框（border-box），两主题的几何相同。
    expect(Math.abs(boardHeights.light - boardHeights.dark), `${width} 宽两主题高度差`).toBeLessThanOrEqual(2)
  }
})

// 两行结构下，加载与翻页的骨架态（标签行 + 16px 骨架条 + 内边距，两行合计 156px）比已加载矮，
// 样式在 ≤1023px 块里用 min-height: 192px（桌面单行 96px 的两倍）兜底，下方工具栏与表格在
// 请求期间不上下跳动。这里用门闩扣住列表接口的应答，在骨架态与数据到达后各量一次整条高度：
// 平板两档相差不超过 8px（实测约 1px）。390 档是单行 flex 布局，min-height 已被 ≤719px 的块
// 复位为 0，两态高度都不超过 72px 即未被撑高（骨架行与数字行固有相差几像素，不属本核对）。
test('记分牌条：加载期间整条高度稳定，平板档由最小高度兜底且手机档不受波及', async ({ page }) => {
  for (const width of [720, 1023, 390] as const) {
    await page.setViewportSize({ width, height: 900 })
    await signIn(page, RECEPTIONIST)
    let release!: () => void
    const gate = new Promise<void>(resolve => { release = resolve })
    await page.route(LIST_URL, async route => {
      await gate
      await route.fulfill({ json: PAGE })
    })
    await page.goto('/front/members')
    await expect(page.locator('.board .skeleton')).toHaveCount(2)
    const loadingHeight = (await page.locator('.board').boundingBox())!.height
    release()
    await expect(page.locator('.board .skeleton')).toHaveCount(0)
    await expect(page.locator('tbody tr')).toHaveCount(20)
    const loadedHeight = (await page.locator('.board').boundingBox())!.height
    if (width >= 720) {
      expect(Math.abs(loadedHeight - loadingHeight), `${width} 宽加载与已加载高度差`).toBeLessThanOrEqual(8)
    } else {
      expect(loadingHeight, `${width} 宽加载态高度`).toBeLessThanOrEqual(72)
      expect(loadedHeight, `${width} 宽已加载高度`).toBeLessThanOrEqual(72)
    }
  }
})

// 加载态的骨架条是空元素、内容宽度为 0，修复前在记分牌条里完全看不见；样式表给记分牌里的
// 骨架条补了宽度（桌面与平板格 160px，手机档定宽 96px）。实现时的实测（本机 Edge）：1440 /
// 1023 / 720 三档加载态骨架条 160×16，390 档 96×16、两条并排同一行，四档页面均无横向滚动。
// 宽度下限取实测最小值（96）的一半留足裕量，高度按样式表的 16px 允许 ±1 的渲染误差。
// 对齐分两档断言：桌面与平板两条骨架条分处上下两行，各自与所在格的标签左对齐；手机档两条
// 骨架条并排同一行，顶边 y 相同（窄屏「每页」格被竖线撑高，靠内容行垂直居中对齐）。
test('记分牌条：加载期间骨架条有稳定宽度且落在所在格内', async ({ page }) => {
  for (const width of [1440, 1023, 720, 390] as const) {
    await page.setViewportSize({ width, height: 900 })
    await signIn(page, RECEPTIONIST)
    let release!: () => void
    const gate = new Promise<void>(resolve => { release = resolve })
    await page.route(LIST_URL, async route => {
      await gate
      await route.fulfill({ json: PAGE })
    })
    await page.goto('/front/members')
    await expect(page.locator('.board .skeleton')).toHaveCount(2)
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽无横向滚动`).toBe(clientWidth)
    const bars = await page.locator('.board .skeleton').evaluateAll(elements =>
      elements.map(element => ({
        inner: element.querySelector('i')!.getBoundingClientRect(),
        cell: (element as HTMLElement).closest('.board__cell')!.getBoundingClientRect(),
        label: (element as HTMLElement).closest('.board__cell')!.querySelector('.board__label')!.getBoundingClientRect(),
      })))
    if (width > 719) {
      for (const { inner, label } of bars) {
        expect(Math.abs(inner.left - label.left), `${width} 宽骨架条与所在格标签左缘对齐`).toBeLessThanOrEqual(1)
      }
    } else {
      expect(Math.abs(bars[0].inner.y - bars[1].inner.y), `${width} 宽两条骨架条顶边对齐`).toBeLessThanOrEqual(1)
    }
    for (const { inner, cell } of bars) {
      expect(inner.width, `${width} 宽骨架条宽`).toBeGreaterThanOrEqual(48)
      expect(inner.height, `${width} 宽骨架条高`).toBeGreaterThanOrEqual(15)
      expect(inner.height, `${width} 宽骨架条高`).toBeLessThanOrEqual(17)
      expect(inner.left, `${width} 宽骨架条左缘不越出所在格`).toBeGreaterThanOrEqual(cell.left)
      expect(inner.right, `${width} 宽骨架条右缘不越出所在格`).toBeLessThanOrEqual(cell.right)
    }
    release()
    await expect(page.locator('.board .skeleton')).toHaveCount(0)
    await expect(page.locator('.board__big')).toHaveText('128')
  }
})

test('详情页布局 1440 / 390 宽：无横向滚动、一页一个 h1、按钮 ≥ 44px、会员卡与键值按断点排布', async ({ page }) => {
  await openDetail(page)
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.locator('.btn-primary')).toHaveCount(1)
    await expect(page.locator('dl.kv')).toBeVisible()
    await expect(page.locator('.member-card')).toBeVisible()
    await expect(page.locator('.related__row')).toHaveCount(8)
    for (const value of await heights(page, '.btn')) expect(value, '.btn').toBeGreaterThanOrEqual(44)

    const card = (await page.locator('.member-card').boundingBox())!
    const sheet = (await page.locator('.sheet.detail').boundingBox())!
    if (width >= 1024) {
      // 桌面：会员卡固定 320 × 200，键值面板在它右边并排；条码纹 80 × 20；节标题记号 32 × 16；关联业务两列按行流动，每行 ≥ 56px。
      expect(card.width).toBe(320)
      expect(card.height).toBeGreaterThanOrEqual(200)
      expect(sheet.x).toBeGreaterThan(card.x)
      expect(sheet.y).toBe(card.y)
      const barcode = (await page.locator('.member-card__barcode').boundingBox())!
      expect([barcode.width, barcode.height]).toEqual([80, 20])
      const mark = await page.locator('.section-title').evaluate(element => {
        const style = getComputedStyle(element, '::before')
        return [parseFloat(style.width), parseFloat(style.height)]
      })
      expect(mark).toEqual([32, 16])
      // 关联业务两列按行流动：第 1、2 项并排，第 3 项比第 1 项低至少一个行高（56px）。
      const rows = await edges(page, '.related__row', 'top')
      expect(rows[1]).toBe(rows[0])
      expect(rows[2]! - rows[0]!).toBeGreaterThanOrEqual(56)
      expect((await heights(page, '.related__row')).every(value => value >= 56)).toBe(true)
    } else {
      // 窄屏：会员卡通栏、键值面板在它下方、关联业务单列，返回链接补足到 44px。
      expect(card.width).toBe(sheet.width)
      expect(sheet.y).toBeGreaterThan(card.y)
      expect(new Set(await edges(page, '.related__row', 'left')).size).toBe(1)
      expect((await heights(page, '.back'))[0]).toBeGreaterThanOrEqual(44)
    }
  }
})

function errorPayload(message: string, action: string, errorType: string, fields?: string[]) {
  return { message, action, errorType, requestId: null, recordId: null, ...(fields ? { fields } : {}) }
}

// 管理员详情页的样例：有效与已归档两个状态（形状按合同 MemberView）。
const ADMIN_ACTOR = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const ARCHIVED_MEMBER = { ...DETAIL_MEMBER, status: 'archived', archivedAt: '2026-12-07T02:00:00Z' }
// 归档 / 恢复命令接口；DETAIL_URL 也能匹配它，所以本文件里命令拦截都在详情拦截之后注册（后注册的先匹配）。
const STATUS_URL = /\/api\/members\/\d+\/status$/

test('详情页管理员态 1440 / 1024 / 390 宽：无横向滚动、可见主按钮恰一个、归档与恢复按钮 ≥ 44px 互不重叠不出键值面板、对比度达标、reduced-motion 关闭过渡', async ({ page }) => {
  await signIn(page, ADMIN_ACTOR)
  // 详情接口单个拦截按调用序应答：第 1 次是初始加载（有效档案），之后整页重载再发的请求拿到已归档档案。
  let detailLoads = 0
  await page.route(DETAIL_URL, route => {
    detailLoads += 1
    return route.fulfill({ json: detailLoads === 1 ? DETAIL_MEMBER : ARCHIVED_MEMBER })
  })
  await page.goto('/front/members/1043')
  await expect(page.locator('dl.kv')).toBeVisible()

  /** 当前状态下的布局核对：三种宽度、可见主按钮计数、动作按钮尺寸与位置。 */
  const checkLayout = async () => {
    for (const width of [1440, 1024, 390]) {
      await page.setViewportSize({ width, height: 900 })
      const [scrollWidth, clientWidth] = await page.evaluate(() =>
        [document.documentElement.scrollWidth, document.documentElement.clientWidth])
      expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
      await expect(page.locator('h1')).toHaveCount(1)
      // 确认对话框常驻 DOM，未打开时取消按钮只是被浏览器默认样式隐藏：主按钮按可见数核对恰一个。
      await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
      for (const value of await heights(page, '.sheet.detail .btn')) expect(value, `${width} 宽`).toBeGreaterThanOrEqual(44)
      // 动作按钮互不重叠，且整个落在键值面板的框内。
      const sheet = (await page.locator('.sheet.detail').boundingBox())!
      const boxes = await page.locator('.sheet.detail .btn').evaluateAll(elements =>
        elements.map(element => (element as HTMLElement).getBoundingClientRect().toJSON()))
      expect(boxes.length).toBeGreaterThanOrEqual(2)
      for (let i = 0; i < boxes.length; i += 1) {
        for (let j = i + 1; j < boxes.length; j += 1) {
          const separate = boxes[i]!.bottom <= boxes[j]!.top || boxes[j]!.bottom <= boxes[i]!.top
            || boxes[i]!.right <= boxes[j]!.left || boxes[j]!.right <= boxes[i]!.left
          expect(separate, `${width} 宽：按钮 ${i} 与按钮 ${j} 重叠`).toBe(true)
        }
        expect(boxes[i]!.x, `${width} 宽`).toBeGreaterThanOrEqual(sheet.x)
        expect(boxes[i]!.y).toBeGreaterThanOrEqual(sheet.y)
        expect(boxes[i]!.x + boxes[i]!.width).toBeLessThanOrEqual(sheet.x + sheet.width)
        expect(boxes[i]!.y + boxes[i]!.height).toBeLessThanOrEqual(sheet.y + sheet.height)
      }
    }
  }

  /** 文字与其背景的对比度核对（沿用本文件顶部的 WCAG 公式 helper），浅色与深色各一遍。 */
  const checkContrast = async (pairs: ReadonlyArray<[foreground: string, background: string]>, theme: string) => {
    for (const [foreground, background] of pairs) {
      expect(await contrast(page, foreground, background), `${theme}：${foreground} 对 ${background}`).toBeGreaterThanOrEqual(4.5)
    }
  }
  const setTheme = (theme: 'light' | 'dark') => page.evaluate(value => {
    if (value === 'dark') document.documentElement.dataset.theme = 'dark'
    else delete document.documentElement.dataset.theme
  }, theme)

  // 有效会员：动作容器里「归档档案」是危险色按钮。
  await expect(page.locator('.member-detail-actions .btn-danger')).toHaveText('归档档案')
  await checkLayout()
  // test.use({ reducedMotion }) 在 Playwright 1.57 + Edge 通道下没有生效，改用 emulateMedia；
  // 对比度量测全程在减弱动效下进行：.btn 的颜色与描边有 .12s 过渡，切换主题后立刻量会量到
  // 过渡中途的色值，样式表在减弱动效下关闭全部过渡，量到的才是稳定值。
  await page.emulateMedia({ reducedMotion: 'reduce' })
  // 危险按钮的文字画在按钮自带的红底上（styles.css 的 .btn-danger 自带 background），前后景取按钮自身；
  // 没有自带底色的文字（徽标、说明文字）才对所在面板量。
  await checkContrast([['.member-detail-actions .btn-danger', '.member-detail-actions .btn-danger']], '浅色')
  await setTheme('dark')
  await checkContrast([['.member-detail-actions .btn-danger', '.member-detail-actions .btn-danger']], '深色')
  await setTheme('light')

  // 已归档会员：整页重载后详情请求才再发，这次拿到已归档档案；动作容器里「恢复档案」是次按钮，徽标是「已归档」，布局核对同样成立。
  await page.reload()
  await expect(page.locator('.member-detail-actions .btn-secondary')).toHaveText('恢复档案')
  await expect(page.locator('.member-card .badge')).toHaveText('已归档')
  await checkLayout()
  // 恢复按钮（次按钮）同样自带底色（styles.css 的 .btn-secondary），对按钮自身量；
  // 「已归档」徽标没有底色，文字直接画在键值面板上，对 .sheet.detail 量。页面上会员卡（黑底）与
  // 键值面板各有一枚徽标，裸 .badge-muted 会命中卡上那枚（深底上的浅色字，对面板背景对比无意义），
  // 所以前景限定到面板内。
  const archivedPairs: ReadonlyArray<[string, string]> = [
    ['.member-detail-actions .btn-secondary', '.member-detail-actions .btn-secondary'], ['.sheet.detail .badge-muted', '.sheet.detail'],
  ]
  await checkContrast(archivedPairs, '浅色')
  await setTheme('dark')
  await checkContrast(archivedPairs, '深色')
  await setTheme('light')
  // 减弱动效关闭过渡的检查放在全部对比度量测之后，避免中途把媒体设置切回 no-preference 让量测踩进过渡中途。
  expect(await page.locator('.member-detail-actions .btn').first().evaluate(element =>
    getComputedStyle(element).transitionDuration)).toBe('0s')
})

test('详情页待核实态 390 宽：提示条不竖排、标题至多两行、两个动作按钮可见且 ≥ 44px、无横向滚动', async ({ page }) => {
  await signIn(page, ADMIN_ACTOR)
  await page.setViewportSize({ width: 390, height: 844 })
  // 详情一直返回有效档案（自动核实查到的也是原状态），命令一直结果未知：页面停在待核实态。
  await page.route(DETAIL_URL, route => route.fulfill({ json: DETAIL_MEMBER }))
  await page.route(STATUS_URL, route =>
    route.fulfill({ status: 503, json: { message: '提交结果未知，请核实', action: 'verify', errorType: 'OutcomeUnknownError', requestId: null, recordId: '1043' } }))
  await page.goto('/front/members/1043')
  await expect(page.locator('dl.kv')).toBeVisible()
  await page.getByRole('button', { name: '归档档案', exact: true }).click()
  await page.locator('dialog').getByRole('button', { name: '归档档案', exact: true }).click()
  const warn = page.locator('.notice--warn')
  await expect(warn).toContainText('暂时无法确认这次归档是否成功')
  // 文字列保底 18em 后按钮组折到第二行：提示条仍是紧凑的一块，不占满首屏。
  expect((await warn.boundingBox())!.height).toBeLessThanOrEqual(200)
  // 标题一行 21px，两行以内说明没有折成竖排。
  expect((await warn.locator('.notice__title').boundingBox())!.height).toBeLessThanOrEqual(48)
  const [scrollWidth, clientWidth] = await page.evaluate(() =>
    [document.documentElement.scrollWidth, document.documentElement.clientWidth])
  expect(scrollWidth).toBe(clientWidth)
  for (const name of ['刷新核对', '重新归档']) {
    const button = warn.getByRole('button', { name, exact: true })
    await expect(button).toBeVisible()
    expect((await button.boundingBox())!.height).toBeGreaterThanOrEqual(44)
  }
})

test('建档页布局 1440 / 390 宽：无横向滚动、一页一个 h1 与主按钮、控件 ≥ 44px、字段按「标签 → 帮助 → 输入」上下排布；错误行与提示条对比度达标', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  // 第一次提交被 422 拒绝（姓名字段错误），之后的提交结果未知且核实 404（待核实面板）。
  let reject = true
  await page.route(LIST_URL, route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: PAGE })
    return reject
      ? route.fulfill({ status: 422, json: errorPayload('请求字段格式不正确', 'continue', 'ValidationError', ['name']) })
      : route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
  })
  await page.route(BY_REQUEST_URL, route => route.fulfill({ status: 404, json: errorPayload('没有找到这次提交的结果', 'continue', 'NotFoundError') }))
  await page.goto('/front/members/new')
  await expect(page.locator('#member-name')).toBeVisible()

  const checkLayout = async (width: number) => {
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.locator('.btn-primary')).toHaveCount(1)
    for (const value of await heights(page, '.form .btn')) expect(value, '.form .btn').toBeGreaterThanOrEqual(44)
    expect(await heights(page, '.form .input')).toEqual([44, 44])
    // 两个上下排布的字段：姓名在联系方式上方；字段内按「标签 → 帮助 → 输入」，左缘对齐。
    const fields = page.locator('.field')
    await expect(fields).toHaveCount(2)
    const boxes = await fields.evaluateAll(elements => elements.map(element => (element as HTMLElement).getBoundingClientRect().toJSON()))
    expect(boxes[0]!.bottom).toBeLessThanOrEqual(boxes[1]!.top)
    for (const field of [fields.nth(0), fields.nth(1)]) {
      const label = (await field.locator('.field__label').boundingBox())!
      const input = (await field.locator('.input').boundingBox())!
      // 有错误说明的字段不显示帮助文字。
      const hint = await field.locator('.field__hint').count() ? await field.locator('.field__hint').boundingBox() : null
      // Playwright 的 boundingBox 只有 x / y / width / height，下边缘用 y + height。
      expect(label.y + label.height).toBeLessThanOrEqual(hint ? hint.y : input.y)
      if (hint) expect(hint.y + hint.height).toBeLessThanOrEqual(input.y)
      expect(label.x).toBe(input.x)
    }
    // 必填说明在第一个字段上方，按钮区在最后一个字段下方。
    const legend = (await page.locator('.form__legend').boundingBox())!
    expect(legend.y + legend.height).toBeLessThanOrEqual(boxes[0]!.top)
    const actions = (await page.locator('.form__actions').boundingBox())!
    expect(actions.y).toBeGreaterThanOrEqual(boxes[1]!.bottom)
    if (width < 720) expect((await heights(page, '.back'))[0]).toBeGreaterThanOrEqual(44)
  }

  const checkContrast = async (pairs: ReadonlyArray<[foreground: string, background: string]>, theme: string) => {
    for (const [foreground, background] of pairs) {
      expect(await contrast(page, foreground, background), `${theme}：${foreground} 对 ${background}`).toBeGreaterThanOrEqual(4.5)
    }
  }
  const basePairs: ReadonlyArray<[string, string]> = [
    ['.field__label', '.sheet.form'], ['.form__legend', '.sheet.form'], ['.footnote', '.sheet.form'], ['.back', 'body'],
  ]
  const setTheme = (theme: 'light' | 'dark') => page.evaluate(value => {
    if (value === 'dark') document.documentElement.dataset.theme = 'dark'
    else delete document.documentElement.dataset.theme
  }, theme)

  await page.locator('#member-name').fill('林晓棠')
  await page.getByRole('button', { name: '建档', exact: true }).click()
  await expect(page.locator('#member-name-error')).toBeVisible()
  // 字段错误：输入框描边加粗为 2px 错误色，帮助让位给错误说明。
  await expect(page.locator('#member-name')).toHaveCSS('border-top-width', '2px')
  await expect(page.locator('#member-name-error')).toHaveAttribute('role', 'alert')
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await checkLayout(width)
  }
  // test.use({ reducedMotion }) 在 Playwright 1.57 + Edge 通道下没有生效，改用 emulateMedia；
  // 与详情页管理员态同一做法：减弱动效下样式表关闭全部过渡，本用例后面两组对比度量测（错误行与
  // 待核实提示条）都在稳定色值下进行。
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const errorPairs: ReadonlyArray<[string, string]> = [...basePairs, ['.field__hint', '.sheet.form'], ['.field__error', '.sheet.form']]
  await checkContrast(errorPairs, '浅色')
  await setTheme('dark')
  await checkContrast(errorPairs, '深色')
  await setTheme('light')

  // 待核实面板：顶部提示条、输入只读；提示条文字在浅色与深色下都达标。
  reject = false
  await page.getByRole('button', { name: '建档', exact: true }).click()
  await expect(page.locator('.notice--warn')).toBeVisible()
  await expect(page.locator('.notice--err')).toHaveCount(0)
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await checkLayout(width)
    // 提示条与输入框同宽（都在卡片的内边距里），不会被动作按钮挤窄。
    const notice = (await page.locator('.sheet.form .notice').boundingBox())!
    const input = (await page.locator('#member-name').boundingBox())!
    expect(Math.abs(notice.width - input.width)).toBeLessThan(1)
    expect(notice.y + notice.height).toBeLessThanOrEqual(input.y)
  }
  // 待核实提示条有自己的背景（--warn-bg），对比度要对它自己量，不是对表单卡片的底色。
  const pendingPairs: ReadonlyArray<[string, string]> = [...basePairs, ['.field__hint', '.sheet.form'], ['.notice--warn', '.notice--warn']]
  await checkContrast(pendingPairs, '浅色')
  await setTheme('dark')
  await checkContrast(pendingPairs, '深色')
  // 只读输入框在深色下仍能看清文字。
  await expect(page.locator('#member-name')).toHaveCSS('color', 'rgb(243, 242, 238)')
  await setTheme('light')
})

test('修改页布局 1440 / 390 宽：无横向滚动、一页一个 h1 与主按钮、控件 ≥ 44px、上下文行在字段上方、字段按「标签 → 帮助 → 输入」上下排布；错误行、err / warn 提示条与号牌对比度达标', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  // 第一次提交被 422 拒绝（姓名字段错误）；之后结果未知，核实第一次取回原值（保存没有成功），第二次取回第三方值（冲突提示）。
  let puts = 0
  let gets = 0
  await page.route(DETAIL_URL, route => {
    if (route.request().method() === 'PUT') {
      puts += 1
      return puts === 1
        ? route.fulfill({ status: 422, json: errorPayload('请求字段格式不正确', 'continue', 'ValidationError', ['name']) })
        : route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
    }
    gets += 1
    return route.fulfill({ json: gets === 3 ? { ...DETAIL_MEMBER, name: '顾清清', phone: '13900001111' } : DETAIL_MEMBER })
  })
  await page.goto('/front/members/1043/edit')
  await expect(page.locator('#member-name')).toBeVisible()

  const checkLayout = async (width: number) => {
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.locator('.btn-primary')).toHaveCount(1)
    for (const value of await heights(page, '.form .btn')) expect(value, '.form .btn').toBeGreaterThanOrEqual(44)
    expect(await heights(page, '.form .input')).toEqual([44, 44])
    // 上下文行（号牌 + 姓名）在必填说明上方，必填说明在第一个字段上方，按钮区在最后一个字段下方。
    const context = (await page.locator('.form__context').boundingBox())!
    const legend = (await page.locator('.form__legend').boundingBox())!
    const fields = page.locator('.field')
    await expect(fields).toHaveCount(2)
    const boxes = await fields.evaluateAll(elements => elements.map(element => (element as HTMLElement).getBoundingClientRect().toJSON()))
    expect(context.y + context.height).toBeLessThanOrEqual(legend.y)
    expect(legend.y + legend.height).toBeLessThanOrEqual(boxes[0]!.top)
    const actions = (await page.locator('.form__actions').boundingBox())!
    expect(actions.y).toBeGreaterThanOrEqual(boxes[1]!.bottom)
    // 两个上下排布的字段：姓名在联系方式上方；字段内按「标签 → 帮助 → 输入」，左缘对齐。
    expect(boxes[0]!.bottom).toBeLessThanOrEqual(boxes[1]!.top)
    for (const field of [fields.nth(0), fields.nth(1)]) {
      const label = (await field.locator('.field__label').boundingBox())!
      const input = (await field.locator('.input').boundingBox())!
      // 有错误说明的字段不显示帮助文字。
      const hint = await field.locator('.field__hint').count() ? await field.locator('.field__hint').boundingBox() : null
      expect(label.y + label.height).toBeLessThanOrEqual(hint ? hint.y : input.y)
      if (hint) expect(hint.y + hint.height).toBeLessThanOrEqual(input.y)
      expect(label.x).toBe(input.x)
    }
    // 号牌是标识不是控件：24px 高，从上下文行左缘开始。
    const plate = (await page.locator('.form__context .plate').boundingBox())!
    expect(plate.height).toBe(24)
    expect(plate.x).toBe(context.x)
    expect(context.x).toBe(boxes[0]!.x)
    if (width >= 720) {
      // 表单纸最宽 640，不随视口拉宽。
      expect((await page.locator('.sheet.form').boundingBox())!.width).toBeLessThanOrEqual(640)
    } else {
      expect((await heights(page, '.back'))[0]).toBeGreaterThanOrEqual(44)
    }
    // 提示条在表单最上方、上下文行之上，与输入框同宽（都在卡片的内边距里）。
    if (await page.locator('.sheet.form .notice').count()) {
      const notice = (await page.locator('.sheet.form .notice').boundingBox())!
      const input = (await page.locator('#member-name').boundingBox())!
      expect(notice.y + notice.height).toBeLessThanOrEqual(context.y)
      expect(Math.abs(notice.width - input.width)).toBeLessThan(1)
    }
  }

  const checkContrast = async (pairs: ReadonlyArray<[foreground: string, background: string]>, theme: string) => {
    for (const [foreground, background] of pairs) {
      expect(await contrast(page, foreground, background), `${theme}：${foreground} 对 ${background}`).toBeGreaterThanOrEqual(4.5)
    }
  }
  const basePairs: ReadonlyArray<[string, string]> = [
    ['.field__label', '.sheet.form'], ['.form__legend', '.sheet.form'], ['.form__context', '.sheet.form'],
    ['.form__context .plate', '.form__context .plate'], ['.back', 'body'],
  ]
  const setTheme = (theme: 'light' | 'dark') => page.evaluate(value => {
    if (value === 'dark') document.documentElement.dataset.theme = 'dark'
    else delete document.documentElement.dataset.theme
  }, theme)

  await page.locator('#member-name').fill('林晓棠（已更新）')
  await page.getByRole('button', { name: '保存修改', exact: true }).click()
  await expect(page.locator('#member-name-error')).toBeVisible()
  // 字段错误：输入框描边加粗为 2px 错误色，帮助让位给错误说明。
  await expect(page.locator('#member-name')).toHaveCSS('border-top-width', '2px')
  await expect(page.locator('#member-name-error')).toHaveAttribute('role', 'alert')
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await checkLayout(width)
  }
  const errorPairs: ReadonlyArray<[string, string]> = [...basePairs, ['.field__hint', '.sheet.form'], ['.field__error', '.sheet.form']]
  await checkContrast(errorPairs, '浅色')
  await setTheme('dark')
  await checkContrast(errorPairs, '深色')
  await setTheme('light')

  // 结果未知、核实取回原值：err 提示条（没有动作按钮），输入保留且仍可编辑。
  await page.getByRole('button', { name: '保存修改', exact: true }).click()
  await expect(page.locator('.notice--err')).toBeVisible()
  await expect(page.locator('.notice--err')).toHaveAttribute('role', 'alert')
  await expect(page.locator('#member-name-error')).toHaveCount(0)
  await expect(page.locator('#member-phone-hint')).toBeVisible()
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await checkLayout(width)
  }
  const errPairs: ReadonlyArray<[string, string]> = [...basePairs, ['.field__hint', '.sheet.form'], ['.notice--err', '.notice--err']]
  await checkContrast(errPairs, '浅色')
  await setTheme('dark')
  await checkContrast(errPairs, '深色')
  await setTheme('light')

  // 再次保存、核实取回第三方值：warn 提示条带「载入最新值」次按钮，同样不挤窄。
  await page.getByRole('button', { name: '保存修改', exact: true }).click()
  await expect(page.locator('.notice--warn')).toBeVisible()
  await expect(page.locator('.notice--err')).toHaveCount(0)
  await expect(page.getByRole('button', { name: '载入最新值' })).toBeVisible()
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await checkLayout(width)
  }
  const warnPairs: ReadonlyArray<[string, string]> = [...basePairs, ['.field__hint', '.sheet.form'], ['.notice--warn', '.notice--warn']]
  await checkContrast(warnPairs, '浅色')
  await setTheme('dark')
  await checkContrast(warnPairs, '深色')
  await setTheme('light')
  expect(puts).toBe(3)
  expect(gets).toBe(3)
})

test('账号管理页 1440 / 1024 / 390 宽：无横向滚动、一页一个 h1 与主按钮、控件 ≥ 44px、390 下列标题可访问；对比度与减少动效达标', async ({ page }) => {
  await openAccounts(page)
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    // 主按钮按可见布局核对：停用确认框（ConfirmDialog）的取消按钮也是 .btn-primary，对话框未打开时
    // 被 UA 样式隐藏但仍在 DOM，按类数会多数一个；初始列表态可见的主按钮只有筛选条上的「新建账号」。
    await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
    await expect(page.locator('.filters .btn-primary:visible')).toHaveText('新建账号')
    // 隐藏对话框里的按钮高为 0，尺寸核对只看可见控件。
    for (const selector of ['.btn:not(.btn-quiet):visible', '.input:visible', '.pages button:visible']) {
      for (const value of await heights(page, selector)) expect(value, selector).toBeGreaterThanOrEqual(44)
    }
    for (const value of await heights(page, '.seg button:visible')) expect(value).toBeGreaterThanOrEqual(42)
    if (width < 720) {
      // 表头只是视觉隐藏：读屏软件仍能按列名读值。
      await expect(page.locator('thead')).toBeHidden()
      await expect(page.getByRole('columnheader', { name: '用户名' })).toHaveCount(1)
    }
  }

  // 对比度：账号页的正文、徽章、记分牌与侧栏配对，浅色与深色都 ≥ 4.5:1。
  const setTheme = (theme: 'light' | 'dark') => page.evaluate(value => {
    if (value === 'dark') document.documentElement.dataset.theme = 'dark'
    else delete document.documentElement.dataset.theme
  }, theme)
  const pairs: ReadonlyArray<[string, string]> = [
    ['tbody tr td.c-name', '.sheet'],
    ['.badge-ok', '.sheet'],
    ['.badge-muted', '.sheet'],
    ['.data th', '.data th'],
    ['.board__label', '.board'],
    ['.board__text', '.board'],
    ['.rail a[aria-current="page"]', '.rail'],
    ['.rail a.todo', '.rail'],
  ]
  const checkContrast = async (theme: string) => {
    for (const [foreground, background] of pairs) {
      expect(await contrast(page, foreground, background), `${theme}：${foreground} 对 ${background}`).toBeGreaterThanOrEqual(4.5)
    }
  }
  await checkContrast('浅色')
  await setTheme('dark')
  await checkContrast('深色')
  await setTheme('light')

  // 减少动效：过渡为 0s。
  await page.emulateMedia({ reducedMotion: 'reduce' })
  for (const selector of ['.btn-primary:visible', '.seg button', 'tbody tr']) {
    expect(await page.locator(selector).first().evaluate(element => getComputedStyle(element).transitionDuration), selector).toBe('0s')
  }
})

test('记分牌条：数字来自列表接口，筛选摘要复述地址栏条件，窄屏折成一行', async ({ page }) => {
  await openList(page)
  const board = page.locator('.board')
  await expect(board).toHaveAttribute('aria-label', '列表概览')
  await expect(board.locator('.board__big')).toHaveText('128')
  await expect(board.locator('.board__big')).toHaveCSS('color', LIME)
  await expect(board.locator('.board__unit')).toHaveText('位', { useInnerText: true })
  await expect(board).toContainText('每页 20 条')
  await expect(board.locator('.board__mid')).toHaveText('1 / 7')
  await expect(board.locator('.board__cell--filter .board__text')).toHaveText(['未筛选'])

  await page.goto('/front/members?keyword=%E4%BC%9A%E5%91%981&status=archived')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await expect(board.locator('.board__cell--filter .board__text')).toHaveText(['关键词「会员1」', '状态 已归档'])
  await expect(board.locator('.board__mid')).toHaveText('1 / 7')

  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/front/members')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await expect(board.locator('.board__unit')).toHaveText('位会员', { useInnerText: true })
  // 未筛选时摘要格不占行，整条记分牌不超过 72px。
  await expect(board.locator('.board__cell--filter')).toBeHidden()
  expect((await board.boundingBox())!.height).toBeLessThanOrEqual(72)
})

test('记分牌条：加载期间显示骨架条，拿到数据后替换为数字', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  let release!: () => void
  const gate = new Promise<void>(resolve => { release = resolve })
  await page.route(LIST_URL, async route => {
    await gate
    await route.fulfill({ json: PAGE })
  })
  await page.goto('/front/members')
  await expect(page.locator('.board .skeleton')).toHaveCount(2)
  await expect(page.getByText('正在加载会员列表…')).toBeVisible()
  release()
  await expect(page.locator('.board .skeleton')).toHaveCount(0)
  await expect(page.locator('.board__big')).toHaveText('128')
})

test('一页只有一个主按钮：有数据或筛选无结果时在筛选条，空库时在空状态卡里', async ({ page }) => {
  await openList(page)
  await expect(page.locator('.btn-primary')).toHaveCount(1)
  await expect(page.locator('.filters .btn-primary')).toHaveText('建档')

  await page.route(LIST_URL, route => route.fulfill({ json: EMPTY_PAGE }))
  await page.goto('/front/members')
  await expect(page.getByText('还没有会员档案')).toBeVisible()
  await expect(page.locator('.btn-primary')).toHaveCount(1)
  await expect(page.locator('.state--empty .btn-primary')).toHaveText('建档')
  await expect(page.locator('.state--empty')).toHaveAttribute('role', 'status')
  await expect(page.locator('.filters a.btn')).toHaveClass(/btn-secondary/)
  await expect(page.locator('.board__big')).toHaveText('0')

  await page.goto('/front/members?keyword=none')
  await expect(page.getByText('没有找到匹配的会员')).toBeVisible()
  await expect(page.locator('.btn-primary')).toHaveCount(1)
  await expect(page.locator('.filters .btn-primary')).toHaveText('建档')
  await expect(page.locator('.state--empty .btn')).toHaveClass(/btn-secondary/)
})

test('焦点环：跳到内容链接与表格行画墨黑 2px 实线，炭黑侧栏用青柠', async ({ page }) => {
  await openList(page)
  await page.keyboard.press('Tab')
  await expect(page.locator('.skip')).toBeFocused()
  expect(await outline(page, '.skip')).toEqual(['solid', '2px', 'rgb(0, 0, 0)'])
  // 回车后焦点落到内容区的落点，它同样有 2px 环（画在内侧，贴着视口边缘不被裁掉）。
  await page.keyboard.press('Enter')
  await expect(page.locator('#main-content')).toBeFocused()
  expect(await outline(page, '#main-content')).toEqual(['solid', '2px', 'rgb(0, 0, 0)'])

  await page.locator('#app-sidebar nav a[aria-current="page"]').focus()
  expect(await outline(page, '#app-sidebar nav a[aria-current="page"]')).toEqual(['solid', '2px', LIME])

  const firstRow = page.locator('tbody tr').first()
  await firstRow.locator('a.name').focus()
  await expect(firstRow.locator('a.name')).toBeFocused()
  expect(await outline(page, 'tbody tr')).toEqual(['solid', '2px', 'rgb(0, 0, 0)'])

  // 炭黑底上的焦点环不能再用墨黑：分段选中项取当前文字色，登录页左栏的品牌链接取青柠。
  await page.locator('.seg button[aria-pressed="true"]').focus()
  expect((await outline(page, '.seg button[aria-pressed="true"]'))[0]).toBe('solid')
  expect(await outlineContrast(page, '.seg button[aria-pressed="true"]')).toBeGreaterThanOrEqual(3)
})

test('登录页：左栏炭黑底上的品牌链接焦点环用青柠，「跳转到内容」有落点', async ({ page }) => {
  // 不写登录态：已登录时守卫会把 /login 送回角色首页。
  await page.goto('/login')
  await page.locator('.login-brand').focus()
  expect(await outline(page, '.login-brand')).toEqual(['solid', '2px', LIME])
  expect(await outlineContrast(page, '.login-brand')).toBeGreaterThanOrEqual(3)
  expect(await page.locator('#main-content').count()).toBe(1)
})

/** 登录页元素的外框位置与尺寸（CSS 像素），用来核对分栏宽度与上下顺序。 */
async function loginBox(page: Page, selector: string): Promise<{ left: number; top: number; bottom: number; width: number; height: number }> {
  return page.locator(selector).evaluate(element => {
    const rect = element.getBoundingClientRect()
    return { left: rect.left, top: rect.top, bottom: rect.bottom, width: rect.width, height: rect.height }
  })
}

/** 元素高度与计算行高（CSS 像素），用来核对一段文字是否不超过给定行数。 */
async function boxWithLineHeight(page: Page, selector: string): Promise<{ height: number; lineHeight: number }> {
  return page.locator(selector).evaluate(element => ({
    height: element.getBoundingClientRect().height,
    lineHeight: parseFloat(getComputedStyle(element).lineHeight),
  }))
}

/** 说明段每一行的宽度（CSS 像素）：用 Range 逐字取矩形，按行顶坐标聚成行，用来核对均衡断行。 */
async function introLineWidths(page: Page): Promise<number[]> {
  return page.locator('.login-intro p').evaluate(element => {
    const chars: { top: number; left: number; right: number }[] = []
    const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT)
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const text = node.textContent ?? ''
      for (let index = 0; index < text.length; index += 1) {
        const range = document.createRange()
        range.setStart(node, index)
        range.setEnd(node, index + 1)
        const rect = range.getBoundingClientRect()
        chars.push({ top: rect.top, left: rect.left, right: rect.right })
      }
    }
    chars.sort((a, b) => a.top - b.top || a.left - b.left)
    const rows: { top: number; left: number; right: number }[] = []
    for (const char of chars) {
      const current = rows[rows.length - 1]
      if (current && Math.abs(current.top - char.top) < 2) {
        current.left = Math.min(current.left, char.left)
        current.right = Math.max(current.right, char.right)
      } else {
        rows.push({ ...char })
      }
    }
    return rows.map(row => row.right - row.left)
  })
}

// 登录页说明栏与表单栏按 0.618 : 1 分栏，说明是一到两句平实介绍；标题一行放下。
test('登录页布局 1440 / 1024 宽：说明栏与表单栏 0.618 : 1，一个 h1 且一行放下，无横向滚动', async ({ page }) => {
  for (const width of [1440, 1024] as const) {
    await page.setViewportSize({ width, height: 900 })
    await page.goto('/login')
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽无横向滚动`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)

    const intro = await loginBox(page, '.login-intro')
    // 0.618fr : 1fr 的两列在渲染后仍按 0.618 : 1 分配视口，允许 1% 的舍入偏差。
    expect(Math.abs(intro.width / (clientWidth - intro.width) - 0.618), `${width} 宽分栏比例`).toBeLessThan(0.00618)
    // 浅色下说明栏靠明度差与工作区分开，不加边框。
    expect(await page.locator('.login-intro').evaluate(element => getComputedStyle(element).borderRightWidth), `${width} 宽浅色说明栏无右边框`).toBe('0px')

    const heading = await boxWithLineHeight(page, '.login-intro h1')
    expect(heading.height, `${width} 宽标题高度不超过一行行高`).toBeLessThanOrEqual(heading.lineHeight + 1)

    // 均衡断行：末行宽度不小于最宽一行的 60%，不留只着一两个字的孤字行。
    if (width === 1440) {
      const lineWidths = await introLineWidths(page)
      expect(lineWidths.length, '1440 宽说明段行数').toBeGreaterThanOrEqual(2)
      const last = lineWidths[lineWidths.length - 1]
      const widest = Math.max(...lineWidths)
      expect(last / widest, '1440 宽说明段末行宽度占比').toBeGreaterThanOrEqual(0.6)
    }
  }

  // 深色主题只换令牌与分隔线，分栏与标题行为不随主题变化：1024 档再核对一遍。
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  const [scrollWidth, clientWidth] = await page.evaluate(() =>
    [document.documentElement.scrollWidth, document.documentElement.clientWidth])
  expect(scrollWidth).toBe(clientWidth)
  const intro = await loginBox(page, '.login-intro')
  expect(Math.abs(intro.width / (clientWidth - intro.width) - 0.618)).toBeLessThan(0.00618)
  // 深色下炭黑说明栏对深色画布明度接近，与外壳侧栏同法补 1px 分隔线。
  expect(await page.locator('.login-intro').evaluate(element => getComputedStyle(element).borderRightWidth)).toBe('1px')
  const heading = await boxWithLineHeight(page, '.login-intro h1')
  expect(heading.height).toBeLessThanOrEqual(heading.lineHeight + 1)
})

test('登录页 768 宽：折成单列且标题一行，表单面板限宽居中不贴视口边', async ({ page }) => {
  await page.setViewportSize({ width: 768, height: 900 })
  await page.goto('/login')
  const [scrollWidth, clientWidth] = await page.evaluate(() =>
    [document.documentElement.scrollWidth, document.documentElement.clientWidth])
  expect(scrollWidth, '768 宽无横向滚动').toBe(clientWidth)

  // 1023 及以下与外壳窄屏同断点：说明栏占满单列，表单面板限宽居中、左右留白各 ≥ 24px。
  const intro = await loginBox(page, '.login-intro')
  expect(Math.abs(intro.width - clientWidth), '768 宽说明栏占满单列').toBeLessThanOrEqual(1)
  const panel = await loginBox(page, '.login-form-panel')
  expect(panel.left, '768 宽表单面板左留白').toBeGreaterThanOrEqual(24)
  expect(clientWidth - (panel.left + panel.width), '768 宽表单面板右留白').toBeGreaterThanOrEqual(24)

  const heading = await boxWithLineHeight(page, '.login-intro h1')
  expect(heading.height, '768 宽标题高度不超过一行行高').toBeLessThanOrEqual(heading.lineHeight + 1)
})

test('登录页 390 宽：单列说明在表单上方且不超过两行，标题一行；深色主题同样无横向滚动', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/login')
  for (const theme of ['light', 'dark'] as const) {
    if (theme === 'dark') await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${theme} 主题无横向滚动`).toBe(clientWidth)

    const intro = await loginBox(page, '.login-intro')
    const panel = await loginBox(page, '.login-form-panel')
    // 单列：说明栏与表单面板都占满视口内容宽，说明栏的下沿不高于表单面板的上沿。
    expect(Math.abs(intro.width - clientWidth), `${theme} 主题说明栏占满单列`).toBeLessThanOrEqual(1)
    expect(Math.abs(panel.width - clientWidth), `${theme} 主题表单面板占满单列`).toBeLessThanOrEqual(1)
    expect(intro.bottom, `${theme} 主题说明栏在表单面板上方`).toBeLessThanOrEqual(panel.top + 1)

    const paragraph = await boxWithLineHeight(page, '.login-intro p')
    expect(paragraph.height, `${theme} 主题说明不超过两行`).toBeLessThanOrEqual(paragraph.lineHeight * 2 + 1)
    const heading = await boxWithLineHeight(page, '.login-intro h1')
    expect(heading.height, `${theme} 主题标题一行放下`).toBeLessThanOrEqual(heading.lineHeight + 1)
    // 单列时深色分隔线从说明栏右缘移到下沿。
    const borderSide = await page.locator('.login-intro').evaluate(element =>
      [getComputedStyle(element).borderRightWidth, getComputedStyle(element).borderBottomWidth])
    expect(borderSide, `${theme} 主题单列分隔线`).toEqual(theme === 'dark' ? ['0px', '1px'] : ['0px', '0px'])
  }
})

test('对比度：浅色主题的正文与徽章配对都达到 4.5:1', async ({ page }) => {
  await openList(page)
  await expect(page.locator('body')).toHaveCSS('background-color', BONE)
  for (const [foreground, background] of CONTRAST_PAIRS) {
    expect(await contrast(page, foreground, background), `${foreground} 对 ${background}`).toBeGreaterThanOrEqual(4.5)
  }
})

test('深色主题：data-theme="dark" 切换令牌，号牌 / 分段选中项 / 当前页码反转为浅底深字，对比度达标', async ({ page }) => {
  await openList(page)
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  await expect(page.locator('html')).toHaveCSS('color-scheme', 'dark')
  await expect(page.locator('body')).toHaveCSS('background-color', 'rgb(18, 19, 21)')
  await expect(page.locator('.sheet')).toHaveCSS('background-color', 'rgb(28, 29, 33)')
  await expect(page.locator('.plate').first()).toHaveCSS('background-color', BONE)
  await expect(page.locator('.plate').first()).toHaveCSS('color', 'rgb(18, 19, 21)')
  await expect(page.locator('.seg button[aria-pressed="true"]')).toHaveCSS('background-color', BONE)
  await expect(page.locator('.pages button[aria-current="page"]')).toHaveCSS('background-color', BONE)
  for (const [foreground, background] of CONTRAST_PAIRS) {
    expect(await contrast(page, foreground, background), `${foreground} 对 ${background}`).toBeGreaterThanOrEqual(4.5)
  }
})

test('重新请求期间表格右上方显示「正在更新」，旋转圈有动画', async ({ page }) => {
  await openList(page)
  // 后注册的拦截先匹配：只扣住点了「有效」之后那次带 status 的请求，初始列表仍由 openList 的拦截直接返回。
  let release!: () => void
  const gate = new Promise<void>(resolve => { release = resolve })
  await page.route(LIST_URL, async route => {
    if (new URL(route.request().url()).searchParams.has('status')) await gate
    await route.fulfill({ json: PAGE })
  })
  await page.getByRole('button', { name: '有效', exact: true }).click()
  await expect(page.locator('.updating')).toBeVisible()
  expect(await page.locator('.updating').evaluate(element => getComputedStyle(element, '::before').animationName)).toBe('spin')
  // 重新请求期间保留上一页数据，表格不闪成加载态。
  await expect(page.locator('tbody tr')).toHaveCount(20)
  release()
  await expect(page.locator('.updating')).toHaveCount(0)
})

test('prefers-reduced-motion: reduce 时关闭全部过渡与动画', async ({ page }) => {
    // test.use({ reducedMotion }) 在 Playwright 1.57 + Edge 通道下没有生效，改用 emulateMedia。
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await openList(page)
    expect(await page.evaluate(() => matchMedia('(prefers-reduced-motion: reduce)').matches)).toBe(true)
    for (const selector of ['.rail a', '.btn-primary', '.data tbody tr']) {
      expect(await page.locator(selector).first().evaluate(element => getComputedStyle(element).transitionDuration), selector).toBe('0s')
    }
    let release!: () => void
    const gate = new Promise<void>(resolve => { release = resolve })
    await page.route(LIST_URL, async route => {
      if (new URL(route.request().url()).searchParams.has('status')) await gate
      await route.fulfill({ json: PAGE })
    })
    await page.getByRole('button', { name: '有效', exact: true }).click()
    await expect(page.locator('.updating')).toBeVisible()
    expect(await page.locator('.updating').evaluate(element => getComputedStyle(element, '::before').animationName)).toBe('none')
    release()
})

test('窄屏抽屉：菜单按钮打开侧栏并把焦点移进去，Esc 关闭并把焦点还给按钮，路由变化时自动关闭', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await openList(page)
  const menu = page.locator('#menu-button')
  const sidebar = page.locator('#app-sidebar')
  await expect(menu).toHaveAttribute('aria-expanded', 'false')
  await expect(menu).toHaveAttribute('aria-controls', 'app-sidebar')
  await expect(sidebar).toBeHidden()

  await menu.click()
  await expect(menu).toHaveAttribute('aria-expanded', 'true')
  await expect(sidebar).toBeVisible()
  await expect(page.locator('.scrim')).toBeVisible()
  await expect(sidebar.locator('nav a').first()).toBeFocused()
  await expect.poll(async () => (await sidebar.boundingBox())!.x).toBe(0)

  await page.keyboard.press('Escape')
  await expect(menu).toHaveAttribute('aria-expanded', 'false')
  await expect(menu).toBeFocused()
  await expect(sidebar).toBeHidden()

  // 点遮罩同样关闭并把焦点还给按钮。
  await menu.click()
  await expect(sidebar).toBeVisible()
  await page.mouse.click(370, 400)
  await expect(menu).toHaveAttribute('aria-expanded', 'false')
  await expect(menu).toBeFocused()
  await expect(sidebar).toBeHidden()

  await menu.click()
  await expect(sidebar).toBeVisible()
  await sidebar.getByRole('link', { name: '销售办理', exact: true }).click()
  await expect(page).toHaveURL(/\/front\/sales$/)
  await expect(menu).toHaveAttribute('aria-expanded', 'false')
  await expect(sidebar).toBeHidden()
})

test('窄屏抽屉打开后放大到桌面布局：抽屉收起，主区恢复可聚焦', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await openList(page)
  await page.locator('#menu-button').click()
  await expect(page.locator('#app-sidebar')).toBeVisible()

  await page.setViewportSize({ width: 1440, height: 900 })
  await expect(page.locator('#menu-button')).toBeHidden()
  await expect(page.locator('.scrim')).toBeHidden()
  await expect(page.locator('#app-sidebar')).toBeVisible()
  await expect.poll(() => page.evaluate(() => (document.querySelector('.app__main') as HTMLElement).inert)).toBe(false)
  await page.locator('input[aria-label="姓名"]').focus()
  await expect(page.locator('input[aria-label="姓名"]')).toBeFocused()
})

test('日志页布局 1440 / 390 宽：无横向滚动、一个 h1、行高与触控尺寸、详情展开行与级别徽标对比度达标', async ({ page }) => {
  const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
  const CAPTURED = '2026-12-06T02:00:00Z'
  const SNAPSHOT = {
    snapshotId: 'a'.repeat(32), capturedAt: CAPTURED, totalCount: 3, skippedLines: 3,
    operations: ['attendance.check_in', 'member.create'],
  }
  const ROWS = [
    {
      timestamp: '2026-12-06T01:30:00Z', level: 'ERROR', operation: 'attendance.check_in', outcome: 'failed',
      actorId: '7', requestId: '550e8400-e29b-41d4-a716-446655440000', resultId: null,
      errorType: 'ScheduleConflict', errorMessage: '该时段已被预约', attendanceChange: null,
      frames: [{ filename: 'src/web/routers/logs.py', lineNumber: 42, functionName: 'list_entries' }], truncated: true,
    },
    {
      timestamp: '2026-12-06T01:00:00Z', level: 'INFO', operation: 'member.create', outcome: 'success',
      actorId: '1', requestId: null, resultId: null, errorType: null, errorMessage: null,
      attendanceChange: null, frames: [], truncated: false,
    },
    {
      timestamp: '2026-12-06T00:30:00Z', level: 'WARNING', operation: 'attendance.check_in', outcome: 'rejected',
      actorId: '9', requestId: null, resultId: null, errorType: 'ScheduleConflict', errorMessage: '该时段已被预约',
      attendanceChange: null, frames: [], truncated: false,
    },
  ]
  await signIn(page, ADMIN)
  await page.route(/\/api\/log-snapshots$/, route => route.fulfill({ json: SNAPSHOT }))
  await page.route(/\/api\/log-snapshots\/[0-9a-f]{32}\/entries/, route =>
    route.fulfill({ json: { items: ROWS, total: 3, page: 1, pageSize: 20 } }))
  await page.goto('/admin/logs')
  await expect(page.locator('tbody tr:not(.log-detail)')).toHaveCount(3)

  const checkLayout = async (width: number) => {
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    // 日志页没有主按钮：唯一性约束按「数量为 0」核对。
    await expect(page.locator('.btn-primary')).toHaveCount(0)
    if (width >= 720) {
      expect(await heights(page, 'tbody tr:not(.log-detail)')).toEqual([48, 48, 48])
    } else {
      for (const value of await heights(page, 'tbody tr:not(.log-detail)')) expect(value).toBeGreaterThanOrEqual(48)
      await expect(page.locator('thead')).toBeHidden()
      await expect(page.getByRole('columnheader', { name: '时间' })).toHaveCount(1)
      // 快照信息条的键值在窄屏上下排布：单列栅格，值各占一行，标签左缘对齐。
      const snapshotMetrics = await page.evaluate(() => {
        const kv = document.querySelector('.log-snapshot .kv')!
        const columns = getComputedStyle(kv).gridTemplateColumns.split(' ').length
        const labels = [...kv.querySelectorAll('dt')].map(dt => dt.getBoundingClientRect().left)
        const values = [...kv.querySelectorAll('dd')].map(dd => dd.getBoundingClientRect().height)
        return { columns, labels, values } as const
      })
      expect(snapshotMetrics.columns, '390 下快照键值应为单列').toBe(1)
      for (const height of snapshotMetrics.values) {
        // dd 是块级元素，折行与否看高度：一行 24px，折成两行是 48px，会被阈值检出。
        expect(height, '值应与宽屏同样约一行高').toBeLessThan(40)
      }
      expect(new Set(snapshotMetrics.labels).size, '标签左缘对齐').toBe(1)
    }
    for (const selector of ['.btn:not(.btn-quiet)', '.input', '.select', '.pages button']) {
      for (const value of await heights(page, selector)) expect(value, selector).toBeGreaterThanOrEqual(44)
    }
    // 跳过行数提示条与快照信息卡都在，详情展开后各行可读；checkLayout 会跑两次，已展开时不再点击（再点同一位是收起）。
    await expect(page.locator('.log-snapshot')).toBeVisible()
    await expect(page.locator('.notice--info')).toContainText('有 3 行日志无法解析')
    if (await page.locator('.log-detail').count() === 0) await page.locator('tbody tr').first().click()
    await expect(page.locator('.log-detail')).toBeVisible()
  }

  // 展开行的底色在 .log-detail td 上，.log-detail 行自身背景透明，量测配对取单元格做背景。
  const pairs: ReadonlyArray<[string, string]> = [
    ['tbody tr td', '.sheet'], ['.badge-err', '.sheet'], ['.badge-warn', '.sheet'],
    ['.log-detail td', '.log-detail td'], ['.log-detail__row dt', '.log-detail td'], ['.log-detail__row .num', '.log-detail td'], ['.footnote', 'body'],
  ]
  const setTheme = (theme: 'light' | 'dark') => page.evaluate(value => {
    if (value === 'dark') document.documentElement.dataset.theme = 'dark'
    else delete document.documentElement.dataset.theme
  }, theme)

  await checkLayout(1440)
  for (const [foreground, background] of pairs) {
    expect(await contrast(page, foreground, background), `浅色：${foreground} 对 ${background}`).toBeGreaterThanOrEqual(4.5)
  }
  await page.setViewportSize({ width: 390, height: 844 })
  await checkLayout(390)
  await setTheme('dark')
  for (const [foreground, background] of pairs) {
    expect(await contrast(page, foreground, background), `深色：${foreground} 对 ${background}`).toBeGreaterThanOrEqual(4.5)
  }
  await setTheme('light')
})

// 通知页：卡片式条目列表（会员域之外的第二个列表形态），形状按合同 NotificationView。
const NOTIFICATIONS = Array.from({ length: 20 }, (_, index) => ({
  id: String(50 + index), memberId: '7', sessionId: index % 2 === 0 ? '31' : null,
  kind: index % 2 === 0 ? 'waitlist_promoted' : 'waitlist_closed',
  title: `候补通知${index}`, body: `这是第 ${index} 条候补结果通知。`,
  createdAt: CREATED, readAt: index % 3 === 0 ? CREATED : null,
}))
const NOTIFY_PAGE = { items: NOTIFICATIONS, total: 20, page: 1, pageSize: 20 }
const NOTIFY_URL = /\/api\/notifications(\?|$)/

async function openNotifications(page: Page): Promise<void> {
  const member = { accountId: '2', role: 'member', memberId: '7', coachId: null }
  await signIn(page, member)
  await page.route(NOTIFY_URL, async route => {
    const url = new URL(route.request().url())
    if (url.searchParams.get('pageSize') === '1') return route.fulfill({ json: { items: [], total: 3, page: 1, pageSize: 1 } })
    return route.fulfill({ json: NOTIFY_PAGE })
  })
  await page.goto('/notifications')
  await expect(page.locator('.notice-item')).toHaveCount(20)
}

test('通知页布局 1440 / 1024 / 390 宽：无横向滚动、一页一个 h1 与主按钮、条目与触控尺寸达标、窄屏顶栏入口隐藏而侧栏可达', async ({ page }) => {
  await openNotifications(page)
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    // 「一页一个主按钮」按可见布局核对：确认对话框未打开时它的取消主按钮被 UA 样式隐藏，不计入。
    await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
    await expect(page.locator('.filters .btn-primary')).toHaveText('全部标为已读')
    // 列表是卡片式条目：行高 ≥ 48px、无表头；按钮与分段满足触控目标。
    for (const value of await heights(page, '.notice-item')) expect(value).toBeGreaterThanOrEqual(48)
    for (const value of await heights(page, '.filters .btn')) expect(value).toBeGreaterThanOrEqual(44)
    for (const value of await heights(page, '.seg button')) expect(value).toBeGreaterThanOrEqual(42)
    // 「标为已读」是 32px 的紧凑次要按钮：窄屏由媒体查询补到 44px 触控下限，桌面保持紧凑高度。
    for (const value of await heights(page, '.notice-item .btn-quiet')) {
      expect(value, `${width} 宽 .btn-quiet 高度`).toBeGreaterThanOrEqual(width < 720 ? 44 : 32)
    }
    // 已读行渲染视觉隐藏的占位圆点，标题与未读行共用同一 8px 圆点列：所有标题左缘一致。
    const titleLefts = await edges(page, '.notice-item__title', 'left')
    expect(new Set(titleLefts).size, `${width} 宽标题左缘对齐`).toBe(1)
    // 顶栏通知入口在 ≥720px 显示、窄屏隐藏。
    if (width >= 720) await expect(page.locator('.topbar-notify')).toBeVisible()
    else {
      await expect(page.locator('.topbar-notify')).toBeHidden()
      // 侧栏抽屉里「我的通知」仍可达。
      await page.locator('#menu-button').click()
      await expect(page.locator('#app-sidebar').getByRole('link', { name: '我的通知', exact: true })).toBeVisible()
      await page.keyboard.press('Escape')
    }
  }
})

test('通知页对比度：标题、正文、元信息与顶栏入口在浅色与深色下都达到 4.5:1，数字牌用 Barlow Condensed', async ({ page }) => {
  // test.use({ reducedMotion }) 在 Playwright 1.57 + Edge 通道下没有生效，改用 emulateMedia。
  // .btn 的颜色有 .12 秒过渡，切主题后立刻量会量到过渡中途的值（实测约 60ms 时对比度只有 3.97，稳定后是 8.86），对比度核对项量的是稳定后的色值。
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await openNotifications(page)
  const setTheme = (theme: 'light' | 'dark') => page.evaluate(value => {
    if (value === 'dark') document.documentElement.dataset.theme = 'dark'
    else delete document.documentElement.dataset.theme
  }, theme)
  const pairs: ReadonlyArray<[string, string]> = [
    ['.notice-item__title', '.sheet'],
    ['.notice-item__body', '.sheet'],
    ['.notice-item__meta', '.sheet'],
    // 「标为已读」是透明底的次要按钮：核对文字对所在面（.sheet）的对比度，深色下不露浏览器默认灰底。
    ['.notice-item .btn-quiet', '.sheet'],
    ['.topbar-notify', '.topbar'],
    // 号牌自配色对（炭黑底白字，深色下反转），前后景取同一元素。
    ['.topbar .plate', '.topbar .plate'],
  ]
  const check = async (theme: string) => {
    for (const [foreground, background] of pairs) {
      expect(await contrast(page, foreground, background), `${theme}：${foreground} 对 ${background}`).toBeGreaterThanOrEqual(4.5)
    }
  }
  await check('浅色')
  await setTheme('dark')
  await check('深色')
  await setTheme('light')
  await expect(page.locator('.topbar-notify .plate')).toHaveCSS('font-family', /Barlow Condensed/)
})

test('字体随包分发：页面不请求外部资源，Barlow Condensed 已加载，数字用它渲染', async ({ page }) => {
  const external: string[] = []
  page.on('request', request => {
    if (!request.url().startsWith('http://127.0.0.1:5173/') && !request.url().startsWith('data:')) external.push(request.url())
  })
  await openList(page)
  await expect(page.locator('meta[name="theme-color"]')).toHaveAttribute('content', '#1A1B1E')
  expect(external).toEqual([])
  const loaded = await page.evaluate(async () => {
    await document.fonts.ready
    return [...document.fonts]
      .filter(font => font.family.replace(/"/g, '') === 'Barlow Condensed' && font.status === 'loaded')
      .map(font => font.weight)
  })
  expect(loaded).toEqual(['600', '700'])
  expect(await page.evaluate(() => document.fonts.check('600 16px "Barlow Condensed"'))).toBe(true)
  await expect(page.locator('.board__big')).toHaveCSS('font-family', /Barlow Condensed/)
  await expect(page.locator('.plate').first()).toHaveCSS('font-family', /Barlow Condensed/)
})

const REVIEW_MEMBER = { accountId: '2', role: 'member', memberId: '11', coachId: null }
const REVIEW_ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const REVIEW_PAGE = { items: [REVIEW], total: 1, page: 1, pageSize: 20 }
const REVIEW_LIST_URL = /\/api\/reviews(\?|$)/

/** 打开会员评价页（列表有一条）；管理员评价查询页用 variant='admin' 的同一接口。
 * 列表与创建共用路径：GET 返回 Page，POST（提交评价）返回一条 ReviewView。 */
async function openReviewList(page: Page, actor: typeof REVIEW_MEMBER | typeof REVIEW_ADMIN, path: '/reviews' | '/admin/reviews'): Promise<void> {
  await signIn(page, actor)
  await page.route(REVIEW_LIST_URL, route => {
    if (route.request().method() === 'GET') return route.fulfill({ json: REVIEW_PAGE })
    return route.fulfill({ json: REVIEW })
  })
  await page.goto(path)
  await expect(page.locator('tbody tr')).toHaveCount(1)
}

// 评价页核对：三种宽度无横向滚动、一页一个 h1、主按钮唯一性、评分控件 44px、星形与计数对比度、窄屏表头可达。
test('评价页布局 1440 / 1024 / 390 宽：无横向滚动、一页一个 h1、控件与评分星 ≥ 44px、窄屏能找到列标题；会员页主按钮唯一性在表单与成功面板两种状态都成立', async ({ page }) => {
  await openReviewList(page, REVIEW_MEMBER, '/reviews')
  const setTheme = (theme: 'light' | 'dark') => page.evaluate(value => {
    if (value === 'dark') document.documentElement.dataset.theme = 'dark'
    else delete document.documentElement.dataset.theme
  }, theme)

  const checkListLayout = async (width: number) => {
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    // 会员页列表段没有主按钮（主按钮在表单的「提交评价」上）。
    for (const value of await heights(page, '.btn')) expect(value, '.btn').toBeGreaterThanOrEqual(44)
    for (const value of await heights(page, '.rating__star')) expect(value, '评分星触控目标').toBeGreaterThanOrEqual(44)
    if (width < 720) await expect(page.getByRole('columnheader', { name: '评分' })).toHaveCount(1)
  }
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await checkListLayout(width)
  }

  // 表单态：唯一主按钮是「提交评价」。
  await page.setViewportSize({ width: 1440, height: 900 })
  await expect(page.locator('.btn-primary')).toHaveCount(1)
  await expect(page.locator('.btn-primary')).toHaveText('提交评价')

  // 星形是图形（选中星描边对卡片底 ≥ 3:1）、留言计数是文字（≥ 4.5:1），浅色与深色都要过；
  // 成功面板替换表单后评分控件与计数随之消失，对比度必须在进入成功面板之前测完。
  await page.locator('#review-booking').fill('8')
  await page.locator('input[name="rating"]').nth(3).check()
  const starContrast = page.evaluate(() => {
    const channels = (css: string) => css.match(/[\d.]+/g)!.slice(0, 3).map(Number)
    const luminance = ([r, g, b]: number[]) => {
      const linear = (v: number) => {
        const s = v / 255
        return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
      }
      return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b)
    }
    // 选中星填充 --signal（青柠）对浅色卡片底物理达不到 3:1；星形的可见边界由 1px 文字描边提供，
    // 设计核对点「星形看得清」按描边色（--text）对卡片底测量，阈值不变。
    const glyph = channels(getComputedStyle(document.querySelector('.rating__star.star--on .rating__glyph')!).textShadow)
    const surface = channels(getComputedStyle(document.querySelector('.sheet')!).backgroundColor)
    return (Math.max(...[luminance(glyph), luminance(surface)]) + 0.05) / (Math.min(...[luminance(glyph), luminance(surface)]) + 0.05)
  })
  for (const theme of ['light', 'dark'] as const) {
    await setTheme(theme)
    expect(await starContrast, `评分星对卡片底（${theme}）`).toBeGreaterThanOrEqual(3)
    expect(await contrast(page, '#review-comment-count', '.sheet.form'), `留言计数（${theme}）`).toBeGreaterThanOrEqual(4.5)
  }
  await setTheme('light')

  // 成功面板态：唯一主按钮是「再评价一条」。
  await page.getByRole('button', { name: '提交评价', exact: true }).click()
  await expect(page.locator('.result-block')).toContainText('已提交')
  await expect(page.locator('.btn-primary')).toHaveCount(1)
  await expect(page.locator('.btn-primary')).toHaveText('再评价一条')

  // 管理员评价查询页：无主按钮，搜索是次按钮；同样三宽度与列标题核对。
  await openReviewList(page, REVIEW_ADMIN, '/admin/reviews')
  await expect(page.locator('.btn-primary')).toHaveCount(0)
  await expect(page.getByRole('button', { name: '搜索', exact: true })).toHaveClass(/btn-secondary/)
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    if (width < 720) await expect(page.getByRole('columnheader', { name: '会员' })).toHaveCount(1)
  }
})

test('低调按钮：清除筛选在两个主题下底色透明，文字对页面底色达到 4.5:1', async ({ page }) => {
  // .btn 基类的颜色有 0.12 秒过渡，主题切换也走过渡：在减弱动效下量测，避免量到中途值。
  await page.emulateMedia({ reducedMotion: 'reduce' })
  // 带一个筛选条件让「清除筛选」出现；视口与取证量测一致。
  await page.setViewportSize({ width: 1440, height: 900 })
  await openList(page, '/front/members?keyword=%E4%BC%9A%E5%91%98')
  const clear = page.locator('.filters .btn-quiet')
  await expect(clear).toHaveText('清除筛选')

  for (const theme of ['light', 'dark'] as const) {
    // 深色主题必须在导航之后设置：初始化脚本运行时 <html> 还没有解析出来。
    await page.evaluate(value => {
      if (value === 'dark') document.documentElement.dataset.theme = 'dark'
      else delete document.documentElement.dataset.theme
    }, theme)
    await expect(clear).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)')
    // 底色透明后，可读性由文字对页面底色的对比度保证；筛选条与页面容器都没有自己的底色，量到 body。
    const label = `${theme === 'dark' ? '深色' : '浅色'}：`
    expect(await contrast(page, '.filters .btn-quiet', 'body'), `${label}清除筛选文字对页面底色`).toBeGreaterThanOrEqual(4.5)
  }
})

test('窄屏记分牌：筛选摘要放不下时「筛选」标签不折行', async ({ page }) => {
  // 两个条件（长关键字 + 状态）把摘要压成两行：390 宽下摘要可用约 295px，两段合计放不下，
  // 第二段折到下一行——修正前的缺陷正是这时触发（标签被挤掉不到 1px 后跟着折成两行）。
  // 记分牌高度随内容增高（实测两个条件 145px、一个条件 111px，修正前后相同），
  // 增高来自摘要本身折成两行，不给整条加高度上限。
  await page.setViewportSize({ width: 390, height: 844 })
  await openList(page, '/front/members?keyword=%E5%81%A5%E8%BA%AB%E6%95%99%E7%BB%83%E5%BC%A0%E4%BC%9F%E6%98%8E%E7%94%B2&status=archived')
  const cell = page.locator('.board__cell--filter')
  await expect(cell.locator('.board__text')).toHaveText(['关键词「健身教练张伟明甲」', '状态 已归档'])
  const rowHeight = (await heights(page, '.board__cell--filter .board__row'))[0]
  expect(rowHeight, '摘要确实折成两行').toBeGreaterThanOrEqual(36)

  const label = page.locator('.board__cell--filter .board__label')
  await expect(label).toHaveCSS('white-space', 'nowrap')
  await expect(label).toHaveCSS('flex-shrink', '0')
  const box = (await label.boundingBox())!
  expect(box.height, '标签保持一行 12px 字').toBeLessThanOrEqual(20)
  expect(box.width, '「筛选」两字').toBeGreaterThanOrEqual(24)
  const [scrollWidth, clientWidth] = await page.evaluate(() =>
    [document.documentElement.scrollWidth, document.documentElement.clientWidth])
  expect(scrollWidth).toBe(clientWidth)
})

// 共享页面网格的列定义修正：`.page` 是没有列模板的隐式单轨网格，网格项默认 `min-width: auto`，
// 不折行的表格会把最小内容宽抬进轨道，记分牌、筛选条、表格、分页条一起变宽，整页横向滚动。
// 修正是给容器一条可收缩的列（`grid-template-columns: minmax(0, 1fr)`），超宽的表格改为在列表面板内横向滚动。
// 姓名列不限宽、合同上限 100 个码点，这里用 93 个汉字逼近上限。
const LONG_NAME = '姓名很长'.repeat(23) + '长'
const LONG_PAGE = {
  items: [
    { id: '1042', name: LONG_NAME, phone: '19480910001', status: 'active', archivedAt: null, createdAt: CREATED, updatedAt: CREATED },
    ...MEMBERS.slice(1),
  ],
  total: 128,
  page: 1,
  pageSize: 20,
}

test('页面网格：会员列表取较长姓名时 1024 / 1152 / 1280 宽无页面级横向滚动，表格在面板内横向滚动', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  await page.route(LIST_URL, route => route.fulfill({ json: LONG_PAGE }))
  await page.goto('/front/members')
  await expect(page.locator('tbody tr')).toHaveCount(20)

  for (const width of [1024, 1152, 1280] as const) {
    await page.setViewportSize({ width, height: 900 })
    const metrics = await page.evaluate(() => {
      const doc = document.documentElement
      const grid = document.querySelector('.page')
      const sheet = document.querySelector('.table-block > .sheet')
      const table = sheet ? sheet.querySelector('table.data') : null
      const sheetBox = sheet ? sheet.getBoundingClientRect() : null
      const tableBox = table ? table.getBoundingClientRect() : null
      const widthOf = (selector: string): number | null => {
        const element = document.querySelector(selector)
        const box = element ? element.getBoundingClientRect() : null
        return box ? box.width : null
      }
      return {
        innerWidth: window.innerWidth,
        scrollWidth: doc.scrollWidth,
        clientWidth: doc.clientWidth,
        pageContentWidth: grid ? grid.clientWidth : null,
        sheetScrollWidth: sheet ? sheet.scrollWidth : null,
        sheetClientWidth: sheet ? sheet.clientWidth : null,
        sheetOverflowX: sheet ? getComputedStyle(sheet).overflowX : null,
        sheetRight: sheetBox ? sheetBox.right : null,
        tableRight: tableBox ? tableBox.right : null,
        board: widthOf('.board'),
        filters: widthOf('.filters'),
        pager: widthOf('.pager'),
      }
    })
    // 量测前先确认视口已切到目标宽度，避免量到上一档的布局还静默通过。
    expect(metrics.innerWidth, `${width} 宽视口 innerWidth`).toBe(width)
    // 页面级不出现横向滚动条：整页的滚动宽等于视口宽。
    expect(metrics.scrollWidth, `${width} 宽页面 scrollWidth`).toBe(metrics.clientWidth)
    // 表格确实超宽，滚动发生在列表面板里，而不是把页面撑宽。
    expect(metrics.sheetScrollWidth!, `${width} 宽面板 scrollWidth`).toBeGreaterThan(metrics.sheetClientWidth!)
    expect(metrics.sheetOverflowX, `${width} 宽面板 overflow-x`).toBe('auto')
    // 记分牌、筛选条、分页条与页面网格同宽，没有被表格带宽。
    for (const [label, value] of [['记分牌', metrics.board], ['筛选条', metrics.filters], ['分页条', metrics.pager]] as const) {
      expect(Math.abs(value! - metrics.pageContentWidth!), `${width} 宽${label}外宽`).toBeLessThan(1)
    }
    // 建档时间列所在表格的右缘超出面板可见右缘：超宽部分收在面板里。
    expect(metrics.tableRight!, `${width} 宽表格右缘`).toBeGreaterThan(metrics.sheetRight!)
  }
})

test('页面网格：短数据下各区块宽度与修正前一致', async ({ page }) => {
  for (const width of [1024, 390] as const) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 900 })
    await openList(page)
    const metrics = await page.evaluate(() => {
      const doc = document.documentElement
      const grid = document.querySelector('.page')
      const widthOf = (selector: string): number | null => {
        const element = document.querySelector(selector)
        const box = element ? element.getBoundingClientRect() : null
        return box ? box.width : null
      }
      return {
        scrollWidth: doc.scrollWidth,
        clientWidth: doc.clientWidth,
        pageContentWidth: grid ? grid.clientWidth : null,
        board: widthOf('.board'),
        filters: widthOf('.filters'),
        sheet: widthOf('.table-block > .sheet'),
        pager: widthOf('.pager'),
      }
    })
    expect(metrics.scrollWidth, `${width} 宽页面 scrollWidth`).toBe(metrics.clientWidth)
    // 短数据下列定义修正不改变各区块的宽度：都还等于页面网格的内容盒宽度（390 档卡片式同样）。
    for (const [label, value] of [['记分牌', metrics.board], ['筛选条', metrics.filters], ['面板', metrics.sheet], ['分页条', metrics.pager]] as const) {
      expect(Math.abs(value! - metrics.pageContentWidth!), `${width} 宽${label}外宽`).toBeLessThan(1)
    }
  }
})

// 破坏性按钮分两档：页面上的破坏性动作（报废、归档、停用）是红字次按钮（红字红边、纸白底，
// 层级与 .btn-secondary 相同）；实色红只用于确认对话框里的确认按钮。两档在静止、悬停、按下三种状态下
// 文字对底色都要达到 4.5:1。
test('对比度：破坏性动作红字次按钮与确认对话框实色红确认按钮在静止、悬停、按下时都达到 4.5:1', async ({ page }) => {
  await openList(page)
  // 悬停与按下会触发底色过渡；按仓库的减少动效规则关掉过渡，量到的是过渡结束时的颜色。
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const setTheme = (theme: 'light' | 'dark') => page.evaluate(value => {
    if (value === 'dark') document.documentElement.dataset.theme = 'dark'
    else delete document.documentElement.dataset.theme
  }, theme)
  /** 元素的颜色状态：压暗系数、底色、文字色，用来确认悬停与按下确实生效，而不是三次量到同一个静止状态。 */
  const colorState = (selector: string) => page.locator(selector).first().evaluate(element => {
    const style = getComputedStyle(element)
    return `${style.filter}|${style.backgroundColor}|${style.color}`
  })
  /** 量一枚按钮在静止、悬停、按下三种状态下的对比度。按下后把鼠标移到 releaseOn 上再松开：mousedown 与 mouseup 落在不同元素上时，
   *  click 派发到两者的共同祖先，不会点中这枚按钮（对话框里的「放弃」被点中会确认离开）。 */
  const measure = async (selector: string, label: string, releaseOn: Locator) => {
    const button = page.locator(selector).first()
    const resting = await paintedContrast(page, selector)
    const restingState = await colorState(selector)
    await button.hover()
    const hover = await paintedContrast(page, selector)
    expect(await colorState(selector), `${label}：悬停已生效`).not.toBe(restingState)
    await page.mouse.down()
    const pressed = await paintedContrast(page, selector)
    expect(await colorState(selector), `${label}：按下已生效`).not.toBe(restingState)
    await releaseOn.hover()
    await page.mouse.up()
    expect(resting, `${label}：静止`).toBeGreaterThanOrEqual(4.5)
    expect(hover, `${label}：悬停`).toBeGreaterThanOrEqual(4.5)
    expect(pressed, `${label}：按下`).toBeGreaterThanOrEqual(4.5)
  }
  // 会员页面上暂时没有破坏性动作入口（课程页的归档、标签移除有自己的对比度核对），插入一枚不带修饰符的红字按钮量完即移除。
  for (const theme of ['light', 'dark'] as const) {
    await setTheme(theme)
    await page.evaluate(() => {
      const button = document.createElement('button')
      button.type = 'button'
      button.className = 'btn btn-danger'
      button.textContent = '停用'
      document.querySelector('.filters')!.after(button)
    })
    await measure('.btn-danger', `${theme}：红字次按钮`, page.locator('h1').first())
    await page.evaluate(() => document.querySelector('.btn-danger')?.remove())
  }
  await setTheme('light')

  // 确认对话框里的实色红：建档页填了内容后点「返回会员列表」弹出的「放弃」对话框。
  await page.goto('/front/members/new')
  await page.locator('#member-name').fill('林晓棠')
  await page.getByRole('link', { name: '返回会员列表' }).click()
  const dialog = page.getByRole('dialog', { name: '放弃已填写的内容？' })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByRole('button', { name: '放弃' })).toHaveClass(/btn-danger--solid/)
  // 实色红在悬停与按下时保持红底浅字、只整体压暗；量测把 filter 的压暗系数乘到文字与底色上。
  for (const theme of ['light', 'dark'] as const) {
    await setTheme(theme)
    await measure('.dialog .btn-danger--solid', `${theme}：实色红确认按钮`, dialog.locator('.dialog__title'))
  }
  await setTheme('light')
})

// 手形光标按表格启用：.data 表格的行默认是普通光标，整行可点击的表格（会员列表）加 .data--row-click 修饰类才是手形。
test('手形光标：整行可点击的会员列表行是 pointer，不带修饰类的 .data 表格行是默认光标', async ({ page }) => {
  await openList(page)
  expect(await page.evaluate(() => getComputedStyle(document.querySelector('.data tbody tr')!).cursor)).toBe('pointer')
  // 页面上的 .data 表格目前都带修饰类，插入一张不带的量完即移除。
  const plainRowCursor = await page.evaluate(() => {
    const table = document.createElement('table')
    table.className = 'data'
    table.innerHTML = '<tbody><tr><td>体测值</td></tr></tbody>'
    document.querySelector('.table-block')!.after(table)
    const cursor = getComputedStyle(table.querySelector('tbody tr')!).cursor
    table.remove()
    return cursor
  })
  expect(plainRowCursor, '不带修饰类的 .data 表格行').toBe('auto')
})

test('体测录入页布局 1440 / 1024 / 1023 / 390 宽：无横向滚动、一页一个 h1 与主按钮、表单落在共享网格上、对比板保留斜纹轨且窄屏标签独占一行', async ({ page }) => {
  // 教练完整页面态：表单卡（唯一主按钮）+ 记分牌 + 表格 + 对比板。
  const COACH = { accountId: '3', role: 'coach', memberId: null, coachId: '13' }
  const RECORDED = '2026-10-19T02:00:00Z'
  const view = (id: string, measuredAt: string) => ({
    id, memberId: '12', coachId: '13', measuredAt, createdAt: '2026-10-19T03:00:00Z',
    heightCm: '172.00', weightKg: '65.50', bodyFatPct: '21.30',
  })
  const pageData = { items: [view('7', RECORDED), view('9', '2026-08-19T02:00:00Z')], total: 2, page: 1, pageSize: 20 }
  const comparison = {
    before: view('9', '2026-08-19T02:00:00Z'), after: view('7', RECORDED),
    heightDeltaCm: '-1.00', weightDeltaKg: '-1.40', bodyFatDeltaPct: '0.00',
  }
  await signIn(page, COACH)
  await page.route(/\/api\/measurements(\?|$)/, route => route.fulfill({ json: pageData }))
  await page.route(/\/api\/measurements\/compare/, route => route.fulfill({ json: comparison }))
  await page.goto('/coach/members/12/measurements')

  const checkLayout = async (width: number) => {
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    // 表单主按钮是页面唯一主按钮。
    await expect(page.locator('.btn-primary')).toHaveCount(1)
    await expect(page.locator('.btn-primary')).toHaveText('保存体测记录')
    for (const value of await heights(page, '.form .btn')) expect(value, '.form .btn').toBeGreaterThanOrEqual(44)
    // 列表展开按钮与对比下拉都是触控目标。
    for (const value of await heights(page, '.btn-expand')) expect(value, '.btn-expand').toBeGreaterThanOrEqual(44)
    for (const value of await heights(page, '.compare-selects .select')) expect(value, '.compare .select').toBeGreaterThanOrEqual(44)
    if (width < 720) {
      // 窄屏对比板三格折成单列：minmax(0, 1fr) 序列化后带逗号，不能按空格拆分计列数。
      const columns = await page.locator('.compare-board').evaluate(element => getComputedStyle(element).gridTemplateColumns)
      expect(columns).toBe('minmax(0px, 1fr)')
      // 窄屏恢复差值格的标签（记分牌的隐藏规则不适用于对比板），每个标签独占一行。
      // CSS 里写的是 display: inline，但标签是 flex 子项，计算值块化为 block；独占一行由 flex-basis: 100% 保证。
      const labels = page.locator('.compare-board .board__label')
      await expect(labels).toHaveCount(3)
      for (const label of await labels.all()) {
        await expect(label).toBeVisible()
        expect(await label.evaluate(element => getComputedStyle(element).display)).toBe('block')
        expect(await label.evaluate(element => getComputedStyle(element).flexBasis)).toBe('100%')
      }
    } else {
      // 桌面档：斜纹装饰轨保留（16px），三个差值格等宽且排在同一行。
      const columns = await page.locator('.compare-board').evaluate(element => getComputedStyle(element).gridTemplateColumns)
      const tracks = columns.split(' ')
      expect(tracks, `${width} 宽轨道`).toHaveLength(4)
      expect(tracks[0]).toBe('16px')
      const boardHeight = await page.locator('.compare-board').evaluate(element => element.getBoundingClientRect().height)
      expect(boardHeight, `${width} 宽对比板单行`).toBeLessThan(200)
      // 共享平板规则给记分牌留了 192px 最小高度；对比板分节覆盖回 96px，板高不被它撑高。
      const boardMinHeight = await page.locator('.compare-board').evaluate(element => getComputedStyle(element).minHeight)
      expect(boardMinHeight, `${width} 宽对比板最小高度`).toBe('96px')
      // 表单卡落在共享表单网格上：图例与首字段标签不重叠，字段间距是 32px 间距档
      // （间距取「下一字段标签顶 − 上一字段输入框底」，即网格行距本身；输入框顶到底的距离会含下一字段的标签与帮助行）。
      const formGeometry = await page.evaluate(() => {
        const legend = document.querySelector('.form__legend')!.getBoundingClientRect()
        const labels = [...document.querySelectorAll('.form label')].map(element => element.getBoundingClientRect())
        const inputs = [...document.querySelectorAll('.form .input')] as HTMLElement[]
        const rects = inputs.map(element => element.getBoundingClientRect())
        // slice(1) 之后的下标从 1 开始：labels[index + 1] 配 rects[index]（上一个输入框），不能配 rect 本身（下一个输入框）。
        const gaps = rects.slice(1).map((_, index) => Math.round((labels[index + 1]!.y - rects[index]!.bottom) * 10) / 10)
        return { legendOverlap: Math.round((legend.bottom - labels[0]!.y) * 10) / 10, gaps }
      })
      expect(formGeometry.legendOverlap, '图例与首标签重叠量').toBeLessThanOrEqual(0)
      expect(formGeometry.gaps, `${width} 宽字段间距`).toEqual([32, 32, 32, 32])
    }
  }

  for (const width of [1440, 1024, 1023, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await expect(page.locator('.compare-board .board__cell')).toHaveCount(3)
    await checkLayout(width)
  }
})

// —— 器械单元追加（七条）——
// 器械页的对比度配对在各自用例里核对：badge-warn 只在器械页存在，加进上面跑在会员页的 CONTRAST_PAIRS 会找不到元素；c-updated 等布局类不引入新颜色，无需量测。
const EQ_ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const EQ_MEMBER = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const EQ_CREATED = '2026-11-30T02:00:00Z'
const EQ_REPORTED = '2026-12-02T02:30:00Z'
// 20 件正好一页：可用、维修中、已报废都有，维修中占五分之一。
const EQ_ITEMS = Array.from({ length: 20 }, (_, index) => ({
  id: String(30 + index),
  assetCode: `EQ-${String(index + 1).padStart(3, '0')}`,
  name: `器械${index}`,
  location: ['一楼有氧区', '二楼力量区', '一楼力量区'][index % 3]!,
  status: index % 5 === 4 ? 'maintenance' : index % 7 === 6 ? 'retired' : 'available',
  createdAt: EQ_CREATED,
  updatedAt: EQ_CREATED,
}))
const EQ_PAGE = { items: EQ_ITEMS, total: 45, page: 1, pageSize: 20 }
const EQ_LIST_URL = /\/api\/equipment(\?|$)/
const EQ_DETAIL_URL = /\/api\/equipment\/\d+$/
const EQ_MAINTENANCE_URL = /\/api\/equipment\/\d+\/maintenance(\?|$)/
const EQ_REPAIRING = { id: '31', assetCode: 'EQ-002', name: '器械1', location: '二楼力量区', status: 'maintenance', createdAt: EQ_CREATED, updatedAt: EQ_CREATED }
const EQ_RECORDS = [
  { id: '35', equipmentId: '31', description: '二层托架变形，放不下哑铃。', reportedAt: EQ_REPORTED, resolvedAt: null, operatorId: '7', resolvedBy: null },
  { id: '34', equipmentId: '31', description: '调节销卡死。', reportedAt: EQ_REPORTED, resolvedAt: '2026-12-03T09:00:00Z', operatorId: '3', resolvedBy: '4' },
]

function eqErrorPayload(message: string, action: string, errorType: string, fields?: string[]) {
  return { message, action, errorType, requestId: null, recordId: null, ...(fields ? { fields } : {}) }
}

async function openEquipmentList(page: Page, path: string, actor: object): Promise<void> {
  await signIn(page, actor)
  await page.route(EQ_LIST_URL, route => route.fulfill({ json: EQ_PAGE }))
  await page.goto(path)
  await expect(page.locator('tbody tr')).toHaveCount(20)
}

test('器械列表页布局 1440 / 1024 / 390 宽：无横向滚动、一页一个 h1 与主按钮、行高与触控尺寸、六个列标题', async ({ page }) => {
  for (const [width, height] of [[1440, 900], [1024, 768], [390, 844]] as const) {
    await page.setViewportSize({ width, height })
    await openEquipmentList(page, '/admin/equipment', EQ_ADMIN)
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.getByRole('heading', { level: 1, name: '器械管理' })).toBeVisible()

    const rows = await heights(page, 'tbody tr')
    expect(rows).toHaveLength(20)
    if (width >= 720) {
      expect(rows).toEqual(rows.map(() => 48))
      expect(await heights(page, 'thead th')).toEqual([40, 40, 40, 40, 40, 40])
    } else {
      for (const row of rows) expect(row).toBeGreaterThanOrEqual(48)
      await expect(page.locator('thead')).toBeHidden()
    }
    // 窄屏表头也只是视觉隐藏：六个列标题按角色仍能找到。
    for (const name of ['器械编号', '资产编号', '名称', '位置', '状态', '更新时间']) {
      await expect(page.getByRole('columnheader', { name })).toHaveCount(1)
    }

    for (const selector of ['.btn:not(.btn-quiet)', '.input', '.pages button', '#app-sidebar nav a']) {
      for (const value of await heights(page, selector)) expect(value, selector).toBeGreaterThanOrEqual(44)
    }
    for (const value of await heights(page, '.seg button')) expect(value).toBeGreaterThanOrEqual(42)
    // 管理员列表页一页一个主按钮：筛选条上的「录入器械」。
    await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  }
})

test('器械列表页（会员）390 宽：无横向滚动、没有主按钮也没有「录入器械」', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await openEquipmentList(page, '/equipment', EQ_MEMBER)
  const [scrollWidth, clientWidth] = await page.evaluate(() =>
    [document.documentElement.scrollWidth, document.documentElement.clientWidth])
  expect(scrollWidth).toBe(clientWidth)
  await expect(page.getByRole('heading', { level: 1, name: '器械与报修' })).toBeVisible()
  await expect(page.locator('.btn-primary:visible')).toHaveCount(0)
  await expect(page.getByRole('link', { name: '录入器械' })).toHaveCount(0)
})

test('器械详情页布局（管理员）1440 / 390 宽：资产卡与键值面板按断点排布、维修记录表触控尺寸', async ({ page }) => {
  await signIn(page, EQ_ADMIN)
  await page.route(EQ_DETAIL_URL, route => route.fulfill({ json: EQ_REPAIRING }))
  await page.route(EQ_MAINTENANCE_URL, route => route.fulfill({ json: { items: EQ_RECORDS, total: 2, page: 1, pageSize: 20 } }))
  // 器械详情页对全部角色都在 /equipment/:id（管理员多渲染维修记录与动作）。
  await page.goto('/equipment/31')
  await expect(page.locator('dl.kv')).toBeVisible()
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
    for (const value of await heights(page, '.btn')) expect(value, '.btn').toBeGreaterThanOrEqual(44)
    await expect(page.locator('dl.kv')).toBeVisible()

    const card = (await page.locator('.asset-card').boundingBox())!
    const sheet = (await page.locator('.sheet.detail').boundingBox())!
    if (width >= 1024) {
      expect(card.width).toBe(320)
      expect(card.height).toBeGreaterThanOrEqual(200)
      expect(sheet.x).toBeGreaterThan(card.x)
      expect(sheet.y).toBe(card.y)
    } else {
      expect(card.width).toBe(sheet.width)
      expect(sheet.y).toBeGreaterThan(card.y)
    }
    // .detail-actions 出现时维修记录请求可能还没返回，先等两条维修行出来再量测。
    await expect(page.locator('.related-block tbody tr')).toHaveCount(2)
    // 维修记录表：行内「完成维修」按钮与行高的触控尺寸；720 起的表格式行高统一 56，容纳时间加小字两行。
    for (const value of await heights(page, '.related-block tbody .btn')) expect(value, '维修表按钮').toBeGreaterThanOrEqual(44)
    for (const value of await heights(page, '.related-block tbody tr')) expect(value, '维修表行').toBeGreaterThanOrEqual(width >= 720 ? 56 : 48)
  }
})

test('器械详情页（管理员）720～1152 宽：折行与值列、维修记录表放进面板且「完成维修」完整可见、动作栏三列等宽', async ({ page }) => {
  await signIn(page, EQ_ADMIN)
  await page.route(EQ_DETAIL_URL, route => route.fulfill({ json: EQ_REPAIRING }))
  await page.route(EQ_MAINTENANCE_URL, route => route.fulfill({ json: { items: EQ_RECORDS, total: 2, page: 1, pageSize: 20 } }))
  await page.goto('/equipment/31')
  await expect(page.locator('dl.kv')).toBeVisible()
  for (const width of [720, 768, 1023, 1024, 1100, 1152]) {
    await page.setViewportSize({ width, height: 768 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    // 维修记录表：720～1151 收窄故障描述列后，表宽不超过面板可见宽，
    // 行内「完成维修」不需要滚动就完整可见（面板右缘也不超出视口）。
    const panel = page.locator('.equipment-maintenance-sheet')
    const panelBox = (await panel.boundingBox())!
    expect(panelBox.x + panelBox.width).toBeLessThanOrEqual(clientWidth + 0.5)
    const [sheetScroll, sheetClient] = await panel.evaluate(el => [el.scrollWidth, el.clientWidth])
    expect(sheetScroll, `${width} 宽表宽`).toBeLessThanOrEqual(sheetClient + 0.5)
    const finish = (await page.locator('.related-block tbody .btn').first().boundingBox())!
    expect(finish.x + finish.width, `${width} 宽完成维修`).toBeLessThanOrEqual(panelBox.x + sheetClient + 0.5)
    if (width >= 1024) {
      // 键值列的值：1024～1151 折成单列后不窄于 160（不再被 160px 的动作栏挤压到竖排）；
      // 1152 起恢复两栏，值列回到改动前的宽度（实测基线 126），验收只要求不窄于改动前。
      const ddFloor = width >= 1152 ? 126 : 160
      for (const value of await page.locator('dl.kv dd').evaluateAll(elements =>
        elements.map(element => element.getBoundingClientRect().width))) {
        expect(value, `${width} 宽 dl.kv dd`).toBeGreaterThanOrEqual(ddFloor)
      }
      const card = (await page.locator('.asset-card').boundingBox())!
      const sheet = (await page.locator('.sheet.detail').boundingBox())!
      if (width >= 1152) {
        // 1152 起恢复共享两栏：键值面板回到资产卡右侧、顶边对齐。
        expect(sheet.x).toBeGreaterThan(card.x)
        expect(sheet.y).toBe(card.y)
      } else {
        // 1024～1151 提前折成单列：键值面板落到资产卡下方。
        expect(sheet.y).toBeGreaterThan(card.y)
        // 动作栏占满整行：三枚按钮同一行三列等宽，说明行依次在按钮下方，不夹在按钮中间。
        const boxes = await page.locator('.detail-actions .btn').evaluateAll(elements =>
          elements.map(element => {
            const box = element.getBoundingClientRect()
            return { top: Math.round(box.top), bottom: Math.round(box.bottom), width: Math.round(box.width) }
          }))
        expect(boxes).toHaveLength(3)
        expect(new Set(boxes.map(box => box.top)).size, `${width} 宽按钮顶缘`).toBe(1)
        expect(new Set(boxes.map(box => box.width)).size, `${width} 宽按钮等宽`).toBe(1)
        // 说明行依次在按钮下方：先确认两条说明都在，再拿每条说明的顶缘与三枚按钮底缘的最大值比较，
        // 说明压在按钮上或缺失都过不了。
        await expect(page.locator('.detail-actions .action-note')).toHaveCount(2)
        const maxButtonBottom = Math.max(...boxes.map(box => box.bottom))
        for (const noteTop of await page.locator('.detail-actions .action-note').evaluateAll(elements =>
          elements.map(element => Math.round(element.getBoundingClientRect().top)))) {
          expect(noteTop, `${width} 宽说明顶缘`).toBeGreaterThanOrEqual(maxButtonBottom)
        }
      }
    }
  }
})

test('器械列表页（管理员）1440 宽：三列同时取合同上限的超长文本只在面板内滚动，「录入器械」与「下一页」留在视口内', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await signIn(page, EQ_ADMIN)
  // 两行都取合同上限：资产编号 50 字、名称与位置各 100 字。
  const longPage = {
    items: [0, 1].map(index => ({
      id: String(31 + index),
      assetCode: 'A'.repeat(50),
      name: '名'.repeat(100),
      location: '位'.repeat(100),
      status: 'available',
      createdAt: EQ_CREATED,
      updatedAt: EQ_CREATED,
    })),
    total: 45, page: 1, pageSize: 20,
  }
  await page.route(EQ_LIST_URL, route => route.fulfill({ json: longPage }))
  await page.goto('/admin/equipment')
  await expect(page.locator('tbody tr')).toHaveCount(2)
  const [scrollWidth, clientWidth] = await page.evaluate(() =>
    [document.documentElement.scrollWidth, document.documentElement.clientWidth])
  expect(scrollWidth).toBe(clientWidth)
  // 三列超长文本被 .cell-clip 截断在 264px 内，表保持面板宽（overflow-x:auto 只是更窄面板时的兜底），
  // 被截断的完整值放进 title。
  const clipped = page.locator('tbody .cell-clip')
  for (const value of await clipped.evaluateAll(elements =>
    elements.map(element => element.getBoundingClientRect().width))) {
    expect(value, '截断列宽').toBeLessThanOrEqual(264)
  }
  // 被截断的完整值放进 title：两行的资产编号 .cell-clip 都带完整的 50 字。
  await expect(page.locator(`tbody .cell-clip[title="${'A'.repeat(50)}"]`)).toHaveCount(2)
  // 筛选条上的「录入器械」与分页的「下一页」都不被超宽的表顶出视口。
  for (const [role, name] of [['link', '录入器械'], ['button', '下一页']] as const) {
    const box = (await page.getByRole(role, { name }).first().boundingBox())!
    expect(box.x, name).toBeGreaterThanOrEqual(0)
    expect(box.x + box.width, name).toBeLessThanOrEqual(clientWidth)
  }
})

test('器械详情页（管理员）390 宽：三枚动作按钮等宽占满列，维修记录卡片没有只含破折号的行', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await signIn(page, EQ_ADMIN)
  await page.route(EQ_DETAIL_URL, route => route.fulfill({ json: EQ_REPAIRING }))
  await page.route(EQ_MAINTENANCE_URL, route => route.fulfill({ json: { items: EQ_RECORDS, total: 2, page: 1, pageSize: 20 } }))
  await page.goto('/equipment/31')
  await expect(page.locator('.detail-actions')).toBeVisible()
  // 三枚动作按钮（报修、完成维修、报废）各占满一整行，彼此等宽对齐。
  const widths = await page.locator('.detail-actions .btn').evaluateAll(elements =>
    elements.map(element => element.getBoundingClientRect().width))
  expect(widths).toHaveLength(3)
  for (const value of widths) expect(value).toBe(widths[0]!)
  // 390 视口减去页面与面板的内边距后内容列约 292px，按钮占满整列。
  expect(widths[0]!).toBeGreaterThanOrEqual(280)
  // .detail-actions 出现时维修记录请求可能还没返回，先等两条维修行出来再量测（模拟数据共两条）。
  await expect(page.locator('.related-block tbody tr')).toHaveCount(2)
  // 未完成记录的完成时间与操作格标记 is-empty 并在卡片式下整行隐藏（offsetParent 为空即不参与布局）。
  expect(await page.locator('td.c-resolved.is-empty, td.c-action.is-empty')
    .evaluateAll(elements => elements.map(element => (element as HTMLElement).offsetParent === null)))
    .toEqual([true, true])
  // 每行维修记录的可见文本都不是只剩一个「—」。
  for (const text of await page.locator('.related-block tbody tr')
    .evaluateAll(elements => elements.map(element => (element as HTMLElement).innerText))) {
    expect(text.trim()).not.toBe('—')
  }
})

test('器械详情页（管理员）待核实态：三枚禁用按钮指向同一条非空说明，页面上没有空的 .action-note', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await signIn(page, EQ_ADMIN)
  await page.route(EQ_DETAIL_URL, route => route.fulfill({ json: { ...EQ_REPAIRING, status: 'available' } }))
  await page.route(EQ_MAINTENANCE_URL, route => route.fulfill({ json: { items: EQ_RECORDS, total: 2, page: 1, pageSize: 20 } }))
  await page.route(/\/api\/equipment\/\d+\/retire$/, route =>
    route.fulfill({ status: 503, json: eqErrorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') }))
  await page.goto('/equipment/31')
  // 可用器械：点「报废」并确认后，接口按结果未知返回，页面进入待核实态。
  const retire = page.getByRole('button', { name: '报废', exact: true })
  await expect(retire).toBeEnabled()
  await retire.click()
  await page.getByRole('button', { name: '确认报废' }).click()
  await expect(page.locator('.notice--warn')).toBeVisible()
  // 待核实期间「修改资料」由链接换成禁用按钮：三枚禁用按钮按「修改资料」「报修」「报废」的顺序各取一枚。
  const edit = page.getByRole('button', { name: '修改资料', exact: true })
  const report = page.getByRole('button', { name: '报修', exact: true })
  await expect(edit).toBeDisabled()
  await expect(report).toBeDisabled()
  await expect(retire).toBeDisabled()
  // 三枚禁用按钮都引用同一条说明，说明有实际文字。
  expect(await edit.getAttribute('aria-describedby')).toBe('equipment-actions-note')
  expect(await report.getAttribute('aria-describedby')).toBe('equipment-actions-note')
  expect(await retire.getAttribute('aria-describedby')).toBe('equipment-actions-note')
  await expect(page.locator('#equipment-actions-note')).toBeVisible()
  await expect(page.locator('#equipment-actions-note').innerText().then(text => text.trim())).not.toBe('')
  // 任何状态下都不渲染空说明：页面里每一处 .action-note 都有文字。
  expect(await page.locator('.action-note')
    .evaluateAll(elements => elements.every(element => (element as HTMLElement).innerText.trim() !== ''))).toBe(true)
})

test('器械详情页（会员）1440 / 390 宽：只有「报修」一个按钮且是主按钮，没有维修记录节', async ({ page }) => {
  await signIn(page, EQ_MEMBER)
  await page.route(EQ_DETAIL_URL, route => route.fulfill({ json: { ...EQ_REPAIRING, status: 'available' } }))
  await page.goto('/equipment/31')
  await expect(page.locator('dl.kv')).toBeVisible()
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await expect(page.locator('#main-content button')).toHaveCount(1)
    await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
    await expect(page.locator('.detail-actions .btn')).toHaveCount(1)
    await expect(page.getByText('维修记录')).toHaveCount(0)
  }
})

test('器械详情页（维修中，管理员）：报修与报废禁用、禁用说明对键值面板对比度达标、徽章对比浅深主题', async ({ page }) => {
  await signIn(page, EQ_ADMIN)
  await page.route(EQ_DETAIL_URL, route => route.fulfill({ json: EQ_REPAIRING }))
  await page.route(EQ_MAINTENANCE_URL, route => route.fulfill({ json: { items: EQ_RECORDS, total: 2, page: 1, pageSize: 20 } }))
  await page.goto('/equipment/31')
  await expect(page.getByRole('button', { name: '报修', exact: true })).toBeDisabled()
  await expect(page.getByRole('button', { name: '报废', exact: true })).toBeDisabled()
  await expect(page.getByText('维修中：这件器械已有未完成的维修，完成后再报修。')).toBeVisible()
  await expect(page.getByText('器械有未完成的维修，先完成维修再报废。')).toBeVisible()

  // 禁用说明与键值面板里的状态徽章都画在键值面板（.sheet.detail）上：两个主题各量一次。
  // 卡片头部的徽章画在深色栏（on-dark）上，不在此处量。
  const checkContrast = async (theme: string) => {
    expect(await contrast(page, '.action-note', '.sheet.detail'), `${theme}：.action-note`).toBeGreaterThanOrEqual(4.5)
    expect(await contrast(page, 'dl.kv .badge-warn', '.sheet.detail'), `${theme}：.badge-warn`).toBeGreaterThanOrEqual(4.5)
  }
  await checkContrast('浅色')
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  await checkContrast('深色')
  await page.evaluate(() => { delete document.documentElement.dataset.theme })
})

test('器械建档页布局 1440 / 390 宽：三字段上下排布、错误行与提示条、浅深主题对比度', async ({ page }) => {
  await signIn(page, EQ_ADMIN)
  // 第一次提交被 422 拒绝（名称字段错误），之后的提交结果未知（器械核对走列表 keyword 查询，查不到）。
  let reject = true
  await page.route(EQ_LIST_URL, route => {
    if (route.request().method() !== 'POST') {
      const keyword = new URL(route.request().url()).searchParams.get('keyword')
      return route.fulfill({ json: keyword ? { items: [], total: 0, page: 1, pageSize: 100 } : EQ_PAGE })
    }
    return reject
      ? route.fulfill({ status: 422, json: eqErrorPayload('请求字段格式不正确', 'continue', 'ValidationError', ['name']) })
      : route.fulfill({ status: 503, json: eqErrorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
  })
  await page.goto('/admin/equipment/new')
  await expect(page.locator('#equipment-asset-code')).toBeVisible()

  const checkLayout = async (width: number) => {
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
    expect(await heights(page, '.form .input')).toEqual([44, 44, 44])
    // 三个上下排布的字段；每个字段内按「标签 → 帮助 → 输入」，左缘对齐。
    const fields = page.locator('.field')
    await expect(fields).toHaveCount(3)
    const boxes = await fields.evaluateAll(elements => elements.map(element => (element as HTMLElement).getBoundingClientRect().toJSON()))
    expect(boxes[0]!.bottom).toBeLessThanOrEqual(boxes[1]!.top)
    expect(boxes[1]!.bottom).toBeLessThanOrEqual(boxes[2]!.top)
    for (const field of [fields.nth(0), fields.nth(1), fields.nth(2)]) {
      const label = (await field.locator('.field__label').boundingBox())!
      const input = (await field.locator('.input').boundingBox())!
      const hint = await field.locator('.field__hint').count() ? await field.locator('.field__hint').boundingBox() : null
      expect(label.y + label.height).toBeLessThanOrEqual(hint ? hint.y : input.y)
      if (hint) expect(hint.y + hint.height).toBeLessThanOrEqual(input.y)
      expect(label.x).toBe(input.x)
    }
    if (width < 720) expect((await heights(page, '.back'))[0]).toBeGreaterThanOrEqual(44)
  }
  const checkContrast = async (pairs: ReadonlyArray<[string, string]>, theme: string) => {
    for (const [foreground, background] of pairs) {
      expect(await contrast(page, foreground, background), `${theme}：${foreground} 对 ${background}`).toBeGreaterThanOrEqual(4.5)
    }
  }
  const basePairs: ReadonlyArray<[string, string]> = [
    ['.field__label', '.sheet.form'], ['.form__legend', '.sheet.form'], ['.footnote', '.sheet.form'], ['.back', 'body'],
  ]
  const setTheme = (theme: 'light' | 'dark') => page.evaluate(value => {
    if (value === 'dark') document.documentElement.dataset.theme = 'dark'
    else delete document.documentElement.dataset.theme
  }, theme)

  await page.locator('#equipment-asset-code').fill('EQ-101')
  await page.locator('#equipment-name').fill('划船机')
  await page.locator('#equipment-location').fill('一楼有氧区')
  await page.getByRole('button', { name: '录入器械', exact: true }).click()
  await expect(page.locator('#equipment-name-error')).toBeVisible()
  await expect(page.locator('#equipment-name')).toHaveCSS('border-top-width', '2px')
  await expect(page.locator('#equipment-name-error')).toHaveAttribute('role', 'alert')
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await checkLayout(width)
  }
  const errorPairs: ReadonlyArray<[string, string]> = [...basePairs, ['.field__hint', '.sheet.form'], ['.field__error', '.sheet.form']]
  await checkContrast(errorPairs, '浅色')
  await setTheme('dark')
  await checkContrast(errorPairs, '深色')
  await setTheme('light')

  // 待核实面板：提示条与输入框同宽，浅深主题对比度对提示条自己的底色量。
  reject = false
  await page.getByRole('button', { name: '录入器械', exact: true }).click()
  await expect(page.locator('.notice--warn')).toBeVisible()
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await checkLayout(width)
    const notice = (await page.locator('.sheet.form .notice').boundingBox())!
    const input = (await page.locator('#equipment-name').boundingBox())!
    expect(Math.abs(notice.width - input.width)).toBeLessThan(1)
    expect(notice.y + notice.height).toBeLessThanOrEqual(input.y)
  }
  const pendingPairs: ReadonlyArray<[string, string]> = [...basePairs, ['.field__hint', '.sheet.form'], ['.notice--warn', '.notice--warn']]
  await checkContrast(pendingPairs, '浅色')
  await setTheme('dark')
  await checkContrast(pendingPairs, '深色')
  await setTheme('light')
})

test('器械报修页（会员）1440 / 1024 / 390 宽：多行输入高度、一个主按钮、字段顺序、器械条与表单同宽、错误态、说明态面板同宽', async ({ page }) => {
  await signIn(page, EQ_MEMBER)
  await page.route(EQ_DETAIL_URL, route => route.fulfill({ json: { ...EQ_REPAIRING, status: 'available' } }))
  await page.route(/\/api\/equipment\/\d+\/faults$/, route => route.fulfill({ status: 422, json: eqErrorPayload('描述包含不允许的字符', 'continue', 'ValidationError', ['description']) }))
  await page.goto('/equipment/31/fault-report')
  await expect(page.getByRole('region', { name: '报修对象' })).toBeVisible()
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
    expect((await heights(page, '.input--area'))[0]).toBeGreaterThanOrEqual(44)
    const field = page.locator('.field')
    await expect(field).toHaveCount(1)
    const label = (await field.locator('.field__label').boundingBox())!
    const hint = (await field.locator('.field__hint').boundingBox())!
    const input = (await field.locator('.input--area').boundingBox())!
    expect(label.y + label.height).toBeLessThanOrEqual(hint.y)
    expect(hint.y + hint.height).toBeLessThanOrEqual(input.y)
    expect(label.x).toBe(input.x)
    // 同一列的块同宽：顶部的报修对象条与表单同宽（桌面两档都是共享 .form 的 640 上限）。
    const target = (await page.locator('.fault-target').boundingBox())!
    const form = (await page.locator('.form').boundingBox())!
    expect(Math.round(target.width), `${width} 宽器械条`).toBe(Math.round(form.width))
    if (width < 720) expect((await heights(page, '.back'))[0]).toBeGreaterThanOrEqual(44)
  }
  // 错误态：空描述提交只提示必填，字段下说明带 role=alert，输入描边加粗。
  await page.getByRole('button', { name: '提交报修', exact: true }).click()
  await expect(page.locator('#equipment-description-error')).toHaveText('请填写故障描述。')
  await expect(page.locator('#equipment-description-error')).toHaveAttribute('role', 'alert')
  await expect(page.locator('#equipment-description')).toHaveCSS('border-top-width', '2px')
  await expect(page.locator('#equipment-description-error')).toBeVisible()
  // 说明态：维修中的器械不能报修，表单换成状态说明卡；route 拦截在 reload 后仍生效，
  // 状态卡与顶部的报修对象条同宽（桌面两档都是页面限宽 640 的结果）。
  await page.route(EQ_DETAIL_URL, route => route.fulfill({ json: { ...EQ_REPAIRING, status: 'maintenance' } }))
  await page.reload()
  await expect(page.locator('.fault-page > .state')).toBeVisible()
  for (const width of [1440, 1024]) {
    await page.setViewportSize({ width, height: 900 })
    const state = (await page.locator('.fault-page > .state').boundingBox())!
    const target = (await page.locator('.fault-target').boundingBox())!
    expect(Math.round(state.width), `${width} 宽说明态面板`).toBe(Math.round(target.width))
  }
})

// ============================================================================
// 课表页与课次详情页的核对项（课表单元新增）。
// ============================================================================
const MEMBER = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const COACH = { accountId: '3', role: 'coach', memberId: null, coachId: '13' }
// 课表列表：/api/sessions 后不带编号；详情：/api/sessions/ 后跟数字编号。两者互不匹配。
const SESSION_LIST_URL = /\/api\/sessions(\?|$)/
const SESSION_DETAIL_URL = /\/api\/sessions\/\d+$/
// 课次日期放在 2099 年：会员只看未开始的课次，过去的日期与页面含义矛盾。
const SESSION_START = '2099-01-05T02:00:00Z'
const SESSION_END = '2099-01-05T03:00:00Z'
const SESSION_STAMP = '2026-11-21T06:30:00Z'
const LONG_COURSE_NAME = '针对久坐人群的体态评估与功能性训练课程安排与跟进服务'

/** 一条课次记录，形状按合同 SessionView；字段可覆盖。 */
function sessionRecord(overrides: Record<string, unknown> = {}) {
  return {
    id: '9001',
    course: { id: '21', name: '体态评估体验课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: SESSION_STAMP, updatedAt: SESSION_STAMP },
    coach: { id: '13', name: '李教练', isActive: true, createdAt: SESSION_STAMP, updatedAt: SESSION_STAMP },
    room: { id: '4', name: '私教室 B', location: '2 层东区', isActive: true, createdAt: SESSION_STAMP, updatedAt: SESSION_STAMP },
    courseName: '体态评估体验课',
    kind: 'private',
    durationMinutes: 60,
    startsAt: SESSION_START,
    endsAt: SESSION_END,
    capacity: 1,
    occupiedCount: 0,
    availableCount: 1,
    status: 'scheduled',
    createdAt: SESSION_STAMP,
    updatedAt: SESSION_STAMP,
    ...overrides,
  }
}

// 20 条正好一页：一条课名很长、一条教练名 20 个字、一条场地名很长、一条余位为 0。
const SESSION_ROWS = Array.from({ length: 20 }, (_, index) => sessionRecord({
  id: String(9001 + index),
  ...(index === 1 ? { courseName: `${LONG_COURSE_NAME}体态评估` } : {}),
  ...(index === 2 ? { coach: { id: '5', name: '王教练'.padEnd(20, '姆'), isActive: true, createdAt: SESSION_STAMP, updatedAt: SESSION_STAMP } } : {}),
  ...(index === 3 ? { room: { id: '4', name: '私教室 B（2 层东侧靠窗位置）', location: '2 层东区', isActive: true, createdAt: SESSION_STAMP, updatedAt: SESSION_STAMP } } : {}),
  ...(index === 4 ? { availableCount: 0 } : {}),
}))
// 教练课表的数据要覆盖三种状态徽标（会员页按可见范围只出现未开始的课次）。
const COACH_ROWS = SESSION_ROWS.map((row, index) => index === 5 ? { ...row, status: 'completed', occupiedCount: 1, availableCount: 0 } : index === 6 ? { ...row, status: 'cancelled' } : row)

/** 课表页：按角色登录、拦截列表接口、进入页面并等记录出现。 */
async function openSchedule(page: Page, actor: typeof MEMBER | typeof COACH, path: string, items: unknown[] = SESSION_ROWS): Promise<void> {
  await signIn(page, actor)
  await page.route(SESSION_LIST_URL, route => route.fulfill({ json: { items, total: items.length, page: 1, pageSize: 20 } }))
  await page.goto(path)
  await expect(page.locator('tbody tr')).toHaveCount(items.length)
}

/** 课次详情页：拦截详情接口后进入页面并等键值面板出现。 */
async function openSessionDetail(page: Page): Promise<void> {
  await signIn(page, MEMBER)
  await page.route(SESSION_DETAIL_URL, route => route.fulfill({ json: sessionRecord() }))
  await page.goto('/sessions/9001')
  await expect(page.locator('dl.kv')).toBeVisible()
}

/** 元素的 scrollWidth 与 clientWidth（CSS 像素），核对容器自身没有横向溢出。 */
async function overflowPair(page: Page, selector: string): Promise<[number, number]> {
  return page.locator(selector).first().evaluate(element =>
    [element.scrollWidth, element.clientWidth] as [number, number])
}

// 课表页布局核对在 4 个宽度下循环；900 落在 720～1023 的平板档（侧栏收起、表格仍是表格）。
for (const [width, height] of [[1440, 900], [1024, 768], [900, 700], [390, 844]] as const) {
  test(`课表页（会员）布局 ${width} 宽：无横向滚动、一页一个 h1、没有主按钮、行高与触控尺寸`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await openSchedule(page, MEMBER, '/sessions')
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth).toBe(clientWidth)
    // 表格所在的 .sheet 自身不横向溢出：长名称在单元格内折行而不是撑破表格。
    const [sheetScroll, sheetClient] = await overflowPair(page, '.sheet')
    expect(sheetScroll).toBe(sheetClient)
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.locator('.btn-primary:visible')).toHaveCount(0)

    const rows = await heights(page, 'tbody tr')
    expect(rows).toHaveLength(20)
    // 会员课表整行可点：行是手形光标（教练课表的行在下一个用例核对为默认光标）。
    expect(await page.evaluate(() => getComputedStyle(document.querySelector('.session-table tbody tr')!).cursor), `${width} 宽`).toBe('pointer')
    if (width >= 720) {
      // 数据里 index 1～3 是长课名、长教练名与长场地名：固定列宽下它们折行变高，
      // 折行由「课表长名称」用例单独核对，这里只断言短名称行恰好 48px。
      const shortRows = rows.filter((_, index) => ![1, 2, 3].includes(index))
      expect(shortRows).toEqual(shortRows.map(() => 48))
      expect(await heights(page, 'thead th')).toEqual([40, 40, 40, 40, 40, 40])
    } else {
      for (const row of rows) expect(row).toBeGreaterThanOrEqual(48)
      await expect(page.locator('thead')).toBeHidden()
      // 表头只是视觉隐藏：读屏软件仍能按六个列名读值。
      for (const name of ['时间', '课程', '教练', '场地', '余位', '状态']) {
        await expect(page.getByRole('columnheader', { name })).toHaveCount(1)
      }
    }
    for (const selector of ['.btn:not(.btn-quiet)', '.input', '.select', '.pages button', '#app-sidebar nav a']) {
      for (const value of await heights(page, selector)) expect(value, selector).toBeGreaterThanOrEqual(44)
    }
    if (width >= 1024) {
      await expect(page.locator('#menu-button')).toBeHidden()
    } else {
      await expect(page.locator('#menu-button')).toBeVisible()
      await expect(page.locator('#app-sidebar')).toBeHidden()
    }
  })

  test(`课表页（教练）布局 ${width} 宽：无横向滚动、一页一个 h1、没有主按钮、行高与触控尺寸`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await openSchedule(page, COACH, '/coach/sessions', COACH_ROWS)
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth).toBe(clientWidth)
    const [sheetScroll, sheetClient] = await overflowPair(page, '.sheet')
    expect(sheetScroll).toBe(sheetClient)
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.locator('.btn-primary:visible')).toHaveCount(0)
    // 教练课表的状态分段也是可点控件，分段项 ≥ 42px（含 1px 外框）。
    for (const value of await heights(page, '.seg button')) expect(value).toBeGreaterThanOrEqual(42)
    // 教练课表的行不可点：默认光标（共享规则四之下不再需要局部覆盖）。
    expect(await page.evaluate(() => getComputedStyle(document.querySelector('.session-table tbody tr')!).cursor), `${width} 宽`).toBe('auto')
    // 窄屏下按列名仍能读到全部五列；「清除筛选」这类次要按钮要达到触控尺寸。
    if (width < 720) {
      for (const name of ['时间', '课程', '场地', '名额', '状态']) {
        await expect(page.getByRole('columnheader', { name })).toHaveCount(1)
      }
      for (const value of await heights(page, '.btn-quiet')) expect(value).toBeGreaterThanOrEqual(44)
    }
  })
}

test('课次详情页布局 1440 / 1024 / 900 / 390 宽：无横向滚动、一页一个 h1、会员预约主按钮唯一、两栏 0.618 : 1 且窄屏单列标识区在上', async ({ page }) => {
  await openSessionDetail(page)
  for (const width of [1440, 1024, 900, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    // 标识区与字段区的排布：≥1024 两栏并排（1440 另量列宽比 0.618 : 1，容差约 1%），<1024 单列且标识区在字段表上方。
    const [identityBox, kvBox] = await page.locator('.session-identity, dl.kv').evaluateAll(elements =>
      elements.map(element => (element as HTMLElement).getBoundingClientRect()))
    if (width >= 1024) {
      expect(Math.abs(identityBox.top - kvBox.top), `${width} 宽两栏并排`).toBeLessThan(1)
      if (width === 1440) {
        expect(identityBox.width / kvBox.width, '标识区与字段区的列宽比').toBeCloseTo(0.618, 2)
      }
    } else {
      expect(identityBox.bottom, `${width} 宽标识区在字段表上方`).toBeLessThanOrEqual(kvBox.top)
    }
    await expect(page.locator('h1')).toHaveCount(1)
    // 会员对未开始的已排课课次有唯一的预约主按钮（预约单元接入的动作区）。
    await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
    for (const value of await heights(page, '.booking-panel .btn-primary')) expect(value, `${width} 宽预约主按钮`).toBeGreaterThanOrEqual(44)
    // 窄屏返回链接补足到 44px 触控尺寸。
    if (width < 720) expect((await heights(page, '.back'))[0]).toBeGreaterThanOrEqual(44)
    // <1024 宽键值面板只有一列：dd 的上边沿互不并排（存在多行）。
    if (width < 1024) {
      const tops = await edges(page, '.kv dd', 'top')
      expect(new Set(tops).size).toBe(tops.length)
    }
    // 键值面板的每个值都不超出所在 .sheet 的右边界。
    const sheetBox = (await page.locator('.sheet.detail').boundingBox())!
    for (const box of await page.locator('.kv dd').evaluateAll(elements =>
      elements.map(element => (element as HTMLElement).getBoundingClientRect()))) {
      expect(box.right, `${width} 宽`).toBeLessThanOrEqual(sheetBox.x + sheetBox.width)
    }
  }
})

test('课表筛选条：日期输入有可见标签且限宽 320px，390 宽折行不横向滚动，按钮与分段项的触控尺寸达标', async ({ page }) => {
  await openSchedule(page, MEMBER, '/sessions')
  // 桌面档：每个输入都能按标签定位（标签可见，不是 aria-label），宽度限在 320px。
  for (const width of [1440, 1024]) {
    await page.setViewportSize({ width, height: 900 })
    await expect(page.getByLabel('开始日期')).toBeVisible()
    await expect(page.getByLabel('结束日期')).toBeVisible()
    for (const value of await page.locator('.session-filters .input').evaluateAll(elements =>
      elements.map(element => (element as HTMLElement).getBoundingClientRect().width))) {
      expect(value, `${width} 宽`).toBeLessThanOrEqual(320)
    }
  }
  // 390 宽：筛选条自身不横向溢出、所有按钮高 ≥ 44。
  await page.setViewportSize({ width: 390, height: 844 })
  const [filterScroll, filterClient] = await overflowPair(page, '.session-filters')
  expect(filterScroll).toBe(filterClient)
  for (const value of await heights(page, '.session-filters .btn')) expect(value).toBeGreaterThanOrEqual(44)
})

test('课表教练标签与教练列按钮：标签、移除按钮与教练名按钮不低于 44px，宽屏下与同行控件底对齐', async ({ page }) => {
  for (const width of [1280, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await openSchedule(page, MEMBER, '/sessions')
    // 会员课表教练列的文字按钮是可点控件：触控尺寸不低于 44px（行高 48px 放得下）。
    for (const value of await heights(page, 'tbody .session-coach-button')) expect(value, `${width} 宽教练名按钮`).toBeGreaterThanOrEqual(44)
    // 点教练名让筛选条出现可移除标签：标签与标签上的移除按钮同样不低于 44px。
    await page.locator('tbody .session-coach-button').first().click()
    await expect(page.locator('.session-coach-tag')).toBeVisible()
    for (const value of await heights(page, '.session-coach-tag')) expect(value, `${width} 宽教练标签`).toBeGreaterThanOrEqual(44)
    for (const value of await heights(page, '.session-coach-tag__remove')) expect(value, `${width} 宽移除按钮`).toBeGreaterThanOrEqual(44)
    // ≥720 宽筛选条按 align-items: end 底对齐：标签与同一行的控件下边缘对齐。会员筛选条一行约需 1000px 内容宽：
    // 1280 宽全部放进一行，对齐对象是日期输入；1024 宽本来就折成两行（标签加宽 12px 之前也折），
    // 标签与「查询」按钮同在第二行，对齐对象换成它。390 宽字段折行成通栏，不适用这条。
    if (width >= 720) {
      const bottoms = await page.evaluate(() => {
        const bottom = (selector: string) => document.querySelector(selector)!.getBoundingClientRect().bottom
        return { tag: bottom('.session-coach-tag'), input: bottom('.session-filters .input'), query: bottom('.session-filters .btns .btn-secondary') }
      })
      const offset = Math.min(Math.abs(bottoms.tag - bottoms.input), Math.abs(bottoms.tag - bottoms.query))
      expect(offset, `${width} 宽标签与同行控件底对齐`).toBeLessThanOrEqual(1)
    }
  }
})

test('课表长名称：课程名在单元格内折行，状态徽标不被挤出；聚焦课程名时整行画 2px 内侧焦点环', async ({ page }) => {
  for (const width of [1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await openSchedule(page, MEMBER, '/sessions')
    // 长课名所在的单元格没有横向溢出（文字在格内折行）。
    const longCell = page.locator('tbody tr', { hasText: LONG_COURSE_NAME }).locator('td.c-name')
    await expect(longCell).toBeVisible()
    const [cellScroll, cellClient] = await longCell.evaluate(element =>
      [element.scrollWidth, element.clientWidth] as [number, number])
    expect(cellScroll, `${width} 宽`).toBe(cellClient)
    // 同行的徽标仍在行的右边界内，且没有被压缩到比文字窄。
    const row = page.locator('tbody tr', { hasText: LONG_COURSE_NAME })
    const rowBox = (await row.boundingBox())!
    const badgeBox = (await row.locator('.badge').boundingBox())!
    expect(badgeBox.x + badgeBox.width, `${width} 宽`).toBeLessThanOrEqual(rowBox.x + rowBox.width)
    const badgeTextWidth = await row.locator('.badge').evaluate(element => {
      const range = document.createRange()
      range.selectNodeContents(element)
      return range.getBoundingClientRect().width
    })
    expect(badgeBox.width, `${width} 宽`).toBeGreaterThanOrEqual(badgeTextWidth)
  }
  // 会员页把焦点放到课程名链接上：整行画 2px 内侧焦点环（outline-offset 为 -2px）。此时视口仍是
  // 上面循环留下的 390 宽。行自身背景透明，环色对表格面板（.sheet）的底色 ≥ 3:1。
  await openSchedule(page, MEMBER, '/sessions')
  await page.locator('tbody tr .name').first().focus()
  const focusOutline = await outline(page, 'tbody tr')
  expect(focusOutline[0]).toBe('solid')
  expect(focusOutline[1]).toBe('2px')
  expect(await page.locator('tbody tr').first().evaluate(element =>
    parseFloat(getComputedStyle(element).outlineOffset))).toBe(-2)
  expect(await outlineContrastAgainst(page, 'tbody tr', '.sheet')).toBeGreaterThanOrEqual(3)
})

test('课表页对比度：浅色与深色主题下正文、三种状态徽标、筛选说明与按钮配对达到 4.5:1', async ({ page }) => {
  // 本单元页面没有主按钮，不复用文件顶部的 CONTRAST_PAIRS（它含 .btn-primary 与侧栏配对）。
  // 按钮有 .12s 的颜色过渡：减少动效下过渡关闭，量到的才是稳定色。
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const listPairs: ReadonlyArray<[foreground: string, background: string]> = [
    ['tbody tr td.c-name', '.sheet'],
    ['tbody tr td.c-time', '.sheet'],
    ['tbody tr td.c-room', '.sheet'],
    ['tbody tr .badge-ok', '.sheet'],
    ['tbody tr .badge-muted', '.sheet'],
    ['.btn-secondary', '.btn-secondary'],
    ['.footnote', 'body'],
  ]
  // .session-scope 只在教练课表渲染（记分牌与筛选条之间的独立段落），且自身没有背景：底色就是页面背景。
  const coachOnly: ReadonlyArray<[foreground: string, background: string]> = [
    ['tbody tr .badge-off', '.sheet'],
    ['.session-scope', 'body'],
  ]
  const detailPairs: ReadonlyArray<[foreground: string, background: string]> = [
    ['dl.kv dt', '.sheet.detail'],
    ['dl.kv dd', '.sheet.detail'],
    // 状态徽标随标识区移出了键值面板；.badge-ok 自身无背景，底色仍是详情纸面。
    ['.session-identity__meta .badge-ok', '.sheet.detail'],
    ['.session-identity__name', '.sheet.detail'],
    ['.session-identity__meta .num', '.sheet.detail'],
    ['.session-identity__id', '.sheet.detail'],
    ['.back', 'body'],
    ['.footnote', 'body'],
  ]

  // 会员课表。
  await openSchedule(page, MEMBER, '/sessions')
  for (const [foreground, background] of listPairs) {
    expect(await contrast(page, foreground, background), `会员课表浅色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  for (const [foreground, background] of listPairs) {
    expect(await contrast(page, foreground, background), `会员课表深色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }

  // 教练筛选标签只在带 coachId 的会员课表出现（默认数据 20 条的教练编号都是 13），
  // 它自带背景色，单独打开一页量这一对。
  await openSchedule(page, MEMBER, '/sessions?coachId=13')
  await expect(page.locator('.session-coach-tag')).toBeVisible()
  expect(await contrast(page, '.session-coach-tag', '.session-coach-tag')).toBeGreaterThanOrEqual(4.5)
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  expect(await contrast(page, '.session-coach-tag', '.session-coach-tag')).toBeGreaterThanOrEqual(4.5)

  // 教练课表（三种状态徽标都在）。
  await openSchedule(page, COACH, '/coach/sessions', COACH_ROWS)
  for (const [foreground, background] of [...listPairs, ...coachOnly]) {
    expect(await contrast(page, foreground, background), `教练课表浅色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  for (const [foreground, background] of [...listPairs, ...coachOnly]) {
    expect(await contrast(page, foreground, background), `教练课表深色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }

  // 课次详情页。
  await openSessionDetail(page)
  for (const [foreground, background] of detailPairs) {
    expect(await contrast(page, foreground, background), `详情页浅色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  for (const [foreground, background] of detailPairs) {
    expect(await contrast(page, foreground, background), `详情页深色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }
})

// ===== 课程管理页（/admin/courses，仅管理员）=====

const COURSE_ADMIN = { accountId: '1', role: 'admin', memberId: null, coachId: null }
const COURSE_CREATED = '2026-10-19T02:00:00Z'
// 形状按合同 CourseView；20 条正好一页，最后一条是已归档的长名称模板。
const COURSES = Array.from({ length: 20 }, (_, index) => ({
  id: String(7 + index),
  name: index === 19 ? '超长名称的私教课程模板用于验证窄屏下的折行与裁切表现体态纠正' : `课程模板${index}`,
  description: null,
  kind: 'private',
  durationMinutes: 60,
  isActive: index !== 19,
  createdAt: COURSE_CREATED,
  updatedAt: COURSE_CREATED,
}))
const COURSE_PAGE = { items: COURSES, total: 20, page: 1, pageSize: 20 }
const COURSE_LIST_URL = /\/api\/courses(\?|$)/
const COURSE_DETAIL_URL = /\/api\/courses\/\d+$/
const COURSE_ACTIVE_URL = /\/api\/courses\/\d+\/active$/
const ARCHIVED_COURSE = COURSES[19]!
// 课程详情面板（.sheet 底）上的键值、徽标、次按钮与提示条，加新建面板的表单文字。
// 这些配对散落在详情、待核实与新建三个互斥的页面状态里，无法同屏，按当前真实存在的元素量测。
const COURSE_CONTRAST_PAIRS: ReadonlyArray<[foreground: string, background: string]> = [
  ['.course-panel .kv dt', '.course-panel'],
  ['.course-panel .kv dd', '.course-panel'],
  ['.course-panel .badge-ok', '.course-panel'],
  ['.course-panel .badge-muted', '.course-panel'],
  ['.course-panel .btn-secondary', '.course-panel .btn-secondary'],
  ['.course-panel .notice--ok', '.course-panel .notice--ok'],
  ['.course-panel .notice--warn', '.course-panel .notice--warn'],
  ['.course-create .field__hint', '.course-create'],
  ['.course-create .field__error', '.course-create'],
  ['.course-create .notice--err', '.course-create .notice--err'],
]

/** 进入课程管理页：登录管理员、拦截列表接口（20 条正好一页）。 */
async function openCourses(page: Page): Promise<void> {
  await signIn(page, COURSE_ADMIN)
  await page.route(COURSE_LIST_URL, route => route.fulfill({ json: COURSE_PAGE }))
  await page.goto('/admin/courses')
  await expect(page.locator('tbody tr')).toHaveCount(20)
}

/** 打开最后一条已归档模板的详情面板。 */
async function openArchivedDetail(page: Page): Promise<void> {
  await openCourses(page)
  await page.route(COURSE_DETAIL_URL, route => route.fulfill({ json: ARCHIVED_COURSE }))
  await page.locator('tbody tr').nth(19).click()
  await expect(page.locator('.course-panel')).toBeVisible()
}

/** 量测配对里当前真实存在的元素：一个页面状态只呈现其中几对，不在状态里的跳过。 */
async function measurePresentContrast(page: Page, theme: string): Promise<void> {
  for (const [foreground, background] of COURSE_CONTRAST_PAIRS) {
    if (!await page.locator(foreground).first().isVisible().catch(() => false)) continue
    expect(await contrast(page, foreground, background), `${theme}：${foreground} 对 ${background}`).toBeGreaterThanOrEqual(4.5)
  }
}

/** 对比度测试的全流程：详情面板（徽标、键值、次按钮）→ 恢复成功的提示条 → 归档结果未知的待核实提示条 → 新建面板的帮助、行内错误与表单级错误。 */
async function runContrastStages(page: Page, theme: string): Promise<void> {
  // 已归档模板的详情：徽标是 badge-muted，动作行是「恢复模板」主按钮加次按钮。
  await openArchivedDetail(page)
  // 深色主题在导航完成之后设置（照深色主题用例的写法），之后的量测都在深色令牌下进行。
  if (theme !== '浅色') await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  await expect(page.locator('.course-panel .badge-muted')).toBeVisible()
  await measurePresentContrast(page, theme)

  // 恢复成功：详情面板顶部出现成功提示条，模板状态翻成启用。
  await page.route(COURSE_ACTIVE_URL, route => route.fulfill({ json: { ...ARCHIVED_COURSE, isActive: true } }))
  await page.locator('.course-panel').getByRole('button', { name: '恢复模板', exact: true }).click()
  await page.locator('dialog').getByRole('button', { name: '确认恢复', exact: true }).click()
  await expect(page.locator('.course-panel .notice--ok')).toBeVisible()
  await measurePresentContrast(page, theme)

  // 归档返回 503 verify：核实查到的还是启用状态（没归档成），停在待核实，出现警告提示条。
  await page.route(COURSE_DETAIL_URL, route => route.fulfill({ json: { ...ARCHIVED_COURSE, isActive: true } }))
  await page.route(COURSE_ACTIVE_URL, route => route.fulfill({ status: 503, json: errorPayload('服务暂时不可用，请联系维护人员检查。', 'verify', 'OutcomeUnknownError') }))
  await page.locator('.course-panel').getByRole('button', { name: '归档模板', exact: true }).click()
  await page.locator('dialog').getByRole('button', { name: '确认归档', exact: true }).click()
  await expect(page.locator('.course-panel .notice--warn')).toBeVisible()
  await measurePresentContrast(page, theme)
  await page.locator('.course-panel').getByRole('button', { name: '收起', exact: true }).click()
  await expect(page.locator('.course-panel')).toHaveCount(0)

  // 新建面板的初始状态：帮助文字可见，没有错误。
  await page.getByRole('button', { name: '新建模板', exact: true }).click()
  await expect(page.locator('form.course-create')).toBeVisible()
  await expect(page.locator('.course-create .field__hint').first()).toBeVisible()
  await measurePresentContrast(page, theme)

  // 提交一次带字段说明的 422：行内错误说明出现（帮助让位），不发第二次就量不到表单级提示条，两步分开。
  const rejectWithField = { done: false }
  await page.route(COURSE_LIST_URL, async route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: COURSE_PAGE })
    if (!rejectWithField.done) {
      rejectWithField.done = true
      return route.fulfill({ status: 422, json: errorPayload('默认时长须为 1 至 150 的整数分钟', 'continue', 'ValidationError', ['durationMinutes']) })
    }
    return route.fulfill({ status: 422, json: errorPayload('课程模板无法保存，请稍后再试。', 'continue', 'ValidationError') })
  })
  await page.getByRole('textbox', { name: '课程名称', exact: true }).fill('对比度用例')
  await page.getByRole('spinbutton', { name: '默认时长', exact: true }).fill('60')
  await page.locator('form.course-create').getByRole('button', { name: '创建模板', exact: true }).click()
  await expect(page.locator('.course-create .field__error')).toBeVisible()
  await measurePresentContrast(page, theme)

  // 再提交一次不带字段说明的 422：错误换到表单顶部的提示条。
  await page.locator('form.course-create').getByRole('button', { name: '创建模板', exact: true }).click()
  await expect(page.locator('.course-create .notice--err')).toBeVisible()
  await measurePresentContrast(page, theme)
  // 提示条与输入框同宽（都在卡片的内边距里），不会被动作按钮挤窄。
  const notice = (await page.locator('.course-create .notice--err').boundingBox())!
  const input = (await page.getByRole('textbox', { name: '课程名称', exact: true }).boundingBox())!
  expect(Math.abs(notice.width - input.width)).toBeLessThan(1)
}

test('课程管理列表页布局 1440 / 1024 / 390 宽：无横向滚动、一页一个 h1、筛选条控件 ≥ 44px', async ({ page }) => {
  await openCourses(page)
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    for (const selector of ['.filters .input', '.filters .btn:not(.btn-quiet)']) {
      for (const value of await heights(page, selector)) expect(value, `${width} ${selector}`).toBeGreaterThanOrEqual(44)
    }
    for (const value of await heights(page, '.seg button')) expect(value).toBeGreaterThanOrEqual(42)
    expect((await heights(page, '.seg'))[0]).toBeGreaterThanOrEqual(44)
    const rows = await heights(page, 'tbody tr')
    expect(rows).toHaveLength(20)
    if (width >= 720) {
      expect(rows).toEqual(rows.map(() => 48))
      expect(await heights(page, 'thead th')).toEqual([40, 40, 40, 40, 40, 40])
    } else {
      for (const row of rows) expect(row).toBeGreaterThanOrEqual(48)
      await expect(page.locator('thead')).toBeHidden()
      // 表头只是视觉隐藏：读屏软件仍能按列名读值。
      await expect(page.getByRole('columnheader', { name: '名称' })).toHaveCount(1)
    }
  }
})

test('课程新建面板布局 1440 / 1024 / 390 宽：一页一个 h1 与主按钮、控件 ≥ 44px、提示条与输入框同宽', async ({ page }) => {
  await openCourses(page)
  // 先让一次提交被不带字段说明的 422 拒绝，表单顶部的错误提示条出现后再量排布；之后同一接口改回 503 verify 供待核实提示条的量测用。
  const rejectedOnce = { done: false }
  await page.route(COURSE_LIST_URL, async route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: COURSE_PAGE })
    if (!rejectedOnce.done) {
      rejectedOnce.done = true
      return route.fulfill({ status: 422, json: errorPayload('课程模板无法保存，请稍后再试。', 'continue', 'ValidationError') })
    }
    return route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
  })
  await page.getByRole('button', { name: '新建模板', exact: true }).click()
  await expect(page.locator('form.course-create')).toBeVisible()
  await page.getByRole('textbox', { name: '课程名称', exact: true }).fill('布局用例')
  await page.getByRole('spinbutton', { name: '默认时长', exact: true }).fill('60')
  await page.locator('form.course-create').getByRole('button', { name: '创建模板', exact: true }).click()
  await expect(page.locator('.course-create .notice--err')).toBeVisible()

  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
    await expect(page.locator('.btn-primary:visible')).toHaveText('创建模板')
    for (const value of await heights(page, '.course-create .btn')) expect(value, `${width} 按钮`).toBeGreaterThanOrEqual(44)
    // 字段按「标签 → 帮助 → 输入」上下排布，左缘对齐。
    const fields = page.locator('.course-create .field')
    const boxes = await fields.evaluateAll(elements => elements.map(element => (element as HTMLElement).getBoundingClientRect().toJSON()))
    expect(boxes[0]!.bottom).toBeLessThanOrEqual(boxes[1]!.top)
    const label = (await page.locator('.course-create .field__label').first().boundingBox())!
    const input = (await page.locator('.course-create input.input').first().boundingBox())!
    expect(Math.abs(label.x - input.x)).toBeLessThan(1)
    // 提示条与输入框同宽（都在卡片的内边距里）。
    const notice = (await page.locator('.course-create .notice--err').boundingBox())!
    expect(Math.abs(notice.width - input.width)).toBeLessThan(1)
  }

  // 待核实提示条（带动作按钮的那条）纵向排布：正文占满一行、按钮另起一行，三种宽度一致；正文列宽存进附件供开发记录引用。
  await page.locator('form.course-create').getByRole('button', { name: '创建模板', exact: true }).click()
  await expect(page.locator('.course-create .notice--warn')).toBeVisible()
  const textWidths: Record<string, number> = {}
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const boxes = await page.evaluate(() => {
      const box = (selector: string) => (document.querySelector(selector) as HTMLElement).getBoundingClientRect().toJSON()
      return {
        notice: box('.course-create .notice--warn'),
        text: box('.course-create .notice--warn .notice__text'),
        actions: box('.course-create .notice--warn .notice__actions'),
      }
    })
    expect(boxes.actions.top, `${width} 宽按钮行在正文之下`).toBeGreaterThanOrEqual(boxes.text.bottom - 0.5)
    // 提示条左右内边距 32px（--s-4）加 4px 边条：正文列与提示条整体宽只差这一圈（68px）。
    expect(boxes.notice.width - boxes.text.width, `${width} 宽正文占满提示条内容宽`).toBeLessThan(72)
    textWidths[String(width)] = Math.round(boxes.text.width)
  }
  await test.info().attach('待核实提示条正文列宽', { body: JSON.stringify(textWidths, null, 2), contentType: 'application/json' })
})

test('课程详情面板布局 1440 / 1024 / 390 宽：键值按断点排布、动作按钮 ≥ 44px', async ({ page }) => {
  await openArchivedDetail(page)
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    // 已归档模板的详情里「恢复模板」是主按钮。
    await expect(page.locator('.btn-primary:visible')).toHaveText('恢复模板')
    await expect(page.locator('.course-panel .kv')).toBeVisible()
    // 宽屏下「收起」是共享的弱按钮（32px，跨单元已知问题），窄屏才由新增规则抬到 44；次按钮三个宽度都 ≥ 44。
    for (const value of await heights(page, '.course-panel__actions .btn-secondary')) expect(value, `${width} 次按钮`).toBeGreaterThanOrEqual(44)
    if (width < 720) {
      for (const value of await heights(page, '.course-panel__actions .btn')) expect(value, `${width} 动作`).toBeGreaterThanOrEqual(44)
    }
  }
  // 启用模板的详情没有主按钮：归档、修改都是次按钮，收起是弱按钮。
  await page.route(COURSE_DETAIL_URL, route => route.fulfill({ json: COURSES[0] }))
  await page.locator('tbody tr').nth(0).click()
  await expect(page.locator('.course-panel')).toBeVisible()
  await expect(page.locator('.course-panel .btn-primary')).toHaveCount(0)
})

test('课程管理页一页只有一个主按钮：列表在筛选条、新建面板在表单、编辑态是保存', async ({ page }) => {
  await openCourses(page)
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await expect(page.locator('.btn-primary:visible')).toHaveText('新建模板')

  await page.getByRole('button', { name: '新建模板', exact: true }).click()
  await expect(page.locator('form.course-create')).toBeVisible()
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await expect(page.locator('.btn-primary:visible')).toHaveText('创建模板')

  // 换到详情面板的编辑态：主按钮是「保存」。
  await page.route(COURSE_DETAIL_URL, route => route.fulfill({ json: COURSES[0] }))
  await page.locator('tbody tr').nth(0).click()
  await expect(page.locator('.course-panel')).toBeVisible()
  await expect(page.locator('.course-panel .btn-primary')).toHaveCount(0)
  await page.getByRole('button', { name: '修改模板', exact: true }).click()
  await expect(page.locator('form.course-edit')).toBeVisible()
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await expect(page.locator('.btn-primary:visible')).toHaveText('保存')
})

test('课程管理页焦点环：表格行画墨黑 2px 实线且落在行内，面板标题可聚焦', async ({ page }) => {
  await openCourses(page)
  const firstRow = page.locator('.course-table tbody tr').first()
  await firstRow.focus()
  expect(await outline(page, '.course-table tbody tr')).toEqual(['solid', '2px', 'rgb(0, 0, 0)'])
  // outline-offset 为 -2px：环画在行的边框内侧，不被卡片圆角裁掉。
  const rowOutline = await firstRow.evaluate(element => {
    const style = getComputedStyle(element)
    return [style.outlineOffset, style.outlineWidth]
  })
  expect(rowOutline).toEqual(['-2px', '2px'])

  // 打开面板后焦点落到面板标题（查看态的标题就是模板名，程序聚焦用 tabindex="-1" 去掉焦点环）。
  await page.route(COURSE_DETAIL_URL, route => route.fulfill({ json: COURSES[0] }))
  await firstRow.click()
  await expect(page.locator('.course-panel')).toBeVisible()
  await expect(page.locator('#course-detail-title')).toBeFocused()
})

test('课程管理页对比度：浅色主题下详情面板、徽标、提示条与表单错误达到 4.5:1', async ({ page }) => {
  // .btn 基类的颜色有 0.12 秒过渡：减弱动效下过渡时长为 0，量到的才是稳定后的色值。
  // test.use({ reducedMotion }) 在 Playwright 1.57 + Edge 通道下没有生效，改用 emulateMedia。
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await runContrastStages(page, '浅色')
})

test('课程管理页对比度：深色主题下详情面板、徽标、提示条与表单错误达到 4.5:1', async ({ page }) => {
  // .btn 基类的颜色有 0.12 秒过渡：减弱动效下过渡时长为 0，量到的才是稳定后的色值。
  // test.use({ reducedMotion }) 在 Playwright 1.57 + Edge 通道下没有生效，改用 emulateMedia。
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await runContrastStages(page, '深色')
})

test('课程管理页 390 宽：长名称折行不裁切，已归档模板的动作行每个按钮 ≥ 44px', async ({ page }) => {
  await openArchivedDetail(page)
  await page.setViewportSize({ width: 390, height: 844 })
  // 收起面板回到列表量长名称那一行：折行后不产生横向裁切。
  await page.locator('.course-panel__actions').getByRole('button', { name: '收起', exact: true }).click()
  await expect(page.locator('.course-panel')).toHaveCount(0)
  const nameCell = page.locator('tbody tr').nth(19).locator('td.c-name')
  expect(await nameCell.evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true)

  // 再次打开已归档模板的详情：窄屏规则把三个动作按钮（含弱按钮「收起」）抬到 44px。
  await page.locator('tbody tr').nth(19).click()
  await expect(page.locator('.course-panel')).toBeVisible()
  await expect(page.locator('.course-panel__actions .btn')).toHaveCount(3)
  for (const value of await heights(page, '.course-panel__actions .btn')) expect(value).toBeGreaterThanOrEqual(44)
})

// ===== 课程标签分区（详情面板内） =====

const COURSE_TAGS_URL = /\/api\/courses\/\d+\/tags(\?|$)/
const COURSE_TAG_REMOVE_URL = /\/api\/courses\/\d+\/tags\/remove$/
const COURSE_TAGS = [
  { courseId: '7', tag: 'fat-loss', createdAt: COURSE_CREATED },
  { courseId: '7', tag: 'hiit_45', createdAt: COURSE_CREATED },
]
// 分区自己的两对：添加表单的帮助文字（对分区卡片底）与移除时「标签已经不在」的信息提示条（自底对自色）。
// 帮助文字与信息提示条可以同屏出现，分两次量测与分区状态的推进保持一致。
const COURSE_TAG_CONTRAST_PAIRS: ReadonlyArray<[foreground: string, background: string]> = [
  // 分区本身只有分隔线没有底色（透明会被量测当黑色），帮助文字的底色取真正带底色的分区所在面板。
  ['.course-tags .field__hint', '.course-panel'],
  ['.course-tags .notice--info', '.course-tags .notice--info'],
]

/** 打开启用模板的详情面板，标签分区返回两行数据。 */
async function openTagSection(page: Page): Promise<void> {
  await openCourses(page)
  await page.route(COURSE_DETAIL_URL, route => route.fulfill({ json: COURSES[0] }))
  await page.route(COURSE_TAGS_URL, route => route.fulfill({ json: { items: COURSE_TAGS, total: 2, page: 1, pageSize: 20 } }))
  await page.locator('tbody tr').nth(0).click()
  await expect(page.locator('.course-tags')).toBeVisible()
}

/** 量测分区配对里当前真实存在的元素：不在当前状态的配对跳过。 */
async function measurePresentTagContrast(page: Page, theme: string): Promise<void> {
  for (const [foreground, background] of COURSE_TAG_CONTRAST_PAIRS) {
    if (!await page.locator(foreground).first().isVisible().catch(() => false)) continue
    expect(await contrast(page, foreground, background), `${theme}：${foreground} 对 ${background}`).toBeGreaterThanOrEqual(4.5)
  }
}

/** 对比度测试的全流程：分区初始状态（帮助文字）→ 移除一个已不存在的标签（信息提示条）。 */
async function runTagContrastStages(page: Page, theme: string): Promise<void> {
  await openTagSection(page)
  // 深色主题在导航完成之后设置（照深色主题用例的写法），之后的量测都在深色令牌下进行。
  if (theme !== '浅色') await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  await expect(page.locator('.course-tags .field__hint')).toBeVisible()
  await measurePresentTagContrast(page, theme)

  // 移除返回 removed=false：标签已经不在这个模板上，信息提示条出现。
  await page.route(COURSE_TAG_REMOVE_URL, route => route.fulfill({ json: { courseId: '7', tag: 'fat-loss', removed: false } }))
  await page.locator('.course-tag-table tbody tr').first().getByRole('button', { name: '移除标签 fat-loss' }).click()
  await page.locator('dialog').getByRole('button', { name: '确认移除', exact: true }).click()
  await expect(page.locator('.course-tags .notice--info')).toBeVisible()
  await measurePresentTagContrast(page, theme)
}

test('课程标签分区布局 1440 / 1024 / 390 宽：添加控件 ≥ 44px、表格行 48、分区标题是页面唯一 h3', async ({ page }) => {
  await openTagSection(page)
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    // 详情面板的标题是可见的 h2（查看态显示模板名）；分区标题是页面上唯一的 h3。
    await expect(page.locator('h3')).toHaveCount(1)
    await expect(page.locator('#course-tags-title')).toHaveText('课程标签')
    // 添加表单的输入与按钮 ≥ 44；表格里的「移除」是共享弱按钮（32px，跨单元已知问题），不在量测内。
    for (const value of await heights(page, '.course-tags__add .input')) expect(value, `${width} 输入`).toBeGreaterThanOrEqual(44)
    for (const value of await heights(page, '.course-tags__add .btn')) expect(value, `${width} 添加按钮`).toBeGreaterThanOrEqual(44)
    const rows = await heights(page, '.course-tag-table tbody tr')
    expect(rows).toHaveLength(2)
    if (width >= 720) {
      expect(rows).toEqual(rows.map(() => 48))
    } else {
      for (const row of rows) expect(row, `${width} 标签行`).toBeGreaterThanOrEqual(48)
      await expect(page.locator('.course-tag-table thead')).toBeHidden()
      // 表头只是视觉隐藏：读屏软件仍能按列名读值。
      await expect(page.getByRole('columnheader', { name: '标签', exact: true })).toHaveCount(1)
    }
  }
})

test('课程标签分区在长标签下不撑破面板：390 折行、操作列固定 120，桌面档列宽与短标签一致', async ({ page }) => {
  // 标签允许 1～32 位：用最长的 32 位标签验证共享的禁折行规则不会把详情面板撑破。
  const longTag = 'abcdefghijklmnopqrstuvwxyz-abcde'
  await openTagSection(page)
  await page.route(COURSE_TAGS_URL, route => route.fulfill({
    json: { items: [{ courseId: '7', tag: longTag, createdAt: COURSE_CREATED }], total: 1, page: 1, pageSize: 20 },
  }))
  await page.reload()
  // 刷新后面板收起：重新点行打开详情，标签接口此时命中上面注册的长标签替身（后注册的拦截先匹配）。
  await page.locator('tbody tr').nth(0).click()
  await expect(page.locator('.course-tags')).toBeVisible()

  for (const width of [390, 720, 1024, 1440]) {
    await page.setViewportSize({ width, height: 900 })
    // 面板不横滚：scrollWidth 与 clientWidth 一致，「移除」不超出面板内容右缘。
    const panel = await page.locator('.course-panel').evaluate((el) => ({
      scrollWidth: el.scrollWidth, clientWidth: el.clientWidth,
    }))
    expect(panel.scrollWidth, `${width} 宽面板 scrollWidth`).toBe(panel.clientWidth)
    const [removeRight, panelRight] = await page.locator('.course-tag-table tbody tr')
      .getByRole('button', { name: `移除标签 ${longTag}` })
      .evaluate((button) => {
        const panel = button.closest('.course-panel')!
        return [button.getBoundingClientRect().right, panel.getBoundingClientRect().right]
      })
    expect(removeRight, `${width} 宽移除按钮右缘不超面板`).toBeLessThanOrEqual(panelRight)
    const [tagWidth, timeWidth, actionWidth] = await page.evaluate(() => {
      const cells = document.querySelectorAll('.course-tag-table tbody td')
      return Array.from(cells).map(cell => cell.getBoundingClientRect().width)
    })
    if (width === 390) {
      // 窄屏折卡片后每行两排：标签独占第一排，添加时间与「移除」并排在第二排；
      // 时间不再固定 120——固定宽会把卡片中间轨压成 0，时间文字被按钮盖住。
      expect(tagWidth, '390 标签独占第一排').toBeGreaterThan(100)
      const cardRows = await page.evaluate(() =>
        [...document.querySelectorAll('.course-tag-table tbody tr')].map(tr => {
          const time = tr.querySelector('td.c-tagged') as HTMLElement
          const button = tr.querySelector('td.c-act button')!
          return {
            clear: button.getBoundingClientRect().left >= time.getBoundingClientRect().right - 1,
            fit: time.scrollWidth <= time.clientWidth + 1,
          }
        }))
      expect(cardRows, '390 时间不被「移除」盖住且文字完整').toEqual([{ clear: true, fit: true }])
    } else {
      // 720 / 1024 / 1440：操作列固定 120（改前按剩余空间摊开），标签表仍在 640 限宽内。
      expect(actionWidth, `${width} 操作列固定 120`).toBeGreaterThanOrEqual(110)
      expect(actionWidth, `${width} 操作列固定 120`).toBeLessThanOrEqual(140)
      expect(tagWidth + timeWidth + actionWidth, `${width} 表宽`).toBeLessThanOrEqual(641)
    }
  }
})

test('课程标签分区对比度：浅色与深色主题下帮助文字与信息提示条达到 4.5:1', async ({ page }) => {
  // .btn 基类的颜色有 0.12 秒过渡：减弱动效下过渡时长为 0，量到的才是稳定后的色值。
  // test.use({ reducedMotion }) 在 Playwright 1.57 + Edge 通道下没有生效，改用 emulateMedia。
  await page.emulateMedia({ reducedMotion: 'reduce' })
  for (const theme of ['浅色', '深色']) await runTagContrastStages(page, theme)
})
// ============================================================================
// 到课页（到课记录 / 学员名单）的核对项（签到与消课单元新增）。
// ============================================================================
// 名单页的动作显隐按「课次状态 + 当前时刻相对起止时间」计算：布局核对需要在页面打开的
// 瞬间就有动作按钮可量，所以课次时间用相对当前时刻的窗口（120 分钟前开始、60 分钟前结束，
// 已下课的已签到行给出「消课 / 更正为未到场」两个动作），不随钟表日期漂移。
const ATTENDANCE_NOW_START = new Date(Date.now() - 120 * 60_000).toISOString()
const ATTENDANCE_NOW_END = new Date(Date.now() - 60 * 60_000).toISOString()

/** 一条到课课次，形状按合同 SessionView；字段可覆盖。 */
function attendanceSession(overrides: Record<string, unknown> = {}) {
  return {
    id: '9001',
    course: { id: '21', name: '体态评估体验课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: CREATED, updatedAt: CREATED },
    coach: { id: '13', name: '李教练', isActive: true, createdAt: CREATED, updatedAt: CREATED },
    room: { id: '4', name: '私教室 B', location: '2 层东区', isActive: true, createdAt: CREATED, updatedAt: CREATED },
    courseName: '体态评估体验课',
    kind: 'private',
    durationMinutes: 60,
    startsAt: ATTENDANCE_NOW_START,
    endsAt: ATTENDANCE_NOW_END,
    capacity: 1,
    occupiedCount: 1,
    availableCount: 0,
    status: 'scheduled',
    createdAt: CREATED,
    updatedAt: CREATED,
    ...overrides,
  }
}

/** 一条名单预约，形状按合同 BookingView；已签到行给出课后动作按钮组。 */
function attendanceBooking(overrides: Record<string, unknown> = {}) {
  return {
    id: '8001',
    memberId: '12',
    memberName: '测试会员',
    lessonPackageId: '55',
    session: attendanceSession(),
    status: 'checked_in',
    bookedAt: CREATED,
    checkedInAt: ATTENDANCE_NOW_START,
    closedAt: null,
    ...overrides,
  }
}

/** 教练到课记录页：拦截课次列表接口后进入页面并等表格出现。 */
async function openAttendanceList(page: Page): Promise<void> {
  await signIn(page, COACH)
  await page.route(SESSION_LIST_URL, route => route.fulfill({ json: { items: [attendanceSession()], total: 1, page: 1, pageSize: 20 } }))
  await page.goto('/coach/attendance')
  await expect(page.locator('tbody tr')).toHaveCount(1)
}

/** 教练学员名单页：拦截课次详情与名单接口后进入页面并等表格出现。 */
async function openRoster(page: Page): Promise<void> {
  await signIn(page, COACH)
  await page.route(SESSION_DETAIL_URL, route => route.fulfill({ json: attendanceSession() }))
  await page.route(/\/api\/sessions\/\d+\/bookings/, route => route.fulfill({ json: { items: [attendanceBooking()], total: 1, page: 1, pageSize: 20 } }))
  await page.goto('/coach/sessions/9001/attendees')
  await expect(page.locator('tbody tr')).toHaveCount(1)
}

// 到课列表页布局核对在 4 个宽度下循环；900 落在 720～1023 的平板档。页面不写口号式引言：
// h1 之后直接是记分牌，教练态的段落只有可见范围说明（.session-scope，与我的课表同一文案位），
// 另有数据说明脚注（.footnote）；两者都不算引言，断言豁免。
for (const [width, height] of [[1440, 900], [1024, 768], [900, 700], [390, 844]] as const) {
  test(`到课列表页（教练）布局 ${width} 宽：无横向滚动、一页一个 h1、无口号式引言、行高与触控尺寸`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await openAttendanceList(page)
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.locator('.page > p:not(.footnote):not(.session-scope)')).toHaveCount(0)
    await expect(page.locator('.btn-primary:visible')).toHaveCount(0)

    const rows = await heights(page, 'tbody tr')
    for (const row of rows) expect(row, `${width} 宽行高`).toBeGreaterThanOrEqual(48)
    // 状态分段与名单链接按钮达到触控尺寸；教练态操作列是链接（<a>），量内边距后的外框高。
    for (const value of await heights(page, '.seg button')) expect(value).toBeGreaterThanOrEqual(42)
    for (const value of await heights(page, '.btn-quiet, tbody .data a')) expect(value, `${width} 宽`).toBeGreaterThanOrEqual(44)
    if (width < 720) {
      await expect(page.locator('thead')).toBeHidden()
      for (const name of ['时间', '课程', '场地', '名额', '状态']) {
        await expect(page.getByRole('columnheader', { name })).toHaveCount(1)
      }
    }
  })
}

// 学员名单页：布局与名单特有结构一起核对。课次头沿用课次详情的两栏（0.618 : 1，≥1024；
// <1024 单列且标识区在上）；动作按钮单元格里只放动作按钮组与弱提示，其他单元格不出现。
for (const [width, height] of [[1440, 900], [1024, 768], [900, 700], [390, 844]] as const) {
  test(`学员名单页布局 ${width} 宽：无横向滚动、一页一个 h1、课次头两栏 0.618 : 1、行高 ≥48、动作按钮 ≥44、.num 覆盖编号与时间`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await openRoster(page)
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    // 页面尾部的数据说明脚注（.footnote）不算引言，断言豁免。
    await expect(page.locator('.page > p:not(.footnote)')).toHaveCount(0)

    // 课次头两栏：与课次详情页同一排布规则（1440 另量列宽比，容差约 1%）。
    const [identityBox, kvBox] = await page.locator('.session-identity, dl.kv').evaluateAll(elements =>
      elements.map(element => (element as HTMLElement).getBoundingClientRect()))
    if (width >= 1024) {
      expect(Math.abs(identityBox.top - kvBox.top), `${width} 宽两栏并排`).toBeLessThan(1)
      if (width === 1440) {
        expect(identityBox.width / kvBox.width, '课次头标识区与字段区的列宽比').toBeCloseTo(0.618, 2)
      }
    } else {
      expect(identityBox.bottom, `${width} 宽标识区在字段表上方`).toBeLessThanOrEqual(kvBox.top)
    }

    const rows = await heights(page, 'tbody tr')
    for (const row of rows) expect(row, `${width} 宽行高`).toBeGreaterThanOrEqual(48)
    // 名单动作按钮（红字次按钮）达到 44px 触控尺寸；课后已签到行给出「消课 / 更正为未到场」。
    const actions = page.locator('.roster-actions > button')
    await expect(actions).toHaveCount(2)
    for (const value of await heights(page, '.roster-actions > button')) expect(value, `${width} 宽动作按钮`).toBeGreaterThanOrEqual(44)
    // 时间与编号数字用 .num（等宽字体）：每行编号、课包、签到时间、结算时间四个单元格。
    expect(await page.locator('tbody td.num').count()).toBeGreaterThanOrEqual(4)
    // .roster-actions 只在名单动作单元格：全部实例都在 tbody 的 td 内，每行一个。
    const actionCells = await page.locator('.roster-actions').evaluateAll(elements =>
      elements.map(element => ({ tag: element.parentElement!.tagName, inBody: element.closest('tbody') !== null })))
    for (const cell of actionCells) {
      expect(cell.tag.toLowerCase()).toBe('td')
      expect(cell.inBody).toBe(true)
    }
    expect(await page.locator('tbody .roster-actions').count()).toBe(await page.locator('tbody tr').count())
  })
}

// —— 权益页面（我的健身卡 / 我的课包）——
// 会员视角查本人；20 条正好一页，行高才有统一的核对对象。
const ENT_MEMBER = { accountId: '7', role: 'member', memberId: '12', coachId: null }
const ENT_STAMP = '2026-10-19T02:00:00Z'
const ENT_DURATION_CARD = {
  kind: 'duration', id: '31', memberId: '12', productId: '3', name: '季卡',
  validDays: 90, startPolicy: 'immediate', validFrom: '2026-11-01', validUntil: '2027-01-30', status: 'active',
  origin: { originKind: 'purchase', saleOrderId: '88', saleItemId: '101' }, createdAt: ENT_STAMP, updatedAt: ENT_STAMP,
}
const ENT_CARD_ROWS = Array.from({ length: 20 }, (_, index) => ({ ...ENT_DURATION_CARD, id: String(9001 + index), name: `卡${index}` }))
const ENT_CARDS_LIST_URL = /\/api\/gym-cards(\?|$)/
const ENT_CARD_DETAIL_URL = /\/api\/gym-cards\/\d+$/

test('权益页面：触控尺寸、行高、一页一个主按钮与黄金比例分栏', async ({ page }) => {
  await signIn(page, ENT_MEMBER)
  await page.route(ENT_CARDS_LIST_URL, route => route.fulfill({ json: { items: ENT_CARD_ROWS, total: 20, page: 1, pageSize: 20 } }))
  for (const [width, height] of [[1440, 900], [390, 844]] as const) {
    await page.setViewportSize({ width, height })
    await page.goto('/entitlements/cards')
    await expect(page.locator('tbody tr')).toHaveCount(20)
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth, `${width} 宽无横向滚动`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    // 筛选面板的「查询」是本页唯一的主按钮。
    await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
    const rows = await heights(page, 'tbody tr')
    expect(rows).toHaveLength(20)
    if (width >= 720) expect(rows).toEqual(rows.map(() => 48))
    else for (const row of rows) expect(row, `${width} 宽行高`).toBeGreaterThanOrEqual(48)
    // 触控目标：按钮、输入框、分页按钮、导航项 44px；分段项 42px。
    for (const selector of ['.btn:not(.btn-quiet)', '.input', '.pages button', '#app-sidebar nav a']) {
      for (const value of await heights(page, selector)) expect(value, `${width} 宽 ${selector}`).toBeGreaterThanOrEqual(44)
    }
    for (const value of await heights(page, '.seg button')) expect(value, `${width} 宽分段项`).toBeGreaterThanOrEqual(42)
    // 桌面档筛选侧栏与主栏按黄金比例分栏（0.618 : 1）。
    if (width >= 1024) {
      const [side, main] = await page.evaluate(() => {
        const box = (selector: string) => document.querySelector(selector)!.getBoundingClientRect()
        return [box('.entitlements-side').width, box('.entitlements-main').width]
      })
      expect(side / main, `${width} 宽分栏比例`).toBeCloseTo(0.618, 1)
    }
  }

  // 详情页（会员视角）：没有主按钮，键值面板不溢出纸面。视口停在循环留下的 390 宽。
  await page.route(ENT_CARD_DETAIL_URL, route => route.fulfill({ json: ENT_DURATION_CARD }))
  await page.goto('/entitlements/cards/31')
  await expect(page.locator('dl.kv')).toBeVisible()
  await expect(page.locator('h1')).toHaveCount(1)
  await expect(page.locator('.btn-primary:visible')).toHaveCount(0)
  const [sheetScroll, sheetClient] = await overflowPair(page, '.sheet')
  expect(sheetScroll).toBe(sheetClient)
  const sheetBox = (await page.locator('.sheet').first().boundingBox())!
  for (const box of await page.locator('.kv dd').evaluateAll(elements =>
    elements.map(element => (element as HTMLElement).getBoundingClientRect()))) {
    expect(box.right, '键值不超出纸面右边界').toBeLessThanOrEqual(sheetBox.x + sheetBox.width)
  }
})

// —— 入场登记页（员工视角）——
// 会员 12 有期限卡与次卡各一张，今日尚无入场记录；核对来源单选与两栏布局。
const ENTRY_RECEPTIONIST = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const ENTRY_STAMP = '2026-12-10T01:30:00Z'
const ENTRY_MEMBER = { id: '12', name: '顾清言', phone: '13800000001', status: 'active', archivedAt: null, createdAt: ENTRY_STAMP, updatedAt: ENTRY_STAMP }
const ENTRY_MEMBERSHIP = { memberId: '12', businessDate: '2026-12-10', isMember: true, eligibleCardIds: ['31', '32'] }
const ENTRY_CARDS = {
  items: [
    {
      kind: 'duration', id: '31', memberId: '12', productId: '5', name: '标准年卡',
      validDays: 365, startPolicy: 'immediate', validFrom: '2026-11-01', validUntil: '2027-10-31', status: 'active',
      origin: { originKind: 'purchase', saleOrderId: '88', saleItemId: '101' }, createdAt: ENTRY_STAMP, updatedAt: ENTRY_STAMP,
    },
    {
      kind: 'visit', id: '32', memberId: '12', productId: '6', name: '30 次卡',
      totalEntries: 30, remainingEntries: 27, status: 'active',
      origin: { originKind: 'purchase', saleOrderId: '89', saleItemId: '102' }, createdAt: ENTRY_STAMP, updatedAt: ENTRY_STAMP,
    },
  ],
  total: 2, page: 1, pageSize: 100,
}
const ENTRY_MEMBER_URL = /\/api\/members\/\d+$/
const ENTRY_MEMBERSHIP_URL = /\/api\/members\/\d+\/gym-membership$/
const ENTRY_CARDS_URL = /\/api\/gym-cards(\?|$)/
const ENTRY_TODAY_URL = /\/api\/entries\/today/

test('入场登记页布局 1440 / 390 宽：无横向滚动、一页一个 h1 与主按钮、来源单选行 ≥ 44px、左栏与主栏 0.618 : 1', async ({ page }) => {
  await signIn(page, ENTRY_RECEPTIONIST)
  await page.route(ENTRY_MEMBER_URL, route => route.fulfill({ json: ENTRY_MEMBER }))
  await page.route(ENTRY_MEMBERSHIP_URL, route => route.fulfill({ json: ENTRY_MEMBERSHIP }))
  await page.route(ENTRY_CARDS_URL, route => route.fulfill({ json: ENTRY_CARDS }))
  await page.route(ENTRY_TODAY_URL, route => route.fulfill({
    status: 404,
    json: { message: '该会员今日尚无入场记录', action: 'continue', errorType: 'NotFoundError', requestId: null, recordId: null },
  }))
  for (const [width, height] of [[1440, 900], [390, 844]] as const) {
    await page.setViewportSize({ width, height })
    await page.goto('/front/entries?memberId=12')
    await expect(page.locator('input[name="entry-source"]')).toHaveCount(2)
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth, `${width} 宽无横向滚动`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    // 未选来源时「登记入场」禁用，但仍是本页唯一可见的主按钮。
    await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
    // 来源单选行是触控目标，桌面与手机都不低于 44px。
    for (const value of await heights(page, '.entry-source__option')) expect(value, `${width} 宽来源单选行`).toBeGreaterThanOrEqual(44)
    // 桌面档左「会员与资格」与主栏按黄金比例分栏。
    if (width >= 1024) {
      const [side, main] = await page.evaluate(() => {
        const box = (selector: string) => document.querySelector(selector)!.getBoundingClientRect()
        return [box('.entry-side').width, box('.entry-main').width]
      })
      expect(side / main, `${width} 宽分栏比例`).toBeCloseTo(0.618, 1)
    }
  }
})


// 课包行与选人候选：形状按合同 LessonPackageView 与 MemberView；20 条正好一页。
const ENT_PACKAGE = {
  id: '41', memberId: '12', productId: '7', saleOrderId: '91', saleItemId: '104', name: '私教 10 节',
  totalLessons: 10, remainingLessons: 8, reservedLessons: 2, availableLessons: 6,
  validFrom: '2026-11-01', validUntil: null, status: 'active', createdAt: ENT_STAMP, updatedAt: ENT_STAMP,
}
const ENT_PACKAGE_ROWS = Array.from({ length: 20 }, (_, index) => ({ ...ENT_PACKAGE, id: String(8001 + index), name: `私教 10 节 ${index}` }))
const ENT_PACKAGES_LIST_URL = /\/api\/lesson-packages(\?|$)/
const ENT_PICKER_MEMBERS_URL = /\/api\/members\?/
const ENT_PICKER_MEMBERS = ['棠', '梨', '榆'].map((character, index) => ({
  id: String(1043 + index), name: `林晓${character}`, phone: '13800000000', status: 'active', archivedAt: null, createdAt: ENT_STAMP, updatedAt: ENT_STAMP,
}))

test('权益列表（会员）1440 / 1280 / 1024 宽：页面无横向滚动，1440 面板内放得下，1024 折成单列', async ({ page }) => {
  await signIn(page, ENT_MEMBER)
  await page.route(ENT_CARDS_LIST_URL, route => route.fulfill({ json: { items: ENT_CARD_ROWS, total: 20, page: 1, pageSize: 20 } }))
  await page.route(ENT_PACKAGES_LIST_URL, route => route.fulfill({ json: { items: ENT_PACKAGE_ROWS, total: 20, page: 1, pageSize: 20 } }))
  for (const path of ['/entitlements/cards', '/entitlements/packages']) {
    for (const [width, height] of [[1440, 900], [1280, 800], [1024, 768]] as const) {
      await page.setViewportSize({ width, height })
      await page.goto(path)
      await expect(page.locator('tbody tr')).toHaveCount(20)
      const [scrollWidth, clientWidth] = await page.evaluate(() =>
        [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
      // 三档宽度下页面级都不横向滚动。课包表的最小内容宽在 1280 / 1200 档超出右栏内容宽，超宽部分收进纸面里滚动；
      // 去掉 .entitlements-main 的右栏列定义后，auto 轨道会按表格最小内容宽撑开，1280 档页面横向滚动——本断言钉住该列定义。
      expect(scrollWidth, `${path} ${width} 宽无页面级横向滚动`).toBe(clientWidth)
      if (width === 1440) {
        // 1440 下列都放得下：余额与有效期两列允许折行后，表格面板内不需要横向滚动。
        const [sheetScroll, sheetClient] = await overflowPair(page, '.table-block .sheet')
        expect(sheetScroll, `${path} 1440 宽表格面板无横向溢出`).toBe(sheetClient)
      } else if (width === 1024) {
        // 1024 折成单列：筛选面板在上、列表在下。
        const [sideBottom, mainTop] = await page.evaluate(() => {
          const box = (selector: string) => document.querySelector(selector)!.getBoundingClientRect()
          return [box('.entitlements-side').bottom, box('.table-block').top]
        })
        expect(sideBottom, `${path} 1024 宽单列：筛选面板的底边不高于表格面板的顶边`).toBeLessThanOrEqual(mainTop)
      }
    }
  }
})

test('权益选人面板（前台）1280 / 1024 宽：按姓名搜索后每行的「选择」按钮完整可见且可命中', async ({ page }) => {
  await signIn(page, RECEPTIONIST)
  await page.route(ENT_PICKER_MEMBERS_URL, route => route.fulfill({ json: { items: ENT_PICKER_MEMBERS, total: 3, page: 1, pageSize: 10 } }))
  for (const [width, height] of [[1280, 800], [1024, 768]] as const) {
    await page.setViewportSize({ width, height })
    await page.goto('/entitlements/cards')
    await page.getByLabel('姓名关键字').fill('林')
    await page.getByRole('button', { name: '搜索会员' }).click()
    const buttons = page.locator('.member-picker__results tbody button')
    await expect(buttons).toHaveCount(3)
    for (const button of await buttons.all()) {
      const box = (await button.boundingBox())!
      expect(box.x, `${width} 宽选择按钮左端在视口内`).toBeGreaterThanOrEqual(0)
      expect(box.x + box.width, `${width} 宽选择按钮右端在视口内`).toBeLessThanOrEqual(width)
      // 按钮中心点上命中的就是它自己：没有被容器裁掉，也没有被别的层盖住。
      const hit = await button.evaluate((element, [x, y]) => {
        const found = document.elementFromPoint(x, y)
        return found ? found === element || Boolean(found.contains(element) || element.contains(found)) : false
      }, [box.x + box.width / 2, box.y + box.height / 2] as [number, number])
      expect(hit, `${width} 宽选择按钮中心点可命中`).toBe(true)
    }
  }
})

test('权益课包卡片 390 宽：总课节与余额格显示列名，页面无横向滚动', async ({ page }) => {
  await signIn(page, ENT_MEMBER)
  await page.route(ENT_PACKAGES_LIST_URL, route => route.fulfill({ json: { items: ENT_PACKAGE_ROWS, total: 20, page: 1, pageSize: 20 } }))
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/entitlements/packages')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  const row = page.locator('tbody tr').first()
  // 卡片里总课节与余额格用共享的 ::before 写法带列名，右上角不再是裸数字。
  const lessonsLabel = await row.locator('td.c-lessons').evaluate(element => getComputedStyle(element, '::before').content)
  expect(lessonsLabel).toBe('"总课节 "')
  const balanceLabel = await row.locator('td.c-balance').evaluate(element => getComputedStyle(element, '::before').content)
  expect(balanceLabel).toBe('"余额 "')
  const [scrollWidth, clientWidth] = await page.evaluate(() =>
    [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
  expect(scrollWidth).toBe(clientWidth)
})

test('权益详情（管理员，已作废卡）1440 宽：作废按钮与已作废说明纵向相邻且左缘对齐', async ({ page }) => {
  await signIn(page, ADMIN)
  await page.route(ENT_CARD_DETAIL_URL, route => route.fulfill({ json: { ...ENT_DURATION_CARD, status: 'void' } }))
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/entitlements/cards/31')
  await expect(page.getByText('这张卡已作废，不能再作废。')).toBeVisible()
  const [buttonBox, noteBox] = await page.evaluate(() => {
    const box = (selector: string) => document.querySelector(selector)!.getBoundingClientRect()
    return [box('.sheet.detail--entitlement .btn-danger'), box('.sheet.detail--entitlement .footnote')] as const
  })
  // 说明紧跟在按钮下方（顶边不低于按钮底边），且两者左缘对齐，读起来是同一组动作与解释。
  expect(noteBox.y, '已作废说明的顶边不低于按钮的底边').toBeGreaterThanOrEqual(buttonBox.y + buttonBox.height - 1)
  expect(Math.abs(noteBox.x - buttonBox.x), '已作废说明与按钮左缘对齐').toBeLessThanOrEqual(1)
})

// ---------- 课程推荐 ----------

const RECO_URL = /\/api\/recommendations(\?|$)/

const RECO_STAMP = '2026-11-21T06:30:00Z'
/** 推荐接口行内的课次对象（合同形状 CourseSessionView）；两条课次里一条已满，供已满徽标与折卡断言用。 */
function recoSession(overrides: Record<string, unknown> = {}) {
  return {
    id: '9001',
    course: { id: '21', name: '体态评估体验课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: RECO_STAMP, updatedAt: RECO_STAMP },
    coach: { id: '13', name: '李教练', isActive: true, createdAt: RECO_STAMP, updatedAt: RECO_STAMP },
    room: { id: '4', name: '私教室 B', location: '2 层东区', isActive: true, createdAt: RECO_STAMP, updatedAt: RECO_STAMP },
    courseName: '体态评估体验课',
    kind: 'private',
    durationMinutes: 60,
    startsAt: '2099-01-05T02:00:00Z',
    endsAt: '2099-01-05T03:00:00Z',
    capacity: 1,
    occupiedCount: 0,
    availableCount: 1,
    status: 'scheduled',
    createdAt: RECO_STAMP,
    updatedAt: RECO_STAMP,
    ...overrides,
  }
}
/** 推荐接口的一行响应（合同形状 RecommendedCourseResponse），带两条课次。 */
const RECO_ROW = {
  courseId: '21',
  courseName: '体态评估体验课',
  score: 0.8734,
  reason: '与您上过的课程相似',
  upcomingSessions: [
    recoSession(),
    recoSession({ id: '9002', availableCount: 0, startsAt: '2099-01-06T02:00:00Z', endsAt: '2099-01-06T03:00:00Z' }),
  ],
}

/** 推荐页（会员）：拦截推荐接口后进入页面并等第一张卡出现。 */
async function openRecommendations(page: Page, path = '/recommendations'): Promise<void> {
  await signIn(page, MEMBER)
  await page.route(RECO_URL, route => route.fulfill({ json: { items: [RECO_ROW], total: 1, page: 1, pageSize: 3 } }))
  await page.goto(path)
  await expect(page.locator('.rec-card')).toHaveCount(1)
}

// 推荐页（会员）在 1440 / 1024 / 390 三个宽度下循环；390 落在窄屏折卡档。
for (const [width, height] of [[1440, 900], [1024, 768], [390, 844]] as const) {
  test(`推荐页（会员）布局 ${width} 宽：无横向滚动、一页一个 h1、无主按钮、行高与触控尺寸`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await openRecommendations(page)
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    // 卡片自身不横向溢出：长课程名与长理由在卡内折行而不是撑破卡片。
    const [cardScroll, cardClient] = await overflowPair(page, '.rec-card')
    expect(cardScroll).toBe(cardClient)
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.locator('.btn-primary:visible')).toHaveCount(0)
    // 显示数量分段项 ≥ 42px（含 1px 外框，与教练课表分段同口径）。
    for (const value of await heights(page, '.seg button')) expect(value).toBeGreaterThanOrEqual(42)
    if (width >= 720) {
      // 桌面档课次小表是表格：短名称行恰好 48px。
      expect(await heights(page, '.rec-card__sessions tbody tr')).toEqual([48, 48])
    } else {
      // 窄屏折成卡片式：表头视觉隐藏但仍能按列名读到，折卡后的行高只设下限。
      await expect(page.locator('.rec-card__sessions thead')).toBeHidden()
      for (const col of ['时间', '教练', '场地', '余位', '操作']) {
        await expect(page.getByRole('columnheader', { name: col, exact: true })).toHaveCount(1)
      }
      for (const value of await heights(page, '.rec-card__sessions tbody tr')) expect(value).toBeGreaterThanOrEqual(44)
      // 摘要行「显示」标签一行放下：竖排成两行时标签盒高度会翻倍到 40 以上。
      const label = (await page.locator('.rec-summary__label').boundingBox())!
      expect(label.height).toBeLessThan(24)
    }
    // 「查看课次」链接补足了 44px 触控目标。
    for (const value of await heights(page, '.rec-card__view')) expect(value).toBeGreaterThanOrEqual(44)
    await expect(page.locator('.rec .footnote')).toBeVisible()
  })
}

// 前台推荐页在 1440 / 390 两个宽度下核对：未选会员时查询推荐是唯一主按钮，选中后没有主按钮。
for (const [width, height] of [[1440, 900], [390, 844]] as const) {
  test(`前台推荐页布局 ${width} 宽：未选会员时查询推荐是唯一主按钮，选中后无主按钮；搜索结果表行 48px`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await signIn(page, RECEPTIONIST)
    // 关键字搜索回一名会员；选中后的推荐接口回一行。
    await page.route(LIST_URL, route => route.fulfill({ json: { items: [{ id: '12', name: '张小', phone: null, status: 'active', archivedAt: null, createdAt: CREATED, updatedAt: CREATED }], total: 1, page: 1, pageSize: 10 } }))
    await page.route(RECO_URL, route => route.fulfill({ json: { items: [RECO_ROW], total: 1, page: 1, pageSize: 3 } }))
    await page.goto('/front/recommendations')
    await expect(page.getByRole('heading', { level: 1, name: '会员课程推荐' })).toBeVisible()
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    // 未选会员：查询推荐是唯一主按钮，面板按钮达到触控尺寸。
    await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
    await expect(page.locator('.btn-primary:visible')).toHaveText('查询推荐')
    for (const value of await heights(page, '.member-picker__btns .btn')) expect(value).toBeGreaterThanOrEqual(44)
    // 表单工作面最宽 640，与既有表单规格一致（390 档受视口限制必然更窄）。
    const form = (await page.locator('.member-picker form').boundingBox())!
    expect(form.width).toBeLessThanOrEqual(640)

    // 搜索结果行：桌面档恰好 48px，窄屏折卡后只设下限（通用 .data 折表规则）。
    await page.getByLabel('姓名关键字').fill('张')
    await page.getByRole('button', { name: '搜索会员' }).click()
    await expect(page.locator('.member-picker__results tbody tr')).toHaveCount(1)
    for (const value of await heights(page, '.member-picker__results tbody tr')) {
      if (width >= 720) expect(value).toBe(48)
      else expect(value).toBeGreaterThanOrEqual(48)
    }
    if (width < 720) {
      // 窄屏卡片式：「选择」独占第二行并靠右，右缘贴表格右缘（差不超过单元格内边距），不随编号列宽度偏移。
      const table = (await page.locator('.member-picker__results').boundingBox())!
      const btn = (await page.locator('.member-picker__results td.member-picker__action .btn').first().boundingBox())!
      const idCell = (await page.locator('.member-picker__results td.c-id').first().boundingBox())!
      expect(btn.y).toBeGreaterThan(idCell.y)
      expect(table.x + table.width - (btn.x + btn.width)).toBeLessThanOrEqual(20)
    }

    // 选中会员后：面板 v-show 收起，结果区没有主按钮，「更换会员」达到触控尺寸。
    await page.locator('.member-picker__results tbody tr').getByRole('button', { name: '选择' }).click()
    await expect(page).toHaveURL(/memberId=12$/)
    await expect(page.locator('.member-picker')).not.toBeVisible()
    await expect(page.locator('.btn-primary:visible')).toHaveCount(0)
    await expect(page.locator('.rec-card')).toHaveCount(1)
    for (const value of await heights(page, '.rec-member .btn')) expect(value).toBeGreaterThanOrEqual(44)
  })
}

test('推荐卡：课程名与分数两端对齐，课次小表在 390 宽折成卡片式且能找到列标题', async ({ page }) => {
  // 桌面档：头行是两端对齐的弹性排布——课程名贴头行左缘，推荐分数贴头行右缘。
  await page.setViewportSize({ width: 1440, height: 900 })
  await openRecommendations(page)
  const head = (await page.locator('.rec-card__head').boundingBox())!
  const name = (await page.locator('.rec-card__name').boundingBox())!
  const score = (await page.locator('.rec-card__score').boundingBox())!
  expect(name.x - head.x).toBeLessThan(2)
  expect(head.x + head.width - (score.x + score.width)).toBeLessThan(2)

  // 窄屏：课次小表折成卡片式——表头视觉隐藏但读屏仍按列名读到，教练与余位单元格带列名前缀。
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.locator('.rec-card__sessions thead')).toBeHidden()
  for (const col of ['时间', '教练', '场地', '余位', '操作']) {
    await expect(page.getByRole('columnheader', { name: col, exact: true })).toHaveCount(1)
  }
  const coachBefore = await page.locator('.rec-card__sessions td[data-label="教练"]').first()
    .evaluate(element => getComputedStyle(element, '::before').content)
  expect(coachBefore).toContain('教练')
  const roomBefore = await page.locator('.rec-card__sessions td.rec-card__room').first()
    .evaluate(element => getComputedStyle(element, '::before').content)
  expect(roomBefore).toContain('场地')
  const seatsBefore = await page.locator('.rec-card__seats').first()
    .evaluate(element => getComputedStyle(element, '::before').content)
  expect(seatsBefore).toContain('余位')
})

test('推荐页对比度：浅色与深色主题下正文、已满徽标、查看课次链接与次按钮配对达到 4.5:1', async ({ page }) => {
  // 涉及 .btn* 的配对先固定减少动效（test.use 在 Playwright 1.57 + Edge 通道下不生效，改用 emulateMedia，
  // 与「对比度：破坏性动作」用例同一写法）。
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await openRecommendations(page)
  // 正文与摘要行、脚注对各自底色；已满徽标与查看课次链接对卡片纸面；次按钮对它自己的底色。
  const pairs: ReadonlyArray<[foreground: string, background: string]> = [
    ['.rec-card__name', '.rec-card'], ['.rec-card__reason', '.rec-card'], ['.rec-card__score', '.rec-card'],
    ['.rec-summary__total', 'body'], ['.footnote', 'body'],
    ['.rec-card__seats .badge-muted', '.rec-card'],
    ['.rec-card__view', '.rec-card'],
    ['.btn-secondary', '.btn-secondary'],
  ]
  for (const [foreground, background] of pairs) {
    expect(await contrast(page, foreground, background), `浅色 ${foreground} 对 ${background}`).toBeGreaterThanOrEqual(4.5)
  }
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  for (const [foreground, background] of pairs) {
    expect(await contrast(page, foreground, background), `深色 ${foreground} 对 ${background}`).toBeGreaterThanOrEqual(4.5)
  }
})

test('课次详情页（前台角色）：返回链接指向课程推荐且触控尺寸达标', async ({ page }) => {
  // /sessions/:sessionId 对前台与管理员放开（本单元按验收放开员工角色）：返回链接按角色区分，前台与管理员回课程推荐页、会员回课程安排页、教练回我的课表。
  await signIn(page, RECEPTIONIST)
  await page.route(SESSION_DETAIL_URL, route => route.fulfill({ json: sessionRecord() }))
  await page.goto('/sessions/9001')
  await expect(page.locator('dl.kv')).toBeVisible()
  const back = page.getByRole('link', { name: '返回课程推荐' })
  await expect(back).toBeVisible()
  await expect(back).toHaveAttribute('href', '/front/recommendations')
  // 窄屏返回链接补足 44px 触控尺寸，与会员角色的返回链接同口径。
  await page.setViewportSize({ width: 390, height: 844 })
  expect((await heights(page, '.back'))[0]).toBeGreaterThanOrEqual(44)
  await expect(page.locator('.btn-primary:visible')).toHaveCount(0)
})

// ---------- 排课管理页与课次详情页动作区 ----------

// 创建课次表单的候选下拉与筛选条的教练、场地读这三类接口；给空页即可，布局断言不依赖候选内容。
const SCHEDULE_CANDIDATE_URLS = [/\/api\/courses(\?|$)/, /\/api\/coaches(\?|$)/, /\/api\/rooms(\?|$)/]

/** 排课管理页：管理员登录、拦列表与候选接口、进入页面并等表格出现。 */
async function openAdminSchedule(page: Page): Promise<void> {
  await signIn(page, ADMIN)
  await page.route(SESSION_LIST_URL, route => route.fulfill({ json: { items: SESSION_ROWS, total: SESSION_ROWS.length, page: 1, pageSize: 20 } }))
  for (const url of SCHEDULE_CANDIDATE_URLS) {
    await page.route(url, route => route.fulfill({ json: { items: [], total: 0, page: 1, pageSize: 100 } }))
  }
  await page.goto('/admin/sessions')
  await expect(page.locator('tbody tr')).toHaveCount(SESSION_ROWS.length)
}

for (const [width, height] of [[1440, 900], [1024, 768], [390, 844]] as const) {
  test(`排课管理页布局 ${width} 宽：无横向滚动、一页一个 h1 与主按钮、行高与触控尺寸、动作区按钮 ≥ 44px`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await openAdminSchedule(page)
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    // 表格形态下照会员列表的做法：单元格不折行、超宽的表格收进 .sheet 面板横向滚动，页面自身不横向滚动；
    // 390 宽折成卡片式后长文字折行，面板不应再出现横向滚动。
    if (width < 720) {
      const [sheetScroll, sheetClient] = await overflowPair(page, '.scheduling-main .sheet')
      expect(sheetScroll, `${width} 宽`).toBe(sheetClient)
    } else {
      // 表格确实超宽（长名称行把列撑宽），滚动收在列表面板里而不是把页面撑宽：面板能横向滚动，表格右缘超出面板可见右缘。
      const metrics = await page.evaluate(() => {
        const sheet = document.querySelector('.scheduling-main .sheet')!
        const table = sheet.querySelector('table.data')
        return {
          scrollWidth: sheet.scrollWidth,
          clientWidth: sheet.clientWidth,
          overflowX: getComputedStyle(sheet).overflowX,
          sheetRight: sheet.getBoundingClientRect().right,
          tableRight: table ? table.getBoundingClientRect().right : null,
        }
      })
      expect(metrics.scrollWidth, `${width} 宽面板 scrollWidth`).toBeGreaterThan(metrics.clientWidth)
      expect(metrics.overflowX, `${width} 宽面板 overflow-x`).toBe('auto')
      expect(metrics.tableRight!, `${width} 宽表格右缘`).toBeGreaterThan(metrics.sheetRight)
    }
    await expect(page.locator('h1')).toHaveCount(1)
    // 创建课次是本页唯一的主按钮，其余动作都是次按钮。
    await expect(page.locator('.btn-primary:visible')).toHaveCount(1)

    const rows = await heights(page, 'tbody tr')
    expect(rows, `${width} 宽`).toHaveLength(20)
    if (width >= 720) {
      // 数据里 index 1～3 是长课名、长教练名与长场地名：三列在表格形态下不折行，长名称行与其余行同为 48px。
      expect(rows).toEqual(rows.map(() => 48))
    } else {
      for (const row of rows) expect(row, `${width} 宽`).toBeGreaterThanOrEqual(48)
      await expect(page.locator('thead')).toBeHidden()
      // 表头只是视觉隐藏：读屏软件仍能按六个列名读值。
      for (const name of ['时间', '课程', '教练', '场地', '名额', '状态']) {
        await expect(page.getByRole('columnheader', { name })).toHaveCount(1)
      }
    }
    for (const selector of ['.btn:not(.btn-quiet)', '.input', '.select', '#app-sidebar nav a']) {
      for (const value of await heights(page, selector)) expect(value, `${width} 宽 ${selector}`).toBeGreaterThanOrEqual(44)
    }
    // 选中第一行：右侧所选课次卡出现，动作区按钮（学员名单、结束课次、取消课次）不低于 44px。
    // 课次详情页的动作区只对本课教练显示，管理员视角的动作区按钮在这里核对。
    await page.locator('tbody tr').first().click()
    await expect(page.getByText('所选课次')).toBeVisible()
    for (const value of await heights(page, '.scheduling-actions .btn')) expect(value, `${width} 宽动作区`).toBeGreaterThanOrEqual(44)
  })
}

test('课次详情页教练动作区：学员名单与结束课次按钮不低于 44px，页面无横向滚动', async ({ page }) => {
  await signIn(page, COACH)
  // 已下课的已排课课次：动作区出现且结束入口可用。
  await page.route(SESSION_DETAIL_URL, route => route.fulfill({ json: sessionRecord({ startsAt: '2020-01-05T02:00:00Z', endsAt: '2020-01-05T03:00:00Z' }) }))
  await page.goto('/sessions/9001')
  await expect(page.locator('section[aria-label="课次操作"]')).toBeVisible()

  const [scrollWidth, clientWidth] = await page.evaluate(() =>
    [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
  expect(scrollWidth).toBe(clientWidth)
  const buttons = await heights(page, 'section[aria-label="课次操作"] .btn')
  expect(buttons.length).toBe(2)
  for (const value of buttons) expect(value).toBeGreaterThanOrEqual(44)
  await expect(page.getByRole('button', { name: '结束课次' })).toBeEnabled()
})

// ---------- 销售订单：列表与详情页（订单查询 /front/orders 与详情） ----------

// 形状按合同的 SaleOrder 与 SaleOrderDetail；20 条正好一页。
const SALE_SOLD_AT = '2026-12-01T02:30:00Z'
const SALE_ORDERS = Array.from({ length: 20 }, (_, index) => ({
  id: String(301 + index),
  memberId: '12',
  kind: index % 3 === 2 ? 'lesson_package' : 'gym_card',
  totalAmount: index % 3 === 2 ? '3200.00' : '1280.00',
  soldAt: SALE_SOLD_AT,
  operatorId: '3',
}))
const SALE_LIST_URL = /\/api\/sale-orders(\?|$)/
const SALE_DETAIL_URL = /\/api\/sale-orders\//
const SALE_DETAIL = {
  order: { id: '301', memberId: '12', kind: 'lesson_package', totalAmount: '4480.00', soldAt: SALE_SOLD_AT, operatorId: '3' },
  items: [
    { id: '351', saleOrderId: '301', kind: 'lesson_package', productId: '21', productName: '体态改善 10 节私教课包', quantity: 1, unitPrice: '3200.00', lineAmount: '3200.00' },
    { id: '352', saleOrderId: '301', kind: 'gym_card', productId: '11', productName: '十次入场卡', quantity: 1, unitPrice: '1280.00', lineAmount: '1280.00' },
  ],
  payment: { id: '401', saleOrderId: '301', memberId: '12', amount: '4480.00', method: 'transfer', paidAt: SALE_SOLD_AT, operatorId: '3' },
  gymCards: [
    {
      kind: 'visit', id: '501', memberId: '12', productId: '11', name: '十次入场卡',
      totalEntries: 10, remainingEntries: 10, status: 'active',
      origin: { originKind: 'purchase', saleOrderId: '301', saleItemId: '352' }, createdAt: SALE_SOLD_AT, updatedAt: SALE_SOLD_AT,
    },
    {
      kind: 'duration', id: '502', memberId: '12', productId: '12', name: '单月健身卡',
      validDays: 30, startPolicy: 'append', validFrom: '2026-12-06', validUntil: '2027-01-05', status: 'active',
      origin: { originKind: 'gift', giftGrantId: '601', triggerSaleOrderId: '301', triggerSaleItemId: '351', giftRuleId: '71' },
      createdAt: SALE_SOLD_AT, updatedAt: SALE_SOLD_AT,
    },
  ],
  lessonPackages: [
    {
      id: '801', memberId: '12', productId: '21', saleOrderId: '301', saleItemId: '351', name: '体态改善 10 节私教课包',
      totalLessons: 10, remainingLessons: 10, reservedLessons: 0, validFrom: '2026-12-06', validUntil: null, status: 'active',
      createdAt: SALE_SOLD_AT, updatedAt: SALE_SOLD_AT,
    },
  ],
  giftGrants: [
    { id: '601', memberId: '12', triggerSaleOrderId: '301', triggerSaleItemId: '351', giftRuleId: '71', sequence: 1, gymCardId: '502', grantedAt: SALE_SOLD_AT },
  ],
}

/** 订单列表页：按前台角色登录、拦截订单接口、进入页面并等记录出现。 */
async function openOrderList(page: Page, path = '/front/orders'): Promise<void> {
  await signIn(page, RECEPTIONIST)
  await page.route(SALE_LIST_URL, route => route.fulfill({ json: { items: SALE_ORDERS, total: 128, page: 1, pageSize: 20 } }))
  await page.goto(path)
  await expect(page.locator('tbody tr')).toHaveCount(20)
}

/** 订单详情页：按前台角色登录、拦截详情接口、进入页面并等键值面板出现。 */
async function openOrderDetail(page: Page, path = '/front/orders/301'): Promise<void> {
  await signIn(page, RECEPTIONIST)
  await page.route(SALE_DETAIL_URL, route => route.fulfill({ json: SALE_DETAIL }))
  await page.goto(path)
  await expect(page.locator('dl.kv').first()).toBeVisible()
}

test('订单列表页布局 1440 / 1024 / 390 宽：无横向滚动、一个 h1、没有主按钮、按钮与输入不低于 44px、分段项不低于 42px、表格行 48px', async ({ page }) => {
  await openOrderList(page)
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    // 只读页面不设页面级主按钮：「查询」与「详情」用次按钮样式。
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.locator('.btn-primary:visible')).toHaveCount(0)
    // 筛选条里的编号输入与按钮不低于 44px；种类分段沿用共用分段条，42px 高（与会员页分段同款）。
    for (const value of await heights(page, '.order-filters .input, .order-filters .btn')) {
      expect(value, `${width} 宽筛选控件`).toBeGreaterThanOrEqual(44)
    }
    for (const value of await heights(page, '.order-filters .seg button')) {
      expect(value, `${width} 宽分段项`).toBeGreaterThanOrEqual(42)
    }
    for (const value of await heights(page, 'tbody tr')) expect(value, `${width} 宽表格行`).toBeGreaterThanOrEqual(48)
    // 窄屏卡片式布局：表头视觉隐藏但仍在无障碍树里，会员编号前带 CSS 生成的列名。
    if (width < 720) {
      await expect(page.locator('thead th', { hasText: '会员编号' })).toBeAttached()
      const label = await page.locator('tbody tr td.c-member').first().evaluate(element => getComputedStyle(element, '::before').content)
      expect(label, `${width} 宽会员编号列名`).toContain('会员编号')
    }
  }
})

// ── 产品管理（健身卡产品与私教课包产品）：页面渲染在真实样式上的核对。数据仍是拦截返回的固定形状。──
const PRODUCT_ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const PRODUCT_STAMP = '2026-12-01T02:00:00Z'
const PRODUCT_DURATION = {
  kind: 'duration', id: '12', name: '30 天期限卡', price: '399.00', validDays: 30,
  startPolicy: 'immediate', isSaleEnabled: true, isGiftEnabled: true, createdAt: PRODUCT_STAMP, updatedAt: PRODUCT_STAMP,
}
const PRODUCT_GYM_LIST_URL = /\/api\/gym-card-products(\?|$)/
const PRODUCT_GYM_DETAIL_URL = /\/api\/gym-card-products\/\d+$/

test('产品列表页：一个 h1 与一个主按钮，筛选控件与分页按钮 44px、分段项 42px，表头与正文对比度浅深两主题达标', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await signIn(page, PRODUCT_ADMIN)
  // 25 条两页，让分页条出现；第一条停售，让两种销售状态徽标都在表格里。
  const items = Array.from({ length: 20 }, (_, index) => ({ ...PRODUCT_DURATION, id: String(20 + index), name: `期限卡 ${index}`, isSaleEnabled: index !== 0 }))
  await page.route(PRODUCT_GYM_LIST_URL, route => route.fulfill({ json: { items, total: 25, page: 1, pageSize: 20 } }))
  await page.goto('/admin/products')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  // 销售状态下拉立即生效，让筛选条出现「清除筛选」（低调按钮对页面底色的对比度单独核对）。
  await page.getByLabel('销售状态').selectOption('true')
  await expect(page.locator('tbody tr')).toHaveCount(20)

  await expect(page.locator('h1')).toHaveCount(1)
  await expect(page.locator('.btn-primary')).toHaveCount(1)
  const controls = [
    ...await heights(page, '.product-filters .input'),
    ...await heights(page, '.product-filters .select'),
    // 低调按钮（清除筛选）按设计是 32px，与全局用例一样不在 44px 之列；它对页面底色的对比度在下面单独核对。
    ...await heights(page, '.product-filters .btn:not(.btn-quiet)'),
    ...await heights(page, '.pager button'),
    ...await heights(page, '.pager .select'),
  ]
  for (const [index, height] of controls.entries()) {
    expect(height, `控件 ${index} 高度 ${height}`).toBeGreaterThanOrEqual(44)
  }
  // 一级类别分段与全局分段同一口径：分段项 42px（含 1px 外框），不与 44px 控件混同。
  for (const value of await heights(page, '.product-type-seg .seg button')) expect(value).toBeGreaterThanOrEqual(42)

  // 1024 宽表格不超出工作面：表格面板内没有横向溢出，最后一列不被裁。
  await page.setViewportSize({ width: 1024, height: 900 })
  const [sheetScroll, sheetClient] = await page.locator('.table-block .sheet').evaluate(element =>
    [element.scrollWidth, element.clientWidth] as [number, number])
  expect(sheetScroll, '1024 宽表格面板无横向溢出').toBe(sheetClient)

  const listPairs: ReadonlyArray<[foreground: string, background: string]> = [
    ['thead th', '.sheet'],
    ['tbody td', '.sheet'],
    ['tbody .badge-ok', '.sheet'],
    ['tbody .badge-off', '.sheet'],
    ['.product-filters .btn-quiet', 'body'],
  ]
  for (const [foreground, background] of listPairs) {
    expect(await contrast(page, foreground, background), `产品列表浅色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  for (const [foreground, background] of listPairs) {
    expect(await contrast(page, foreground, background), `产品列表深色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }
})

test('产品详情页：停售与停用赠送是红字次按钮，价格用数字窄体，状态徽标与标签对比度浅深两主题达标', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await signIn(page, PRODUCT_ADMIN)
  await page.route(PRODUCT_GYM_DETAIL_URL, route => route.fulfill({ json: PRODUCT_DURATION }))
  await page.goto('/admin/products/gym-card/12')
  await expect(page.locator('.product-identity__name')).toHaveText('30 天期限卡')

  // 销售中且可赠送：两个动作按钮都是红字次按钮（.btn-danger 层级同 .btn-secondary，实色红只在确认对话框）。
  const actionClasses = await page.locator('.product-action button').evaluateAll(elements => elements.map(element => element.className))
  expect(actionClasses).toHaveLength(2)
  for (const className of actionClasses) expect(className).toContain('btn-danger')

  // 价格与编号用随包分发的窄体数字字体。
  const priceFont = await page.locator('dl.kv dd.num').first().evaluate(element => getComputedStyle(element).fontFamily)
  expect(priceFont).toContain('Barlow Condensed')

  // 正常态「修改条款」是本页唯一的主按钮；左纸面是单列（标识区与键值表上下堆叠，不被共享两列规则拆开）。
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  const leftColumnCount = await page.locator('.sheet.detail--stack').evaluate(element =>
    getComputedStyle(element).gridTemplateColumns.split(' ').filter(value => value !== '').length)
  expect(leftColumnCount, '详情页左纸面单列').toBe(1)

  const detailPairs: ReadonlyArray<[foreground: string, background: string]> = [
    ['.product-identity__name', '.sheet'],
    ['.product-identity__meta .badge-muted', '.sheet'],
    ['.product-identity__id', '.sheet'],
    ['dl.kv dt', '.sheet'],
    ['dl.kv dd', '.sheet'],
    ['dl.kv .badge-ok', '.sheet'],
    ['.product-action__label', '.sheet'],
    ['.product-action .badge-ok', '.sheet'],
    ['.footnote', 'body'],
  ]
  for (const [foreground, background] of detailPairs) {
    expect(await contrast(page, foreground, background), `产品详情浅色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  for (const [foreground, background] of detailPairs) {
    expect(await contrast(page, foreground, background), `产品详情深色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }
})

test('产品建档页：主按钮唯一，必填标记与行内错误可读，两级分段项 42px', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await signIn(page, PRODUCT_ADMIN)
  // 建档页自己不发列表请求；POST 走空表单提交时不会发生，仍拦住避免意外出网。
  await page.route(PRODUCT_GYM_LIST_URL, route => route.fulfill({ json: { items: [], total: 0, page: 1, pageSize: 20 } }))
  await page.goto('/admin/products/new')
  await expect(page.getByRole('heading', { level: 1, name: '新建产品' })).toBeVisible()

  await expect(page.locator('h1')).toHaveCount(1)
  await expect(page.locator('.btn-primary')).toHaveCount(1)
  const segments = await heights(page, '.product-type-seg .seg button')
  for (const [index, height] of segments.entries()) {
    expect(height, `分段按钮 ${index} 高度 ${height}`).toBeGreaterThanOrEqual(42)
  }

  // 空表单提交出行内错误：错误行与必填标记对表单纸面可读。字段外壳有错误时帮助让位给错误，
  // 所以这里量的是价格字段的错误行（帮助文本的对比度由会员页同款外壳的用例核对）。
  await page.getByRole('button', { name: '创建产品' }).click()
  await expect(page.locator('#product-name-error')).toBeVisible()
  expect(await contrast(page, '#product-name-error', '.sheet')).toBeGreaterThanOrEqual(4.5)
  expect(await contrast(page, '.form__legend', '.sheet')).toBeGreaterThanOrEqual(4.5)
  expect(await contrast(page, '#product-price-error', '.sheet')).toBeGreaterThanOrEqual(4.5)
})

// ── 赠卡规则（列表 / 详情 / 新建）：页面渲染在真实样式上的核对。数据仍是拦截返回的固定形状。──
const GIFT_STAMP = '2026-12-01T02:00:00Z'
const GIFT_DURATION = {
  kind: 'duration', id: '12', name: '30 天期限卡', price: '399.00', validDays: 30,
  startPolicy: 'immediate', isSaleEnabled: true, isGiftEnabled: true, createdAt: GIFT_STAMP, updatedAt: GIFT_STAMP,
}
const GIFT_PACKAGE = {
  id: '21', name: '10 节私教课包', price: '2999.00', lessonCredits: 10, validDays: null,
  isSaleEnabled: true, createdAt: GIFT_STAMP, updatedAt: GIFT_STAMP,
}
const GIFT_RULES_LIST_URL = /\/api\/gift-rules(\?|$)/
const GIFT_RULE_DETAIL_URL = /\/api\/gift-rules\/\d+$/

/** 拦截两类产品列表（名称聚合与候选选择共用），一页内返回全部。 */
async function routeGiftDirectory(page: Page): Promise<void> {
  await page.route(/\/api\/gym-card-products(\?|$)/, route =>
    route.fulfill({ json: { items: [GIFT_DURATION], total: 1, page: 1, pageSize: 100 } }))
  await page.route(/\/api\/lesson-package-products(\?|$)/, route =>
    route.fulfill({ json: { items: [GIFT_PACKAGE], total: 1, page: 1, pageSize: 100 } }))
}

test('赠卡规则列表页：一个 h1 与一个主按钮，筛选控件与分页按钮 44px，表头与徽标对比度浅深两主题达标', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await signIn(page, ADMIN)
  // 25 条两页，让分页条出现；第一条停用，让两种状态徽标都在表格里。
  const first = { id: '31', triggerProductId: '21', rewardGymCardProductId: '12', rewardQuantity: 1, activationPolicy: 'immediate', version: 2, isActive: true, createdAt: GIFT_STAMP, updatedAt: GIFT_STAMP }
  const second = { ...first, id: '30', version: 1, isActive: false }
  const items = Array.from({ length: 20 }, (_, index) => (index === 0 ? first : index === 1 ? second : { ...first, id: String(50 + index), version: index } ))
  await page.route(GIFT_RULES_LIST_URL, route => route.fulfill({ json: { items, total: 25, page: 1, pageSize: 20 } }))
  await routeGiftDirectory(page)
  await page.goto('/admin/gift-rules')
  await expect(page.locator('tbody tr')).toHaveCount(20)

  await expect(page.locator('h1')).toHaveCount(1)
  await expect(page.locator('.btn-primary')).toHaveCount(1)
  await expect(page.locator('.gift-filters .btn-primary')).toHaveText('新建规则')
  const controls = [
    ...await heights(page, '.gift-filters .input'),
    ...await heights(page, '.gift-filters .select'),
    ...await heights(page, '.gift-filters .btn:not(.btn-quiet)'),
    ...await heights(page, '.pager button'),
    ...await heights(page, '.pager .select'),
  ]
  for (const [index, height] of controls.entries()) {
    expect(height, `控件 ${index} 高度 ${height}`).toBeGreaterThanOrEqual(44)
  }

  // 1024 宽表格不超出工作面：表格面板内没有横向溢出，最后一列不被裁。
  await page.setViewportSize({ width: 1024, height: 900 })
  const [sheetScroll, sheetClient] = await page.locator('.table-block .sheet').evaluate(element =>
    [element.scrollWidth, element.clientWidth] as [number, number])
  expect(sheetScroll, '1024 宽表格面板无横向溢出').toBe(sheetClient)

  const pairs: ReadonlyArray<[foreground: string, background: string]> = [
    ['thead th', '.sheet'],
    ['tbody td', '.sheet'],
    ['tbody .badge-ok', '.sheet'],
    ['tbody .badge-off', '.sheet'],
    ['.footnote', 'body'],
  ]
  for (const [foreground, background] of pairs) {
    expect(await contrast(page, foreground, background), `规则列表浅色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  for (const [foreground, background] of pairs) {
    expect(await contrast(page, foreground, background), `规则列表深色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }
})

test('赠卡规则详情页：停用为红字次按钮，编号与版本用数字窄体，两栏 0.618 : 1（1440）且窄屏单列，对比度浅深两主题达标', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await signIn(page, ADMIN)
  const rule = { id: '31', triggerProductId: '21', rewardGymCardProductId: '12', rewardQuantity: 1, activationPolicy: 'immediate', version: 2, isActive: true, createdAt: GIFT_STAMP, updatedAt: GIFT_STAMP }
  await page.route(GIFT_RULE_DETAIL_URL, route => route.fulfill({ json: rule }))
  await page.route(GIFT_RULES_LIST_URL, route => route.fulfill({ json: { items: [rule, { ...rule, id: '30', version: 1, isActive: false }], total: 2, page: 1, pageSize: 20 } }))
  await routeGiftDirectory(page)
  await page.goto('/admin/gift-rules/31')
  await expect(page.locator('dl.kv')).toBeVisible()

  // 停用是红字次按钮（实色红只在确认对话框）；正常态「替换出新版本」是本页唯一的主按钮。
  const stopButton = page.locator('.gift-actions button', { hasText: '停用' })
  await expect(stopButton).toHaveClass(/btn-danger/)
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await expect(page.locator('.btn-primary:visible')).toHaveText('替换出新版本')

  // 编号与版本用随包分发的窄体数字字体。
  const idFont = await page.locator('.product-identity__id .num').first().evaluate(element => getComputedStyle(element).fontFamily)
  expect(idFont).toContain('Barlow Condensed')

  for (const width of [1440, 900]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth, `${width} 宽无横向滚动`).toBe(clientWidth)
    const [left, right] = await page.locator('.gift-detail-grid > .sheet').evaluateAll(elements =>
      elements.map(element => (element as HTMLElement).getBoundingClientRect().width))
    if (width === 1440) {
      // 条款纸面与操作面板按 0.618 : 1 分栏，容差约 1%。
      expect(left / right, '1440 宽两栏比例').toBeCloseTo(0.618, 2)
    } else {
      // 1200 以下折成单列：操作面板在条款纸面下方。
      const [leftBottom, rightTop] = await page.locator('.gift-detail-grid > .sheet').evaluateAll(elements =>
        elements.map(element => (element as HTMLElement).getBoundingClientRect().bottom))
      expect(leftBottom, '900 宽单列且操作面板在下方').toBeLessThanOrEqual(rightTop)
    }
  }

  const pairs: ReadonlyArray<[foreground: string, background: string]> = [
    ['.product-identity__name', '.sheet'],
    ['.product-identity__meta .badge-ok', '.sheet'],
    ['.product-identity__id', '.sheet'],
    ['dl.kv dt', '.sheet'],
    ['dl.kv dd', '.sheet'],
    ['.gift-actions .product-action__label', '.sheet'],
    ['.gift-history__title', 'body'],
    ['.gift-history__here', '.sheet'],
    ['.footnote', 'body'],
  ]
  for (const [foreground, background] of pairs) {
    expect(await contrast(page, foreground, background), `规则详情浅色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  for (const [foreground, background] of pairs) {
    expect(await contrast(page, foreground, background), `规则详情深色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }
})

test('赠卡规则新建页：主按钮唯一，必填标记与行内错误可读，候选行与策略项 44px', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await signIn(page, ADMIN)
  await page.route(GIFT_RULES_LIST_URL, route => route.fulfill({ json: { items: [], total: 0, page: 1, pageSize: 20 } }))
  await routeGiftDirectory(page)
  await page.goto('/admin/gift-rules/new')
  await expect(page.getByRole('heading', { level: 1, name: '新建赠卡规则' })).toBeVisible()

  await expect(page.locator('h1')).toHaveCount(1)
  await expect(page.locator('.btn-primary')).toHaveCount(1)
  // 候选行与激活策略选项都是可点控件：不低于 44px。
  for (const value of await heights(page, '.gift-picker__row')) expect(value, '候选行').toBeGreaterThanOrEqual(44)
  for (const value of await heights(page, '.gift-policy__option')) expect(value, '策略选项').toBeGreaterThanOrEqual(44)
  for (const value of await heights(page, '.gift-picker__search .input')) expect(value, '候选搜索框').toBeGreaterThanOrEqual(44)

  // 空表单提交出行内错误：两个选择器的错误行与必填说明对表单纸面可读。
  await page.getByRole('button', { name: '创建规则' }).click()
  await expect(page.locator('#gift-trigger-error')).toBeVisible()
  await expect(page.locator('#gift-reward-error')).toBeVisible()
  for (const selector of ['#gift-trigger-error', '#gift-reward-error', '.form__legend']) {
    expect(await contrast(page, selector, '.sheet'), `${selector} 对表单纸面`).toBeGreaterThanOrEqual(4.5)
  }
})

// ===== 教练管理页（/admin/coaches，只对管理员开放） =====
const COACH_ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const COACH_CREATED = '2026-10-19T02:00:00Z'
// 形状按合同 CoachView；前三位固定：启用、停用、40 个汉字的姓名，其余补足 20 行（total 41）。
const COACH_PROFILE_ROWS = [
  { id: '5', name: '陈一', phone: '13812345344', isActive: true, createdAt: COACH_CREATED, updatedAt: COACH_CREATED },
  { id: '7', name: '陈二', phone: null, isActive: false, createdAt: COACH_CREATED, updatedAt: COACH_CREATED },
  { id: '9', name: '龙'.repeat(40), phone: null, isActive: true, createdAt: COACH_CREATED, updatedAt: COACH_CREATED },
  ...Array.from({ length: 17 }, (_, index) => ({
    id: String(20 + index),
    name: `教练${index}`,
    phone: index % 3 === 1 ? null : `1390000${String(1000 + index)}`,
    isActive: index % 4 !== 3,
    createdAt: COACH_CREATED,
    updatedAt: COACH_CREATED,
  })),
]
const COACH_PAGE = { items: COACH_PROFILE_ROWS, total: 41, page: 1, pageSize: 20 }
const COACH_LIST_URL = /\/api\/coaches(\?|$)/
const COACH_DETAIL_URL = /\/api\/coaches\//
// 建档结果未知时自动按请求编号核实的地址；挂在第一个路由（LIST）上处理 503。
const COACH_BY_REQUEST_URL = /\/api\/coaches\/by-request\//
// 启停 POST 的地址；它的处理器要注册在通用的列表与详情拦截之后（后注册的先匹配）。
const COACH_ACTIVE_URL = /\/api\/coaches\/\d+\/active$/

/** 登录管理员、拦截列表返回第一页 20 行（total 41），进入教练管理页。 */
async function openCoachList(page: Page): Promise<void> {
  await signIn(page, COACH_ADMIN)
  await page.route(COACH_LIST_URL, route => route.fulfill({ json: COACH_PAGE }))
  await page.goto('/admin/coaches')
  await expect(page.locator('tbody tr')).toHaveCount(20)
}

/** 点表格第 index 行打开详情面板，等键值区出现。 */
async function openCoachDetail(page: Page, index: number): Promise<void> {
  await page.locator('tbody tr').nth(index).click()
  await expect(page.locator('.coach-panel .kv')).toBeVisible()
}

test('教练列表页布局 1440 / 1024 / 390 宽：无横向滚动、一页一个 h1、筛选条控件 ≥ 44px', async ({ page }) => {
  for (const [width, height] of [[1440, 900], [1024, 768], [390, 844]] as const) {
    await page.setViewportSize({ width, height })
    await openCoachList(page)
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)

    const rows = await heights(page, 'tbody tr')
    expect(rows).toHaveLength(20)
    if (width >= 720) {
      expect(rows).toEqual(rows.map(() => 48))
      expect(await heights(page, 'thead th')).toEqual([40, 40, 40, 40, 40])
    } else {
      for (const row of rows) expect(row).toBeGreaterThanOrEqual(48)
      // 表头只是视觉隐藏：读屏软件仍能按列名读值，按角色还能找到列标题。
      await expect(page.locator('thead')).toBeHidden()
      await expect(page.getByRole('columnheader', { name: '姓名' })).toHaveCount(1)
    }

    // 筛选条触控目标：输入与按钮 44px；分段项 42px 加 1px 外框（与会员列表同一口径）。
    for (const selector of ['.filters .input', '.filters .btn:not(.btn-quiet)']) {
      for (const value of await heights(page, selector)) expect(value, selector).toBeGreaterThanOrEqual(44)
    }
    for (const value of await heights(page, '.filters .seg button')) expect(value).toBeGreaterThanOrEqual(42)
    expect((await heights(page, '.filters .seg'))[0]).toBeGreaterThanOrEqual(44)
  }
})

test('教练新建面板布局 1440 / 1024 / 390 宽：一页一个 h1 与主按钮、控件 ≥ 44px、提示条单列与输入同宽两列横跨', async ({ page }) => {
  await signIn(page, COACH_ADMIN)
  await page.route(COACH_LIST_URL, route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: COACH_PAGE })
    return route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
  })
  // 核实一直挂着不返回：提示条停在「正在核对」态，主按钮仍是「重新确认」。
  await page.route(COACH_BY_REQUEST_URL, route => new Promise<void>(() => {}))
  await page.goto('/admin/coaches')
  await expect(page.locator('tbody tr')).toHaveCount(20)
  await page.getByRole('button', { name: '新建教练', exact: true }).click()
  await expect(page.locator('form.coach-create')).toBeVisible()

  /** primary 是当前唯一主按钮的文字：表单态是「创建教练」，待核实态换成提示条里的「重新确认」。 */
  const checkLayout = async (width: number, primary: string) => {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
    await expect(page.locator('.btn-primary:visible')).toHaveText(primary)
    for (const value of await heights(page, 'form.coach-create .btn:not(.btn-quiet)')) expect(value).toBeGreaterThanOrEqual(44)
    expect(await heights(page, 'form.coach-create .input')).toEqual([44, 44])
    // 两个字段上下排布；字段内按「标签 → 帮助 → 输入」，有错误时帮助让位。
    const fields = page.locator('form.coach-create .field')
    await expect(fields).toHaveCount(2)
    const boxes = await fields.evaluateAll(elements => elements.map(element => (element as HTMLElement).getBoundingClientRect().toJSON()))
    expect(boxes[0]!.bottom).toBeLessThanOrEqual(boxes[1]!.top)
    for (const field of [fields.nth(0), fields.nth(1)]) {
      const label = (await field.locator('.field__label').boundingBox())!
      const input = (await field.locator('.input').boundingBox())!
      const hint = await field.locator('.field__hint').count() ? await field.locator('.field__hint').boundingBox() : null
      expect(label.y + label.height).toBeLessThanOrEqual(hint ? hint.y : input.y)
      if (hint) expect(hint.y + hint.height).toBeLessThanOrEqual(input.y)
      expect(label.x).toBe(input.x)
    }
    // 必填说明在第一个字段上方，按钮区在最后一个字段下方。
    const legend = (await page.locator('form.coach-create .form__legend').boundingBox())!
    expect(legend.y + legend.height).toBeLessThanOrEqual(boxes[0]!.top)
    const actions = (await page.locator('form.coach-create .form__actions').boundingBox())!
    expect(actions.y).toBeGreaterThanOrEqual(boxes[1]!.bottom)
  }

  // 空提交：姓名字段出现错误说明，帮助让位。
  await page.getByRole('button', { name: '创建教练', exact: true }).click()
  await expect(page.locator('form.coach-create .field__error')).toHaveCount(1)
  for (const width of [1440, 1024, 390]) await checkLayout(width, '创建教练')

  // 结果未知停在待核实：主按钮换成提示条里的「重新确认」。
  await page.locator('form.coach-create input[name="name"]').fill('陈一')
  await page.getByRole('button', { name: '创建教练', exact: true }).click()
  await expect(page.locator('form.coach-create .notice--warn')).toBeVisible()
  for (const width of [1440, 1024, 390]) {
    await checkLayout(width, '重新确认')
    const notice = (await page.locator('form.coach-create .notice').boundingBox())!
    const input = (await page.locator('form.coach-create input[name="name"]').boundingBox())!
    // 待核实提示条的按钮行在正文下方另起一行：正文占满一行，不再被动作按钮挤窄。
    const noticeParts = await page.evaluate(() => {
      const bar = document.querySelector('form.coach-create .notice')!
      const text = bar.querySelector('.notice__text')!.getBoundingClientRect()
      const actionRow = bar.querySelector('.notice__actions')!.getBoundingClientRect()
      return { textBottom: text.bottom, actionTop: actionRow.top }
    })
    expect(noticeParts.actionTop, `${width} 宽提示条按钮行在正文下方`).toBeGreaterThanOrEqual(noticeParts.textBottom - 0.5)
    if (width >= 720) {
      // 两列布局（720 起，1024 与 1440 都在其中）：提示条横跨主列与说明列，与卡片内容区同宽，比主列里的输入框宽。
      const content = await page.locator('form.coach-create').evaluate(form => {
        const element = form as HTMLElement
        const style = getComputedStyle(element)
        return element.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)
      })
      expect(Math.abs(notice.width - content), `${width} 宽提示条横跨两列`).toBeLessThan(1)
      expect(notice.width - input.width, `${width} 宽提示条宽于主列输入`).toBeGreaterThan(1)
      // 主列与说明栏按黄金比例分列（1 : 0.618），说明栏在主列右侧。
      const columns = await page.evaluate(() => {
        const form = document.querySelector('form.coach-create') as HTMLElement
        const main = form.querySelector('.coach-form__main') as HTMLElement
        const aside = form.querySelector('.coach-form__aside') as HTMLElement
        return {
          mainRight: main.getBoundingClientRect().right,
          asideLeft: aside.getBoundingClientRect().left,
          ratio: main.clientWidth / aside.clientWidth,
        }
      })
      expect(columns.asideLeft - columns.mainRight, `${width} 宽说明栏在主列右侧`).toBeGreaterThanOrEqual(24)
      expect(Math.abs(columns.ratio - 1 / 0.618), `${width} 宽两列黄金比例`).toBeLessThan(0.01)
    } else {
      // 单列布局（719 以下）：提示条与输入框同宽（都在卡片的内边距里），不会被动作按钮挤窄。
      expect(Math.abs(notice.width - input.width), `${width} 宽提示条与输入同宽`).toBeLessThan(1)
    }
  }
})

test('订单详情页布局 1440 / 1024 / 390 宽：无横向滚动、一个 h1、没有主按钮、各节表格与按钮触控达标', async ({ page }) => {
  await openOrderDetail(page)
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.locator('.btn-primary:visible')).toHaveCount(0)
    for (const value of await heights(page, '.btn')) expect(value, `${width} 宽按钮`).toBeGreaterThanOrEqual(44)
    for (const value of await heights(page, '.order-items tbody tr, .order-cards tbody tr, .order-packages tbody tr, .order-grants tbody tr')) {
      expect(value, `${width} 宽表格行`).toBeGreaterThanOrEqual(48)
    }
    // 窄屏卡片式布局：销售项目表头视觉隐藏但仍在无障碍树里，数量前带 CSS 生成的列名。
    if (width < 720) {
      await expect(page.locator('.order-items thead th', { hasText: '数量' })).toBeAttached()
      const label = await page.locator('.order-items tbody td.c-qty').first().evaluate(element => getComputedStyle(element, '::before').content)
      expect(label, `${width} 宽数量列名`).toContain('数量')
    }
  }
})

test('教练详情面板布局 1440 / 1024 / 390 宽：键值按断点排布、动作按钮 ≥ 44px', async ({ page }) => {
  await page.route(COACH_DETAIL_URL, route => route.fulfill({ json: COACH_PROFILE_ROWS[1] }))
  await openCoachList(page)
  await openCoachDetail(page, 1)
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    // 键值两列（与会员详情同一个 .kv 类，断点行为一致）：各键左缘对齐，值在键的右侧。
    expect(new Set(await edges(page, '.coach-panel .kv dt', 'left')).size).toBe(1)
    const firstDt = (await page.locator('.coach-panel .kv dt').first().boundingBox())!
    const firstDd = (await page.locator('.coach-panel .kv dd').first().boundingBox())!
    expect(firstDd.x).toBeGreaterThan(firstDt.x)
    // 动作按钮三个宽度下都 ≥ 44px；≤719 时「收起」由窄屏规则补足到触控高度。
    for (const value of await heights(page, '.coach-panel__actions .btn')) expect(value, '.coach-panel__actions .btn').toBeGreaterThanOrEqual(44)
  }
  // 停用教练的详情里主按钮是「恢复教练」。
  await expect(page.locator('.coach-panel .btn-primary:visible')).toHaveCount(1)
  await expect(page.locator('.coach-panel .btn-primary:visible')).toHaveText('恢复教练')
  // 启用教练的详情里没有主按钮：「停用教练」按样式表约定用次按钮，不用实色红。
  await page.route(COACH_DETAIL_URL, route => route.fulfill({ json: COACH_PROFILE_ROWS[0] }))
  await page.getByRole('button', { name: '收起', exact: true }).click()
  await openCoachDetail(page, 0)
  await expect(page.locator('.coach-panel .badge')).toHaveText('启用')
  await expect(page.locator('.coach-panel .btn-primary')).toHaveCount(0)
})

test('教练管理页一页只有一个主按钮：列表在筛选条、新建面板在表单、编辑态是保存', async ({ page }) => {
  await page.route(COACH_DETAIL_URL, route => route.fulfill({ json: COACH_PROFILE_ROWS[0] }))
  await openCoachList(page)
  // 有数据的列表：主按钮是筛选条上的「新建教练」。
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await expect(page.locator('.filters .btn-primary')).toHaveText('新建教练')

  // 新建面板：主按钮是表单的「创建教练」。
  await page.getByRole('button', { name: '新建教练', exact: true }).click()
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await expect(page.locator('form.coach-create .btn-primary')).toHaveText('创建教练')
  await page.getByRole('button', { name: '取消', exact: true }).click()
  await expect(page.locator('form.coach-create')).toHaveCount(0)

  // 编辑态：主按钮是「保存」。
  await openCoachDetail(page, 0)
  await page.getByRole('button', { name: '修改资料', exact: true }).click()
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await expect(page.locator('form.coach-edit .btn-primary')).toHaveText('保存')
  // 恢复的确认对话框打开时不计数：对话框的「取消」也是主按钮（模态期间页面其余部分不可达）。
})

test('教练管理页焦点环：表格行画墨黑 2px 实线且落在行内，面板标题可聚焦', async ({ page }) => {
  await page.route(COACH_DETAIL_URL, route => route.fulfill({ json: COACH_PROFILE_ROWS[0] }))
  await openCoachList(page)
  const row = page.locator('.coach-table tbody tr').first()
  await row.focus()
  await expect(row).toBeFocused()
  expect(await outline(page, '.coach-table tbody tr')).toEqual(['solid', '2px', 'rgb(0, 0, 0)'])
  // 焦点环画在行内侧：外层 .sheet 为了圆角裁切溢出，画在外面会被裁掉左右两侧。
  expect(await row.evaluate(element => getComputedStyle(element).outlineOffset)).toBe('-2px')

  await row.click()
  await expect(page.locator('.coach-panel')).toBeVisible()
  await expect(page.locator('.coach-panel h2')).toBeFocused()
})

// 教练详情面板（.sheet 底）上的键值、徽标、次按钮与提示条，以及新建面板的帮助、字段错误与顶部错误。
const COACH_CONTRAST_PAIRS: ReadonlyArray<[foreground: string, background: string]> = [
  ['.coach-panel .kv dt', '.coach-panel'],
  ['.coach-panel .kv dd', '.coach-panel'],
  ['.coach-panel .badge-ok', '.coach-panel'],
  ['.coach-panel .badge-muted', '.coach-panel'],
  ['.coach-panel .btn-secondary', '.coach-panel .btn-secondary'],
  ['.coach-panel .notice--ok', '.coach-panel .notice--ok'],
  ['.coach-panel .notice--warn', '.coach-panel .notice--warn'],
  ['.coach-create .field__hint', '.coach-create'],
  ['.coach-create .field__error', '.coach-create'],
  ['.coach-create .notice--err', '.coach-create .notice--err'],
]

/** 从配对表里挑出当前这一步要量的选择器。 */
function pickPairs(selectors: string[]): ReadonlyArray<[string, string]> {
  return COACH_CONTRAST_PAIRS.filter(([foreground]) => selectors.includes(foreground))
}

/**
 * 把教练页的对比度配对分步摆出来，每摆出一组就交给 check 量：
 * 停用教练详情（键值、停用徽标、次按钮）→ 恢复成功（成功提示、启用徽标）→ 再停用遇到结果未知停在待核实（警告条）
 * → 新建面板（帮助 → 字段错误 → 顶部错误；后两者不同时出现，分两步量）。
 */
async function walkCoachContrastTargets(
  page: Page,
  check: (pairs: ReadonlyArray<[string, string]>) => Promise<void>,
  options: { dark?: boolean } = {},
): Promise<void> {
  // 详情按流程返回「当前是否启用」：恢复成功后置为启用，停用回 503 时不改。
  // 停用待核实的自动核实因此拿到「仍启用」，与目标不一致，停在待核实的警告条，用例才量得到它。
  let active = false
  await page.route(COACH_DETAIL_URL, route => route.fulfill({ json: { ...COACH_PROFILE_ROWS[1], isActive: active } }))
  await page.route(COACH_ACTIVE_URL, route => {
    const body = route.request().postDataJSON() as { isActive: boolean }
    if (!body.isActive) return route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
    active = true
    return route.fulfill({ json: { ...COACH_PROFILE_ROWS[1], isActive: true } })
  })
  await openCoachList(page)
  if (options.dark) await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  await openCoachDetail(page, 1)
  await check(pickPairs(['.coach-panel .kv dt', '.coach-panel .kv dd', '.coach-panel .badge-muted', '.coach-panel .btn-secondary']))

  await page.getByRole('button', { name: '恢复教练', exact: true }).click()
  await page.getByRole('dialog').getByRole('button', { name: '确认恢复', exact: true }).click()
  await expect(page.locator('.coach-panel .notice--ok')).toBeVisible()
  await check(pickPairs(['.coach-panel .badge-ok', '.coach-panel .notice--ok']))

  // 再停用遇到结果未知：自动核实后仍是启用状态，停在待核实，警告条出现。
  await page.getByRole('button', { name: '停用教练', exact: true }).click()
  await page.getByRole('dialog').getByRole('button', { name: '确认停用', exact: true }).click()
  await expect(page.locator('.coach-panel .notice--warn')).toBeVisible()
  await check(pickPairs(['.coach-panel .notice--warn']))

  // 新建面板：打开就有帮助文字；空提交出字段错误；填写后再提交被 422 拒绝出顶部错误。
  await page.route(COACH_LIST_URL, route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: COACH_PAGE })
    return route.fulfill({ status: 422, json: errorPayload('请求字段格式不正确', 'continue', 'ValidationError', ['requestId']) })
  })
  await page.getByRole('button', { name: '新建教练', exact: true }).click()
  await expect(page.locator('form.coach-create')).toBeVisible()
  await check(pickPairs(['.coach-create .field__hint']))

  await page.getByRole('button', { name: '创建教练', exact: true }).click()
  await expect(page.locator('form.coach-create .field__error')).toHaveCount(1)
  await check(pickPairs(['.coach-create .field__error']))

  await page.locator('form.coach-create input[name="name"]').fill('陈二')
  await page.getByRole('button', { name: '创建教练', exact: true }).click()
  await expect(page.locator('form.coach-create .notice--err')).toBeVisible()
  await check(pickPairs(['.coach-create .notice--err']))
}

/** 量一组教练页配对：正文类要求 ≥ 4.5:1。 */
async function checkCoachContrast(page: Page, pairs: ReadonlyArray<[string, string]>): Promise<void> {
  for (const [foreground, background] of pairs) {
    expect(await contrast(page, foreground, background), `${foreground} 对 ${background}`).toBeGreaterThanOrEqual(4.5)
  }
}

test('教练管理页对比度：浅色主题下详情面板、徽标、提示条与表单错误达到 4.5:1', async ({ page }) => {
  // .btn 基类的颜色有 0.12 秒过渡：减弱动效下过渡时长为 0，量到的才是稳定后的色值。
  // test.use({ reducedMotion }) 在 Playwright 1.57 + Edge 通道下没有生效，改用 emulateMedia。
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await walkCoachContrastTargets(page, pairs => checkCoachContrast(page, pairs))
})

test('教练管理页对比度：深色主题下详情面板、徽标、提示条与表单错误达到 4.5:1', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await walkCoachContrastTargets(page, pairs => checkCoachContrast(page, pairs), { dark: true })
})

test('教练管理页 390 宽：长姓名折行不裁切，停用教练的动作行每个按钮 ≥ 44px', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.route(COACH_DETAIL_URL, route => route.fulfill({ json: COACH_PROFILE_ROWS[1] }))
  await openCoachList(page)
  // 长姓名在姓名格里折行（overflow-wrap: anywhere），不撑破也不裁切。
  const cell = page.locator('tbody tr td.c-name').nth(2)
  expect(await cell.evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true)
  // 停用教练的详情动作行：恢复、修改资料、收起三个按钮都是触控高度（收起由窄屏规则抬到 44px）。
  await openCoachDetail(page, 1)
  await expect(page.locator('.coach-panel__actions .btn')).toHaveCount(3)
  for (const value of await heights(page, '.coach-panel__actions .btn')) expect(value).toBeGreaterThanOrEqual(44)
})

// ---------- 销售办理页 /front/sales：分步表单与主按钮层级 ----------

// 候选产品与所选会员，形状按合同 GymCardProduct 与 MemberView；提交与待核实流程在 sales.spec.ts 核对。
const SALES_MEMBER = { id: '12', name: '顾清言', phone: '13800000000', status: 'active', archivedAt: null, createdAt: CREATED, updatedAt: CREATED }
const SALES_CARD_PRODUCTS = {
  items: [
    { kind: 'duration', id: '201', name: '季卡', price: '1500.00', validDays: 90, startPolicy: 'immediate', isSaleEnabled: true, isGiftEnabled: false, createdAt: CREATED, updatedAt: CREATED },
    { kind: 'visit', id: '202', name: '十次入场卡', price: '1280.00', totalEntries: 10, isSaleEnabled: true, createdAt: CREATED, updatedAt: CREATED },
  ],
  total: 2, page: 1, pageSize: 100,
}
const GYM_PRODUCT_URL = /\/api\/gym-card-products(\?|$)/
const LESSON_PRODUCT_URL = /\/api\/lesson-package-products(\?|$)/

/** 办理页：拦截候选产品与所选会员详情后进入页面。 */
async function openSalesDesk(page: Page): Promise<void> {
  await signIn(page, RECEPTIONIST)
  await page.route(GYM_PRODUCT_URL, route => route.fulfill({ json: SALES_CARD_PRODUCTS }))
  await page.route(LESSON_PRODUCT_URL, route => route.fulfill({ json: { items: [], total: 0, page: 1, pageSize: 100 } }))
  await page.route(DETAIL_URL, route => route.fulfill({ json: SALES_MEMBER }))
  await page.goto('/front/sales')
  await expect(page.getByRole('heading', { level: 1, name: '销售办理' })).toBeVisible()
}

test('办理页布局 1440 / 1024 / 390 宽：无横向滚动、一个 h1 与一个可见主按钮、控件与产品单选行不低于 44px；确认对话框打开时页面主按钮降为次按钮', async ({ page }) => {
  await openSalesDesk(page)
  // 未选会员：唯一的主按钮是会员选择面板的「选择会员」。
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await expect(page.locator('.btn-primary:visible')).toHaveText('选择会员')

  // 选齐会员、产品与付款方式：主按钮换成「确认销售」，仍是唯一一枚。
  await page.locator('#picker-member-id').fill('12')
  await page.getByRole('button', { name: '选择会员', exact: true }).click()
  await page.locator('input[name="sales-product"]').first().check()
  await page.getByRole('button', { name: '现金', exact: true }).click()
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await expect(page.locator('.btn-primary:visible')).toHaveText('确认销售')

  // 确认对话框打开期间：页面上的「确认销售」降为次按钮，对话框的主按钮是更安全的「再检查一下」。
  await page.getByRole('button', { name: '确认销售', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: '确认销售？' })
  await expect(dialog).toBeVisible()
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await expect(page.locator('.btn-primary:visible')).toHaveText('再检查一下')
  await dialog.getByRole('button', { name: '再检查一下', exact: true }).click()
  await expect(dialog).toHaveCount(0)

  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
    // 触控目标：按钮（不含低调按钮）、输入框与产品单选行不低于 44px。
    for (const value of await heights(page, '.sales-main .btn:not(.btn-quiet)')) expect(value, `${width} 宽按钮`).toBeGreaterThanOrEqual(44)
    for (const value of await heights(page, '.sales-main .input')) expect(value, `${width} 宽输入框`).toBeGreaterThanOrEqual(44)
    for (const value of await heights(page, '.sales-products__item')) expect(value, `${width} 宽产品单选行`).toBeGreaterThanOrEqual(44)
  }
})

// ============================================================================
// 我的预约页、前台预约办理页与预约面板的核对项（预约单元新增）。
// ============================================================================
const BOOKINGS_LIST_URL = /\/api\/bookings(\?|$)/
const BOOKING_MEMBER_URL = /\/api\/members\/\d+$/

/** 一条预约记录，形状按合同 BookingView；字段可覆盖。 */
function bookingRecord(overrides: Record<string, unknown> = {}) {
  return {
    id: '501', memberId: '12', memberName: '顾清言', lessonPackageId: '77',
    session: sessionRecord(),
    status: 'reserved', bookedAt: SESSION_STAMP, checkedInAt: null, closedAt: null,
    ...overrides,
  }
}

// 会员视图是五列（无会员列），前台视图是六列；两种布局循环里各按自己的列名核对。
const BOOKING_MEMBER_COLUMNS = ['时间', '课程', '教练', '状态', '操作']
const BOOKING_FRONT_COLUMNS = ['时间', '会员', '课程', '教练', '状态', '操作']

/** 打开我的预约页并等表格出现。 */
async function openBookings(page: Page, items: unknown[]): Promise<void> {
  await signIn(page, MEMBER)
  await page.route(BOOKINGS_LIST_URL, route => route.fulfill({ json: { items, total: items.length, page: 1, pageSize: 20 } }))
  await page.goto('/bookings')
  await expect(page.locator('tbody tr')).toHaveCount(items.length)
}

/** 打开前台预约办理页并等表格出现。 */
async function openFrontBookings(page: Page, items: unknown[]): Promise<void> {
  await signIn(page, { accountId: '3', role: 'receptionist', memberId: null, coachId: null })
  await page.route(BOOKINGS_LIST_URL, route => route.fulfill({ json: { items, total: items.length, page: 1, pageSize: 20 } }))
  await page.goto('/front/bookings')
  await expect(page.locator('tbody tr')).toHaveCount(items.length)
}

/** 六项状态分段在窄屏折成两行三列后的核对：每个分段项的标签单行且没有被外框裁切。 */
async function expectSegLabelsIntact(page: Page, width: number): Promise<void> {
  const overflows = await page.locator('.booking-filters .seg button').evaluateAll(buttons =>
    buttons.map(button => Math.max(button.scrollWidth - button.clientWidth, button.scrollHeight - button.clientHeight)))
  expect(overflows, `${width} 宽分段项数`).toHaveLength(6)
  for (const overflow of overflows) expect(overflow, `${width} 宽分段项标签单行不被裁切`).toBeLessThanOrEqual(1)
}

for (const [width, height] of [[1440, 900], [1024, 768], [390, 844], [375, 667]] as const) {
  test(`我的预约页布局 ${width} 宽：无横向滚动、一页一个 h1、没有主按钮、行高与触控尺寸`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await openBookings(page, [bookingRecord()])
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth).toBe(clientWidth)
    const [sheetScroll, sheetClient] = await overflowPair(page, '.sheet')
    expect(sheetScroll).toBe(sheetClient)
    await expect(page.locator('h1')).toHaveCount(1)
    // 行内动作都是次按钮：有数据时页面没有主按钮（空库态在下面的主按钮用例核对）。
    await expect(page.locator('.btn-primary:visible')).toHaveCount(0)
    const rows = await heights(page, 'tbody tr')
    if (width >= 720) {
      // 宽屏列宽足够，单元格不折行，行高恰好 48px。
      expect(rows).toEqual(rows.map(() => 48))
      expect(await heights(page, 'thead th')).toEqual(BOOKING_MEMBER_COLUMNS.map(() => 40))
    } else {
      // 窄屏卡片式排布下单元格会换行，行高只保 48px 的触控下限。
      for (const row of rows) expect(row).toBeGreaterThanOrEqual(48)
      await expect(page.locator('thead')).toBeHidden()
      // 表头只是视觉隐藏：读屏软件仍能按五个列名读值。
      for (const name of BOOKING_MEMBER_COLUMNS) {
        await expect(page.getByRole('columnheader', { name })).toHaveCount(1)
      }
      // 六项状态分段折成两行三列：标签单行、没有被裁切。
      await expectSegLabelsIntact(page, width)
    }
    // 关闭状态的取消预约对话框仍挂在页面里，里面的按钮高度为 0：触控尺寸只量画出来的按钮。
    for (const selector of ['.btn:visible', '.input', '.select', '.pages button', '#app-sidebar nav a']) {
      for (const value of await heights(page, selector)) expect(value, selector).toBeGreaterThanOrEqual(44)
    }
    if (width >= 1024) {
      await expect(page.locator('#menu-button')).toBeHidden()
    } else {
      await expect(page.locator('#menu-button')).toBeVisible()
      await expect(page.locator('#app-sidebar')).toBeHidden()
    }
  })

  test(`前台预约办理页布局 ${width} 宽：无横向滚动、一页一个 h1、一个主按钮、390 表头可寻`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await signIn(page, { accountId: '3', role: 'receptionist', memberId: null, coachId: null })
    await page.route(BOOKINGS_LIST_URL, route => route.fulfill({ json: { items: [bookingRecord()], total: 1, page: 1, pageSize: 20 } }))
    await page.route(BOOKING_MEMBER_URL, route => route.fulfill({ json: { id: '12', name: '顾清言', phone: '13800000000', status: 'active', archivedAt: null, createdAt: SESSION_STAMP, updatedAt: SESSION_STAMP } }))
    await page.goto('/front/bookings')
    await expect(page.locator('tbody tr')).toHaveCount(1)
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth).toBe(clientWidth)
    const [sheetScroll, sheetClient] = await overflowPair(page, '.sheet')
    expect(sheetScroll).toBe(sheetClient)
    await expect(page.locator('h1')).toHaveCount(1)
    // 未选会员时左栏选人面板的「查询预约」是页面唯一主按钮（编号留空时按钮禁用但可见）。
    await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
    await expect(page.locator('.member-picker .btn-primary')).toHaveText('查询预约')
    const rows = await heights(page, 'tbody tr')
    if (width >= 720) {
      // 宽屏列宽足够，单元格不折行，行高恰好 48px。
      expect(rows).toEqual(rows.map(() => 48))
      expect(await heights(page, 'thead th')).toEqual(BOOKING_FRONT_COLUMNS.map(() => 40))
    } else {
      // 窄屏卡片式排布下单元格会换行，行高只保 48px 的触控下限。
      for (const row of rows) expect(row).toBeGreaterThanOrEqual(48)
      await expect(page.locator('thead')).toBeHidden()
      // 前台视图多一列会员：六个列名都能按名读值。
      for (const name of BOOKING_FRONT_COLUMNS) {
        await expect(page.getByRole('columnheader', { name })).toHaveCount(1)
      }
      // 六项状态分段折成两行三列：标签单行、没有被裁切。
      await expectSegLabelsIntact(page, width)
    }
    // 关闭状态的取消预约对话框仍挂在页面里，里面的按钮高度为 0：触控尺寸只量画出来的按钮。
    for (const selector of ['.btn:visible', '.input', '.select', '.pages button', '#app-sidebar nav a']) {
      for (const value of await heights(page, selector)) expect(value, selector).toBeGreaterThanOrEqual(44)
    }
  })
}

test('我的预约页主按钮：空库时在空状态卡里，筛选无结果时是次按钮', async ({ page }) => {
  await signIn(page, MEMBER)
  // 同一 URL 只注册一次拦截：标志翻转让 reload 后的请求回空页。
  let empty = false
  await page.route(BOOKINGS_LIST_URL, async route => {
    await route.fulfill({ json: empty ? { items: [], total: 0, page: 1, pageSize: 20 } : { items: [bookingRecord()], total: 1, page: 1, pageSize: 20 } })
  })
  await page.goto('/bookings')
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(page.locator('.btn-primary:visible')).toHaveCount(0)

  empty = true
  await page.reload()
  await expect(page.getByRole('heading', { level: 2, name: '还没有预约记录' })).toBeVisible()
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await expect(page.locator('.state--empty .btn-primary')).toHaveText('去课程安排')

  // 带条件的空结果是「筛选无结果」：提供的是次按钮「清除筛选」，不放主按钮。
  // empty 保持 true：这次访问的模拟响应也是空页，空状态标题随筛选条件切换。
  await page.goto('/bookings?status=cancelled')
  await expect(page.getByRole('heading', { level: 2, name: '这个筛选条件下没有预约记录' })).toBeVisible()
  await expect(page.locator('.btn-primary:visible')).toHaveCount(0)
  await expect(page.locator('.state--empty .btn-secondary')).toHaveText('清除筛选')
})

test('前台预约办理页两栏的课程列：1440 / 1366 / 1280 宽列宽不小于 80px、行高不超过 72px', async ({ page }) => {
  for (const width of [1440, 1366, 1280] as const) {
    await page.setViewportSize({ width, height: 900 })
    await openFrontBookings(page, [bookingRecord()])
    // 课程列是这张表上辨认记录的主要文字：五个定宽列收到内容宽后，两栏下 7 字课名最多占两行。
    const cellBox = (await page.locator('tbody td.c-name').first().boundingBox())!
    expect(cellBox.width, `${width} 宽课程列宽`).toBeGreaterThanOrEqual(80)
    const rowBox = (await page.locator('tbody tr').first().boundingBox())!
    expect(rowBox.height, `${width} 宽行高上限`).toBeLessThanOrEqual(72)
    expect(rowBox.height, `${width} 宽行高下限`).toBeGreaterThanOrEqual(48)
    // 量到的数值打进日志，供开发记录引用。
    console.log(`front course column at ${width}: width=${cellBox.width}, rowHeight=${rowBox.height}`)
  }
})

test('预约筛选条 1440 宽：前台起止日期同一行，我的预约带筛选时按钮组不折行、表格位置不动', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  // 前台右栏：起止日期字段同在一行（顶边对齐）。
  await openFrontBookings(page, [bookingRecord()])
  const dateTops = await edges(page, '.booking-filters .field--date', 'top')
  expect(dateTops).toHaveLength(2)
  expect(Math.abs(dateTops[0]! - dateTops[1]!), '前台起止日期同一行').toBeLessThanOrEqual(1)
  // 前台的分段与按钮组也同放一行：按钮组的顶边不落到分段的底边之下。
  const segBox = (await page.locator('.booking-filters .seg').boundingBox())!
  const frontBtnsTop = (await page.locator('.booking-filters .btns').boundingBox())!.y
  expect(frontBtnsTop, '前台分段与按钮组同行').toBeLessThan(segBox.y + segBox.height)

  // 我的预约：带筛选出现「清除筛选」后按钮组仍与分段同行，表格顶端位置与不带筛选时相同（不上下跳）。
  await openBookings(page, [bookingRecord()])
  const bareTableTop = (await page.locator('.table-block').boundingBox())!.y
  await page.goto('/bookings?status=reserved')
  await expect(page.getByRole('button', { name: '清除筛选' })).toBeVisible()
  await expect(page.locator('tbody tr')).toHaveCount(1)
  const filteredSegBox = (await page.locator('.booking-filters .seg').boundingBox())!
  const filteredBtnsTop = (await page.locator('.booking-filters .btns').boundingBox())!.y
  expect(filteredBtnsTop, '带筛选时按钮组不折行').toBeLessThan(filteredSegBox.y + filteredSegBox.height)
  const filteredTableTop = (await page.locator('.table-block').boundingBox())!.y
  expect(filteredTableTop, '带筛选时表格顶端位置不变').toBe(bareTableTop)
})

test('预约页对比度：浅色与深色主题下正文、三种状态徽标、待核实面板与按钮配对达到 4.5:1', async ({ page }) => {
  // 按钮有 .12s 的颜色过渡：减少动效下过渡关闭，量到的才是稳定色。
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const pairs: ReadonlyArray<[foreground: string, background: string]> = [
    ['tbody tr td.c-time', '.sheet'],
    ['tbody tr td.c-name', '.sheet'],
    ['tbody tr .badge-ok', '.sheet'],
    ['tbody tr .badge-muted', '.sheet'],
    ['tbody tr .badge-off', '.sheet'],
    ['.btn-secondary', '.btn-secondary'],
    ['.footnote', 'body'],
  ]
  const pendingPairs: ReadonlyArray<[foreground: string, background: string]> = [
    ['.notice--warn', '.notice--warn'],
    ['.notice--warn .notice__title', '.notice--warn'],
    ['.notice--warn p', '.notice--warn'],
  ]
  // 前台办理页的两组配对：选人面板的标签只在未选会员时存在，选中后收起。
  const pickerPairs: ReadonlyArray<[foreground: string, background: string]> = [
    ['.member-picker .field__label', '.member-picker form.sheet'],
  ]
  const contextPairs: ReadonlyArray<[foreground: string, background: string]> = [
    ['.booking-context .num', '.booking-form'],
  ]
  const requestId = '3f9d1c2e-8a4b-4c7d-9e2f-1a5b7c9d3e4f'
  await page.addInitScript(([id]) => {
    sessionStorage.setItem(`gym.pending.7.book.${id}`, JSON.stringify({
      requestId: id, operation: 'book',
      input: { memberId: '12', sessionId: '9001', lessonPackageId: '77' },
      savedAt: '2026-12-09T00:00:00Z',
    }))
  }, [requestId])

  // 我的预约页：三条记录覆盖三种徽标色调；预置的待核实记录让处理面板出现。
  await signIn(page, MEMBER)
  await page.route(BY_REQUEST_URL, route => route.fulfill({ status: 404, json: { message: '没有找到对应的请求记录', action: 'continue', errorType: 'NotFound', requestId: null, recordId: null } }))
  await openBookings(page, [
    bookingRecord(),
    bookingRecord({ id: '502', status: 'completed', closedAt: SESSION_STAMP }),
    bookingRecord({ id: '503', status: 'cancelled', closedAt: SESSION_STAMP }),
  ])
  await expect(page.locator('.notice--warn')).toBeVisible()
  for (const [foreground, background] of [...pairs, ...pendingPairs]) {
    expect(await contrast(page, foreground, background), `我的预约浅色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  for (const [foreground, background] of [...pairs, ...pendingPairs]) {
    expect(await contrast(page, foreground, background), `我的预约深色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }

  // 前台预约办理页：未选会员时量选人面板的标签，选人后量上下文行；选人面板选中即收起，
  // 深色主题下先点「更换会员」回到未选状态量标签，再选人量上下文行。
  // openFrontBookings 只拦列表接口：按编号查会员资料的请求要在这里补拦，上下文行才会出现。
  await page.route(BOOKING_MEMBER_URL, route => route.fulfill({ json: { id: '12', name: '顾清言', phone: '13800000000', status: 'active', archivedAt: null, createdAt: SESSION_STAMP, updatedAt: SESSION_STAMP } }))
  await openFrontBookings(page, [bookingRecord()])
  for (const [foreground, background] of pickerPairs) {
    expect(await contrast(page, foreground, background), `前台选人浅色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }
  await page.locator('#picker-member-id').fill('12')
  await page.getByRole('button', { name: '查询预约' }).click()
  await expect(page.locator('.booking-context')).toBeVisible()
  for (const [foreground, background] of contextPairs) {
    expect(await contrast(page, foreground, background), `前台办理浅色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  await page.locator('.booking-context').getByRole('button', { name: '更换会员' }).click()
  await expect(page.locator('.member-picker')).toBeVisible()
  for (const [foreground, background] of pickerPairs) {
    expect(await contrast(page, foreground, background), `前台选人深色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }
  await page.locator('#picker-member-id').fill('12')
  await page.getByRole('button', { name: '查询预约' }).click()
  await expect(page.locator('.booking-context')).toBeVisible()
  for (const [foreground, background] of contextPairs) {
    expect(await contrast(page, foreground, background), `前台办理深色 ${foreground}`).toBeGreaterThanOrEqual(4.5)
  }
})

test('课次详情页会员预约面板：面板在字段区之后、预约主按钮唯一且文字为「预约」', async ({ page }) => {
  await openSessionDetail(page)
  const panel = page.locator('.booking-panel')
  await expect(panel).toBeVisible()
  // 面板出现在详情卡之后、页脚说明之前：键值面板的下沿不高于面板的上沿。
  const [kvBox, panelBox] = await page.locator('dl.kv, .booking-panel').evaluateAll(elements =>
    elements.map(element => (element as HTMLElement).getBoundingClientRect()))
  expect(kvBox.bottom).toBeLessThanOrEqual(panelBox.top)
  await expect(panel.getByRole('button', { name: '预约' })).toHaveText('预约')
  await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
  await expect(panel.locator('.btn-secondary')).toHaveCount(0)
})

test('课次详情页预约主按钮宽度：1440 宽按内容宽，390 宽通栏', async ({ page }) => {
  await openSessionDetail(page)
  // 宽屏：主按钮按内容宽，小于所在动作区的宽度（提示条才通栏）。
  await page.setViewportSize({ width: 1440, height: 900 })
  const widePanel = (await page.locator('.booking-panel').boundingBox())!
  const wideButton = (await page.locator('.booking-panel .btn-primary').boundingBox())!
  expect(wideButton.width, '1440 宽主按钮按内容宽').toBeLessThan(widePanel.width)
  // 窄屏：按钮恢复通栏的惯例，宽度与动作区一致。
  await page.setViewportSize({ width: 390, height: 844 })
  const narrowPanel = (await page.locator('.booking-panel').boundingBox())!
  const narrowButton = (await page.locator('.booking-panel .btn-primary').boundingBox())!
  expect(Math.abs(narrowButton.width - narrowPanel.width), '390 宽主按钮通栏').toBeLessThanOrEqual(1)
})
// ============================================================================
// 候补三个页面的核对项（候补单元新增）。
// ============================================================================
const WAITLIST_LIST_URL = /\/api\/waitlist(\?|$)/
const WAITLIST_SUMMARY_URL = /\/api\/sessions\/\d+\/waitlist-summary$/

/** 一条候补记录，形状按合同 WaitlistView；字段可覆盖。 */
function waitlistRecord(overrides: Record<string, unknown> = {}) {
  return {
    id: '5001', memberId: '12', sessionId: '9001', lessonPackageId: '34',
    status: 'waiting', bookingId: null, joinedAt: '2026-12-08T09:30:00Z', closedAt: null, queuePosition: 2,
    ...overrides,
  }
}

/** 打开会员的我的候补页并等表格出现。 */
async function openMyWaitlist(page: Page): Promise<void> {
  await signIn(page, MEMBER)
  await page.route(WAITLIST_LIST_URL, route => route.fulfill({ json: { items: [waitlistRecord()], total: 1, page: 1, pageSize: 20 } }))
  await page.goto('/waitlist')
  await expect(page.locator('tbody tr')).toHaveCount(1)
}

/** 打开前台候补办理页并等右栏队列出现（未选会员，左栏是选人面板）。 */
async function openFrontWaitlist(page: Page): Promise<void> {
  await signIn(page, RECEPTIONIST)
  await page.route(WAITLIST_LIST_URL, route => route.fulfill({ json: { items: [waitlistRecord()], total: 1, page: 1, pageSize: 20 } }))
  await page.goto('/front/waitlist')
  await expect(page.locator('tbody tr')).toHaveCount(1)
}

/** 打开教练的课次候补人数页并等表格出现；两个课次各回一个人数汇总。 */
async function openCoachWaitlist(page: Page): Promise<void> {
  await signIn(page, COACH)
  await page.route(SESSION_LIST_URL, route => route.fulfill({ json: { items: [sessionRecord(), sessionRecord({ id: '9002', courseName: '力量训练入门' })], total: 2, page: 1, pageSize: 20 } }))
  await page.route(WAITLIST_SUMMARY_URL, route => route.fulfill({ json: { sessionId: '9001', waitingCount: 3 } }))
  await page.goto('/coach/waitlist')
  await expect(page.locator('tbody tr')).toHaveCount(2)
}

for (const [width, height] of [[1440, 900], [1024, 768], [390, 844]] as const) {
  test(`我的候补页布局 ${width} 宽：无横向滚动、一页一个 h1、没有主按钮、行高与触控尺寸`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await openMyWaitlist(page)
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth).toBe(clientWidth)
    const [sheetScroll, sheetClient] = await overflowPair(page, '.sheet')
    expect(sheetScroll).toBe(sheetClient)
    await expect(page.locator('h1')).toHaveCount(1)
    // 有数据时页面没有主按钮（空库态的主按钮在单元用例里单独核对）。
    await expect(page.locator('.btn-primary:visible')).toHaveCount(0)
    await expect(page.locator('tbody .c-position .num')).toHaveText('第 2 位')

    const rows = await heights(page, 'tbody tr')
    if (width >= 720) {
      expect(rows).toEqual(rows.map(() => 48))
      expect(await heights(page, 'thead th')).toEqual([40, 40, 40, 40, 40])
    } else {
      for (const row of rows) expect(row).toBeGreaterThanOrEqual(48)
      await expect(page.locator('thead')).toBeHidden()
      // 表头只是视觉隐藏：读屏软件仍能按五个列名读值。
      for (const name of ['课次', '加入时刻', '状态', '位置', '操作']) {
        await expect(page.getByRole('columnheader', { name })).toHaveCount(1)
      }
    }
    // 关闭状态的退出确认对话框仍挂在页面里，里面的按钮高度为 0：触控尺寸只量画出来的按钮。
    for (const selector of ['.btn:visible', '.seg button', '#app-sidebar nav a']) {
      for (const value of await heights(page, selector)) expect(value, selector).toBeGreaterThanOrEqual(selector === '.seg button' ? 42 : 44)
    }
    if (width >= 1024) {
      await expect(page.locator('#menu-button')).toBeHidden()
    } else {
      await expect(page.locator('#menu-button')).toBeVisible()
      await expect(page.locator('#app-sidebar')).toBeHidden()
    }
  })

  test(`前台候补办理页布局 ${width} 宽：无横向滚动、一页一个 h1 与一个主按钮、两栏 0.618 : 1、行高与触控尺寸`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await openFrontWaitlist(page)
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth).toBe(clientWidth)
    const [sheetScroll, sheetClient] = await overflowPair(page, '.sheet')
    expect(sheetScroll).toBe(sheetClient)
    await expect(page.locator('h1')).toHaveCount(1)
    // 未选会员时左栏选人面板的「办理候补」是页面唯一主按钮。
    await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
    await expect(page.locator('.member-picker .btn-primary')).toHaveText('办理候补')

    const rows = await heights(page, 'tbody tr')
    if (width >= 720) {
      expect(rows).toEqual(rows.map(() => 48))
      expect(await heights(page, 'thead th')).toEqual([40, 40, 40, 40, 40, 40])
    } else {
      for (const row of rows) expect(row).toBeGreaterThanOrEqual(48)
      await expect(page.locator('thead')).toBeHidden()
      // 前台视图六列（多一列会员编号）：都能按列名读值。
      for (const name of ['会员编号', '课次', '加入时刻', '状态', '位置', '操作']) {
        await expect(page.getByRole('columnheader', { name })).toHaveCount(1)
      }
    }
    // 页面上三个常驻对话框（加入、退出、离开守卫）关闭时按钮高度为 0：触控尺寸只量画出来的按钮。
    for (const selector of ['.btn:visible', '.input:visible', '.seg button', '#app-sidebar nav a']) {
      for (const value of await heights(page, selector)) expect(value, selector).toBeGreaterThanOrEqual(selector === '.seg button' ? 42 : 44)
    }
    // ≥1280 两栏按黄金分割分栏（左栏选人与代办理 0.618、右栏队列 1），以下折成单列。
    const cols = await page.locator('.booking-col').evaluateAll(elements =>
      elements.map(element => (element as HTMLElement).getBoundingClientRect()))
    expect(cols).toHaveLength(2)
    if (width >= 1280) {
      expect(Math.abs(cols[0]!.width / cols[1]!.width - 0.618), `${width} 宽两栏比例`).toBeLessThan(0.00618)
    } else {
      expect(Math.abs(cols[0]!.width - cols[1]!.width), `${width} 宽两栏同宽单列`).toBeLessThan(1)
    }
  })

  test(`教练课次候补人数页布局 ${width} 宽：无横向滚动、一页一个 h1、没有主按钮、人数用等宽数字、行高与触控尺寸`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await openCoachWaitlist(page)
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.scrollingElement!.scrollWidth, document.scrollingElement!.clientWidth])
    expect(scrollWidth).toBe(clientWidth)
    const [sheetScroll, sheetClient] = await overflowPair(page, '.sheet')
    expect(sheetScroll).toBe(sheetClient)
    await expect(page.locator('h1')).toHaveCount(1)
    // 本页是纯查询页：没有主按钮。
    await expect(page.locator('.btn-primary:visible')).toHaveCount(0)
    await expect(page.locator('tbody tr').nth(0).locator('.c-count .num')).toHaveText('3')

    const rows = await heights(page, 'tbody tr')
    if (width >= 720) {
      expect(rows).toEqual(rows.map(() => 48))
      expect(await heights(page, 'thead th')).toEqual([40, 40, 40, 40, 40, 40])
    } else {
      for (const row of rows) expect(row).toBeGreaterThanOrEqual(48)
      await expect(page.locator('thead')).toBeHidden()
      for (const name of ['时间', '课程', '场地', '名额', '状态', '候补人数']) {
        await expect(page.getByRole('columnheader', { name })).toHaveCount(1)
      }
    }
    for (const selector of ['.btn:visible', '.input:visible', '.seg button', '#app-sidebar nav a']) {
      for (const value of await heights(page, selector)) expect(value, selector).toBeGreaterThanOrEqual(selector === '.seg button' ? 42 : 44)
    }
    if (width >= 1024) {
      await expect(page.locator('#menu-button')).toBeHidden()
    } else {
      await expect(page.locator('#menu-button')).toBeVisible()
      await expect(page.locator('#app-sidebar')).toBeHidden()
    }
  })
}

// ===== 场地管理页：列表、新建面板与详情面板在真实渲染结果上的核对 =====

const ROOM_ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
// 形状按合同 RoomView。id 4 是合同上限文本（名称 100 字、位置 200 字）：名称列限宽省略、位置两行截断生效后，
// 行高 48 与无横向滚动的布局断言直接用这份数据，不再换短文本夹具绕开。
const ROOMS = [
  { id: '1', name: '操房 A', location: '3 层东侧', isActive: true, createdAt: CREATED, updatedAt: CREATED },
  { id: '2', name: '泳池', location: null, isActive: true, createdAt: CREATED, updatedAt: CREATED },
  { id: '3', name: '瑜伽室', location: '2 层西侧', isActive: false, createdAt: CREATED, updatedAt: CREATED },
  { id: '4', name: '龙'.repeat(100), location: '海'.repeat(200), isActive: true, createdAt: CREATED, updatedAt: CREATED },
]
const ROOM_PAGE = { items: ROOMS, total: 4, page: 1, pageSize: 20 }
const ROOM_LIST_URL = /\/api\/rooms(\?|$)/
// 详情接口：/api/rooms/ 后面跟编号；与列表的 ROOM_LIST_URL 互不匹配。
const ROOM_DETAIL_URL = /\/api\/rooms\/\d+$/
// 启停 POST 的地址；处理器要注册在通用的列表与详情拦截之后（后注册的先匹配）。
const ROOM_ACTIVE_URL = /\/api\/rooms\/\d+\/active$/

/** 打开场地管理列表页：登录管理员，拦截场地接口返回固定数据；详情与启停接口由需要的用例自行拦截。 */
async function openRooms(page: Page): Promise<void> {
  await signIn(page, ROOM_ADMIN)
  await page.route(ROOM_LIST_URL, route => route.fulfill({ json: ROOM_PAGE }))
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(4)
}

// 场地详情面板（.sheet 底）上的键值、徽标与次按钮
const ROOM_CONTRAST_PAIRS: ReadonlyArray<[foreground: string, background: string]> = [
  ['.room-panel .kv dt', '.room-panel'],
  ['.room-panel .kv dd', '.room-panel'],
  ['.room-panel .badge-ok', '.room-panel'],
  ['.room-panel .badge-muted', '.room-panel'],
  ['.room-panel .btn-secondary', '.room-panel .btn-secondary'],
  ['.room-panel .notice--ok', '.room-panel .notice--ok'],
  ['.room-panel .notice--warn', '.room-panel .notice--warn'],
  ['.room-create .field__hint', '.room-create'],
  ['.room-create .field__error', '.room-create'],
  ['.room-create .notice--err', '.room-create .notice--err'],
]

test('场地列表页布局 1440 / 1024 / 760 / 390 宽：无横向滚动、一页一个 h1、筛选条控件 ≥ 44px', async ({ page }) => {
  // 登录与拦截只做一次，各个宽度共用同一个页面状态，循环里只改视口并核对。
  // 数据含合同上限文本（名称 100 字、位置 200 字）：名称列限宽省略、位置两行截断后，各宽度的行高都是 48、无横向滚动。
  // 760 是表格态最窄区间的取样点（表格态从 720 起）：这个区间里 240 的名称上限与两行截断的位置列都要放得下。
  await signIn(page, ROOM_ADMIN)
  await page.route(ROOM_LIST_URL, route => route.fulfill({ json: ROOM_PAGE }))
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(4)
  for (const [width, height] of [[1440, 900], [1024, 768], [760, 900], [390, 844]] as const) {
    await page.setViewportSize({ width, height })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)

    // 触控目标：筛选条的搜索输入与按钮 44px；分段项 42px 加 1px 外框（与会员列表同一口径）。
    for (const selector of ['.filters .input', '.filters .btn:not(.btn-quiet)']) {
      for (const value of await heights(page, selector)) expect(value, selector).toBeGreaterThanOrEqual(44)
    }
    for (const value of await heights(page, '.seg button')) expect(value).toBeGreaterThanOrEqual(42)
    expect((await heights(page, '.seg'))[0]).toBeGreaterThanOrEqual(44)

    const rowHeights = await heights(page, 'tbody tr')
    if (width >= 720) {
      expect(rowHeights).toEqual(rowHeights.map(() => 48))
      expect(await heights(page, 'thead th')).toEqual([40, 40, 40, 40, 40])
    } else {
      // 表头只是视觉隐藏：读屏软件仍能按列名读值，按角色还能找到列标题。
      await expect(page.locator('thead')).toBeHidden()
      await expect(page.getByRole('columnheader', { name: '位置' })).toHaveCount(1)
      // 卡片态长位置最多两行截断：每个位置格的截断元素高度不超过两行。
      const clamps = await page.evaluate(() =>
        [...document.querySelectorAll('.room-table td.c-location .clamp-2')].map(span => ({
          height: span.getBoundingClientRect().height,
          lineHeight: Number(getComputedStyle(span).lineHeight.replace('px', '')) || Number(getComputedStyle(span).fontSize.replace('px', '')) * 1.5,
        })),
      )
      expect(clamps.length).toBeGreaterThanOrEqual(1)
      for (const clamp of clamps) expect(clamp.height, '390 位置两行截断').toBeLessThanOrEqual(clamp.lineHeight * 2 + 1)
    }
  }
})

test('场地新建面板布局 1440 / 1024 / 390 宽：一页一个 h1 与主按钮、控件 ≥ 44px、提示条与输入框同宽', async ({ page }) => {
  // 第一次提交被 422 拒绝且字段对不上（表单顶部错误），第二次提交结果未知（待核实提示条）。
  let rejectWithFields = true
  await signIn(page, ROOM_ADMIN)
  // 列表 GET 与建档 POST 共用一条拦截，按请求方法区分应答，不在同一地址注册两次。
  // 列表含合同上限文本：名称限宽省略、位置两行截断后，1024 宽断言无横向滚动直接用这份数据。
  await page.route(ROOM_LIST_URL, async route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: ROOM_PAGE })
    return rejectWithFields
      ? route.fulfill({ status: 422, json: errorPayload('请求字段格式不正确', 'continue', 'ValidationError', ['unknownField']) })
      : route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
  })
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(4)
  await page.locator('.filters').getByRole('button', { name: '新建场地', exact: true }).click()
  await expect(page.locator('form.room-create')).toBeVisible()

  // primaryText：空闲态主按钮是「创建场地」；提交结果待核实后表单还在（输入冻结），主按钮让位给「重新确认」。
  const checkLayout = async (width: number, primaryText: string) => {
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.locator('.btn-primary:visible')).toHaveCount(1)
    await expect(page.locator('form.room-create .btn-primary')).toHaveText(primaryText)
    for (const value of await heights(page, '.room-create .btn')) expect(value, '.room-create .btn').toBeGreaterThanOrEqual(44)
    expect(await heights(page, '.room-create .input')).toEqual([44, 44])
    // 两个上下排布的字段：名称在位置上方；字段内按「标签 → 帮助 → 输入」，左缘对齐。
    const fields = page.locator('form.room-create .field')
    await expect(fields).toHaveCount(2)
    const boxes = await fields.evaluateAll(elements => elements.map(element => (element as HTMLElement).getBoundingClientRect().toJSON()))
    expect(boxes[0]!.bottom).toBeLessThanOrEqual(boxes[1]!.top)
    for (const field of [fields.nth(0), fields.nth(1)]) {
      const label = (await field.locator('.field__label').boundingBox())!
      const input = (await field.locator('.input').boundingBox())!
      // 有错误说明的字段不显示帮助文字。
      const hint = await field.locator('.field__hint').count() ? await field.locator('.field__hint').boundingBox() : null
      // Playwright 的 boundingBox 只有 x / y / width / height，下边缘用 y + height。
      expect(label.y + label.height).toBeLessThanOrEqual(hint ? hint.y : input.y)
      if (hint) expect(hint.y + hint.height).toBeLessThanOrEqual(input.y)
      expect(label.x).toBe(input.x)
    }
  }

  // 空提交：名称下出现行内错误，帮助文字让位给错误说明；位置字段没有错误，它的帮助仍在。
  await page.getByRole('button', { name: '创建场地', exact: true }).click()
  await expect(page.locator('form.room-create .field__error').first()).toBeVisible()
  await expect(page.locator('form.room-create .field').first().locator('.field__hint')).toHaveCount(0)
  await expect(page.locator('form.room-create .field').nth(1).locator('.field__hint')).toHaveText('可留空，最多 200 个字符。')

  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await checkLayout(width, '创建场地')
  }

  // 待核实提示条：与输入框同宽（都在卡片的内边距里），不会被动作按钮挤窄。
  rejectWithFields = false
  await page.locator('form.room-create input[name="name"]').fill('壁球馆')
  await page.getByRole('button', { name: '创建场地', exact: true }).click()
  await expect(page.locator('.room-create .notice--warn')).toBeVisible()
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await checkLayout(width, '重新确认')
    const notice = (await page.locator('.room-create .notice').boundingBox())!
    const input = (await page.locator('form.room-create input[name="name"]').boundingBox())!
    expect(Math.abs(notice.width - input.width)).toBeLessThan(1)
    expect(notice.y + notice.height).toBeLessThanOrEqual(input.y)
  }
})

test('场地详情面板布局 1440 / 1024 / 390 宽：键值按断点排布、动作按钮 ≥ 44px', async ({ page }) => {
  // 不用 openRooms：列表拦截直接用完整数据（含合同上限文本），1024 宽断言无横向滚动。
  await signIn(page, ROOM_ADMIN)
  await page.route(ROOM_LIST_URL, route => route.fulfill({ json: ROOM_PAGE }))
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(4)
  // 详情按编号区分应答：同一条拦截回答两个场地的详情，不在同一地址注册两次。
  await page.route(ROOM_DETAIL_URL, async route => {
    const id = route.request().url().match(/\/api\/rooms\/(\d+)$/)![1]!
    return route.fulfill({ json: ROOMS.find(room => room.id === id)! })
  })
  await page.locator('tbody tr').first().click()
  await expect(page.locator('.room-panel')).toBeVisible()

  // 键值面板复用会员详情的 .kv 类，排布跟随同一断点；动作按钮三个宽度下都是触控高度。
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.locator('.room-panel .kv')).toBeVisible()
    // 启用场地的详情里没有主按钮：唯一的正向动作留给停用场地的「恢复场地」。
    await expect(page.locator('.room-panel .btn-primary')).toHaveCount(0)
    for (const value of await heights(page, '.room-panel__actions .btn')) expect(value, `${width} 宽`).toBeGreaterThanOrEqual(44)
  }

  // 换到停用的场地：动作行里的「恢复场地」是主按钮。
  await page.locator('tbody tr').nth(2).click()
  await expect(page.locator('.room-panel')).toContainText('瑜伽室')
  await expect(page.locator('.room-panel .btn-primary')).toHaveText('恢复场地')
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    for (const value of await heights(page, '.room-panel__actions .btn')) expect(value, `${width} 宽`).toBeGreaterThanOrEqual(44)
  }
})

test('场地待核实提示条纵向排布 1440 / 1024 / 390 宽：按钮一行在正文下方，无横向滚动', async ({ page }) => {
  await signIn(page, ROOM_ADMIN)
  // 建档 POST 返回 503 verify（不带编号）：新建面板停在待核实；详情面板的待核实用启停 503 verify 摆出。
  await page.route(ROOM_LIST_URL, async route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: ROOM_PAGE })
    return route.fulfill({ status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError') })
  })
  // 详情 GET 按编号回答固定档案；停用的目标状态与启用的档案对不上，核实停在「停用结果待核实」。
  await page.route(ROOM_DETAIL_URL, route => route.fulfill({ json: ROOMS[0] }))
  await page.route(ROOM_ACTIVE_URL, route => route.fulfill({
    status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError'),
  }))

  // 新建面板待核实态：正文是结果未知的指引，按钮行固定排在正文下面。
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(4)
  await page.locator('.filters').getByRole('button', { name: '新建场地', exact: true }).click()
  await page.locator('form.room-create input[name="name"]').fill('壁球馆')
  await page.getByRole('button', { name: '创建场地', exact: true }).click()
  await expect(page.locator('.room-create .notice--warn')).toBeVisible()
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `新建面板待核实 ${width} 宽无横向滚动`).toBe(clientWidth)
    await measureNotice(page, `新建面板待核实 ${width} 宽`, '.room-create')
  }

  // 详情面板待核实态：停用后核实不一致，正文换成长指引，同样纵向排布。
  await page.goto('/admin/venues')
  await expect(page.locator('tbody tr')).toHaveCount(4)
  await page.locator('tbody tr').first().click()
  await expect(page.locator('.room-panel')).toBeVisible()
  await page.getByRole('button', { name: '停用场地', exact: true }).click()
  await page.locator('dialog').getByRole('button', { name: '确认停用', exact: true }).click()
  await expect(page.locator('.room-panel .notice--warn')).toContainText('停用结果待核实')
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `详情面板待核实 ${width} 宽无横向滚动`).toBe(clientWidth)
    await measureNotice(page, `详情面板待核实 ${width} 宽`, '.room-panel')
  }
})

test('场地管理页一页只有一个主按钮：列表在筛选条、新建面板在表单、编辑态是保存', async ({ page }) => {
  await openRooms(page)
  await page.route(ROOM_DETAIL_URL, route => route.fulfill({ json: ROOMS[0] }))
  // 有数据的列表：主按钮是筛选条上的「新建场地」。
  await expect(page.locator('.btn-primary')).toHaveCount(1)
  await expect(page.locator('.filters .btn-primary')).toHaveText('新建场地')

  // 新建面板打开：主按钮是表单里的「创建场地」，筛选条上的「新建场地」降为次按钮。
  await page.getByRole('button', { name: '新建场地', exact: true }).click()
  await expect(page.locator('form.room-create')).toBeVisible()
  await expect(page.locator('.btn-primary')).toHaveCount(1)
  await expect(page.locator('form.room-create .btn-primary')).toHaveText('创建场地')
  await page.locator('form.room-create').getByRole('button', { name: '取消', exact: true }).click()

  // 编辑态：主按钮是表单里的「保存」。恢复场地的确认对话框打开时不计数（对话框里的「取消」也是主按钮）。
  await page.locator('tbody tr').first().click()
  await expect(page.locator('.room-panel')).toBeVisible()
  await page.getByRole('button', { name: '修改资料', exact: true }).click()
  await expect(page.locator('form.room-edit')).toBeVisible()
  await expect(page.locator('.btn-primary')).toHaveCount(1)
  await expect(page.locator('form.room-edit .btn-primary')).toHaveText('保存')
})

test('场地管理页焦点环：表格行画墨黑 2px 实线且落在行内，面板标题可聚焦', async ({ page }) => {
  await openRooms(page)
  // 行本身可聚焦：焦点环画在行内侧（-2px），贴着 .sheet 的圆角裁切边缘也不会被裁掉左右两侧。
  await page.locator('.room-table tbody tr').first().focus()
  await expect(page.locator('.room-table tbody tr').first()).toBeFocused()
  expect(await outline(page, '.room-table tbody tr')).toEqual(['solid', '2px', 'rgb(0, 0, 0)'])
  expect(await page.locator('.room-table tbody tr').first().evaluate(element => getComputedStyle(element).outlineOffset)).toBe('-2px')

  // 点行打开详情面板：焦点移到面板标题（sr-only 但可聚焦），说明标题真的可聚焦。
  await page.route(ROOM_DETAIL_URL, route => route.fulfill({ json: ROOMS[0] }))
  await page.locator('.room-table tbody tr').first().click()
  await expect(page.locator('.room-panel')).toBeVisible()
  await expect(page.locator('.room-panel h2')).toBeFocused()
})

/**
 * 依次摆出场地页的六种界面状态；每个状态断言可见之后立刻回调量测：
 * 状态元素在后续步骤里会被换掉，收集到最后统一量测时元素已经不在页面上。
 * 启停返回 503 verify 让「恢复结果待核实」出现；422 分两步，字段对不上时才出顶部错误条。
 */
async function roomContrastStates(
  page: Page,
  measure: (label: string, pairs: ReadonlyArray<[string, string]>) => Promise<void>,
): Promise<void> {
  // PUT（修改资料）固定返回第 1 行；GET 按编号应答：第二段状态切到第 3 行（瑜伽室），详情必须真的换目标。
  await page.route(ROOM_DETAIL_URL, async route => {
    if (route.request().method() === 'PUT') return route.fulfill({ json: ROOMS[0] })
    const id = route.request().url().match(/\/api\/rooms\/(\d+)$/)![1]!
    return route.fulfill({ json: ROOMS.find(room => room.id === id)! })
  })
  // 后注册的拦截先匹配：启停 POST 返回 503 verify，让详情面板里出现待核实的警告条。
  await page.route(ROOM_ACTIVE_URL, route => route.fulfill({
    status: 503, json: errorPayload('提交结果未知，请核实', 'verify', 'OutcomeUnknownError'),
  }))
  // 建档 POST 固定 422 且字段对不上输入框（unknownField）：错误显示在表单顶部的提示条。
  // 不拦的话 POST 会落进 openRooms 的列表应答，200 的分页形状按「结果未知」处理，顶部错误条出不来。
  // openRooms 已经给列表地址注册过应答：先解除再按本状态机的需要重注册，同一地址不留两个处理器。
  await page.unroute(ROOM_LIST_URL)
  await page.route(ROOM_LIST_URL, async route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: ROOM_PAGE })
    return route.fulfill({ status: 422, json: errorPayload('请求字段格式不正确', 'continue', 'ValidationError', ['unknownField']) })
  })
  await page.locator('tbody tr').first().click()
  await expect(page.locator('.room-panel')).toBeVisible()
  await measure(
    '启用场地的详情面板：键值、启用徽标与次按钮',
    ROOM_CONTRAST_PAIRS.filter(([foreground]) => foreground.startsWith('.room-panel .kv')
      || foreground === '.room-panel .badge-ok' || foreground === '.room-panel .btn-secondary'),
  )

  await page.getByRole('button', { name: '修改资料', exact: true }).click()
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.locator('.room-panel .notice--ok')).toContainText('场地资料已保存')
  await measure('保存成功后的提示条', [['.room-panel .notice--ok', '.room-panel .notice--ok']])

  await page.getByRole('button', { name: '收起', exact: true }).click()
  await page.locator('tbody tr').nth(2).click()
  await expect(page.locator('.room-panel')).toContainText('瑜伽室')
  await measure('停用场地的详情面板：停用徽标', [['.room-panel .badge-muted', '.room-panel']])

  await page.getByRole('button', { name: '恢复场地', exact: true }).click()
  await page.getByRole('dialog').getByRole('button', { name: '确认恢复', exact: true }).click()
  await expect(page.locator('.room-panel .notice--warn')).toBeVisible()
  await measure('启停结果待核实的警告条', [['.room-panel .notice--warn', '.room-panel .notice--warn']])

  await page.getByRole('button', { name: '收起', exact: true }).click()
  await page.locator('.filters').getByRole('button', { name: '新建场地', exact: true }).click()
  await expect(page.locator('form.room-create')).toBeVisible()
  await measure('新建面板：字段帮助', [['.room-create .field__hint', '.room-create']])

  await page.getByRole('button', { name: '创建场地', exact: true }).click()
  await expect(page.locator('form.room-create .field__error').first()).toBeVisible()
  await measure('新建面板空提交：字段错误', [['.room-create .field__error', '.room-create']])

  // 第二次提交带名称，422 且字段对不上：错误挪到表单顶部，与字段错误不同时出现。
  await page.locator('form.room-create input[name="name"]').fill('壁球馆')
  await page.getByRole('button', { name: '创建场地', exact: true }).click()
  await expect(page.locator('.room-create .notice--err')).toBeVisible()
  await measure('新建面板提交被拒：顶部错误条', [['.room-create .notice--err', '.room-create .notice--err']])
}

test('场地管理页对比度：浅色主题下详情面板、徽标、提示条与表单错误达到 4.5:1', async ({ page }) => {
  // .btn 基类的颜色有 0.12 秒过渡：减弱动效下过渡时长为 0，量到的才是稳定后的色值。
  // test.use({ reducedMotion }) 在 Playwright 1.57 + Edge 通道下没有生效，改用 emulateMedia。
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await openRooms(page)
  await roomContrastStates(page, async (label, pairs) => {
    for (const [foreground, background] of pairs) {
      expect(await contrast(page, foreground, background), `浅色：${label}——${foreground} 对 ${background}`).toBeGreaterThanOrEqual(4.5)
    }
  })
})

test('场地管理页对比度：深色主题下详情面板、徽标、提示条与表单错误达到 4.5:1', async ({ page }) => {
  // .btn 基类的颜色有 0.12 秒过渡：减弱动效下过渡时长为 0，量到的才是稳定后的色值。
  // test.use({ reducedMotion }) 在 Playwright 1.57 + Edge 通道下没有生效，改用 emulateMedia。
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await openRooms(page)
  // 在导航之后设置主题（不用 addInitScript）：应用自己不写 data-theme，令牌切换靠这里补上。
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  await roomContrastStates(page, async (label, pairs) => {
    for (const [foreground, background] of pairs) {
      expect(await contrast(page, foreground, background), `深色：${label}——${foreground} 对 ${background}`).toBeGreaterThanOrEqual(4.5)
    }
  })
})

test('场地管理页 390 宽：长名称折行、长位置两行截断，文字不溢出格子；停用场地的动作行每个按钮 ≥ 44px', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await openRooms(page)
  // 长名称与长位置那一行（40 个汉字名称、60 个汉字位置）：名称折行、位置最多两行截断，文字都不溢出格子。
  const longRow = page.locator('.room-table tbody tr').nth(3)
  await expect(longRow).toContainText('龙'.repeat(40))
  expect(await longRow.locator('td.c-name').evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true)
  expect(await longRow.locator('td.c-location').evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true)
  // 位置格的两行截断元素高度不超过两行行高（与列表布局用例的 390 档同一口径）。
  const clamp = await longRow.locator('td.c-location .clamp-2').evaluate(span => ({
    height: span.getBoundingClientRect().height,
    lineHeight: Number(getComputedStyle(span).lineHeight.replace('px', '')) || Number(getComputedStyle(span).fontSize.replace('px', '')) * 1.5,
  }))
  expect(clamp.height).toBeLessThanOrEqual(clamp.lineHeight * 2 + 1)

  // 停用场地的详情：窄屏规则把动作行的每个按钮（含「收起」）都抬到触控高度。
  await page.route(ROOM_DETAIL_URL, route => route.fulfill({ json: ROOMS[2] }))
  await page.locator('tbody tr').nth(2).click()
  await expect(page.locator('.room-panel')).toContainText('瑜伽室')
  const actionHeights = await heights(page, '.room-panel__actions .btn')
  expect(actionHeights).toHaveLength(3)
  for (const value of actionHeights) expect(value).toBeGreaterThanOrEqual(44)
})


test('报表页布局 1440 / 1024 / 390 宽：无横向滚动、一页一个 h1、无主按钮、控件 ≥ 44px、统计表窄屏折卡片，对比度达标', async ({ page }) => {
  await openReports(page)

  const checkLayout = async (width: number) => {
    await page.setViewportSize({ width, height: 900 })
    const [scrollWidth, clientWidth] = await page.evaluate(() =>
      [document.documentElement.scrollWidth, document.documentElement.clientWidth])
    expect(scrollWidth, `${width} 宽`).toBe(clientWidth)
    await expect(page.locator('h1')).toHaveCount(1)
    // 本页没有主按钮：导出都是次按钮，筛选是次按钮与静默按钮。
    await expect(page.locator('.btn-primary')).toHaveCount(0)
    for (const selector of ['.btn:not(.btn-quiet)', '.input', '.select', '.pages button']) {
      for (const value of await heights(page, selector)) expect(value, selector).toBeGreaterThanOrEqual(44)
    }
    for (const value of await heights(page, '.seg button')) expect(value).toBeGreaterThanOrEqual(42)
    // 统计表行高 48、表头 40（≥720px 宽时）。`.data--stats` 是报表页三张表的共用类（实收汇总的分类表也是），按分区分别断言。
    if (width >= 720) {
      const tableIn = (sectionId: string) => `section[aria-labelledby="${sectionId}"] .data--stats`
      expect(await heights(page, tableIn('report-revenue-title') + ' tbody tr')).toEqual([48, 48])
      expect(await heights(page, tableIn('report-revenue-title') + ' thead th')).toEqual(Array.from({ length: 3 }, () => 40))
      expect(await heights(page, tableIn('report-sessions-title') + ' tbody tr')).toEqual([48])
      expect(await heights(page, tableIn('report-sessions-title') + ' thead th')).toEqual(Array.from({ length: 8 }, () => 40))
      expect(await heights(page, tableIn('report-coaches-title') + ' tbody tr')).toEqual([48])
      expect(await heights(page, tableIn('report-coaches-title') + ' thead th')).toEqual(Array.from({ length: 4 }, () => 40))
      // 720～1279 宽统计卡收成单列（单列断点从 1023px 提到 1279px）：三张卡的左缘相同；本循环覆盖 1024 这个宽度点。
      if (width < 1280) {
        const sheets = await edges(page, '.stat-grid .sheet.stat', 'left')
        expect(new Set(sheets).size).toBe(1)
      }
    } else {
      for (const row of await heights(page, '.data--stats tbody tr')) expect(row).toBeGreaterThanOrEqual(48)
      // `.data--stats` 是报表页三张表的共用类：表头在窄屏只做视觉隐藏，按分区各断言一次，避免一个 locator 解析出多个表头。
      for (const sectionId of ['report-revenue-title', 'report-sessions-title', 'report-coaches-title']) {
        await expect(page.locator(`section[aria-labelledby="${sectionId}"] .data--stats thead`)).toBeHidden()
      }
      // 表头视觉隐藏但可访问：按角色能找到列标题。
      await expect(page.getByRole('columnheader', { name: '到课率' })).toHaveCount(1)
      await expect(page.getByRole('columnheader', { name: '金额（元）' })).toHaveCount(1)
      // 权益指标三块面板在窄屏收成单列。
      const sheets = await edges(page, '.stat-grid .sheet.stat', 'left')
      expect(new Set(sheets).size).toBe(1)
    }
  }

  for (const width of [1440, 1024, 390]) await checkLayout(width)

  // 对比度：记分牌大数字（青柠在炭黑上）、指标键值（正文色在统计面板上）、脚注（次要文字色在画布上）。
  const reportPairs: ReadonlyArray<[string, string]> = [
    ['.board__big', '.board'], ['.kv dd', '.sheet.stat'], ['.footnote', 'body'],
  ]
  const checkContrast = async (theme: string) => {
    for (const [foreground, background] of reportPairs) {
      expect(await contrast(page, foreground, background), `${theme}：${foreground} 对 ${background}`).toBeGreaterThanOrEqual(4.5)
    }
  }
  await page.setViewportSize({ width: 1440, height: 900 })
  await checkContrast('浅色')
  await page.evaluate(() => { document.documentElement.dataset.theme = 'dark' })
  await checkContrast('深色')
  await page.evaluate(() => { delete document.documentElement.dataset.theme })

  // 减少动效：「正在更新…」与骨架条无动画（照既有用例用 emulateMedia，Edge 通道下 test.use 不生效）。
  await page.emulateMedia({ reducedMotion: 'reduce' })
  let release!: () => void
  const gate = new Promise<void>(resolve => { release = resolve })
  await page.route(/\/api\/reports\/revenue/, async route => {
    await gate
    await route.fulfill({ json: REPORT_REVENUE })
  })
  await page.locator('#report-from').fill('2026-01-01')
  await page.locator('#report-to').fill('2026-01-31')
  await page.locator('form[aria-label="统计日期范围"]').getByRole('button', { name: '应用' }).click()
  await expect(page.locator('.updating').first()).toBeVisible()
  expect(await page.locator('.updating').first().evaluate(element => getComputedStyle(element, '::before').animationName)).toBe('none')
  release()
  await expect(page.locator('.board__big')).toHaveText('12,345.00')
})
