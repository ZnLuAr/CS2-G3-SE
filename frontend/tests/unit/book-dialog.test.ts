import { beforeAll, describe, expect, it } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import BookDialog from '../../src/features/reservations/components/BookDialog.vue'
import type { CourseSessionView } from '../../src/features/courses/sessions/api'
import type { EntityId } from '../../src/shared/api/types'

// jsdom 没有实现 <dialog> 的 showModal / close：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
})

function session(overrides: Partial<CourseSessionView> = {}): CourseSessionView {
  return {
    id: '9001',
    course: { id: '21', name: '体态评估体验课', description: '第一次来店的建议入口。', kind: 'private', durationMinutes: 60, isActive: true, createdAt: '2026-11-21T06:30:00Z', updatedAt: '2026-11-21T06:30:00Z' },
    coach: { id: '13', name: '李教练', isActive: true, createdAt: '2026-10-01T02:00:00Z', updatedAt: '2026-10-01T02:00:00Z' },
    room: { id: '4', name: '私教室 B', location: '2 层东区', isActive: true, createdAt: '2026-10-01T02:00:00Z', updatedAt: '2026-10-01T02:00:00Z' },
    courseName: '体态评估体验课',
    kind: 'private',
    durationMinutes: 60,
    startsAt: '2099-01-05T02:00:00Z',
    endsAt: '2099-01-05T03:00:00Z',
    capacity: 1,
    occupiedCount: 0,
    availableCount: 1,
    status: 'scheduled',
    createdAt: '2026-11-21T06:30:00Z',
    updatedAt: '2026-11-21T06:30:00Z',
    ...overrides,
  }
}

async function mountDialog(props: Record<string, unknown> = {}): Promise<VueWrapper> {
  const wrapper = mount(BookDialog, {
    props: { open: true, role: 'member', session: session(), ...props },
  })
  await flushPromises()
  return wrapper
}

const confirmEventsOf = (wrapper: VueWrapper) => wrapper.emitted<{ lessonPackageId: EntityId; mode: 'book' | 'waitlist' }>('confirm') ?? []
const openEventsOf = (wrapper: VueWrapper) => wrapper.emitted<[boolean]>('update:open') ?? []

/** switchMode 经 defineExpose 暴露，wrapper.vm 的静态类型上看不到，测试里经断言调用。 */
function switchModeOf(wrapper: VueWrapper, mode: 'book' | 'waitlist') {
  ;(wrapper.vm as unknown as { switchMode: (next: 'book' | 'waitlist') => void }).switchMode(mode)
}

describe('预约确认对话框（会员态）', () => {
  it('打开时展示标题与课次摘要（课程、时间、编号、教练、余位）和课包编号字段', async () => {
    const wrapper = await mountDialog()
    expect(wrapper.get('.dialog__title').text()).toBe('确认预约该课次？')
    const lines = wrapper.findAll('.dialog__message').map(line => line.text())
    expect(lines).toEqual([
      '课程《体态评估体验课》',
      expect.stringContaining('2099-01-05'),
      '课次编号 9001',
      '教练 李教练',
      '余位 1',
    ])
    expect(wrapper.get('#book-package-id').attributes('aria-required')).toBe('true')
    expect(wrapper.get('#book-package-id-hint').text()).toContain('私教课包编号')
    // 取消是主按钮，避免误点提交。
    expect(wrapper.get('.dialog__actions .btn-primary').text()).toBe('再想想')
    expect(wrapper.findAll('.dialog__actions .btn').map(button => button.text())).toContain('确认预约')
  })

  it('课包编号为空或不是不以 0 开头的正整数时在字段下提示，不发 confirm；输入框只留数字', async () => {
    const target = await mountDialog()
    const buttons = target.findAll('.dialog__actions button')
    const submitButton = buttons.find(button => button.text() === '确认预约')!

    await submitButton.trigger('click')
    expect(target.get('#book-package-id-error').text()).toBe('请填写课包编号。')
    expect(confirmEventsOf(target)).toHaveLength(0)

    await target.get('#book-package-id').setValue('abc12x')
    // 只保留数字：非法字符被剥掉，错误说明随输入消失。
    expect((target.get('#book-package-id').element as HTMLInputElement).value).toBe('12')
    expect(target.find('#book-package-id-error').exists()).toBe(false)

    await target.get('#book-package-id').setValue('0123')
    await submitButton.trigger('click')
    expect(target.get('#book-package-id-error').text()).toBe('课包编号应是不以 0 开头的正整数。')
    expect(confirmEventsOf(target)).toHaveLength(0)

    await target.get('#book-package-id').setValue('77')
    await submitButton.trigger('click')
    expect(confirmEventsOf(target)).toEqual([[{ lessonPackageId: '77', mode: 'book' }]])
  })

  it('服务端拒绝的说明显示在正文下方，输入保留；提交在途时按钮禁用并显示「正在提交…」', async () => {
    const wrapper = await mountDialog({ error: '该课次已满。候补功能随后开放。', pending: true })
    expect(wrapper.get('.notice--err').text()).toBe('该课次已满。候补功能随后开放。')
    const submitButton = wrapper.findAll('.dialog__actions button').find(button => button.text() === '正在提交…')!
    expect(submitButton.attributes('disabled')).toBeDefined()
    expect(wrapper.get('#book-package-id').attributes('disabled')).toBeDefined()
  })

  it('「再想想」或 Esc 关闭对话框并发出 update:open(false)', async () => {
    const wrapper = await mountDialog()
    await wrapper.get('.dialog__actions .btn-primary').trigger('click')
    expect(openEventsOf(wrapper)).toEqual([[false]])
  })

  it('提交在途时 Esc 与遮罩点击的关闭被拦住，「再想想」已禁用', async () => {
    const wrapper = await mountDialog({ pending: true })
    // Esc 在原生对话框上先派发 cancel 事件，preventDefault 后浏览器不再关闭。
    const cancellations: Event[] = []
    wrapper.get('dialog').element.addEventListener('cancel', event => cancellations.push(event))
    await wrapper.get('dialog').trigger('cancel')
    expect(cancellations[0]!.defaultPrevented).toBe(true)
    // 遮罩点击：点到 <dialog> 本身按落在遮罩上处理，在途时不关闭。
    await wrapper.get('dialog').trigger('click')
    expect(openEventsOf(wrapper)).toHaveLength(0)
    expect(wrapper.get('.dialog__actions .btn-primary').attributes('disabled')).toBeDefined()
  })
})

describe('预约确认对话框（前台态）', () => {
  it('正文只展示会员、课次与课包摘要；确认直接发 props 里的编号，没有输入框', async () => {
    const wrapper = await mountDialog({
      role: 'front',
      session: null,
      member: { id: '12', name: '顾清言' },
      sessionId: '9001',
      lessonPackageId: '77',
    })
    expect(wrapper.get('.dialog__title').text()).toBe('确认为该会员预约此课次？')
    const lines = wrapper.findAll('.dialog__message').map(line => line.text())
    expect(lines).toEqual(['会员：顾清言（编号 12）', '课次编号 9001', '课包编号 77'])
    expect(wrapper.find('input').exists()).toBe(false)
    const submitButton = wrapper.findAll('.dialog__actions button').find(button => button.text() === '确认预约')!
    await submitButton.trigger('click')
    expect(confirmEventsOf(wrapper)).toEqual([[{ lessonPackageId: '77', mode: 'book' }]])
  })
})

describe('预约确认对话框的候补确认态', () => {
  it('会员态打开已满课次时直接进入候补确认：满员说明、课节规则与「加入候补」按钮，课包仍必填', async () => {
    const wrapper = await mountDialog({ session: session({ occupiedCount: 1, availableCount: 0 }) })
    expect(wrapper.get('.dialog__title').text()).toBe('加入候补队列？')
    const lines = wrapper.findAll('.dialog__message').map(line => line.text())
    expect(lines).toEqual([
      '课程《体态评估体验课》',
      expect.stringContaining('2099-01-05'),
      '课次编号 9001',
      '教练 李教练',
      '该课次已满。',
      '是否加入候补队列？',
      '候补期间不占用课包课节，转正为预约时才占用。',
    ])
    // 候补同样要选课包；取消仍是主按钮。
    expect(wrapper.get('#book-package-id').attributes('aria-required')).toBe('true')
    expect(wrapper.get('.dialog__actions .btn-primary').text()).toBe('再想想')
    expect(wrapper.findAll('.dialog__actions .btn').map(button => button.text())).toContain('加入候补')

    await wrapper.findAll('.dialog__actions button').find(button => button.text() === '加入候补')!.trigger('click')
    expect(wrapper.get('#book-package-id-error').text()).toBe('请填写课包编号。')
    expect(confirmEventsOf(wrapper)).toHaveLength(0)

    await wrapper.get('#book-package-id').setValue('77')
    await wrapper.findAll('.dialog__actions button').find(button => button.text() === '加入候补')!.trigger('click')
    expect(confirmEventsOf(wrapper)).toEqual([[{ lessonPackageId: '77', mode: 'waitlist' }]])
  })

  it('调用方经 switchMode 切换：预约被满员拒绝后切入候补确认（课包保留），被告知尚有空位后切回预约', async () => {
    const wrapper = await mountDialog()
    await wrapper.get('#book-package-id').setValue('77')
    switchModeOf(wrapper, 'waitlist')
    await flushPromises()
    expect(wrapper.get('.dialog__title').text()).toBe('加入候补队列？')
    expect(wrapper.text()).toContain('该课次已满。')
    expect((wrapper.get('#book-package-id').element as HTMLInputElement).value).toBe('77')

    switchModeOf(wrapper, 'book')
    await flushPromises()
    expect(wrapper.get('.dialog__title').text()).toBe('确认预约该课次？')
    expect(wrapper.text()).toContain('余位 1')
    expect(wrapper.text()).not.toContain('是否加入候补队列？')
  })

  it('前台态切入候补确认后正文带满员说明，确认仍直接发 props 里的编号', async () => {
    const wrapper = await mountDialog({
      role: 'front',
      session: null,
      member: { id: '12', name: '顾清言' },
      sessionId: '9001',
      lessonPackageId: '77',
    })
    switchModeOf(wrapper, 'waitlist')
    await flushPromises()
    expect(wrapper.get('.dialog__title').text()).toBe('加入候补队列？')
    const lines = wrapper.findAll('.dialog__message').map(line => line.text())
    expect(lines).toEqual([
      '会员：顾清言（编号 12）',
      '课次编号 9001',
      '课包编号 77',
      '该课次已满。',
      '是否加入候补队列？',
      '候补期间不占用课包课节，转正为预约时才占用。',
    ])
    await wrapper.findAll('.dialog__actions button').find(button => button.text() === '加入候补')!.trigger('click')
    expect(confirmEventsOf(wrapper)).toEqual([[{ lessonPackageId: '77', mode: 'waitlist' }]])
  })

  it('重新打开时按余位重置确认态：已满课次重开仍是候补确认，有余位课次重开回到预约', async () => {
    const wrapper = await mountDialog({ session: session({ occupiedCount: 1, availableCount: 0 }) })
    expect(wrapper.get('.dialog__title').text()).toBe('加入候补队列？')
    switchModeOf(wrapper, 'book')
    await flushPromises()
    await wrapper.setProps({ open: false })
    await wrapper.setProps({ open: true })
    expect(wrapper.get('.dialog__title').text()).toBe('加入候补队列？')

    const reopened = await mountDialog()
    switchModeOf(reopened, 'waitlist')
    await flushPromises()
    await reopened.setProps({ open: false })
    await reopened.setProps({ open: true })
    expect(reopened.get('.dialog__title').text()).toBe('确认预约该课次？')
  })
})
