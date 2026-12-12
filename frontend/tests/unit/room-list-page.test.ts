import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import RoomListPage from '../../src/features/courses/venues/pages/RoomListPage.vue'
import RoomListFilters from '../../src/features/courses/venues/components/RoomListFilters.vue'
import RoomCreatePanel from '../../src/features/courses/venues/components/RoomCreatePanel.vue'
import RoomDetailPanel from '../../src/features/courses/venues/components/RoomDetailPanel.vue'
import PaginationBar from '../../src/shared/components/PaginationBar.vue'
import { appContextKey } from '../../src/app/context'
import { roomApiKey, type RoomApi, type RoomListParams, type RoomView } from '../../src/features/courses/venues/api'
import { ApiError } from '../../src/shared/api/errors'

const CREATED = '2026-12-07T12:00:00Z'
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const ROOM1: RoomView = { id: '13', name: '操房 A', location: '3 层东侧', isActive: true, createdAt: CREATED, updatedAt: CREATED }
const ROOM2: RoomView = { id: '7', name: '泳池', location: null, isActive: false, createdAt: CREATED, updatedAt: CREATED }

function reply(items: RoomView[], total = items.length, page = 1, pageSize = 20) {
  return { items, total, page, pageSize }
}

// jsdom 27 没有实现 scrollIntoView：打开面板时把它滚进视口的一步打桩成空操作。
// jsdom 也没有实现 <dialog> 的 showModal / close：关闭确认对话框要弹出来，打桩成与浏览器一致。
beforeAll(() => {
  Element.prototype.scrollIntoView = function scrollIntoView() {}
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
})

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  /** 挂载 RouterView 的宿主组件：列表页用了 onBeforeRouteLeave，要经 RouterView 渲染才挂得上。 */
  root: VueWrapper
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  listRooms: ReturnType<typeof vi.fn>
  getRoom: ReturnType<typeof vi.fn>
}

async function mountList(url = '/admin/rooms', listRooms = vi.fn().mockResolvedValue(reply([ROOM1, ROOM2])), queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } }), createRoom: ReturnType<typeof vi.fn> = vi.fn()): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/rooms', component: RoomListPage },
      { path: '/elsewhere', component: { template: '<div>别处</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  const getRoom = vi.fn().mockImplementation((roomId: string) => Promise.resolve(roomId === ROOM2.id ? ROOM2 : ROOM1))
  const wrapper = mount({ template: '<RouterView />' }, {
    // 面板与表格行把焦点移到面板标题、行元素：不附到 document，focus() 不会改 document.activeElement。
    attachTo: document.body,
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [roomApiKey as symbol]: { listRooms, getRoom, createRoom, updateRoom: vi.fn(), setRoomActive: vi.fn() } as unknown as RoomApi,
        // 列表页从应用上下文取当前账号放进查询键；上下文用 reactive 对齐真实 store 的 ref 解包。
        [appContextKey as symbol]: { auth: reactive({ actor: ADMIN }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { root: wrapper, page: wrapper.findComponent(RoomListPage), router, queryClient, listRooms, getRoom }
}

/** 筛选条上的「新建场地」按钮（空状态卡里也有一个，限定 .filters 才不会拿错）。 */
function createButton(page: VueWrapper) {
  const button = page.findAll('.filters button').find(item => item.text() === '新建场地')
  expect(button).toBeDefined()
  return button!
}

describe('场地列表页（模拟响应）', () => {
  it('挂载时按地址栏条件请求列表，结果进记分牌与表格，位置为空的行显示占位符', async () => {
    const { page, listRooms } = await mountList('/admin/rooms?keyword=操房&page=2', vi.fn().mockResolvedValue(reply([ROOM1, ROOM2], 41, 2, 20)))
    expect(listRooms).toHaveBeenCalledWith({ page: 2, pageSize: 20, keyword: '操房' }, expect.any(AbortSignal))
    expect(page.get('.board__big').text()).toBe('41')
    const rows = page.findAll('tbody tr').map(row => row.text())
    expect(rows).toHaveLength(2)
    expect(rows[0]).toMatch(/^13操房 A3 层东侧启用/)
    // 位置未填写的场地在列表里显示占位符。
    expect(rows[1]).toMatch(/^7泳池—停用/)
    // 整行可点开详情：表格带 data--row-click 修饰类，行的手形光标在浏览器测试里核对。
    expect(page.get('table.room-table').classes()).toContain('data--row-click')
    expect(page.text()).toContain('共 41 间场地')
    expect(page.text()).toContain('时间按浏览器时区显示。')
  })

  it('首次加载失败显示替换式错误态，点重试重新请求；失败期间不显示页脚的时间说明', async () => {
    const listRooms = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(reply([ROOM1]))
    const { page, listRooms: called } = await mountList('/admin/rooms', listRooms)
    const alert = page.get('[role="alert"]')
    expect(alert.text()).toContain('场地列表加载失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    expect(page.find('tbody').exists()).toBe(false)
    expect(page.find('.board').exists()).toBe(false)
    expect(page.find('.footnote').exists()).toBe(false)

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(page.findAll('tbody tr')).toHaveLength(1)
    expect(page.find('.footnote').exists()).toBe(true)
    expect(called).toHaveBeenCalledTimes(2)
  })

  it('空库的空状态卡里「新建场地」是主按钮；筛选无结果显示清除筛选', async () => {
    const { page, router } = await mountList('/admin/rooms', vi.fn().mockResolvedValue(reply([], 0)))
    expect(page.text()).toContain('还没有场地档案')
    expect(page.get('.state .btn-primary').text()).toBe('新建场地')
    // 空库时筛选条上的「新建场地」降为次按钮，一页只有一个主按钮。
    expect(createButton(page).classes()).toContain('btn-secondary')

    await router.replace('/admin/rooms?keyword=zzz&page=2')
    await flushPromises()
    expect(page.text()).toContain('没有找到符合条件的场地')
    await page.get('.state button').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
  })

  it('页码越界的空结果把地址栏改回第 1 页并提示；翻页后提示清除', async () => {
    // 第 99 页返回空结果，其他页返回正常数据：与真实数据一致，回写页码后重取的第 1 页不是空页。
    const listRooms = vi.fn().mockImplementation((params: RoomListParams) => Promise.resolve(
      params.page === 99 ? reply([], 128, 99, 20) : reply([ROOM1, ROOM2], 128, params.page, 20),
    ))
    const { page, router, listRooms: called } = await mountList('/admin/rooms?page=99', listRooms)
    expect(called).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(router.currentRoute.value.query).toEqual({})
    // 守卫在渲染前回写页码，空页本身不绘制；提示条说明已回到第 1 页。
    expect(page.get('.notice--info').text()).toContain('这一页没有场地记录，已回到第 1 页。')
    expect(page.text()).not.toContain('还没有场地档案')
    expect(called).toHaveBeenCalledTimes(2)

    // 用户翻页后提示清除；第 2 页有数据，守卫不再触发。
    await page.findComponent(PaginationBar).vm.$emit('update:page', 2)
    await flushPromises()
    expect(page.find('.notice--info').exists()).toBe(false)
    expect(router.currentRoute.value.query).toEqual({ page: '2' })
  })

  it('越界提示条在改每页条数或改筛选后清除', async () => {
    const listRooms = vi.fn().mockImplementation((params: RoomListParams) => Promise.resolve(
      params.page === 99 ? reply([], 128, 99, 20) : reply([ROOM1, ROOM2], 128, params.page, 20),
    ))
    // 改每页条数：提示清除，条件回到第 1 页。
    const resized = await mountList('/admin/rooms?page=99', listRooms)
    expect(resized.page.find('.notice--info').exists()).toBe(true)
    await resized.page.findComponent(PaginationBar).vm.$emit('update:page-size', 10)
    await flushPromises()
    expect(resized.page.find('.notice--info').exists()).toBe(false)
    expect(resized.router.currentRoute.value.query).toEqual({ pageSize: '10' })

    // 改筛选：提示同样清除。
    const filtered = await mountList('/admin/rooms?page=99', listRooms)
    expect(filtered.page.find('.notice--info').exists()).toBe(true)
    await filtered.page.findComponent(RoomListFilters).vm.$emit('apply', { keyword: '操房', isActive: undefined })
    await flushPromises()
    expect(filtered.page.find('.notice--info').exists()).toBe(false)
    expect(filtered.router.currentRoute.value.query).toEqual({ keyword: '操房' })
  })

  it('点「新建场地」打开新建面板并关掉详情，再点一次收起；面板打开时筛选条上的按钮是次按钮', async () => {
    const { page } = await mountList()
    // 先打开详情，再点「新建场地」：详情让位给新建面板（两个面板互斥）。
    await page.findAll('tbody tr')[0]!.trigger('click')
    await flushPromises()
    expect(page.findComponent(RoomDetailPanel).exists()).toBe(true)

    await createButton(page).trigger('click')
    await flushPromises()
    expect(page.findComponent(RoomCreatePanel).exists()).toBe(true)
    expect(page.findComponent(RoomDetailPanel).exists()).toBe(false)
    // 面板打开后焦点移到面板标题：h2 有 ref 才聚焦得到，缺失时 focusPanel 只滚不聚焦。
    const createHeading = page.find('form.room-create h2')
    expect(createHeading.exists()).toBe(true)
    expect(document.activeElement).toBe(createHeading.element)
    // 面板打开时筛选条上的「新建场地」降为次按钮。
    expect(createButton(page).classes()).toContain('btn-secondary')
    // 列表有数据时没有面板打开，「新建场地」本来是筛选条上的主按钮。
    const fresh = await mountList()
    expect(createButton(fresh.page).classes()).toContain('btn-primary')

    await createButton(page).trigger('click')
    await flushPromises()
    expect(page.findComponent(RoomCreatePanel).exists()).toBe(false)
  })

  it('点行打开详情面板；再点同一行收起，焦点回到那一行；打开的行带 aria-expanded 与 aria-controls', async () => {
    const { page } = await mountList()
    const row = page.findAll('tbody tr')[0]!
    await row.trigger('click')
    await flushPromises()
    expect(page.findComponent(RoomDetailPanel).exists()).toBe(true)
    expect(page.text()).toContain('场地编号')
    // 详情面板有固定编号，打开的行用 aria-controls 指向它。
    expect(page.find('#room-detail-panel').exists()).toBe(true)
    // 打开的行有 aria-expanded="true" 与 aria-controls，其他行两个属性都不输出。
    expect(row.attributes('aria-expanded')).toBe('true')
    expect(row.attributes('aria-controls')).toBe('room-detail-panel')
    const otherRow = page.findAll('tbody tr')[1]!
    expect(otherRow.attributes('aria-expanded')).toBeUndefined()
    expect(otherRow.attributes('aria-controls')).toBeUndefined()

    await row.trigger('click')
    await flushPromises()
    expect(page.findComponent(RoomDetailPanel).exists()).toBe(false)
    expect(document.activeElement).toBe(row.element)
    // 收起后该行不再输出这两个属性。
    expect(row.attributes('aria-expanded')).toBeUndefined()
    expect(row.attributes('aria-controls')).toBeUndefined()
  })

  it('新建面板收起时没有触发行：表格滚回吸顶顶栏下方，焦点落在表格容器上', async () => {
    // 页面外层的吸顶顶栏下沿在 72px，表格上沿在 30px，即被顶栏盖住。这种「在视口内但被顶栏盖住」的元素
    // 浏览器自己的聚焦滚动不一定滚动，滚动后也不留 scroll-margin-top 的间距，所以由页面按表格上的 scroll-margin-top 滚动窗口。
    const topbar = document.createElement('header')
    topbar.className = 'topbar'
    topbar.getBoundingClientRect = () => ({ top: 0, bottom: 72 } as DOMRect)
    document.body.appendChild(topbar)
    try {
      const { page } = await mountList()
      const table = page.get('table.room-table').element
      table.getBoundingClientRect = () => ({ top: 30, bottom: 430 } as DOMRect)
      // jsdom 没有实现窗口滚动：打桩后断言调用。
      const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => {})

      await createButton(page).trigger('click')
      await flushPromises()
      expect(page.findComponent(RoomCreatePanel).exists()).toBe(true)
      expect(scrollTo).not.toHaveBeenCalled()

      // 点「取消」收起表单：面板不是从表格行打开的，没有触发行，焦点退回表格容器。
      await page.find('form.room-create').findAll('button').find(button => button.text() === '取消')!.trigger('click')
      await flushPromises()
      expect(page.findComponent(RoomCreatePanel).exists()).toBe(false)
      expect(scrollTo).toHaveBeenCalledOnce()
      expect(document.activeElement).toBe(table)
    } finally {
      document.body.removeChild(topbar)
    }
  })

  it('详情面板发出 refresh-list 时列表重新请求', async () => {
    const { page, listRooms } = await mountList()
    await page.findAll('tbody tr')[0]!.trigger('click')
    await flushPromises()
    await page.getComponent(RoomDetailPanel).vm.$emit('refresh-list')
    await flushPromises()
    expect(listRooms).toHaveBeenCalledTimes(2)
  })

  it('建档成功落地详情：面板显示「场地已建档」与编号提示；点行打开的详情不带这个提示', async () => {
    const { page } = await mountList()
    await createButton(page).trigger('click')
    await flushPromises()
    // 模拟新建面板发出 created：页面关新建、开详情并带建档成功的提示。
    await page.getComponent(RoomCreatePanel).vm.$emit('created', ROOM1)
    await flushPromises()
    expect(page.findComponent(RoomDetailPanel).exists()).toBe(true)
    expect(page.get('.notice--ok').text()).toContain('场地已建档')
    expect(page.get('.notice--ok').text()).toContain('「操房 A」的档案已建立，场地编号 13')
    expect(page.get('.notice--ok').text()).toContain('新场地默认启用')

    // 收起再点行打开同一场地：详情没有建档提示。
    await page.findAll('button').find(button => button.text() === '收起')!.trigger('click')
    await flushPromises()
    await page.findAll('tbody tr')[0]!.trigger('click')
    await flushPromises()
    expect(page.findComponent(RoomDetailPanel).exists()).toBe(true)
    expect(page.find('.notice--ok').exists()).toBe(false)
  })

  it('新建面板发出 verify(名称) 时地址栏变成按名称筛选、回第 1 页并清掉状态', async () => {
    const { page, router } = await mountList('/admin/rooms?keyword=zzz&page=3&isActive=true')
    await createButton(page).trigger('click')
    await flushPromises()
    await page.getComponent(RoomCreatePanel).vm.$emit('verify', '操房 A')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ keyword: '操房 A' })
    expect(page.findAll('.seg button').map(button => button.attributes('aria-pressed'))).toEqual(['true', 'false', 'false'])
  })

  it('建档结果待核实且已点过重新确认时点行：直接切到详情面板，不弹确认', async () => {
    // 建档返回 503 verify：面板进入待核实；重新确认之后点行视为已核对，不再弹确认。
    const createRoom = vi.fn().mockRejectedValue(failure(null, '服务暂时不可用，请联系维护人员检查。', 'OutcomeUnknownError', 'verify'))
    const { page } = await mountList('/admin/rooms', vi.fn().mockResolvedValue(reply([ROOM1])), new QueryClient({ defaultOptions: { queries: { retry: false } } }), createRoom)
    await createButton(page).trigger('click')
    await flushPromises()
    await page.find('form.room-create input[name="name"]').setValue('新场地')
    await page.find('form.room-create').trigger('submit')
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('建档结果待核实')

    await page.findAll('form.room-create button').find(button => button.text() === '重新确认')!.trigger('click')
    await flushPromises()
    // 重新确认把地址栏换成按名称筛选，列表重新请求后点行。
    await page.findAll('tbody tr')[0]!.trigger('click')
    await flushPromises()
    expect(page.findComponent(RoomDetailPanel).exists()).toBe(true)
    expect(page.findComponent(RoomCreatePanel).exists()).toBe(false)
    expect(page.find('dialog').exists()).toBe(false)
  })

  it('建档结果待核实未核对时点行：先弹确认，取消后不切换', async () => {
    const createRoom = vi.fn().mockRejectedValue(failure(null, '服务暂时不可用，请联系维护人员检查。', 'OutcomeUnknownError', 'verify'))
    const { page } = await mountList('/admin/rooms', vi.fn().mockResolvedValue(reply([ROOM1])), new QueryClient({ defaultOptions: { queries: { retry: false } } }), createRoom)
    await createButton(page).trigger('click')
    await flushPromises()
    await page.find('form.room-create input[name="name"]').setValue('新场地')
    await page.find('form.room-create').trigger('submit')
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('建档结果待核实')

    // jsdom 没有 dialog.showModal，照会员建档用例打桩。
    const dialog = page.find('dialog')
    expect(dialog.exists()).toBe(false)
    await page.findAll('tbody tr')[0]!.trigger('click')
    await flushPromises()
    const confirm = page.find('dialog')
    expect(confirm.exists()).toBe(true)
    expect(confirm.text()).toContain('提交结果还没有确认？')
    // 点「取消」：不切换到详情，新建面板留在原地。
    await confirm.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    expect(page.findComponent(RoomDetailPanel).exists()).toBe(false)
    expect(page.findComponent(RoomCreatePanel).exists()).toBe(true)
  })

  it('待核实未核对时离开本页：仍然离开跳到目标页，不筛选列表也不发 verify', async () => {
    const createRoom = vi.fn().mockRejectedValue(failure(null, '服务暂时不可用，请联系维护人员检查。', 'OutcomeUnknownError', 'verify'))
    const { page, router } = await mountList('/admin/rooms', vi.fn().mockResolvedValue(reply([ROOM1])), new QueryClient({ defaultOptions: { queries: { retry: false } } }), createRoom)
    await createButton(page).trigger('click')
    await flushPromises()
    await page.find('form.room-create input[name="name"]').setValue('新场地')
    await page.find('form.room-create').trigger('submit')
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('建档结果待核实')

    // 侧栏、路由跳转这类离开本页的导航：守卫弹确认，说明是离开路径的文案（不再提列表会按名称筛选）。
    // push 返回的 Promise 在守卫通过前不结束，这里只发起导航，不等它。
    void router.push('/elsewhere')
    await flushPromises()
    const confirm = page.find('dialog')
    expect(confirm.exists()).toBe(true)
    expect(confirm.text()).toContain('离开后请先在列表里按名称核对，再决定是否重新提交。')
    expect(confirm.text()).not.toContain('离开后列表会按这个场地的名称筛选')

    // 「仍然离开」：正常跳转，面板不做筛选与收起——守卫等待期间改地址栏会另起一次导航，把这次跳转取消掉。
    await confirm.findAll('button').find(button => button.text() === '仍然离开')!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/elsewhere')
    expect(router.currentRoute.value.query).toEqual({})
    expect(page.emitted('verify')).toBeUndefined()
  })

  it('待核实未核对时离开本页：留在此页停在原地，面板还在', async () => {
    const createRoom = vi.fn().mockRejectedValue(failure(null, '服务暂时不可用，请联系维护人员检查。', 'OutcomeUnknownError', 'verify'))
    const { page, router } = await mountList('/admin/rooms', vi.fn().mockResolvedValue(reply([ROOM1])), new QueryClient({ defaultOptions: { queries: { retry: false } } }), createRoom)
    await createButton(page).trigger('click')
    await flushPromises()
    await page.find('form.room-create input[name="name"]').setValue('新场地')
    await page.find('form.room-create').trigger('submit')
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('建档结果待核实')

    void router.push('/elsewhere')
    await flushPromises()
    const confirm = page.find('dialog')
    expect(confirm.exists()).toBe(true)
    // 「留在此页」：停在场地管理页，待核实面板保留。
    await confirm.findAll('button').find(button => button.text() === '留在此页')!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/rooms')
    expect(page.findComponent(RoomCreatePanel).exists()).toBe(true)
    expect(page.get('.notice--warn').text()).toContain('建档结果待核实')
  })
})
