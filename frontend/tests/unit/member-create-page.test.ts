import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref, type Component } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createPinia } from 'pinia'
import MemberCreatePage from '../../src/features/members/pages/MemberCreatePage.vue'
import { appContextKey } from '../../src/app/context'
import { pendingSpecs } from '../../src/app/pendingOperations'
import { createPendingCommandsStore, pendingKey, type PendingCommand, type PendingCommandsStore } from '../../src/shared/pendingCommands'
import { memberApiKey, type MemberApi, type MemberInput, type MemberView } from '../../src/features/members/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor } from '../../src/shared/api/types'

// jsdom 没有实现 <dialog> 的 showModal / close：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件，和浏览器一致。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
})

const CREATED = '2026-11-30T12:00:00Z'
const RECEPTIONIST: Actor = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const MEMBER: MemberView = { id: '1062', name: '顾清言', phone: '13800000001', status: 'active', archivedAt: null, createdAt: CREATED, updatedAt: CREATED }
const REQUEST_ID = '550e8400-e29b-41d4-a716-446655440000'
const STORED: PendingCommand = { requestId: REQUEST_ID, operation: 'create_member', input: { name: '顾清言', phone: '13800000001' }, savedAt: '2026-11-27T06:32:00.000Z' }

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', fields?: string[]) {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId: null, fields }, status)
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (error: unknown) => void
  const promise = new Promise<T>((done, fail) => { resolve = done; reject = fail })
  return { promise, resolve, reject }
}

interface Harness {
  /** 挂载 RouterView 的宿主组件；页面卸载再进入后要从它重新 findComponent。 */
  root: VueWrapper
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  createMember: ReturnType<typeof vi.fn>
  getMemberByRequest: ReturnType<typeof vi.fn>
  pendingCommands: PendingCommandsStore
  queryClient: QueryClient
}

interface MountOptions {
  actor?: Actor
  createMember?: ReturnType<typeof vi.fn>
  getMemberByRequest?: ReturnType<typeof vi.fn>
  seed?: PendingCommand[]
  /** 默认用 jsdom 的 sessionStorage；要模拟存储写入失败时换成自己的实现。 */
  storage?: Storage
  /**
   * 按路径把会员列表两页的组件换成受控的懒加载：promise 不落定导航就停在组件加载上，
   * 相当于目标页代码块迟迟没加载完；放行时 resolve 出 { default: 组件 }，加载失败时 reject。
   */
  lazyComponents?: { '/front/members'?: () => Promise<{ default: Component }>; '/admin/members'?: () => Promise<{ default: Component }> }
}

/** 只实现 Storage 接口，setItem 可以按需抛错。 */
function throwingStorage(): Storage {
  const map = new Map<string, string>()
  return {
    get length() { return map.size },
    key: index => [...map.keys()][index] ?? null,
    getItem: key => map.get(key) ?? null,
    setItem: () => { throw new DOMException('QuotaExceededError') },
    removeItem: key => { map.delete(key) },
    clear: () => { map.clear() },
  }
}

async function mountCreate(options: MountOptions = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/front/members/new', component: MemberCreatePage },
      { path: '/front/members', component: options.lazyComponents?.['/front/members'] ?? { template: '<div>会员列表</div>' } },
      { path: '/admin/members', component: options.lazyComponents?.['/admin/members'] ?? { template: '<div>会员管理</div>' } },
      { path: '/front/members/:memberId', component: { template: '<div>详情 {{ $route.params.memberId }}</div>' } },
      // 全局处理器在登录失效 / 服务不可用时跳去的两页，带路由名，用来核对草稿守卫对它们放行。
      { path: '/login', name: 'login', component: { template: '<div>登录</div>' } },
      { path: '/service-unavailable', name: 'unavailable', component: { template: '<div>服务暂时不可用</div>' } },
    ],
  })
  router.push('/front/members/new')
  await router.isReady()
  // 页面要经 RouterView 渲染，onBeforeRouteLeave 才会挂到这条路由上。
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  // 种子记录在 store 创建前写进存储，模拟刷新或从横幅进来时已经有待核实记录。
  const actor = options.actor ?? RECEPTIONIST
  const storage = options.storage ?? sessionStorage
  for (const record of options.seed ?? []) storage.setItem(pendingKey(actor.accountId, record), JSON.stringify(record))
  const pendingCommands = createPendingCommandsStore({ storage, specs: pendingSpecs })(createPinia())
  const createMember = options.createMember ?? vi.fn().mockResolvedValue(MEMBER)
  const getMemberByRequest = options.getMemberByRequest ?? vi.fn().mockResolvedValue(MEMBER)
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [memberApiKey as symbol]: { createMember, getMemberByRequest } as unknown as MemberApi,
        [appContextKey as symbol]: {
          auth: reactive({ actor }), fatalMessage: ref<string | null>(null), pendingCommands, pendingSpecs,
        },
      },
    },
  })
  await flushPromises()
  return { root: wrapper, page: wrapper.findComponent(MemberCreatePage), router, createMember, getMemberByRequest, pendingCommands, queryClient }
}

function storedKeys(): string[] {
  return Array.from({ length: sessionStorage.length }, (_, index) => sessionStorage.key(index) ?? '')
}

function fill(page: VueWrapper, name: string, phone = ''): Promise<unknown>[] {
  return [page.get('#member-name').setValue(name), page.get('#member-phone').setValue(phone)]
}

async function submit(page: VueWrapper): Promise<void> {
  await page.get('form').trigger('submit')
  await flushPromises()
}

/** 派发一次可取消的 beforeunload 事件并返回它：jsdom 没有实现这个事件的默认行为，监听器照常触发，断言看 defaultPrevented。 */
function fireBeforeUnload(): Event {
  const event = new Event('beforeunload', { cancelable: true })
  window.dispatchEvent(event)
  return event
}

const noticeText = (page: VueWrapper) => page.get('.notice').text()

// 每条用例挂载的组件在用例结束后卸载：窗口上的 beforeunload 监听随卸载移除，不串到后面的用例。
enableAutoUnmount(afterEach)

beforeEach(() => sessionStorage.clear())

describe('会员建档页（模拟响应）', () => {
  it('空闲：空表单、一个建档主按钮，取消与返回链接按角色回各自的会员列表', async () => {
    const { page } = await mountCreate()
    expect(page.get('form').attributes('aria-label')).toBe('会员建档')
    expect((page.get('#member-name').element as HTMLInputElement).value).toBe('')
    expect(page.get('#member-name').attributes('aria-required')).toBe('true')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['建档'])
    expect(page.get('a.btn-secondary').text()).toBe('取消')
    expect(page.get('a.btn-secondary').attributes('href')).toBe('/front/members')
    expect(page.get('.back').attributes('href')).toBe('/front/members')
    expect(page.get('#member-phone-hint').text()).toContain('最多 32 个字符')
    expect(page.find('h1').exists()).toBe(false)

    const admin = await mountCreate({ actor: ADMIN })
    expect(admin.page.get('a.btn-secondary').attributes('href')).toBe('/admin/members')
    expect(admin.page.get('.back').attributes('href')).toBe('/admin/members')
  })

  it('前端校验不通过：字段下提示，不生成编号、不发请求、不写记录', async () => {
    const { page, createMember } = await mountCreate()
    await submit(page)
    expect(page.get('#member-name-error').text()).toBe('请填写姓名。')
    expect(page.get('#member-name').attributes('aria-invalid')).toBe('true')
    expect(page.get('#member-name').attributes('aria-describedby')).toBe('member-name-error')
    // 改动这个字段后，它的错误说明随之消失，帮助文字回来。
    await page.get('#member-name').setValue('顾清言')
    expect(page.find('#member-name-error').exists()).toBe(false)
    expect(page.get('#member-name').attributes('aria-invalid')).toBeUndefined()
    await Promise.all(fill(page, '顾清言', 'x'.repeat(33)))
    await submit(page)
    expect(page.get('#member-phone-error').text()).toBe('联系方式不能超过 32 个字符。')
    expect(createMember).not.toHaveBeenCalled()
    expect(storedKeys()).toEqual([])
  })

  it('提交中：按钮禁用并显示「正在建档…」，输入只读；POST 发出时记录已写入存储；成功后显示结果面板并让列表缓存失效', async () => {
    const pending = deferred<MemberView>()
    const createMember = vi.fn(async (_input: MemberInput, requestId: string) => {
      // POST 发出时记录已经写进 sessionStorage，键里带的就是这次请求的编号。
      expect(storedKeys()).toEqual([`gym.pending.3.create_member.${requestId}`])
      return pending.promise
    })
    const { page, queryClient } = await mountCreate({ createMember })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await Promise.all(fill(page, ' 顾清言 ', '13800000001'))
    page.get('form').trigger('submit')
    await flushPromises()
    expect(createMember).toHaveBeenCalledTimes(1)
    expect(createMember.mock.calls[0]![0]).toEqual({ name: '顾清言', phone: '13800000001' })
    expect(page.get('button[type="submit"]').text()).toBe('正在建档…')
    expect(page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect(page.get('#member-name').attributes('readonly')).toBeDefined()

    pending.resolve(MEMBER)
    await flushPromises()
    expect(storedKeys()).toEqual([])
    expect(page.find('form').exists()).toBe(false)
    expect(page.get('.result-block').text()).toContain('已建档')
    expect(page.get('.result-block').text()).toContain('顾清言的档案已建立，会员编号 1062。')
    expect(page.get('.member-card__num').text()).toBe('1062')
    expect(page.get('.member-card__name').text()).toBe('顾清言')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['查看详情'])
    expect(page.get('a.btn-primary').attributes('href')).toBe('/front/members/1062')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['members', '3'] })

    // 继续建档：回到空表单，下一次提交会生成新的编号。
    await page.findAll('button').find(button => button.text() === '继续建档')!.trigger('click')
    expect(page.find('form').exists()).toBe(true)
    expect((page.get('#member-name').element as HTMLInputElement).value).toBe('')
  })

  it('422 字段错误：按 fields 显示在对应字段下并保留输入，记录清除；修正后再次提交换新编号', async () => {
    const createMember = vi.fn()
      .mockRejectedValueOnce(failure(422, '请求字段格式不正确', 'continue', ['phone']))
      .mockResolvedValueOnce({ ...MEMBER, phone: null })
    const { page } = await mountCreate({ createMember })
    await Promise.all(fill(page, '顾清言', 'abc'))
    await submit(page)
    expect(page.get('#member-phone-error').text()).toBe('请求字段格式不正确')
    expect(page.get('#member-phone').attributes('aria-invalid')).toBe('true')
    expect(page.find('#member-name-error').exists()).toBe(false)
    expect(page.find('.notice').exists()).toBe(false)
    expect((page.get('#member-name').element as HTMLInputElement).value).toBe('顾清言')
    expect(storedKeys()).toEqual([])
    const first = createMember.mock.calls[0]![1] as string

    await page.get('#member-phone').setValue('')
    expect(page.find('#member-phone-error').exists()).toBe(false)
    await submit(page)
    expect(createMember).toHaveBeenCalledTimes(2)
    expect(createMember.mock.calls[1]![0]).toEqual({ name: '顾清言', phone: null })
    expect(createMember.mock.calls[1]![1]).not.toBe(first)
    expect(page.get('.result-block').text()).toContain('已建档')
  })

  it('422 的 fields 对不上输入框（如 requestId）或没有 fields：表单级提示后端说明，记录清除，可继续编辑', async () => {
    const createMember = vi.fn()
      .mockRejectedValueOnce(failure(422, '请求字段格式不正确', 'continue', ['requestId']))
      .mockRejectedValueOnce(failure(422, '姓名包含不允许的字符'))
      .mockRejectedValueOnce(failure(403, '当前账号无法建档'))
    const { page } = await mountCreate({ createMember })
    await Promise.all(fill(page, '顾清言'))
    await submit(page)
    expect(page.get('.notice--err').text()).toBe('请求字段格式不正确')
    expect(page.find('#member-name-error').exists()).toBe(false)
    expect(storedKeys()).toEqual([])

    await submit(page)
    expect(noticeText(page)).toBe('姓名包含不允许的字符')
    expect(storedKeys()).toEqual([])

    await submit(page)
    expect(noticeText(page)).toBe('当前账号无法建档')
    expect((page.get('#member-name').element as HTMLInputElement).value).toBe('顾清言')
    expect(page.get('#member-name').attributes('readonly')).toBeUndefined()
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['建档'])
  })

  it('POST 结果未知（503 verify）：记录保留，自动按同一编号 GET 核实，查到后进入结果面板并清记录', async () => {
    const createMember = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify'))
    const getMemberByRequest = vi.fn().mockResolvedValue(MEMBER)
    const { page } = await mountCreate({ createMember, getMemberByRequest })
    await Promise.all(fill(page, '顾清言', '13800000001'))
    await submit(page)
    expect(createMember).toHaveBeenCalledTimes(1)
    expect(getMemberByRequest).toHaveBeenCalledTimes(1)
    expect(getMemberByRequest.mock.calls[0]![0]).toBe(createMember.mock.calls[0]![1])
    expect(page.get('.result-block').text()).toContain('已建档')
    expect(storedKeys()).toEqual([])
  })

  it('POST 结果未知且核实 404：停在待核实面板，输入冻结只读，说明「刚刚查询过」，记录保留；点「按原内容重试」用同一编号与请求体再提交', async () => {
    const createMember = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(MEMBER)
    const getMemberByRequest = vi.fn().mockRejectedValue(failure(404, '未找到'))
    const { page } = await mountCreate({ createMember, getMemberByRequest })
    await Promise.all(fill(page, '顾清言', '13800000001'))
    await submit(page)
    const first = createMember.mock.calls[0]!

    expect(page.get('.notice--warn').text()).toContain('建档结果待核实')
    expect(noticeText(page)).toContain('刚刚查询过，还没有查到这次提交的结果')
    expect(page.get('#member-name').attributes('readonly')).toBeDefined()
    expect(page.get('#member-phone').attributes('readonly')).toBeDefined()
    expect((page.get('#member-name').element as HTMLInputElement).value).toBe('顾清言')
    expect(page.get('#member-name-hint').text()).toBe('核实期间这两项不能修改。')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['查询建档结果'])
    expect(page.findAll('.btn-secondary').map(button => button.text())).toEqual(['按原内容重试'])
    expect(storedKeys()).toEqual([`gym.pending.3.create_member.${first[1]}`])

    await page.findAll('button').find(button => button.text() === '按原内容重试')!.trigger('click')
    await flushPromises()
    expect(createMember).toHaveBeenCalledTimes(2)
    expect(createMember.mock.calls[1]).toEqual(first)
    expect(page.get('.result-block').text()).toContain('已建档')
    expect(storedKeys()).toEqual([])
  })

  it('待核实面板点「查询建档结果」：查到后进入结果面板；409 提示重新提交并恢复可编辑；其他失败停留面板并保留记录', async () => {
    const getMemberByRequest = vi.fn()
      .mockRejectedValueOnce(failure(409, '请求编号已被其他操作使用'))
      .mockRejectedValueOnce(failure(403, '无权查询'))
      .mockResolvedValueOnce(MEMBER)
    const first = await mountCreate({ seed: [STORED], getMemberByRequest })
    expect(first.getMemberByRequest).toHaveBeenCalledTimes(1)
    expect(first.getMemberByRequest.mock.calls[0]![0]).toBe(REQUEST_ID)
    expect(noticeText(first.page)).toBe('请求编号已被其他操作使用，请重新提交。')
    expect(first.page.get('#member-name').attributes('readonly')).toBeUndefined()
    expect(storedKeys()).toEqual([])

    sessionStorage.clear()
    const second = await mountCreate({ seed: [STORED], getMemberByRequest })
    expect(noticeText(second.page)).toContain('暂时无法查询，请稍后再试。')
    expect(second.page.get('#member-name').attributes('readonly')).toBeDefined()
    expect(storedKeys()).toEqual([pendingKey('3', STORED)])
    // 用户再点一次查询：这次查到。
    await second.page.findAll('button').find(button => button.text() === '查询建档结果')!.trigger('click')
    await flushPromises()
    expect(second.page.get('.result-block').text()).toContain('已建档')
    expect(storedKeys()).toEqual([])
  })

  it('刷新恢复：进入页面时已有本账号的记录，直接进待核实面板显示冻结的原值并自动查询一次', async () => {
    const getMemberByRequest = vi.fn().mockRejectedValue(failure(404, '未找到'))
    const { page } = await mountCreate({ seed: [STORED], getMemberByRequest })
    expect(getMemberByRequest).toHaveBeenCalledTimes(1)
    expect(getMemberByRequest.mock.calls[0]![0]).toBe(REQUEST_ID)
    expect((page.get('#member-name').element as HTMLInputElement).value).toBe('顾清言')
    expect((page.get('#member-phone').element as HTMLInputElement).value).toBe('13800000001')
    expect(page.get('#member-name').attributes('readonly')).toBeDefined()
    expect(noticeText(page)).toContain('刚刚查询过')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['查询建档结果'])
  })

  it('别的账号的记录不会被本页接管，也不查询', async () => {
    sessionStorage.setItem(pendingKey('9', STORED), JSON.stringify(STORED))
    const { page, getMemberByRequest } = await mountCreate({ getMemberByRequest: vi.fn() })
    expect(getMemberByRequest).not.toHaveBeenCalled()
    expect(page.get('#member-name').attributes('readonly')).toBeUndefined()
    expect(page.find('.notice').exists()).toBe(false)
  })

  it('POST 401：记录保留，等原账号重新登录后核实；POST 503 exit：记录保留且不自动查询（全局已跳服务不可用页）', async () => {
    const login = await mountCreate({ createMember: vi.fn().mockRejectedValue(failure(401, '登录已失效', 'login')) })
    await Promise.all(fill(login.page, '顾清言'))
    await submit(login.page)
    expect(login.getMemberByRequest).not.toHaveBeenCalled()
    expect(storedKeys()).toHaveLength(1)
    expect(login.page.get('.notice--warn').text()).toContain('建档结果待核实')

    sessionStorage.clear()
    const exit = await mountCreate({ createMember: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'exit')) })
    await Promise.all(fill(exit.page, '顾清言'))
    await submit(exit.page)
    expect(exit.getMemberByRequest).not.toHaveBeenCalled()
    expect(storedKeys()).toHaveLength(1)
  })

  it('接口适配之外抛出的异常：POST 时按结果未知停在待核实面板，查询时说明暂时无法查询；记录保留，不卡在“正在…”', async () => {
    const createMember = vi.fn().mockRejectedValue(new TypeError('adapter crashed'))
    const getMemberByRequest = vi.fn().mockRejectedValue(new TypeError('adapter crashed'))
    const { page } = await mountCreate({ createMember, getMemberByRequest })
    await Promise.all(fill(page, '顾清言'))
    await submit(page)
    expect(page.get('.notice--warn').text()).toContain('建档结果待核实')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['查询建档结果'])
    expect(page.findAll('.btn-secondary').map(button => button.text())).toEqual(['按原内容重试'])
    expect(storedKeys()).toHaveLength(1)

    await page.findAll('button').find(button => button.text() === '查询建档结果')!.trigger('click')
    await flushPromises()
    expect(getMemberByRequest).toHaveBeenCalledTimes(1)
    expect(noticeText(page)).toContain('暂时无法查询，请稍后再试。')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['查询建档结果'])
    expect(page.get('#member-name').attributes('readonly')).toBeDefined()
    expect(storedKeys()).toHaveLength(1)
  })

  it('提交在途时离开页面，请求在卸载后才成功：记录保留给下次进入，重新进入按编号查到结果且不再发第二次 POST；列表缓存照样失效', async () => {
    const pending = deferred<MemberView>()
    const createMember = vi.fn().mockReturnValue(pending.promise)
    const { root, page, router, getMemberByRequest, queryClient } = await mountCreate({ createMember })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await Promise.all(fill(page, '顾清言', '13800000001'))
    page.get('form').trigger('submit')
    await flushPromises()
    const requestId = createMember.mock.calls[0]![1] as string

    // 提交中直接离开（不弹离开确认），页面卸载。
    await router.push('/front/members')
    expect(router.currentRoute.value.path).toBe('/front/members')
    expect((page.vm as unknown as { $: { isUnmounted: boolean } }).$.isUnmounted).toBe(true)

    // 请求随后成功：记录仍在存储里（卸载后的实例不删它），列表缓存照样失效。
    pending.resolve(MEMBER)
    await flushPromises()
    expect(storedKeys()).toEqual([`gym.pending.3.create_member.${requestId}`])
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['members', '3'] })

    // 重新进入建档页：新实例接管记录并按编号查到这次成功，不会再发第二次 POST。
    await router.push('/front/members/new')
    await flushPromises()
    const again = root.findComponent(MemberCreatePage)
    expect(getMemberByRequest).toHaveBeenCalledWith(requestId)
    expect(again.get('.result-block').text()).toContain('已建档')
    expect(createMember).toHaveBeenCalledTimes(1)
    expect(storedKeys()).toEqual([])
  })

  it('2xx 但响应体不是会员对象：POST 后按结果未知停在待核实面板且记录保留；查询时按暂时无法查询处理，记录也保留', async () => {
    const createMember = vi.fn().mockResolvedValue(null)
    const getMemberByRequest = vi.fn().mockResolvedValue({ id: '1062' })
    const { page } = await mountCreate({ createMember, getMemberByRequest })
    await Promise.all(fill(page, '顾清言', '13800000001'))
    await submit(page)
    expect(page.find('.result-block').exists()).toBe(false)
    expect(page.get('.notice--warn').text()).toContain('建档结果待核实')
    expect(page.get('#member-name').attributes('readonly')).toBeDefined()
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['查询建档结果'])
    expect(storedKeys()).toHaveLength(1)

    await page.findAll('button').find(button => button.text() === '查询建档结果')!.trigger('click')
    await flushPromises()
    expect(getMemberByRequest).toHaveBeenCalledTimes(1)
    expect(noticeText(page)).toContain('暂时无法查询，请稍后再试。')
    expect(page.find('.result-block').exists()).toBe(false)
    expect(page.get('#member-name').attributes('readonly')).toBeDefined()
    expect(storedKeys()).toHaveLength(1)
  })

  it('浏览器存储不可用：提示恢复存储，不生成记录也不发请求，表单照常可编辑', async () => {
    const { page, createMember } = await mountCreate({ storage: throwingStorage() })
    await Promise.all(fill(page, '顾清言'))
    await submit(page)
    expect(noticeText(page)).toContain('浏览器存储不可用')
    expect(createMember).not.toHaveBeenCalled()
    expect(page.get('#member-name').attributes('readonly')).toBeUndefined()
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['建档'])
  })

  it('离开确认：表单有内容时弹出对话框，继续填写留在页面，放弃后才离开；空表单、待核实与已建档直接离开', async () => {
    const { page, router } = await mountCreate()
    await Promise.all(fill(page, '顾清言'))
    const staying = router.push('/front/members')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/front/members/new')
    const dialog = page.get('dialog')
    expect(dialog.attributes('open')).toBeDefined()
    expect(dialog.get('.dialog__title').text()).toBe('放弃已填写的内容？')
    expect(dialog.get('.dialog__message').text()).toBe('姓名和联系方式还没有建立档案，返回后需要重新填写。')
    await dialog.findAll('button').find(button => button.text() === '继续填写')!.trigger('click')
    await staying
    expect(router.currentRoute.value.path).toBe('/front/members/new')
    expect(page.find('dialog').exists()).toBe(false)
    expect((page.get('#member-name').element as HTMLInputElement).value).toBe('顾清言')

    const leaving = router.push('/front/members')
    await flushPromises()
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await leaving
    expect(router.currentRoute.value.path).toBe('/front/members')
    expect(storedKeys()).toEqual([])

    // 空表单直接离开。
    const empty = await mountCreate()
    await empty.router.push('/front/members')
    expect(empty.router.currentRoute.value.path).toBe('/front/members')
    expect(empty.page.find('dialog').exists()).toBe(false)

    // 待核实状态（有记录）直接离开，记录保留给下次进入。
    sessionStorage.clear()
    const pending = await mountCreate({ seed: [STORED], getMemberByRequest: vi.fn().mockRejectedValue(failure(404, '未找到')) })
    await pending.router.push('/front/members')
    expect(pending.router.currentRoute.value.path).toBe('/front/members')
    expect(pending.page.find('dialog').exists()).toBe(false)
    expect(storedKeys()).toEqual([pendingKey('3', STORED)])

    // 已建档后直接离开。
    sessionStorage.clear()
    const done = await mountCreate()
    await Promise.all(fill(done.page, '顾清言'))
    await submit(done.page)
    await done.router.push('/front/members/1062')
    expect(done.router.currentRoute.value.path).toBe('/front/members/1062')
  })

  describe('刷新与关闭标签页（beforeunload）', () => {
    it('表单有内容时刷新或关闭标签页被拦：只填姓名', async () => {
      const nameOnly = await mountCreate()
      await nameOnly.page.get('#member-name').setValue('顾清言')
      expect(fireBeforeUnload().defaultPrevented).toBe(true)
    })

    it('表单有内容时刷新或关闭标签页被拦：只填联系方式', async () => {
      const phoneOnly = await mountCreate()
      await phoneOnly.page.get('#member-phone').setValue('13800000001')
      expect(fireBeforeUnload().defaultPrevented).toBe(true)
    })

    it('空表单不拦；已建档（结果面板）后不拦', async () => {
      const empty = await mountCreate()
      expect(fireBeforeUnload().defaultPrevented).toBe(false)

      sessionStorage.clear()
      const done = await mountCreate()
      await Promise.all(fill(done.page, '顾清言', '13800000001'))
      await submit(done.page)
      expect(done.page.get('.result-block').text()).toContain('已建档')
      expect(fireBeforeUnload().defaultPrevented).toBe(false)
    })

    it('提交在途（POST 未返回）被拦；核实中（按编号查询未返回）被拦；停在待核实面板时被拦', async () => {
      const post = deferred<MemberView>()
      const submitting = await mountCreate({ createMember: vi.fn().mockReturnValue(post.promise) })
      await Promise.all(fill(submitting.page, '顾清言', '13800000001'))
      submitting.page.get('form').trigger('submit')
      await flushPromises()
      expect(fireBeforeUnload().defaultPrevented).toBe(true)
      post.resolve(MEMBER)
      await flushPromises()

      sessionStorage.clear()
      const verifying = deferred<MemberView>()
      const pending = await mountCreate({
        createMember: vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。')),
        getMemberByRequest: vi.fn().mockReturnValue(verifying.promise),
      })
      await Promise.all(fill(pending.page, '顾清言', '13800000001'))
      await submit(pending.page)
      // 提交结果未知后转入的自动核实（按编号查询）在途。
      expect(fireBeforeUnload().defaultPrevented).toBe(true)
      verifying.reject(failure(404, '未找到'))
      await flushPromises()
      expect(pending.page.get('.notice--warn').text()).toContain('建档结果待核实')
      // 停在待核实面板（phase 为 pending）。
      expect(fireBeforeUnload().defaultPrevented).toBe(true)
    })

    it('离开确认选「放弃」后 beforeunload 不再拦；已确认的导航失败（路由守卫中止）而页面还在时恢复拦截', async () => {
      const { page, router } = await mountCreate()
      await Promise.all(fill(page, '顾清言'))
      // 导航扣在 beforeResolve（相当于目标页代码块迟迟没加载完），离开确认已答「放弃」。
      const gate = deferred<boolean>()
      const removeGate = router.beforeResolve(to => (to.path === '/front/members' ? gate.promise : true))
      const leaving = router.push('/front/members')
      await flushPromises()
      await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
      // 已确认的离开在途（导航扣在 beforeResolve，页面还没卸载）：刷新与关闭不再拦。
      expect(fireBeforeUnload().defaultPrevented).toBe(false)
      // 导航以失败收场（守卫中止）而页面还在：标记复位，恢复拦截。
      gate.resolve(false)
      await leaving
      await flushPromises()
      expect(router.currentRoute.value.path).toBe('/front/members/new')
      expect(fireBeforeUnload().defaultPrevented).toBe(true)
      removeGate()
    })

    it('两次都已确认的导航在途：旧的那次被取代后才结束（afterEach 上报），不复位最新一次的标记，新导航在途期间刷新不拦；放行后页面卸载', async () => {
      const listGate = deferred<{ default: Component }>()
      const adminGate = deferred<{ default: Component }>()
      const { page, router } = await mountCreate({
        lazyComponents: { '/front/members': () => listGate.promise, '/admin/members': () => adminGate.promise },
      })
      await Promise.all(fill(page, '顾清言'))
      // A：确认「放弃」去前台会员列表，导航扣在自己的代码块加载上。
      const leavingA = router.push('/front/members')
      await flushPromises()
      await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
      // B：A 还没加载完，又确认了一次去管理员会员列表的离开，导航也扣在自己的加载上；A 从这里起被 B 取代。
      const leavingB = router.push('/admin/members')
      await flushPromises()
      await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
      // A 的加载这时才结束：以「被取代」的失败上报收场（afterEach）；它是别的导航，不能复位 B 的标记。
      listGate.resolve({ default: { template: '<div>会员列表</div>' } })
      await flushPromises()
      expect(router.currentRoute.value.path).toBe('/front/members/new')
      expect(fireBeforeUnload().defaultPrevented).toBe(false)
      // 放行 B：页面卸载，beforeunload 监听随之移除。
      adminGate.resolve({ default: { template: '<div>会员管理</div>' } })
      await Promise.all([leavingA, leavingB])
      expect(router.currentRoute.value.path).toBe('/admin/members')
      expect(fireBeforeUnload().defaultPrevented).toBe(false)
    })

    it('两次都已确认的导航在途：旧的那次加载抛错（router.onError 上报）不复位最新一次的标记，新导航在途期间刷新不拦；放行后页面卸载', async () => {
      const listGate = deferred<{ default: Component }>()
      const adminGate = deferred<{ default: Component }>()
      const { page, router } = await mountCreate({
        lazyComponents: { '/front/members': () => listGate.promise, '/admin/members': () => adminGate.promise },
      })
      await Promise.all(fill(page, '顾清言'))
      // A 的加载会抛错，它的导航以异常收场：直接调用 router.push 要马上接 catch，不留未处理的 rejection。
      const leavingA = router.push('/front/members').catch(() => {})
      await flushPromises()
      await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
      const leavingB = router.push('/admin/members')
      await flushPromises()
      await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
      // A 的加载抛错：router.onError 上报的这次导航不是已确认的那次（B 才是），不复位 B 的标记。
      listGate.reject(new Error('会员列表页代码块加载失败'))
      await leavingA
      await flushPromises()
      expect(router.currentRoute.value.path).toBe('/front/members/new')
      expect(fireBeforeUnload().defaultPrevented).toBe(false)
      adminGate.resolve({ default: { template: '<div>会员管理</div>' } })
      await leavingB
      expect(router.currentRoute.value.path).toBe('/admin/members')
      expect(fireBeforeUnload().defaultPrevented).toBe(false)
    })

    it('已确认的导航自己的加载抛错而页面还在：恢复刷新拦截（onError 按目标认出这次导航）', async () => {
      const listGate = deferred<{ default: Component }>()
      const { page, router } = await mountCreate({ lazyComponents: { '/front/members': () => listGate.promise } })
      await Promise.all(fill(page, '顾清言'))
      const leaving = router.push('/front/members').catch(() => {})
      await flushPromises()
      await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
      // 已确认的离开在途（导航扣在加载上，页面还没卸载）：刷新与关闭不再拦。
      expect(fireBeforeUnload().defaultPrevented).toBe(false)
      // 这次导航自己的加载抛错（onError 收到的目标就是记下的那个）：标记复位，恢复拦截。
      listGate.reject(new Error('会员列表页代码块加载失败'))
      await leaving
      await flushPromises()
      expect(router.currentRoute.value.path).toBe('/front/members/new')
      expect(fireBeforeUnload().defaultPrevented).toBe(true)
    })

    it('已确认的导航被守卫改向、改向后的导航失败而页面还在：靠 redirectedFrom 认出，恢复刷新拦截', async () => {
      const { page, router } = await mountCreate()
      await Promise.all(fill(page, '顾清言'))
      // 去前台会员列表的导航在 beforeResolve 被改向到 unavailable（离开守卫对这个目标直接放行、不再发问）；
      // 改向后的导航又被 beforeEach 中止：原导航因改向不产生上报，中止的这次走 afterEach，靠 redirectedFrom 认出。
      const removeRedirect = router.beforeResolve(to => (to.path === '/front/members' ? { name: 'unavailable' } : true))
      const removeBlock = router.beforeEach(to => (to.name === 'unavailable' ? false : true))
      const leaving = router.push('/front/members')
      await flushPromises()
      await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await leaving
      await flushPromises()
      expect(router.currentRoute.value.path).toBe('/front/members/new')
      expect(fireBeforeUnload().defaultPrevented).toBe(true)
      removeRedirect()
      removeBlock()
    })

    it('已确认的离开被全局守卫改向后不再问第二遍：改向后的导航直接放行、departing 保持，另起的独立导航照旧复位并询问', async () => {
      const { page, router } = await mountCreate()
      await Promise.all(fill(page, '顾清言'))
      // 去前台会员列表的导航在 beforeResolve 被改向到管理员会员列表，改向后的导航扣在自己的 gate 上
      //（相当于代码块迟迟没加载完）：离开守卫对它收到的 to.redirectedFrom 指向最初确认的目标。
      const gate = deferred<boolean>()
      const removeRedirect = router.beforeResolve(to => (to.path === '/front/members'
        ? { path: '/admin/members' }
        : to.path === '/admin/members'
          ? gate.promise
          : true))
      const leaving = router.push('/front/members')
      await flushPromises()
      await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await flushPromises()
      // 改向后的这次导航是已确认离开的延续：不打开第二个确认框，departing 保持为真，刷新拦截不恢复。
      expect(page.find('dialog').exists()).toBe(false)
      expect(fireBeforeUnload().defaultPrevented).toBe(false)
      // 在途期间另起一次独立导航（redirectedFrom 不是最初确认的目标）：照旧复位标记并重新询问。
      const independent = router.push('/front/members/1062')
      await flushPromises()
      expect(page.get('dialog').attributes('open')).toBeDefined()
      expect(fireBeforeUnload().defaultPrevented).toBe(true)
      await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await independent
      // 独立导航放行后页面卸载、去到详情；改向链上的那导航已被它取代，收掉 gate 让它的 promise 也完成。
      expect(router.currentRoute.value.path).toBe('/front/members/1062')
      expect(fireBeforeUnload().defaultPrevented).toBe(false)
      gate.resolve(true)
      await leaving
      removeRedirect()
    })

    it('页面卸载后派发 beforeunload 不再被拦（监听已移除）', async () => {
      const { page, router } = await mountCreate()
      await Promise.all(fill(page, '顾清言'))
      expect(fireBeforeUnload().defaultPrevented).toBe(true)
      const leaving = router.push('/front/members')
      await flushPromises()
      await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
      await leaving
      expect(router.currentRoute.value.path).toBe('/front/members')
      expect(fireBeforeUnload().defaultPrevented).toBe(false)
    })

    it('全局跳转不弹离开确认：表单有内容时 push 到 login / unavailable 直接放行', async () => {
      for (const name of ['login', 'unavailable']) {
        const { page, router } = await mountCreate()
        await Promise.all(fill(page, '顾清言'))
        await router.push({ name })
        await flushPromises()
        expect(router.currentRoute.value.name, name).toBe(name)
        expect(page.find('dialog').exists(), name).toBe(false)
        expect(page.exists(), name).toBe(false)
      }
    })
  })
})
