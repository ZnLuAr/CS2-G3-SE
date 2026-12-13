import { afterEach, describe, expect, it, vi } from 'vitest'
import { focusBelowTopbar, revealThenFocus } from '../../src/shared/focus'

/** jsdom 不做布局：矩形由用例直接给元素打桩。 */
function rect(top: number, bottom: number): DOMRect {
  return { top, bottom, left: 0, right: 0, width: 0, height: bottom - top, x: 0, y: top } as DOMRect
}

/** 造一个带 tabindex 的列表容器（表格），上沿在 top；withTopbar 为真时页面上另有下沿在 72px 的吸顶顶栏。
 *  容器上 scroll-margin-top 的计算值由用例给定。 */
function setupTable(top: number, withTopbar: boolean, scrollMarginTop = '88px'): HTMLTableElement {
  if (withTopbar) {
    const topbar = document.createElement('header')
    topbar.className = 'topbar'
    topbar.getBoundingClientRect = () => rect(0, 72)
    document.body.appendChild(topbar)
  }
  const table = document.createElement('table')
  table.tabIndex = -1
  table.getBoundingClientRect = () => rect(top, top + 300)
  document.body.appendChild(table)
  // jsdom 没有加载页面的样式表：只对这个容器给出 scroll-margin-top 的计算值，其余元素照常。
  const getComputedStyle = window.getComputedStyle.bind(window)
  vi.spyOn(window, 'getComputedStyle').mockImplementation(((el: Element) =>
    el === table ? ({ scrollMarginTop } as CSSStyleDeclaration) : getComputedStyle(el)) as typeof window.getComputedStyle)
  return table
}

/** jsdom 没有实现窗口滚动：打桩后断言滚动位置。 */
function stubScrollTo() {
  return vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
}

// 替身（vi.spyOn）由 vitest 配置的 restoreMocks 在下一个用例开始前恢复，这里只摘掉挂在页面上的元素。
afterEach(() => {
  document.body.replaceChildren()
})

describe('focusBelowTopbar：焦点交给列表容器，上沿没有露出吸顶顶栏时先把它滚回顶栏下方', () => {
  it.each([
    { name: '上沿被吸顶顶栏盖住', topbar: true, top: 30, scrolls: true },
    { name: '整个容器在视口下方', topbar: true, top: window.innerHeight + 100, scrolls: true },
    { name: '上沿已在顶栏下方', topbar: true, top: 80, scrolls: false },
    { name: '上沿恰在顶栏下沿', topbar: true, top: 72, scrolls: false },
    { name: '整个容器在视口上方', topbar: true, top: -400, scrolls: true },
    { name: '上沿恰在视口下沿', topbar: true, top: window.innerHeight, scrolls: true },
    { name: '页面没有顶栏元素，容器在视口内', topbar: false, top: 30, scrolls: false },
    { name: '页面没有顶栏元素，整个容器在视口下方', topbar: false, top: window.innerHeight + 100, scrolls: true },
    { name: '页面没有顶栏元素，整个容器在视口上方', topbar: false, top: -400, scrolls: true },
  ])('$name：是否滚动为 $scrolls', ({ topbar, top, scrolls }) => {
    const table = setupTable(top, topbar)
    const scrollTo = stubScrollTo()
    const focus = vi.spyOn(table, 'focus')

    focusBelowTopbar(table)

    // jsdom 里窗口的滚动位置是 0：滚到容器上沿留出 scroll-margin-top 的 88px 处；不滚动时不碰窗口。
    expect(scrollTo.mock.calls).toEqual(scrolls ? [[{ top: top - 88, behavior: 'instant' }]] : [])
    // 聚焦自己不再触发滚动：浏览器按目标元素对齐的聚焦滚动不会应用容器上的 scroll-margin-top。
    expect(focus).toHaveBeenCalledOnce()
    expect(focus).toHaveBeenCalledWith({ preventScroll: true })
    expect(document.activeElement).toBe(table)
  })

  it('留出的间距取容器上 scroll-margin-top 的计算值', () => {
    const table = setupTable(30, true, '96px')
    const scrollTo = stubScrollTo()

    focusBelowTopbar(table)

    expect(scrollTo).toHaveBeenCalledWith({ top: 30 - 96, behavior: 'instant' })
  })

  it('容器没有 scroll-margin-top 时滚到上沿贴住视口顶端', () => {
    const table = setupTable(30, true, '0px')
    const scrollTo = stubScrollTo()

    focusBelowTopbar(table)

    expect(scrollTo).toHaveBeenCalledWith({ top: 30, behavior: 'instant' })
  })

  it('容器上的间距不是像素值时按 0 算', () => {
    const table = setupTable(30, true, 'auto')
    const scrollTo = stubScrollTo()

    focusBelowTopbar(table)

    expect(scrollTo).toHaveBeenCalledWith({ top: 30, behavior: 'instant' })
  })

  it('内核不认识 instant 取值而抛 TypeError 时，退回不指定滚动行为的调用，焦点照常交给容器', () => {
    const table = setupTable(30, true)
    const scrollTo = vi.spyOn(window, 'scrollTo')
      .mockImplementationOnce(() => {
        throw new TypeError('instant is not a valid enum value')
      })
      .mockImplementation(() => {})
    const focus = vi.spyOn(table, 'focus')

    focusBelowTopbar(table)

    expect(scrollTo.mock.calls).toEqual([[{ top: 30 - 88, behavior: 'instant' }], [{ top: 30 - 88 }]])
    expect(focus).toHaveBeenCalledWith({ preventScroll: true })
    expect(document.activeElement).toBe(table)
  })

  it('滚动位置在窗口当前的滚动位置上算', () => {
    const table = setupTable(-397, true)
    const scrollTo = stubScrollTo()
    vi.spyOn(window, 'scrollY', 'get').mockReturnValue(691)

    focusBelowTopbar(table)

    expect(scrollTo).toHaveBeenCalledWith({ top: 691 - 397 - 88, behavior: 'instant' })
  })

  it('不调用容器的 scrollIntoView：持续集成的 Chromium 上它不留 scroll-margin-top 的间距', () => {
    const table = setupTable(30, true)
    stubScrollTo()
    const scrollIntoView = vi.fn()
    table.scrollIntoView = scrollIntoView

    focusBelowTopbar(table)

    expect(scrollIntoView).not.toHaveBeenCalled()
  })
})

describe('revealThenFocus：面板容器先滚到吸顶顶栏下方，焦点再交给容器内的目标', () => {
  it('滚动的是容器，聚焦的是目标，聚焦不带动滚动', () => {
    const container = document.createElement('section')
    const heading = document.createElement('h2')
    heading.tabIndex = -1
    container.appendChild(heading)
    document.body.appendChild(container)
    const scrollIntoView = vi.fn()
    container.scrollIntoView = scrollIntoView
    const focus = vi.spyOn(heading, 'focus')

    revealThenFocus(container, heading)

    expect(scrollIntoView).toHaveBeenCalledWith({ block: 'start' })
    expect(focus).toHaveBeenCalledWith({ preventScroll: true })
    expect(document.activeElement).toBe(heading)
  })
})
