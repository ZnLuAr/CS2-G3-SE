import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import BookingActions from '../../src/features/attendance/components/BookingActions.vue'
import RosterVerifyPanel from '../../src/features/attendance/components/RosterVerifyPanel.vue'
import type { BookingView, RosterActionType, VerifyPhase } from '../../src/features/attendance/api'
import type { CourseSessionView } from '../../src/features/courses/sessions/api'

// jsdom 没有实现 <dialog> 的 showModal / close：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件，和浏览器一致。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
})

function session(startsAtMinutes: number, endsAtMinutes: number, status: CourseSessionView['status'] = 'scheduled'): CourseSessionView {
  const at = (minutes: number) => new Date(Date.now() + minutes * 60_000).toISOString()
  return {
    id: '9001',
    course: { id: '21', name: '体态评估体验课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: '2026-11-21T06:30:00Z', updatedAt: '2026-11-21T06:30:00Z' },
    coach: { id: '13', name: '李教练', isActive: true, createdAt: '2026-10-01T02:00:00Z', updatedAt: '2026-10-01T02:00:00Z' },
    room: { id: '4', name: '私教室 B', location: null, isActive: true, createdAt: '2026-10-01T02:00:00Z', updatedAt: '2026-10-01T02:00:00Z' },
    courseName: '体态评估体验课',
    kind: 'private',
    durationMinutes: 60,
    startsAt: at(startsAtMinutes),
    endsAt: at(endsAtMinutes),
    capacity: 1,
    occupiedCount: 0,
    availableCount: 1,
    status,
    createdAt: '2026-11-21T06:30:00Z',
    updatedAt: '2026-11-21T06:30:00Z',
  }
}

function booking(status: BookingView['status'], startsAtMinutes: number, endsAtMinutes: number, overrides: Partial<BookingView> = {}): BookingView {
  return {
    id: '8001',
    memberId: '12',
    memberName: '测试会员',
    lessonPackageId: '55',
    session: session(startsAtMinutes, endsAtMinutes),
    status,
    bookedAt: '2026-11-21T06:30:00Z',
    checkedInAt: status === 'checked_in' ? '2026-12-08T10:00:00Z' : null,
    closedAt: status === 'completed' || status === 'no_show' ? '2026-12-08T11:00:00Z' : null,
    ...overrides,
  }
}

function mountActions(props: { booking: BookingView; now?: number; busy?: RosterActionType | null; anyBusy?: boolean }) {
  return mount(BookingActions, {
    props: { now: Date.now(), busy: null, ...props },
  })
}

describe('名单行动作按钮组（BookingActions）', () => {
  it('课中已签到行：只有「更正为未到场」，确认文案写明清空签到时间', async () => {
    const wrapper = mountActions({ booking: booking('checked_in', -10, 50) })
    expect(wrapper.findAll('.roster-actions > button').map(button => button.text())).toEqual(['更正为未到场'])
    await wrapper.get('.roster-actions > button').trigger('click')
    expect(wrapper.get('.dialog__title').text()).toBe('确认更正为未到场？')
    expect(wrapper.get('.dialog__message').text()).toContain('将清空 测试会员 的签到时间')
    // 更正是非破坏性动作，确认键不是实色红。
    expect(wrapper.get('.dialog__actions .btn-secondary').text()).toBe('更正')
    await wrapper.get('.dialog__actions .btn-secondary').trigger('click')
    expect(wrapper.emitted('submit')).toEqual([['absent']])
  })

  it('课后已预约行：补签与缺席，缺席是红字次按钮、对话框确认键实色红', async () => {
    const wrapper = mountActions({ booking: booking('reserved', -120, -60) })
    const buttons = wrapper.findAll('.roster-actions > button')
    expect(buttons.map(button => button.text())).toEqual(['补签', '标记缺席'])
    expect(buttons[0]!.classes()).toContain('btn-secondary')
    expect(buttons[1]!.classes()).toContain('btn-danger')

    await buttons[1]!.trigger('click')
    expect(wrapper.get('.dialog__title').text()).toBe('确认标记为缺席？')
    const confirmButton = wrapper.get('.dialog__actions').findAll('button')[1]!
    expect(confirmButton.classes()).toContain('btn-danger--solid')
    await confirmButton.trigger('click')
    expect(wrapper.emitted('submit')).toEqual([['no-show']])
  })

  it('课前已预约行：无动作按钮只有弱提示', () => {
    const wrapper = mountActions({ booking: booking('reserved', 60, 120) })
    expect(wrapper.findAll('.roster-actions > button')).toHaveLength(0)
    expect(wrapper.get('.roster-hint').text()).toBe('开课后可签到')
    // 对话框未打开：dialog 元素没有 open 属性。
    expect(wrapper.get('dialog').attributes('open')).toBeUndefined()
  })

  it('busy 非空时按钮禁用且点击不打开对话框', async () => {
    const wrapper = mountActions({ booking: booking('reserved', -10, 50), busy: 'no-show' })
    const button = wrapper.get('.roster-actions > button')
    expect(button.attributes('disabled')).toBeDefined()
    await button.trigger('click')
    // 对话框没打开（pending 仍为 null）：dialog 元素没有 open 属性，也没有 submit 事件。
    expect(wrapper.get('dialog').attributes('open')).toBeUndefined()
    expect(wrapper.emitted('submit')).toBeUndefined()
  })

  it('anyBusy 为真时（另一行有在途动作）本行按钮也禁用，点击不打开对话框', async () => {
    const wrapper = mountActions({ booking: booking('reserved', -10, 50), anyBusy: true })
    const button = wrapper.get('.roster-actions > button')
    expect(button.attributes('disabled')).toBeDefined()
    await button.trigger('click')
    expect(wrapper.get('dialog').attributes('open')).toBeUndefined()
    expect(wrapper.emitted('submit')).toBeUndefined()
  })

  it('确认后到提交完成前对话框关闭，重复确认只发一次', async () => {
    const wrapper = mountActions({ booking: booking('reserved', -10, 50) })
    await wrapper.get('.roster-actions > button').trigger('click')
    await wrapper.get('.dialog__actions .btn-secondary').trigger('click')
    expect(wrapper.emitted('submit')).toEqual([['check-in']])
    // 对话框已关（open 属性移除），再触发 confirm 不再发事件。
    await wrapper.get('.dialog__actions .btn-secondary').trigger('click')
    expect(wrapper.emitted('submit')).toHaveLength(1)
    await flushPromises()
  })
})

describe('待核实面板（RosterVerifyPanel）', () => {
  function mountPanel(action: RosterActionType, phase: VerifyPhase, row: BookingView) {
    return mount(RosterVerifyPanel, { props: { action, phase, booking: row } })
  }

  it('checking：查询中文案，再查一次禁用', () => {
    const wrapper = mountPanel('check-in', 'checking', booking('reserved', -10, 50))
    expect(wrapper.text()).toContain('正在重读学员名单，核对上次操作的结果…')
    expect(wrapper.get('button').attributes('disabled')).toBeDefined()
  })

  it('签到核实成功：文案只描述服务端记录，不含「已生效」；再查一次发出 recheck', async () => {
    const wrapper = mountPanel('check-in', 'confirmed', booking('checked_in', -10, 50, { checkedInAt: '2026-12-08T10:00:00Z' }))
    const text = wrapper.text()
    expect(text).toContain('已核对服务端记录')
    expect(text).not.toContain('操作结果待核实')
    expect(text).toContain('服务端记录：这条预约已签到，签到时间 2026-12-08 18:00')
    expect(text).toContain('结果以服务端记录为准。')
    expect(text).not.toContain('已生效')
    await wrapper.get('button').trigger('click')
    expect(wrapper.emitted('recheck')).toHaveLength(1)
  })

  it('签到核实未达成：说明仍是已预约', () => {
    const wrapper = mountPanel('check-in', 'unconfirmed', booking('reserved', -10, 50))
    expect(wrapper.text()).toContain('名单上这条预约仍是已预约，上次的签到可能没有生效，或还在处理中。点「再查一次」只会重新读取名单，不会重复提交上次的操作。')
  })

  it('补签与签到的称呼分开；更正为未到场的两种结论', () => {
    const present = mountPanel('present', 'unconfirmed', booking('reserved', -120, -60))
    expect(present.text()).toContain('上次的补签可能没有生效，或还在处理中。')

    const absentOk = mountPanel('absent', 'confirmed', booking('reserved', -10, 50, { checkedInAt: null }))
    expect(absentOk.text()).toContain('服务端记录：这条预约已回到已预约，签到时间已清空。')
    expect(absentOk.text()).toContain('结果以服务端记录为准。')

    const absentNo = mountPanel('absent', 'unconfirmed', booking('checked_in', -10, 50))
    expect(absentNo.text()).toContain('名单上这条预约仍是已签到，上次的更正可能没有生效，或还在处理中。点「再查一次」只会重新读取名单，不会重复提交上次的操作。')
  })

  it('消课的两种结论：成功写明结算时间与扣 1 节；未达成说明当前状态', () => {
    const ok = mountPanel('complete', 'confirmed', booking('completed', -120, -60))
    expect(ok.text()).toContain('服务端记录：这条预约已完成消课，结算完成时间 2026-12-08 19:00，课包扣除 1 节。')
    expect(ok.text()).toContain('结果以服务端记录为准。')

    const no = mountPanel('complete', 'unconfirmed', booking('checked_in', -120, -60))
    expect(no.text()).toContain('名单上这条预约是已签到，上次的消课可能没有生效，或还在处理中。点「再查一次」只会重新读取名单，不会重复提交上次的操作。')
  })

  it('缺席的两种结论', () => {
    const ok = mountPanel('no-show', 'confirmed', booking('no_show', -120, -60))
    expect(ok.text()).toContain('服务端记录：这条预约已标记缺席，处理时间 2026-12-08 19:00，不扣除课节。')
    expect(ok.text()).toContain('结果以服务端记录为准。')

    const no = mountPanel('no-show', 'unconfirmed', booking('reserved', -120, -60))
    expect(no.text()).toContain('名单上这条预约仍是已预约，上次的缺席标记可能没有生效，或还在处理中。点「再查一次」只会重新读取名单，不会重复提交上次的操作。')
  })

  // 评审应修 2 的回归：消课与标记缺席是破坏性操作，确认框正文要写明对谁执行（姓名、会员编号）与动到哪个课包。
  it('消课与标记缺席的确认框正文写明目标会员、会员编号与课包编号', async () => {
    const complete = mountActions({ booking: booking('checked_in', -120, -60) })
    await complete.get('.roster-actions > button').trigger('click')
    expect(complete.get('.dialog__title').text()).toBe('确认消课？')
    expect(complete.get('.dialog__message').text()).toBe('将为 测试会员（会员编号 12）从课包（编号 55）扣除 1 节并完成结算；结算后不能再更正到场状态。')

    // 课后已预约行的两枚按钮是「补签」「标记缺席」，第二枚打开标记缺席对话框。
    const noShow = mountActions({ booking: booking('reserved', -120, -60) })
    const buttons = noShow.findAll('.roster-actions > button')
    expect(buttons.map(button => button.text())).toEqual(['补签', '标记缺席'])
    await buttons[1]!.trigger('click')
    expect(noShow.get('.dialog__title').text()).toBe('确认标记为缺席？')
    expect(noShow.get('.dialog__message').text()).toBe('将为 测试会员（会员编号 12）标记缺席：释放 1 节课包占用、不扣除课节；标记后不能再补签。')
  })

  it('名单查询失败：停留查询失败提示，可再查一次', async () => {
    const wrapper = mountPanel('check-in', 'unavailable', booking('reserved', -10, 50))
    expect(wrapper.text()).toContain('暂时读不到名单。点「再查一次」只会重新读取名单，不会重复提交上次的操作。')
    expect(wrapper.get('button').text()).toBe('再查一次')
    expect(wrapper.get('button').attributes('disabled')).toBeUndefined()
    await wrapper.get('button').trigger('click')
    expect(wrapper.emitted('recheck')).toHaveLength(1)
  })
})
