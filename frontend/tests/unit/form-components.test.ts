import { beforeAll, describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { defineComponent, nextTick, reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createPinia } from 'pinia'
import ConfirmDialog from '../../src/shared/components/ConfirmDialog.vue'
import FormField from '../../src/shared/components/FormField.vue'
import NoticeBar from '../../src/shared/components/NoticeBar.vue'
import PendingCommandsBanner from '../../src/shared/components/PendingCommandsBanner.vue'
import { appContextKey } from '../../src/app/context'
import { pendingSpecs } from '../../src/app/pendingOperations'
import { createPendingCommandsStore, type PendingCommand } from '../../src/shared/pendingCommands'
import { formatShortDateTime } from '../../src/shared/format'
import type { Actor } from '../../src/shared/api/types'

// jsdom 没有实现 <dialog> 的 showModal / close：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件，和浏览器一致。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
})

describe('提示条', () => {
  it('默认是 status，标题可选，正文在默认插槽', () => {
    const wrapper = mount(NoticeBar, { props: { variant: 'ok', title: '已建档' }, slots: { default: '<p>顾清言的档案已建立。</p>' } })
    expect(wrapper.classes()).toContain('notice--ok')
    expect(wrapper.attributes('role')).toBe('status')
    expect(wrapper.get('.notice__title').text()).toBe('已建档')
    expect(wrapper.get('.notice__body').text()).toContain('顾清言的档案已建立。')
    expect(wrapper.get('.notice__icon').attributes('aria-hidden')).toBe('true')
    const plain = mount(NoticeBar, { props: { variant: 'info' }, slots: { default: '<p>正文</p>' } })
    expect(plain.find('.notice__title').exists()).toBe(false)
    expect(plain.get('.notice__body p').text()).toBe('正文')
  })

  it('错误变体用 role=alert 立即播报；actions 插槽放进动作区', () => {
    const wrapper = mount(NoticeBar, { props: { variant: 'err' }, slots: { default: '请求字段格式不正确', actions: '<a href="/x">去处理</a>' } })
    expect(wrapper.attributes('role')).toBe('alert')
    expect(wrapper.get('.notice__actions a').text()).toBe('去处理')
  })
})

describe('表单字段外壳', () => {
  const control = '<template #default="{ id, invalid, required, describedby }"><input :id="id" :aria-invalid="invalid" :aria-required="required" :aria-describedby="describedby" /></template>'

  it('标签指向控件，帮助文字接进 aria-describedby，必填标记对读屏软件隐藏', () => {
    const wrapper = mount(FormField, {
      props: { id: 'member-name', label: '姓名', required: true, hint: '最多 100 个字符。' },
      slots: { default: control },
    })
    expect(wrapper.get('label').attributes('for')).toBe('member-name')
    expect(wrapper.get('label').text()).toBe('姓名*')
    expect(wrapper.get('.field__req').attributes('aria-hidden')).toBe('true')
    const input = wrapper.get('input')
    expect(input.attributes('id')).toBe('member-name')
    expect(input.attributes('aria-describedby')).toBe('member-name-hint')
    expect(input.attributes('aria-required')).toBe('true')
    expect(input.attributes('aria-invalid')).toBeUndefined()
    expect(wrapper.find('.field__error').exists()).toBe(false)
  })

  it('有错误时帮助让位给错误，控件标为 aria-invalid 并指向错误说明', () => {
    const wrapper = mount(FormField, {
      props: { id: 'member-phone', label: '联系方式', hint: '可留空。', error: '联系方式不能超过 32 个字符。' },
      slots: { default: control },
    })
    const input = wrapper.get('input')
    expect(input.attributes('aria-invalid')).toBe('true')
    expect(input.attributes('aria-describedby')).toBe('member-phone-error')
    expect(wrapper.find('.field__hint').exists()).toBe(false)
    const error = wrapper.get('.field__error')
    expect(error.text()).toContain('联系方式不能超过 32 个字符。')
    expect(error.attributes('role')).toBe('alert')
  })
})

describe('确认对话框', () => {
  // 用宿主组件走完整的 v-model：对话框发出 update:open(false) 后由宿主把 open 置回 false，再由宿主决定是否重新打开。
  const Host = defineComponent({
    components: { ConfirmDialog },
    setup: () => ({ open: ref(true), confirmed: ref(false) }),
    template: '<ConfirmDialog v-model:open="open" title="放弃已填写的内容？" message="返回后需要重新填写。" confirm-label="放弃" cancel-label="继续填写" danger @confirm="confirmed = true" />',
  })

  it('open 为 true 时以模态打开；继续填写、Esc 关闭与确认都把 open 置回 false，确认另外发出 confirm', async () => {
    const wrapper = mount(Host)
    const dialog = wrapper.get('dialog')
    expect(dialog.attributes('open')).toBeDefined()
    expect(dialog.attributes('aria-labelledby')).toBe(wrapper.get('.dialog__title').attributes('id'))
    expect(wrapper.get('.dialog__title').text()).toBe('放弃已填写的内容？')
    const buttons = wrapper.findAll('button')
    expect(buttons.map(button => button.text())).toEqual(['继续填写', '放弃'])
    expect(buttons[1]!.classes()).toContain('btn-danger')
    // 对话框里的危险确认用实色红；页面上破坏性动作只用红字次按钮 .btn-danger。
    expect(buttons[1]!.classes()).toContain('btn-danger--solid')
    expect(buttons[0]!.classes()).toContain('btn-primary')

    await buttons[0]!.trigger('click')
    expect(wrapper.vm.open).toBe(false)
    expect(wrapper.vm.confirmed).toBe(false)
    expect(dialog.attributes('open')).toBeUndefined()

    wrapper.vm.open = true
    await nextTick()
    expect(dialog.attributes('open')).toBeDefined()
    await buttons[1]!.trigger('click')
    expect(wrapper.vm.confirmed).toBe(true)
    expect(wrapper.vm.open).toBe(false)

    // Esc：浏览器直接关掉对话框并派发 close，组件据此通知宿主。
    wrapper.vm.open = true
    await nextTick()
    dialog.element.dispatchEvent(new Event('close'))
    expect(wrapper.vm.open).toBe(false)
  })

  it('open 变为 false 时关闭对话框', async () => {
    const wrapper = mount(ConfirmDialog, { props: { open: true, title: 't', message: 'm', confirmLabel: 'ok' } })
    // 非危险确认是普通次按钮，不带任何红。
    expect(wrapper.findAll('button')[1]!.classes()).toContain('btn-secondary')
    expect(wrapper.findAll('button')[1]!.classes()).not.toContain('btn-danger')
    await wrapper.setProps({ open: false })
    expect(wrapper.get('dialog').attributes('open')).toBeUndefined()
  })
})

describe('待核实横幅', () => {
  const RECORD: PendingCommand = {
    requestId: '550e8400-e29b-41d4-a716-446655440000', operation: 'create_member',
    input: { name: '顾清言', phone: '13800000001' }, savedAt: '2026-11-27T06:32:00.000Z',
  }

  async function mountBanner(actor: Actor | null, isHandled: (record: PendingCommand) => boolean = () => false) {
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/front/members', component: { template: '<div />' } }] })
    router.push('/front/members')
    await router.isReady()
    const pendingCommands = createPendingCommandsStore({ storage: sessionStorage, specs: pendingSpecs })(createPinia())
    const wrapper = mount(PendingCommandsBanner, {
      // 外壳逐条询问「当前页面会不会接管这条记录」；这里的用例默认都不接管
      props: { isHandled },
      global: {
        plugins: [router],
        provide: {
          [appContextKey as symbol]: { auth: reactive({ actor }), fatalMessage: ref<string | null>(null), pendingCommands, pendingSpecs },
        },
      },
    })
    return { wrapper, pendingCommands }
  }

  it('当前账号有待核实记录时逐条说明是哪笔业务与提交时间，并提供去处理入口；记录清除后消失', async () => {
    const actor: Actor = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
    const { wrapper, pendingCommands } = await mountBanner(actor)
    expect(wrapper.findAll('.notice')).toHaveLength(0)

    pendingCommands.save('3', RECORD)
    await nextTick()
    const notice = wrapper.get('.notice--warn')
    expect(notice.text()).toContain(`建档结果待核实：顾清言，提交于 ${formatShortDateTime(RECORD.savedAt)}。`)
    expect(notice.attributes('role')).toBe('status')
    expect(notice.get('a').text()).toBe('去处理')
    expect(notice.get('a').attributes('href')).toBe('/front/members/new')

    pendingCommands.remove('3', RECORD)
    await nextTick()
    expect(wrapper.findAll('.notice')).toHaveLength(0)
  })

  it('记录属于别的账号时不显示', async () => {
    const actor: Actor = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
    const { wrapper, pendingCommands } = await mountBanner(actor)
    pendingCommands.save('4', RECORD)
    await nextTick()
    expect(wrapper.findAll('.notice')).toHaveLength(0)
  })

  it('判定为当前页面会接管的记录不显示，其余记录照常显示', async () => {
    const actor: Actor = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
    const other: PendingCommand = {
      requestId: '6c1f0b7e-2c4d-4e3e-8a51-70d2b3f0c8e1', operation: 'create_member',
      input: { name: '沈砚', phone: '13901390139' }, savedAt: '2026-11-27T06:40:00.000Z',
    }
    // 接管的记录由页面自己的待核实面板说明，外壳不再叠一层横幅；判定只看这条记录本身
    const { wrapper, pendingCommands } = await mountBanner(actor, record => record.requestId === RECORD.requestId)
    pendingCommands.save('3', RECORD)
    pendingCommands.save('3', other)
    await nextTick()
    const notices = wrapper.findAll('.notice--warn')
    expect(notices).toHaveLength(1)
    expect(notices[0]!.text()).toContain('建档结果待核实：沈砚')
  })
})

describe('待核实操作的登记', () => {
  it('建档登记用输入校验、横幅文案与处理页', () => {
    const spec = pendingSpecs.create_member
    expect(spec.validate({ name: '顾清言', phone: null })).toBe(true)
    expect(spec.validate({ name: '' })).toBe(false)
    expect(spec.describe({ name: '顾清言', phone: null })).toBe('顾清言')
    expect(spec.describe('被手改的记录')).toBe('')
    expect(spec.label).toBe('建档结果待核实')
    expect(spec.path).toBe('/front/members/new')
  })
})
