import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import MemberPicker from '../../src/shared/components/MemberPicker.vue'
import type { MemberPickerOption } from '../../src/shared/components/MemberPicker.vue'

const CANDIDATES: MemberPickerOption[] = [
  { id: '7', name: '顾清言', status: 'active' },
  { id: '8', name: '陈默', status: 'archived' },
]

function mountPicker(searchMembers: (keyword: string) => Promise<MemberPickerOption[]> = vi.fn().mockResolvedValue([]), submitLabel?: string) {
  const wrapper = mount(MemberPicker, { props: { searchMembers, ...(submitLabel === undefined ? {} : { submitLabel }) } })
  const button = (label: string) => wrapper.findAll('button').find(candidate => candidate.text() === label)!
  return { wrapper, searchMembers, button }
}

describe('会员选择器（MemberPicker）', () => {
  it('提交按钮文字默认「查询」，可经 submitLabel 按调用页的动作改名', () => {
    expect(mountPicker().wrapper.get('button[type="submit"]').text()).toBe('查询')
    expect(mountPicker(undefined, '查询推荐').wrapper.get('button[type="submit"]').text()).toBe('查询推荐')
  })

  it('编号输入只保留数字：夹带的非数字字符被去掉', async () => {
    const { wrapper } = mountPicker()
    const input = wrapper.get('#picker-member-id')
    await input.setValue('12a4')
    expect((input.element as HTMLInputElement).value).toBe('124')
    await input.setValue('abc')
    expect((input.element as HTMLInputElement).value).toBe('')
  })

  it('编号非法时显示错误文案且提交按钮禁用；合法后错误消失、按钮启用，提交发出 select（值为编号）', async () => {
    const { wrapper } = mountPicker()
    const input = wrapper.get('#picker-member-id')
    const submit = () => wrapper.get('button[type="submit"]')
    // 初始为空：不显示错误，但按钮禁用。
    expect(wrapper.find('#picker-member-id-error').exists()).toBe(false)
    expect(submit().attributes('disabled')).toBeDefined()
    await input.setValue('0')
    expect(wrapper.get('#picker-member-id-error').text()).toBe('会员编号应是不以 0 开头的正整数。')
    expect(submit().attributes('disabled')).toBeDefined()
    await input.setValue('7')
    expect(wrapper.find('#picker-member-id-error').exists()).toBe(false)
    expect(submit().attributes('disabled')).toBeUndefined()
    await wrapper.get('form').trigger('submit')
    expect(wrapper.emitted('select')).toEqual([['7']])
  })

  it('点「搜索会员」调用 searchMembers：关键字先去首尾空白', async () => {
    const searchMembers = vi.fn().mockResolvedValue([])
    const { wrapper, button } = mountPicker(searchMembers)
    await wrapper.get('#picker-keyword').setValue('  顾清言  ')
    await button('搜索会员').trigger('click')
    await flushPromises()
    expect(searchMembers).toHaveBeenCalledTimes(1)
    expect(searchMembers).toHaveBeenCalledWith('顾清言')
  })

  it('关键字超过 100 个码点截到 100（按码点数，不按 UTF-16 单元）', async () => {
    const searchMembers = vi.fn().mockResolvedValue([])
    const { wrapper, button } = mountPicker(searchMembers)
    // 「𠮷」一个码点占两个 UTF-16 单元：120 个码点是 240 个单元，截断后应是 100 个码点。
    await wrapper.get('#picker-keyword').setValue('𠮷'.repeat(120))
    await button('搜索会员').trigger('click')
    await flushPromises()
    expect(searchMembers).toHaveBeenCalledWith('𠮷'.repeat(100))
  })

  it('搜索期间显示进行状态并禁用搜索按钮，结束后状态消失', async () => {
    let resolveSearch!: (value: MemberPickerOption[]) => void
    const searchMembers = vi.fn().mockImplementation(() => new Promise<MemberPickerOption[]>(resolve => { resolveSearch = resolve }))
    const { wrapper, button } = mountPicker(searchMembers)
    button('搜索会员').trigger('click')
    await flushPromises()
    const pending = wrapper.get('.member-picker__search-state')
    expect(pending.text()).toBe('正在搜索会员…')
    expect(pending.attributes('role')).toBe('status')
    expect(button('搜索会员').attributes('disabled')).toBeDefined()
    resolveSearch([])
    await flushPromises()
    // 进行状态与无结果提示共用 member-picker__search-state 类，用文本区分两者。
    expect(wrapper.text()).not.toContain('正在搜索会员…')
    expect(wrapper.get('.member-picker__search-state').text()).toBe('没有找到匹配的会员，换个关键字再搜。')
  })

  it('搜索失败显示可重试的错误态，点「重新搜索」再调用一次', async () => {
    const searchMembers = vi.fn().mockRejectedValueOnce(new Error('网络中断')).mockResolvedValueOnce(CANDIDATES)
    const { wrapper, button } = mountPicker(searchMembers)
    await button('搜索会员').trigger('click')
    await flushPromises()
    const error = wrapper.get('.state-err')
    expect(error.get('h2').text()).toBe('搜索会员失败')
    expect(error.get('p').text()).toBe('暂时无法连接服务。请检查网络后重试。')
    await button('重新搜索').trigger('click')
    await flushPromises()
    expect(searchMembers).toHaveBeenCalledTimes(2)
    expect(wrapper.find('.state-err').exists()).toBe(false)
    expect(wrapper.findAll('tbody tr')).toHaveLength(2)
  })

  it('没有匹配结果时显示提示语', async () => {
    const { wrapper, button } = mountPicker()
    await button('搜索会员').trigger('click')
    await flushPromises()
    expect(wrapper.get('.member-picker__search-state').text()).toBe('没有找到匹配的会员，换个关键字再搜。')
  })

  it('表单按工作面排布：外层是 member-picker 容器，form 带必填图例；编号输入框不带占位符，姓名占位符保留', () => {
    const { wrapper } = mountPicker()
    expect(wrapper.get('.member-picker > form.sheet.form').attributes('aria-label')).toBe('选择会员')
    expect(wrapper.get('form .form__legend').text()).toBe('带 * 的为必填项')
    expect((wrapper.get('#picker-member-id').element as HTMLInputElement).placeholder).toBe('')
    expect((wrapper.get('#picker-keyword').element as HTMLInputElement).placeholder).toBe('按姓名搜索')
    expect(wrapper.get('#picker-keyword').attributes('aria-describedby')).toBe('picker-keyword-hint')
    expect(wrapper.get('#picker-keyword-hint').text()).toBe('可留空')
  })

  it('有结果时候选表显示号牌编号、姓名与状态徽标，四个单元格各带列类，点「选择」发出 select', async () => {
    const searchMembers = vi.fn().mockResolvedValue(CANDIDATES)
    const { wrapper, button } = mountPicker(searchMembers)
    await button('搜索会员').trigger('click')
    await flushPromises()
    // 候选表收在下方的独立纸面里，与表单工作面分开；外层 table-block 与内层 sheet 提供列超宽时的横向滚动。
    expect(wrapper.find('.member-picker > .table-block').exists()).toBe(true)
    expect(wrapper.find('.member-picker > .table-block > .sheet > table.data.member-picker__results').exists()).toBe(true)
    const rows = wrapper.findAll('tbody tr')
    expect(rows).toHaveLength(2)
    expect(rows[0]!.get('td.c-id .plate.num').text()).toBe('7')
    expect(rows[0]!.get('td.c-name').text()).toBe('顾清言')
    expect(rows[0]!.get('td.c-status .badge-ok').text()).toBe('有效')
    expect(rows[0]!.get('td.member-picker__action').text()).toBe('选择')
    expect(rows[1]!.get('td.c-status .badge-muted').text()).toBe('已归档')
    await rows[0]!.findAll('button').find(candidate => candidate.text() === '选择')!.trigger('click')
    expect(wrapper.emitted('select')).toEqual([['7']])
  })
})
