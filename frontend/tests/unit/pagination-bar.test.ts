import { describe, expect, it } from 'vitest'
import { mount, type VueWrapper } from '@vue/test-utils'
import PaginationBar from '../../src/shared/components/PaginationBar.vue'

const PAGE_SIZES = [20, 50, 100]

function mountBar(page: number, total = 128, pageSize = 20) {
  return mount(PaginationBar, { props: { page, pageSize, total, noun: '位会员', pageSizeOptions: PAGE_SIZES } })
}

/** 页码区从左到右的文字：上一页、页码与省略号、下一页。 */
function labels(wrapper: VueWrapper) {
  return wrapper.findAll('.pages > *').map(node => node.text())
}

function pageButtons(wrapper: VueWrapper) {
  return wrapper.findAll('.pages button')
}

describe('分页条', () => {
  it('总页数不超过 5 时列出全部页码', () => {
    expect(labels(mountBar(2, 60, 20))).toEqual(['上一页', '1', '2', '3', '下一页'])
    expect(labels(mountBar(3, 128, 50))).toEqual(['上一页', '1', '2', '3', '下一页'])
  })

  it('总页数超过 5 时页码窗口随当前页移动：首页段、中段、末页段', () => {
    expect(labels(mountBar(1))).toEqual(['上一页', '1', '2', '3', '4', '5', '…', '7', '下一页'])
    expect(labels(mountBar(3))).toEqual(['上一页', '1', '2', '3', '4', '5', '…', '7', '下一页'])
    expect(labels(mountBar(4))).toEqual(['上一页', '1', '…', '3', '4', '5', '…', '7', '下一页'])
    expect(labels(mountBar(5))).toEqual(['上一页', '1', '…', '3', '4', '5', '6', '7', '下一页'])
    expect(labels(mountBar(7))).toEqual(['上一页', '1', '…', '3', '4', '5', '6', '7', '下一页'])
  })

  it('当前页带 aria-current；点击页码与上一页 / 下一页发出 update:page，再点当前页不重复发', async () => {
    const wrapper = mountBar(2)
    expect(wrapper.get('[aria-current="page"]').text()).toBe('2')
    const buttons = pageButtons(wrapper)
    expect(buttons[0]!.attributes('disabled')).toBeUndefined()
    expect(buttons.at(-1)!.attributes('disabled')).toBeUndefined()

    await buttons[0]!.trigger('click')
    await wrapper.get('[aria-current="page"]').trigger('click')
    await buttons.filter(button => button.text() === '7')[0]!.trigger('click')
    expect(wrapper.emitted('update:page')).toEqual([[1], [7]])
  })

  it('首页禁用上一页，末页禁用下一页；没有记录时总页数按 1 计且两个按钮都禁用', () => {
    expect(pageButtons(mountBar(1))[0]!.attributes('disabled')).toBeDefined()
    expect(pageButtons(mountBar(7)).at(-1)!.attributes('disabled')).toBeDefined()

    const empty = mountBar(1, 0)
    expect(empty.text()).toContain('共 0 位会员')
    expect(labels(empty)).toEqual(['上一页', '1', '下一页'])
    expect(pageButtons(empty)[0]!.attributes('disabled')).toBeDefined()
    expect(pageButtons(empty).at(-1)!.attributes('disabled')).toBeDefined()
  })

  it('切换每页条数发出 update:pageSize', async () => {
    const wrapper = mountBar(1)
    await wrapper.get('select').setValue('50')
    expect(wrapper.emitted('update:pageSize')).toEqual([[50]])
    await wrapper.get('select').setValue('20')
    expect(wrapper.emitted('update:pageSize')).toEqual([[50]])
  })
})
