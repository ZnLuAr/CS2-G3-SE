import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import App from '../../src/app/App.vue'
import AppSidebar from '../../src/shared/components/AppSidebar.vue'
import FeaturePage from '../../src/shared/components/FeaturePage.vue'
import NotImplementedState from '../../src/shared/components/NotImplementedState.vue'
import { appContextKey } from '../../src/app/context'
import { notificationApiKey } from '../../src/features/notifications/api'
import { pendingSpecs } from '../../src/app/pendingOperations'
import { featureRoutes } from '../../src/features/routes'
import type { PendingCommand, PendingCommandsStore } from '../../src/shared/pendingCommands'
import type { Actor } from '../../src/shared/api/types'
import type { AuthStore } from '../../src/features/auth/store'

function contextFor(actor: Actor | null, pending: PendingCommand[] = []) {
  // 外壳里的待核实横幅只读当前账号的记录；存储替身按参数返回记录，默认没有待核实的提交。
  const pendingCommands = { listFor: () => pending } as unknown as PendingCommandsStore
  return {
    [appContextKey as symbol]: {
      auth: { actor } as unknown as AuthStore, fatalMessage: ref<string | null>(null), pendingCommands, pendingSpecs,
    },
  }
}

// 顶栏的未读数轮询要求查询库与通知 API 已装配；挂整个外壳的用例照此提供替身，
// 会员角色会真的发起未读数查询，替身的列表调用返回一页空结果。
function shellQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } })
}

function notificationApiStub() {
  return {
    listNotifications: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 1 }),
    markRead: vi.fn(),
    markAllRead: vi.fn(),
  }
}

const routes = featureRoutes.map(({ path }) => ({ path, component: { template: '<div />' } }))

async function mountSidebar(path: string, actor: Actor | null) {
  const router = createRouter({ history: createMemoryHistory(), routes })
  router.push(path)
  await router.isReady()
  const wrapper = mount(AppSidebar, { global: { plugins: [router], provide: contextFor(actor) } })
  await flushPromises()
  return { wrapper, router }
}

describe('侧栏与占位页', () => {
  it('按角色分组渲染入口：当前页高亮，未实现的入口只变暗且仍可点击', async () => {
    const actor: Actor = { accountId: '1', role: 'receptionist', memberId: null, coachId: null }
    const { wrapper, router } = await mountSidebar('/front/members/12/edit', actor)
    expect(wrapper.findAll('h2').map(heading => heading.text())).toEqual(['会员', '销售与收款', '入场与预约', '公共'])
    const links = wrapper.findAll('nav a')
    expect(links).toHaveLength(9)
    const members = links[0]!
    expect(members.text()).toBe('会员资料')
    expect(members.attributes('aria-current')).toBe('page')
    expect(members.classes()).not.toContain('todo')
    const sales = links[1]!
    expect(sales.text()).toBe('销售办理')
    expect(sales.classes()).not.toContain('todo')
    expect(sales.attributes('aria-current')).toBeUndefined()
    await sales.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/front/sales')
  })

  it('没有身份时不渲染菜单', async () => {
    const { wrapper } = await mountSidebar('/front/members', null)
    expect(wrapper.findAll('nav a')).toHaveLength(0)
  })

  it('未实现的功能页显示“相关功能未实现”、路由说明和返回首页链接', async () => {
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/front/sales', component: FeaturePage, meta: { title: '销售办理', description: '办理健身卡与私教课包销售。', roles: ['receptionist'] } }] })
    router.push('/front/sales')
    await router.isReady()
    const wrapper = mount(FeaturePage, { global: { plugins: [router] } })
    expect(wrapper.text()).toContain('相关功能未实现')
    expect(wrapper.text()).toContain('办理健身卡与私教课包销售。')
    expect(wrapper.get('a').text()).toBe('返回首页')
    expect(wrapper.find('button').exists()).toBe(false)
    expect(wrapper.find('[role="status"]').exists()).toBe(false)
  })

  it('占位组件没有说明时只显示标题', () => {
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: { template: '<div />' } }] })
    const wrapper = mount(NotImplementedState, { global: { plugins: [router] } })
    expect(wrapper.get('h2').text()).toBe('相关功能未实现')
    expect(wrapper.find('p').exists()).toBe(false)
  })
})

describe('外壳抽屉与桌面断点', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('抽屉打开期间进入桌面布局：主区不再 inert、抽屉收起；卸载时移除断点监听', async () => {
    type LayoutListener = (event: { matches: boolean }) => void
    const listeners = new Set<LayoutListener>()
    vi.stubGlobal('matchMedia', () => ({
      matches: false,
      addEventListener: (_type: 'change', listener: LayoutListener) => { listeners.add(listener) },
      removeEventListener: (_type: 'change', listener: LayoutListener) => { listeners.delete(listener) },
    }))
    const actor: Actor = { accountId: '1', role: 'receptionist', memberId: null, coachId: null }
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/front/members', component: { template: '<div>会员列表</div>' }, meta: { title: '会员资料', roles: ['receptionist'] } }] })
    router.push('/front/members')
    await router.isReady()
    const wrapper = mount(App, {
      attachTo: document.body,
      global: {
        plugins: [router, [VueQueryPlugin, { queryClient: shellQueryClient() }]],
        provide: { ...contextFor(actor), [notificationApiKey as symbol]: notificationApiStub() },
      },
    })
    await flushPromises()
    const main = wrapper.get('.app__main').element as HTMLElement
    // 浏览器里 Vue 把 inert 设为 DOM 属性，jsdom 没有这个反射，落成 HTML 属性；两种都认。
    const isInert = () => main.inert === true || main.hasAttribute('inert')
    expect(listeners.size).toBe(1)
    expect(isInert()).toBe(false)

    await wrapper.get('#menu-button').trigger('click')
    await flushPromises()
    expect(isInert()).toBe(true)

    for (const listener of listeners) listener({ matches: true })
    await flushPromises()
    expect(isInert()).toBe(false)
    expect(wrapper.get('.app').classes()).not.toContain('is-open')

    // 没有抽屉时断点变化不做任何事，也不报错。
    for (const listener of listeners) listener({ matches: true })
    await flushPromises()
    expect(isInert()).toBe(false)

    wrapper.unmount()
    expect(listeners.size).toBe(0)
  })
})

describe('外壳顶栏标题', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('路由声明了员工视角标题时，员工看到它而会员仍看到路由标题；未声明的路由照旧取标题', async () => {
    // 外壳在 setup 里订阅桌面布局断点，jsdom 没有 matchMedia，给一个桌面布局的替身。
    vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener: () => {}, removeEventListener: () => {} }))
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/entitlements/cards', component: { template: '<div />' }, meta: { title: '我的健身卡', staffTitle: '健身卡', roles: ['member', 'receptionist'] } },
        { path: '/front/members', component: { template: '<div />' }, meta: { title: '会员资料', roles: ['receptionist'] } },
      ],
    })
    router.push('/entitlements/cards')
    await router.isReady()

    const staff: Actor = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
    const staffShell = mount(App, { global: { plugins: [router, [VueQueryPlugin, { queryClient: shellQueryClient() }]], provide: { ...contextFor(staff), [notificationApiKey as symbol]: notificationApiStub() } } })
    await flushPromises()
    // 员工替会员查，标题不带「我的」。
    expect(staffShell.get('#page-title').text()).toBe('健身卡')
    await router.push('/front/members')
    await flushPromises()
    // 没有声明员工视角标题的路由照旧取 title。
    expect(staffShell.get('#page-title').text()).toBe('会员资料')
    staffShell.unmount()

    const member: Actor = { accountId: '7', role: 'member', memberId: '12', coachId: null }
    router.push('/entitlements/cards')
    await router.isReady()
    const memberShell = mount(App, { global: { plugins: [router, [VueQueryPlugin, { queryClient: shellQueryClient() }]], provide: { ...contextFor(member), [notificationApiKey as symbol]: notificationApiStub() } } })
    await flushPromises()
    expect(memberShell.get('#page-title').text()).toBe('我的健身卡')
  })
})

describe('外壳的待核实横幅', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('有待核实记录时横幅在各业务页显示；处理页只隐藏自己会接管的记录，别的记录照常显示', async () => {
    // 外壳在 setup 里订阅桌面布局断点，jsdom 没有 matchMedia，给一个桌面布局的替身。
    vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener: () => {}, removeEventListener: () => {} }))
    const actor: Actor = { accountId: '1', role: 'receptionist', memberId: null, coachId: null }
    const record: PendingCommand = {
      requestId: '550e8400-e29b-41d4-a716-446655440000', operation: 'create_member', input: { name: '顾清言', phone: null }, savedAt: '2026-11-27T06:32:00.000Z',
    }
    // 报修的待核实记录：描述超过 20 个码点时横幅只显示前 20 个并加省略号，「去处理」按记录里的器械编号拼出报修页地址。
    const fault: PendingCommand = {
      requestId: '0b1e8a5e-6f1d-4d2b-9c3a-7e5f1a2b3c4d', operation: 'report_fault',
      input: { equipmentId: '9007199254740993', description: '跑带打滑，速度调不上去，运转时有异响，需要检修。' }, savedAt: '2026-11-27T06:40:00.000Z',
    }
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/front/members/new', component: { template: '<div>建档页</div>' }, meta: { title: '会员建档', roles: ['receptionist'] } },
        { path: '/front/members', component: { template: '<div>会员列表</div>' }, meta: { title: '会员资料', roles: ['receptionist'] } },
        { path: '/equipment/:equipmentId/fault-report', component: { template: '<div>报修页</div>' }, meta: { title: '器械报修', roles: ['receptionist'] } },
      ],
    })
    router.push('/front/members/new/')
    await router.isReady()
    const wrapper = mount(App, {
      global: {
        plugins: [router, [VueQueryPlugin, { queryClient: shellQueryClient() }]],
        provide: { ...contextFor(actor, [record, fault]), [notificationApiKey as symbol]: notificationApiStub() },
      },
    })
    await flushPromises()
    // 地址栏多一个尾斜杠，仍然命中建档页这条路由记录；建档记录由页面自己接管不再显示，报修横幅照常显示。
    expect(router.currentRoute.value.path).toBe('/front/members/new/')
    expect(wrapper.get('.content').text()).toContain('建档页')
    const banners = wrapper.findAll('.notice--warn')
    expect(banners).toHaveLength(1)
    expect(banners[0]!.text()).toContain('报修结果待核实：器械 9007199254740993的报修')
    expect(banners[0]!.get('a').attributes('href')).toBe('/equipment/9007199254740993/fault-report')

    // 本器械的报修页只接管本器械的记录：横幅换成建档那条，报修横幅不再叠。
    await router.push('/equipment/9007199254740993/fault-report')
    await flushPromises()
    expect(wrapper.get('.content').text()).toContain('报修页')
    const onHandler = wrapper.findAll('.notice--warn')
    expect(onHandler).toHaveLength(1)
    expect(onHandler[0]!.text()).toContain('建档结果待核实：顾清言')
    expect(onHandler[0]!.get('a').attributes('href')).toBe('/front/members/new')

    // 别的器械的报修页不接管这条记录：报修横幅仍显示，「去处理」指向它自己的报修页。
    await router.push('/equipment/6/fault-report')
    await flushPromises()
    expect(wrapper.get('.content').text()).toContain('报修页')
    const onOther = wrapper.findAll('.notice--warn')
    expect(onOther).toHaveLength(2)
    expect(onOther[0]!.text()).toContain('建档结果待核实：顾清言')
    expect(onOther[1]!.text()).toContain('报修结果待核实：器械 9007199254740993的报修（跑带打滑，速度调不上去，运转时有异响，需…），提交于')
    expect(onOther[1]!.get('a').text()).toBe('去处理')
    expect(onOther[1]!.get('a').attributes('href')).toBe('/equipment/9007199254740993/fault-report')

    await router.push('/front/members')
    await flushPromises()
    const everywhere = wrapper.findAll('.notice--warn')
    expect(everywhere).toHaveLength(2)
    expect(everywhere[0]!.text()).toContain('建档结果待核实：顾清言')
    expect(everywhere[0]!.get('a').text()).toBe('去处理')
    expect(everywhere[0]!.get('a').attributes('href')).toBe('/front/members/new')
    expect(everywhere[1]!.get('a').attributes('href')).toBe('/equipment/9007199254740993/fault-report')
  })

  it('预约与取消的待核实记录说明课次或预约编号并指向 /bookings；我的预约页是处理页，横幅不再重复显示', async () => {
    vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener: () => {}, removeEventListener: () => {} }))
    const actor: Actor = { accountId: '7', role: 'member', memberId: '12', coachId: null }
    const records: PendingCommand[] = [
      { requestId: '550e8400-e29b-41d4-a716-446655440000', operation: 'book', input: { memberId: '12', sessionId: '9001', lessonPackageId: '77' }, savedAt: '2026-12-08T20:00:00.000Z' },
      { requestId: '0b1e8a5e-6f1d-4d2b-9c3a-7e5f1a2b3c4d', operation: 'cancel_booking', input: { bookingId: '501' }, savedAt: '2026-12-08T20:05:00.000Z' },
    ]
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/bookings', component: { template: '<div>我的预约</div>' }, meta: { title: '我的预约', roles: ['member'] } },
        { path: '/sessions', component: { template: '<div>课程安排</div>' }, meta: { title: '课程安排', roles: ['member'] } },
      ],
    })
    router.push('/sessions')
    await router.isReady()
    const wrapper = mount(App, {
      global: {
        plugins: [router, [VueQueryPlugin, { queryClient: shellQueryClient() }]],
        provide: { ...contextFor(actor, records), [notificationApiKey as symbol]: notificationApiStub() },
      },
    })
    await flushPromises()
    const banners = wrapper.findAll('.notice--warn')
    expect(banners).toHaveLength(2)
    expect(banners[0]!.text()).toContain('预约结果待核实：课次 9001')
    expect(banners[1]!.text()).toContain('取消预约结果待核实：预约 501')
    for (const banner of banners) {
      expect(banner.get('a').text()).toBe('去处理')
      expect(banner.get('a').attributes('href')).toBe('/bookings')
    }

    // 处理页不显示横幅，面板由页面自己画。
    await router.push('/bookings')
    await flushPromises()
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
    expect(wrapper.get('.content').text()).toBe('我的预约')
  })

  it('加入候补的待核实记录说明课次并指向 /waitlist；我的候补页是处理页，横幅不再重复显示', async () => {
    vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener: () => {}, removeEventListener: () => {} }))
    const actor: Actor = { accountId: '7', role: 'member', memberId: '12', coachId: null }
    const record: PendingCommand = {
      requestId: '550e8400-e29b-41d4-a716-446655440000', operation: 'join_waitlist', input: { memberId: '12', sessionId: '9001', lessonPackageId: '34' }, savedAt: '2026-12-09T10:00:00.000Z',
    }
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/waitlist', component: { template: '<div>我的候补</div>' }, meta: { title: '我的候补', roles: ['member'] } },
        { path: '/sessions', component: { template: '<div>课程安排</div>' }, meta: { title: '课程安排', roles: ['member'] } },
      ],
    })
    router.push('/sessions')
    await router.isReady()
    const wrapper = mount(App, {
      global: {
        plugins: [router, [VueQueryPlugin, { queryClient: shellQueryClient() }]],
        provide: { ...contextFor(actor, [record]), [notificationApiKey as symbol]: notificationApiStub() },
      },
    })
    await flushPromises()
    const banner = wrapper.get('.notice--warn')
    expect(banner.text()).toContain('候补结果待核实：课次 9001')
    expect(banner.get('a').text()).toBe('去处理')
    expect(banner.get('a').attributes('href')).toBe('/waitlist')

    // 处理页不显示横幅，面板由页面自己画。
    await router.push('/waitlist')
    await flushPromises()
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
    expect(wrapper.get('.content').text()).toBe('我的候补')
  })

  it('销售办理页接管销售待核实记录，建档横幅照常；其他页面上销售横幅照常显示', async () => {
    vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener: () => {}, removeEventListener: () => {} }))
    const actor: Actor = { accountId: '1', role: 'receptionist', memberId: null, coachId: null }
    const sale: PendingCommand = {
      requestId: '9c1f2a34-5b6e-4d78-9a0b-1c2d3e4f5a60', operation: 'sell_gym_card',
      input: { memberId: '12', gymCardProductId: '201', method: 'cash' }, savedAt: '2026-12-12T07:00:00.000Z',
    }
    const member: PendingCommand = {
      requestId: '550e8400-e29b-41d4-a716-446655440000', operation: 'create_member', input: { name: '顾清言', phone: null }, savedAt: '2026-12-12T07:05:00.000Z',
    }
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/front/sales', component: { template: '<div>办理页</div>' }, meta: { title: '销售办理', roles: ['receptionist'] } },
        { path: '/front/members', component: { template: '<div>会员列表</div>' }, meta: { title: '会员资料', roles: ['receptionist'] } },
      ],
    })
    router.push('/front/sales')
    await router.isReady()
    const wrapper = mount(App, {
      global: {
        plugins: [router, [VueQueryPlugin, { queryClient: shellQueryClient() }]],
        provide: { ...contextFor(actor, [sale, member]), [notificationApiKey as symbol]: notificationApiStub() },
      },
    })
    await flushPromises()
    // 办理页有自己的待核实面板，横幅只显示建档那条，不再重复显示本页接管的销售记录。
    expect(wrapper.get('.content').text()).toContain('办理页')
    const onDesk = wrapper.findAll('.notice--warn')
    expect(onDesk).toHaveLength(1)
    expect(onDesk[0]!.text()).toContain('建档结果待核实：顾清言')

    // 离开办理页后销售横幅照常显示，「去处理」指回办理页。
    await router.push('/front/members')
    await flushPromises()
    const elsewhere = wrapper.findAll('.notice--warn')
    expect(elsewhere).toHaveLength(2)
    expect(elsewhere[0]!.text()).toContain('售卡结果待核实：会员 12 的健身房卡')
    expect(elsewhere[0]!.get('a').attributes('href')).toBe('/front/sales')
    expect(elsewhere[1]!.text()).toContain('建档结果待核实：顾清言')
  })


  it('入场登记的待核实记录同样显示横幅，说明会员编号并指向入场页；入场页自己不叠横幅', async () => {
    vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener: () => {}, removeEventListener: () => {} }))
    const actor: Actor = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
    const record: PendingCommand = {
      requestId: '550e8400-e29b-41d4-a716-446655440000', operation: 'register_entry',
      input: { memberId: '12', source: { kind: 'visit_gym_card', gymCardId: '32' } },
      savedAt: '2026-12-10T01:20:00.000Z',
    }
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/front/entries', component: { template: '<div>入场页</div>' }, meta: { title: '入场登记', roles: ['receptionist'] } },
        { path: '/front/members', component: { template: '<div>会员列表</div>' }, meta: { title: '会员资料', roles: ['receptionist'] } },
      ],
    })
    router.push('/front/entries')
    await router.isReady()
    const wrapper = mount(App, { global: { plugins: [router, [VueQueryPlugin, { queryClient: shellQueryClient() }]], provide: { ...contextFor(actor, [record]), [notificationApiKey as symbol]: notificationApiStub() } } })
    await flushPromises()
    // 处理页自己的待核实面板由页面渲染，外壳不再叠一层横幅。
    expect(wrapper.get('.content').text()).toBe('入场页')
    expect(wrapper.find('.notice--warn').exists()).toBe(false)

    await router.push('/front/members')
    await flushPromises()
    const banner = wrapper.get('.notice--warn')
    expect(banner.text()).toContain('入场登记结果待核实：会员 12')
    expect(banner.get('a').text()).toBe('去处理')
    expect(banner.get('a').attributes('href')).toBe('/front/entries')
  })

  it('排课与取消课次的记录：横幅说明是哪笔业务，「去处理」指向排课管理；排课管理页自己不叠横幅', async () => {
    vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener: () => {}, removeEventListener: () => {} }))
    const actor: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }
    const create: PendingCommand = {
      requestId: '550e8400-e29b-41d4-a716-446655440000', operation: 'create_session', savedAt: '2026-12-08T06:32:00.000Z',
      input: { courseId: '21', coachId: '13', roomId: '4', startsAt: '2099-01-05T02:00:00.000Z', endsAt: '2099-01-05T03:00:00.000Z' },
    }
    const cancel: PendingCommand = {
      requestId: '0b1e8a5e-6f1d-4d2b-9c3a-7e5f1a2b3c4d', operation: 'cancel_session', input: { sessionId: '9001' }, savedAt: '2026-12-08T06:40:00.000Z',
    }
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/admin/sessions', component: { template: '<div>排课管理</div>' }, meta: { title: '排课管理', roles: ['admin'] } },
        { path: '/admin/members', component: { template: '<div>会员管理</div>' }, meta: { title: '会员资料', roles: ['admin'] } },
      ],
    })
    router.push('/admin/members')
    await router.isReady()
    const wrapper = mount(App, {
      global: {
        plugins: [router, [VueQueryPlugin, { queryClient: shellQueryClient() }]],
        provide: { ...contextFor(actor, [create, cancel]), [notificationApiKey as symbol]: notificationApiStub() },
      },
    })
    await flushPromises()
    // 每条记录一条横幅；摘要里的时间按浏览器时区（UTC+8）显示：2099-01-05T02:00:00Z 是 01-05 10:00。
    const banners = wrapper.findAll('.notice--warn')
    expect(banners).toHaveLength(2)
    expect(banners[0]!.text()).toContain('排课结果待核实：01-05 10:00 开始的课次')
    expect(banners[0]!.get('a').text()).toBe('去处理')
    expect(banners[0]!.get('a').attributes('href')).toBe('/admin/sessions')
    expect(banners[1]!.text()).toContain('取消课次结果待核实：课次 9001')
    expect(banners[1]!.get('a').attributes('href')).toBe('/admin/sessions')

    await router.push('/admin/sessions/')
    await flushPromises()
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
  })
})
