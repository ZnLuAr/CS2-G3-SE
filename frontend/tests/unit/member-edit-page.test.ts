import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin, useQuery } from '@tanstack/vue-query'
import { defineComponent, h, reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createPinia } from 'pinia'
import MemberEditPage from '../../src/features/members/pages/MemberEditPage.vue'
import { appContextKey } from '../../src/app/context'
import { createAppRouter } from '../../src/app/router'
import { createAuthStore } from '../../src/features/auth/store'
import { memberApiKey, type MemberApi, type MemberView } from '../../src/features/members/api'
import { entitlementApiKey, type EntitlementApi } from '../../src/features/products/entitlements/api'
import { memberRoutes } from '../../src/features/members/routes'
import { takeMemberSaved } from '../../src/features/members/savedNotice'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor, ApiErrorPayload, Role } from '../../src/shared/api/types'

/**
 * 会员资料修改页（FE-MEM-03）的测试，全部用模拟响应。
 * 挂载方式沿用建档页测试：内存路由经 RouterView 渲染页面（onBeforeRouteLeave 才会挂到路由上），
 * 根模板额外放一个指向会员列表的链接，代替侧栏入口；用 vi.fn 模拟 getMember / updateMember。
 *
 * 模拟数据沿用详情页测试：会员 1043「林晓棠」，联系方式 13900000002；前台账号 3、管理员账号 4。
 */

// jsdom 没有实现 <dialog> 的 showModal / close。打桩时顺带模拟规范里的焦点行为：
// showModal 记下当前焦点并把焦点移到对话框里第一个可聚焦元素，close 派发 close 事件并把焦点还给打开前的元素。
let dialogOpener: HTMLElement | null = null
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
    dialogOpener = document.activeElement as HTMLElement | null
    this.setAttribute('open', '')
    this.querySelector<HTMLElement>('button, [href], input, select, textarea')?.focus()
  }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
    dialogOpener?.focus()
  }
})

const CREATED = '2026-10-19T12:00:00Z'
const UPDATED = '2026-10-26T12:00:00Z'
const RECEPTIONIST: Actor = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const ALICE: MemberView = { id: '1043', name: '林晓棠', phone: '13900000002', status: 'active', archivedAt: null, createdAt: CREATED, updatedAt: UPDATED }
const EVE: MemberView = { id: '14', name: 'Eve', phone: null, status: 'archived', archivedAt: UPDATED, createdAt: CREATED, updatedAt: UPDATED }
/** 保存成功后服务器返回的档案：姓名已改。 */
const RENAMED: MemberView = { ...ALICE, name: '林晓棠（已更新）' }
/** 其他人先改过的情况，核实取回的第三方值。 */
const OTHER: MemberView = { ...ALICE, name: '顾清清', phone: '13800000000' }
/** 换到另一名会员的修改页时用的第二名会员（1044）。 */
const BOB: MemberView = { ...ALICE, id: '1044', name: '周明远', phone: '13705903406' }
/** 同一名会员先后两次保存：第一次保存 B、第二次保存 C，各自成功后服务器返回的档案。 */
const SAVED_B: MemberView = { ...ALICE, name: '林晓棠（B）' }
const SAVED_C: MemberView = { ...ALICE, name: '林晓棠（C）' }
const EDIT = '/front/members/1043/edit'
const EDIT_PATH = '/front/members/:memberId/edit'
const EDIT_OF_BOB = '/front/members/1044/edit'
const DETAIL = '/front/members/1043'
/** 侧栏「会员资料」链接指向的会员列表。 */
const LIST = '/front/members'
/** 「首页被连续改向两次」用例的中间路由。 */
const FRONT = '/front'
/** 核实没得出结论时的提示；离开确认对话框在修改已发出（保存中、核实中、未得出结论）时的正文。 */
const UNRESOLVED_MESSAGE = '暂时无法确认保存结果，请稍后点“重新确认”；确认前不能再次保存。'
const SENT_LEAVE_MESSAGE = '这次修改已经发出，返回后页面不再跟进保存结果。'
/** 保存已确认但回详情的跳转没走成时的绿条说明。 */
const SAVED_STAYED_MESSAGE = '资料已保存，但没能返回详情页，可以点顶部“返回详情”。'

type Mock = ReturnType<typeof vi.fn>

function failure(status: number | null, message: string, action: ApiErrorPayload['action'] = 'continue', extra: Partial<ApiErrorPayload> = {}) {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId: null, ...extra }, status)
}

function networkFailure() {
  return failure(null, '暂时无法连接服务，请稍后重试。', 'continue', { errorType: 'NetworkError' })
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (error: unknown) => void
  const promise = new Promise<T>((done, fail) => { resolve = done; reject = fail })
  return { promise, resolve, reject }
}

/** 等路由的异步步骤（守卫、懒加载页面、导航）都跑完；真实路由表里的页面是动态 import，多刷几轮。 */
async function settle(): Promise<void> {
  for (let round = 0; round < 4; round += 1) await flushPromises()
}

interface Harness {
  /** 修改页组件；离开页面后它已卸载，断言留下的 DOM 要用 wrapper。 */
  page: VueWrapper
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  getMember: Mock
  updateMember: Mock
  queryClient: QueryClient
  /** 应用上下文里的登录状态；用例直接改 actor，模拟接口适配在登录失效时清掉会话、或换了账号。 */
  auth: { actor: Actor | null }
}

interface MountOptions {
  actor?: Actor
  path?: string
  getMember?: Mock
  updateMember?: Mock
  /** 进入修改页之前先经过的路径，用来造出浏览器后退可用的历史记录。 */
  trail?: string[]
  /** 复用另一个挂载的查询缓存（真实应用里同一个 QueryClient 伴随整个会话）。 */
  queryClient?: QueryClient
}

async function mountEdit(options: MountOptions = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: EDIT_PATH, component: MemberEditPage },
      { path: '/front/members/:memberId', component: { template: '<div>详情 {{ $route.params.memberId }}</div>' } },
      { path: '/front/members', component: { template: '<div>会员列表</div>' } },
      { path: '/admin/members', component: { template: '<div>会员管理</div>' } },
      // 首页：应用的全局守卫把它按角色改向（如前台改向会员列表），「已确认的离开被守卫改向」的用例直接 push 到这里。
      { path: '/', name: 'home', component: { template: '<div>首页</div>' } },
      // 中间路由：「连续改向两次」的用例让全局守卫把 `/` 先改到它、再改到会员列表（redirectTwice），自身不会被渲染。
      { path: '/front', name: 'front-home', component: { template: '<div>前台首页</div>' } },
      // 全局处理器在登录失效 / 服务不可用时跳去的两页，带路由名，用来核对草稿守卫对它们放行。
      { path: '/login', name: 'login', component: { template: '<div>登录</div>' } },
      { path: '/service-unavailable', name: 'unavailable', component: { template: '<div>服务暂时不可用</div>' } },
    ],
  })
  for (const path of options.trail ?? []) await router.push(path)
  await router.push(options.path ?? EDIT)
  await router.isReady()
  const queryClient = options.queryClient ?? new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const actor = options.actor ?? RECEPTIONIST
  const getMember = options.getMember ?? vi.fn().mockResolvedValue(ALICE)
  const updateMember = options.updateMember ?? vi.fn()
  // 页面从应用上下文取账号放进查询键、取角色决定返回入口，还在判断是否仍拥有一次提交时实时读它；Pinia store 读出来就是解包后的值，这里用 reactive 对齐。
  const auth = reactive({ actor: actor as Actor | null })
  // 根模板里的链接代替侧栏的「会员资料」入口。挂到 document.body 上：jsdom 只让连着文档的元素获得焦点，焦点规则那条用例要用 document.activeElement。
  const wrapper = mount({ template: '<nav><RouterLink to="/front/members">会员资料</RouterLink></nav><RouterView />' }, {
    attachTo: document.body,
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [memberApiKey as symbol]: { getMember, updateMember } as unknown as MemberApi,
        [appContextKey as symbol]: { auth, fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { page: wrapper.findComponent(MemberEditPage), wrapper, router, getMember, updateMember, queryClient, auth }
}

/** 走真实的路由表与守卫：角色不符时在解析页面组件之前就被转到 /forbidden。 */
async function mountGuarded(role: Role, path: string, getMember: Mock = vi.fn().mockResolvedValue(ALICE)) {
  const actor: Actor = { accountId: '7', role, memberId: role === 'member' ? '12' : null, coachId: role === 'coach' ? '5' : null }
  const auth = createAuthStore({
    storage: sessionStorage,
    clearPrivateState: vi.fn(),
    api: {
      login: vi.fn().mockResolvedValue({ actor, accessToken: 'token', expiresAt: '2099-01-01T00:00:00Z', tokenType: 'bearer' }),
      me: vi.fn().mockResolvedValue(actor), logout: vi.fn(),
    },
  })(createPinia())
  await auth.login({ username: 'tester', password: 'Pass_123' })
  const router = createAppRouter(auth, createMemoryHistory())
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [memberApiKey as symbol]: { getMember, updateMember: vi.fn() } as unknown as MemberApi,
        // 真实路由表会渲染会员详情页，它还要读权益 API 显示资格摘要。
        [entitlementApiKey as symbol]: {
          listGymCards: vi.fn(), getGymCard: vi.fn(), voidGymCard: vi.fn(),
          listPackages: vi.fn(), getPackage: vi.fn(), voidPackage: vi.fn(),
          getGymMembership: vi.fn().mockResolvedValue({ memberId: '1043', businessDate: '2026-12-09', isMember: false, eligibleCardIds: [] }),
        } as unknown as EntitlementApi,
        [appContextKey as symbol]: { auth, fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await router.push(path)
  await settle()
  return { wrapper, router, getMember }
}

const input = (page: VueWrapper, selector: string) => (page.get(selector).element as HTMLInputElement).value

async function save(page: VueWrapper): Promise<void> {
  await page.get('form').trigger('submit')
  await flushPromises()
}

const noticeBody = (page: VueWrapper) => page.get('.notice .notice__body').text()

/** 派发一次可取消的 beforeunload 事件并返回它：jsdom 没有实现这个事件的默认行为，监听器照常触发，断言看 defaultPrevented。 */
function fireBeforeUnload(): Event {
  const event = new Event('beforeunload', { cancelable: true })
  window.dispatchEvent(event)
  return event
}

/** 按编号返回档案：换到另一名会员的修改页（1044）后，查询带回周明远的档案。 */
const getMemberById = () => vi.fn().mockImplementation((id: string) => Promise.resolve(id === '1044' ? BOB : ALICE))

/** 路由换到另一名会员的修改页时，先出现离开确认；answer 是对话框按钮的文字（「放弃」或「继续修改」）。 */
async function switchMember(h: Harness, answer: '放弃' | '继续修改'): Promise<void> {
  const leaving = h.router.push(EDIT_OF_BOB)
  await flushPromises()
  await h.page.get('dialog').findAll('button').find(button => button.text() === answer)!.trigger('click')
  await leaving
  await flushPromises()
}

/**
 * 相当于详情页对同一条详情查询的订阅：挂载时缓存已失效就重新取数，平时显示缓存里的姓名。
 * 用来核对「离开修改页之后进入详情页」时缓存是重新取的，还是把修改页留下的值当成新鲜的。
 */
const detailProbe = (getMember: Mock) => defineComponent({
  name: 'DetailProbe',
  setup() {
    const read = getMember as unknown as (id: string, signal?: AbortSignal) => Promise<MemberView>
    const query = useQuery({ queryKey: ['member', '3', '1043'], queryFn: ({ signal }: { signal: AbortSignal }) => read('1043', signal) })
    return () => h('div', { class: 'detail-probe' }, query.data.value?.name ?? '')
  },
})

/**
 * 把去指定路径的导航扣在离开确认之后、路由提交之前（相当于详情页代码块迟迟没加载完）。
 * 用全局 beforeResolve：它排在组件的离开守卫与路由更新守卫之后，离开确认对话框照常先弹，确认之后导航才被扣住。
 * 返回的 release 放行导航。
 */
function holdNavigation(router: ReturnType<typeof createRouter>, path: string) {
  const gate = deferred<void>()
  const remove = router.beforeResolve(to => (to.path === path ? gate.promise.then(() => true) : true))
  return { release: () => gate.resolve(), remove }
}

/**
 * 与 holdNavigation 同一位置的闸，但可以选放行或中止：settle(false) 让导航以失败结束（相当于目标页代码块
 * 加载失败），settle(true) 放行。用来核对「已确认的离开对应的导航失败 / 成功」两种收场。
 */
function gateNavigation(router: ReturnType<typeof createRouter>, path: string) {
  const gate = deferred<boolean>()
  const remove = router.beforeResolve(to => (to.path === path ? gate.promise : true))
  return { settle: (allow: boolean) => gate.resolve(allow), remove }
}

/**
 * 与 holdNavigation 同一位置的闸，但让导航以异常结束：fail(error) 让 beforeResolve 返回 reject 的 promise
 * （相当于目标页代码块加载失败时守卫抛错）。导航抛错不经过 afterEach，由 router.onError 上报；链接发起的
 * 导航其 rejection 被 RouterLink 吞掉，用例里直接调用 router.push 的地方要自己 .catch。
 */
function crashNavigation(router: ReturnType<typeof createRouter>, path: string) {
  const gate = deferred<never>()
  const remove = router.beforeResolve(to => (to.path === path ? gate.promise : true))
  return { fail: (error: unknown) => gate.reject(error), remove }
}

/**
 * gateNavigation 的多次版：经过此路径的导航按先后各分到一个闸（第 n 次用第 n 个），互不干扰。
 * 用来核对同一路径先后两次确认离开、两次都还没结束时，较早那次被取代后的失败上报不清掉最新一次的状态。
 */
function gateNavigations(router: ReturnType<typeof createRouter>, path: string, count: number) {
  const gates = Array.from({ length: count }, () => deferred<boolean>())
  let seen = 0
  const remove = router.beforeResolve(to => (to.path === path ? gates[seen++]!.promise : true))
  return { settle: (index: number, allow: boolean) => gates[index]!.resolve(allow), remove }
}

/**
 * 全局守卫对首页 `/` 的角色改向（应用的 `router.beforeEach` 把 `/` 改向到各自首页，前台即会员列表）：
 * 去首页的导航被 deferred 扣在全局守卫里，release 前不发生改向——改向后的导航要重新跑一遍离开守卫，
 * 用它复现「改向后的导航才跑到守卫时，保存已经返回、表单已干净」或「保存还在途、表单仍脏」两个窗口。
 */
function redirectHome(h: Harness) {
  const release = deferred<void>()
  const remove = h.router.beforeEach(async to => { await release.promise; return to.path === '/' ? LIST : true })
  return { release: () => release.resolve(), remove }
}

/**
 * redirectHome 的两跳版：去首页 `/` 的导航同样被 deferred 扣在全局守卫里，放行后 `/` 先改向到中间路由
 * `/front`，中间路由再被同一守卫改向到会员列表——改向链共两跳，两跳的 `redirectedFrom` 都是最初的 `/` 目标。
 * 用来核对「已确认的离开被连续改向两次」时每一跳都沿用确认（目标对象不换成改向后的路由，第二跳才认得出来）。
 */
function redirectTwice(h: Harness) {
  const release = deferred<void>()
  const remove = h.router.beforeEach(async to => {
    await release.promise
    return to.path === '/' ? FRONT : to.path === FRONT ? LIST : true
  })
  return { release: () => release.resolve(), remove }
}

const CONFLICT_MESSAGE = '保存结果未能确认，这份档案刚被其他人修改。'
/** 缓存写入时间按毫秒记：刷新前等几毫秒，刷新写入的时间一定晚于此前记下的时间。 */
const pause = () => new Promise(resolve => setTimeout(resolve, 5))

// 每条用例挂载的组件在用例结束后卸载，顺带从 document.body 摘掉。
enableAutoUnmount(afterEach)

beforeEach(() => sessionStorage.clear())

describe('会员资料修改页（模拟响应）', () => {
  describe('载入', () => {
    it('进入 /front/members/1043/edit 先显示「正在加载会员资料…」，getMember 以 1043 调用一次；返回后姓名输入框为「林晓棠」、联系方式输入框为「13900000002」，上下文行显示号牌 1043 与姓名', async () => {
      const pending = deferred<MemberView>()
      const getMember = vi.fn().mockReturnValue(pending.promise)
      const { page } = await mountEdit({ getMember })
      expect(getMember).toHaveBeenCalledTimes(1)
      expect(getMember.mock.calls[0]![0]).toBe('1043')
      expect(page.get('[role="status"]').text()).toBe('正在加载会员资料…')

      pending.resolve(ALICE)
      await flushPromises()
      expect(page.get('form').attributes('aria-label')).toBe('修改资料')
      expect(input(page, '#member-name')).toBe('林晓棠')
      expect(input(page, '#member-phone')).toBe('13900000002')
      expect(page.get('.form__context .plate').text()).toBe('1043')
      expect(page.get('.form__context').text()).toContain('林晓棠')
      expect(page.get('#member-name').attributes('aria-required')).toBe('true')
      expect(page.get('.back').text()).toBe('返回详情')
    })

    it('会员 14 Eve 的 phone 为 null：联系方式输入框为空字符串，字段下显示帮助「可留空，最多 32 个字符。」', async () => {
      const { page, getMember } = await mountEdit({ path: '/front/members/14/edit', getMember: vi.fn().mockResolvedValue(EVE) })
      expect(getMember).toHaveBeenCalledWith('14', expect.any(AbortSignal))
      expect(input(page, '#member-phone')).toBe('')
      expect(page.get('#member-phone-hint').text()).toBe('可留空，最多 32 个字符。')
      expect(input(page, '#member-name')).toBe('Eve')
    })

    it('getMember 返回 404：显示「没有找到这名会员」与「这名会员的档案不存在，或当前账号无法查看。」，前台带「返回会员列表」指向 /front/members、管理员指向 /admin/members，不渲染表单，updateMember 不被调用', async () => {
      const notFound = () => vi.fn().mockRejectedValue(failure(404, '会员档案不存在', 'continue', { errorType: 'NotFoundError' }))
      const front = await mountEdit({ getMember: notFound() })
      const alert = front.wrapper.get('[role="alert"]')
      expect(alert.text()).toContain('没有找到这名会员')
      expect(alert.text()).toContain('这名会员的档案不存在，或当前账号无法查看。')
      expect(alert.get('a').text()).toBe('返回会员列表')
      expect(alert.get('a').attributes('href')).toBe('/front/members')
      // 状态卡已经带了返回动作，页面顶部不再放一个指向详情的链接。
      expect(front.wrapper.find('form').exists()).toBe(false)
      expect(front.wrapper.find('.back').exists()).toBe(false)
      expect(front.updateMember).not.toHaveBeenCalled()

      const admin = await mountEdit({ actor: ADMIN, getMember: notFound() })
      expect(admin.wrapper.get('[role="alert"] a').attributes('href')).toBe('/admin/members')
      expect(admin.wrapper.find('form').exists()).toBe(false)
    })

    it('getMember 先返回网络错误再返回 403 再成功：错误态显示 loadFailureMessage 给出的原因与「重试」，两次重试后表单回填原值，getMember 共调用三次', async () => {
      const getMember = vi.fn()
        .mockRejectedValueOnce(networkFailure())
        .mockRejectedValueOnce(failure(403, '当前角色不能查询会员资料', 'continue', { errorType: 'PermissionDenied' }))
        .mockResolvedValueOnce(ALICE)
      const { page, updateMember } = await mountEdit({ getMember })
      const alert = page.get('[role="alert"]')
      expect(alert.text()).toContain('会员资料加载失败')
      expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
      expect(alert.get('button').text()).toBe('重试')
      expect(page.find('form').exists()).toBe(false)

      await alert.get('button').trigger('click')
      await flushPromises()
      expect(page.get('[role="alert"]').text()).toContain('当前角色不能查询会员资料')
      expect(getMember).toHaveBeenCalledTimes(2)

      await page.get('[role="alert"] button').trigger('click')
      await flushPromises()
      expect(page.find('[role="alert"]').exists()).toBe(false)
      expect(input(page, '#member-name')).toBe('林晓棠')
      expect(input(page, '#member-phone')).toBe('13900000002')
      expect(getMember).toHaveBeenCalledTimes(3)
      expect(updateMember).not.toHaveBeenCalled()
    })

    it('首次 getMember 返回缺姓名的 2xx 响应体（{ id: "1043" }）：按加载失败处理——显示原因与「重试」、不渲染表单、不向控制台抛未捕获异常；重试返回合法档案后正常回填原值', async () => {
      const getMember = vi.fn().mockResolvedValueOnce({ id: '1043' }).mockResolvedValueOnce(ALICE)
      const { page, updateMember } = await mountEdit({ getMember })
      const alert = page.get('[role="alert"]')
      expect(alert.text()).toContain('会员资料加载失败')
      expect(alert.get('button').text()).toBe('重试')
      expect(page.find('form').exists()).toBe(false)
      expect(updateMember).not.toHaveBeenCalled()

      await alert.get('button').trigger('click')
      await flushPromises()
      expect(page.find('[role="alert"]').exists()).toBe(false)
      expect(input(page, '#member-name')).toBe('林晓棠')
      expect(input(page, '#member-phone')).toBe('13900000002')
      expect(getMember).toHaveBeenCalledTimes(2)
    })

    it('路径编号为 abc / 012 / 9223372036854775808：不发请求，显示「没有找到这名会员」与编号格式提示', async () => {
      for (const id of ['abc', '012', '9223372036854775808']) {
        const { wrapper, getMember } = await mountEdit({ path: `/front/members/${id}/edit` })
        expect(getMember, id).not.toHaveBeenCalled()
        const alert = wrapper.get('[role="alert"]')
        expect(alert.text(), id).toContain('没有找到这名会员')
        expect(alert.text(), id).toContain('会员编号应是不以 0 开头的正整数')
        expect(alert.get('a').text(), id).toBe('返回会员列表')
        expect(wrapper.find('form').exists(), id).toBe(false)
        expect(wrapper.find('.loading').exists(), id).toBe(false)
      }
    })

    it('载入期间与失败时不出现输入框和「保存修改」按钮', async () => {
      const pending = deferred<MemberView>()
      const loading = await mountEdit({ getMember: vi.fn().mockReturnValue(pending.promise) })
      expect(loading.wrapper.find('#member-name').exists()).toBe(false)
      expect(loading.wrapper.find('#member-phone').exists()).toBe(false)
      expect(loading.wrapper.find('button[type="submit"]').exists()).toBe(false)
      expect(loading.wrapper.findAll('.btn-primary')).toHaveLength(0)

      const failed = await mountEdit({ getMember: vi.fn().mockRejectedValue(failure(403, '无权查看')) })
      expect(failed.wrapper.find('#member-name').exists()).toBe(false)
      expect(failed.wrapper.find('button[type="submit"]').exists()).toBe(false)
      expect(failed.wrapper.findAll('.btn-primary')).toHaveLength(0)
    })
  })

  describe('后台刷新失败（已有资料）', () => {
    /** 让页面上这条详情查询重新取一次（相当于数据过期后的后台刷新），返回的 promise 在这次取数结束后才 resolve。 */
    const refetch = (queryClient: QueryClient) => queryClient.refetchQueries({ queryKey: ['member', '3', '1043'] })

    it('有草稿时后台刷新以网络错误失败：表单与草稿保留，表单上方显示「会员资料刷新失败」、原因与「重试」，保存按钮仍可点；点「重试」成功后提示消失、草稿不动，getMember 共调用三次', async () => {
      const getMember = vi.fn()
        .mockResolvedValueOnce(ALICE)
        .mockRejectedValueOnce(networkFailure())
        .mockResolvedValueOnce(ALICE)
      const { page, wrapper, queryClient, updateMember } = await mountEdit({ getMember })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await refetch(queryClient)
      await flushPromises()
      expect(getMember).toHaveBeenCalledTimes(2)
      const alert = wrapper.get('[role="alert"]')
      expect(alert.text()).toContain('会员资料刷新失败')
      expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
      expect(alert.get('button').text()).toBe('重试')
      // 提示在表单上方，表单本身还在。
      const form = page.get('form').element
      expect(alert.element.compareDocumentPosition(form) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
      expect(input(page, '#member-name')).toBe('林晓棠（已更新）')
      expect(input(page, '#member-phone')).toBe('13900000002')
      const button = page.get('button[type="submit"]')
      expect(button.text()).toBe('保存修改')
      expect(button.attributes('disabled')).toBeUndefined()
      expect(page.get('#member-name').attributes('disabled')).toBeUndefined()

      await alert.get('button').trigger('click')
      await flushPromises()
      expect(getMember).toHaveBeenCalledTimes(3)
      expect(wrapper.find('[role="alert"]').exists()).toBe(false)
      // 刷新成功带回来的值不覆盖用户改过的内容。
      expect(input(page, '#member-name')).toBe('林晓棠（已更新）')
      expect(updateMember).not.toHaveBeenCalled()
    })

    it('后台刷新返回 404：按「没有找到这名会员」处理，表单与草稿不再显示，顶部链接让位', async () => {
      const getMember = vi.fn()
        .mockResolvedValueOnce(ALICE)
        .mockRejectedValueOnce(failure(404, '会员档案不存在', 'continue', { errorType: 'NotFoundError' }))
      const { page, wrapper, queryClient, updateMember } = await mountEdit({ getMember })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await refetch(queryClient)
      await flushPromises()
      const alert = wrapper.get('[role="alert"]')
      expect(alert.text()).toContain('没有找到这名会员')
      expect(alert.text()).toContain('这名会员的档案不存在，或当前账号无法查看。')
      expect(wrapper.find('form').exists()).toBe(false)
      expect(wrapper.find('.back').exists()).toBe(false)
      expect(updateMember).not.toHaveBeenCalled()
    })
  })

  describe('校验（前端先于请求）', () => {
    it('把姓名清空后点「保存修改」：姓名字段下显示「请填写姓名。」，联系方式保留，updateMember 不被调用', async () => {
      const { page, updateMember } = await mountEdit()
      await page.get('#member-name').setValue('')
      await save(page)
      expect(page.get('#member-name-error').text()).toBe('请填写姓名。')
      expect(input(page, '#member-phone')).toBe('13900000002')
      expect(updateMember).not.toHaveBeenCalled()
      // 改动这个字段后，它的错误说明随之消失。
      await page.get('#member-name').setValue('林晓棠')
      expect(page.find('#member-name-error').exists()).toBe(false)
    })

    it('姓名输入 101 个字符：显示「姓名不能超过 100 个字符。」，不发 PUT', async () => {
      const { page, updateMember } = await mountEdit()
      await page.get('#member-name').setValue('林'.repeat(101))
      await save(page)
      expect(page.get('#member-name-error').text()).toBe('姓名不能超过 100 个字符。')
      expect(updateMember).not.toHaveBeenCalled()
    })

    it('联系方式输入 33 个字符：显示「联系方式不能超过 32 个字符。」，不发 PUT', async () => {
      const { page, updateMember } = await mountEdit()
      await page.get('#member-phone').setValue('1'.repeat(33))
      await save(page)
      expect(page.get('#member-phone-error').text()).toBe('联系方式不能超过 32 个字符。')
      expect(updateMember).not.toHaveBeenCalled()
    })

    it('姓名输入「  林晓棠  」、联系方式输入「 139 0000 0002 」后保存：提交给 updateMember 的输入为 { name: "林晓棠", phone: "139 0000 0002" }（去首尾空白）', async () => {
      const updateMember = vi.fn().mockResolvedValue({ ...ALICE, phone: '139 0000 0002' })
      const { page } = await mountEdit({ updateMember })
      await Promise.all([page.get('#member-name').setValue('  林晓棠  '), page.get('#member-phone').setValue(' 139 0000 0002 ')])
      await save(page)
      expect(updateMember.mock.calls[0]!.slice(0, 2)).toEqual(['1043', { name: '林晓棠', phone: '139 0000 0002' }])
      takeMemberSaved('1043')
    })

    it('联系方式清空后保存：提交的输入 phone 为 null，不是空字符串', async () => {
      const updateMember = vi.fn().mockResolvedValue({ ...ALICE, phone: null })
      const { page } = await mountEdit({ updateMember })
      await page.get('#member-phone').setValue('')
      await save(page)
      expect(updateMember.mock.calls[0]![1]).toEqual({ name: '林晓棠', phone: null })
      takeMemberSaved('1043')
    })

    it('有行内错误时对应字段带 aria-invalid="true"，错误通过 aria-describedby 关联', async () => {
      const { page } = await mountEdit()
      await Promise.all([page.get('#member-name').setValue(''), page.get('#member-phone').setValue('x'.repeat(33))])
      await save(page)
      expect(page.get('#member-name').attributes('aria-invalid')).toBe('true')
      expect(page.get('#member-name').attributes('aria-describedby')).toBe('member-name-error')
      expect(page.get('#member-phone').attributes('aria-invalid')).toBe('true')
      expect(page.get('#member-phone').attributes('aria-describedby')).toBe('member-phone-error')
    })
  })

  describe('保存成功', () => {
    it('改姓名为「林晓棠（已更新）」后点「保存修改」：调用 updateMember("1043", { name: "林晓棠（已更新）", phone: "13900000002" })，输入里没有 requestId 与 id；保存中按钮文字为「正在保存…」且 disabled，输入框 disabled', async () => {
      const pending = deferred<MemberView>()
      const updateMember = vi.fn().mockReturnValue(pending.promise)
      const { page } = await mountEdit({ updateMember })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(1)
      expect(updateMember.mock.calls[0]![0]).toBe('1043')
      expect(updateMember.mock.calls[0]![1]).toEqual({ name: '林晓棠（已更新）', phone: '13900000002' })
      expect(updateMember.mock.calls[0]![1]).not.toHaveProperty('requestId')
      expect(updateMember.mock.calls[0]![1]).not.toHaveProperty('id')
      const button = page.get('button[type="submit"]')
      expect(button.text()).toBe('正在保存…')
      expect(button.attributes('disabled')).toBeDefined()
      expect(page.get('#member-name').attributes('disabled')).toBeDefined()
      expect(page.get('#member-phone').attributes('disabled')).toBeDefined()
      // 等待期间再提交表单不会重复发送。
      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(1)

      pending.resolve(RENAMED)
      await flushPromises()
      expect(page.exists()).toBe(false)
      takeMemberSaved('1043')
    })

    it('PUT 返回 200 与新的 MemberView：详情查询键 ["member", "3", "1043"] 的缓存被写为返回值，["members", "3"] 前缀的列表查询被失效，随后路由到 /front/members/1043，并留下一次性的「资料已保存」标记', async () => {
      const { page, router, queryClient } = await mountEdit({ updateMember: vi.fn().mockResolvedValue(RENAMED) })
      const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
      expect(queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(queryClient.getQueryData(['member', '3', '1043'])).toEqual(RENAMED)
      expect(invalidate).toHaveBeenCalledWith({ queryKey: ['members', '3'] })
      expect(router.currentRoute.value.path).toBe('/front/members/1043')
      // 标记读一次即清，详情页只在这次回来时显示「资料已保存」。
      expect(takeMemberSaved('1043')).toBe(true)
      expect(takeMemberSaved('1043')).toBe(false)
    })

    it('成功跳转时不弹离开确认对话框（脏标记在跳转前已清掉）', async () => {
      const { page, wrapper, router } = await mountEdit({ updateMember: vi.fn().mockResolvedValue(RENAMED) })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(router.currentRoute.value.path).toBe('/front/members/1043')
      expect(wrapper.find('dialog').exists()).toBe(false)
      takeMemberSaved('1043')
    })

    it('页面里没有 h1，`.btn-primary` 只有一个且文字为「保存修改」', async () => {
      const { page } = await mountEdit()
      expect(page.findAll('h1')).toHaveLength(0)
      expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['保存修改'])
      expect(page.get('.form__legend').text()).toBe('带 * 的为必填项')
    })
  })

  describe('保存失败：字段错误（422）', () => {
    it('PUT 返回 422、fields 为 ["phone"]、message「请求字段格式不正确」：联系方式字段下显示该 message，姓名字段没有错误，两个输入框保留已改的值，按钮恢复为「保存修改」', async () => {
      const updateMember = vi.fn().mockRejectedValue(failure(422, '请求字段格式不正确', 'continue', { errorType: 'RequestValidationError', fields: ['phone'] }))
      const { page } = await mountEdit({ updateMember })
      await Promise.all([page.get('#member-name').setValue('林晓棠（已更新）'), page.get('#member-phone').setValue('abc')])
      await save(page)
      expect(page.get('#member-phone-error').text()).toBe('请求字段格式不正确')
      expect(page.get('#member-phone').attributes('aria-invalid')).toBe('true')
      expect(page.find('#member-name-error').exists()).toBe(false)
      expect(page.find('.notice').exists()).toBe(false)
      expect(input(page, '#member-name')).toBe('林晓棠（已更新）')
      expect(input(page, '#member-phone')).toBe('abc')
      const button = page.get('button[type="submit"]')
      expect(button.text()).toBe('保存修改')
      expect(button.attributes('disabled')).toBeUndefined()
    })

    it('PUT 返回 422、无 fields（服务层 InvalidInputError，message「姓名不能为空，且不超过 100 个字符」）：表单顶部显示 err 提示条，内容为该 message，输入保留，再次点击保存会再发一次 PUT', async () => {
      const second = deferred<MemberView>()
      const updateMember = vi.fn()
        .mockRejectedValueOnce(failure(422, '姓名不能为空，且不超过 100 个字符', 'continue', { errorType: 'InvalidInputError' }))
        .mockReturnValueOnce(second.promise)
      const { page } = await mountEdit({ updateMember })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      const notice = page.get('.notice--err')
      expect(notice.attributes('role')).toBe('alert')
      expect(noticeBody(page)).toBe('姓名不能为空，且不超过 100 个字符')
      expect(page.find('#member-name-error').exists()).toBe(false)
      expect(page.find('.notice__actions').exists()).toBe(false)
      expect(input(page, '#member-name')).toBe('林晓棠（已更新）')

      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(2)
      expect(updateMember.mock.calls[1]![1]).toEqual({ name: '林晓棠（已更新）', phone: '13900000002' })
      // 新一次提交发出时，上一次的提示条随之消失。
      expect(page.find('.notice').exists()).toBe(false)
      second.resolve(RENAMED)
      await flushPromises()
      takeMemberSaved('1043')
    })
  })

  describe('保存失败：业务拒绝（403 / 404）', () => {
    it('PUT 返回 403、message「当前角色不能修改会员资料」：表单级 err 提示条显示该 message，输入保留，没有重试按钮，「保存修改」仍可点', async () => {
      const { page } = await mountEdit({ updateMember: vi.fn().mockRejectedValue(failure(403, '当前角色不能修改会员资料', 'continue', { errorType: 'PermissionDenied' })) })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      const notice = page.get('.notice--err')
      expect(notice.attributes('role')).toBe('alert')
      expect(noticeBody(page)).toBe('当前角色不能修改会员资料')
      expect(page.find('.notice__actions').exists()).toBe(false)
      expect(input(page, '#member-name')).toBe('林晓棠（已更新）')
      const button = page.get('button[type="submit"]')
      expect(button.text()).toBe('保存修改')
      expect(button.attributes('disabled')).toBeUndefined()
    })

    it('PUT 返回 404、message「会员档案不存在」：表单级 err 提示条显示「这名会员的档案不存在，或当前账号无法查看。」，带次按钮「返回会员列表」，点击后到 /front/members；输入保留', async () => {
      const { page, wrapper, router } = await mountEdit({ updateMember: vi.fn().mockRejectedValue(failure(404, '会员档案不存在', 'continue', { errorType: 'NotFoundError' })) })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      const notice = page.get('.notice--err')
      expect(noticeBody(page)).toBe('这名会员的档案不存在，或当前账号无法查看。')
      expect(notice.get('.notice__actions a').text()).toBe('返回会员列表')
      expect(notice.get('.notice__actions a').attributes('href')).toBe('/front/members')
      expect(input(page, '#member-name')).toBe('林晓棠（已更新）')
      // 档案已不存在，表单里的修改无处保存：返回列表不再弹离开确认。
      await notice.get('a').trigger('click')
      await flushPromises()
      expect(wrapper.find('dialog').exists()).toBe(false)
      expect(router.currentRoute.value.path).toBe('/front/members')
    })

    it('403 / 404 后再点「保存修改」会重新发 PUT（每次点击恰好一次）', async () => {
      const third = deferred<MemberView>()
      const updateMember = vi.fn()
        .mockRejectedValueOnce(failure(403, '当前角色不能修改会员资料'))
        .mockRejectedValueOnce(failure(404, '会员档案不存在'))
        .mockReturnValueOnce(third.promise)
      const { page } = await mountEdit({ updateMember })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(1)
      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(2)
      expect(noticeBody(page)).toBe('这名会员的档案不存在，或当前账号无法查看。')
      // 404 的提示条带着返回入口，保存按钮仍可点。
      expect(page.get('button[type="submit"]').attributes('disabled')).toBeUndefined()
      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(3)
      expect(updateMember.mock.calls[2]![1]).toEqual({ name: '林晓棠（已更新）', phone: '13900000002' })
      third.resolve(RENAMED)
      await flushPromises()
      takeMemberSaved('1043')
    })
  })

  describe('保存失败：网络或未知结果（不发第二次 PUT）', () => {
    it('PUT 以网络错误（status null）失败：不调用第二次 updateMember，自动 getMember("1043") 一次；核实中按钮 disabled 且文字为「正在确认…」', async () => {
      const checking = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockReturnValueOnce(checking.promise)
      const updateMember = vi.fn().mockRejectedValue(networkFailure())
      const { page } = await mountEdit({ getMember, updateMember })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(1)
      expect(getMember).toHaveBeenCalledTimes(2)
      expect(getMember.mock.calls[1]![0]).toBe('1043')
      const button = page.get('button[type="submit"]')
      expect(button.text()).toBe('正在确认…')
      expect(button.attributes('disabled')).toBeDefined()
      expect(page.get('#member-name').attributes('disabled')).toBeDefined()
      expect(page.find('.notice').exists()).toBe(false)
      // 核实期间再提交表单也不会发第二次 PUT。
      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(1)

      checking.resolve(ALICE)
      await flushPromises()
      expect(updateMember).toHaveBeenCalledTimes(1)
    })

    it('PUT 网络失败后 getMember 返回提交值 { name: "林晓棠（已更新）", phone: "13900000002" }：视为已保存，路由到 /front/members/1043 并留下「资料已保存」标记，updateMember 仍只调用一次', async () => {
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockResolvedValueOnce(RENAMED)
      const updateMember = vi.fn().mockRejectedValue(networkFailure())
      const { page, router, queryClient } = await mountEdit({ getMember, updateMember })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(1)
      expect(getMember).toHaveBeenCalledTimes(2)
      expect(router.currentRoute.value.path).toBe('/front/members/1043')
      expect(queryClient.getQueryData(['member', '3', '1043'])).toEqual(RENAMED)
      expect(takeMemberSaved('1043')).toBe(true)
    })

    it('PUT 返回 503、action=verify、errorType=OutcomeUnknownError、recordId="1043"：同样只发 GET 核实；getMember 返回原值（林晓棠 / 13900000002）→ 留在表单，显示 err 提示「保存没有成功，修改过的内容还在，改好后请再保存。」，输入保留，按钮恢复可点', async () => {
      const getMember = vi.fn().mockResolvedValue(ALICE)
      const updateMember = vi.fn().mockRejectedValue(failure(503, '提交结果未知，请核实', 'verify', { errorType: 'OutcomeUnknownError', recordId: '1043' }))
      const { page, router } = await mountEdit({ getMember, updateMember })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(1)
      expect(getMember).toHaveBeenCalledTimes(2)
      expect(router.currentRoute.value.path).toBe(EDIT)
      const notice = page.get('.notice--err')
      expect(notice.attributes('role')).toBe('alert')
      expect(noticeBody(page)).toBe('保存没有成功，修改过的内容还在，改好后请再保存。')
      expect(notice.find('button').exists()).toBe(false)
      expect(input(page, '#member-name')).toBe('林晓棠（已更新）')
      expect(input(page, '#member-phone')).toBe('13900000002')
      const button = page.get('button[type="submit"]')
      expect(button.text()).toBe('保存修改')
      expect(button.attributes('disabled')).toBeUndefined()
      expect(takeMemberSaved('1043')).toBe(false)
    })

    it('「保存没有成功」后再点「保存修改」：再发一次 PUT，输入与第一次相同', async () => {
      const second = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValue(ALICE)
      const updateMember = vi.fn()
        .mockRejectedValueOnce(networkFailure())
        .mockReturnValueOnce(second.promise)
      const { page } = await mountEdit({ getMember, updateMember })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(noticeBody(page)).toBe('保存没有成功，修改过的内容还在，改好后请再保存。')

      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(2)
      expect(updateMember.mock.calls[1]).toEqual(updateMember.mock.calls[0])
      expect(page.find('.notice').exists()).toBe(false)
      // 这次是明确的新提交，不再自动核实。
      expect(getMember).toHaveBeenCalledTimes(2)
      second.resolve(RENAMED)
      await flushPromises()
      takeMemberSaved('1043')
    })

    it('PUT 网络失败后 getMember 返回第三方值 { name: "顾清清", phone: "13800000000" }：留在表单，显示 warn 提示「保存结果未能确认，这份档案刚被其他人修改。」与次按钮「载入最新值」；输入框仍是用户改过的值', async () => {
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockResolvedValueOnce(OTHER)
      const updateMember = vi.fn().mockRejectedValue(networkFailure())
      const { page, router } = await mountEdit({ getMember, updateMember })
      await Promise.all([page.get('#member-name').setValue('林晓棠（已更新）'), page.get('#member-phone').setValue('13900000002')])
      await save(page)
      expect(router.currentRoute.value.path).toBe(EDIT)
      const notice = page.get('.notice--warn')
      expect(notice.attributes('role')).toBe('status')
      expect(noticeBody(page)).toBe('保存结果未能确认，这份档案刚被其他人修改。')
      expect(notice.get('.notice__actions button').text()).toBe('载入最新值')
      expect(input(page, '#member-name')).toBe('林晓棠（已更新）')
      expect(input(page, '#member-phone')).toBe('13900000002')
      expect(page.get('button[type="submit"]').attributes('disabled')).toBeUndefined()
      // 上下文行仍是载入时的姓名，直到用户选择载入最新值。
      expect(page.get('.form__context').text()).toContain('林晓棠')
    })

    it('点「载入最新值」：输入框变为「顾清清」/「13800000000」，提示条消失，原值更新为最新值（此时「保存修改」为 disabled），不发 PUT', async () => {
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockResolvedValueOnce(OTHER)
      const updateMember = vi.fn().mockRejectedValue(networkFailure())
      const { page } = await mountEdit({ getMember, updateMember })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      await page.get('.notice__actions button').trigger('click')
      await flushPromises()
      expect(input(page, '#member-name')).toBe('顾清清')
      expect(input(page, '#member-phone')).toBe('13800000000')
      expect(page.get('.form__context').text()).toContain('顾清清')
      expect(page.find('.notice').exists()).toBe(false)
      const button = page.get('button[type="submit"]')
      expect(button.text()).toBe('保存修改')
      expect(button.attributes('disabled')).toBeDefined()
      expect(updateMember).toHaveBeenCalledTimes(1)
      expect(getMember).toHaveBeenCalledTimes(2)
      // 原值已是最新值：改回提交时的姓名才算脏。
      await page.get('#member-name').setValue('林晓棠（已更新）')
      expect(button.attributes('disabled')).toBeUndefined()
    })

    it('冲突提示出现后详情查询在后台刷新，带回了更新的值（联系方式 13800000001）：点「载入最新值」载入缓存里更新的那份而不是提示里的快照；之后只改名再保存，PUT 带的是更新后的联系方式', async () => {
      const OTHER_LATER: MemberView = { ...OTHER, phone: '13800000001' }
      const saved = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockResolvedValueOnce(OTHER).mockResolvedValue(OTHER_LATER)
      const updateMember = vi.fn().mockRejectedValueOnce(networkFailure()).mockReturnValueOnce(saved.promise)
      const h = await mountEdit({ getMember, updateMember })
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      expect(noticeBody(h.page)).toBe(CONFLICT_MESSAGE)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(OTHER)
      // 提示出现后，数据过期后的后台刷新带回了更新的值；表单有草稿，不会被回填。
      await pause()
      await h.queryClient.refetchQueries({ queryKey: ['member', '3', '1043'] })
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(OTHER_LATER)
      expect(input(h.page, '#member-name')).toBe('林晓棠（已更新）')

      await h.page.get('.notice__actions button').trigger('click')
      await flushPromises()
      expect(input(h.page, '#member-name')).toBe('顾清清')
      expect(input(h.page, '#member-phone')).toBe('13800000001')
      expect(h.page.get('.form__context').text()).toContain('顾清清')
      expect(h.page.find('.notice').exists()).toBe(false)
      expect(h.page.get('button[type="submit"]').attributes('disabled')).toBeDefined()

      // 以更新后的值为原值再保存：全量 PUT 里联系方式是缓存里更新后的值，不会把快照里的 13800000000 写回服务器。
      await h.page.get('#member-name').setValue('顾清清（已更新）')
      await save(h.page)
      expect(updateMember).toHaveBeenCalledTimes(2)
      expect(updateMember.mock.calls[1]![1]).toEqual({ name: '顾清清（已更新）', phone: '13800000001' })
      saved.resolve({ ...OTHER_LATER, name: '顾清清（已更新）' })
      await settle()
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
      expect(takeMemberSaved('1043')).toBe(true)
    })

    it('冲突态下不点「载入最新值」、直接再点「保存修改」：按表单里的值发 PUT，updateMember 共调用两次', async () => {
      const second = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockResolvedValueOnce(OTHER)
      const updateMember = vi.fn()
        .mockRejectedValueOnce(networkFailure())
        .mockReturnValueOnce(second.promise)
      const { page } = await mountEdit({ getMember, updateMember })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(noticeBody(page)).toBe('保存结果未能确认，这份档案刚被其他人修改。')

      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(2)
      expect(updateMember.mock.calls[1]![1]).toEqual({ name: '林晓棠（已更新）', phone: '13900000002' })
      expect(getMember).toHaveBeenCalledTimes(2)
      expect(page.find('.notice').exists()).toBe(false)
      second.resolve(RENAMED)
      await flushPromises()
      takeMemberSaved('1043')
    })

    it('PUT 返回 503、action=exit 或 500：交给全局 onError，页面不弹提示、不发 GET（与建档页一致）', async () => {
      const errors = [
        failure(503, '服务暂时不可用', 'exit', { errorType: 'StorageError' }),
        failure(500, '服务器内部错误', 'exit'),
      ]
      for (const error of errors) {
        const getMember = vi.fn().mockResolvedValue(ALICE)
        const { page, router } = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(error) })
        await page.get('#member-name').setValue('林晓棠（已更新）')
        await save(page)
        expect(getMember, error.message).toHaveBeenCalledTimes(1)
        expect(page.find('.notice').exists()).toBe(false)
        expect(router.currentRoute.value.path).toBe(EDIT)
        // 全局处理器会跳转离开；跳转前页面不该卡在「正在保存…」。
        expect(page.get('button[type="submit"]').text()).toBe('保存修改')
        expect(takeMemberSaved('1043')).toBe(false)
      }
    })

    it('PUT 返回 401、action=login：交给全局 onError，页面不自行处理', async () => {
      const getMember = vi.fn().mockResolvedValue(ALICE)
      const { page, router } = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(failure(401, '登录已失效', 'login')) })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(getMember).toHaveBeenCalledTimes(1)
      expect(page.find('.notice').exists()).toBe(false)
      expect(router.currentRoute.value.path).toBe(EDIT)
      expect(page.get('button[type="submit"]').text()).toBe('保存修改')
    })

    it('比较用规范化口径：原值 phone 为 null、用户只把姓名从「 林晓棠 」改成「林晓棠」（去空白后相同）不算脏，不发 PUT', async () => {
      const padded: MemberView = { ...ALICE, name: ' 林晓棠 ', phone: null }
      const { page, updateMember } = await mountEdit({ getMember: vi.fn().mockResolvedValue(padded) })
      expect(input(page, '#member-name')).toBe(' 林晓棠 ')
      const button = page.get('button[type="submit"]')
      expect(button.attributes('disabled')).toBeDefined()
      await page.get('#member-name').setValue('林晓棠')
      expect(button.attributes('disabled')).toBeDefined()
      // 即使绕过按钮直接提交表单，也不发请求。
      await save(page)
      expect(updateMember).not.toHaveBeenCalled()
      // 真正改了内容才算脏。
      await page.get('#member-name').setValue('林晓棠二')
      expect(button.attributes('disabled')).toBeUndefined()
    })
  })

  describe('2xx 但响应体不是会员对象', () => {
    it('PUT 返回 null：不当作已保存，不写详情缓存、不留「资料已保存」标记、不跳转，改为自动核实；核实返回提交值后视为已保存回详情页，updateMember 仍只调用一次', async () => {
      const checking = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockReturnValueOnce(checking.promise)
      const updateMember = vi.fn().mockResolvedValue(null)
      const { page, router, queryClient } = await mountEdit({ getMember, updateMember })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(1)
      expect(getMember).toHaveBeenCalledTimes(2)
      expect(getMember.mock.calls[1]![0]).toBe('1043')
      expect(page.get('button[type="submit"]').text()).toBe('正在确认…')
      expect(page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
      // PUT 的响应体没有进缓存，页面也没有离开。
      expect(queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(router.currentRoute.value.path).toBe(EDIT)
      expect(page.find('.notice').exists()).toBe(false)
      expect(takeMemberSaved('1043')).toBe(false)

      checking.resolve(RENAMED)
      await flushPromises()
      expect(updateMember).toHaveBeenCalledTimes(1)
      expect(router.currentRoute.value.path).toBe('/front/members/1043')
      expect(queryClient.getQueryData(['member', '3', '1043'])).toEqual(RENAMED)
      expect(takeMemberSaved('1043')).toBe(true)
    })

    it('核实 GET 返回缺状态与时间字段的 { id, name, phone }（姓名已是提交值）：不拿来比较，按核实失败处理，进入「未得出结论」态——留在表单显示 warn 提示「暂时无法确认保存结果，请稍后点“重新确认”；确认前不能再次保存。」与「重新确认」，保存按钮禁用、输入只读，详情缓存不变、不发第二次 PUT；点「重新确认」只再调 getMember，返回完整档案后视为已保存', async () => {
      const getMember = vi.fn()
        .mockResolvedValueOnce(ALICE)
        .mockResolvedValueOnce({ id: '1043', name: '林晓棠（已更新）', phone: '13900000002' })
        .mockResolvedValueOnce(RENAMED)
      const updateMember = vi.fn().mockRejectedValue(networkFailure())
      const { page, router, queryClient } = await mountEdit({ getMember, updateMember })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(1)
      expect(getMember).toHaveBeenCalledTimes(2)
      expect(router.currentRoute.value.path).toBe(EDIT)
      const notice = page.get('.notice--warn')
      expect(notice.attributes('role')).toBe('status')
      expect(noticeBody(page)).toBe(UNRESOLVED_MESSAGE)
      expect(notice.get('.notice__actions button').text()).toBe('重新确认')
      expect(input(page, '#member-name')).toBe('林晓棠（已更新）')
      const button = page.get('button[type="submit"]')
      expect(button.text()).toBe('保存修改')
      expect(button.attributes('disabled')).toBeDefined()
      expect(page.get('#member-name').attributes('disabled')).toBeDefined()
      // 来路不明的值没有写进详情缓存，缓存里还是载入时的档案。
      expect(queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(takeMemberSaved('1043')).toBe(false)

      await notice.get('.notice__actions button').trigger('click')
      await flushPromises()
      expect(getMember).toHaveBeenCalledTimes(3)
      expect(updateMember).toHaveBeenCalledTimes(1)
      expect(router.currentRoute.value.path).toBe('/front/members/1043')
      expect(queryClient.getQueryData(['member', '3', '1043'])).toEqual(RENAMED)
      expect(takeMemberSaved('1043')).toBe(true)
    })
  })

  describe('核实未得出结论（不发第二次 PUT）', () => {
    it('PUT 网络失败后核实 GET 也以网络错误失败：进入「未得出结论」态——黄条说明「暂时无法确认保存结果，请稍后点“重新确认”；确认前不能再次保存。」与「重新确认」，「保存修改」禁用、输入只读，再提交表单也不发 PUT；点「重新确认」只再调 getMember，取回原值后提示「保存没有成功」，按钮与输入恢复，可以按表单里的值再保存', async () => {
      const getMember = vi.fn()
        .mockResolvedValueOnce(ALICE)
        .mockRejectedValueOnce(networkFailure())
        .mockResolvedValueOnce(ALICE)
      const { page, router, queryClient, updateMember } = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(1)
      expect(getMember).toHaveBeenCalledTimes(2)
      expect(router.currentRoute.value.path).toBe(EDIT)
      const notice = page.get('.notice--warn')
      expect(notice.attributes('role')).toBe('status')
      expect(noticeBody(page)).toBe(UNRESOLVED_MESSAGE)
      const reverify = notice.get('.notice__actions button')
      expect(reverify.text()).toBe('重新确认')
      expect(reverify.attributes('disabled')).toBeUndefined()
      expect(input(page, '#member-name')).toBe('林晓棠（已更新）')
      expect(input(page, '#member-phone')).toBe('13900000002')
      const button = page.get('button[type="submit"]')
      expect(button.text()).toBe('保存修改')
      expect(button.attributes('disabled')).toBeDefined()
      expect(page.get('#member-name').attributes('disabled')).toBeDefined()
      expect(page.get('#member-phone').attributes('disabled')).toBeDefined()
      // 绕过按钮直接提交表单也不发第二次 PUT：上一次 PUT 可能已经生效。
      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(1)
      expect(queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(takeMemberSaved('1043')).toBe(false)

      await reverify.trigger('click')
      await flushPromises()
      expect(getMember).toHaveBeenCalledTimes(3)
      expect(updateMember).toHaveBeenCalledTimes(1)
      const concluded = page.get('.notice--err')
      expect(concluded.attributes('role')).toBe('alert')
      expect(noticeBody(page)).toBe('保存没有成功，修改过的内容还在，改好后请再保存。')
      expect(concluded.find('button').exists()).toBe(false)
      expect(button.text()).toBe('保存修改')
      expect(button.attributes('disabled')).toBeUndefined()
      expect(page.get('#member-name').attributes('disabled')).toBeUndefined()
      // 结论出来后才能按表单里的值再保存一次。
      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(2)
      expect(updateMember.mock.calls[1]!.slice(0, 2)).toEqual(['1043', { name: '林晓棠（已更新）', phone: '13900000002' }])
    })

    // 核实请求自己失败时同理：接口适配之外的异常（不是 ApiError）不算「服务器给了明确结论」，按网络错误一样进入「未得出结论」。
    it('PUT 网络失败后核实 GET 以接口适配之外的异常结束（getMember 的替身抛 TypeError）：同样进入「未得出结论」态——黄条说明与「重新确认」，「保存修改」禁用、输入只读，再提交表单也不发 PUT', async () => {
      const getMember = vi.fn()
        .mockResolvedValueOnce(ALICE)
        .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      const { page, router, queryClient, updateMember } = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(1)
      expect(getMember).toHaveBeenCalledTimes(2)
      expect(router.currentRoute.value.path).toBe(EDIT)
      const notice = page.get('.notice--warn')
      expect(notice.attributes('role')).toBe('status')
      expect(noticeBody(page)).toBe(UNRESOLVED_MESSAGE)
      expect(notice.get('.notice__actions button').text()).toBe('重新确认')
      expect(input(page, '#member-name')).toBe('林晓棠（已更新）')
      expect(input(page, '#member-phone')).toBe('13900000002')
      const button = page.get('button[type="submit"]')
      expect(button.text()).toBe('保存修改')
      expect(button.attributes('disabled')).toBeDefined()
      expect(page.get('#member-name').attributes('disabled')).toBeDefined()
      expect(page.get('#member-phone').attributes('disabled')).toBeDefined()
      // 核实没得出结论前表单不能再发 PUT：上一次 PUT 可能已经生效。
      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(1)
      expect(queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(takeMemberSaved('1043')).toBe(false)
    })

    it('核实的比较基准是提交时记下的原值：原值 A、提交 B、核实失败后表单被后台刷新回填成 C，「重新确认」取回 C 时提示冲突并提供「载入最新值」，不是「保存没有成功」', async () => {
      const getMember = vi.fn()
        .mockResolvedValueOnce(ALICE)
        .mockRejectedValueOnce(networkFailure())
        .mockResolvedValueOnce(OTHER)
        .mockResolvedValueOnce(OTHER)
      const { page, queryClient, updateMember } = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(noticeBody(page)).toBe(UNRESOLVED_MESSAGE)
      // 未得出结论态输入只读，用户改不了草稿；这里按审计意见描述的场景直接改输入框（改回原值 A，不再脏），
      // 之后数据过期的后台刷新会把表单回填成服务器上的 C，而「重新确认」还在。
      const nameInput = page.get('#member-name').element as HTMLInputElement
      nameInput.value = '林晓棠'
      nameInput.dispatchEvent(new Event('input', { bubbles: true }))
      await flushPromises()
      await queryClient.refetchQueries({ queryKey: ['member', '3', '1043'] })
      await flushPromises()
      expect(getMember).toHaveBeenCalledTimes(3)
      expect(input(page, '#member-name')).toBe('顾清清')
      expect(input(page, '#member-phone')).toBe('13800000000')
      const reverify = page.get('.notice--warn .notice__actions button')
      expect(reverify.text()).toBe('重新确认')

      await reverify.trigger('click')
      await flushPromises()
      expect(getMember).toHaveBeenCalledTimes(4)
      expect(updateMember).toHaveBeenCalledTimes(1)
      const conflict = page.get('.notice--warn')
      expect(conflict.attributes('role')).toBe('status')
      expect(noticeBody(page)).toBe('保存结果未能确认，这份档案刚被其他人修改。')
      expect(conflict.get('.notice__actions button').text()).toBe('载入最新值')
      expect(page.find('.notice--err').exists()).toBe(false)
      expect(queryClient.getQueryData(['member', '3', '1043'])).toEqual(OTHER)
    })
  })

  describe('缓存写入与提交时记下的上下文', () => {
    it('写缓存前先取消在途的详情查询：PUT 成功时一次后台刷新还没返回，之后它带回旧值也不会盖掉缓存里保存后的档案', async () => {
      const stale = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockReturnValueOnce(stale.promise)
      const { page, router, queryClient } = await mountEdit({ getMember, updateMember: vi.fn().mockResolvedValue(RENAMED) })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      const refetch = queryClient.refetchQueries({ queryKey: ['member', '3', '1043'] })
      await flushPromises()
      expect(getMember).toHaveBeenCalledTimes(2)
      // PUT 之前发出的 GET 在缓存写入之后、页面卸载之前才带回旧值：赶在跳转详情的那一刻让它返回
      //（页面卸载时查询失去订阅者，在途请求会被取消，所以必须在这个窗口里）。
      const push = router.push.bind(router)
      vi.spyOn(router, 'push').mockImplementation((...args: Parameters<typeof push>) => {
        stale.resolve(ALICE)
        return push(...args)
      })
      await save(page)
      await refetch
      await flushPromises()
      expect(router.currentRoute.value.path).toBe(DETAIL)
      expect(queryClient.getQueryData(['member', '3', '1043'])).toEqual(RENAMED)
      takeMemberSaved('1043')
    })

    it('PUT 在途时路由换到另一名会员的修改页（页面实例复用）：先弹确认（正文用「已发出」），「放弃」后表单重置并回填新会员；PUT 成功后不写缓存、只让原会员的详情失效，不留标记、不跳转', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ getMember: getMemberById(), updateMember: vi.fn().mockReturnValue(pending.promise) })
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      expect(h.updateMember).toHaveBeenCalledTimes(1)

      const leaving = h.router.push(EDIT_OF_BOB)
      await flushPromises()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.get('dialog .dialog__message').text()).toBe(SENT_LEAVE_MESSAGE)
      await h.page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await leaving
      await flushPromises()
      expect(h.router.currentRoute.value.path).toBe(EDIT_OF_BOB)
      expect(h.page.exists()).toBe(true)
      expect(input(h.page, '#member-name')).toBe('周明远')
      expect(input(h.page, '#member-phone')).toBe('13705903406')
      expect(h.page.get('.form__context .plate').text()).toBe('1044')
      expect(h.page.find('.notice').exists()).toBe(false)

      pending.resolve(RENAMED)
      await flushPromises()
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryData(['member', '3', '1044'])).toEqual(BOB)
      expect(h.queryClient.getQueryData(['member', '3', undefined])).toBeUndefined()
      expect(takeMemberSaved('1043')).toBe(false)
      expect(h.router.currentRoute.value.path).toBe(EDIT_OF_BOB)
      expect(input(h.page, '#member-name')).toBe('周明远')
      expect(h.page.find('.notice').exists()).toBe(false)
    })

    /** 让会员列表缓存里有一条前台账号 3 的列表：失效只作用于已存在的查询，先放一条才观察得到。 */
    const seedList = (queryClient: QueryClient) => queryClient.setQueryData(['members', '3'], { items: [], total: 0 })

    it('PUT 在途时换到另一名会员（确认放弃）后 PUT 被拒绝（422）：明确被拒绝、原会员的缓存不失效，拒绝提示也不显示在新会员的页面上', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ getMember: getMemberById(), updateMember: vi.fn().mockReturnValue(pending.promise) })
      seedList(h.queryClient)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      await switchMember(h, '放弃')
      expect(input(h.page, '#member-name')).toBe('周明远')

      pending.reject(failure(422, '姓名格式不正确'))
      await settle()
      expect(h.page.find('.notice').exists()).toBe(false)
      expect(input(h.page, '#member-name')).toBe('周明远')
      expect(h.page.get('button[type="submit"]').text()).toBe('保存修改')
      // 422 是服务器明确给了结论：PUT 没有提交，原会员的详情与列表缓存不用失效。
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(false)
      expect(h.queryClient.getQueryState(['members', '3'])?.isInvalidated).toBe(false)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })

    // 换到另一名会员后迟到的「结果未知」：页面不再跟进（不核实、不重发 PUT），但 PUT 可能已经在服务器上提交，
    // 要让原会员的详情与列表缓存失效——全局 staleTime 是 30 秒，不失效的话这期间再进原会员的详情页会先显示保存前的值。
    it('PUT 在途时换到另一名会员（确认放弃）后 PUT 以网络错误结束：原会员的详情与列表缓存失效，不重发 PUT、不核实，新会员的页面没有提示', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ getMember: getMemberById(), updateMember: vi.fn().mockReturnValue(pending.promise) })
      seedList(h.queryClient)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      await switchMember(h, '放弃')
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(false)

      pending.reject(networkFailure())
      await settle()
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryState(['members', '3'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
      expect(h.getMember.mock.calls.filter(([id]) => id === '1043')).toHaveLength(1)
      expect(h.page.find('.notice').exists()).toBe(false)
      expect(h.router.currentRoute.value.path).toBe(EDIT_OF_BOB)
    })

    it('PUT 在途时换到另一名会员（确认放弃）后 PUT 返回 2xx 但响应体不是会员对象：同样让原会员的缓存失效，不当成已保存、不核实', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ getMember: getMemberById(), updateMember: vi.fn().mockReturnValue(pending.promise) })
      seedList(h.queryClient)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      await switchMember(h, '放弃')

      pending.resolve({ id: '1043' } as MemberView)
      await settle()
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryState(['members', '3'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
      expect(h.getMember.mock.calls.filter(([id]) => id === '1043')).toHaveLength(1)
      expect(h.page.find('.notice').exists()).toBe(false)
      expect(h.router.currentRoute.value.path).toBe(EDIT_OF_BOB)
    })

    // 接口适配之外抛出的异常（不是 ApiError）同样按结果未知处理：isUnknownOutcome 只认 ApiError，这一项靠 instanceof 判断。
    it('PUT 以接口适配之外的异常结束（updateMember 的替身抛 TypeError）：同样按结果未知转入核实——核实 GET 扣住时按钮显示「正在确认…」且禁用、不重发 PUT；放行取回提交值后照常回详情并留下标记', async () => {
      const checking = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockReturnValueOnce(checking.promise).mockResolvedValue(RENAMED)
      const h = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(new TypeError('Failed to fetch')) })
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
      expect(h.getMember.mock.calls.filter(([id]) => id === '1043')).toHaveLength(2)
      const button = h.page.get('button[type="submit"]')
      expect(button.text()).toBe('正在确认…')
      expect(button.attributes('disabled')).toBeDefined()
      expect(h.router.currentRoute.value.path).toBe(EDIT)

      checking.resolve(RENAMED)
      await settle()
      expect(h.updateMember).toHaveBeenCalledTimes(1)
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(RENAMED)
      expect(takeMemberSaved('1043')).toBe(true)
    })

    it('PUT 在途时换到另一名会员（确认放弃）后 PUT 以接口适配之外的异常结束：原会员的详情与列表缓存失效，不重发 PUT、不核实，新会员的页面没有提示', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ getMember: getMemberById(), updateMember: vi.fn().mockReturnValue(pending.promise) })
      seedList(h.queryClient)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      await switchMember(h, '放弃')

      pending.reject(new TypeError('Failed to fetch'))
      await settle()
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryState(['members', '3'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
      expect(h.getMember.mock.calls.filter(([id]) => id === '1043')).toHaveLength(1)
      expect(h.page.find('.notice').exists()).toBe(false)
      expect(h.router.currentRoute.value.path).toBe(EDIT_OF_BOB)
    })

    // 三条「确认离开」用例都经侧栏链接去会员列表：那条路由没有 memberId 参数，离开后路由参数确实消失。
    const confirmLeaveToList = async (page: VueWrapper, wrapper: VueWrapper) => {
      await wrapper.get('nav a').trigger('click')
      await flushPromises()
      await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
    }

    it('PUT 在途时确认离开（页面卸载）后 PUT 成功：不写缓存、只让原会员的详情失效，不留标记、不跳转', async () => {
      const pending = deferred<MemberView>()
      const { page, wrapper, router, queryClient, updateMember } = await mountEdit({ updateMember: vi.fn().mockReturnValue(pending.promise) })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(updateMember).toHaveBeenCalledTimes(1)
      await confirmLeaveToList(page, wrapper)
      expect(router.currentRoute.value.path).toBe('/front/members')
      expect(page.exists()).toBe(false)

      pending.resolve(RENAMED)
      await flushPromises()
      expect(queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(queryClient.getQueryData(['member', '3', undefined])).toBeUndefined()
      expect(takeMemberSaved('1043')).toBe(false)
      expect(router.currentRoute.value.path).toBe('/front/members')
    })

    it('PUT 在途时点「返回详情」并确认放弃（页面卸载，但路由仍带同一会员编号、提交记录不会被路由重置清掉）：PUT 成功后同样只让详情失效，不留标记', async () => {
      const pending = deferred<MemberView>()
      const { page, router, queryClient } = await mountEdit({ updateMember: vi.fn().mockReturnValue(pending.promise) })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      await page.get('.back').trigger('click')
      await flushPromises()
      expect(page.get('dialog .dialog__message').text()).toBe(SENT_LEAVE_MESSAGE)
      await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
      expect(router.currentRoute.value.path).toBe(DETAIL)
      expect(page.exists()).toBe(false)

      pending.resolve(RENAMED)
      await flushPromises()
      expect(queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(takeMemberSaved('1043')).toBe(false)
      expect(router.currentRoute.value.path).toBe(DETAIL)
    })

    it('核实中确认离开（页面卸载）后核实取回第三方值：同样先取消在途查询，但不写缓存、只让原会员的详情失效，不再碰界面', async () => {
      const checking = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockReturnValueOnce(checking.promise)
      const { page, wrapper, router, queryClient } = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(page.get('button[type="submit"]').text()).toBe('正在确认…')
      await confirmLeaveToList(page, wrapper)
      expect(router.currentRoute.value.path).toBe('/front/members')
      expect(page.exists()).toBe(false)

      checking.resolve(OTHER)
      await flushPromises()
      expect(queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(queryClient.getQueryData(['member', '3', undefined])).toBeUndefined()
      expect(takeMemberSaved('1043')).toBe(false)
      expect(router.currentRoute.value.path).toBe('/front/members')
      expect(wrapper.find('.notice').exists()).toBe(false)
    })

    it('核实中确认离开（页面卸载）后核实取回提交值：视为已保存，但同样不写缓存、只让原会员的详情失效，不留标记、不跳转', async () => {
      const checking = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockReturnValueOnce(checking.promise)
      const { page, wrapper, router, queryClient } = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      await confirmLeaveToList(page, wrapper)
      expect(router.currentRoute.value.path).toBe('/front/members')
      expect(page.exists()).toBe(false)

      checking.resolve(RENAMED)
      await flushPromises()
      expect(queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(queryClient.getQueryData(['member', '3', undefined])).toBeUndefined()
      expect(takeMemberSaved('1043')).toBe(false)
      expect(router.currentRoute.value.path).toBe('/front/members')
    })

    // 核实未得出结论后页面上没有在途请求了：用户确认离开时要顺手让原会员的缓存失效（PUT 可能已经提交）。
    /**
     * 进入「未得出结论」态：PUT 网络失败，核实 GET 也以网络错误失败；列表缓存先放一条，失效与否才观察得到。
     * 之后对 1043 的读取（离开后进入详情页、或用例自己发起的后台刷新）都扣在返回的 refetch 上，由用例决定它何时返回、返回什么。
     */
    const enterUnresolved = async () => {
      const refetch = deferred<MemberView>()
      const getMember = vi.fn()
        .mockResolvedValueOnce(ALICE)
        .mockRejectedValueOnce(networkFailure())
        .mockImplementation((id: string) => (id === '1044' ? Promise.resolve(BOB) : refetch.promise))
      const h = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      seedList(h.queryClient)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      expect(noticeBody(h.page)).toBe(UNRESOLVED_MESSAGE)
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(false)
      expect(h.queryClient.getQueryState(['members', '3'])?.isInvalidated).toBe(false)
      return Object.assign(h, { refetch })
    }

    it('核实未得出结论时点「返回详情」并确认放弃：原会员的详情与列表缓存失效（页面卸载后没有在途请求再替它失效），不留标记、不重发 PUT', async () => {
      const h = await enterUnresolved()
      await h.page.get('.back').trigger('click')
      await flushPromises()
      expect(h.page.get('dialog .dialog__message').text()).toBe(SENT_LEAVE_MESSAGE)
      await h.page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
      expect(h.page.exists()).toBe(false)
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryState(['members', '3'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(takeMemberSaved('1043')).toBe(false)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })

    it('核实未得出结论时点侧栏「会员资料」并确认放弃：同样让原会员的详情与列表缓存失效，不重发 PUT', async () => {
      const h = await enterUnresolved()
      await confirmLeaveToList(h.page, h.wrapper)
      expect(h.router.currentRoute.value.path).toBe('/front/members')
      expect(h.page.exists()).toBe(false)
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryState(['members', '3'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })

    it('核实未得出结论时路由换到另一名会员并确认放弃：原会员的详情与列表缓存同样失效，新会员的页面没有提示，不重发 PUT', async () => {
      const h = await enterUnresolved()
      await switchMember(h, '放弃')
      expect(h.router.currentRoute.value.path).toBe(EDIT_OF_BOB)
      expect(input(h.page, '#member-name')).toBe('周明远')
      expect(h.page.find('.notice').exists()).toBe(false)
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryState(['members', '3'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })

    it('核实未得出结论时确认离开：失效不再让本页的详情查询立刻重取（PUT 可能还在服务器上执行，现在读到的会是保存前的值并被标成新鲜）；离开后进入详情页时才重新取数', async () => {
      const h = await enterUnresolved()
      // 去详情页的跳转扣在确认之后、路由提交之前：修改页此时还挂着，它自己的详情查询有订阅者。
      const gate = holdNavigation(h.router, DETAIL)
      await h.page.get('.back').trigger('click')
      await flushPromises()
      await h.page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
      expect(h.page.exists()).toBe(true)
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryState(['members', '3'])?.isInvalidated).toBe(true)
      expect(h.getMember.mock.calls.filter(([id]) => id === '1043')).toHaveLength(2)

      gate.release()
      await settle()
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
      expect(h.page.exists()).toBe(false)
      // 详情页订阅同一条查询：缓存已失效，挂载时重新取数；取回之前先显示缓存里的值。
      const probe = mount(detailProbe(h.getMember), { global: { plugins: [[VueQueryPlugin, { queryClient: h.queryClient }]] } })
      await flushPromises()
      expect(h.getMember.mock.calls.filter(([id]) => id === '1043')).toHaveLength(3)
      expect(probe.text()).toBe('林晓棠')
      h.refetch.resolve(RENAMED)
      await flushPromises()
      expect(probe.text()).toBe('林晓棠（已更新）')
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(RENAMED)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })

    it('确认离开时详情查询有一次在途的后台刷新（读到保存前的值、稍后才返回）：先取消它再失效，迟到的读数写不进缓存，也不会把失效标记清掉', async () => {
      const h = await enterUnresolved()
      // 保存前就发出的后台刷新还没返回。
      const refreshing = h.queryClient.refetchQueries({ queryKey: ['member', '3', '1043'] })
      await flushPromises()
      expect(h.getMember.mock.calls.filter(([id]) => id === '1043')).toHaveLength(3)
      const writtenAt = h.queryClient.getQueryState(['member', '3', '1043'])!.dataUpdatedAt
      const gate = holdNavigation(h.router, DETAIL)
      await h.page.get('.back').trigger('click')
      await flushPromises()
      await h.page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
      expect(h.page.exists()).toBe(true)
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      // 失效没有顺带取消这次读取再发一次新的：对 1043 的读取仍是 3 次（加载、核实、这次后台刷新）。
      expect(h.getMember.mock.calls.filter(([id]) => id === '1043')).toHaveLength(3)
      // 这次在途的读取被取消：发起它的 refetchQueries 随之结束，不用等迟到的读数返回。
      const cancelled = await Promise.race([refreshing.then(() => true), new Promise<false>(resolve => setTimeout(() => resolve(false), 50))])
      expect(cancelled).toBe(true)

      // 迟到的读数带着保存前的值返回：修改页还挂着，但这次读取已被取消，写不进缓存。
      h.refetch.resolve(ALICE)
      await flushPromises()
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.dataUpdatedAt).toBe(writtenAt)
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      gate.release()
      await settle()
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
      expect(h.page.exists()).toBe(false)
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })

    it('核实未得出结论时打开离开确认又点「继续修改」：不失效任何缓存，仍留在「未得出结论」态，不发请求', async () => {
      const h = await enterUnresolved()
      const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
      await h.page.get('.back').trigger('click')
      await flushPromises()
      expect(h.page.find('dialog').exists()).toBe(true)
      await h.page.get('dialog').findAll('button').find(button => button.text() === '继续修改')!.trigger('click')
      await flushPromises()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.find('dialog').exists()).toBe(false)
      expect(noticeBody(h.page)).toBe(UNRESOLVED_MESSAGE)
      expect(invalidate).not.toHaveBeenCalled()
      expect(h.queryClient.getQueryState(['members', '3'])?.isInvalidated).toBe(false)
      expect(h.getMember).toHaveBeenCalledTimes(2)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })

    it('核实时换到另一名会员（确认放弃）后核实取回第三方值：原会员的冲突提示不显示在新会员的页面上，原会员的详情缓存只失效不覆盖', async () => {
      const checking = deferred<MemberView>()
      const getMember = vi.fn()
        .mockImplementationOnce(() => Promise.resolve(ALICE))
        .mockImplementationOnce(() => checking.promise)
        .mockImplementation((id: string) => Promise.resolve(id === '1044' ? BOB : ALICE))
      const h = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      expect(h.page.get('button[type="submit"]').text()).toBe('正在确认…')
      await switchMember(h, '放弃')
      expect(input(h.page, '#member-name')).toBe('周明远')

      checking.resolve(OTHER)
      await flushPromises()
      expect(h.page.find('.notice').exists()).toBe(false)
      expect(input(h.page, '#member-name')).toBe('周明远')
      expect(h.page.get('button[type="submit"]').text()).toBe('保存修改')
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryData(['member', '3', '1044'])).toEqual(BOB)
      expect(h.router.currentRoute.value.path).toBe(EDIT_OF_BOB)
    })

    const verifyAfterSwitch = async (ending: 'network' | 'rejected' | 'malformed' | 'non-api') => {
      const checking = deferred<MemberView>()
      const getMember = vi.fn()
        .mockImplementationOnce(() => Promise.resolve(ALICE))
        .mockImplementationOnce(() => checking.promise)
        .mockImplementation((id: string) => Promise.resolve(id === '1044' ? BOB : ALICE))
      const h = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      seedList(h.queryClient)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      await switchMember(h, '放弃')
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(false)
      if (ending === 'network') checking.reject(networkFailure())
      else if (ending === 'non-api') checking.reject(new TypeError('Failed to fetch'))
      else if (ending === 'rejected') checking.reject(failure(404, '档案不存在'))
      else checking.resolve({ id: '1043' } as MemberView)
      await settle()
      return h
    }

    it('核实时换到另一名会员（确认放弃）后核实请求失败：「未得出结论」的提示与锁住状态不带到新会员的页面上；PUT 是否生效仍未知，原会员的缓存失效', async () => {
      const h = await verifyAfterSwitch('network')
      expect(h.page.find('.notice').exists()).toBe(false)
      expect(input(h.page, '#member-name')).toBe('周明远')
      expect(h.page.get('#member-name').attributes('disabled')).toBeUndefined()
      expect(h.page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryState(['members', '3'])?.isInvalidated).toBe(true)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })

    it('核实时换到另一名会员（确认放弃）后核实被拒绝（404）：服务器给了明确结论，原会员的缓存不失效', async () => {
      const h = await verifyAfterSwitch('rejected')
      expect(h.page.find('.notice').exists()).toBe(false)
      expect(input(h.page, '#member-name')).toBe('周明远')
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(false)
      expect(h.queryClient.getQueryState(['members', '3'])?.isInvalidated).toBe(false)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })

    it('核实时换到另一名会员（确认放弃）后核实取回的响应体不是会员对象：没法比较，PUT 是否生效仍未知，原会员的缓存失效', async () => {
      const h = await verifyAfterSwitch('malformed')
      expect(h.page.find('.notice').exists()).toBe(false)
      expect(input(h.page, '#member-name')).toBe('周明远')
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryState(['members', '3'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })

    it('核实时换到另一名会员（确认放弃）后核实以接口适配之外的异常结束（getMember 的替身抛 TypeError）：不算服务器给了结论，PUT 是否生效仍未知，原会员的缓存失效，新会员的页面没有提示', async () => {
      const h = await verifyAfterSwitch('non-api')
      expect(h.page.find('.notice').exists()).toBe(false)
      expect(input(h.page, '#member-name')).toBe('周明远')
      expect(h.page.get('#member-name').attributes('disabled')).toBeUndefined()
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryState(['members', '3'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
      expect(h.getMember.mock.calls.filter(([id]) => id === '1043')).toHaveLength(2)
    })

    it('PUT 1 的响应迟到时不盖掉后来的保存：确认离开后再进同一会员的修改页保存 C，PUT 1 带 B 返回后缓存仍是 C', async () => {
      const first = deferred<MemberView>()
      const second = deferred<MemberView>()
      const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
      const before = await mountEdit({ queryClient, updateMember: vi.fn().mockReturnValue(first.promise) })
      await before.page.get('#member-name').setValue('林晓棠（B）')
      await save(before.page)
      await confirmLeaveToList(before.page, before.wrapper)
      expect(before.router.currentRoute.value.path).toBe('/front/members')

      // 真实应用里同一个 QueryClient 伴随整个会话：第二次挂载沿用同一份缓存，再发一次保存。
      const after = await mountEdit({ queryClient, updateMember: vi.fn().mockReturnValue(second.promise) })
      expect(input(after.page, '#member-name')).toBe('林晓棠')
      await after.page.get('#member-name').setValue('林晓棠（C）')
      await save(after.page)
      second.resolve(SAVED_C)
      await flushPromises()
      expect(after.router.currentRoute.value.path).toBe(DETAIL)
      expect(queryClient.getQueryData(['member', '3', '1043'])).toEqual(SAVED_C)
      expect(takeMemberSaved('1043')).toBe(true)

      first.resolve(SAVED_B)
      await flushPromises()
      expect(queryClient.getQueryData(['member', '3', '1043'])).toEqual(SAVED_C)
      expect(takeMemberSaved('1043')).toBe(false)
    })

    it('第一次回详情迟迟没结束、其间换到另一名会员又回来再保存一次：第一次迟到以失败结束时只清自己留下的标记，第二次保存留下的标记还在', async () => {
      const h = await mountEdit({ getMember: getMemberById() })
      // 两次回详情的跳转都先挂起（守卫或页面代码块迟迟不结束），由用例决定各自什么时候、怎么结束；其他跳转照常。
      const gates: ReturnType<typeof deferred<void>>[] = []
      const push = h.router.push.bind(h.router)
      vi.spyOn(h.router, 'push').mockImplementation((...args: Parameters<typeof push>) => {
        if (h.router.resolve(args[0]).path !== DETAIL) return push(...args)
        const gate = deferred<void>()
        gates.push(gate)
        return gate.promise.then(() => push(...args))
      })
      h.updateMember.mockResolvedValueOnce(SAVED_B)
      await h.page.get('#member-name').setValue('林晓棠（B）')
      await save(h.page)
      await settle()
      expect(gates).toHaveLength(1)

      // 第一次回详情挂起期间（leaving 已置位，换会员不弹确认）换到 1044 再回来（缓存已过期，重新载入原值），保存 C：第二次回详情同样挂起。
      await h.router.push(EDIT_OF_BOB)
      await settle()
      await h.router.push(EDIT)
      await settle()
      expect(input(h.page, '#member-name')).toBe('林晓棠')
      h.updateMember.mockResolvedValueOnce(SAVED_C)
      await h.page.get('#member-name').setValue('林晓棠（C）')
      await save(h.page)
      await settle()
      expect(gates).toHaveLength(2)

      gates[0].reject(new Error('详情页加载失败'))
      await settle()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      gates[1].resolve()
      await settle()
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(SAVED_C)
      expect(takeMemberSaved('1043')).toBe(true)
    })

    it('取消在途查询的等待期间登录失效（页面卸载、查询缓存被清空）：PUT 成功后不在清理之后重建上一会话的详情条目，不留标记、不跳转', async () => {
      const { page, router, queryClient } = await mountEdit({ updateMember: vi.fn().mockResolvedValue(RENAMED) })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      vi.spyOn(queryClient, 'cancelQueries').mockImplementation(async () => {
        await router.push({ name: 'login' })
        await flushPromises()
        queryClient.clear()
      })
      // 替身里跨了两轮事件循环（跳转、等页面卸载），PUT 成功后的后续动作落在它们之后。
      await save(page)
      await settle()
      expect(router.currentRoute.value.path).toBe('/login')
      expect(page.exists()).toBe(false)
      expect(queryClient.getQueryData(['member', '3', '1043'])).toBeUndefined()
      expect(takeMemberSaved('1043')).toBe(false)
      expect(router.currentRoute.value.path).toBe('/login')
    })

    it('保存后的跳转没有落在详情页（例如登录已失效、守卫改去别处）：清掉「资料已保存」标记，之后的会话不会看到这次提示', async () => {
      const { page, router } = await mountEdit({ updateMember: vi.fn().mockResolvedValue(RENAMED) })
      // 详情路径被改去会员列表，模拟守卫在登录失效时的改道。
      router.beforeEach(to => (to.path === DETAIL ? '/front/members' : true))
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(router.currentRoute.value.path).toBe('/front/members')
      expect(takeMemberSaved('1043')).toBe(false)
    })

    // 登录失效时接口适配先清掉会话（actor 清空、查询缓存清空）并跳转登录页，页面要等导航提交才卸载；这之间迟到的成功不能算数。
    it('保存中登录失效：会话与查询缓存已清空、跳转登录页的导航还没提交时 PUT 成功——不往清空的缓存里写回资料、不留标记、不跳转，列表失效照旧', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ updateMember: vi.fn().mockReturnValue(pending.promise) })
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      h.auth.actor = null
      await flushPromises()
      h.queryClient.clear()
      const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')

      pending.resolve(RENAMED)
      await settle()
      expect(h.queryClient.getQueryState(['member', '3', '1043'])).toBeUndefined()
      expect(h.queryClient.getQueryState(['member', '3', undefined])).toBeUndefined()
      expect(invalidate).toHaveBeenCalledWith({ queryKey: ['member', '3', '1043'] })
      expect(invalidate).toHaveBeenCalledWith({ queryKey: ['members', '3'] })
      expect(takeMemberSaved('1043')).toBe(false)
      expect(h.router.currentRoute.value.path).toBe(EDIT)
    })

    // 页面还挂着时详情查询有订阅者，失效会立刻触发重新载入并把失效标记清掉，所以核对失效调用本身。
    it('保存中登录账号换成了另一个（查询缓存没有清空）：迟到的 PUT 成功只让原会员的详情与列表缓存失效，不写缓存、不留标记、不跳转', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ updateMember: vi.fn().mockReturnValue(pending.promise) })
      seedList(h.queryClient)
      const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      h.auth.actor = { accountId: '5', role: 'receptionist', memberId: null, coachId: null }

      pending.resolve(RENAMED)
      await settle()
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(invalidate).toHaveBeenCalledWith({ queryKey: ['member', '3', '1043'] })
      expect(h.queryClient.getQueryState(['members', '3'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryState(['member', '5', '1043'])).toBeUndefined()
      expect(takeMemberSaved('1043')).toBe(false)
      expect(h.router.currentRoute.value.path).toBe(EDIT)
    })

    it('PUT 在途时详情查询在后台刷新（窗口重新聚焦）写入了别的值：PUT 成功后不用手里的值盖掉它，只让缓存失效，照常回详情并留下标记', async () => {
      const pending = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockResolvedValue(OTHER)
      const h = await mountEdit({ getMember, updateMember: vi.fn().mockReturnValue(pending.promise) })
      const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
      await pause()
      await h.queryClient.refetchQueries({ queryKey: ['member', '3', '1043'] })
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(OTHER)
      invalidate.mockClear()
      // 刷新替身此后恒返回第三方值：就算保存完成时错先把提交值写进详情键再失效，随后的重取也会把第三方值取回来，
      // 末值与失效两个断言都测不出「写入了详情键」。盯住写入调用，放行 PUT 后断言详情键没有被写过。
      const setQueryData = vi.spyOn(h.queryClient, 'setQueryData')

      pending.resolve(RENAMED)
      await settle()
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(OTHER)
      expect(invalidate).toHaveBeenCalledWith({ queryKey: ['member', '3', '1043'] })
      expect(setQueryData).not.toHaveBeenCalledWith(['member', '3', '1043'], expect.anything())
      expect(takeMemberSaved('1043')).toBe(true)
    })

    // 写入标记的时间只记到毫秒，同一毫秒里的两次写入靠写入次数分开。冻结 Date.now 制造与快照同一毫秒的写入：
    // 时间相同而次数变大，同样算「请求在途期间缓存被写过」。
    it('PUT 在途时详情缓存在与快照相同的毫秒里被后台刷新写过：PUT 成功后不把手里的值盖上去，只让缓存失效，照常回详情并留下标记', async () => {
      vi.useFakeTimers({ toFake: ['Date'] })
      try {
        const pending = deferred<MemberView>()
        const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockResolvedValue(OTHER)
        const h = await mountEdit({ getMember, updateMember: vi.fn().mockReturnValue(pending.promise) })
        const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
        await h.page.get('#member-name').setValue('林晓棠（已更新）')
        await save(h.page)
        expect(h.updateMember).toHaveBeenCalledTimes(1)
        await pause()
        await h.queryClient.refetchQueries({ queryKey: ['member', '3', '1043'] })
        expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(OTHER)
        invalidate.mockClear()
        // 与上一条相同：刷新替身恒返回第三方值，末值与失效断言测不出「写入了详情键」，盯住写入调用。
        const setQueryData = vi.spyOn(h.queryClient, 'setQueryData')

        pending.resolve(RENAMED)
        await settle()
        expect(h.router.currentRoute.value.path).toBe(DETAIL)
        expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(OTHER)
        expect(invalidate).toHaveBeenCalledWith({ queryKey: ['member', '3', '1043'] })
        expect(setQueryData).not.toHaveBeenCalledWith(['member', '3', '1043'], expect.anything())
        expect(takeMemberSaved('1043')).toBe(true)
        expect(h.updateMember).toHaveBeenCalledTimes(1)
      } finally {
        vi.useRealTimers()
      }
    })

    // 系统时钟回拨：快照之后的一次写入可能时间更小、次数更大（响应晚到，写入时间落回快照之前）。
    // 「时间变大、或时间相同而次数变大」判不出来，按标记任一变化判被写过——不覆盖只失效。
    it('PUT 在途时系统时钟回拨、详情缓存随后被写入第三方值（时间变小、次数变大）：PUT 成功后不覆盖只失效，照常回详情并留下标记', async () => {
      vi.useFakeTimers({ toFake: ['Date'] })
      try {
        const pending = deferred<MemberView>()
        const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockResolvedValue(OTHER)
        const h = await mountEdit({ getMember, updateMember: vi.fn().mockReturnValue(pending.promise) })
        const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
        await h.page.get('#member-name').setValue('林晓棠（已更新）')
        await save(h.page)
        expect(h.updateMember).toHaveBeenCalledTimes(1)
        // 把时钟拨回保存发出之前再写入第三方值：写入时间比快照小、写入次数比快照大。
        vi.setSystemTime(Date.now() - 5_000)
        h.queryClient.setQueryData(['member', '3', '1043'], OTHER)
        expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(OTHER)
        invalidate.mockClear()
        // 刷新替身此后恒返回第三方值，末值与失效断言测不出「写入了详情键」，盯住写入调用。
        const setQueryData = vi.spyOn(h.queryClient, 'setQueryData')

        pending.resolve(RENAMED)
        await settle()
        expect(h.router.currentRoute.value.path).toBe(DETAIL)
        expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(OTHER)
        expect(invalidate).toHaveBeenCalledWith({ queryKey: ['member', '3', '1043'] })
        expect(setQueryData).not.toHaveBeenCalledWith(['member', '3', '1043'], expect.anything())
        expect(takeMemberSaved('1043')).toBe(true)
        expect(h.updateMember).toHaveBeenCalledTimes(1)
      } finally {
        vi.useRealTimers()
      }
    })

    // 核实期间详情缓存被别的查询写过时不拿缓存里的值下结论：写入时间只说明响应何时到达，那次读取与核实读数在服务器上的先后
    // 无法由客户端确定。两份值不一致就自动再读一次（它在两份读取都返回之后才发出），以它的读数为准。
    /** 核实 GET 扣住期间，让页面自己的详情查询后台刷新并把 refreshed 写进缓存。 */
    const refreshDuringVerify = async (h: Harness, refreshed: MemberView) => {
      await pause()
      await h.queryClient.refetchQueries({ queryKey: ['member', '3', '1043'] })
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(refreshed)
    }

    /** 冻结 Date.now 造出与快照同一毫秒的缓存写入：时间相同而写入次数变大的标记同样算「请求在途期间被写过」。 */
    const withFrozenDate = async (run: () => Promise<void>): Promise<void> => {
      vi.useFakeTimers({ toFake: ['Date'] })
      try {
        await run()
      } finally {
        vi.useRealTimers()
      }
    }
    /** 对会员 1043 的读取次数：首次载入 1 次，核实读 1 次，后台刷新与自动再读各再加 1 次。 */
    const detailReads = (h: Harness) => h.getMember.mock.calls.filter(([id]) => id === '1043').length
    /** 核实读数的次数：页面发起核实时只带会员编号，详情查询的取数还带取消信号。自动再读一次时是 2。 */
    const verifyReads = (h: Harness) => h.getMember.mock.calls.filter(([id, signal]) => id === '1043' && signal === undefined).length

    it('核实期间后台刷新写入了提交值、核实却读到了提交前的值：不直接采信缓存，自动再读一次取回提交值后视为已保存——回详情并留标记，缓存是提交值', async () => {
      const checking = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockReturnValueOnce(checking.promise).mockResolvedValue(SAVED_B)
      const h = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      await h.page.get('#member-name').setValue('林晓棠（B）')
      await save(h.page)
      expect(h.page.get('button[type="submit"]').text()).toBe('正在确认…')
      await refreshDuringVerify(h, SAVED_B)

      checking.resolve(ALICE)
      await settle()
      // 首次载入、核实读、后台刷新、自动再读各一次。
      expect(verifyReads(h)).toBe(2)
      expect(detailReads(h)).toBe(4)
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
      expect(takeMemberSaved('1043')).toBe(true)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(SAVED_B)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })

    it('核实期间后台刷新写入了第三方值，核实却读到了提交前的值：不直接采信缓存，自动再读一次取回第三方值后提示冲突并可「载入最新值」，核实读数（提交前的值）不写进缓存', async () => {
      const checking = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockReturnValueOnce(checking.promise).mockResolvedValue(OTHER)
      const h = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      await h.page.get('#member-name').setValue('林晓棠（B）')
      await save(h.page)
      await refreshDuringVerify(h, OTHER)

      checking.resolve(ALICE)
      await settle()
      expect(verifyReads(h)).toBe(2)
      expect(detailReads(h)).toBe(4)
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      const notice = h.page.get('.notice--warn')
      expect(noticeBody(h.page)).toBe(CONFLICT_MESSAGE)
      expect(notice.get('.notice__actions button').text()).toBe('载入最新值')
      expect(input(h.page, '#member-name')).toBe('林晓棠（B）')
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(OTHER)
      expect(takeMemberSaved('1043')).toBe(false)
      expect(h.updateMember).toHaveBeenCalledTimes(1)

      await notice.get('.notice__actions button').trigger('click')
      await flushPromises()
      expect(input(h.page, '#member-name')).toBe('顾清清')
      expect(input(h.page, '#member-phone')).toBe('13800000000')
      expect(h.page.find('.notice').exists()).toBe(false)
    })

    // 下面两条是「更晚写进缓存的那份其实读得更早」：PUT 提交前就发出的后台刷新响应迟到，在核实发出之后才写进缓存。
    it('核实期间后台刷新把原值写进了缓存，核实读到的是提交值：不按缓存里的原值提示「保存没有成功」，自动再读一次取回提交值后视为已保存——回详情并留标记', async () => {
      const checking = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockReturnValueOnce(checking.promise).mockResolvedValueOnce(ALICE).mockResolvedValue(SAVED_B)
      const h = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      await h.page.get('#member-name').setValue('林晓棠（B）')
      await save(h.page)
      await refreshDuringVerify(h, ALICE)

      checking.resolve(SAVED_B)
      await settle()
      expect(verifyReads(h)).toBe(2)
      expect(detailReads(h)).toBe(4)
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
      expect(takeMemberSaved('1043')).toBe(true)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(SAVED_B)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })

    it('核实期间后台刷新把保存前的值写进了缓存，核实读到的是第三方值：不按缓存里的原值提示「保存没有成功」并放开保存，自动再读一次取回第三方值后提示冲突；载入最新值后表单是第三方值', async () => {
      const checking = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockReturnValueOnce(checking.promise).mockResolvedValueOnce(ALICE).mockResolvedValue(OTHER)
      const h = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      await h.page.get('#member-name').setValue('林晓棠（B）')
      await save(h.page)
      await refreshDuringVerify(h, ALICE)

      checking.resolve(OTHER)
      await settle()
      expect(verifyReads(h)).toBe(2)
      expect(detailReads(h)).toBe(4)
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.find('.notice--err').exists()).toBe(false)
      expect(noticeBody(h.page)).toBe(CONFLICT_MESSAGE)
      expect(h.page.get('.notice__actions button').text()).toBe('载入最新值')
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(OTHER)
      expect(h.updateMember).toHaveBeenCalledTimes(1)

      await h.page.get('.notice__actions button').trigger('click')
      await flushPromises()
      expect(input(h.page, '#member-name')).toBe('顾清清')
      expect(input(h.page, '#member-phone')).toBe('13800000000')
    })

    // 与快照同一毫秒写进缓存、值又对不上：时间相同而写入次数变大，同样算「请求在途期间被写过」——自动再读一次。
    it('核实期间后台刷新在与快照相同的毫秒里写入了第三方值，核实读到的是提交前的值：不直接采信缓存，自动再读一次取回第三方值后提示冲突，核实读数不写进缓存', async () => {
      await withFrozenDate(async () => {
        const checking = deferred<MemberView>()
        const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockReturnValueOnce(checking.promise).mockResolvedValue(OTHER)
        const h = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
        await h.page.get('#member-name').setValue('林晓棠（B）')
        await save(h.page)
        await refreshDuringVerify(h, OTHER)

        checking.resolve(ALICE)
        await settle()
        expect(verifyReads(h)).toBe(2)
        expect(detailReads(h)).toBe(4)
        expect(h.router.currentRoute.value.path).toBe(EDIT)
        expect(noticeBody(h.page)).toBe(CONFLICT_MESSAGE)
        expect(h.page.get('.notice__actions button').text()).toBe('载入最新值')
        expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(OTHER)
        expect(takeMemberSaved('1043')).toBe(false)
        expect(h.updateMember).toHaveBeenCalledTimes(1)
      })
    })

    // 系统时钟回拨：快照之后的一次写入可能时间更小、次数更大。「时间变大、或时间相同而次数变大」判不出来，
    // 任一变化判得出来——两份值对不上时照常自动再读一次。
    it('核实时系统时钟回拨、详情缓存随后被写入第三方值（时间变小、次数变大）：写入标记变了且与读数对不上——自动再读一次，取回第三方值后提示冲突', async () => {
      await withFrozenDate(async () => {
        const checking = deferred<MemberView>()
        const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockReturnValueOnce(checking.promise).mockResolvedValue(OTHER)
        const h = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
        await h.page.get('#member-name').setValue('林晓棠（B）')
        await save(h.page)
        // 核实 GET 在途：把时钟拨回核实发出之前再写入第三方值——写入时间比快照小、写入次数比快照大。
        vi.setSystemTime(Date.now() - 5_000)
        h.queryClient.setQueryData(['member', '3', '1043'], OTHER)
        expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(OTHER)

        checking.resolve(ALICE)
        await settle()
        // 首次载入、核实读、自动再读各一次：旧判定把这次写入当成快照之前的值，不会读第二次。
        expect(verifyReads(h)).toBe(2)
        expect(detailReads(h)).toBe(3)
        expect(h.router.currentRoute.value.path).toBe(EDIT)
        expect(noticeBody(h.page)).toBe(CONFLICT_MESSAGE)
        expect(h.page.get('.notice__actions button').text()).toBe('载入最新值')
        expect(input(h.page, '#member-name')).toBe('林晓棠（B）')
        expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(OTHER)
        expect(takeMemberSaved('1043')).toBe(false)
        expect(h.updateMember).toHaveBeenCalledTimes(1)
      })
    })

    it('核实中确认离开（页面卸载）后核实读数才返回，期间缓存已被别的查询写过：页面已不拥有，不再读第二次，只让原会员的详情失效', async () => {
      const checking = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockReturnValueOnce(checking.promise)
      const h = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      await h.page.get('#member-name').setValue('林晓棠（B）')
      await save(h.page)
      await confirmLeaveToList(h.page, h.wrapper)
      expect(h.page.exists()).toBe(false)
      await pause()
      h.queryClient.setQueryData(['member', '3', '1043'], OTHER)
      const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')

      checking.resolve(SAVED_B)
      await settle()
      expect(verifyReads(h)).toBe(1)
      expect(detailReads(h)).toBe(2)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(OTHER)
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(invalidate).toHaveBeenCalledWith({ queryKey: ['member', '3', '1043'] })
      expect(takeMemberSaved('1043')).toBe(false)
      expect(h.wrapper.find('.notice').exists()).toBe(false)
    })

    it('核实期间缓存被写入了不是会员对象的值：没法拿它比较，退回用核实读数（取回提交值 → 视为已保存回详情），缓存只失效不覆盖', async () => {
      const checking = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockReturnValueOnce(checking.promise).mockResolvedValue(SAVED_B)
      const h = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
      await h.page.get('#member-name').setValue('林晓棠（B）')
      await save(h.page)
      await pause()
      h.queryClient.setQueryData(['member', '3', '1043'], { id: '1043' })
      invalidate.mockClear()

      checking.resolve(SAVED_B)
      await settle()
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
      expect(takeMemberSaved('1043')).toBe(true)
      expect(invalidate).toHaveBeenCalledWith({ queryKey: ['member', '3', '1043'] })
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })

    it('核实期间缓存被写入了与核实读数相同的值：先后不影响结论，不读第二次，按读数下结论（取回提交值 → 已保存）；缓存被写过，所以只失效不覆盖', async () => {
      const checking = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockReturnValueOnce(checking.promise).mockResolvedValue(SAVED_B)
      const h = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
      await h.page.get('#member-name').setValue('林晓棠（B）')
      await save(h.page)
      await refreshDuringVerify(h, SAVED_B)
      invalidate.mockClear()

      checking.resolve(SAVED_B)
      await settle()
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
      expect(takeMemberSaved('1043')).toBe(true)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(SAVED_B)
      // 失效发生在跳转之前，页面自己的详情查询有订阅者，会立刻重新取数并清掉失效标记，所以核对 invalidateQueries 的调用。
      expect(invalidate).toHaveBeenCalledWith({ queryKey: ['member', '3', '1043'] })
      // 首次载入、核实读、后台刷新、失效触发的重新取数各一次：核实只读了一次，没有第二次。
      expect(verifyReads(h)).toBe(1)
      expect(detailReads(h)).toBe(4)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })

    it('自动再读一次期间缓存又被写入了不一致的值，第二次读数（原值）与缓存（第三方值）仍对不上：不再继续读，进入「未得出结论」；点「重新确认」后取回第三方值，提示冲突并可「载入最新值」', async () => {
      const first = deferred<MemberView>()
      const second = deferred<MemberView>()
      const getMember = vi.fn()
        .mockResolvedValueOnce(ALICE)
        .mockReturnValueOnce(first.promise)
        .mockResolvedValueOnce(ALICE)
        .mockReturnValueOnce(second.promise)
        .mockResolvedValue(OTHER)
      const h = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      await h.page.get('#member-name').setValue('林晓棠（B）')
      await save(h.page)
      await refreshDuringVerify(h, ALICE)
      first.resolve(SAVED_B)
      await settle()
      // 第一次读数（提交值）与缓存（原值）先后不明：自动再读一次，期间仍是「正在确认…」。
      expect(h.page.get('button[type="submit"]').text()).toBe('正在确认…')
      expect(verifyReads(h)).toBe(2)
      expect(detailReads(h)).toBe(4)
      await refreshDuringVerify(h, OTHER)
      second.resolve(ALICE)
      await settle()
      // 第二次读数（原值）与之后写进缓存的第三方值仍对不上：既不按原值提示「保存没有成功」并放开保存，也不按第三方值提示冲突。
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(noticeBody(h.page)).toBe(UNRESOLVED_MESSAGE)
      expect(h.page.get('.notice__actions button').text()).toBe('重新确认')
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()
      expect(verifyReads(h)).toBe(2)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(OTHER)
      expect(takeMemberSaved('1043')).toBe(false)
      expect(h.updateMember).toHaveBeenCalledTimes(1)

      await h.page.get('.notice__actions button').trigger('click')
      await flushPromises()
      expect(noticeBody(h.page)).toBe(CONFLICT_MESSAGE)
      expect(h.page.get('.notice__actions button').text()).toBe('载入最新值')
      expect(h.page.get('#member-name').attributes('disabled')).toBeUndefined()
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(OTHER)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })

    it('自动再读一次取回提交值，读数在途期间缓存又被写入了第三方值：提交值是在 PUT 之后读到的，仍视为已保存——回详情并留标记；缓存里之后写入的值不覆盖，只失效', async () => {
      const first = deferred<MemberView>()
      const second = deferred<MemberView>()
      const getMember = vi.fn()
        .mockResolvedValueOnce(ALICE)
        .mockReturnValueOnce(first.promise)
        .mockResolvedValueOnce(ALICE)
        .mockReturnValueOnce(second.promise)
        .mockResolvedValue(OTHER)
      const h = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
      await h.page.get('#member-name').setValue('林晓棠（B）')
      await save(h.page)
      await refreshDuringVerify(h, ALICE)
      first.resolve(SAVED_B)
      await settle()
      expect(verifyReads(h)).toBe(2)
      await refreshDuringVerify(h, OTHER)
      invalidate.mockClear()
      // 第二次读数视为已保存时缓存里是之后写入的第三方值：只失效不写入。盯住写入调用，防止「先写入再失效」的实现蒙混过关。
      const setQueryData = vi.spyOn(h.queryClient, 'setQueryData')

      second.resolve(SAVED_B)
      await settle()
      expect(verifyReads(h)).toBe(2)
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
      expect(takeMemberSaved('1043')).toBe(true)
      expect(invalidate).toHaveBeenCalledWith({ queryKey: ['member', '3', '1043'] })
      expect(setQueryData).not.toHaveBeenCalledWith(['member', '3', '1043'], expect.anything())
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })

    it('PUT 在途时详情缓存被后台刷新写过、PUT 以网络错误结束后的核实取回提交值：以核实请求发出前记下的时间为准，核实取回的值照常写进缓存（详情不再失效）并回详情', async () => {
      const pending = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockResolvedValue(SAVED_B)
      const h = await mountEdit({ getMember, updateMember: vi.fn().mockReturnValue(pending.promise) })
      const invalidate = vi.spyOn(h.queryClient, 'invalidateQueries')
      await h.page.get('#member-name').setValue('林晓棠（B）')
      await save(h.page)
      await pause()
      await h.queryClient.refetchQueries({ queryKey: ['member', '3', '1043'] })
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(SAVED_B)
      invalidate.mockClear()

      pending.reject(networkFailure())
      await settle()
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(SAVED_B)
      expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ['member', '3', '1043'] })
      expect(takeMemberSaved('1043')).toBe(true)
    })

    // 核实中确认离开时那一步不失效缓存（还在核实）；核实请求若在跳转提交前才失败，页面会带着「未得出结论」卸载，这时补上失效。
    it('核实中点「返回详情」并确认放弃，核实请求在跳转提交前才失败：页面卸载时同样让原会员的详情与列表缓存失效（PUT 可能已经提交），不重发 PUT', async () => {
      const checking = deferred<MemberView>()
      const getMember = vi.fn().mockResolvedValueOnce(ALICE).mockReturnValueOnce(checking.promise)
      const h = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      seedList(h.queryClient)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      expect(h.page.get('button[type="submit"]').text()).toBe('正在确认…')
      const gate = holdNavigation(h.router, DETAIL)
      await h.page.get('.back').trigger('click')
      await flushPromises()
      expect(h.page.get('dialog .dialog__message').text()).toBe(SENT_LEAVE_MESSAGE)
      await h.page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
      expect(h.router.currentRoute.value.path).toBe(EDIT)

      // 跳转还扣着：核实请求这时失败，页面进入「未得出结论」（确认离开时还在核实中，那一步没有失效缓存）。
      checking.reject(networkFailure())
      await flushPromises()
      expect(h.page.exists()).toBe(true)
      expect(noticeBody(h.page)).toBe(UNRESOLVED_MESSAGE)
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(false)

      gate.release()
      await settle()
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
      expect(h.page.exists()).toBe(false)
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryState(['members', '3'])?.isInvalidated).toBe(true)
      expect(detailReads(h)).toBe(2)
      expect(takeMemberSaved('1043')).toBe(false)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })

    it('核实中确认换到另一名会员（放弃），核实请求在路由更新提交前才失败：重置表单时同样让原会员的详情与列表缓存失效，新会员的页面不带提示', async () => {
      const checking = deferred<MemberView>()
      const getMember = vi.fn()
        .mockResolvedValueOnce(ALICE)
        .mockReturnValueOnce(checking.promise)
        .mockImplementation((id: string) => Promise.resolve(id === '1044' ? BOB : ALICE))
      const h = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      seedList(h.queryClient)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      const gate = holdNavigation(h.router, EDIT_OF_BOB)
      const leaving = h.router.push(EDIT_OF_BOB)
      await flushPromises()
      expect(h.page.get('dialog .dialog__message').text()).toBe(SENT_LEAVE_MESSAGE)
      await h.page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
      expect(h.router.currentRoute.value.path).toBe(EDIT)

      // 路由更新还扣着：核实请求这时失败，页面仍拥有这次提交，进入「未得出结论」。
      checking.reject(networkFailure())
      await flushPromises()
      expect(noticeBody(h.page)).toBe(UNRESOLVED_MESSAGE)
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(false)

      gate.release()
      await leaving
      await settle()
      expect(h.router.currentRoute.value.path).toBe(EDIT_OF_BOB)
      expect(input(h.page, '#member-name')).toBe('周明远')
      expect(h.page.find('.notice').exists()).toBe(false)
      expect(h.queryClient.getQueryState(['member', '3', '1043'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryState(['members', '3'])?.isInvalidated).toBe(true)
      expect(h.queryClient.getQueryData(['member', '3', '1043'])).toEqual(ALICE)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })
  })

  describe('保存已确认但回详情没走成', () => {
    /** 表单回到「已保存、可以离开」：输入可用、保存按钮因不再脏而禁用、顶部绿条说明没能返回详情；之后点「返回详情」不再确认。 */
    const expectRestored = async (h: Harness) => {
      const { page, router } = h
      expect(router.currentRoute.value.path).toBe(EDIT)
      expect(page.exists()).toBe(true)
      // 没有竞争写入时留在页面用 PUT 的返回值回填，不需要按编号重读（getMember 只剩载入那一次）。
      expect(h.getMember).toHaveBeenCalledTimes(1)
      expect(input(page, '#member-name')).toBe('林晓棠（已更新）')
      expect(page.get('#member-name').attributes('disabled')).toBeUndefined()
      expect(page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
      expect(page.get('.notice--ok .notice__body').text()).toBe(SAVED_STAYED_MESSAGE)
      expect(page.find('.notice__actions').exists()).toBe(false)
      expect(takeMemberSaved('1043')).toBe(false)
      await page.get('.back').trigger('click')
      await flushPromises()
      expect(page.find('dialog').exists()).toBe(false)
      expect(router.currentRoute.value.path).toBe(DETAIL)
      expect(takeMemberSaved('1043')).toBe(false)
    }

    it('跳转抛错（例如详情页代码块加载失败）：清掉标记，表单恢复为可编辑并显示保存后的值，顶部绿条说明没能返回详情', async () => {
      const h = await mountEdit({ updateMember: vi.fn().mockResolvedValue(RENAMED) })
      vi.spyOn(h.router, 'push').mockRejectedValueOnce(new Error('详情页加载失败'))
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      await expectRestored(h)
    })

    it('跳转被守卫中止：同样清掉标记并恢复表单', async () => {
      const h = await mountEdit({ updateMember: vi.fn().mockResolvedValue(RENAMED) })
      const remove = h.router.beforeEach(to => to.path !== DETAIL)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      remove()
      await expectRestored(h)
    })

    it('PUT 在途时详情缓存被别的查询写过、回详情又被拦：PUT 之后按编号重读一次最新资料，重读返回前表单只读，返回后回填读回的值（不脏、可编辑）；随后只改姓名保存，发出去的联系方式是重读到的值', async () => {
      const pending = deferred<MemberView>()
      const reloading = deferred<MemberView>()
      // PUT 返回之前只发生载入（带 signal），给保存前的值；PUT 返回之后的读取——失效触发的本页重取（带 signal）
      // 与按编号重读（不带 signal）——在真实环境里都读到服务器当前值，替身一律给与重读一致的值。
      let putReturned = false
      const getMember = vi.fn((id: string, signal?: AbortSignal) => {
        if (!putReturned) return Promise.resolve(ALICE)
        return signal === undefined ? reloading.promise : Promise.resolve(OTHER)
      })
      const updateMember = vi.fn().mockReturnValueOnce(pending.promise).mockResolvedValueOnce(SAVED_C)
      const h = await mountEdit({ getMember, updateMember })
      const remove = h.router.beforeEach(to => to.path !== DETAIL)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)

      // PUT 在途：一次后台刷新把别人的修改写进详情缓存（写入时间晚于保存前记下的快照）。
      await pause()
      h.queryClient.setQueryData(['member', '3', '1043'], OTHER)
      putReturned = true
      pending.resolve(RENAMED)
      await flushPromises()
      remove()
      // 竞争写入让 PUT 的返回值既没进缓存也不能当表单原值：按编号重读（PUT 之后才发出的读取，不带 signal）。
      const reloadCalls = getMember.mock.calls.filter(([id, signal]) => id === '1043' && signal === undefined)
      expect(reloadCalls).toHaveLength(1)
      expect(getMember.mock.calls.at(-1)![0]).toBe('1043')
      expect(h.page.get('button[type="submit"]').text()).toBe('正在确认…')
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()
      expect(h.page.find('.notice--ok').exists()).toBe(false)

      reloading.resolve(OTHER)
      await settle()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(input(h.page, '#member-name')).toBe('顾清清')
      expect(input(h.page, '#member-phone')).toBe('13800000000')
      expect(h.page.get('#member-name').attributes('disabled')).toBeUndefined()
      expect(h.page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
      expect(h.page.get('.notice--ok .notice__body').text()).toBe(SAVED_STAYED_MESSAGE)

      // 只改姓名再保存：联系方式发的是重读到的值（13800000000），不是 PUT 返回值里的旧值（13900000002）。
      await h.page.get('#member-name').setValue('顾清清（C）')
      await save(h.page)
      await settle()
      expect(updateMember).toHaveBeenCalledTimes(2)
      expect(updateMember.mock.calls[1]![1]).toEqual({ name: '顾清清（C）', phone: '13800000000' })
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
    })

    it('重读在途时详情缓存又被别的查询写过、且写进去的与读数对不上：不拿读数回填，进入未取回状态（只读、保存禁用、黄条提示重读失败、不发第二次 PUT）；「重新确认」只再调 getMember，第二次重读期间没有别的写入，返回后回填读回的值并恢复可编辑', async () => {
      const pending = deferred<MemberView>()
      const reloading = deferred<MemberView>()
      // PUT 返回之前只有载入（带 signal，给保存前的值）；PUT 返回之后：按编号重读（不带 signal）扣在 reloading 上，
      // 失效触发的本页重取（带 signal）与重读读回的值一致——真实环境里两者都在 PUT 之后发出，读到同一份当前值。
      let putReturned = false
      const getMember = vi.fn((id: string, signal?: AbortSignal) => {
        if (!putReturned) return Promise.resolve(ALICE)
        return signal === undefined ? reloading.promise : Promise.resolve(OTHER)
      })
      const updateMember = vi.fn().mockReturnValueOnce(pending.promise)
      const h = await mountEdit({ getMember, updateMember })
      const remove = h.router.beforeEach(to => to.path !== DETAIL)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)

      // PUT 在途：别的查询把别人的修改写进详情缓存，保存响应没进缓存也不能当原值，按编号重读。
      await pause()
      h.queryClient.setQueryData(['member', '3', '1043'], OTHER)
      putReturned = true
      pending.resolve(RENAMED)
      await flushPromises()
      remove()
      expect(getMember.mock.calls.filter(([id, signal]) => id === '1043' && signal === undefined)).toHaveLength(1)

      // 重读在途：详情缓存又被写进一份与读数对不上的档案（写入时间晚于重读发出前记下的快照）。
      await pause()
      h.queryClient.setQueryData(['member', '3', '1043'], SAVED_B)
      reloading.resolve(OTHER)
      await settle()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
      const notice = h.page.get('.notice--warn')
      expect(noticeBody(h.page)).toBe('资料已保存，但没能取回最新资料，请稍后点“重新确认”；确认前不能再次保存。')
      expect(notice.get('.notice__actions button').text()).toBe('重新确认')
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()
      expect(h.page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
      expect(input(h.page, '#member-name')).toBe('林晓棠（已更新）')

      // 「重新确认」只再调 getMember：第二次重读期间没有别的写入，返回后回填读回的值并恢复可编辑。
      await notice.get('.notice__actions button').trigger('click')
      await settle()
      expect(getMember.mock.calls.filter(([id, signal]) => id === '1043' && signal === undefined)).toHaveLength(2)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
      expect(h.page.get('#member-name').attributes('disabled')).toBeUndefined()
      expect(input(h.page, '#member-name')).toBe('顾清清')
      expect(input(h.page, '#member-phone')).toBe('13800000000')
      expect(h.page.get('.notice--ok .notice__body').text()).toBe(SAVED_STAYED_MESSAGE)
    })

    it('重读抛网络错误：进入未取回状态——只读、保存禁用、黄条提示重读失败；「重新确认」只再调 getMember、不发 PUT，返回合法档案后恢复可编辑并回填', async () => {
      const pending = deferred<MemberView>()
      // 带 signal 的是载入与后台刷新（都给 ALICE）；不带 signal 的两次是重读（先失败，重做后成功）。
      const getMember = vi.fn((id: string, signal?: AbortSignal) =>
        signal === undefined ? Promise.reject(networkFailure()) : Promise.resolve(ALICE))
        .mockReturnValueOnce(Promise.resolve(ALICE))
      const updateMember = vi.fn().mockReturnValueOnce(pending.promise).mockResolvedValueOnce(RENAMED)
      const h = await mountEdit({ getMember, updateMember })
      const remove = h.router.beforeEach(to => to.path !== DETAIL)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      await pause()
      h.queryClient.setQueryData(['member', '3', '1043'], OTHER)
      pending.resolve(RENAMED)
      await flushPromises()
      remove()
      // 第一次不带 signal 的调用（重读）失败。
      expect(getMember.mock.calls.filter(([id, signal]) => id === '1043' && signal === undefined)).toHaveLength(1)

      await settle()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      const notice = h.page.get('.notice--warn')
      expect(noticeBody(h.page)).toBe('资料已保存，但没能取回最新资料，请稍后点“重新确认”；确认前不能再次保存。')
      expect(notice.get('.notice__actions button').text()).toBe('重新确认')
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()
      expect(h.page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
      expect(input(h.page, '#member-name')).toBe('林晓棠（已更新）')

      // 重读失败后重做：这次给合法档案。
      getMember.mockImplementation((id: string, signal?: AbortSignal) =>
        signal === undefined ? Promise.resolve(OTHER) : Promise.resolve(ALICE))
      await notice.get('.notice__actions button').trigger('click')
      await settle()
      expect(updateMember).toHaveBeenCalledTimes(1)
      expect(h.page.get('#member-name').attributes('disabled')).toBeUndefined()
      expect(input(h.page, '#member-name')).toBe('顾清清')
      expect(h.page.get('.notice--ok .notice__body').text()).toBe(SAVED_STAYED_MESSAGE)
    })

    it('重读返回的响应体不是会员对象：同样进入未取回状态（只读、黄条提示重读失败），不发第二次 PUT', async () => {
      const pending = deferred<MemberView>()
      const getMember = vi.fn((id: string, signal?: AbortSignal) =>
        signal === undefined ? Promise.resolve({ id: '1043' }) : Promise.resolve(ALICE))
      const h = await mountEdit({ getMember, updateMember: vi.fn().mockReturnValueOnce(pending.promise) })
      const remove = h.router.beforeEach(to => to.path !== DETAIL)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      await pause()
      h.queryClient.setQueryData(['member', '3', '1043'], OTHER)
      pending.resolve(RENAMED)
      await flushPromises()
      remove()
      await settle()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(noticeBody(h.page)).toBe('资料已保存，但没能取回最新资料，请稍后点“重新确认”；确认前不能再次保存。')
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()
      expect(h.page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
      expect(h.updateMember).toHaveBeenCalledTimes(1)
    })

    // 换会员的确认（路由更新守卫）还没回答时保存成功：这次回详情会取代它，确认要先收掉，对话框不能留到回详情之后。
    it('换会员的确认还没回答时保存成功：确认按「继续修改」收掉（换会员的导航中止、对话框关闭），再自动回详情', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ getMember: getMemberById(), updateMember: vi.fn().mockReturnValue(pending.promise) })
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      const switching = h.router.push(EDIT_OF_BOB)
      await flushPromises()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.get('dialog .dialog__message').text()).toBe(SENT_LEAVE_MESSAGE)

      pending.resolve(RENAMED)
      await switching
      await settle()
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
      expect(h.page.exists()).toBe(false)
      expect(h.wrapper.find('dialog').exists()).toBe(false)
      expect(takeMemberSaved('1043')).toBe(true)
    })

    it('换会员的确认还没回答时保存成功，回详情被守卫中止：确认同样先收掉，恢复表单后没有残留的对话框，它的「放弃」不会再触发一次换会员', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ getMember: getMemberById(), updateMember: vi.fn().mockReturnValue(pending.promise) })
      const remove = h.router.beforeEach(to => to.path !== DETAIL)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      const switching = h.router.push(EDIT_OF_BOB)
      await flushPromises()
      expect(h.page.get('dialog .dialog__message').text()).toBe(SENT_LEAVE_MESSAGE)

      pending.resolve(RENAMED)
      await settle()
      remove()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.find('dialog').exists()).toBe(false)
      // 换会员的导航已被收掉（以中止结束），不会一直挂着；此时再点它的「放弃」也无从点起。
      await switching
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      await expectRestored(h)
    })
  })

  describe('保存中确认「放弃」离开（已确认的离开）', () => {
    /** 开始一次保存后点侧栏链接发起去会员列表的导航，并在离开确认里选「放弃」；返回列表导航的 promise 与扣住它的闸。 */
    const confirmDeparture = async (h: Harness) => {
      const listing = h.wrapper.find('nav a').trigger('click')
      await flushPromises()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      await h.page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
      return listing
    }

    /**
     * 发起去首页 `/` 的导航（测试路由表里没有指向它的链接，直接调用 push，改向或抛错导致的 rejection 自己吞掉），
     * 并在离开确认里选「放弃」；全局守卫随后会把这次导航改向到会员列表。返回的 going 是这次导航的 promise：
     * 不能直接 return 它（async 函数会把它展平，await 本助手就等于等导航结束，而改向闸还没放行，会把自己锁死），
     * 包在对象里返回。
     */
    const departHome = async (h: Harness) => {
      const going = h.router.push('/').catch(() => {})
      await flushPromises()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      await h.page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
      return { going }
    }

    it('PUT 成功后不再发起回详情去取代它：没有以详情路径调用 push，表单显示保存后的值、不脏、输入只读，绿条是「资料已保存。」；列表页加载完成后页面随导航卸载', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ updateMember: vi.fn().mockReturnValue(pending.promise) })
      const push = vi.spyOn(h.router, 'push')
      const held = holdNavigation(h.router, LIST)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      expect(h.updateMember).toHaveBeenCalledTimes(1)
      const listing = await confirmDeparture(h)
      // 已确认的离开在导航结束前把表单锁成只读（dirty 仍在：保存还没确认）。
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()
      expect(h.page.get('button[type="submit"]').attributes('disabled')).toBeDefined()

      pending.resolve(RENAMED)
      await flushPromises()
      // 保存已确认：不发起新的跳转，页面留在原地等列表页加载。
      expect(push).not.toHaveBeenCalledWith(DETAIL)
      expect(push).not.toHaveBeenCalledWith(expect.stringContaining(DETAIL))
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(input(h.page, '#member-name')).toBe('林晓棠（已更新）')
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()
      expect(h.page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
      expect(h.page.get('.notice--ok .notice__body').text()).toBe('资料已保存。')
      expect(takeMemberSaved('1043')).toBe(false)

      held.release()
      await listing
      await settle()
      expect(h.router.currentRoute.value.path).toBe(LIST)
      expect(h.page.exists()).toBe(false)
    })

    it('已确认的导航失败（列表页代码块加载失败）：页面留下，绿条换成「没能返回详情页」的措辞，输入恢复可编辑、不脏；再改姓名保存一次会自动回详情', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ updateMember: vi.fn().mockReturnValueOnce(pending.promise).mockResolvedValue(SAVED_C) })
      const gate = gateNavigation(h.router, LIST)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      const listing = await confirmDeparture(h)
      pending.resolve(RENAMED)
      await flushPromises()
      expect(h.page.get('.notice--ok .notice__body').text()).toBe('资料已保存。')
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()

      gate.settle(false)
      await listing
      await settle()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.exists()).toBe(true)
      expect(h.page.get('.notice--ok .notice__body').text()).toBe(SAVED_STAYED_MESSAGE)
      expect(h.page.get('#member-name').attributes('disabled')).toBeUndefined()
      expect(h.page.get('button[type="submit"]').attributes('disabled')).toBeDefined()

      await h.page.get('#member-name').setValue('林晓棠（C）')
      await save(h.page)
      await settle()
      expect(h.updateMember).toHaveBeenCalledTimes(2)
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
      expect(h.page.exists()).toBe(false)
      expect(takeMemberSaved('1043')).toBe(true)
    })

    it('已确认的离开对应的导航抛错（守卫抛出异常，相当于目标页代码块加载失败）：页面留下，只读解除、绿条换成没能返回详情页的措辞；再改姓名保存会自动回详情', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ updateMember: vi.fn().mockReturnValueOnce(pending.promise).mockResolvedValue(SAVED_C) })
      const crash = crashNavigation(h.router, LIST)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      const listing = await confirmDeparture(h)
      pending.resolve(RENAMED)
      await flushPromises()
      expect(h.page.get('.notice--ok .notice__body').text()).toBe('资料已保存。')
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()

      crash.fail(new Error('列表页代码块加载失败'))
      await listing
      await settle()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.exists()).toBe(true)
      expect(h.page.get('.notice--ok .notice__body').text()).toBe(SAVED_STAYED_MESSAGE)
      expect(h.page.get('#member-name').attributes('disabled')).toBeUndefined()
      expect(h.page.get('button[type="submit"]').attributes('disabled')).toBeDefined()

      await h.page.get('#member-name').setValue('林晓棠（C）')
      await save(h.page)
      await settle()
      expect(h.updateMember).toHaveBeenCalledTimes(2)
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
      expect(h.page.exists()).toBe(false)
      expect(takeMemberSaved('1043')).toBe(true)
    })

    it('PUT 被明确拒绝（422）：错误照常显示，但导航结束前输入保持只读、保存按钮禁用；导航失败结束后恢复可编辑、错误仍在，可以改完再保存', async () => {
      const pending = deferred<never>()
      const h = await mountEdit({ updateMember: vi.fn().mockReturnValueOnce(pending.promise as Promise<never>).mockResolvedValue(RENAMED) })
      const gate = gateNavigation(h.router, LIST)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      const listing = await confirmDeparture(h)

      pending.reject(failure(422, '请求字段格式不正确', 'continue', { errorType: 'RequestValidationError', fields: ['name'] }))
      await flushPromises()
      // 已确认的离开没结束：拒绝只显示错误，表单仍只读。
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()
      expect(h.page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
      expect(h.page.get("#member-name-error").text()).toBe("请求字段格式不正确")
      expect(h.page.get('button[type="submit"]').text()).toBe('保存修改')

      gate.settle(false)
      await listing
      await settle()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.exists()).toBe(true)
      expect(h.page.get('#member-name').attributes('disabled')).toBeUndefined()
      expect(h.page.get("#member-name-error").text()).toBe("请求字段格式不正确")

      await h.page.get('#member-name').setValue('林晓棠二')
      await save(h.page)
      await settle()
      expect(h.updateMember).toHaveBeenCalledTimes(2)
      expect(h.router.currentRoute.value.path).toBe(DETAIL)
    })

    it('已确认的离开还没结束时，别的导航失败不误清这次离开：表单保持只读，直到这次导航自己结束', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ updateMember: vi.fn().mockReturnValueOnce(pending.promise).mockResolvedValue(RENAMED) })
      const gate = gateNavigation(h.router, LIST)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      const listing = await confirmDeparture(h)

      pending.resolve(RENAMED)
      await flushPromises()
      // 已确认的离开挂着、表单已保存不脏：一次别的导航失败（去管理页被全局 beforeEach 中止）不能误清它。
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()
      const removeGuard = h.router.beforeEach(() => false)
      await h.router.push('/admin/members')
      await flushPromises()
      removeGuard()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()
      expect(h.page.get('.notice--ok .notice__body').text()).toBe('资料已保存。')

      gate.settle(false)
      await listing
      await settle()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.get('#member-name').attributes('disabled')).toBeUndefined()
      expect(input(h.page, '#member-name')).toBe('林晓棠（已更新）')
      expect(h.page.get('.notice--ok .notice__body').text()).toBe(SAVED_STAYED_MESSAGE)
    })

    it('确认去列表后马上点「返回详情」并选「继续修改」：旧的被取代的那次失败上报后不误留只读——最新一次是「继续修改」，表单恢复可编辑且草稿不动', async () => {
      const h = await mountEdit()
      const held = holdNavigation(h.router, LIST)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      const listing = await confirmDeparture(h)
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()

      const back = h.page.get('.back').trigger('click')
      await flushPromises()
      // 新的离开请求把旧的按「继续修改」收掉：对话框换成了对这次「返回详情」的确认。
      await h.page.get('dialog').findAll('button').find(button => button.text() === '继续修改')!.trigger('click')
      await back
      await flushPromises()
      // 被取代的旧导航失败已上报（或随后上报），都不能让表单误留只读或误清状态：最新一次选择了留下。
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.get('#member-name').attributes('disabled')).toBeUndefined()
      expect(input(h.page, '#member-name')).toBe('林晓棠（已更新）')
      expect(h.page.find('.notice').exists()).toBe(false)

      held.release()
      await listing
      await settle()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
    })

    it('确认去列表两次（两次都还没结束）：较早那次被取代后上报失败，不解除最新一次的只读；最新这次自己以中止结束后才恢复可编辑', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ updateMember: vi.fn().mockReturnValueOnce(pending.promise).mockResolvedValue(RENAMED) })
      const gates = gateNavigations(h.router, LIST, 2)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      const first = await confirmDeparture(h)
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()

      // 列表页还没加载完，用户又点了一次「会员资料」：离开确认重新弹出，第二次也选「放弃」，最新一次的确认取代较早那次。
      const second = await confirmDeparture(h)
      pending.resolve(RENAMED)
      await flushPromises()
      expect(h.page.get('.notice--ok .notice__body').text()).toBe('资料已保存。')

      // 较早那次的导航以「被取代」失败上报：目标路径与最新一次相同，也不能误清最新一次的确认，表单保持只读。
      gates.settle(0, true)
      await first
      await settle()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()
      expect(h.page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
      expect(h.page.get('.notice--ok .notice__body').text()).toBe('资料已保存。')

      // 最新这次自己以中止结束：这才解除只读，绿条换成「没能返回详情页」的措辞。
      gates.settle(1, false)
      await second
      await settle()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.exists()).toBe(true)
      expect(h.page.get('#member-name').attributes('disabled')).toBeUndefined()
      expect(h.page.get('.notice--ok .notice__body').text()).toBe(SAVED_STAYED_MESSAGE)
      expect(input(h.page, '#member-name')).toBe('林晓棠（已更新）')
    })

    it('确认去列表两次（两次都还没结束）：较早那次被取代后的失败上报不清状态，最新这次放行成功，页面随导航卸载', async () => {
      // 标记只存在模块内存里、不随用例清掉：先读掉此前用例留下的（若有），让结尾的断言只看本用例。
      takeMemberSaved('1043')
      const pending = deferred<MemberView>()
      const h = await mountEdit({ updateMember: vi.fn().mockReturnValueOnce(pending.promise) })
      const gates = gateNavigations(h.router, LIST, 2)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      const first = await confirmDeparture(h)
      const second = await confirmDeparture(h)
      pending.resolve(RENAMED)
      await flushPromises()
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()

      gates.settle(0, true)
      await first
      await settle()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()

      gates.settle(1, true)
      await second
      await settle()
      expect(h.router.currentRoute.value.path).toBe(LIST)
      expect(h.page.exists()).toBe(false)
      expect(takeMemberSaved('1043')).toBe(false)
    })

    it('已确认的离开被全局守卫改向、保存已返回：改向后的导航抛错时凭 redirectedFrom 认出这次离开（onError），页面留下、只读解除、绿条换成没能返回详情页的措辞', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ updateMember: vi.fn().mockReturnValue(pending.promise) })
      const homeRedirect = redirectHome(h)
      const crash = crashNavigation(h.router, LIST)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      const { going } = await departHome(h)

      // 保存先返回：表单已是保存后的值、不再脏（输入仍只读——已确认的离开还没结束），绿条「资料已保存。」。
      pending.resolve(RENAMED)
      await flushPromises()
      expect(input(h.page, '#member-name')).toBe('林晓棠（已更新）')
      expect(h.page.get('.notice--ok .notice__body').text()).toBe('资料已保存。')
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()

      // 放行改向：改向后的导航重新跑离开守卫（表单干净直接放行），到列表页之前抛错。
      homeRedirect.release()
      await flushPromises()
      crash.fail(new Error('列表页代码块加载失败'))
      await going
      await settle()
      homeRedirect.remove()
      crash.remove()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.exists()).toBe(true)
      expect(h.page.get('#member-name').attributes('disabled')).toBeUndefined()
      expect(h.page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
      expect(h.page.get('.notice--ok .notice__body').text()).toBe(SAVED_STAYED_MESSAGE)
    })

    it('已确认的离开被全局守卫改向、保存已返回：改向后的导航以中止结束时凭 redirectedFrom 认出这次离开（afterEach），页面留下、只读解除、绿条换措辞', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ updateMember: vi.fn().mockReturnValue(pending.promise) })
      const homeRedirect = redirectHome(h)
      const gate = gateNavigation(h.router, LIST)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      const { going } = await departHome(h)
      pending.resolve(RENAMED)
      await flushPromises()
      expect(h.page.get('.notice--ok .notice__body').text()).toBe('资料已保存。')

      homeRedirect.release()
      await settle()
      // 改向后的导航（离开守卫对干净的表单直接放行）被扣在路由提交之前，期间输入保持只读。
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()

      gate.settle(false)
      await going
      await settle()
      homeRedirect.remove()
      gate.remove()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.exists()).toBe(true)
      expect(h.page.get('#member-name').attributes('disabled')).toBeUndefined()
      expect(h.page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
      expect(h.page.get('.notice--ok .notice__body').text()).toBe(SAVED_STAYED_MESSAGE)
    })

    it('已确认的离开被全局守卫改向、保存还没返回：离开守卫沿用这次确认不问第二遍，导航以中止结束后只读解除', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ updateMember: vi.fn().mockReturnValue(pending.promise) })
      const homeRedirect = redirectHome(h)
      const gate = gateNavigation(h.router, LIST)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      const { going } = await departHome(h)

      // 保存仍在途时放行改向：改向后的导航重新跑离开守卫，用户已确认过这次离开，不再弹出第二个确认框。
      homeRedirect.release()
      await settle()
      expect(h.page.find('dialog').exists()).toBe(false)
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      // 这次导航被扣在路由提交之前，期间输入保持只读。
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()

      // 保存返回：页面留在原地等这次导航结束，不发起回详情去取代它。
      pending.resolve(RENAMED)
      await flushPromises()
      expect(h.page.get('.notice--ok .notice__body').text()).toBe('资料已保存。')
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()

      gate.settle(false)
      await going
      await settle()
      homeRedirect.remove()
      gate.remove()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.exists()).toBe(true)
      expect(h.page.get('#member-name').attributes('disabled')).toBeUndefined()
      expect(h.page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
      expect(h.page.get('.notice--ok .notice__body').text()).toBe(SAVED_STAYED_MESSAGE)
    })

    it('已确认的离开被全局守卫改向后放行成功：页面随改向后的导航卸载，路由落在改向目标（会员列表）', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ updateMember: vi.fn().mockReturnValue(pending.promise) })
      const homeRedirect = redirectHome(h)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      const { going } = await departHome(h)
      pending.resolve(RENAMED)
      await flushPromises()
      expect(h.page.get('.notice--ok .notice__body').text()).toBe('资料已保存。')

      homeRedirect.release()
      await going
      await settle()
      homeRedirect.remove()
      expect(h.router.currentRoute.value.path).toBe(LIST)
      expect(h.page.exists()).toBe(false)
    })

    it('已确认的离开被全局守卫连续改向两次、保存还没返回：改向链上每一跳都沿用这次确认，不弹第二个确认框，保存返回后随导航卸载、路由落在链尾（会员列表）', async () => {
      const pending = deferred<MemberView>()
      const h = await mountEdit({ updateMember: vi.fn().mockReturnValue(pending.promise) })
      const homeRedirect = redirectTwice(h)
      const gate = gateNavigation(h.router, LIST)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      const { going } = await departHome(h)

      // 保存仍在途时放行改向：第一跳的导航重新跑离开守卫，沿用已确认的离开，不弹出第二个确认框。
      homeRedirect.release()
      await settle()
      expect(h.page.find('dialog').exists()).toBe(false)
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      // 改向链还没走完（链尾的导航仍被扣在 beforeResolve），期间输入保持只读。
      expect(h.page.get('#member-name').attributes('disabled')).toBeDefined()

      // 保存返回：页面留在原地等导航结束，不发起回详情去取代它。
      pending.resolve(RENAMED)
      await flushPromises()
      expect(h.page.get('.notice--ok .notice__body').text()).toBe('资料已保存。')
      expect(h.page.find('dialog').exists()).toBe(false)

      gate.settle(true)
      await going
      await settle()
      homeRedirect.remove()
      gate.remove()
      expect(h.router.currentRoute.value.path).toBe(LIST)
      expect(h.page.exists()).toBe(false)
    })
  })

  describe('权限', () => {
    it('会员角色（accountId 7、memberId 12）访问 /front/members/12/edit：路由守卫转到 /forbidden，不挂载页面，getMember 不被调用', async () => {
      const { wrapper, router, getMember } = await mountGuarded('member', '/front/members/12/edit')
      expect(router.currentRoute.value.name).toBe('forbidden')
      expect(wrapper.text()).toContain('无权访问')
      expect(wrapper.find('form').exists()).toBe(false)
      expect(getMember).not.toHaveBeenCalled()
    })

    it('教练角色访问 /front/members/1043/edit：同样转到 /forbidden', async () => {
      const { wrapper, router, getMember } = await mountGuarded('coach', EDIT)
      expect(router.currentRoute.value.name).toBe('forbidden')
      expect(wrapper.text()).toContain('无权访问')
      expect(wrapper.find('form').exists()).toBe(false)
      expect(getMember).not.toHaveBeenCalled()
    })

    it('管理员进详情再点「修改资料」：正常挂载并回填原值；404 时返回入口指向 /admin/members', async () => {
      const { wrapper, router, getMember } = await mountGuarded('admin', '/front/members/1043')
      expect(getMember).toHaveBeenCalledWith('1043', expect.any(AbortSignal))
      await wrapper.get('.btn-primary').trigger('click')
      await settle()
      expect(router.currentRoute.value.path).toBe(EDIT)
      expect(input(wrapper, '#member-name')).toBe('林晓棠')
      expect(input(wrapper, '#member-phone')).toBe('13900000002')
      // 顶部「返回详情」对管理员也回这条详情路径，与详情页的「修改资料」入口对称。
      expect(wrapper.get('.back').attributes('href')).toBe('/front/members/1043')

      const missing = await mountEdit({ actor: ADMIN, getMember: vi.fn().mockRejectedValue(failure(404, '会员档案不存在')) })
      expect(missing.wrapper.get('[role="alert"] a').attributes('href')).toBe('/admin/members')
    })

    it('/profile 渲染的详情页没有「修改资料」链接（沿用 member-detail-page.test.ts 的断言，这里只确认编辑路径不被会员路由声明）', async () => {
      const edit = memberRoutes.find(route => route.path === EDIT_PATH)
      expect(edit?.roles).toEqual(['receptionist', 'admin'])
      expect(edit?.navigation).toBe(false)
      expect(edit?.page).toBeDefined()
      expect(memberRoutes.find(route => route.path === '/profile')?.roles).toEqual(['member'])

      const { wrapper } = await mountGuarded('member', '/profile', vi.fn().mockResolvedValue({ ...ALICE, id: '12' }))
      expect(wrapper.find('.btn-primary').exists()).toBe(false)
      expect(wrapper.find('a[href$="/edit"]').exists()).toBe(false)
    })
  })

  describe('导航与返回', () => {
    it('顶部「返回详情」链接的 href 为 /front/members/1043，文字为「返回详情」', async () => {
      const { page } = await mountEdit()
      const back = page.get('.back')
      expect(back.text()).toBe('返回详情')
      expect(back.attributes('href')).toBe('/front/members/1043')
    })

    it('未修改时点「返回详情」：直接到 /front/members/1043，不出现对话框', async () => {
      const { page, wrapper, router } = await mountEdit()
      await page.get('.back').trigger('click')
      await flushPromises()
      expect(wrapper.find('dialog').exists()).toBe(false)
      expect(router.currentRoute.value.path).toBe('/front/members/1043')
    })

    it('改了姓名后点「返回详情」：弹出对话框，标题「放弃已修改的内容？」、正文「返回后这次修改不会保存。」，有「继续修改」（主按钮）与「放弃」；点「继续修改」留在 /front/members/1043/edit，输入框仍是改过的值', async () => {
      const { page, router } = await mountEdit()
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await page.get('.back').trigger('click')
      await flushPromises()
      const dialog = page.get('dialog')
      expect(dialog.attributes('open')).toBeDefined()
      expect(dialog.get('.dialog__title').text()).toBe('放弃已修改的内容？')
      expect(dialog.get('.dialog__message').text()).toBe('返回后这次修改不会保存。')
      const buttons = dialog.findAll('button')
      expect(buttons.map(button => button.text())).toEqual(['继续修改', '放弃'])
      expect(buttons[0]!.classes()).toContain('btn-primary')
      expect(buttons[1]!.classes()).toContain('btn-danger')

      await buttons[0]!.trigger('click')
      await flushPromises()
      expect(router.currentRoute.value.path).toBe(EDIT)
      expect(page.find('dialog').exists()).toBe(false)
      expect(input(page, '#member-name')).toBe('林晓棠（已更新）')
    })

    it('同一对话框点「放弃」：路由到 /front/members/1043，updateMember 不被调用', async () => {
      const { page, router, updateMember } = await mountEdit()
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await page.get('.back').trigger('click')
      await flushPromises()
      await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
      expect(router.currentRoute.value.path).toBe('/front/members/1043')
      expect(updateMember).not.toHaveBeenCalled()
    })

    it('有未保存修改时 router.back()（浏览器后退）：同样弹对话框，「继续修改」后路由不变', async () => {
      const { page, router } = await mountEdit({ trail: ['/front/members/1043'] })
      expect(router.currentRoute.value.path).toBe(EDIT)
      await page.get('#member-name').setValue('林晓棠（已更新）')
      router.back()
      await flushPromises()
      const dialog = page.get('dialog')
      expect(dialog.attributes('open')).toBeDefined()
      await dialog.findAll('button').find(button => button.text() === '继续修改')!.trigger('click')
      await flushPromises()
      expect(router.currentRoute.value.path).toBe(EDIT)
      expect(page.find('dialog').exists()).toBe(false)
      expect(input(page, '#member-name')).toBe('林晓棠（已更新）')
    })

    it('保存中（PUT 未返回）点「返回详情」：对话框正文改为「这次修改已经发出，返回后页面不再跟进保存结果。」（不再承诺不会保存）；「继续修改」留在页面，PUT 返回后照常回详情', async () => {
      const pending = deferred<MemberView>()
      const { page, router } = await mountEdit({ updateMember: vi.fn().mockReturnValue(pending.promise) })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      await page.get('.back').trigger('click')
      await flushPromises()
      const dialog = page.get('dialog')
      expect(dialog.get('.dialog__title').text()).toBe('放弃已修改的内容？')
      expect(dialog.get('.dialog__message').text()).toBe(SENT_LEAVE_MESSAGE)
      await dialog.findAll('button').find(button => button.text() === '继续修改')!.trigger('click')
      await flushPromises()
      expect(router.currentRoute.value.path).toBe(EDIT)
      pending.resolve(RENAMED)
      await flushPromises()
      expect(router.currentRoute.value.path).toBe(DETAIL)
      takeMemberSaved('1043')
    })

    it('核实中、核实未得出结论时离开确认同样用「已发出」的正文；核实得出「保存没有成功」后回到草稿的正文「返回后这次修改不会保存。」', async () => {
      const checking = deferred<MemberView>()
      const getMember = vi.fn()
        .mockResolvedValueOnce(ALICE)
        .mockReturnValueOnce(checking.promise)
        .mockResolvedValueOnce(ALICE)
      const { page, router } = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      const dialogMessage = () => page.get('dialog .dialog__message').text()
      const stay = async () => {
        await page.get('dialog').findAll('button').find(button => button.text() === '继续修改')!.trigger('click')
        await flushPromises()
        expect(router.currentRoute.value.path).toBe(EDIT)
      }
      // 核实中。
      await page.get('.back').trigger('click')
      await flushPromises()
      expect(dialogMessage()).toBe(SENT_LEAVE_MESSAGE)
      await stay()
      // 核实失败，未得出结论。
      checking.reject(networkFailure())
      await flushPromises()
      expect(noticeBody(page)).toBe(UNRESOLVED_MESSAGE)
      await page.get('.back').trigger('click')
      await flushPromises()
      expect(dialogMessage()).toBe(SENT_LEAVE_MESSAGE)
      await stay()
      // 重新确认取回原值：得出「保存没有成功」，之后的离开确认回到草稿的正文。
      await page.get('.notice__actions button').trigger('click')
      await flushPromises()
      expect(noticeBody(page)).toBe('保存没有成功，修改过的内容还在，改好后请再保存。')
      await page.get('.back').trigger('click')
      await flushPromises()
      expect(dialogMessage()).toBe('返回后这次修改不会保存。')
      await stay()
    })

    it('核实未得出结论时即使表单被后台刷新回填成最新值（不再脏），离开仍先确认，正文用「已发出」版本', async () => {
      const getMember = vi.fn()
        .mockResolvedValueOnce(ALICE)
        .mockRejectedValueOnce(networkFailure())
        .mockResolvedValueOnce(OTHER)
      const { page, router, queryClient } = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(noticeBody(page)).toBe(UNRESOLVED_MESSAGE)
      // 未得出结论态输入只读；这里直接改输入框模拟草稿已被改回原值（不再脏），之后数据过期的后台刷新回填服务器上的值。
      const nameInput = page.get('#member-name').element as HTMLInputElement
      nameInput.value = '林晓棠'
      nameInput.dispatchEvent(new Event('input', { bubbles: true }))
      await flushPromises()
      await queryClient.refetchQueries({ queryKey: ['member', '3', '1043'] })
      await flushPromises()
      expect(input(page, '#member-name')).toBe('顾清清')
      await page.get('.back').trigger('click')
      await flushPromises()
      expect(page.get('dialog .dialog__message').text()).toBe(SENT_LEAVE_MESSAGE)
      await page.get('dialog').findAll('button').find(button => button.text() === '继续修改')!.trigger('click')
      await flushPromises()
      expect(router.currentRoute.value.path).toBe(EDIT)
    })

    it('全局跳转不弹离开确认：有未保存修改时 router.push 到 login / unavailable 直接放行', async () => {
      for (const name of ['login', 'unavailable']) {
        const { page, wrapper, router } = await mountEdit()
        await page.get('#member-name').setValue('林晓棠（已更新）')
        await router.push({ name })
        await flushPromises()
        expect(router.currentRoute.value.name, name).toBe(name)
        expect(wrapper.find('dialog').exists(), name).toBe(false)
        expect(page.exists(), name).toBe(false)
      }
    })

    it('点侧栏「会员资料」离开且有未保存修改：同样弹对话框', async () => {
      const { page, wrapper, router } = await mountEdit()
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await wrapper.get('nav a').trigger('click')
      await flushPromises()
      expect(wrapper.get('dialog').attributes('open')).toBeDefined()
      await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
      expect(router.currentRoute.value.path).toBe('/front/members')
    })

    it('有未保存修改时路由换到另一名会员的修改页（同一条路由记录、页面实例复用）：先弹确认，「继续修改」留在原页且草稿不动；「放弃」后表单重置并回填新会员，全程不发 PUT', async () => {
      const h = await mountEdit({ getMember: getMemberById() })
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      const staying = h.router.push(EDIT_OF_BOB)
      await flushPromises()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.get('dialog .dialog__title').text()).toBe('放弃已修改的内容？')
      expect(h.page.get('dialog .dialog__message').text()).toBe('返回后这次修改不会保存。')
      await h.page.get('dialog').findAll('button').find(button => button.text() === '继续修改')!.trigger('click')
      await staying
      await flushPromises()
      expect(h.router.currentRoute.value.path).toBe(EDIT)
      expect(h.page.find('dialog').exists()).toBe(false)
      expect(input(h.page, '#member-name')).toBe('林晓棠（已更新）')
      expect(h.getMember).toHaveBeenCalledTimes(1)

      await switchMember(h, '放弃')
      expect(h.router.currentRoute.value.path).toBe(EDIT_OF_BOB)
      expect(h.page.find('dialog').exists()).toBe(false)
      expect(input(h.page, '#member-name')).toBe('周明远')
      expect(input(h.page, '#member-phone')).toBe('13705903406')
      expect(h.page.get('.form__context .plate').text()).toBe('1044')
      expect(h.page.get('.form__context').text()).toContain('周明远')
      expect(h.page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
      expect(h.page.get('.back').attributes('href')).toBe('/front/members/1044')
      expect(h.updateMember).not.toHaveBeenCalled()
    })

    it('未修改时路由换到另一名会员的修改页：不弹确认，表单直接重置并回填新会员', async () => {
      const h = await mountEdit({ getMember: getMemberById() })
      await h.router.push(EDIT_OF_BOB)
      await flushPromises()
      expect(h.page.find('dialog').exists()).toBe(false)
      expect(h.router.currentRoute.value.path).toBe(EDIT_OF_BOB)
      expect(input(h.page, '#member-name')).toBe('周明远')
      expect(h.page.get('.form__context .plate').text()).toBe('1044')
      expect(h.getMember).toHaveBeenCalledWith('1044', expect.any(AbortSignal))
    })

    it('回详情的跳转还没完成时换到另一名会员：保存已确认，直接放行并重置表单；跳转随后失败，新会员的草稿仍要离开确认', async () => {
      const jumping = deferred<void>()
      const h = await mountEdit({ getMember: getMemberById(), updateMember: vi.fn().mockResolvedValue(RENAMED) })
      vi.spyOn(h.router, 'push').mockImplementationOnce(() => jumping.promise)
      await h.page.get('#member-name').setValue('林晓棠（已更新）')
      await save(h.page)
      expect(h.router.currentRoute.value.path).toBe(EDIT)

      const switching = h.router.push(EDIT_OF_BOB)
      await flushPromises()
      expect(h.router.currentRoute.value.path).toBe(EDIT_OF_BOB)
      expect(h.page.find('dialog').exists()).toBe(false)
      await switching
      expect(input(h.page, '#member-name')).toBe('周明远')

      jumping.reject(new Error('详情页加载失败'))
      await flushPromises()
      expect(h.router.currentRoute.value.path).toBe(EDIT_OF_BOB)
      expect(h.page.find('.notice').exists()).toBe(false)
      expect(takeMemberSaved('1043')).toBe(false)

      await h.page.get('#member-name').setValue('周明远（已更新）')
      await h.page.get('.back').trigger('click')
      await flushPromises()
      expect(h.page.get('dialog .dialog__message').text()).toBe('返回后这次修改不会保存。')
    })

    it('新会员的资料已在缓存里且仍新鲜（沿用应用的全局 staleTime）：换过去直接回填，不出现空白表单，也不再发请求', async () => {
      // 与应用一致：全局 staleTime 30 秒，30 秒内看过详情的会员再进修改页不发请求。
      const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 30_000 } } })
      queryClient.setQueryData(['member', '3', '1044'], BOB)
      const h = await mountEdit({ queryClient, getMember: getMemberById() })
      await h.router.push(EDIT_OF_BOB)
      await flushPromises()
      expect(input(h.page, '#member-name')).toBe('周明远')
      expect(h.page.get('.form__context .plate').text()).toBe('1044')
      expect(h.page.find('form').exists()).toBe(true)
      expect(h.getMember).toHaveBeenCalledTimes(1)
    })
  })

  describe('刷新与关闭标签页（beforeunload）', () => {
    it('表单脏时刷新或关闭标签页被拦：派发可取消的 beforeunload 后 defaultPrevented 为真', async () => {
      const { page } = await mountEdit()
      await page.get('#member-name').setValue('林晓棠（已更新）')
      expect(fireBeforeUnload().defaultPrevented).toBe(true)
    })

    it('表单干净且空闲时不拦；点「返回详情」离开页面后再派发也不拦（监听随卸载移除）', async () => {
      const { page, router } = await mountEdit()
      expect(fireBeforeUnload().defaultPrevented).toBe(false)
      await page.get('.back').trigger('click')
      await flushPromises()
      expect(router.currentRoute.value.path).toBe(DETAIL)
      expect(fireBeforeUnload().defaultPrevented).toBe(false)
    })

    it('保存在途（PUT 未返回）刷新或关闭标签页被拦', async () => {
      const pending = deferred<MemberView>()
      const { page } = await mountEdit({ updateMember: vi.fn().mockReturnValue(pending.promise) })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(fireBeforeUnload().defaultPrevented).toBe(true)
      pending.resolve(RENAMED)
      await flushPromises()
      takeMemberSaved('1043')
    })

    it('核实未得出结论时刷新或关闭标签页被拦', async () => {
      const getMember = vi.fn()
        .mockResolvedValueOnce(ALICE)
        .mockRejectedValueOnce(networkFailure())
      const { page } = await mountEdit({ getMember, updateMember: vi.fn().mockRejectedValue(networkFailure()) })
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await save(page)
      expect(noticeBody(page)).toBe(UNRESOLVED_MESSAGE)
      expect(fireBeforeUnload().defaultPrevented).toBe(true)
    })

    it('用户已在离开确认里选「放弃」（导航在途）时不拦', async () => {
      const { page, router } = await mountEdit()
      const hold = holdNavigation(router, DETAIL)
      await page.get('#member-name').setValue('林晓棠（已更新）')
      await page.get('.back').trigger('click')
      await flushPromises()
      await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
      // 已确认的离开在途（导航扣在 beforeResolve，页面还没卸载）：刷新与关闭不再拦。
      expect(fireBeforeUnload().defaultPrevented).toBe(false)
      hold.release()
      await flushPromises()
      expect(router.currentRoute.value.path).toBe(DETAIL)
      hold.remove()
    })
  })
})
