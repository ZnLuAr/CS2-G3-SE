import { expect, test, type Locator, type Page } from '@playwright/test'
import { signIn } from './support'

// 设计系统（方向 A「运动表现 / 记分牌」，令牌与样式类见 src/app/styles.css）在真实渲染结果上的核对：
// 布局尺寸、触控目标、记分牌、一页一个主按钮、焦点环、对比度、减少动效、深色主题、抽屉、字体随包。
const RECEPTIONIST = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const CREATED = '2026-10-19T02:00:00Z'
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
// 16px 的第 1 列逐字换行、整条被撑到 369px 高。高度上限 200px 与格宽下限 320px 的依据
// 见实现时的实测：两行合计 195px（第一行 103px、第二行 92px），720 档第二行每格 336px。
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
      expect(board.height, `${width} 宽${theme} 记分牌高度`).toBeLessThanOrEqual(200)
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
  // 页面上暂时没有破坏性动作入口，插入一枚不带修饰符的红字按钮量完即移除。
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
