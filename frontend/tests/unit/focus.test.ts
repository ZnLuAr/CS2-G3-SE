import { afterEach, describe, expect, it, vi } from 'vitest'
import { focusBelowTopbar, revealThenFocus } from '../../src/shared/focus'

/** jsdom 不做布局：矩形由用例直接给元素打桩。 */
function rect(top: number, bottom: number): DOMRect {
  return { top, bottom, left: 0, right: 0, width: 0, height: bottom - top, x: 0, y: top } as DOMRect
}

/** 造一个带 tabindex 的列表容器（表格），上沿在 top；withTopbar 为真时页面上另有下沿在 72px 的吸顶顶栏。 */
function setupTable(top: number, withTopbar: boolean) {
  if (withTopbar) {
    const topbar = document.createElement('header')
    topbar.className = 'topbar'
    topbar.getBoundingClientRect = () => rect(0, 72)
    document.body.appendChild(topbar)
  }
  const table = document.createElement('table')
  table.tabIndex = -1
  table.getBoundingClientRect = () => rect(top, top + 300)
  // jsdom 没有实现 scrollIntoView：打桩后断言调用。
  const scrollIntoView = vi.fn()
  table.scrollIntoView = scrollIntoView
  document.body.appendChild(table)
  return { table, scrollIntoView }
}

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
    { name: '页面没有顶栏元素，容器在视口外', topbar: false, top: window.innerHeight + 100, scrolls: true },
  ])('$name：是否滚动为 $scrolls', ({ topbar, top, scrolls }) => {
    const { table, scrollIntoView } = setupTable(top, topbar)
    const focus = vi.spyOn(table, 'focus')

    focusBelowTopbar(table)

    expect(scrollIntoView.mock.calls).toEqual(scrolls ? [[{ block: 'start' }]] : [])
    // 聚焦自己不再触发滚动：浏览器按目标元素对齐的聚焦滚动不会应用容器上的 scroll-margin-top。
    expect(focus).toHaveBeenCalledOnce()
    expect(focus).toHaveBeenCalledWith({ preventScroll: true })
    expect(document.activeElement).toBe(table)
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
