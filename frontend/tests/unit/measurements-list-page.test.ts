import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter, type RouteComponent } from 'vue-router'
import MemberMeasurementsPage from '../../src/features/measurements/pages/MemberMeasurementsPage.vue'
import CoachMemberMeasurementsPage from '../../src/features/measurements/pages/CoachMemberMeasurementsPage.vue'
import { appContextKey } from '../../src/app/context'
import { measurementApiKey, type MeasurementApi, type MeasurementView } from '../../src/features/measurements/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor, Page } from '../../src/shared/api/types'

const RECORDED = '2026-10-19T02:00:00Z'

function view(overrides: Partial<MeasurementView> = {}): MeasurementView {
  return {
    id: '7', memberId: '12', coachId: '13',
    measuredAt: RECORDED, createdAt: '2026-10-19T03:00:00Z',
    heightCm: '172.00', weightKg: '65.50', bodyFatPct: '21.30',
    ...overrides,
  }
}

function reply(items: MeasurementView[], total = items.length, page = 1, pageSize = 20): Page<MeasurementView> {
  return { items, total, page, pageSize }
}

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

const MEMBER: Actor = { accountId: '2', role: 'member', memberId: '12', coachId: null }
const COACH: Actor = { accountId: '3', role: 'coach', memberId: null, coachId: '13' }

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  listMeasurements: ReturnType<typeof vi.fn>
  compare: ReturnType<typeof vi.fn>
  queryClient: QueryClient
}

async function mountPage(options: {
  url: string
  component: RouteComponent
  actor: Actor
  listMeasurements?: ReturnType<typeof vi.fn>
}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/measurements', component: options.component },
      { path: '/coach/measurements', component: options.component },
      { path: '/coach/members/:memberId/measurements', component: options.component },
      { path: '/sessions', component: { template: '<div>首页</div>' } },
    ],
  })
  router.push(options.url)
  await router.isReady()
  const listMeasurements = options.listMeasurements ?? vi.fn().mockResolvedValue(reply([view()]))
  // 对比区会按选项数量自动发一次对比查询；默认回一份合同形状的对比结果。
  const compare = vi.fn().mockResolvedValue({
    before: view(), after: view({ id: '9', weightKg: '66.70' }),
    heightDeltaCm: '0.00', weightDeltaKg: '1.20', bodyFatDeltaPct: null,
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [measurementApiKey as symbol]: { listMeasurements, getMeasurement: vi.fn(), compare, recordMeasurement: vi.fn() } as unknown as MeasurementApi,
        // Pinia store 读出来就是解包后的值，用 reactive 对齐（reactive 会解包 ref）。
        [appContextKey as symbol]: { auth: reactive({ actor: ref(options.actor) }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, listMeasurements, compare, queryClient }
}

describe('会员体测页（模拟响应）', () => {
  it('加载完成后渲染列表与记分牌，编号与时间用数字字体类', async () => {
    const { wrapper } = await mountPage({ url: '/measurements', component: MemberMeasurementsPage, actor: MEMBER })
    const rows = wrapper.findAll('tbody tr').filter(row => !row.classes().includes('expanded-row'))
    expect(rows).toHaveLength(1)
    expect(rows[0]!.text()).toContain('172.00')
    expect(rows[0]!.text()).toContain('21.30')
    expect(wrapper.get('.board__big').text()).toBe('1')
    expect(wrapper.text()).toContain('本人')
    expect(wrapper.text()).toContain('时间按浏览器时区显示。')
    // 有记录时对比区随列表出现；只有一条时对比区给「记录不足」提示。
    expect(wrapper.find('.compare').exists()).toBe(true)
    // 会员页没有录入表单，也没有主按钮。
    expect(wrapper.find('form').exists()).toBe(false)
    expect(wrapper.findAll('.btn-primary')).toHaveLength(0)
  })

  it('点「详情」行内展开键值详情，再点收起；展开另一行时收起前一行', async () => {
    const noFatView = { id: '9', measuredAt: '2026-09-19T02:00:00Z', bodyFatPct: null }
    const { wrapper } = await mountPage({
      url: '/measurements', component: MemberMeasurementsPage, actor: MEMBER,
      listMeasurements: vi.fn().mockResolvedValue(reply([view(), view(noFatView)])),
    })
    expect(wrapper.find('.expanded-row').exists()).toBe(false)
    const buttons = wrapper.findAll('tbody tr').filter(row => !row.classes().includes('expanded-row'))
      .map(row => row.get('button'))
    await buttons[0]!.trigger('click')
    await flushPromises()
    expect(wrapper.find('.expanded-row').exists()).toBe(true)
    expect(wrapper.get('.expanded-row').text()).toContain('记录编号')
    expect(wrapper.get('.expanded-row').text()).toContain('录入时间')
    // 第一条记录体脂已测，详情显示数值。
    expect(wrapper.get('.expanded-row').text()).toContain('21.30')
    // 展开另一行（体脂未测）时收起前一行，详情里体脂显示「未测」。
    await buttons[1]!.trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.expanded-row')).toHaveLength(1)
    expect(wrapper.get('.expanded-row').text()).toContain('未测')
    await buttons[1]!.trigger('click')
    await flushPromises()
    expect(wrapper.find('.expanded-row').exists()).toBe(false)
  })

  it('空库提示还没有体测记录，且对当前查询的完整结果下结论', async () => {
    const { wrapper } = await mountPage({
      url: '/measurements', component: MemberMeasurementsPage, actor: MEMBER,
      listMeasurements: vi.fn().mockResolvedValue(reply([], 0)),
    })
    expect(wrapper.text()).toContain('还没有体测记录')
    expect(wrapper.text()).toContain('完成第一次体测后')
    // 零条记录不渲染对比分节：列表空态已交代下一步，不再叠一层「记录不足」空态。
    expect(wrapper.find('.compare').exists()).toBe(false)
    // 时区脚注只随非空列表出现，空库没有记录时间可对照。
    expect(wrapper.text()).not.toContain('时间按浏览器时区显示。')
  })

  it('首次加载失败用替换式错误态并给重试；重试成功后撤掉', async () => {
    const listMeasurements = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(reply([view()]))
      .mockResolvedValue(reply([view()]))
    const { wrapper } = await mountPage({ url: '/measurements', component: MemberMeasurementsPage, actor: MEMBER, listMeasurements })
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('体测记录加载失败')
    expect(wrapper.find('.board').exists()).toBe(false)
    // 替换式错误态没有列表，时区脚注一并撤掉。
    expect(wrapper.find('.footnote').exists()).toBe(false)
    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.get('.board__big').text()).toBe('1')
  })

  it('数据级 403 显示后端文案与返回首页', async () => {
    const { wrapper } = await mountPage({
      url: '/measurements', component: MemberMeasurementsPage, actor: MEMBER,
      listMeasurements: vi.fn().mockRejectedValue(failure(403, '会员只能查询本人的体测记录', 'PermissionDenied')),
    })
    expect(wrapper.get('[role="alert"]').text()).toContain('会员只能查询本人的体测记录')
    // 错误态没有列表，时区脚注一并撤掉。
    expect(wrapper.find('.footnote').exists()).toBe(false)
  })

  it('账号未关联会员档案时不发请求，显示可读错误', async () => {
    const listMeasurements = vi.fn()
    const { wrapper } = await mountPage({
      url: '/measurements', component: MemberMeasurementsPage,
      actor: { ...MEMBER, memberId: null }, listMeasurements,
    })
    expect(listMeasurements).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('当前账号尚未关联会员档案。')
    // 无档案态没有记录时间，时区脚注不渲染。
    expect(wrapper.find('.footnote').exists()).toBe(false)
  })

  it('翻页写入地址栏，请求只带分页参数', async () => {
    // 两条记录、第二页仍有内容，「下一页」才可点。
    const { wrapper, router, listMeasurements } = await mountPage({
      url: '/measurements', component: MemberMeasurementsPage, actor: MEMBER,
      listMeasurements: vi.fn().mockResolvedValue(reply([view(), view({ id: '9' })], 21, 1, 20)),
    })
    // 对比区选项查询也调 listMeasurements（每页 100 条），断言时排除它。
    const listCalls = () => listMeasurements.mock.calls.filter(([{ pageSize }]) => pageSize !== 100)
    expect(listCalls().at(-1)).toEqual([{ memberId: '12', page: 1, pageSize: 20 }, expect.any(AbortSignal)])
    await wrapper.findAll('.pages button').at(-1)!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ page: '2' })
    expect(listCalls().at(-1)).toEqual([{ memberId: '12', page: 2, pageSize: 20 }, expect.any(AbortSignal)])
  })

  it('已有结果后的刷新失败保留表格与分页', async () => {
    // 列表的第一次请求成功，之后列表的刷新都失败；对比区的选项请求（每页 100 条）照常成功。
    let listCalls = 0
    const listMeasurements = vi.fn().mockImplementation((params: { pageSize: number }) =>
      params.pageSize === 100 || listCalls++ === 0
        ? Promise.resolve(reply([view(), view({ id: '9' })], 21, 1, 20))
        : Promise.reject(failure(null, '暂时无法连接服务，请稍后重试。')))
    const { wrapper, queryClient } = await mountPage({ url: '/measurements', component: MemberMeasurementsPage, actor: MEMBER, listMeasurements })
    const rows = () => wrapper.findAll('tbody tr').filter(row => !row.classes().includes('expanded-row'))
    expect(rows()).toHaveLength(2)
    // 同一页的刷新失败：缓存里已有这一页的结果，表格与分页保留，只在上方给出「体测记录刷新失败」与重试。
    await queryClient.invalidateQueries({ queryKey: ['measurements', '2', 'list'] })
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('体测记录刷新失败')
    expect(rows()).toHaveLength(2)
    expect(wrapper.find('.pages').exists()).toBe(true)
  })

  it('越界回第 1 页', async () => {
    const listMeasurements = vi.fn().mockImplementation((params: { page: number; pageSize: number }) =>
      Promise.resolve(params.page === 99 ? reply([], 0, 99, params.pageSize) : reply([view()], 1, 1, params.pageSize)))
    const { wrapper, router } = await mountPage({ url: '/measurements?page=99', component: MemberMeasurementsPage, actor: MEMBER, listMeasurements })
    await flushPromises()
    // 地址栏回到第 1 页（默认值不带参数），列表按第 1 页重取。
    expect(router.currentRoute.value.query).toEqual({})
    const listCalls = () => listMeasurements.mock.calls.filter(([{ pageSize }]) => pageSize !== 100)
    expect(listCalls().at(-1)).toEqual([{ memberId: '12', page: 1, pageSize: 20 }, expect.any(AbortSignal)])
    expect(wrapper.get('.board__big').text()).toBe('1')
  })

  it('切换每页条数回到第 1 页', async () => {
    const { wrapper, router, listMeasurements } = await mountPage({
      url: '/measurements?page=2', component: MemberMeasurementsPage, actor: MEMBER,
      listMeasurements: vi.fn().mockResolvedValue(reply([view()], 41, 2, 20)),
    })
    const listCalls = () => listMeasurements.mock.calls.filter(([{ pageSize }]) => pageSize !== 100)
    expect(listCalls().at(-1)).toEqual([{ memberId: '12', page: 2, pageSize: 20 }, expect.any(AbortSignal)])
    // 每页条数改成 50：地址栏去掉页码、只留 pageSize，列表按第 1 页、每页 50 条重取。
    await wrapper.get('select[aria-label="每页条数"]').setValue('50')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ pageSize: '50' })
    expect(listCalls().at(-1)).toEqual([{ memberId: '12', page: 1, pageSize: 50 }, expect.any(AbortSignal)])
  })
})

describe('教练体测页（模拟响应）', () => {
  it('非法会员编号不发请求，显示编号错误与返回入口', async () => {
    const listMeasurements = vi.fn()
    const { wrapper } = await mountPage({
      url: '/coach/members/abc/measurements', component: CoachMemberMeasurementsPage, actor: COACH, listMeasurements,
    })
    expect(listMeasurements).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('会员编号不正确')
    expect(wrapper.get('.state a').text()).toBe('返回入口')
  })

  it('完整页面态：录入表单是唯一主按钮，记分牌筛选格显示会员编号，列表带会员编号列', async () => {
    const { wrapper } = await mountPage({
      url: '/coach/members/12/measurements', component: CoachMemberMeasurementsPage, actor: COACH,
    })
    expect(wrapper.findAll('.btn-primary')).toHaveLength(1)
    expect(wrapper.get('.board__cell--filter').text()).toContain('会员 12')
    expect(wrapper.text()).toContain('会员编号')
    expect(wrapper.text()).toContain('返回会员体测')
    expect(wrapper.text()).toContain('时间按浏览器时区显示。')
  })

  it('教练页空库提示为他完成一节有效课程后可以录入', async () => {
    const { wrapper } = await mountPage({
      url: '/coach/members/12/measurements', component: CoachMemberMeasurementsPage, actor: COACH,
      listMeasurements: vi.fn().mockResolvedValue(reply([], 0)),
    })
    expect(wrapper.text()).toContain('这名会员还没有可见的体测记录')
    expect(wrapper.text()).toContain('为他完成一节有效课程后可以录入体测。')
  })

  it('数据级 403（无授权）显示后端文案与返回首页', async () => {
    const { wrapper } = await mountPage({
      url: '/coach/members/12/measurements', component: CoachMemberMeasurementsPage, actor: COACH,
      listMeasurements: vi.fn().mockRejectedValue(failure(403, '没有该会员当前有效的授课预约', 'PermissionDenied')),
    })
    expect(wrapper.get('[role="alert"]').text()).toContain('没有该会员当前有效的授课预约')
    expect(wrapper.text()).toContain('返回首页')
    // 403 是替换式错误态：录入表单与主按钮一并撤掉，页面上不留可提交的控件。
    expect(wrapper.find('form').exists()).toBe(false)
    expect(wrapper.findAll('.btn-primary')).toHaveLength(0)
  })

  it('编号入口态：输入合法编号后替换地址进入完整页面，非法编号在字段下报错', async () => {
    const { wrapper, router, listMeasurements } = await mountPage({
      url: '/coach/measurements', component: CoachMemberMeasurementsPage, actor: COACH,
    })
    expect(listMeasurements).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('教练课表上线前，请从会员的预约记录中获取会员编号。')
    // 入口是真正的表单：点「进入」或在输入框回车都触发进入。
    const entryForm = wrapper.get('form[aria-label="会员编号入口"]')
    expect(entryForm.classes()).toEqual(expect.arrayContaining(['sheet', 'form']))

    await entryForm.get('#entry-member').setValue('0abc')
    // jsdom 里点击 submit 按钮不会派发表单的 submit 事件，这里直接触发 submit；真实点击路径由浏览器用例覆盖。
    await entryForm.trigger('submit')
    expect(wrapper.text()).toContain('会员编号应是不以 0 开头的正整数。')
    expect(router.currentRoute.value.path).toBe('/coach/measurements')

    await entryForm.get('#entry-member').setValue('34')
    await entryForm.trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/coach/members/34/measurements')
    expect(listMeasurements).toHaveBeenCalled()
  })
})
