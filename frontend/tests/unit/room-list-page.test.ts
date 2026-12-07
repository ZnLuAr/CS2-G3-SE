import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import RoomListPage from '../../src/features/courses/venues/pages/RoomListPage.vue'
import RoomCreatePanel from '../../src/features/courses/venues/components/RoomCreatePanel.vue'
import RoomDetailPanel from '../../src/features/courses/venues/components/RoomDetailPanel.vue'
import { appContextKey } from '../../src/app/context'
import { roomApiKey, type RoomApi, type RoomView } from '../../src/features/courses/venues/api'
import { ApiError } from '../../src/shared/api/errors'

const CREATED = '2026-12-07T12:00:00Z'
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const ROOM1: RoomView = { id: '13', name: '操房 A', location: '3 层东侧', isActive: true, createdAt: CREATED, updatedAt: CREATED }
const ROOM2: RoomView = { id: '7', name: '泳池', location: null, isActive: false, createdAt: CREATED, updatedAt: CREATED }

function reply(items: RoomView[], total = items.length, page = 1, pageSize = 20) {
  return { items, total, page, pageSize }
}

// jsdom 27 没有实现 scrollIntoView：打开面板时把它滚进视口的一步打桩成空操作。
beforeAll(() => {
  Element.prototype.scrollIntoView = function scrollIntoView() {}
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

async function mountList(url = '/admin/rooms', listRooms = vi.fn().mockResolvedValue(reply([ROOM1, ROOM2])), queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })): Promise<Harness> {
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
        [roomApiKey as symbol]: { listRooms, getRoom, createRoom: vi.fn(), updateRoom: vi.fn(), setRoomActive: vi.fn() } as unknown as RoomApi,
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
    expect(page.text()).toContain('共 41 间场地')
    expect(page.text()).toContain('时间按浏览器时区显示。')
  })

  it('首次加载失败显示替换式错误态，点重试重新请求', async () => {
    const listRooms = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(reply([ROOM1]))
    const { page, listRooms: called } = await mountList('/admin/rooms', listRooms)
    const alert = page.get('[role="alert"]')
    expect(alert.text()).toContain('场地列表加载失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    expect(page.find('tbody').exists()).toBe(false)
    expect(page.find('.board').exists()).toBe(false)

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(page.findAll('tbody tr')).toHaveLength(1)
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

  it('页码越界的空结果把地址栏改回第 1 页', async () => {
    const { page, router, listRooms } = await mountList('/admin/rooms?page=99', vi.fn().mockResolvedValue(reply([], 128, 99, 20)))
    expect(listRooms).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(router.currentRoute.value.query).toEqual({})
    expect(page.text()).toContain('这一页没有场地记录')
    expect(page.text()).not.toContain('还没有场地档案')
    // 回到第 1 页后即使仍为空也不再改写地址栏。
    expect(listRooms).toHaveBeenCalledTimes(2)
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
    // 面板打开时筛选条上的「新建场地」降为次按钮。
    expect(createButton(page).classes()).toContain('btn-secondary')
    // 列表有数据时没有面板打开，「新建场地」本来是筛选条上的主按钮。
    const fresh = await mountList()
    expect(createButton(fresh.page).classes()).toContain('btn-primary')

    await createButton(page).trigger('click')
    await flushPromises()
    expect(page.findComponent(RoomCreatePanel).exists()).toBe(false)
  })

  it('点行打开详情面板；再点同一行收起，焦点回到那一行', async () => {
    const { page } = await mountList()
    const row = page.findAll('tbody tr')[0]!
    await row.trigger('click')
    await flushPromises()
    expect(page.findComponent(RoomDetailPanel).exists()).toBe(true)
    expect(page.text()).toContain('场地编号')

    await row.trigger('click')
    await flushPromises()
    expect(page.findComponent(RoomDetailPanel).exists()).toBe(false)
    expect(document.activeElement).toBe(row.element)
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
    expect(page.get('.notice--ok').text()).toContain('操房 A的档案已建立，场地编号 13')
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
})
