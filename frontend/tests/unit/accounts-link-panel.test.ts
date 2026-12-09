import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, useQuery, VueQueryPlugin } from '@tanstack/vue-query'
import axios from 'axios'
import { defineComponent, h, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import AccountLinkPanel from '../../src/features/accounts/components/AccountLinkPanel.vue'
import { appContextKey } from '../../src/app/context'
import { accountApiKey, type AccountApi, type AccountView } from '../../src/features/accounts/api'
import { memberApiKey, type MemberApi, type MemberView } from '../../src/features/members/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Page } from '../../src/shared/api/types'

const MEMBER_ACCOUNT: AccountView = { id: '12', username: 'alice', role: 'member', isActive: true, memberId: null, coachId: null }
const LINKED_MEMBER: AccountView = { ...MEMBER_ACCOUNT, memberId: '34' }
const COACH_ACCOUNT: AccountView = { id: '7', username: 'bob_coach', role: 'coach', isActive: true, memberId: null, coachId: null }
const MEMBER: MemberView = { id: '34', name: '林晓棠', phone: null, status: 'active', archivedAt: null, createdAt: '2026-10-19T02:00:00Z', updatedAt: '2026-10-19T02:00:00Z' }
const ARCHIVED: MemberView = { ...MEMBER, id: '35', name: '沈一心', status: 'archived' }
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }

function failure(status: number | null, message: string, extra: Partial<{ action: 'verify'; recordId: string | null }> = {}) {
  return new ApiError({
    message, action: extra.action ?? 'continue', errorType: 'Error', requestId: null, recordId: extra.recordId ?? null,
  }, status)
}

interface Harness {
  wrapper: VueWrapper
  api: { linkAccountProfile: ReturnType<typeof vi.fn>; relinkAccountProfile: ReturnType<typeof vi.fn>; getAccount: ReturnType<typeof vi.fn> }
  getMember: ReturnType<typeof vi.fn>
  listMembers: ReturnType<typeof vi.fn>
}

async function mountPanel(options: {
  account?: AccountView
  listMembers?: ReturnType<typeof vi.fn>
  getMember?: ReturnType<typeof vi.fn>
  linkAccountProfile?: ReturnType<typeof vi.fn>
  relinkAccountProfile?: ReturnType<typeof vi.fn>
  getAccount?: ReturnType<typeof vi.fn>
} = {}): Promise<Harness> {
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/x', component: { template: '<div />' } }] })
  router.push('/x')
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const account = options.account ?? MEMBER_ACCOUNT
  const listMembers = options.listMembers ?? vi.fn().mockResolvedValue({ items: [MEMBER, ARCHIVED], total: 2, page: 1, pageSize: 10 })
  const getMember = options.getMember ?? vi.fn().mockResolvedValue(MEMBER)
  const api = {
    listAccounts: vi.fn(), createAccount: vi.fn(), setAccountActive: vi.fn(),
    linkAccountProfile: options.linkAccountProfile ?? vi.fn().mockResolvedValue(account),
    relinkAccountProfile: options.relinkAccountProfile ?? vi.fn().mockResolvedValue(account),
    getAccount: options.getAccount ?? vi.fn(),
  }
  const wrapper = mount(AccountLinkPanel, {
    props: { account },
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [accountApiKey as symbol]: api as unknown as AccountApi,
        [memberApiKey as symbol]: { getMember, listMembers } as unknown as MemberApi,
        [appContextKey as symbol]: { auth: { actor: ref(ADMIN) }, fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, api, getMember, listMembers }
}

/**
 * 用宿主组件渲染面板：宿主用与列表页详情面板相同的查询键经 useQuery 取账号，再传给面板。
 * 面板让详情缓存失效时宿主会重取，传给面板的账号随之换成最新的。
 */
async function mountLinkHost(options: {
  getAccount: ReturnType<typeof vi.fn>
  linkAccountProfile?: ReturnType<typeof vi.fn>
  relinkAccountProfile?: ReturnType<typeof vi.fn>
  listMembers?: ReturnType<typeof vi.fn>
  getMember?: ReturnType<typeof vi.fn>
}): Promise<Harness> {
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/x', component: { template: '<div />' } }] })
  router.push('/x')
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const getMember = options.getMember ?? vi.fn().mockResolvedValue(MEMBER)
  const listMembers = options.listMembers ?? vi.fn().mockResolvedValue({ items: [MEMBER, ARCHIVED], total: 2, page: 1, pageSize: 10 })
  const api = {
    listAccounts: vi.fn(), createAccount: vi.fn(), setAccountActive: vi.fn(),
    linkAccountProfile: options.linkAccountProfile ?? vi.fn().mockResolvedValue(LINKED_MEMBER),
    relinkAccountProfile: options.relinkAccountProfile ?? vi.fn(),
    getAccount: options.getAccount,
  }
  const host = defineComponent({
    setup() {
      // 模拟函数的类型不带调用签名：按它被调用的签名声明后再调用，查询结果的类型才是账号视图。
      const read = api.getAccount as unknown as (id: string) => Promise<AccountView>
      const { data } = useQuery({
        queryKey: ['account', ADMIN.accountId, MEMBER_ACCOUNT.id],
        queryFn: () => read(MEMBER_ACCOUNT.id),
      })
      return () => data.value ? h(AccountLinkPanel, { account: data.value }) : null
    },
  })
  const wrapper = mount(host, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [accountApiKey as symbol]: api as unknown as AccountApi,
        [memberApiKey as symbol]: { getMember, listMembers } as unknown as MemberApi,
        // actor 是普通对象，与 Pinia store 解包后的形态一致。
        [appContextKey as symbol]: { auth: { actor: ADMIN }, fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, api, getMember, listMembers }
}

describe('关联与移交面板（模拟响应）', () => {
  beforeAll(() => {
    HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
    HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
      this.removeAttribute('open')
      this.dispatchEvent(new Event('close'))
    }
  })

  it('三段展示：目标账号、当前旧关联（无关联显示尚未关联）、待选档案', async () => {
    const { wrapper } = await mountPanel()
    expect(wrapper.get('.account-link').text()).toContain('alice（账号 12，会员）')
    expect(wrapper.get('.account-link').text()).toContain('尚未关联档案')
    expect(wrapper.get('.account-link').text()).toContain('关联档案')
  })

  it('会员搜索显示编号、姓名与归档状态，点选择后确认对话框写明目标', async () => {
    const { wrapper, listMembers } = await mountPanel()
    await wrapper.get('.account-link').get('input[aria-label="会员姓名"]').setValue('林')
    await wrapper.get('.account-link').get('.account-link__picker .search button').trigger('click')
    await flushPromises()
    expect(listMembers).toHaveBeenCalledWith({ page: 1, pageSize: 10, keyword: '林' })
    const rows = wrapper.get('.account-link').findAll('.account-link__results li').map(row => row.text())
    expect(rows[0]).toContain('34')
    expect(rows[0]).toContain('林晓棠')
    expect(rows[0]).toContain('有效')
    expect(rows[1]).toContain('已归档')
    // 结果行的编号与「姓名 · 状态」是并列的两段：编号不伸缩，姓名与状态放进可收缩容器（状态不折行）。
    const firstRow = wrapper.get('.account-link').findAll('.account-link__results li')[0]!
    expect(firstRow.get('span.num').text()).toBe('34')
    const name = firstRow.get('.account-link__result-name')
    expect(name.text()).toContain('林晓棠')
    expect(name.get('.account-link__result-status').text()).toBe('有效')
    expect(name.find('span.num').exists()).toBe(false)

    await wrapper.get('.account-link').findAll('.account-link__results button')[0]!.trigger('click')
    await wrapper.get('.account-link').get('.form__actions button.btn-secondary').trigger('click')
    await flushPromises()
    const dialog = wrapper.get('dialog')
    expect(dialog.text()).toContain('确认关联档案？')
    expect(dialog.text()).toContain('关联到 会员 34 · 林晓棠')
  })

  it('直接输入会员编号时「使用编号」按钮可用并选中', async () => {
    const { wrapper } = await mountPanel()
    const picker = wrapper.get('.account-link').get('.account-link__picker')
    const button = picker.get('.account-link__manual button')
    expect(button.attributes('disabled')).toBeDefined()
    await picker.get('#account-link-member-id').setValue('34')
    expect(button.attributes('disabled')).toBeUndefined()
    await picker.get('.account-link__manual button').trigger('click')
    await wrapper.get('.account-link').get('.form__actions button.btn-secondary').trigger('click')
    await flushPromises()
    expect(wrapper.get('dialog').text()).toContain('会员 34')
  })

  it('两个分支的编号输入都有可见标签，与输入框关联，帮助在标签与输入之间', async () => {
    const member = await mountPanel()
    const memberLabel = member.wrapper.get('.account-link label.field__label[for="account-link-member-id"]')
    expect(memberLabel.text()).toBe('会员编号')
    const memberField = member.wrapper.get('#account-link-member-id').element.closest('.field')!
    // 与新建表单同一排法：标签 → 帮助 → 输入，帮助不再只靠占位符。
    expect(memberField.querySelector('.field__hint')!.textContent).toContain('直接输入会员编号')
    expect(memberField.querySelectorAll('.field__label, .field__hint, input').length).toBe(3)

    await member.wrapper.unmount()
    const coach = await mountPanel({ account: COACH_ACCOUNT })
    const coachLabel = coach.wrapper.get('.account-link label.field__label[for="account-link-coach-id"]')
    expect(coachLabel.text()).toBe('教练编号')
    const coachField = coach.wrapper.get('#account-link-coach-id').element.closest('.field')!
    expect(coachField.querySelector('.field__hint')!.textContent).toContain('教练档案查询功能尚未提供')
    // 有错误时帮助让位给错误行，两者不同时出现。
    await coach.wrapper.get('#account-link-coach-id').setValue('01')
    expect(coach.wrapper.get('.account-link .field__error').text()).toContain('不以 0 开头的正整数')
    expect(coach.wrapper.find('.account-link .field__hint').exists()).toBe(false)
  })

  it('教练账号只有编号输入；非法编号显示行内错误且确认按钮禁用', async () => {
    const { wrapper } = await mountPanel({ account: COACH_ACCOUNT })
    const body = wrapper.get('.account-link').text()
    expect(body).toContain('教练档案查询功能尚未提供，请按编号输入')
    expect(wrapper.get('.account-link').find('input[aria-label="会员姓名"]').exists()).toBe(false)

    const input = wrapper.get('.account-link').get('#account-link-coach-id')
    // 只保留数字，不剥离前导零：'013' 不是合法编号，行内错误提示且确认按钮禁用。
    await input.setValue('013a')
    expect((input.element as HTMLInputElement).value).toBe('013')
    expect(wrapper.get('.account-link').text()).toContain('教练编号应是不以 0 开头的正整数。')
    expect(wrapper.get('.account-link').get('.form__actions button.btn-secondary').attributes('disabled')).toBeDefined()
    await input.setValue('0')
    expect(wrapper.get('.account-link').text()).toContain('教练编号应是不以 0 开头的正整数。')
  })

  it('无关联提交用 POST；确认提交后显示成功并刷新详情', async () => {
    const linkAccountProfile = vi.fn().mockResolvedValue(LINKED_MEMBER)
    const { wrapper, api } = await mountPanel({ linkAccountProfile })
    await wrapper.get('.account-link').get('#account-link-member-id').setValue('34')
    await wrapper.get('.account-link').get('.account-link__manual button').trigger('click')
    await wrapper.get('.account-link').get('.form__actions button.btn-secondary').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-secondary').trigger('click')
    await flushPromises()
    expect(api.linkAccountProfile).toHaveBeenCalledWith('12', { memberId: '34' })
    expect(api.relinkAccountProfile).not.toHaveBeenCalled()
    // 编号直选时姓名未知，成功提示只带编号。
    expect(wrapper.get('.account-link').text()).toContain('已关联 会员 34。')
  })

  it('已有关联时按钮是移交、提交用 PUT，确认对话框写明旧关联解除', async () => {
    const getMember = vi.fn().mockResolvedValue(MEMBER)
    const { wrapper } = await mountPanel({ account: LINKED_MEMBER, getMember })
    const body = wrapper.get('.account-link')
    expect(body.text()).toContain('移交档案')
    expect(body.text()).toContain('会员 34 · 林晓棠')

    await wrapper.get('.account-link').get('#account-link-member-id').setValue('35')
    await wrapper.get('.account-link').get('.account-link__manual button').trigger('click')
    await wrapper.get('.account-link').get('.form__actions button.btn-secondary').trigger('click')
    await flushPromises()
    const dialog = wrapper.get('dialog')
    expect(dialog.text()).toContain('确认移交档案？')
    // 编号直选时目标姓名未知，只写编号；旧关联的姓名来自附属查询。
    expect(dialog.text()).toContain('移交到 会员 35')
    expect(dialog.text()).not.toContain('移交到 会员 35 · 沈一心')
    expect(dialog.text()).toContain('原关联的档案 会员 34 · 林晓棠 将同时解除关联')
  })

  it('409 冲突保留已选输入并显示说明，改选后可再次提交', async () => {
    const relinkAccountProfile = vi.fn()
      .mockRejectedValueOnce(failure(409, '目标账号已关联其他会员档案'))
      .mockRejectedValueOnce(failure(409, '会员档案已关联其他账号'))
      .mockResolvedValueOnce(LINKED_MEMBER)
    const getMember = vi.fn().mockResolvedValue(MEMBER)
    const { wrapper, api } = await mountPanel({ account: LINKED_MEMBER, getMember, relinkAccountProfile })
    await wrapper.get('.account-link').get('#account-link-member-id').setValue('35')
    await wrapper.get('.account-link').get('.account-link__manual button').trigger('click')
    await wrapper.get('.account-link').get('.form__actions button.btn-secondary').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-secondary').trigger('click')
    await flushPromises()
    expect(wrapper.get('.account-link').text()).toContain('该账号已关联其他档案，请改用移交。')
    // 输入保留。
    expect((wrapper.get('.account-link').get('#account-link-member-id').element as HTMLInputElement).value).toBe('35')

    // 再次提交换一条说明；改选后成功。
    await wrapper.get('.account-link').get('.form__actions button.btn-secondary').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-secondary').trigger('click')
    await flushPromises()
    expect(wrapper.get('.account-link').text()).toContain('这个档案已关联其他账号。')

    await wrapper.get('.account-link').get('#account-link-member-id').setValue('34')
    await wrapper.get('.account-link').get('.account-link__manual button').trigger('click')
    await wrapper.get('.account-link').get('.form__actions button.btn-secondary').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-secondary').trigger('click')
    await flushPromises()
    expect(api.relinkAccountProfile).toHaveBeenCalledTimes(3)
    expect(wrapper.get('.account-link').text()).toContain('已移交')
  })

  it('404 按后端说明区分账号不存在与会员、教练档案不存在，不按账号角色推断', async () => {
    const relinkAccountProfile = vi.fn()
      .mockRejectedValueOnce(failure(404, '账号不存在'))
      .mockRejectedValueOnce(failure(404, '会员档案不存在'))
      .mockRejectedValueOnce(failure(404, '教练档案不存在'))
      .mockRejectedValueOnce(failure(404, '档案不存在'))
    const { wrapper } = await mountPanel({ account: LINKED_MEMBER, relinkAccountProfile })
    await wrapper.get('.account-link').get('#account-link-member-id').setValue('999')
    await wrapper.get('.account-link').get('.account-link__manual button').trigger('click')
    // 会员账号上输入不存在的教练编号，后端回「教练档案不存在」：按说明提示教练档案，不说账号不存在。
    const expected = [
      '没有找到这个账号。',
      '没有找到对应的会员档案，请确认编号。',
      '没有找到对应的教练档案，请确认编号。',
      '没有找到对应档案，请确认编号。',
    ]
    for (const message of expected) {
      await wrapper.get('.account-link').get('.form__actions button.btn-secondary').trigger('click')
      await flushPromises()
      await wrapper.get('dialog .btn-secondary').trigger('click')
      await flushPromises()
      expect(wrapper.get('.account-link .notice--err').text()).toContain(message)
    }
    expect(relinkAccountProfile).toHaveBeenCalledTimes(4)
  })

  it('结果未知按 recordId 核实；核实到的关联与选择一致才算成功', async () => {
    const relinkAccountProfile = vi.fn().mockRejectedValue(failure(503, '提交结果未知', { action: 'verify', recordId: '12' }))
    const getAccount = vi.fn().mockResolvedValue(LINKED_MEMBER)
    const getMember = vi.fn().mockResolvedValue(MEMBER)
    const { wrapper } = await mountPanel({ account: LINKED_MEMBER, relinkAccountProfile, getAccount, getMember })
    await wrapper.get('.account-link').get('#account-link-member-id').setValue('34')
    await wrapper.get('.account-link').get('.account-link__manual button').trigger('click')
    await wrapper.get('.account-link').get('.form__actions button.btn-secondary').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-secondary').trigger('click')
    await flushPromises()
    expect(getAccount).toHaveBeenCalledWith('12')
    expect(wrapper.get('.account-link').text()).toContain('已移交 会员 34 · 林晓棠。')
    expect(wrapper.find('[aria-label="关联档案"] .notice--warn').exists()).toBe(false)
  })

  it('核实到的关联与提交的档案不一致时提示刷新核对', async () => {
    const relinkAccountProfile = vi.fn().mockRejectedValue(failure(503, '提交结果未知', { action: 'verify', recordId: '12' }))
    const getAccount = vi.fn().mockResolvedValue({ ...LINKED_MEMBER, memberId: '99' })
    const { wrapper } = await mountPanel({ account: LINKED_MEMBER, relinkAccountProfile, getAccount })
    await wrapper.get('.account-link').get('#account-link-member-id').setValue('34')
    await wrapper.get('.account-link').get('.account-link__manual button').trigger('click')
    await wrapper.get('.account-link').get('.form__actions button.btn-secondary').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-secondary').trigger('click')
    await flushPromises()
    expect(wrapper.get('.account-link').text()).toContain('这次操作的结果与提交的档案不一致，请刷新后核对。')
  })

  it('首次关联的成功提示是「已关联」，不随详情刷新后的关联状态变成「已移交」', async () => {
    const linkAccountProfile = vi.fn().mockResolvedValue(LINKED_MEMBER)
    // 面板加载时账号没有关联；关联成功后详情重取，拿到的账号已经带上关联。
    const getAccount = vi.fn().mockResolvedValueOnce(MEMBER_ACCOUNT).mockResolvedValue(LINKED_MEMBER)
    const { wrapper, api } = await mountLinkHost({ getAccount, linkAccountProfile })
    await wrapper.get('.account-link').get('input[aria-label="会员姓名"]').setValue('林')
    await wrapper.get('.account-link').get('.account-link__picker .search button').trigger('click')
    await flushPromises()
    await wrapper.get('.account-link').findAll('.account-link__results button')[0]!.trigger('click')
    await wrapper.get('.account-link').get('.form__actions button.btn-secondary').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-secondary').trigger('click')
    await flushPromises()
    expect(api.linkAccountProfile).toHaveBeenCalledTimes(1)
    expect(wrapper.get('.account-link').text()).toContain('已关联 会员 34 · 林晓棠。')
    expect(wrapper.get('.account-link').text()).not.toContain('已移交')
    // 详情只重取一次：成功后的缓存失效让宿主重取，不再另外重复读取。
    expect(api.getAccount).toHaveBeenCalledTimes(2)
  })

  it('关联的响应丢失、没有编号时按提交的账号编号核实', async () => {
    const linkAccountProfile = vi.fn().mockRejectedValue(new Error('Network Error'))
    const getAccount = vi.fn().mockResolvedValue(LINKED_MEMBER)
    const { wrapper, api } = await mountPanel({ linkAccountProfile, getAccount })
    await wrapper.get('.account-link').get('#account-link-member-id').setValue('34')
    await wrapper.get('.account-link').get('.account-link__manual button').trigger('click')
    await wrapper.get('.account-link').get('.form__actions button.btn-secondary').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-secondary').trigger('click')
    await flushPromises()
    expect(api.getAccount).toHaveBeenCalledWith('12')
    expect(wrapper.get('.account-link').text()).toContain('已关联 会员 34')
    expect(api.linkAccountProfile).toHaveBeenCalledTimes(1)
  })

  it('关联返回 2xx 但响应体不是账号对象时，同样按提交的账号编号核实', async () => {
    const linkAccountProfile = vi.fn().mockResolvedValue('')
    const getAccount = vi.fn().mockResolvedValue(LINKED_MEMBER)
    const { wrapper, api } = await mountPanel({ linkAccountProfile, getAccount })
    await wrapper.get('.account-link').get('#account-link-member-id').setValue('34')
    await wrapper.get('.account-link').get('.account-link__manual button').trigger('click')
    await wrapper.get('.account-link').get('.form__actions button.btn-secondary').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-secondary').trigger('click')
    await flushPromises()
    expect(api.getAccount).toHaveBeenCalledWith('12')
    expect(wrapper.get('.account-link').text()).toContain('已关联 会员 34')
    expect(wrapper.get('.account-link').text()).not.toContain('结果待核实')
  })

  it('核实比较的是提交时的选择', async () => {
    const linkAccountProfile = vi.fn().mockRejectedValue(failure(503, '提交结果未知', { action: 'verify', recordId: '12' }))
    // 自动核实失败停在待核实；「再查一次」取回的账号关联到提交时选的 34。
    const getAccount = vi.fn().mockRejectedValueOnce(failure(500, '服务暂时不可用')).mockResolvedValue(LINKED_MEMBER)
    const { wrapper, api } = await mountPanel({ linkAccountProfile, getAccount })
    await wrapper.get('.account-link').get('#account-link-member-id').setValue('34')
    await wrapper.get('.account-link').get('.account-link__manual button').trigger('click')
    await wrapper.get('.account-link').get('.form__actions button.btn-secondary').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-secondary').trigger('click')
    await flushPromises()
    expect(wrapper.get('.account-link').text()).toContain('结果待核实')

    // 停在待核实期间改选 35，再查一次：比较的仍是提交时的 34。
    await wrapper.get('.account-link').get('#account-link-member-id').setValue('35')
    await wrapper.get('.account-link').get('.account-link__manual button').trigger('click')
    await wrapper.get('.account-link .notice__actions button').trigger('click')
    await flushPromises()
    expect(api.getAccount).toHaveBeenCalledWith('12')
    expect(wrapper.get('.account-link').text()).toContain('已关联 会员 34')
    expect(wrapper.get('.account-link').text()).not.toContain('结果待核实')
  })

  it('核实进行中不能再提交', async () => {
    const linkAccountProfile = vi.fn().mockRejectedValue(failure(503, '提交结果未知', { action: 'verify', recordId: '12' }))
    let resolve!: (value: AccountView) => void
    // 自动核实失败停在待核实；「再查一次」的查询挂在手动控制的 Promise 上。
    const getAccount = vi.fn()
      .mockRejectedValueOnce(failure(500, '服务暂时不可用'))
      .mockReturnValueOnce(new Promise<AccountView>(done => { resolve = done }))
    const { wrapper, api } = await mountPanel({ linkAccountProfile, getAccount })
    await wrapper.get('.account-link').get('#account-link-member-id').setValue('34')
    await wrapper.get('.account-link').get('.account-link__manual button').trigger('click')
    await wrapper.get('.account-link').get('.form__actions button.btn-secondary').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-secondary').trigger('click')
    await flushPromises()
    expect(wrapper.get('.account-link').text()).toContain('结果待核实')

    await wrapper.get('.account-link .notice__actions button').trigger('click')
    await flushPromises()
    const confirm = wrapper.get('.account-link .form__actions button.btn-secondary')
    expect(confirm.attributes('disabled')).toBeDefined()
    // 确认对话框里点确认：核实进行中不发行第二次请求。
    await wrapper.get('dialog .btn-secondary').trigger('click')
    await flushPromises()
    expect(api.linkAccountProfile).toHaveBeenCalledTimes(1)

    resolve(LINKED_MEMBER)
    await flushPromises()
    expect(wrapper.get('.account-link').text()).toContain('已关联 会员 34')
  })

  it('首次关联返回「目标账号已关联」的 409：重取详情、切到移交，不发 PUT', async () => {
    const linkAccountProfile = vi.fn().mockRejectedValue(failure(409, '目标账号已关联其他会员档案'))
    // 面板加载时账号没有关联；409 之后详情重取，拿到的是别人刚关联过的账号。
    const getAccount = vi.fn().mockResolvedValueOnce(MEMBER_ACCOUNT).mockResolvedValue(LINKED_MEMBER)
    const relinkAccountProfile = vi.fn()
    const { wrapper, api } = await mountLinkHost({ getAccount, linkAccountProfile, relinkAccountProfile })
    await wrapper.get('.account-link').get('#account-link-member-id').setValue('35')
    await wrapper.get('.account-link').get('.account-link__manual button').trigger('click')
    await wrapper.get('.account-link').get('.form__actions button.btn-secondary').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-secondary').trigger('click')
    await flushPromises()
    expect(api.getAccount).toHaveBeenCalledTimes(2)
    expect(relinkAccountProfile).not.toHaveBeenCalled()
    const panel = wrapper.get('.account-link')
    expect(panel.text()).toContain('该账号已关联其他档案，请改用移交。')
    // 详情带上关联后按钮切成移交；移交仍要经确认对话框，所以这里只看按钮，不自动发 PUT。
    expect(panel.get('.form__actions button.btn-secondary').text()).toBe('确认移交')
    // 已选档案保留，确认按钮可用。
    expect(panel.get('.form__actions button.btn-secondary').attributes('disabled')).toBeUndefined()
    expect((panel.get('#account-link-member-id').element as HTMLInputElement).value).toBe('35')
  })

  it('会员搜索只采用最后一次提交的结果', async () => {
    let resolveFirst!: (value: Page<MemberView>) => void
    const first = new Promise<Page<MemberView>>(done => { resolveFirst = done })
    const listMembers = vi.fn()
      .mockReturnValueOnce(first)
      .mockResolvedValueOnce({ items: [ARCHIVED], total: 1, page: 1, pageSize: 10 })
    const { wrapper } = await mountPanel({ listMembers })
    const keyword = wrapper.get('.account-link').get('input[aria-label="会员姓名"]')
    const search = wrapper.get('.account-link').get('.account-link__picker .search button')
    await keyword.setValue('林')
    await search.trigger('click')
    await keyword.setValue('沈')
    await search.trigger('click')
    await flushPromises()
    expect(wrapper.get('.account-link').text()).toContain('沈一心')

    // 第一次的响应后到：不能盖掉第二次的结果，也不追加错误说明。
    resolveFirst({ items: [MEMBER], total: 1, page: 1, pageSize: 10 })
    await flushPromises()
    const rows = wrapper.get('.account-link').findAll('.account-link__results li').map(row => row.text())
    expect(rows).toHaveLength(1)
    expect(rows[0]).toContain('沈一心')
    expect(wrapper.get('.account-link').find('.field__error').exists()).toBe(false)
  })

  it('新一次搜索失败后不保留上一次的结果行', async () => {
    const listMembers = vi.fn()
      .mockResolvedValueOnce({ items: [MEMBER], total: 1, page: 1, pageSize: 10 })
      .mockRejectedValueOnce(new Error('Network Error'))
    const { wrapper } = await mountPanel({ listMembers })
    const keyword = wrapper.get('.account-link').get('input[aria-label="会员姓名"]')
    const search = wrapper.get('.account-link').get('.account-link__picker .search button')
    await keyword.setValue('林')
    await search.trigger('click')
    await flushPromises()
    expect(wrapper.get('.account-link').findAll('.account-link__results li')).toHaveLength(1)

    // 选中「林」的结果后新一次搜索「沈」失败：旧行与「选择」按钮不在，错误说明在。
    await wrapper.get('.account-link').findAll('.account-link__results button')[0]!.trigger('click')
    await keyword.setValue('沈')
    await search.trigger('click')
    await flushPromises()
    expect(wrapper.get('.account-link').find('.account-link__results').exists()).toBe(false)
    expect(wrapper.get('.account-link .field__error').text()).toContain('暂时无法搜索会员，请稍后重试。')
    // 已选档案不受搜索影响：「确认关联」仍可用。
    const confirm = wrapper.get('.account-link .form__actions button.btn-secondary')
    expect(confirm.attributes('disabled')).toBeUndefined()
  })

  it('会话取消中断关联请求后不再核实', async () => {
    // 登出或切换身份时公共客户端中止在途请求并抛取消错误：这次请求属于原会话，面板不再发起核实。
    const linkAccountProfile = vi.fn().mockRejectedValue(new axios.CanceledError('canceled'))
    const getAccount = vi.fn()
    const { wrapper, api } = await mountPanel({ linkAccountProfile, getAccount })
    await wrapper.get('.account-link').get('#account-link-member-id').setValue('34')
    await wrapper.get('.account-link').get('.account-link__manual button').trigger('click')
    await wrapper.get('.account-link').get('.form__actions button.btn-secondary').trigger('click')
    await flushPromises()
    await wrapper.get('dialog .btn-secondary').trigger('click')
    await flushPromises()
    expect(wrapper.get('.account-link').text()).not.toContain('结果待核实')
    expect(wrapper.get('.account-link').text()).not.toContain('正在查询操作结果')
    expect(api.getAccount).not.toHaveBeenCalled()
  })
})
