import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import axios from 'axios'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import EquipmentEditPage from '../../src/features/equipment/pages/EquipmentEditPage.vue'
import { appContextKey } from '../../src/app/context'
import { equipmentApiKey, type EquipmentApi, type EquipmentUpdateInput, type EquipmentView } from '../../src/features/equipment/api'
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
const UPDATED = '2026-12-01T08:00:00Z'
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const TREADMILL: EquipmentView = { id: '9007199254740993', assetCode: 'TM-01', name: '跑步机 01', location: '一楼有氧区', status: 'available', createdAt: CREATED, updatedAt: UPDATED }
const RENAMED: EquipmentView = { ...TREADMILL, name: '跑步机 02', location: '二楼力量区' }

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', fields?: string[]) {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId: null, fields }, status)
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((done, fail) => { resolve = done; reject = fail })
  return { promise, resolve, reject }
}

interface Harness {
  root: VueWrapper
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  getEquipment: ReturnType<typeof vi.fn>
  updateEquipment: ReturnType<typeof vi.fn>
}

interface MountOptions {
  getEquipment?: ReturnType<typeof vi.fn>
  updateEquipment?: ReturnType<typeof vi.fn>
}

async function mountEdit(url = '/admin/equipment/9007199254740993/edit', options: MountOptions = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/equipment/:equipmentId/edit', component: EquipmentEditPage },
      { path: '/equipment/:equipmentId', component: { template: '<div>详情 {{ $route.params.equipmentId }}</div>' } },
      { path: '/admin/equipment', component: { template: '<div>器械管理</div>' } },
      { path: '/login', name: 'login', component: { template: '<div>登录</div>' } },
      { path: '/service-unavailable', name: 'unavailable', component: { template: '<div>服务不可用</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const getEquipment = options.getEquipment ?? vi.fn().mockResolvedValue(TREADMILL)
  const updateEquipment = options.updateEquipment ?? vi.fn()
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [equipmentApiKey as symbol]: { getEquipment, updateEquipment } as unknown as EquipmentApi,
        [appContextKey as symbol]: { auth: reactive({ actor: ADMIN }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { root: wrapper, page: wrapper.findComponent(EquipmentEditPage), router, queryClient, getEquipment, updateEquipment }
}

async function save(page: VueWrapper): Promise<void> {
  await page.get('form').trigger('submit')
  await flushPromises()
}

describe('修改器械资料页（模拟响应）', () => {
  it('加载后回填名称与位置，资产编号只读行按「标签 → 说明 → 值」排布；「保存」是本页唯一的主按钮', async () => {
    const { page } = await mountEdit()
    expect(page.get('form').attributes('aria-label')).toBe('修改器械资料')
    const readonlyField = page.get('.field')
    expect(readonlyField.get('.field__label').text()).toBe('资产编号')
    expect(readonlyField.get('.field__hint').text()).toBe('资产编号建档后不能修改。')
    expect(readonlyField.get('.field__value').text()).toBe('TM-01')
    // 只读行与同表单其他字段一致：说明在值的上方（标签 → 说明 → 值）。
    expect(readonlyField.get('.field__hint').element.previousElementSibling?.textContent).toBe('资产编号')
    expect(readonlyField.get('.field__value').element.previousElementSibling?.textContent).toBe('资产编号建档后不能修改。')
    expect((page.get('#equipment-name').element as HTMLInputElement).value).toBe('跑步机 01')
    expect((page.get('#equipment-location').element as HTMLInputElement).value).toBe('一楼有氧区')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['保存'])
    expect(page.get('a.btn-secondary').text()).toBe('取消')
    expect(page.get('a.btn-secondary').attributes('href')).toBe('/equipment/9007199254740993')
    expect(page.get('.back').text()).toBe('返回器械详情')
    expect(page.get('.form .footnote').text()).toBe('只改名称或位置其中一项也可以保存。')
  })

  it('回填后未改动：离开不弹确认对话框；有改动时弹出，放弃后才离开', async () => {
    const untouched = await mountEdit()
    await untouched.router.push('/admin/equipment')
    expect(untouched.router.currentRoute.value.path).toBe('/admin/equipment')
    expect(untouched.page.find('dialog').exists()).toBe(false)

    const { page, router } = await mountEdit()
    await page.get('#equipment-name').setValue('跑步机 02')
    const staying = router.push('/admin/equipment')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/equipment/9007199254740993/edit')
    const dialog = page.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('放弃已填写的内容？')
    expect(dialog.get('.dialog__message').text()).toBe('名称和位置还没有保存，返回后需要重新填写。')
    await dialog.findAll('button').find(button => button.text() === '继续填写')!.trigger('click')
    await staying
    expect(router.currentRoute.value.path).toBe('/admin/equipment/9007199254740993/edit')

    const leaving = router.push('/admin/equipment')
    await flushPromises()
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await leaving
    expect(router.currentRoute.value.path).toBe('/admin/equipment')
  })

  it('全局跳转不弹离开确认：改动未保存时跳登录页或服务不可用页照常进行', async () => {
    for (const name of ['login', 'unavailable']) {
      const { page, router } = await mountEdit()
      await page.get('#equipment-name').setValue('跑步机 02')
      await router.push({ name })
      await flushPromises()
      // 全局处理发起的跳转直接放行：没有确认对话框，路由到达目标页。
      expect(router.currentRoute.value.name).toBe(name)
      expect(page.find('dialog').exists()).toBe(false)
      expect(page.exists()).toBe(false)
    }
  })

  it('整页刷新拦截：改动未保存时 beforeunload 被取消；回填后未改动与待核实面板下不拦', async () => {
    const dirty = await mountEdit()
    await dirty.page.get('#equipment-name').setValue('跑步机 02')
    const dirtyEvent = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(dirtyEvent)
    expect(dirtyEvent.defaultPrevented).toBe(true)
    dirty.root.unmount()

    const clean = await mountEdit()
    const cleanEvent = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(cleanEvent)
    expect(cleanEvent.defaultPrevented).toBe(false)
    clean.root.unmount()

    const pending = await mountEdit(undefined, {
      updateEquipment: vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify')),
      getEquipment: vi.fn().mockResolvedValue(TREADMILL),
    })
    await pending.page.get('#equipment-name').setValue('跑步机 02')
    await save(pending.page)
    expect(pending.page.get('.notice--warn').text()).toContain('保存结果待核实')
    const pendingEvent = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(pendingEvent)
    expect(pendingEvent.defaultPrevented).toBe(false)
    pending.root.unmount()
  })

  it('前端校验：清空名称提示必填，不发请求；改动后错误消失', async () => {
    const { page, updateEquipment } = await mountEdit()
    await page.get('#equipment-name').setValue('  ')
    await save(page)
    expect(page.get('#equipment-name-error').text()).toBe('请填写名称。')
    expect(updateEquipment).not.toHaveBeenCalled()
    await page.get('#equipment-name').setValue('跑步机 02')
    expect(page.find('#equipment-name-error').exists()).toBe(false)
  })

  it('保存中：按钮禁用并显示「正在保存…」，输入只读；成功后进入结果态并让器械缓存失效', async () => {
    const pending = deferred<EquipmentView>()
    const updateEquipment = vi.fn().mockReturnValue(pending.promise)
    // 挂载回填用旧资料；保存成功让缓存失效后详情查询重取，拿到的是新资料。
    const getEquipment = vi.fn().mockResolvedValueOnce(TREADMILL).mockResolvedValue(RENAMED)
    const { page, queryClient } = await mountEdit(undefined, { updateEquipment, getEquipment })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.get('#equipment-name').setValue(' 跑步机 02 ')
    await page.get('#equipment-location').setValue(' 二楼力量区 ')
    page.get('form').trigger('submit')
    await flushPromises()
    expect(updateEquipment).toHaveBeenCalledWith('9007199254740993', { name: '跑步机 02', location: '二楼力量区' } satisfies EquipmentUpdateInput)
    expect(page.get('button[type="submit"]').text()).toBe('正在保存…')
    expect(page.get('#equipment-name').attributes('readonly')).toBeDefined()

    pending.resolve(RENAMED)
    await flushPromises()
    expect(page.find('form').exists()).toBe(false)
    const result = page.get('.result-block')
    expect(result.attributes('aria-label')).toBe('保存结果')
    expect(result.get('.notice--ok').text()).toContain('资料已保存')
    expect(result.text()).toContain('名称与位置已保存，当前值如下。')
    expect(result.findAll('dl.kv dd').map(dd => dd.text())).toEqual(['跑步机 02', '二楼力量区'])
    expect(result.findAll('.btn-primary').map(button => button.text())).toEqual(['查看器械详情'])
    expect(result.get('a.btn-primary').attributes('href')).toBe('/equipment/9007199254740993')
    expect(result.get('a.btn-secondary').text()).toBe('返回器械管理')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '4'] })
    expect(queryClient.getQueryData(['equipment', '4', 'detail', '9007199254740993'])).toEqual(RENAMED)
  })

  it('PUT 在途时详情缓存被后台刷新写过：成功后不写入响应里的资料，重新读取当前资料并以它进入结果态', async () => {
    const pending = deferred<EquipmentView>()
    const reread = deferred<EquipmentView>()
    // 响应是保存当时的资料：名称已改，位置还是提交时的旧位置。
    const response: EquipmentView = { ...TREADMILL, name: '跑步机 02' }
    // 另一位管理员在 PUT 在途期间改了位置：重新读取与之后的重取都带回这份当前资料。
    const current: EquipmentView = { ...TREADMILL, name: '跑步机 02', location: '二楼力量区' }
    // 详情请求依次是：挂载回填、保存成功后的重新读取、确认后失效缓存触发的重取。
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockReturnValueOnce(reread.promise)
      .mockResolvedValue(current)
    const updateEquipment = vi.fn().mockReturnValue(pending.promise)
    const { page, queryClient } = await mountEdit(undefined, { getEquipment, updateEquipment })
    const detailKey = ['equipment', '4', 'detail', '9007199254740993'] as const
    const setQueryData = vi.spyOn(queryClient, 'setQueryData')
    await page.get('#equipment-name').setValue('跑步机 02')
    page.get('form').trigger('submit')
    await flushPromises()
    expect(updateEquipment).toHaveBeenCalledTimes(1)

    // PUT 在途：窗口重新聚焦触发的后台刷新把另一位管理员改过的新位置写进了详情缓存。
    queryClient.setQueryData(detailKey, { ...TREADMILL, location: '二楼力量区' })
    await flushPromises()
    setQueryData.mockClear()
    pending.resolve(response)
    await flushPromises()
    // 响应里的资料没有写进缓存；重新读取期间页面保持只读。
    expect(setQueryData).not.toHaveBeenCalledWith(detailKey, response)
    expect(getEquipment).toHaveBeenCalledTimes(2)
    expect(page.get('button[type="submit"]').text()).toBe('正在保存…')
    expect(page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect(page.get('#equipment-name').attributes('readonly')).toBeDefined()

    // 重新读取带回当前资料：结果面板显示的是它，不是响应里的旧位置。
    reread.resolve(current)
    await flushPromises()
    expect(page.find('form').exists()).toBe(false)
    const result = page.get('.result-block')
    expect(result.text()).toContain('名称与位置已保存，当前值如下。')
    expect(result.text()).not.toContain('最新资料暂时读取失败')
    expect(result.findAll('dl.kv dd').map(dd => dd.text())).toEqual(['跑步机 02', '二楼力量区'])
    expect(queryClient.getQueryData(detailKey)).toEqual(current)
  })

  it('PUT 在途时缓存被写过且重新读取失败：仍进入成功态，显示响应里的资料并说明最新资料读取失败', async () => {
    const pending = deferred<EquipmentView>()
    // 响应是保存当时的资料：位置还是提交时的旧位置。
    const response: EquipmentView = { ...TREADMILL, name: '跑步机 02' }
    // PUT 在途期间后台刷新带进缓存的资料：位置已是另一位管理员改过的新值。
    const concurrent: EquipmentView = { ...TREADMILL, location: '二楼力量区' }
    // 详情请求依次是：挂载回填，之后（保存成功后的重新读取、确认后失效缓存触发的重取）都失败。
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockRejectedValue(new TypeError('adapter crashed'))
    const updateEquipment = vi.fn().mockReturnValue(pending.promise)
    const { page, queryClient } = await mountEdit(undefined, { getEquipment, updateEquipment })
    const detailKey = ['equipment', '4', 'detail', '9007199254740993'] as const
    const setQueryData = vi.spyOn(queryClient, 'setQueryData')
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.get('#equipment-name').setValue('跑步机 02')
    page.get('form').trigger('submit')
    await flushPromises()
    queryClient.setQueryData(detailKey, concurrent)
    await flushPromises()
    setQueryData.mockClear()

    pending.resolve(response)
    await flushPromises()
    expect(page.find('form').exists()).toBe(false)
    const result = page.get('.result-block')
    expect(result.get('.notice--ok .notice__title').text()).toBe('资料已保存')
    expect(result.text()).toContain('保存已生效，最新资料暂时读取失败，下面显示的是保存当时的资料。')
    expect(result.text()).not.toContain('当前值如下')
    expect(result.findAll('dl.kv dd').map(dd => dd.text())).toEqual(['跑步机 02', '一楼有氧区'])
    // 响应里的资料没有盖掉缓存里更新的那份；保存已生效，器械查询照样失效（重取同样失败，上方给出刷新失败的提示）。
    expect(setQueryData).not.toHaveBeenCalledWith(detailKey, response)
    expect(queryClient.getQueryData(detailKey)).toEqual(concurrent)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '4'] })
    expect(getEquipment).toHaveBeenCalledTimes(3)
    expect(page.text()).toContain('器械资料刷新失败')
  })

  it('保存成功后的重新读取期间离开页面：不写页面状态，保存照样让器械缓存失效', async () => {
    const pending = deferred<EquipmentView>()
    const reread = deferred<EquipmentView>()
    const response: EquipmentView = { ...TREADMILL, name: '跑步机 02' }
    // 详情请求依次是：挂载回填、保存成功后的重新读取（在途时页面离开）。
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockReturnValueOnce(reread.promise)
    const updateEquipment = vi.fn().mockReturnValue(pending.promise)
    const { root, page, router, queryClient } = await mountEdit(undefined, { getEquipment, updateEquipment })
    const detailKey = ['equipment', '4', 'detail', '9007199254740993'] as const
    const setQueryData = vi.spyOn(queryClient, 'setQueryData')
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.get('#equipment-name').setValue('跑步机 02')
    page.get('form').trigger('submit')
    await flushPromises()
    queryClient.setQueryData(detailKey, { ...TREADMILL, location: '二楼力量区' })
    await flushPromises()
    setQueryData.mockClear()

    pending.resolve(response)
    await flushPromises()
    expect(getEquipment).toHaveBeenCalledTimes(2)
    // 重新读取在途时离开页面（提交中不弹离开确认），页面卸载。
    await router.push('/admin/equipment')
    expect((page.vm as unknown as { $: { isUnmounted: boolean } }).$.isUnmounted).toBe(true)

    reread.resolve({ ...TREADMILL, name: '跑步机 02', location: '二楼力量区' })
    await flushPromises()
    expect(setQueryData).not.toHaveBeenCalled()
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '4'] })
    expect(root.findComponent(EquipmentEditPage).exists()).toBe(false)
  })

  it('422 字段错误按 fields 显示在对应字段下并保留输入；对不上时表单级提示', async () => {
    const updateEquipment = vi.fn()
      .mockRejectedValueOnce(failure(422, '请求字段格式不正确', 'continue', ['location']))
      .mockRejectedValueOnce(failure(422, '名称包含不允许的字符'))
    const { page } = await mountEdit(undefined, { updateEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')
    await save(page)
    expect(page.get('#equipment-location-error').text()).toBe('请求字段格式不正确')
    expect(page.find('.notice').exists()).toBe(false)
    expect((page.get('#equipment-name').element as HTMLInputElement).value).toBe('跑步机 02')

    await save(page)
    expect(page.get('.notice--err').text()).toBe('名称包含不允许的字符')
    expect(page.get('#equipment-name').attributes('readonly')).toBeUndefined()
  })

  it('只改名称时后台刷新改了位置：未改动的位置跟随新值，提交体的位置取新值', async () => {
    const updateEquipment = vi.fn().mockResolvedValue(RENAMED)
    const { page, queryClient } = await mountEdit(undefined, { updateEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')
    // 后台刷新把详情缓存换成新位置：位置没有被用户改过，表单跟随。
    queryClient.setQueryData(['equipment', '4', 'detail', '9007199254740993'], { ...TREADMILL, location: '二楼力量区' })
    await flushPromises()
    expect((page.get('#equipment-location').element as HTMLInputElement).value).toBe('二楼力量区')
    await save(page)
    expect(updateEquipment).toHaveBeenCalledWith('9007199254740993', { name: '跑步机 02', location: '二楼力量区' } satisfies EquipmentUpdateInput)
  })

  it('两边都改了同一字段：提示冲突且不发请求，「以我的修改保存」清标志后按表单值提交', async () => {
    const updateEquipment = vi.fn().mockResolvedValue(RENAMED)
    const { page, queryClient, updateEquipment: called } = await mountEdit(undefined, { updateEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')
    queryClient.setQueryData(['equipment', '4', 'detail', '9007199254740993'], { ...TREADMILL, name: '别人的跑步机' })
    await flushPromises()
    const notice = page.get('.notice--err')
    expect(notice.get('.notice__title').text()).toBe('保存前请先处理冲突')
    expect(notice.text()).toContain('名称已被他人改为「别人的跑步机」，您改成了「跑步机 02」。')
    // 有未处理的冲突字段时提交被拦下：不发请求，主按钮让位给冲突提示条里的「以我的修改保存」。
    await save(page)
    expect(called).not.toHaveBeenCalled()
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['以我的修改保存'])

    await notice.findAll('button').find(button => button.text() === '以我的修改保存')!.trigger('click')
    await flushPromises()
    expect(called).toHaveBeenCalledWith('9007199254740993', { name: '跑步机 02', location: '一楼有氧区' } satisfies EquipmentUpdateInput)
    expect(page.get('.result-block .notice--ok').text()).toContain('资料已保存')
  })

  it('「放弃我的修改」：冲突字段恢复服务端值并解除冲突；此时表单与服务端值相同，保存不发请求', async () => {
    const updateEquipment = vi.fn().mockResolvedValue({ ...TREADMILL, name: '别人的跑步机' })
    const { page, queryClient } = await mountEdit(undefined, { updateEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')
    queryClient.setQueryData(['equipment', '4', 'detail', '9007199254740993'], { ...TREADMILL, name: '别人的跑步机' })
    await flushPromises()
    await page.get('.notice--err').findAll('button').find(button => button.text() === '放弃我的修改')!.trigger('click')
    await flushPromises()
    expect(page.find('.notice--err').exists()).toBe(false)
    expect((page.get('#equipment-name').element as HTMLInputElement).value).toBe('别人的跑步机')
    // 放弃后名称与位置都等于当前服务端值：没有需要保存的改动，不发请求。
    await save(page)
    expect(updateEquipment).not.toHaveBeenCalled()
    expect(page.get('.notice--info').text()).toBe('名称和位置与当前资料相同，没有需要保存的改动。')
  })

  it('草稿改成 B、刷新也带回 B：不算冲突，保存可用，提交发出的名称是 B', async () => {
    const updateEquipment = vi.fn().mockResolvedValue(RENAMED)
    const { page, queryClient } = await mountEdit(undefined, { updateEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')
    queryClient.setQueryData(['equipment', '4', 'detail', '9007199254740993'], { ...TREADMILL, name: '跑步机 02' })
    await flushPromises()
    expect(page.find('.notice--err').exists()).toBe(false)
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['保存'])
    // 草稿已经等于服务端值：保存不发请求，表单顶部说明没有需要保存的改动。
    await save(page)
    expect(updateEquipment).not.toHaveBeenCalled()
    expect(page.get('.notice--info').text()).toBe('名称和位置与当前资料相同，没有需要保存的改动。')
  })

  it('记下冲突后把草稿改成服务端值：冲突清除，保存恢复可用（草稿已等于服务端值时不发请求）', async () => {
    const updateEquipment = vi.fn().mockResolvedValue(RENAMED)
    const { page, queryClient } = await mountEdit(undefined, { updateEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')
    queryClient.setQueryData(['equipment', '4', 'detail', '9007199254740993'], { ...TREADMILL, name: '别人的跑步机' })
    await flushPromises()
    expect(page.find('.notice--err').exists()).toBe(true)
    await page.get('#equipment-name').setValue('别人的跑步机')
    await flushPromises()
    expect(page.find('.notice--err').exists()).toBe(false)
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['保存'])
    await save(page)
    expect(updateEquipment).not.toHaveBeenCalled()
    expect(page.get('.notice--info').text()).toBe('名称和位置与当前资料相同，没有需要保存的改动。')
  })

  it('草稿只多了首尾空白：提交时发出的仍是服务端值，不算改动，离开页面不弹确认对话框', async () => {
    const { page, router } = await mountEdit()
    await page.get('#equipment-name').setValue(' 跑步机 01 ')
    await router.push('/admin/equipment')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/equipment')
    expect(page.find('dialog').exists()).toBe(false)
  })

  it('草稿只多了首尾空白、后台刷新改了这个字段：不记冲突，草稿跟随新值，随后只改位置可以保存', async () => {
    const saved: EquipmentView = { ...TREADMILL, name: '别人的跑步机', location: '三楼动感单车区' }
    const updateEquipment = vi.fn().mockResolvedValue(saved)
    const { page, queryClient } = await mountEdit(undefined, { updateEquipment })
    await page.get('#equipment-name').setValue(' 跑步机 01 ')
    // 名称没有被用户改过（提交时发出的仍是原值）：后台刷新把名称改成别人的，草稿直接跟随，不记冲突。
    queryClient.setQueryData(['equipment', '4', 'detail', '9007199254740993'], { ...TREADMILL, name: '别人的跑步机' })
    await flushPromises()
    expect(page.find('.notice--err').exists()).toBe(false)
    expect((page.get('#equipment-name').element as HTMLInputElement).value).toBe('别人的跑步机')
    // 随后只改位置：保存照常可用，不会被名称上的冲突拦下，提交体的名称取跟随后的服务端值。
    await page.get('#equipment-location').setValue('三楼动感单车区')
    await save(page)
    expect(updateEquipment).toHaveBeenCalledTimes(1)
    expect(updateEquipment).toHaveBeenCalledWith('9007199254740993', { name: '别人的跑步机', location: '三楼动感单车区' } satisfies EquipmentUpdateInput)
    expect(page.get('.result-block .notice--ok').text()).toContain('资料已保存')
  })

  it('草稿修剪后是另一个名称、后台刷新也改了这个字段：照常记冲突；改成带首尾空白的服务端值后冲突清除', async () => {
    const { page, queryClient } = await mountEdit()
    await page.get('#equipment-name').setValue(' 跑步机 02 ')
    queryClient.setQueryData(['equipment', '4', 'detail', '9007199254740993'], { ...TREADMILL, name: '别人的跑步机' })
    await flushPromises()
    const notice = page.get('.notice--err')
    expect(notice.get('.notice__title').text()).toBe('保存前请先处理冲突')
    expect(notice.text()).toContain('名称已被他人改为「别人的跑步机」')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['以我的修改保存'])
    // 把草稿改成服务端值（只多了首尾空白）：同样算改回，冲突清除。
    await page.get('#equipment-name').setValue(' 别人的跑步机 ')
    await flushPromises()
    expect(page.find('.notice--err').exists()).toBe(false)
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['保存'])
  })

  it('草稿改成带首尾空白的 B、刷新也带回 B：修剪后与服务端值相同，不算冲突', async () => {
    const updateEquipment = vi.fn().mockResolvedValue(RENAMED)
    const { page, queryClient } = await mountEdit(undefined, { updateEquipment })
    await page.get('#equipment-name').setValue(' 跑步机 02 ')
    queryClient.setQueryData(['equipment', '4', 'detail', '9007199254740993'], { ...TREADMILL, name: '跑步机 02' })
    await flushPromises()
    expect(page.find('.notice--err').exists()).toBe(false)
    // 草稿保留用户输入的首尾空白；提交时发出的名称等于服务端值，没有需要保存的改动。
    expect((page.get('#equipment-name').element as HTMLInputElement).value).toBe(' 跑步机 02 ')
    await save(page)
    expect(updateEquipment).not.toHaveBeenCalled()
    expect(page.get('.notice--info').text()).toBe('名称和位置与当前资料相同，没有需要保存的改动。')
  })

  it('结果未知后核实：名称已是提交值、位置被他人改过（用户没改位置）→ 直接进结果态，位置显示服务端当前值', async () => {
    const verified: EquipmentView = { ...TREADMILL, name: '跑步机 02', location: '二楼力量区' }
    const getEquipment = vi.fn().mockResolvedValueOnce(TREADMILL).mockResolvedValue(verified)
    const updateEquipment = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const { page } = await mountEdit(undefined, { getEquipment, updateEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')
    await save(page)
    expect(page.find('form').exists()).toBe(false)
    expect(page.get('.result-block .notice--ok').text()).toContain('资料已保存')
    expect(page.findAll('dl.kv dd').map(dd => dd.text())).toEqual(['跑步机 02', '二楼力量区'])
    expect(page.findAll('button').map(button => button.text())).not.toContain('重新保存')
  })

  it('结果未知后核实：名称未生效、位置被他人改过（用户没改位置）→ 待核实面板，「重新保存」的位置取跟随后的新值', async () => {
    // 核实取回的视图里名称还是旧名称；「重新保存」成功后服务端返回的是这次保存生效后的资料。
    const verified: EquipmentView = { ...TREADMILL, location: '二楼力量区' }
    const saved: EquipmentView = { ...verified, name: '跑步机 02' }
    const getEquipment = vi.fn().mockResolvedValueOnce(TREADMILL).mockResolvedValueOnce(verified).mockResolvedValue(saved)
    const updateEquipment = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockResolvedValueOnce(saved)
    const { page } = await mountEdit(undefined, { getEquipment, updateEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')
    await save(page)
    expect(page.get('.notice--warn').text()).toContain('保存结果待核实')
    // 位置没被用户改过：核实取回的新位置直接跟随进表单，「重新保存」带的是新值而不是提交时的旧值。
    expect((page.get('#equipment-location').element as HTMLInputElement).value).toBe('二楼力量区')
    await page.findAll('button').find(button => button.text() === '重新保存')!.trigger('click')
    await flushPromises()
    expect(updateEquipment).toHaveBeenCalledTimes(2)
    expect(updateEquipment.mock.calls[1]![1]).toEqual({ name: '跑步机 02', location: '二楼力量区' } satisfies EquipmentUpdateInput)
    // 结果面板显示的是这次保存生效后的名称与位置，不是核实取回的那份。
    expect(page.get('.result-block .notice--ok').text()).toContain('资料已保存')
    expect(page.findAll('dl.kv dd').map(dd => dd.text())).toEqual(['跑步机 02', '二楼力量区'])
  })

  it('结果未知、用户改过的位置核实发现被他人改过：面板里出现冲突提示条，「重新保存」禁用；放弃我的修改后表单等于服务端值，重新保存不发请求', async () => {
    const verified: EquipmentView = { ...TREADMILL, location: '三楼动感单车区' }
    const getEquipment = vi.fn().mockResolvedValueOnce(TREADMILL).mockResolvedValueOnce(verified)
    const updateEquipment = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockResolvedValueOnce(verified)
    const { page } = await mountEdit(undefined, { getEquipment, updateEquipment })
    await page.get('#equipment-location').setValue('二楼力量区')
    await save(page)
    // 待核实面板与冲突提示条同时显示；面板的主按钮是「刷新核对」，冲突条的「以我的修改保存」降为次按钮。
    const notice = page.get('.notice--err')
    expect(notice.get('.notice__title').text()).toBe('保存前请先处理冲突')
    expect(notice.text()).toContain('位置已被他人改为「三楼动感单车区」，您改成了「二楼力量区」。')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['刷新核对'])
    const resave = page.findAll('button').find(button => button.text() === '重新保存')!
    expect(resave.attributes('disabled')).toBeDefined()
    await resave.trigger('click')
    await flushPromises()
    expect(updateEquipment).toHaveBeenCalledTimes(1)

    await notice.findAll('button').find(button => button.text() === '放弃我的修改')!.trigger('click')
    await flushPromises()
    expect(page.find('.notice--err').exists()).toBe(false)
    expect((page.get('#equipment-location').element as HTMLInputElement).value).toBe('三楼动感单车区')
    // 放弃后表单值全部回到服务端值：点「重新保存」不发请求，待核实面板关闭、输入恢复可编辑，
    // 表单顶部说明没有需要保存的改动；主按钮回到「保存」。
    await page.findAll('button').find(button => button.text() === '重新保存')!.trigger('click')
    await flushPromises()
    expect(updateEquipment).toHaveBeenCalledTimes(1)
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(page.get('.notice--info').text()).toBe('名称和位置与当前资料相同，没有需要保存的改动。')
    expect(page.get('#equipment-location').attributes('readonly')).toBeUndefined()
    expect(page.get('#equipment-name-hint').text()).toBe('1～100 个字符，例如「跑步机 01」。')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['保存'])
  })

  it('结果未知、用户改过的位置核实发现被他人改过：「以我的修改保存」直接按用户的位置发 PUT', async () => {
    // 核实取回的视图里位置是另一位管理员改的；「以我的修改保存」成功后服务端返回的是这次保存生效后的资料。
    const verified: EquipmentView = { ...TREADMILL, location: '三楼动感单车区' }
    const saved: EquipmentView = { ...TREADMILL, location: '二楼力量区' }
    const getEquipment = vi.fn().mockResolvedValueOnce(TREADMILL).mockResolvedValueOnce(verified).mockResolvedValue(saved)
    const updateEquipment = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockResolvedValueOnce(saved)
    const { page } = await mountEdit(undefined, { getEquipment, updateEquipment })
    await page.get('#equipment-location').setValue('二楼力量区')
    await save(page)
    const notice = page.get('.notice--err')
    await notice.findAll('button').find(button => button.text() === '以我的修改保存')!.trigger('click')
    await flushPromises()
    expect(updateEquipment).toHaveBeenCalledTimes(2)
    expect(updateEquipment.mock.calls[1]![1]).toEqual({ name: '跑步机 01', location: '二楼力量区' } satisfies EquipmentUpdateInput)
    // 结果面板显示的是这次保存生效后的名称与位置，不是核实取回的那份。
    expect(page.get('.result-block .notice--ok').text()).toContain('资料已保存')
    expect(page.findAll('dl.kv dd').map(dd => dd.text())).toEqual(['跑步机 01', '二楼力量区'])
  })

  it('结果态提示条正文说明名称与位置已保存并列出当前值', async () => {
    const updateEquipment = vi.fn().mockResolvedValue(RENAMED)
    const { page } = await mountEdit(undefined, { updateEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')
    await save(page)
    const result = page.get('.result-block')
    expect(result.get('.notice--ok').text()).toContain('名称与位置已保存，当前值如下。')
    expect(result.findAll('dl.kv dd').map(dd => dd.text())).toEqual(['跑步机 02', '二楼力量区'])
  })

  it('表单值与当前资料相同时点保存：不发请求、不显示「资料已保存」，表单顶部说明没有需要保存的改动', async () => {
    const updateEquipment = vi.fn().mockResolvedValue(RENAMED)
    const { page, updateEquipment: called } = await mountEdit(undefined, { updateEquipment })
    await save(page)
    expect(called).not.toHaveBeenCalled()
    expect(page.find('.result-block').exists()).toBe(false)
    expect(page.text()).not.toContain('资料已保存')
    expect(page.get('.notice--info').text()).toBe('名称和位置与当前资料相同，没有需要保存的改动。')
    // 用户改动任一字段：说明消失。
    await page.get('#equipment-name').setValue('跑步机 02')
    await flushPromises()
    expect(page.find('.notice--info').exists()).toBe(false)
    // 归一化后仍与服务端值相同（只多了首尾空白）：再次提交仍不发请求，说明重新出现。
    await page.get('#equipment-name').setValue(' 跑步机 01 ')
    await flushPromises()
    expect(page.find('.notice--info').exists()).toBe(false)
    await save(page)
    expect(called).not.toHaveBeenCalled()
    expect(page.get('.notice--info').text()).toBe('名称和位置与当前资料相同，没有需要保存的改动。')
    // 有实际改动时照常发请求并进入结果态。
    await page.get('#equipment-name').setValue('跑步机 02')
    await save(page)
    expect(called).toHaveBeenCalledTimes(1)
    expect(page.get('.result-block .notice--ok').text()).toContain('资料已保存')
  })

  it('核对期间详情缓存被并发改写：不写入核对取回的旧视图、表单不跟回旧值，重新读取后按最新值下结论', async () => {
    const concurrent: EquipmentView = { ...TREADMILL, location: '二楼力量区' }
    const fresh: EquipmentView = { ...TREADMILL, name: '跑步机 02', location: '二楼力量区' }
    const verification = deferred<EquipmentView>()
    // 详情请求依次是：挂载回填、核对取回旧位置（核对响应到达前缓存已被并发改写）、重新读取拿到最新值
    // （确认生效后失效缓存触发的重取同样回最新值）。
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockReturnValueOnce(verification.promise)
      .mockResolvedValue(fresh)
    const updateEquipment = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockResolvedValue(RENAMED)
    const { page, queryClient } = await mountEdit(undefined, { getEquipment, updateEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')
    page.get('form').trigger('submit')
    await flushPromises()
    expect(getEquipment).toHaveBeenCalledTimes(2)
    const setQueryData = vi.spyOn(queryClient, 'setQueryData')
    // 核对在途：窗口重新聚焦触发的后台刷新把另一位管理员改过的新位置写进了详情缓存，表单的位置随之跟随。
    queryClient.setQueryData(['equipment', '4', 'detail', '9007199254740993'], concurrent)
    await flushPromises()
    expect((page.get('#equipment-location').element as HTMLInputElement).value).toBe('二楼力量区')
    setQueryData.mockClear()
    // 核对带着旧位置返回：不写入这份旧视图，改为重新读取详情。
    verification.resolve(TREADMILL)
    await flushPromises()
    // 第三次是重新读取，第四次是确认生效后失效缓存触发的重取。
    expect(getEquipment).toHaveBeenCalledTimes(4)
    expect(setQueryData).not.toHaveBeenCalledWith(['equipment', '4', 'detail', '9007199254740993'], TREADMILL)
    expect(queryClient.getQueryData(['equipment', '4', 'detail', '9007199254740993'])).toEqual(fresh)
    // 结论按重新读取的值下：用户要改的名称已是提交值，进入结果态，位置显示服务端当前值。
    expect(page.find('form').exists()).toBe(false)
    expect(page.get('.result-block .notice--ok').text()).toContain('资料已保存')
    expect(page.findAll('dl.kv dd').map(dd => dd.text())).toEqual(['跑步机 02', '二楼力量区'])
    expect(updateEquipment).toHaveBeenCalledTimes(1)
  })

  it('核对期间缓存被并发改写且重新读取失败：停在面板说明暂时无法查询，「重新保存」不可用；刷新核对成功后恢复可用', async () => {
    const concurrent: EquipmentView = { ...TREADMILL, location: '二楼力量区' }
    const verification = deferred<EquipmentView>()
    const reread = deferred<EquipmentView>()
    // 详情请求依次是：挂载回填、核对（返回旧视图）、重新读取（失败）、之后「刷新核对」取回尚未生效的视图。
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockReturnValueOnce(verification.promise)
      .mockReturnValueOnce(reread.promise)
      .mockResolvedValue({ ...TREADMILL, location: '二楼力量区' })
    const updateEquipment = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockResolvedValue({ ...TREADMILL, name: '跑步机 02', location: '二楼力量区' })
    const { page, queryClient } = await mountEdit(undefined, { getEquipment, updateEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')
    page.get('form').trigger('submit')
    await flushPromises()
    queryClient.setQueryData(['equipment', '4', 'detail', '9007199254740993'], concurrent)
    await flushPromises()
    verification.resolve(TREADMILL)
    await flushPromises()
    expect(getEquipment).toHaveBeenCalledTimes(3)
    // 重新读取期间仍是核对中。
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['正在核对…'])
    reread.reject(new TypeError('adapter crashed'))
    await flushPromises()
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('暂时无法查询，请稍后再试。')
    expect(warn.text()).toContain('核对期间资料被别处更新过，重新核对成功前不能重新保存。')
    const resave = page.findAll('button').find(button => button.text() === '重新保存')!
    expect(resave.attributes('disabled')).toBeDefined()
    await resave.trigger('click')
    await flushPromises()
    expect(updateEquipment).toHaveBeenCalledTimes(1)
    expect(queryClient.getQueryData(['equipment', '4', 'detail', '9007199254740993'])).toEqual(concurrent)
    // 「刷新核对」成功（这次没有并发改写）：说明撤掉，「重新保存」恢复可用，按表单值发请求。
    await page.findAll('button').find(button => button.text() === '刷新核对')!.trigger('click')
    await flushPromises()
    expect(getEquipment).toHaveBeenCalledTimes(4)
    expect(page.get('.notice--warn').text()).toContain('刚刚核对过，这次保存还没有生效。')
    expect(page.get('.notice--warn').text()).not.toContain('核对期间资料被别处更新过')
    await page.findAll('button').find(button => button.text() === '重新保存')!.trigger('click')
    await flushPromises()
    expect(updateEquipment).toHaveBeenCalledTimes(2)
    expect(updateEquipment.mock.calls[1]![1]).toEqual({ name: '跑步机 02', location: '二楼力量区' } satisfies EquipmentUpdateInput)
    expect(page.get('.result-block .notice--ok').text()).toContain('资料已保存')
  })

  it('核实在途时另有一个详情读取没返回：写入核实视图前取消它，迟到的旧值不会盖回缓存与表单', async () => {
    const staleRead = deferred<EquipmentView>()
    const verification = deferred<EquipmentView>()
    // 核实取回的视图：名称已被另一位管理员改过，用户要改的位置还没有生效。
    const verified: EquipmentView = { ...TREADMILL, name: '别人的跑步机' }
    // 详情请求依次是：挂载回填、后台读取（取的是别人改名称之前的资料，迟迟不返回）、核对。
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockReturnValueOnce(staleRead.promise)
      .mockReturnValueOnce(verification.promise)
    const updateEquipment = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify'))
    const { page, queryClient } = await mountEdit(undefined, { getEquipment, updateEquipment })
    const detailKey = ['equipment', '4', 'detail', '9007199254740993'] as const
    const setQueryData = vi.spyOn(queryClient, 'setQueryData')
    // 窗口重新聚焦触发的后台读取在途，取的是别人改名称之前的资料。
    void queryClient.refetchQueries({ queryKey: detailKey, exact: true })
    await flushPromises()
    expect(getEquipment).toHaveBeenCalledTimes(2)
    await page.get('#equipment-location').setValue('二楼力量区')
    page.get('form').trigger('submit')
    await flushPromises()
    expect(getEquipment).toHaveBeenCalledTimes(3)
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['正在核对…'])

    // 核对先返回：写入核实视图之前取消那次在途读取。
    verification.resolve(verified)
    await flushPromises()
    expect((getEquipment.mock.calls[1]![1] as AbortSignal).aborted).toBe(true)
    expect(queryClient.getQueryState(detailKey)?.fetchStatus).toBe('idle')
    expect(setQueryData).toHaveBeenCalledWith(detailKey, verified)
    expect(queryClient.getQueryData(detailKey)).toEqual(verified)
    // 位置没有生效：停在待核实面板；名称用户没改过，表单跟随成核实取回的新名称，没有冲突提示。
    expect(page.get('.notice--warn').text()).toContain('刚刚核对过，这次保存还没有生效。')
    expect(page.find('.notice--err').exists()).toBe(false)
    expect((page.get('#equipment-name').element as HTMLInputElement).value).toBe('别人的跑步机')
    expect((page.get('#equipment-location').element as HTMLInputElement).value).toBe('二楼力量区')

    // 在途读取这时才带着旧资料返回：缓存仍是核实写入后的那一份数据，表单也保持核实取回的值。
    const cachedAfterVerify = queryClient.getQueryData(detailKey)
    staleRead.resolve(TREADMILL)
    await flushPromises()
    expect(queryClient.getQueryData(detailKey)).toBe(cachedAfterVerify)
    expect(queryClient.getQueryData(detailKey)).toEqual(verified)
    expect((page.get('#equipment-name').element as HTMLInputElement).value).toBe('别人的跑步机')
    expect(page.find('.notice--err').exists()).toBe(false)
    expect(getEquipment).toHaveBeenCalledTimes(3)
  })

  it('等待取消在途读取期间换了器械：核实视图不写缓存、不写页面状态，只让器械查询失效', async () => {
    const verification = deferred<EquipmentView>()
    const verified: EquipmentView = { ...TREADMILL, name: '跑步机 02', location: '二楼力量区' }
    const dumbbell: EquipmentView = { id: '6', assetCode: 'DB-02', name: '哑铃架 02', location: '二楼力量区', status: 'available', createdAt: CREATED, updatedAt: UPDATED }
    // 详情请求依次是：挂载回填、核对、换器械后新器械的详情。
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockReturnValueOnce(verification.promise)
      .mockResolvedValue(dumbbell)
    const updateEquipment = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const { page, router, queryClient } = await mountEdit(undefined, { getEquipment, updateEquipment })
    const detailKey = ['equipment', '4', 'detail', '9007199254740993'] as const
    const setQueryData = vi.spyOn(queryClient, 'setQueryData')
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.get('#equipment-name').setValue('跑步机 02')
    await save(page)
    expect(getEquipment).toHaveBeenCalledTimes(2)
    // 核对带着已生效的视图返回后，页面等待取消在途读取；这期间换到另一件器械（核对中直接离开，不弹确认）。
    const cancelQueries = queryClient.cancelQueries.bind(queryClient)
    vi.spyOn(queryClient, 'cancelQueries').mockImplementationOnce(async (filters, options) => {
      await router.push('/admin/equipment/6/edit')
      await flushPromises()
      return cancelQueries(filters, options)
    })
    verification.resolve(verified)
    // 等两次：先让核对结果走到等待取消，再等换器械之后取消结束。
    await flushPromises()
    await flushPromises()
    // 原器械的缓存没有被写入；新器械的表单照常回填，没有待核实面板与结果态。
    expect(setQueryData).not.toHaveBeenCalled()
    expect(queryClient.getQueryData(detailKey)).toBe(TREADMILL)
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(page.find('.result-block').exists()).toBe(false)
    expect((page.get('#equipment-name').element as HTMLInputElement).value).toBe('哑铃架 02')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '4'] })
  })

  it('等待取消在途读取期间离开页面：核实视图不写缓存、不写页面状态，只让器械查询失效', async () => {
    const verification = deferred<EquipmentView>()
    const verified: EquipmentView = { ...TREADMILL, name: '跑步机 02' }
    // 详情请求依次是：挂载回填、核对。
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockReturnValueOnce(verification.promise)
    const updateEquipment = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const { root, page, router, queryClient } = await mountEdit(undefined, { getEquipment, updateEquipment })
    const detailKey = ['equipment', '4', 'detail', '9007199254740993'] as const
    const setQueryData = vi.spyOn(queryClient, 'setQueryData')
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.get('#equipment-name').setValue('跑步机 02')
    await save(page)
    expect(getEquipment).toHaveBeenCalledTimes(2)
    const cancelQueries = queryClient.cancelQueries.bind(queryClient)
    vi.spyOn(queryClient, 'cancelQueries').mockImplementationOnce(async (filters, options) => {
      await router.push('/admin/equipment')
      await flushPromises()
      return cancelQueries(filters, options)
    })
    verification.resolve(verified)
    // 等两次：先让核对结果走到等待取消，再等页面卸载之后取消结束。
    await flushPromises()
    await flushPromises()
    expect(root.findComponent(EquipmentEditPage).exists()).toBe(false)
    expect(setQueryData).not.toHaveBeenCalled()
    expect(queryClient.getQueryData(detailKey)).toBe(TREADMILL)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '4'] })
  })

  it('等待取消期间缓存又被别的查询写过：不写入核实视图，改为重新读取后按最新值下结论', async () => {
    const verification = deferred<EquipmentView>()
    const concurrent: EquipmentView = { ...TREADMILL, location: '二楼力量区' }
    const fresh: EquipmentView = { ...TREADMILL, name: '跑步机 02', location: '二楼力量区' }
    // 详情请求依次是：挂载回填、核对（带回缓存被改写之前的旧视图）、重新读取、确认生效后失效缓存触发的重取。
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockReturnValueOnce(verification.promise)
      .mockResolvedValue(fresh)
    const updateEquipment = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const { page, queryClient } = await mountEdit(undefined, { getEquipment, updateEquipment })
    const detailKey = ['equipment', '4', 'detail', '9007199254740993'] as const
    const setQueryData = vi.spyOn(queryClient, 'setQueryData')
    await page.get('#equipment-name').setValue('跑步机 02')
    await save(page)
    expect(getEquipment).toHaveBeenCalledTimes(2)
    // 等待取消在途读取期间，后台刷新把另一位管理员改过的新位置写进了详情缓存。
    const cancelQueries = queryClient.cancelQueries.bind(queryClient)
    vi.spyOn(queryClient, 'cancelQueries').mockImplementationOnce(async (filters, options) => {
      queryClient.setQueryData(detailKey, concurrent)
      return cancelQueries(filters, options)
    })
    verification.resolve(TREADMILL)
    await flushPromises()
    // 核对取回的旧视图没有写入；改为重新读取（第三次详情请求），按读回的最新值下结论。
    expect(setQueryData).not.toHaveBeenCalledWith(detailKey, TREADMILL)
    expect(getEquipment).toHaveBeenCalledTimes(4)
    expect(queryClient.getQueryData(detailKey)).toEqual(fresh)
    expect(page.find('form').exists()).toBe(false)
    expect(page.findAll('dl.kv dd').map(dd => dd.text())).toEqual(['跑步机 02', '二楼力量区'])
  })

  it('保存结果未知：自动按详情比对，名称与位置都已生效时进入结果态，不再发第二次 PUT', async () => {
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValue(RENAMED)
    const updateEquipment = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const { page } = await mountEdit(undefined, { getEquipment, updateEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')
    await page.get('#equipment-location').setValue('二楼力量区')
    await save(page)
    expect(updateEquipment).toHaveBeenCalledTimes(1)
    // 详情的三次调用：挂载回填、结果未知后的自动核对、确认生效后失效缓存触发的重取。
    expect(getEquipment).toHaveBeenCalledTimes(3)
    expect(page.find('form').exists()).toBe(false)
    expect(page.get('.result-block .notice--ok').text()).toContain('资料已保存')
    expect(page.findAll('dl.kv dd').map(dd => dd.text())).toEqual(['跑步机 02', '二楼力量区'])
  })

  it('结果未知且核对未生效：停在待核实面板并说明；「重新保存」按表单当前值再发一次', async () => {
    const getEquipment = vi.fn().mockResolvedValue(TREADMILL)
    const updateEquipment = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(RENAMED)
    const { page } = await mountEdit(undefined, { getEquipment, updateEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')
    await save(page)
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('保存结果待核实')
    expect(warn.text()).toContain('刚刚核对过，这次保存还没有生效。')
    expect(page.get('#equipment-name').attributes('readonly')).toBeDefined()
    expect((page.get('#equipment-name').element as HTMLInputElement).value).toBe('跑步机 02')
    expect(page.get('#equipment-name-hint').text()).toBe('核实期间这两项不能修改。')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['刷新核对'])
    expect(page.findAll('.btn-secondary').map(button => button.text())).toEqual(['重新保存'])

    await page.findAll('button').find(button => button.text() === '重新保存')!.trigger('click')
    await flushPromises()
    expect(updateEquipment).toHaveBeenCalledTimes(2)
    expect(updateEquipment.mock.calls[1]![1]).toEqual({ name: '跑步机 02', location: '一楼有氧区' } satisfies EquipmentUpdateInput)
    expect(page.get('.result-block .notice--ok').text()).toContain('资料已保存')
  })

  it('待核实面板里「重新保存」被明确拒绝：面板与核对说明保留，拒绝原因单独显示，按钮照常可用', async () => {
    const saved: EquipmentView = { ...TREADMILL, name: '跑步机 02' }
    // 详情请求依次是：挂载回填、结果未知后的自动核对（尚未生效）、再次重新保存成功后失效缓存触发的重取。
    const getEquipment = vi.fn().mockResolvedValueOnce(TREADMILL).mockResolvedValueOnce(TREADMILL).mockResolvedValue(saved)
    const updateEquipment = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockRejectedValueOnce(failure(403, '没有权限修改器械资料'))
      .mockResolvedValueOnce(saved)
    const { page } = await mountEdit(undefined, { getEquipment, updateEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')
    await save(page)
    expect(page.get('.notice--warn').text()).toContain('刚刚核对过，这次保存还没有生效。')

    await page.findAll('button').find(button => button.text() === '重新保存')!.trigger('click')
    await flushPromises()
    expect(updateEquipment).toHaveBeenCalledTimes(2)
    // 403 只拒绝重发的这一次：上一次保存的结果仍然未知，面板与核对说明保留，拒绝原因单独显示。
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('保存结果待核实')
    expect(warn.text()).toContain('这次重新保存没有被接受：没有权限修改器械资料')
    expect(warn.text()).toContain('刚刚核对过，这次保存还没有生效。')
    // 输入仍只读，没有变成可编辑表单上的错误提示；面板里的按钮照常可用。
    expect(page.get('#equipment-name').attributes('readonly')).toBeDefined()
    expect(page.find('.notice--err').exists()).toBe(false)
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['刷新核对'])
    expect(page.findAll('button').find(button => button.text() === '重新保存')!.attributes('disabled')).toBeUndefined()

    // 再次重新保存成功：进入结果态，拒绝说明不再显示。
    await page.findAll('button').find(button => button.text() === '重新保存')!.trigger('click')
    await flushPromises()
    expect(updateEquipment).toHaveBeenCalledTimes(3)
    expect(page.find('form').exists()).toBe(false)
    expect(page.get('.result-block .notice--ok').text()).toContain('资料已保存')
  })

  it('待核实面板里重新保存被拒后再次重新保存：上一次的拒绝说明不再显示', async () => {
    const getEquipment = vi.fn().mockResolvedValue(TREADMILL)
    const updateEquipment = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockRejectedValueOnce(failure(403, '没有权限修改器械资料'))
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const { page } = await mountEdit(undefined, { getEquipment, updateEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')
    await save(page)
    await page.findAll('button').find(button => button.text() === '重新保存')!.trigger('click')
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('这次重新保存没有被接受')

    // 这一次重新保存结果未知、核对仍未生效：拒绝说明说的是上一次重发，不再显示。
    await page.findAll('button').find(button => button.text() === '重新保存')!.trigger('click')
    await flushPromises()
    expect(updateEquipment).toHaveBeenCalledTimes(3)
    const warn = page.get('.notice--warn')
    expect(warn.text()).not.toContain('这次重新保存没有被接受')
    expect(warn.text()).toContain('刚刚核对过，这次保存还没有生效。')
  })

  it('首次提交被 403 拒绝：表单保持可编辑并在顶部显示后端说明，不进待核实面板', async () => {
    const updateEquipment = vi.fn().mockRejectedValueOnce(failure(403, '没有权限修改器械资料'))
    const { page } = await mountEdit(undefined, { updateEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')
    await save(page)
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(page.get('.notice--err').text()).toBe('没有权限修改器械资料')
    expect(page.get('#equipment-name').attributes('readonly')).toBeUndefined()
    expect((page.get('#equipment-name').element as HTMLInputElement).value).toBe('跑步机 02')
  })

  it('待核实面板点「刷新核对」：详情已生效时进入结果态；查询失败时说明暂时无法查询', async () => {
    // 只改了名称：核对到的详情必须是「名称已改、位置未动」的视图，两项都等于提交值才算生效。
    const renamedOnly: EquipmentView = { ...TREADMILL, name: '跑步机 02' }
    const first = await mountEdit(undefined, {
      getEquipment: vi.fn()
        .mockResolvedValueOnce(TREADMILL)
        .mockResolvedValueOnce(TREADMILL)
        .mockResolvedValue(renamedOnly),
      updateEquipment: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify')),
    })
    await first.page.get('#equipment-name').setValue('跑步机 02')
    await save(first.page)
    expect(first.page.get('.notice--warn').text()).toContain('刚刚核对过')
    await first.page.findAll('button').find(button => button.text() === '刷新核对')!.trigger('click')
    await flushPromises()
    expect(first.page.get('.result-block .notice--ok').text()).toContain('资料已保存')

    const second = await mountEdit(undefined, {
      getEquipment: vi.fn()
        .mockResolvedValueOnce(TREADMILL)
        .mockRejectedValue(new TypeError('adapter crashed')),
      updateEquipment: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify')),
    })
    await second.page.get('#equipment-name').setValue('跑步机 02')
    await save(second.page)
    expect(second.page.get('.notice--warn').text()).toContain('暂时无法查询，请稍后再试。')
    expect(second.page.findAll('.btn-primary').map(button => button.text())).toEqual(['刷新核对'])
  })

  it('提交在途时请求被取消（如会话清除时中止旧请求）：回到可提交状态，不转入待核实，也不发核对请求', async () => {
    const updateEquipment = vi.fn()
      .mockRejectedValueOnce(new axios.CanceledError('canceled'))
      .mockResolvedValue(RENAMED)
    const { page, getEquipment } = await mountEdit(undefined, { updateEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')
    await save(page)
    // 取消的请求没有带回结果：不算结果未知，不进待核实面板，也不自动核对。
    expect(page.find('.notice--warn').exists()).toBe(false)
    expect(page.find('.result-block').exists()).toBe(false)
    expect(getEquipment).toHaveBeenCalledTimes(1)
    // 表单恢复可编辑、保留已填内容，可以再次提交。
    expect(page.get('#equipment-name').attributes('readonly')).toBeUndefined()
    expect((page.get('#equipment-name').element as HTMLInputElement).value).toBe('跑步机 02')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['保存'])
    await save(page)
    expect(updateEquipment).toHaveBeenCalledTimes(2)
    expect(page.get('.result-block .notice--ok').text()).toContain('资料已保存')
  })

  it('待核实面板点「刷新核对」时请求被取消：面板保留、核对说明不变，不记成核对失败', async () => {
    const getEquipment = vi.fn()
      .mockResolvedValueOnce(TREADMILL)
      .mockResolvedValueOnce(TREADMILL)
      .mockRejectedValueOnce(new axios.CanceledError('canceled'))
    const updateEquipment = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const { page } = await mountEdit(undefined, { getEquipment, updateEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')
    await save(page)
    expect(page.get('.notice--warn').text()).toContain('刚刚核对过，这次保存还没有生效。')
    await page.findAll('button').find(button => button.text() === '刷新核对')!.trigger('click')
    await flushPromises()
    expect(getEquipment).toHaveBeenCalledTimes(3)
    const warn = page.get('.notice--warn')
    expect(warn.text()).toContain('保存结果待核实')
    // 上一次的核对结论保留，不换成「暂时无法查询」。
    expect(warn.text()).toContain('刚刚核对过，这次保存还没有生效。')
    expect(warn.text()).not.toContain('暂时无法查询')
    // 面板里的按钮照常可用。
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['刷新核对'])
    expect(page.findAll('button').find(button => button.text() === '重新保存')!.attributes('disabled')).toBeUndefined()
  })

  it('详情 404 与保存时 404 都显示「没有找到这件器械」，返回器械管理；非法编号不发请求', async () => {
    const notFound = await mountEdit(undefined, {
      getEquipment: vi.fn().mockRejectedValue(failure(404, '器械不存在', 'continue')),
    })
    const alert = notFound.page.get('[role="alert"]')
    expect(alert.text()).toContain('没有找到这件器械')
    expect(alert.get('a').text()).toBe('返回器械管理')
    expect(alert.get('a').attributes('href')).toBe('/admin/equipment')

    const deleted = await mountEdit(undefined, {
      updateEquipment: vi.fn().mockRejectedValue(failure(404, '器械不存在', 'continue')),
    })
    await deleted.page.get('#equipment-name').setValue('跑步机 02')
    await save(deleted.page)
    expect(deleted.page.get('[role="alert"]').text()).toContain('没有找到这件器械')
    expect(deleted.page.find('form').exists()).toBe(false)

    const invalid = await mountEdit('/admin/equipment/abc/edit')
    expect(invalid.getEquipment).not.toHaveBeenCalled()
    expect(invalid.page.get('[role="alert"]').text()).toContain('器械编号应是不以 0 开头的正整数')
  })

  it('保存 404 后同路由直跳另一件器械：改动未保存先确认，放弃后重置页面状态，「没有找到」不再显示', async () => {
    const dumbbell: EquipmentView = { id: '6', assetCode: 'DB-02', name: '哑铃架 02', location: '二楼力量区', status: 'available', createdAt: CREATED, updatedAt: UPDATED }
    const getEquipment = vi.fn().mockResolvedValueOnce(TREADMILL).mockResolvedValue(dumbbell)
    const { page, router } = await mountEdit(undefined, {
      getEquipment,
      updateEquipment: vi.fn().mockRejectedValue(failure(404, '器械不存在', 'continue')),
    })
    await page.get('#equipment-name').setValue('跑步机 02')
    await save(page)
    expect(page.get('[role="alert"]').text()).toContain('没有找到这件器械')
    expect(page.find('form').exists()).toBe(false)

    // 同一条路由记录上手改地址栏直跳器械 6：表单里的改动没有保存，先弹离开确认。
    const leaving = router.push('/admin/equipment/6/edit')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/equipment/9007199254740993/edit')
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await leaving
    await flushPromises()
    expect(page.find('[role="alert"]').exists()).toBe(false)
    expect(page.get('form').attributes('aria-label')).toBe('修改器械资料')
    expect((page.get('#equipment-name').element as HTMLInputElement).value).toBe('哑铃架 02')
    expect((page.get('#equipment-location').element as HTMLInputElement).value).toBe('二楼力量区')
  })

  it('同一路由换器械编号：有改动先确认，继续填写保留表单值；仅 query 变化不弹确认', async () => {
    const dumbbell: EquipmentView = { id: '6', assetCode: 'DB-02', name: '哑铃架 02', location: '二楼力量区', status: 'available', createdAt: CREATED, updatedAt: UPDATED }
    const getEquipment = vi.fn().mockResolvedValueOnce(TREADMILL).mockResolvedValue(dumbbell)
    const { page, router } = await mountEdit(undefined, { getEquipment })
    await page.get('#equipment-name').setValue('跑步机 02')

    // 浏览器后退到同一路由的另一件器械也是路由更新：先弹确认，确认期间路由不变、草稿保留。
    const staying = router.push('/admin/equipment/6/edit')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/equipment/9007199254740993/edit')
    await page.get('dialog').findAll('button').find(button => button.text() === '继续填写')!.trigger('click')
    await staying
    expect((page.get('#equipment-name').element as HTMLInputElement).value).toBe('跑步机 02')

    // 只改 query 的路由更新直接放行，不弹确认，表单不动。
    await router.push({ path: '/admin/equipment/9007199254740993/edit', query: { foo: '1' } })
    await flushPromises()
    expect(page.find('dialog').exists()).toBe(false)
    expect((page.get('#equipment-name').element as HTMLInputElement).value).toBe('跑步机 02')

    const leaving = router.push('/admin/equipment/6/edit')
    await flushPromises()
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await leaving
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/equipment/6/edit')
    expect((page.get('#equipment-name').element as HTMLInputElement).value).toBe('哑铃架 02')
    expect((page.get('#equipment-location').element as HTMLInputElement).value).toBe('二楼力量区')
  })

  it('保存在途时离开页面，请求在卸载后才成功：不再写页面，器械缓存照样失效', async () => {
    const pending = deferred<EquipmentView>()
    const updateEquipment = vi.fn().mockReturnValue(pending.promise)
    const { root, page, router, queryClient } = await mountEdit(undefined, { updateEquipment })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await page.get('#equipment-name').setValue('跑步机 02')
    page.get('form').trigger('submit')
    await flushPromises()
    expect(updateEquipment).toHaveBeenCalledTimes(1)

    // 保存中直接离开（不弹离开确认），页面卸载。
    await router.push('/admin/equipment')
    expect((page.vm as unknown as { $: { isUnmounted: boolean } }).$.isUnmounted).toBe(true)

    pending.resolve(RENAMED)
    await flushPromises()
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['equipment', '4'] })
    expect(root.findComponent(EquipmentEditPage).exists()).toBe(false)
  })
})
