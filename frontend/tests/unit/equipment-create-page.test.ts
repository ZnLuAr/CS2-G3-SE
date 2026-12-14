import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import EquipmentCreatePage from '../../src/features/equipment/pages/EquipmentCreatePage.vue'
import { appContextKey } from '../../src/app/context'
import { equipmentApiKey, type EquipmentApi, type EquipmentInput, type EquipmentView } from '../../src/features/equipment/api'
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
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const TREADMILL: EquipmentView = { id: '9007199254740993', assetCode: 'TM-01', name: '跑步机 01', location: '一楼有氧区', status: 'available', createdAt: CREATED, updatedAt: CREATED }
/** 409 核对查到的同编号已有器械：编号不同，用来断言链接指向的是查到的器械。 */
const EXISTING: EquipmentView = { ...TREADMILL, id: '6' }

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', fields?: string[]) {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId: null, fields }, status)
}

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>(done => { resolve = done })
  return { promise, resolve }
}

interface Harness {
  root: VueWrapper
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  createEquipment: ReturnType<typeof vi.fn>
  listEquipment: ReturnType<typeof vi.fn>
}

interface MountOptions {
  createEquipment?: ReturnType<typeof vi.fn>
  listEquipment?: ReturnType<typeof vi.fn>
}

async function mountCreate(options: MountOptions = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/equipment/new', component: EquipmentCreatePage },
      { path: '/admin/equipment', component: { template: '<div>器械管理</div>' } },
      { path: '/equipment/:equipmentId', component: { template: '<div>详情 {{ $route.params.equipmentId }}</div>' } },
      { path: '/login', name: 'login', component: { template: '<div>登录</div>' } },
      { path: '/service-unavailable', name: 'unavailable', component: { template: '<div>服务不可用</div>' } },
    ],
  })
  router.push('/admin/equipment/new')
  await router.isReady()
  // 页面要经 RouterView 渲染，onBeforeRouteLeave 才会挂到这条路由上。
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const createEquipment = options.createEquipment ?? vi.fn().mockResolvedValue(TREADMILL)
  const listEquipment = options.listEquipment ?? vi.fn()
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [equipmentApiKey as symbol]: {
          createEquipment, listEquipment, getEquipment: vi.fn(),
        } as unknown as EquipmentApi,
        [appContextKey as symbol]: { auth: reactive({ actor: ADMIN }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { root: wrapper, page: wrapper.findComponent(EquipmentCreatePage), router, queryClient, createEquipment, listEquipment }
}

function storedKeys(): string[] {
  return Array.from({ length: sessionStorage.length }, (_, index) => sessionStorage.key(index) ?? '')
}

function fill(page: VueWrapper, assetCode: string, name: string, location: string): Promise<unknown>[] {
  return [
    page.get('#equipment-asset-code').setValue(assetCode),
    page.get('#equipment-name').setValue(name),
    page.get('#equipment-location').setValue(location),
  ]
}

async function submit(page: VueWrapper): Promise<void> {
  await page.get('form').trigger('submit')
  await flushPromises()
}

beforeEach(() => sessionStorage.clear())

describe('器械建档页（模拟响应）', () => {
  it('整页刷新拦截：表单有内容时 beforeunload 被取消；空表单与待核实面板下不拦', async () => {
    const filled = await mountCreate()
    await Promise.all(fill(filled.page, 'TM-01', '跑步机 01', '一楼有氧区'))
    const dirtyEvent = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(dirtyEvent)
    expect(dirtyEvent.defaultPrevented).toBe(true)
    filled.root.unmount()

    const clean = await mountCreate()
    const cleanEvent = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(cleanEvent)
    expect(cleanEvent.defaultPrevented).toBe(false)
    clean.root.unmount()

    const pending = await mountCreate({
      createEquipment: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify')),
      listEquipment: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 100 }),
    })
    await Promise.all(fill(pending.page, 'TM-01', '跑步机 01', '一楼有氧区'))
    await submit(pending.page)
    expect(pending.page.get('.notice--warn').text()).toContain('录入结果待核实')
    const pendingEvent = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(pendingEvent)
    expect(pendingEvent.defaultPrevented).toBe(false)
    pending.root.unmount()
  })
  it('空闲：空表单、一个录入主按钮，取消与返回链接回器械管理；帮助文字说明资产编号不可改', async () => {
    const { page } = await mountCreate()
    expect(page.get('form').attributes('aria-label')).toBe('器械建档')
    expect((page.get('#equipment-asset-code').element as HTMLInputElement).value).toBe('')
    expect(page.get('#equipment-asset-code').attributes('aria-required')).toBe('true')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['录入器械'])
    expect(page.get('a.btn-secondary').text()).toBe('取消')
    expect(page.get('a.btn-secondary').attributes('href')).toBe('/admin/equipment')
    expect(page.get('.back').text()).toBe('返回器械管理')
    expect(page.get('#equipment-asset-code-hint').text()).toBe('最多 50 个字符，例如 TM-01；建档后不能修改，区分大小写。')
    expect(page.get('.form .footnote').text()).toBe('名称与位置建档后随时可以修改。')
    expect(page.find('h1').exists()).toBe(false)
  })

  it('前端校验不通过：字段下提示，不发请求、不写任何待核实记录', async () => {
    const { page, createEquipment } = await mountCreate()
    await submit(page)
    expect(page.get('#equipment-asset-code-error').text()).toBe('请填写资产编号。')
    expect(page.get('#equipment-name-error').text()).toBe('请填写名称。')
    expect(page.get('#equipment-location-error').text()).toBe('请填写位置。')
    await page.get('#equipment-name').setValue('跑步机 01')
    expect(page.find('#equipment-name-error').exists()).toBe(false)
    await Promise.all(fill(page, '𝐀'.repeat(51), '跑', '跑'))
    await submit(page)
    expect(page.get('#equipment-asset-code-error').text()).toBe('资产编号不能超过 50 个字符。')
    expect(createEquipment).not.toHaveBeenCalled()
    expect(storedKeys()).toEqual([])
  })

  it('提交中：按钮禁用并显示「正在录入…」，输入只读；成功后写入详情缓存、让器械缓存失效并进入器械详情', async () => {
    const pending = deferred<EquipmentView>()
    const createEquipment = vi.fn().mockReturnValue(pending.promise)
    const { page, router, queryClient } = await mountCreate({ createEquipment })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await Promise.all(fill(page, ' TM-01 ', ' 跑步机 01 ', ' 一楼有氧区 '))
    page.get('form').trigger('submit')
    await flushPromises()
    expect(createEquipment).toHaveBeenCalledTimes(1)
    expect(createEquipment.mock.calls[0]![0]).toEqual({ assetCode: 'TM-01', name: '跑步机 01', location: '一楼有氧区' } satisfies EquipmentInput)
    expect(page.get('button[type="submit"]').text()).toBe('正在录入…')
    expect(page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect(page.get('#equipment-asset-code').attributes('readonly')).toBeDefined()

    pending.resolve(TREADMILL)
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/equipment/9007199254740993')
    expect(queryClient.getQueryData(['equipment', '4', 'detail', '9007199254740993'])).toEqual(TREADMILL)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '4'] })
    // 器械写操作没有请求编号：不登记任何待核实记录。
    expect(storedKeys()).toEqual([])
  })

  it('422 字段错误按 fields 显示在对应字段下并保留输入；fields 对不上或没有 fields 时表单级提示', async () => {
    const createEquipment = vi.fn()
      .mockRejectedValueOnce(failure(422, '请求字段格式不正确', 'continue', ['name']))
      .mockRejectedValueOnce(failure(422, '请求字段格式不正确', 'continue', ['assetCode']))
      .mockRejectedValueOnce(failure(422, '名称包含不允许的字符'))
    const { page } = await mountCreate({ createEquipment })
    await Promise.all(fill(page, 'TM-01', '跑步机 01', '一楼有氧区'))
    await submit(page)
    expect(page.get('#equipment-name-error').text()).toBe('请求字段格式不正确')
    expect(page.find('#equipment-asset-code-error').exists()).toBe(false)
    expect(page.find('.notice').exists()).toBe(false)
    expect((page.get('#equipment-asset-code').element as HTMLInputElement).value).toBe('TM-01')

    await submit(page)
    expect(page.get('#equipment-asset-code-error').text()).toBe('请求字段格式不正确')
    await submit(page)
    expect(page.get('.notice--err').text()).toBe('名称包含不允许的字符')
    expect(page.get('#equipment-asset-code').attributes('readonly')).toBeUndefined()
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['录入器械'])
  })

  it('409 资产编号已存在：保留输入并附「请换一个资产编号」提示，核对查到已有器械时给出查看链接', async () => {
    const createEquipment = vi.fn().mockRejectedValue(failure(409, '资产编号已存在'))
    const listEquipment = vi.fn().mockResolvedValue({ items: [EXISTING], total: 1, page: 1, pageSize: 100 })
    const { page } = await mountCreate({ createEquipment, listEquipment })
    await Promise.all(fill(page, 'TM-01', '跑步机 01', '一楼有氧区'))
    await submit(page)
    const notice = page.get('.notice--err')
    expect(notice.text()).toContain('资产编号已存在')
    expect(notice.text()).toContain('请换一个资产编号后再提交。')
    // 核对用资产编号查列表，关键词子串匹配后由前端做精确相等。
    expect(listEquipment).toHaveBeenCalledWith({ page: 1, pageSize: 100, keyword: 'TM-01' })
    const link = notice.get('a')
    expect(link.text()).toBe('查看已有器械')
    expect(link.attributes('href')).toBe('/equipment/6')
    expect((page.get('#equipment-asset-code').element as HTMLInputElement).value).toBe('TM-01')
    expect(page.get('#equipment-asset-code').attributes('readonly')).toBeUndefined()

    // 改动资产编号后，上一次 409 的提示与链接一并消失。
    await page.get('#equipment-asset-code').setValue('TM-02')
    expect(page.find('.notice').exists()).toBe(false)
  })

  it('409 核对查不到已有器械：仍按 409 提示处理，不给链接', async () => {
    const createEquipment = vi.fn().mockRejectedValue(failure(409, '资产编号已存在'))
    const listEquipment = vi.fn().mockRejectedValue(new TypeError('adapter crashed'))
    const { page } = await mountCreate({ createEquipment, listEquipment })
    await Promise.all(fill(page, 'TM-01', '跑步机 01', '一楼有氧区'))
    await submit(page)
    const notice = page.get('.notice--err')
    expect(notice.text()).toContain('请换一个资产编号后再提交。')
    expect(notice.find('a').exists()).toBe(false)
  })

  it('POST 结果未知（503 verify）：自动核对查到同值记录时显示找到面板，点「查看该器械」才进入详情，不再发第二次 POST', async () => {
    const createEquipment = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify'))
    const listEquipment = vi.fn().mockResolvedValue({ items: [EXISTING], total: 1, page: 1, pageSize: 100 })
    const { page, router } = await mountCreate({ createEquipment, listEquipment })
    await Promise.all(fill(page, 'TM-01', '跑步机 01', '一楼有氧区'))
    await submit(page)
    expect(createEquipment).toHaveBeenCalledTimes(1)
    expect(listEquipment).toHaveBeenCalledWith({ page: 1, pageSize: 100, keyword: 'TM-01' })
    // 只凭编号命中不能确认是这次提交建立的：停在找到面板，不自动跳转。
    expect(router.currentRoute.value.path).toBe('/admin/equipment/new')
    const notice = page.get('.notice--warn')
    expect(notice.get('.notice__title').text()).toBe('找到一件编号、名称与位置都一致的器械')
    expect(notice.text()).toContain('无法区分它是这次提交建立的，还是此前就有的同值记录')
    expect(page.get('#equipment-asset-code').attributes('readonly')).toBeDefined()
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['查看该器械'])
    await page.findAll('button').find(button => button.text() === '查看该器械')!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/equipment/6')
    expect(storedKeys()).toEqual([])
  })

  it('核对查到同编号但名称不同的记录：显示冲突面板，「换一个资产编号」解冻并保留三项输入', async () => {
    const createEquipment = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify'))
    const listEquipment = vi.fn().mockResolvedValue({ items: [{ ...EXISTING, name: '旧跑步机' }], total: 1, page: 1, pageSize: 100 })
    const { page, router, root } = await mountCreate({ createEquipment, listEquipment })
    // jsdom 只对连进 document 的元素更新 activeElement：挂进 body 才能断言焦点。
    document.body.appendChild(root.element)
    try {
      await Promise.all(fill(page, 'TM-01', '跑步机 01', '一楼有氧区'))
      await submit(page)
    const notice = page.get('.notice--err')
    expect(notice.get('.notice__title').text()).toBe('这个资产编号已有器械')
    expect(notice.text()).toContain('已有同编号的器械（名称「旧跑步机」、位置「一楼有氧区」），与这次提交的内容不一致。它可能是这次提交建立后被别人改过，也可能是此前就有的；建档结果仍未确认。')
    // 「查看已有器械」在按钮区（主链接），指向查到的那件器械的详情。
    const link = page.get('a.btn-primary')
    expect(link.text()).toBe('查看已有器械')
    expect(link.attributes('href')).toBe('/equipment/6')
    expect(router.currentRoute.value.path).toBe('/admin/equipment/new')
    expect(page.get('#equipment-asset-code').attributes('readonly')).toBeDefined()
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['查看已有器械'])

    await page.findAll('button').find(button => button.text() === '换一个资产编号')!.trigger('click')
    await flushPromises()
    expect(page.find('.notice').exists()).toBe(false)
    expect(page.get('#equipment-asset-code').attributes('readonly')).toBeUndefined()
    expect((page.get('#equipment-asset-code').element as HTMLInputElement).value).toBe('TM-01')
    expect((page.get('#equipment-name').element as HTMLInputElement).value).toBe('跑步机 01')
    expect((page.get('#equipment-location').element as HTMLInputElement).value).toBe('一楼有氧区')
      expect(document.activeElement?.id).toBe('equipment-asset-code')
      expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['录入器械'])
    } finally {
      root.element.remove()
    }
  })

  it('结果未知核对未查到：停在待核实面板，输入冻结只读并说明；「重新提交」用同一份输入再发一次', async () => {
    const createEquipment = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(TREADMILL)
    const listEquipment = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 100 })
    const { page, router } = await mountCreate({ createEquipment, listEquipment })
    await Promise.all(fill(page, 'TM-01', '跑步机 01', '一楼有氧区'))
    await submit(page)

    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('录入结果待核实')
    expect(warn.text()).toContain('刚刚查询过，还没有查到这个资产编号的器械。可以稍后再核对，或按原内容重新提交。')
    expect(page.get('#equipment-asset-code').attributes('readonly')).toBeDefined()
    expect((page.get('#equipment-name').element as HTMLInputElement).value).toBe('跑步机 01')
    expect(page.get('#equipment-name-hint').text()).toBe('核实期间这三项不能修改。')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['刷新核对'])
    expect(page.findAll('.btn-secondary').map(button => button.text())).toEqual(['重新提交'])
    expect(storedKeys()).toEqual([])

    await page.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(createEquipment).toHaveBeenCalledTimes(2)
    expect(createEquipment.mock.calls[1]![0]).toEqual({ assetCode: 'TM-01', name: '跑步机 01', location: '一楼有氧区' })
    expect(router.currentRoute.value.path).toBe('/equipment/9007199254740993')
    expect((page.vm as unknown as { $: { isUnmounted: boolean } }).$.isUnmounted).toBe(true)
  })

  it('「重新提交」遇 409 先核对：查到同值记录进找到面板，不走首次 409 的可编辑冲突流程', async () => {
    const createEquipment = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockRejectedValueOnce(failure(409, '资产编号已存在'))
    const listEquipment = vi.fn()
      .mockResolvedValueOnce({ items: [], total: 0, page: 1, pageSize: 100 })
      .mockResolvedValueOnce({ items: [TREADMILL], total: 1, page: 1, pageSize: 100 })
    const { page } = await mountCreate({ createEquipment, listEquipment })
    await Promise.all(fill(page, 'TM-01', '跑步机 01', '一楼有氧区'))
    await submit(page)
    expect(page.get('.notice--warn').text()).toContain('还没有查到这个资产编号的器械')

    await page.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(createEquipment).toHaveBeenCalledTimes(2)
    expect(listEquipment).toHaveBeenNthCalledWith(2, { page: 1, pageSize: 100, keyword: 'TM-01' })
    // 重发的 409 不关核对：占用的编号可能正是首次（结果未知的）提交建立的，核对查到同值记录后停在找到面板。
    expect(page.get('.notice--warn .notice__title').text()).toBe('找到一件编号、名称与位置都一致的器械')
    expect(page.text()).not.toContain('请换一个资产编号后再提交。')
    expect(page.get('#equipment-asset-code').attributes('readonly')).toBeDefined()
  })

  it('「重新提交」遇 409 先核对：查到异值记录进冲突面板', async () => {
    const createEquipment = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockRejectedValueOnce(failure(409, '资产编号已存在'))
    const listEquipment = vi.fn()
      .mockResolvedValueOnce({ items: [], total: 0, page: 1, pageSize: 100 })
      .mockResolvedValueOnce({ items: [{ ...TREADMILL, name: '旧跑步机' }], total: 1, page: 1, pageSize: 100 })
    const { page } = await mountCreate({ createEquipment, listEquipment })
    await Promise.all(fill(page, 'TM-01', '跑步机 01', '一楼有氧区'))
    await submit(page)
    await page.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(page.get('.notice--err').text()).toContain('已有同编号的器械（名称「旧跑步机」')
    expect(page.get('#equipment-asset-code').attributes('readonly')).toBeDefined()
    expect(page.text()).not.toContain('请换一个资产编号后再提交。')
  })

  it('「重新提交」遇 409 先核对：查不到停在待核实面板', async () => {
    const createEquipment = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockRejectedValueOnce(failure(409, '资产编号已存在'))
    const listEquipment = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 100 })
    const { page } = await mountCreate({ createEquipment, listEquipment })
    await Promise.all(fill(page, 'TM-01', '跑步机 01', '一楼有氧区'))
    await submit(page)
    await page.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(page.get('.notice--warn .notice__title').text()).toBe('录入结果待核实')
    expect(page.get('.notice--warn').text()).toContain('还没有查到这个资产编号的器械')
    expect(page.get('#equipment-asset-code').attributes('readonly')).toBeDefined()
  })

  it('核对请求失败：说明暂时无法查询，停面板；点「刷新核对」查到同值记录进找到面板', async () => {
    const createEquipment = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify'))
    const listEquipment = vi.fn()
      .mockRejectedValueOnce(new TypeError('adapter crashed'))
      .mockResolvedValueOnce({ items: [TREADMILL], total: 1, page: 1, pageSize: 100 })
    const { page, router } = await mountCreate({ createEquipment, listEquipment })
    await Promise.all(fill(page, 'TM-01', '跑步机 01', '一楼有氧区'))
    await submit(page)
    expect(page.get('.notice--warn').text()).toContain('暂时无法查询，请稍后再试。')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['刷新核对'])

    await page.findAll('button').find(button => button.text() === '刷新核对')!.trigger('click')
    await flushPromises()
    expect(page.get('.notice--warn .notice__title').text()).toBe('找到一件编号、名称与位置都一致的器械')
    await page.findAll('button').find(button => button.text() === '查看该器械')!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/equipment/9007199254740993')
  })

  it('2xx 但响应体不是器械对象：按结果未知停在待核实面板，输入冻结', async () => {
    const createEquipment = vi.fn().mockResolvedValue(null)
    const listEquipment = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 100 })
    const { page, router } = await mountCreate({ createEquipment, listEquipment })
    await Promise.all(fill(page, 'TM-01', '跑步机 01', '一楼有氧区'))
    await submit(page)
    expect(router.currentRoute.value.path).toBe('/admin/equipment/new')
    expect(page.get('.notice--warn').text()).toContain('录入结果待核实')
    expect(page.get('#equipment-asset-code').attributes('readonly')).toBeDefined()
  })

  it('核对翻页：第一页没有时按 pageSize=100 继续查下一页，翻完没有就是未查到', async () => {
    const createEquipment = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify'))
    const listEquipment = vi.fn()
      .mockResolvedValueOnce({ items: Array.from({ length: 100 }, (_, index) => ({ ...TREADMILL, id: String(index + 1), assetCode: `EQ-${index + 1}` })), total: 120, page: 1, pageSize: 100 })
      .mockResolvedValueOnce({ items: [TREADMILL], total: 120, page: 2, pageSize: 100 })
    const { page, router } = await mountCreate({ createEquipment, listEquipment })
    await Promise.all(fill(page, 'TM-01', '跑步机 01', '一楼有氧区'))
    await submit(page)
    expect(listEquipment).toHaveBeenNthCalledWith(1, { page: 1, pageSize: 100, keyword: 'TM-01' })
    expect(listEquipment).toHaveBeenNthCalledWith(2, { page: 2, pageSize: 100, keyword: 'TM-01' })
    // 翻页查到的是与提交同值的记录：进找到面板，不自动跳转。
    expect(router.currentRoute.value.path).toBe('/admin/equipment/new')
    expect(page.get('.notice--warn .notice__title').text()).toBe('找到一件编号、名称与位置都一致的器械')
    await page.findAll('button').find(button => button.text() === '查看该器械')!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/equipment/9007199254740993')
  })

  it('409 核对在途时用户改了资产编号：核对结果不写页面，不复活提示与链接', async () => {
    const pendingList = deferred<{ items: EquipmentView[]; total: number; page: number; pageSize: number }>()
    const createEquipment = vi.fn().mockRejectedValue(failure(409, '资产编号已存在'))
    const listEquipment = vi.fn().mockReturnValue(pendingList.promise)
    const { page } = await mountCreate({ createEquipment, listEquipment })
    await Promise.all(fill(page, 'TM-01', '跑步机 01', '一楼有氧区'))
    await submit(page)
    expect(page.get('.notice--err').text()).toContain('资产编号已存在')

    // 核对还在途时改编号：提示与链接被 watch 撤下，迟到的核对结果针对的是旧编号，不再写回。
    await page.get('#equipment-asset-code').setValue('TM-02')
    expect(page.find('.notice').exists()).toBe(false)
    pendingList.resolve({ items: [EXISTING], total: 1, page: 1, pageSize: 100 })
    await flushPromises()
    expect(page.find('.notice').exists()).toBe(false)
    expect(page.text()).not.toContain('查看已有器械')
  })

  it('核对响应的 total 形状不对：停止翻页，按核对失败处理', async () => {
    // 409 的核对失败：不影响 409 提示本身，不给链接，也不继续翻页。
    const conflict = await mountCreate({
      createEquipment: vi.fn().mockRejectedValue(failure(409, '资产编号已存在')),
      listEquipment: vi.fn().mockResolvedValue({ items: [EXISTING], total: 'many' as unknown as number, page: 1, pageSize: 100 }),
    })
    await Promise.all(fill(conflict.page, 'TM-01', '跑步机 01', '一楼有氧区'))
    await submit(conflict.page)
    expect(conflict.listEquipment).toHaveBeenCalledTimes(1)
    expect(conflict.page.get('.notice--err').text()).toContain('资产编号已存在')
    expect(conflict.page.get('.notice--err').find('a').exists()).toBe(false)

    // 结果未知的核对：停在待核实面板，说明暂时无法查询，同样不翻页。
    const verifying = await mountCreate({
      createEquipment: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify')),
      listEquipment: vi.fn().mockResolvedValue({ items: [], total: undefined as unknown as number, page: 1, pageSize: 100 }),
    })
    await Promise.all(fill(verifying.page, 'TM-01', '跑步机 01', '一楼有氧区'))
    await submit(verifying.page)
    expect(verifying.listEquipment).toHaveBeenCalledTimes(1)
    expect(verifying.page.get('.notice--warn').text()).toContain('暂时无法查询，请稍后再试。')
  })

  it('离开确认：表单有内容时弹出对话框，继续填写留在页面，放弃后才离开；空表单与待核实直接离开', async () => {
    const { page, router } = await mountCreate()
    await Promise.all(fill(page, 'TM-01', '跑步机 01', '一楼有氧区'))
    const staying = router.push('/admin/equipment')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/equipment/new')
    const dialog = page.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('放弃已填写的内容？')
    expect(dialog.get('.dialog__message').text()).toBe('资产编号、名称和位置还没有录入，返回后需要重新填写。')
    await dialog.findAll('button').find(button => button.text() === '继续填写')!.trigger('click')
    await staying
    expect(router.currentRoute.value.path).toBe('/admin/equipment/new')
    expect(page.find('dialog').exists()).toBe(false)

    const leaving = router.push('/admin/equipment')
    await flushPromises()
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await leaving
    expect(router.currentRoute.value.path).toBe('/admin/equipment')

    // 空表单直接离开。
    const empty = await mountCreate()
    await empty.router.push('/admin/equipment')
    expect(empty.router.currentRoute.value.path).toBe('/admin/equipment')

    // 待核实状态直接离开。
    const pending = await mountCreate({
      createEquipment: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify')),
      listEquipment: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 100 }),
    })
    await Promise.all(fill(pending.page, 'TM-01', '跑步机 01', '一楼有氧区'))
    await submit(pending.page)
    expect(pending.page.get('.notice--warn').text()).toContain('录入结果待核实')
    await pending.router.push('/admin/equipment')
    expect(pending.router.currentRoute.value.path).toBe('/admin/equipment')
    expect(storedKeys()).toEqual([])
  })

  it('全局跳转不弹离开确认：表单有内容时跳登录页或服务不可用页照常进行', async () => {
    for (const name of ['login', 'unavailable']) {
      const { page, router } = await mountCreate()
      await Promise.all(fill(page, 'TM-01', '跑步机 01', '一楼有氧区'))
      await router.push({ name })
      await flushPromises()
      // 全局处理发起的跳转直接放行：没有确认对话框，路由到达目标页。
      expect(router.currentRoute.value.name).toBe(name)
      expect(page.find('dialog').exists()).toBe(false)
      expect(page.exists()).toBe(false)
    }
  })


  it('提交在途时离开页面，请求在卸载后才成功：不再写页面，器械缓存照样失效，也不写待核实记录', async () => {
    const pending = deferred<EquipmentView>()
    const createEquipment = vi.fn().mockReturnValue(pending.promise)
    const { root, page, router, queryClient } = await mountCreate({ createEquipment })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await Promise.all(fill(page, 'TM-01', '跑步机 01', '一楼有氧区'))
    page.get('form').trigger('submit')
    await flushPromises()
    expect(createEquipment).toHaveBeenCalledTimes(1)

    // 提交中直接离开（不弹离开确认），页面卸载。
    await router.push('/admin/equipment')
    expect(router.currentRoute.value.path).toBe('/admin/equipment')
    expect((page.vm as unknown as { $: { isUnmounted: boolean } }).$.isUnmounted).toBe(true)

    // 请求随后成功：只失效缓存，不写存储，也不会再发第二次 POST。
    pending.resolve(TREADMILL)
    await flushPromises()
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '4'] })
    expect(storedKeys()).toEqual([])
    expect(root.findComponent(EquipmentCreatePage).exists()).toBe(false)
  })
})
