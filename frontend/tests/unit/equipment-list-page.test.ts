import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import EquipmentListPage from '../../src/features/equipment/pages/EquipmentListPage.vue'
import { appContextKey } from '../../src/app/context'
import { equipmentApiKey, type EquipmentApi, type EquipmentView } from '../../src/features/equipment/api'
import { ApiError } from '../../src/shared/api/errors'
import { formatDateTime } from '../../src/shared/format'
import type { Actor } from '../../src/shared/api/types'

const UPDATED = '2026-12-01T08:00:00Z'
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const MEMBER: Actor = { accountId: '7', role: 'member', memberId: '12', coachId: null }

const TREADMILL: EquipmentView = { id: '9007199254740993', assetCode: 'TM-01', name: '跑步机 01', location: '一楼有氧区', status: 'available', createdAt: UPDATED, updatedAt: UPDATED }
const DUMBBELL: EquipmentView = { id: '6', assetCode: 'DB-02', name: '可调哑铃架', location: '二楼力量区', status: 'maintenance', createdAt: UPDATED, updatedAt: UPDATED }
const BENCH: EquipmentView = { id: '12', assetCode: 'BC-03', name: '卧推架', location: '二楼力量区', status: 'retired', createdAt: UPDATED, updatedAt: UPDATED }

function reply(items: EquipmentView[], total = items.length, page = 1, pageSize = 20) {
  return { items, total, page, pageSize }
}

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  listEquipment: ReturnType<typeof vi.fn>
}

async function mountList(url = '/equipment', actor: Actor = MEMBER, listEquipment = vi.fn().mockResolvedValue(reply([TREADMILL, DUMBBELL, BENCH])), queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/equipment', component: EquipmentListPage },
      { path: '/admin/equipment', component: EquipmentListPage },
      { path: '/admin/equipment/new', component: { template: '<div>建档页</div>' } },
      { path: '/equipment/:equipmentId', component: { template: '<div>详情 {{ $route.params.equipmentId }}</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  const wrapper = mount(EquipmentListPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [equipmentApiKey as symbol]: { listEquipment } as unknown as EquipmentApi,
        // 列表页从应用上下文取当前账号放进查询键、取角色决定录入入口。
        [appContextKey as symbol]: { auth: reactive({ actor }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, listEquipment }
}

async function go(wrapper: VueWrapper, url: string): Promise<void> {
  await wrapper.vm.$router.replace(url)
  await flushPromises()
}

describe('器械列表页（模拟响应）', () => {
  it('首次加载先显示加载反馈，随后按编号、资产编号、名称、位置、状态与更新时间渲染每一行', async () => {
    let resolve!: (value: ReturnType<typeof reply>) => void
    const pending = new Promise<ReturnType<typeof reply>>(done => { resolve = done })
    const listEquipment = vi.fn().mockReturnValue(pending)
    const { wrapper } = await mountList('/equipment', MEMBER, listEquipment)
    expect(listEquipment).toHaveBeenCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(wrapper.get('[role="status"]').text()).toBe('正在加载器械列表…')

    resolve(reply([TREADMILL, DUMBBELL, BENCH]))
    await flushPromises()
    expect(wrapper.find('.loading').exists()).toBe(false)
    const rows = wrapper.findAll('tbody tr').map(row => row.text())
    // 编号超过 2^53 的器械照常用十进制字符串渲染，不丢精度。
    expect(rows[0]).toMatch(/^9007199254740993TM-01跑步机 01一楼有氧区可用/)
    expect(rows[1]).toMatch(/^6DB-02可调哑铃架二楼力量区维修中/)
    expect(rows[2]).toMatch(/^12BC-03卧推架二楼力量区已报废/)
    expect(rows[0]).toContain(formatDateTime(UPDATED))
    expect(wrapper.text()).toContain('共 3 件器械')
    expect(wrapper.text()).toContain('时间按浏览器时区显示。')
  })

  it('管理员空库：空状态块里给「录入器械」主按钮，筛选条上的同名按钮降为次按钮；非管理员空库没有动作', async () => {
    const admin = await mountList('/admin/equipment', ADMIN, vi.fn().mockResolvedValue(reply([], 0)))
    expect(admin.wrapper.text()).toContain('还没有器械档案')
    expect(admin.wrapper.text()).toContain('录入第一件器械后，会员、教练和前台就能在这里查询和报修。')
    expect(admin.wrapper.get('.state a.btn-primary').text()).toBe('录入器械')
    expect(admin.wrapper.get('.state a.btn-primary').attributes('href')).toBe('/admin/equipment/new')
    expect(admin.wrapper.findAll('.btn-primary')).toHaveLength(1)
    expect(admin.wrapper.get('.filters a.btn-secondary').text()).toBe('录入器械')
    // 空态没有时间可读，时区页脚只在有表格的分支里出现。
    expect(admin.wrapper.find('.footnote').exists()).toBe(false)

    const member = await mountList('/equipment', MEMBER, vi.fn().mockResolvedValue(reply([], 0)))
    expect(member.wrapper.text()).toContain('还没有器械档案')
    expect(member.wrapper.text()).toContain('器械由管理员录入，录入后就可以在这里查询和报修。')
    expect(member.wrapper.find('.state a').exists()).toBe(false)
    expect(member.wrapper.find('.filters a').exists()).toBe(false)
    expect(member.wrapper.findAll('.btn-primary')).toHaveLength(0)
    expect(member.wrapper.find('.footnote').exists()).toBe(false)
  })

  it('按关键词搜索写入地址栏并回到第一页，请求只带填写了的筛选项', async () => {
    const { wrapper, router, listEquipment } = await mountList('/equipment?page=3')
    expect(listEquipment).toHaveBeenLastCalledWith({ page: 3, pageSize: 20 }, expect.any(AbortSignal))
    await wrapper.get('input[aria-label="关键词"]').setValue(' tm ')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ keyword: 'tm' })
    expect(listEquipment).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, keyword: 'tm' }, expect.any(AbortSignal))
    expect(wrapper.get('.btn-quiet').text()).toBe('清除筛选')
  })

  it('状态四段选择立即生效并回到第一页，aria-pressed 指示当前段', async () => {
    const { wrapper, router, listEquipment } = await mountList('/equipment?keyword=tm&status=available')
    expect(listEquipment).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, keyword: 'tm', status: 'available' }, expect.any(AbortSignal))
    expect(wrapper.findAll('.seg button').map(button => [button.text(), button.attributes('aria-pressed')]))
      .toEqual([['全部', 'false'], ['可用', 'true'], ['维修中', 'false'], ['已报废', 'false']])
    expect(wrapper.findAll('.board__cell--filter .board__text').map(el => el.text())).toEqual(['关键词「tm」', '状态 可用'])

    await wrapper.findAll('.seg button')[3]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ keyword: 'tm', status: 'retired' })
    expect(listEquipment).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, keyword: 'tm', status: 'retired' }, expect.any(AbortSignal))
  })

  it('清除筛选时一并清掉输入框里的草稿，关键词与状态都还原', async () => {
    const { wrapper, router, listEquipment } = await mountList('/equipment?keyword=tm&status=maintenance')
    await wrapper.get('input[aria-label="关键词"]').setValue('DB')
    await wrapper.get('.filters .btn-quiet').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect((wrapper.get('input[aria-label="关键词"]').element as HTMLInputElement).value).toBe('')
    expect(listEquipment).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(wrapper.get('.board__cell--filter .board__text').text()).toBe('未筛选')
  })

  it('筛选关键词输入按 Unicode 码点截断到 100：增补平面字符后的尾字保留，超出部分截断', async () => {
    const { wrapper } = await mountList('/equipment')
    const input = wrapper.get('input[aria-label="关键词"]')
    // 输入框不用原生 maxlength（按 UTF-16 单元计数），改用与地址栏解析同一个码点截断函数。
    expect(input.attributes('maxlength')).toBeUndefined()
    await input.setValue('𝐀'.repeat(50) + 'B')
    expect((input.element as HTMLInputElement).value).toBe('𝐀'.repeat(50) + 'B')
    await input.setValue('𝐀'.repeat(101) + '尾')
    expect((input.element as HTMLInputElement).value).toBe('𝐀'.repeat(100))
  })

  it('有数据时管理员的筛选条上是本页唯一的主按钮，非管理员没有主按钮；点击行或名称进入器械详情', async () => {
    const admin = await mountList('/admin/equipment', ADMIN)
    expect(admin.wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['录入器械'])
    expect(admin.wrapper.get('.filters .btn-primary').attributes('href')).toBe('/admin/equipment/new')

    const member = await mountList('/equipment', MEMBER)
    expect(member.wrapper.findAll('.btn-primary')).toHaveLength(0)
    expect(member.wrapper.get('tbody .name').attributes('href')).toBe('/equipment/9007199254740993')
    await member.wrapper.get('tbody tr').trigger('click')
    await flushPromises()
    expect(member.router.currentRoute.value.path).toBe('/equipment/9007199254740993')
  })

  it('筛选无结果时提供清除筛选并还原地址栏；越界页回到第 1 页，不停在空页上', async () => {
    const listEquipment = vi.fn()
      // 第 2 页无结果时守卫先把它拉回第 1 页，再按第 1 页的空结果显示「没有找到匹配的器械」。
      .mockResolvedValueOnce(reply([], 0, 2, 20))
      .mockResolvedValueOnce(reply([], 0))
      .mockResolvedValueOnce(reply([TREADMILL]))
      // 越界页与本页都为空但总数为 1：守卫拉回第 1 页后仍停在空页上，提示「这一页没有器械记录」。
      .mockResolvedValue(reply([], 1, 99, 20))
    const { wrapper, router } = await mountList('/equipment?keyword=zzz&page=2', MEMBER, listEquipment)
    expect(router.currentRoute.value.query).toEqual({ keyword: 'zzz' })
    expect(wrapper.text()).toContain('没有找到匹配的器械')
    expect(wrapper.text()).toContain('换个关键词或状态再筛，或清除筛选查看全部。')
    await wrapper.get('.state button').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect(listEquipment).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))

    await go(wrapper, '/equipment?page=99')
    expect(listEquipment).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(router.currentRoute.value.query).toEqual({})
    expect(wrapper.text()).toContain('这一页没有器械记录')
    expect(wrapper.text()).not.toContain('还没有器械档案')
  })

  it('加载失败按恢复动作给出原因，重试重新请求；翻页后的失败用替换式的错误态', async () => {
    const listEquipment = vi.fn()
      .mockResolvedValueOnce(reply([TREADMILL]))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockRejectedValueOnce(failure(403, '当前角色不能查询器械列表'))
    const { wrapper } = await mountList('/equipment', MEMBER, listEquipment)
    await go(wrapper, '/equipment?page=2')
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('器械列表加载失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    expect(wrapper.find('tbody').exists()).toBe(false)
    expect(wrapper.find('.board').exists()).toBe(false)
    // 替换式错误态没有表格，也不显示时区页脚。
    expect(wrapper.find('.footnote').exists()).toBe(false)

    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('当前角色不能查询器械列表')
    expect(listEquipment).toHaveBeenCalledTimes(3)
  })

  it('首次加载成功后后台刷新失败：保留表格与记分牌，上方显示刷新失败与重试，重试成功后撤掉', async () => {
    const listEquipment = vi.fn()
      .mockResolvedValueOnce(reply([TREADMILL, DUMBBELL, BENCH]))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(reply([TREADMILL, DUMBBELL, BENCH]))
    const { wrapper, queryClient } = await mountList('/equipment', MEMBER, listEquipment)
    expect(wrapper.findAll('tbody tr')).toHaveLength(3)

    await queryClient.refetchQueries({ queryKey: ['equipment'] })
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('器械列表刷新失败')
    expect(wrapper.get('.board__big').text()).toBe('3')
    expect(wrapper.findAll('tbody tr')).toHaveLength(3)
    expect(wrapper.text()).toContain('共 3 件器械')

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.findAll('tbody tr')).toHaveLength(3)
    expect(listEquipment).toHaveBeenCalledTimes(3)
  })
})
