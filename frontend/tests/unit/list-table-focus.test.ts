import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import type { Component } from 'vue'
import RoomTable from '../../src/features/courses/venues/components/RoomTable.vue'
import CoachTable from '../../src/features/courses/coaches/components/CoachTable.vue'
import AccountTable from '../../src/features/accounts/components/AccountTable.vue'

/** jsdom 不做布局：吸顶顶栏下沿在 72px，表格上沿由 tableTop 给出（默认 30px，被顶栏盖住），矩形由用例直接给元素打桩。 */
function stubLayout(table: HTMLElement, tableTop = 30): ReturnType<typeof vi.fn> {
  const topbar = document.createElement('header')
  topbar.className = 'topbar'
  topbar.getBoundingClientRect = () => ({ top: 0, bottom: 72 } as DOMRect)
  document.body.appendChild(topbar)
  table.getBoundingClientRect = () => ({ top: tableTop, bottom: tableTop + 400 } as DOMRect)
  // jsdom 没有实现 scrollIntoView：打桩后断言调用。
  const scrollIntoView = vi.fn()
  table.scrollIntoView = scrollIntoView
  return scrollIntoView
}

afterEach(() => {
  document.body.replaceChildren()
})

const TABLES = [
  { name: '场地表格', component: RoomTable as Component, selector: 'table.room-table' },
  { name: '教练表格', component: CoachTable as Component, selector: 'table.coach-table' },
  { name: '账号表格', component: AccountTable as Component, selector: 'table.account-table' },
]

// 三个列表表格在触发行不在文档里时由页面调用 focusTable：只调用 focus() 时，持续集成的 Chromium 会把表格上沿
// 滚到视口顶端、不应用 scroll-margin-top，表头被吸顶顶栏盖住，所以都经 focusBelowTopbar 先滚回顶栏下方。
describe('列表表格的 focusTable：上沿被吸顶顶栏盖住时先滚回顶栏下方，再把焦点交给表格', () => {
  it.each(TABLES)('$name', ({ component, selector }) => {
    // 不附到 document，focus() 不会改 document.activeElement。
    const wrapper = mount(component, { attachTo: document.body, props: { rows: [] } })
    const table = wrapper.get(selector).element as HTMLTableElement
    const scrollIntoView = stubLayout(table)

    ;(wrapper.vm as unknown as { focusTable: () => void }).focusTable()

    expect(scrollIntoView).toHaveBeenCalledWith({ block: 'start' })
    expect(document.activeElement).toBe(table)
    wrapper.unmount()
  })
})

describe('列表表格的 focusTable：上沿已经露在顶栏下方时只聚焦，不动滚动位置', () => {
  it.each(TABLES)('$name', ({ component, selector }) => {
    const wrapper = mount(component, { attachTo: document.body, props: { rows: [] } })
    const table = wrapper.get(selector).element as HTMLTableElement
    const scrollIntoView = stubLayout(table, 80)

    ;(wrapper.vm as unknown as { focusTable: () => void }).focusTable()

    expect(scrollIntoView).not.toHaveBeenCalled()
    expect(document.activeElement).toBe(table)
    wrapper.unmount()
  })
})
