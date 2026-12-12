import { beforeAll, describe, expect, it } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import BookingCancelDialog from '../../src/features/reservations/components/BookingCancelDialog.vue'

// jsdom 没有实现 <dialog> 的 showModal / close：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
})

async function mountDialog(props: Record<string, unknown> = {}): Promise<VueWrapper> {
  const wrapper = mount(BookingCancelDialog, {
    props: { open: true, title: '取消预约', lines: ['课程《体态评估体验课》', '时间 2099-01-05 10:00–11:00', '取消后释放课包占用，课节不扣除。'], ...props },
  })
  await flushPromises()
  return wrapper
}

describe('取消预约确认对话框', () => {
  it('打开时展示标题与正文行；取消是主按钮「再想想」，确认按钮默认「取消预约」', async () => {
    const wrapper = await mountDialog()
    expect(wrapper.get('.dialog__title').text()).toBe('取消预约')
    expect(wrapper.findAll('.dialog__message').map(line => line.text())).toEqual([
      '课程《体态评估体验课》',
      '时间 2099-01-05 10:00–11:00',
      '取消后释放课包占用，课节不扣除。',
    ])
    expect(wrapper.get('.dialog__actions .btn-primary').text()).toBe('再想想')
    expect(wrapper.findAll('.dialog__actions button').map(button => button.text())).toContain('取消预约')
  })

  it('点确认只发 confirm、不自己关闭（父组件控制 open）；点「再想想」或关闭时发 update:open(false)', async () => {
    const wrapper = await mountDialog()
    await wrapper.findAll('.dialog__actions button').find(button => button.text() === '取消预约')!.trigger('click')
    expect(wrapper.emitted('confirm')).toHaveLength(1)
    expect(wrapper.emitted('update:open')).toBeUndefined()

    await wrapper.get('.dialog__actions .btn-primary').trigger('click')
    expect(wrapper.emitted<[boolean]>('update:open')).toEqual([[false]])
  })

  it('提交在途时确认按钮禁用并显示在途文案；自定义确认文案与服务端拒绝说明按 props 显示', async () => {
    const pending = await mountDialog({ pending: true, pendingLabel: '正在取消…', error: '已有预约记录不能取消时后端给出的说明' })
    const confirming = pending.findAll('.dialog__actions button').find(button => button.text() === '正在取消…')!
    expect(confirming.attributes('disabled')).toBeDefined()
    expect(pending.get('.notice--err').text()).toBe('已有预约记录不能取消时后端给出的说明')

    const custom = await mountDialog({ confirmLabel: '代取消' })
    expect(custom.findAll('.dialog__actions button').map(button => button.text())).toContain('代取消')
  })

  it('提交在途时 Esc 与遮罩点击的关闭被拦住，「再想想」禁用', async () => {
    const wrapper = await mountDialog({ pending: true })
    // Esc 在原生对话框上先派发 cancel 事件，preventDefault 后浏览器不再关闭。
    const cancellations: Event[] = []
    wrapper.get('dialog').element.addEventListener('cancel', event => cancellations.push(event))
    await wrapper.get('dialog').trigger('cancel')
    expect(cancellations[0]!.defaultPrevented).toBe(true)
    // 遮罩点击：点到 <dialog> 本身按落在遮罩上处理，在途时不关闭。
    await wrapper.get('dialog').trigger('click')
    expect(wrapper.emitted('update:open')).toBeUndefined()
    expect(wrapper.get('.dialog__actions .btn-primary').attributes('disabled')).toBeDefined()
  })
})
