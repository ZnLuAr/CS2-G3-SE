import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import CoachListPage from '../../src/features/courses/coaches/pages/CoachListPage.vue'
import CoachCreatePanel from '../../src/features/courses/coaches/components/CoachCreatePanel.vue'
import CoachDetailPanel from '../../src/features/courses/coaches/components/CoachDetailPanel.vue'
import { appContextKey } from '../../src/app/context'
import { coachApiKey, type CoachApi, type CoachView } from '../../src/features/courses/coaches/api'
import { ApiError } from '../../src/shared/api/errors'

const CREATED = '2026-11-30T12:00:00Z'
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const LIN1: CoachView = { id: '13', name: '林一', phone: '13800000000', isActive: true, createdAt: CREATED, updatedAt: CREATED }
const LIN2: CoachView = { id: '7', name: '林二', phone: null, isActive: false, createdAt: CREATED, updatedAt: CREATED }

function reply(items: CoachView[], total = items.length, page = 1, pageSize = 20) {
  return { items, total, page, pageSize }
}

// jsdom 没有实现 <dialog> 的 showModal / close：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件，和浏览器一致。
// jsdom 27 也没有实现 scrollIntoView：打开面板时把它滚进视口的一步打桩成空操作。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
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
  listCoaches: ReturnType<typeof vi.fn>
  getCoach: ReturnType<typeof vi.fn>
}

async function mountList(url = '/admin/coaches', listCoaches = vi.fn().mockResolvedValue(reply([LIN1, LIN2])), queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } }), updateCoach = vi.fn(), createCoach: ReturnType<typeof vi.fn> = vi.fn(), getCoachByRequest: ReturnType<typeof vi.fn> = vi.fn().mockReturnValue(new Promise<CoachView>(() => {}))): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/coaches', component: CoachListPage },
      { path: '/elsewhere', component: { template: '<div>别处</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  const getCoach = vi.fn().mockImplementation((coachId: string) => Promise.resolve(coachId === LIN2.id ? LIN2 : LIN1))
  const wrapper = mount({ template: '<RouterView />' }, {
    // 面板与表格行把焦点移到面板标题、行元素：不附到 document，focus() 不会改 document.activeElement。
    attachTo: document.body,
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [coachApiKey as symbol]: { listCoaches, getCoach, getCoachByRequest, createCoach, updateCoach, setCoachActive: vi.fn() } as unknown as CoachApi,
        // 列表页从应用上下文取当前账号放进查询键；上下文用 reactive 对齐真实 store 的 ref 解包。
        [appContextKey as symbol]: { auth: reactive({ actor: ADMIN }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { root: wrapper, page: wrapper.findComponent(CoachListPage), router, queryClient, listCoaches, getCoach }
}

/** 筛选条上的「新建教练」按钮（空状态卡里也有一个，限定 .filters 才不会拿错）。 */
function createButton(page: VueWrapper) {
  const button = page.findAll('.filters button').find(item => item.text() === '新建教练')
  expect(button).toBeDefined()
  return button!
}

describe('教练列表页（模拟响应）', () => {
  it('挂载时按地址栏条件请求列表，结果进记分牌与表格，电话脱敏', async () => {
    const { page, listCoaches } = await mountList('/admin/coaches?keyword=林&page=2', vi.fn().mockResolvedValue(reply([LIN1, LIN2], 41, 2, 20)))
    expect(listCoaches).toHaveBeenCalledWith({ page: 2, pageSize: 20, keyword: '林' }, expect.any(AbortSignal))
    expect(page.get('.board__big').text()).toBe('41')
    const rows = page.findAll('tbody tr').map(row => row.text())
    expect(rows).toHaveLength(2)
    expect(rows[0]).toMatch(/^13林一138\*{4}0000启用/)
    // 联系方式未填的教练在列表里显示占位符。
    expect(rows[1]).toMatch(/^7林二—停用/)
    expect(rows[1]).toContain('停用')
    expect(page.text()).toContain('共 41 位教练')
    expect(page.text()).toContain('时间按浏览器时区显示。')
  })

  it('首次加载失败显示替换式错误态，点重试重新请求', async () => {
    const listCoaches = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(reply([LIN1]))
    const { page, listCoaches: called } = await mountList('/admin/coaches', listCoaches)
    const alert = page.get('[role="alert"]')
    expect(alert.text()).toContain('教练列表加载失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    expect(page.find('tbody').exists()).toBe(false)
    expect(page.find('.board').exists()).toBe(false)

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(page.findAll('tbody tr')).toHaveLength(1)
    expect(called).toHaveBeenCalledTimes(2)
  })

  it('空库的空状态卡里「新建教练」是主按钮；筛选无结果显示清除筛选', async () => {
    const { page, router } = await mountList('/admin/coaches', vi.fn().mockResolvedValue(reply([], 0)))
    expect(page.text()).toContain('还没有教练档案')
    expect(page.get('.state .btn-primary').text()).toBe('新建教练')
    // 空库时筛选条上的「新建教练」降为次按钮，一页只有一个主按钮。
    expect(createButton(page).classes()).toContain('btn-secondary')

    await router.replace('/admin/coaches?keyword=zzz&page=2')
    await flushPromises()
    expect(page.text()).toContain('没有找到符合条件的教练')
    await page.get('.state button').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
  })

  it('页码越界的空结果把地址栏改回第 1 页', async () => {
    const { page, router, listCoaches } = await mountList('/admin/coaches?page=99', vi.fn().mockResolvedValue(reply([], 128, 99, 20)))
    expect(listCoaches).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(router.currentRoute.value.query).toEqual({})
    expect(page.text()).toContain('这一页没有教练记录')
    expect(page.text()).not.toContain('还没有教练档案')
    // 回到第 1 页后即使仍为空也不再改写地址栏。
    expect(listCoaches).toHaveBeenCalledTimes(2)
  })

  it('点「新建教练」打开新建面板并关掉详情，再点一次收起', async () => {
    const { page } = await mountList()
    // 先打开详情，再点「新建教练」：详情让位给新建面板（两个面板互斥）。
    await page.findAll('tbody tr')[0]!.trigger('click')
    await flushPromises()
    expect(page.findComponent(CoachDetailPanel).exists()).toBe(true)

    await createButton(page).trigger('click')
    await flushPromises()
    expect(page.findComponent(CoachCreatePanel).exists()).toBe(true)
    expect(page.findComponent(CoachDetailPanel).exists()).toBe(false)
    // 面板打开时筛选条上的「新建教练」降为次按钮。
    expect(createButton(page).classes()).toContain('btn-secondary')
    // 列表有数据时没有面板打开，「新建教练」本来是筛选条上的主按钮。
    const fresh = await mountList()
    expect(createButton(fresh.page).classes()).toContain('btn-primary')

    await createButton(page).trigger('click')
    await flushPromises()
    expect(page.findComponent(CoachCreatePanel).exists()).toBe(false)
    // 再点一次收起后焦点回到筛选条的「新建教练」，不落到表格容器或页面主体。
    expect(document.activeElement).toBe(createButton(page).element)
  })

  it('新建面板点「取消」收起后，焦点回到筛选条的「新建教练」', async () => {
    const { page } = await mountList()
    await createButton(page).trigger('click')
    await flushPromises()
    expect(page.findComponent(CoachCreatePanel).exists()).toBe(true)
    await page.getComponent(CoachCreatePanel).findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    expect(page.findComponent(CoachCreatePanel).exists()).toBe(false)
    // 「取消」随面板卸载带走焦点：页面把它交还给筛选条的「新建教练」按钮。
    expect(document.activeElement).toBe(createButton(page).element)
  })

  it('点行打开详情面板；再点同一行收起，焦点回到那一行', async () => {
    const { page } = await mountList()
    const row = page.findAll('tbody tr')[0]!
    await row.trigger('click')
    await flushPromises()
    expect(page.findComponent(CoachDetailPanel).exists()).toBe(true)
    expect(page.text()).toContain('教练编号')

    await row.trigger('click')
    await flushPromises()
    expect(page.findComponent(CoachDetailPanel).exists()).toBe(false)
    expect(document.activeElement).toBe(row.element)
  })

  it('详情面板保存成功后列表经缓存失效重新请求', async () => {
    const updated: CoachView = { ...LIN1, name: '林一一', updatedAt: '2026-12-07T12:00:00Z' }
    const { page, listCoaches } = await mountList('/admin/coaches', vi.fn().mockResolvedValue(reply([LIN1, LIN2])), new QueryClient({ defaultOptions: { queries: { retry: false } } }), vi.fn().mockResolvedValue(updated))
    await page.findAll('tbody tr')[0]!.trigger('click')
    await flushPromises()
    // 在详情面板里走一次真实保存：成功后只经列表缓存失效这一条路径重新请求列表。
    const panel = page.getComponent(CoachDetailPanel)
    await panel.findAll('button').find(button => button.text() === '修改资料')!.trigger('click')
    await flushPromises()
    await panel.findAll('input')[0]!.setValue('林一一')
    await panel.findAll('input')[1]!.setValue('13800000000')
    await panel.get('form').trigger('submit')
    await flushPromises()
    expect(page.get('.notice--ok').text()).toContain('教练资料已保存')
    await vi.waitFor(() => expect(listCoaches).toHaveBeenCalledTimes(2))
  })

  it('建档成功落地详情：面板显示「教练已建档」与编号提示；点行打开的详情不带这个提示', async () => {
    const { page } = await mountList()
    await createButton(page).trigger('click')
    await flushPromises()
    // 模拟新建面板发出 created：页面关新建、开详情并带建档成功的提示。
    await page.getComponent(CoachCreatePanel).vm.$emit('created', LIN1)
    await flushPromises()
    expect(page.findComponent(CoachDetailPanel).exists()).toBe(true)
    expect(page.get('.notice--ok').text()).toContain('教练已建档')
    expect(page.get('.notice--ok').text()).toContain('林一的档案已建立，教练编号 13')
    expect(page.get('.notice--ok').text()).toContain('教练账号需要在账号管理里关联这份档案')

    // 收起再点行打开同一位教练：详情没有建档提示。
    await page.findAll('button').find(button => button.text() === '收起')!.trigger('click')
    await flushPromises()
    await page.findAll('tbody tr')[0]!.trigger('click')
    await flushPromises()
    expect(page.findComponent(CoachDetailPanel).exists()).toBe(true)
    expect(page.find('.notice--ok').exists()).toBe(false)
  })

  it('建档成功落地详情后收起：没有触发行，表格滚回视口内且焦点落在表格上', async () => {
    const { page } = await mountList()
    await createButton(page).trigger('click')
    await flushPromises()
    await page.getComponent(CoachCreatePanel).vm.$emit('created', LIN1)
    await flushPromises()
    expect(page.findComponent(CoachDetailPanel).exists()).toBe(true)

    // 页面没有顶栏元素，表格整个在视口下方：页面先滚动窗口把它滚回来，再把焦点交给它。
    const table = page.get('table.coach-table').element
    table.getBoundingClientRect = () => ({ top: window.innerHeight + 100, bottom: window.innerHeight + 400 } as DOMRect)
    // jsdom 没有实现窗口滚动：打桩后断言调用。
    const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => {})

    await page.findAll('button').find(button => button.text() === '收起')!.trigger('click')
    await flushPromises()
    expect(page.findComponent(CoachDetailPanel).exists()).toBe(false)
    expect(scrollTo).toHaveBeenCalledOnce()
    expect(document.activeElement).toBe(table)
  })

  it('待核实的面板在离开本页时：确认只决定是否离开，不改地址栏条件也不收起面板', async () => {
    // createCoach 未配置应答（返回 undefined）：2xx 形状不对按结果未知处理，停在待核实（核实查询挂起）。
    const { page, router } = await mountList('/admin/coaches', vi.fn().mockResolvedValue(reply([LIN1])))
    await createButton(page).trigger('click')
    await flushPromises()
    const form = page.getComponent(CoachCreatePanel)
    await form.findAll('input')[0]!.setValue('林三')
    await form.get('form').trigger('submit')
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('建档结果待核实')

    // 离开守卫等确认期间改地址栏会另起导航、取消正在进行的跳转：离开路径的确认只决定是否离开。
    // 组件引用在离开前取好：确认离开后列表页随路由卸载，findComponent 不再找得到它。
    const panel = page.getComponent(CoachCreatePanel)
    void router.push('/elsewhere')
    await flushPromises()
    const dialog = page.get('dialog')
    expect(dialog.text()).toContain('离开后这次待核实状态不会保留')
    expect(dialog.text()).toContain('留在此页')
    await dialog.get('.btn-danger').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/elsewhere')
    expect(router.currentRoute.value.query).toEqual({})
    expect(panel.emitted('close')).toBeUndefined()

    // 「留在此页」：跳转被取消，面板与待核实提示都还在。
    const staying = await mountList('/admin/coaches', vi.fn().mockResolvedValue(reply([LIN1])))
    await createButton(staying.page).trigger('click')
    await flushPromises()
    const stayingForm = staying.page.getComponent(CoachCreatePanel)
    await stayingForm.findAll('input')[0]!.setValue('林三')
    await stayingForm.get('form').trigger('submit')
    await flushPromises()
    void staying.router.push('/elsewhere')
    await flushPromises()
    await staying.page.get('dialog').get('.btn-primary').trigger('click')
    await flushPromises()
    expect(staying.router.currentRoute.value.path).toBe('/admin/coaches')
    expect(staying.page.findComponent(CoachCreatePanel).exists()).toBe(true)
    expect(staying.page.get('.notice--warn').text()).toContain('建档结果待核实')
  })

  // 提交在途的三条出口（点「新建教练」、点行、离开本页）都要先确认：迟到的「结果未知且核实失败」
  // 没有人接的话，列表缓存不失效、下一次全新提交换新请求编号，可能建出重复档案。
  async function submitInFlight(): Promise<{ page: VueWrapper; router: ReturnType<typeof createRouter>; createCoach: ReturnType<typeof vi.fn> }> {
    const createCoach = vi.fn().mockReturnValue(new Promise<CoachView>(() => {}))
    const { page, router } = await mountList('/admin/coaches', vi.fn().mockResolvedValue(reply([LIN1, LIN2])), undefined, undefined, createCoach)
    await createButton(page).trigger('click')
    await flushPromises()
    const form = page.getComponent(CoachCreatePanel)
    await form.findAll('input')[0]!.setValue('林三')
    await form.get('form').trigger('submit')
    await flushPromises()
    expect(createCoach).toHaveBeenCalledTimes(1)
    return { page, router, createCoach }
  }

  it('提交在途时再点「新建教练」：先确认才收起，取消则留在面板', async () => {
    const { page } = await submitInFlight()
    expect(page.find('.notice--warn').exists()).toBe(false)
    await createButton(page).trigger('click')
    await flushPromises()
    const dialog = page.get('dialog')
    expect(dialog.text()).toContain('收起后这次待核实状态不会保留')
    await dialog.get('.btn-primary').trigger('click')
    await flushPromises()
    expect(page.findComponent(CoachCreatePanel).exists()).toBe(true)

    // 确认收起：面板卸载，这次在途提交由管理员自己结束。
    await createButton(page).trigger('click')
    await flushPromises()
    await page.get('dialog').get('.btn-danger').trigger('click')
    await flushPromises()
    expect(page.findComponent(CoachCreatePanel).exists()).toBe(false)
  })

  it('提交在途时点表格行：先确认才切到详情，取消则留在新建面板', async () => {
    const { page } = await submitInFlight()
    await page.findAll('tbody tr')[0]!.trigger('click')
    await flushPromises()
    const dialog = page.get('dialog')
    expect(dialog.text()).toContain('收起后这次待核实状态不会保留')
    await dialog.get('.btn-primary').trigger('click')
    await flushPromises()
    expect(page.findComponent(CoachCreatePanel).exists()).toBe(true)
    expect(page.findComponent(CoachDetailPanel).exists()).toBe(false)
  })

  it('提交在途时离开本页：先确认才放行，取消则留在本页', async () => {
    const { page, router } = await submitInFlight()
    void router.push('/elsewhere')
    await flushPromises()
    const dialog = page.get('dialog')
    expect(dialog.text()).toContain('离开后这次待核实状态不会保留')
    await dialog.get('.btn-primary').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/coaches')
    expect(page.findComponent(CoachCreatePanel).exists()).toBe(true)
  })

  // 首次提交结果未知、自动核实查不到（404）之后再点「重新提交」：新的 POST 在途期间三条出口同样先确认，
  // 之前核对过的结论不豁免这次在途命令——否则迟到的「结果未知且核实失败」同样没有人接。
  async function resubmitInFlight(): Promise<{ page: VueWrapper; router: ReturnType<typeof createRouter>; createCoach: ReturnType<typeof vi.fn> }> {
    const createCoach = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'HttpError', 'verify'))
      .mockReturnValueOnce(new Promise<CoachView>(() => {}))
    const getCoachByRequest = vi.fn().mockRejectedValue(failure(404, '没有这次提交的记录'))
    const { page, router } = await mountList('/admin/coaches', vi.fn().mockResolvedValue(reply([LIN1, LIN2])), undefined, undefined, createCoach, getCoachByRequest)
    await createButton(page).trigger('click')
    await flushPromises()
    const form = page.getComponent(CoachCreatePanel)
    await form.findAll('input')[0]!.setValue('林三')
    await form.get('form').trigger('submit')
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('这次提交没有建立教练档案')
    await form.findAll('button').find(button => button.text() === '重新提交')!.trigger('click')
    await flushPromises()
    expect(createCoach).toHaveBeenCalledTimes(2)
    return { page, router, createCoach }
  }

  it('重新提交在途时离开本页：先确认才放行，取消则留在本页', async () => {
    const { page, router } = await resubmitInFlight()
    void router.push('/elsewhere')
    await flushPromises()
    const dialog = page.get('dialog')
    expect(dialog.text()).toContain('离开后这次待核实状态不会保留')
    await dialog.get('.btn-primary').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/coaches')
    expect(page.findComponent(CoachCreatePanel).exists()).toBe(true)
    // 取消后仍停在查不到的结论上，「重新提交」仍在途。
    expect(page.get('.notice--warn').text()).toContain('这次提交没有建立教练档案')
  })

  it('重新提交在途时再点「新建教练」：先确认才收起，取消则留在面板', async () => {
    const { page } = await resubmitInFlight()
    await createButton(page).trigger('click')
    await flushPromises()
    const dialog = page.get('dialog')
    expect(dialog.text()).toContain('收起后这次待核实状态不会保留')
    await dialog.get('.btn-primary').trigger('click')
    await flushPromises()
    expect(page.findComponent(CoachCreatePanel).exists()).toBe(true)

    // 确认收起：面板卸载，这次在途提交由管理员自己结束。
    await createButton(page).trigger('click')
    await flushPromises()
    await page.get('dialog').get('.btn-danger').trigger('click')
    await flushPromises()
    expect(page.findComponent(CoachCreatePanel).exists()).toBe(false)
  })

  it('重新提交在途时点表格行：先确认才切到详情，取消则留在新建面板', async () => {
    const { page } = await resubmitInFlight()
    await page.findAll('tbody tr')[0]!.trigger('click')
    await flushPromises()
    const dialog = page.get('dialog')
    expect(dialog.text()).toContain('收起后这次待核实状态不会保留')
    await dialog.get('.btn-primary').trigger('click')
    await flushPromises()
    expect(page.findComponent(CoachCreatePanel).exists()).toBe(true)
    expect(page.findComponent(CoachDetailPanel).exists()).toBe(false)
  })
})
