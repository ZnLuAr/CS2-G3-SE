import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import CourseListPage from '../../src/features/courses/templates/pages/CourseListPage.vue'
import CourseCreatePanel from '../../src/features/courses/templates/components/CourseCreatePanel.vue'
import CourseDetailPanel from '../../src/features/courses/templates/components/CourseDetailPanel.vue'
import { appContextKey } from '../../src/app/context'
import { courseApiKey, type CourseApi, type CourseView } from '../../src/features/courses/templates/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Page } from '../../src/shared/api/types'

// jsdom 没有实现 <dialog> 的 showModal / close：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件，和浏览器一致。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
  // jsdom 没有 scrollIntoView：补一个空实现，focusPanel 里的滚动调用在测试里是空操作。
  Element.prototype.scrollIntoView = function (): void {}
})

const CREATED = '2026-10-19T02:00:00Z'
const UPDATED = '2026-10-26T02:00:00Z'
const ADMIN = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const COURSE_A: CourseView = { id: '7', name: '体态纠正私教课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: CREATED, updatedAt: UPDATED }
const COURSE_B: CourseView = { id: '12', name: '减脂体能课', description: '包含体测评估。', kind: 'private', durationMinutes: 90, isActive: false, createdAt: CREATED, updatedAt: UPDATED }

function reply(items: CourseView[], total = items.length, page = 1, pageSize = 20): Page<CourseView> {
  return { items, total, page, pageSize }
}

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', recordId: string | null = null) {
  return new ApiError({ message, action, errorType, requestId: null, recordId }, status)
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  /** 页面注入的账号存储；清空 actor 可模拟全局处理器接管后的状态。 */
  auth: { actor: typeof ADMIN | null }
  listCourses: ReturnType<typeof vi.fn>
  getCourse: ReturnType<typeof vi.fn>
  createCourse: ReturnType<typeof vi.fn>
  setCourseActive: ReturnType<typeof vi.fn>
}

async function mountPage(url = '/admin/courses', options: { listCourses?: ReturnType<typeof vi.fn>; getCourse?: ReturnType<typeof vi.fn>; createCourse?: ReturnType<typeof vi.fn>; setCourseActive?: ReturnType<typeof vi.fn> } = {}): Promise<Harness> {
  const listCourses = options.listCourses ?? vi.fn().mockResolvedValue(reply([COURSE_A, COURSE_B]))
  const getCourse = options.getCourse ?? vi.fn().mockResolvedValue(COURSE_A)
  const createCourse = options.createCourse ?? vi.fn().mockResolvedValue(COURSE_A)
  const setCourseActive = options.setCourseActive ?? vi.fn().mockResolvedValue(COURSE_A)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/courses', component: CourseListPage },
      { path: '/admin/members', component: { template: '<div>会员管理</div>' } },
      { path: '/sessions', component: { template: '<div>首页</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  // 页面要经 RouterView 渲染，onBeforeRouteLeave 才会挂到这条路由上。
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 0 } } })
  // 焦点断言要求元素挂在 document 里，jsdom 的 focus 只对已连接的节点生效。
  const auth = reactive<{ actor: typeof ADMIN | null }>({ actor: ADMIN })
  const wrapper = mount({ template: '<RouterView />' }, {
    attachTo: document.body,
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        // 详情面板的查看态会挂出课程标签分区：给它一个空页替身，标签行为在 course-tag-section.test.ts 里专门覆盖。
        [courseApiKey as symbol]: {
          listCourses,
          getCourse,
          createCourse,
          setCourseActive,
          listCourseTags: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 20 }),
          addCourseTag: vi.fn(),
          removeCourseTag: vi.fn(),
          listAllCourseTags: vi.fn().mockResolvedValue([]),
        } as unknown as CourseApi,
        [appContextKey as symbol]: { auth, fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, auth, listCourses, getCourse, createCourse, setCourseActive }
}

async function go(harness: Harness, url: string): Promise<void> {
  await harness.router.replace(url)
  await flushPromises()
}

afterAll(() => { document.body.innerHTML = '' })

describe('课程列表页（模拟响应）', () => {
  it('首次加载先显示加载反馈，随后渲染记分牌、六列表格与分页条', async () => {
    let resolve!: (value: ReturnType<typeof reply>) => void
    const pending = new Promise<ReturnType<typeof reply>>(done => { resolve = done })
    const listCourses = vi.fn().mockReturnValue(pending)
    const { wrapper } = await mountPage('/admin/courses', { listCourses })
    expect(listCourses).toHaveBeenCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(wrapper.get('[role="status"]').text()).toBe('正在加载课程模板…')

    resolve(reply([COURSE_A, COURSE_B]))
    await flushPromises()
    expect(wrapper.find('.loading').exists()).toBe(false)
    expect(wrapper.get('.board__label').text()).toContain('模板')
    expect(wrapper.get('.board__big').text()).toBe('2')
    expect(wrapper.get('.board__cell--filter .board__text').text()).toBe('未筛选')
    const header = wrapper.findAll('thead th').map(cell => cell.text())
    expect(header).toEqual(['模板编号', '名称', '类型', '默认时长', '状态', '创建时间'])
    const rows = wrapper.findAll('tbody tr').map(row => row.text())
    expect(rows[0]).toMatch(/^7体态纠正私教课私教/)
    expect(rows[0]).toContain('60 分钟')
    expect(rows[1]).toMatch(/^12减脂体能课私教/)
    expect(wrapper.text()).toContain('共 2 个模板')
    // 分页条下的脚注只在有数据的表格分支出现。
    expect(wrapper.text()).toContain('时间按浏览器时区显示。')
  })

  it('点「搜索」把关键词写回地址栏并回到第 1 页；切分段写 isActive，「全部」不带参数；清除筛选一并清掉输入框里的草稿', async () => {
    const { wrapper, router, listCourses } = await mountPage('/admin/courses?page=3')
    expect(listCourses).toHaveBeenLastCalledWith({ page: 3, pageSize: 20 }, expect.any(AbortSignal))
    await wrapper.get('input[aria-label="模板名称"]').setValue('  体态 ')
    await wrapper.get('form.filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ keyword: '体态' })
    expect(listCourses).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, keyword: '体态' }, expect.any(AbortSignal))

    await wrapper.findAll('.seg button')[2]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ keyword: '体态', isActive: 'false' })
    expect(listCourses).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, keyword: '体态', isActive: false }, expect.any(AbortSignal))

    await wrapper.findAll('.seg button')[1]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ keyword: '体态', isActive: 'true' })

    await wrapper.findAll('.seg button')[0]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ keyword: '体态' })

    // 清除筛选前先在输入框里留一个没提交的草稿，一并清掉。
    await wrapper.get('input[aria-label="模板名称"]').setValue('未提交的草稿')
    await wrapper.get('.filters .btn-quiet').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect((wrapper.get('input[aria-label="模板名称"]').element as HTMLInputElement).value).toBe('')
  })

  it('空库与筛选无结果分成两种空态；空库时主按钮在空状态卡里，打开新建面板后页面只有「创建模板」一个主按钮', async () => {
    const listCourses = vi.fn().mockResolvedValue(reply([], 0))
    const { wrapper } = await mountPage('/admin/courses', { listCourses })
    expect(wrapper.text()).toContain('还没有课程模板')
    // 空库没有表格与分页条，时区脚注也不出现。
    expect(wrapper.text()).not.toContain('时间按浏览器时区显示。')
    expect(wrapper.get('.state .btn-primary').text()).toBe('新建模板')
    // 空库且无面板时，筛选条上的「新建模板」降为次按钮，主按钮让给空状态卡。
    const createButton = (): ReturnType<VueWrapper['get']> => wrapper.findAll('button').find(button => button.text() === '新建模板')!
    expect(createButton().classes()).toContain('btn-secondary')

    // 点空状态卡里的按钮打开新建面板：主按钮变成表单里的「创建模板」。
    await wrapper.get('.state .btn-primary').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['创建模板'])
    expect(createButton().classes()).toContain('btn-secondary')
    wrapper.unmount()

    const filtered = await mountPage('/admin/courses?keyword=zzz', { listCourses: vi.fn().mockResolvedValue(reply([], 0)) })
    expect(filtered.wrapper.text()).toContain('没有找到匹配的课程模板')
    expect(filtered.wrapper.get('.state button').text()).toBe('清除筛选')
    // 有筛选的空库不是「空库」，主按钮仍在筛选条上。
    expect(filtered.wrapper.findAll('button').find(button => button.text() === '新建模板')!.classes()).toContain('btn-primary')
  })

  it('地址栏页码超出范围时回到第 1 页并显示越界提示', async () => {
    // 第 1 次请求是越界的第 99 页；回第 1 页的请求保持挂起，占位数据一直是那张越界空页，提示不会闪没。
    const listCourses = vi.fn()
      .mockResolvedValueOnce(reply([], 128, 99, 20))
      .mockReturnValue(new Promise(() => {}))
    const { wrapper, router, listCourses: calls } = await mountPage('/admin/courses?page=99', { listCourses })
    expect(calls).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(router.currentRoute.value.query).toEqual({})
    expect(wrapper.text()).toContain('这一页没有课程模板记录')
    expect(wrapper.text()).toContain('页码超出了范围，正在回到第 1 页。')
    expect(wrapper.text()).not.toContain('还没有课程模板')
  })

  it('占位数据不当成空库也不改写页码：占位期间显示「正在更新…」，记分牌显示骨架条', async () => {
    let resolve!: (value: ReturnType<typeof reply>) => void
    const pending = new Promise<ReturnType<typeof reply>>(done => { resolve = done })
    const listCourses = vi.fn()
      .mockResolvedValueOnce(reply([], 0))
      .mockReturnValueOnce(pending)
      .mockResolvedValueOnce(reply([COURSE_A]))
    const { wrapper, router } = await mountPage('/admin/courses?keyword=zzz', { listCourses })
    expect(wrapper.text()).toContain('没有找到匹配的课程模板')

    await go({ wrapper, router } as Harness, '/admin/courses?page=3')
    expect(router.currentRoute.value.query).toEqual({ page: '3' })
    expect(wrapper.text()).not.toContain('这一页没有课程模板记录')
    expect(wrapper.get('.updating').text()).toBe('正在更新…')
    expect(wrapper.findAll('.board .skeleton')).toHaveLength(2)

    resolve(reply([], 0, 3, 20))
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect(listCourses).toHaveBeenLastCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
  })

  it('首次加载失败用替换式错误态；已有结果后的后台刷新失败保留表格与分页并给出重试', async () => {
    const listCourses = vi.fn()
      .mockResolvedValueOnce(reply([COURSE_A]))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(reply([COURSE_A, COURSE_B]))
    const { wrapper, queryClient } = await mountPage('/admin/courses', { listCourses })
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)

    await queryClient.refetchQueries({ queryKey: ['courses'] })
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('课程模板刷新失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
    expect(wrapper.text()).toContain('共 1 个模板')

    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.findAll('tbody tr')).toHaveLength(2)

    const rejectedList = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(reply([COURSE_A, COURSE_B]))
    const rejected = await mountPage('/admin/courses', { listCourses: rejectedList })
    expect(rejected.wrapper.get('[role="alert"]').text()).toContain('课程模板加载失败')
    expect(rejected.wrapper.find('tbody').exists()).toBe(false)
    expect(rejected.wrapper.find('.board').exists()).toBe(false)
    await rejected.wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(rejected.wrapper.findAll('tbody tr')).toHaveLength(2)
  })

  it('点行打开详情面板：发详情请求，查询键随 courseId 变化；收起后焦点回到原来那一行', async () => {
    const { wrapper, getCourse } = await mountPage('/admin/courses', { getCourse: vi.fn().mockResolvedValue(COURSE_A) })
    await wrapper.findAll('tbody tr')[1]!.trigger('click')
    await flushPromises()
    expect(getCourse).toHaveBeenCalledWith('12', expect.any(AbortSignal))
    const detail = wrapper.findComponent(CourseDetailPanel)
    expect(detail.exists()).toBe(true)
    // 查看态的标题是模板名（替身固定返回 COURSE_A）；加载完成前才显示「课程模板详情」占位。
    expect(wrapper.get('#course-detail-title').text()).toBe('体态纠正私教课')

    // 换目标：详情查询键随编号变化，重新请求，不显示旧数据。
    await wrapper.findAll('tbody tr')[0]!.trigger('click')
    await flushPromises()
    expect(getCourse).toHaveBeenCalledWith('7', expect.any(AbortSignal))

    // 收起：焦点回到最后打开的那一行（换目标后是第一行，编号 7）。
    await wrapper.findAll('button').find(button => button.text() === '收起')!.trigger('click')
    await flushPromises()
    expect(wrapper.findComponent(CourseDetailPanel).exists()).toBe(false)
    expect(document.activeElement).toBe(wrapper.findAll('tbody tr')[0]!.element)
  })

  it('归档后原行不在当前列表时收起面板：焦点回落到「新建模板」', async () => {
    // 筛选「仅启用」下归档模板：列表刷新后这一行不再匹配筛选，收起时焦点无处可回，回落到筛选条的「新建模板」。
    let active = true
    const listCourses = vi.fn().mockImplementation(() => Promise.resolve(reply(active ? [COURSE_A] : [], active ? 1 : 0)))
    const setCourseActive = vi.fn().mockImplementation(() => {
      active = false
      return Promise.resolve({ ...COURSE_A, isActive: false })
    })
    const { wrapper } = await mountPage('/admin/courses?isActive=true', { listCourses, setCourseActive })
    await wrapper.findAll('tbody tr')[0]!.trigger('click')
    await flushPromises()
    expect(wrapper.get('#course-detail-title').text()).toBe('体态纠正私教课')

    // 确认归档：列表缓存失效重取，筛选「仅启用」下这一行消失（表格换成空状态）。
    await wrapper.findAll('button').find(button => button.text() === '归档模板')!.trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认归档')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--ok').text()).toContain('已归档')
    expect(wrapper.find('tbody').exists()).toBe(false)

    await wrapper.findAll('button').find(button => button.text() === '收起')!.trigger('click')
    await flushPromises()
    expect(wrapper.findComponent(CourseDetailPanel).exists()).toBe(false)
    expect((document.activeElement as HTMLElement | null)?.textContent).toBe('新建模板')
  })

  it('新建面板收起后焦点交还筛选条的「新建模板」', async () => {
    const { wrapper } = await mountPage('/admin/courses')
    // 有数据时页面只有筛选条上一枚「新建模板」按钮。
    await wrapper.findAll('button').find(button => button.text() === '新建模板')!.trigger('click')
    await flushPromises()
    expect(wrapper.findComponent(CourseCreatePanel).exists()).toBe(true)
    await wrapper.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()
    expect(wrapper.findComponent(CourseCreatePanel).exists()).toBe(false)
    expect((document.activeElement as HTMLElement | null)?.textContent).toBe('新建模板')
  })

  it('创建成功：页面把新模板写进详情缓存并直接进入详情面板，带「模板已创建」提示', async () => {
    const created: CourseView = { ...COURSE_A, id: '9', name: '新增拉伸课' }
    const createCourse = vi.fn().mockResolvedValue(created)
    // 详情面板按编号 9 请求详情：返回同一份模板，避免替身把别的模板写进缓存。
    const { wrapper, queryClient } = await mountPage('/admin/courses', { createCourse, getCourse: vi.fn().mockResolvedValue(created) })
    await wrapper.findAll('button').find(button => button.text() === '新建模板')!.trigger('click')
    await flushPromises()
    await wrapper.get('input[name="name"]').setValue('新增拉伸课')
    await wrapper.get('input[name="durationMinutes"]').setValue('60')
    await wrapper.get('form.course-create').trigger('submit')
    await flushPromises()
    expect(createCourse).toHaveBeenCalledWith({ name: '新增拉伸课', description: null, kind: 'private', durationMinutes: 60 })
    // 详情缓存写入服务端返回的模板；新建面板关闭，详情面板打开并带提示。
    expect(queryClient.getQueryData(['course', '4', '9'])).toEqual(created)
    expect(wrapper.findComponent(CourseCreatePanel).exists()).toBe(false)
    expect(wrapper.findComponent(CourseDetailPanel).exists()).toBe(true)
    expect(wrapper.get('#course-detail-title').text()).toBe('新增拉伸课')
    expect(wrapper.text()).toContain('「新增拉伸课」已建立，模板编号 9。')
  })

  it('创建结果待核实（没有编号）点「重新确认」：地址栏改成按提交名称筛选，页码回第 1 页', async () => {
    // 41 条两页，初始在第 2 页：核实后页码写回第 1 页，只留关键词条件。
    const createCourse = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用，请联系维护人员检查。', 'OutcomeUnknownError', 'verify'))
    const { wrapper, router } = await mountPage('/admin/courses?page=2', {
      createCourse,
      listCourses: vi.fn().mockResolvedValue(reply([COURSE_A], 41, 2, 20)),
    })
    await wrapper.findAll('button').find(button => button.text() === '新建模板')!.trigger('click')
    await flushPromises()
    await wrapper.get('input[name="name"]').setValue('体态纠正私教课')
    await wrapper.get('input[name="durationMinutes"]').setValue('60')
    await wrapper.get('form.course-create').trigger('submit')
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('创建结果待核实')

    await wrapper.findAll('button').find(button => button.text() === '重新确认')!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ keyword: '体态纠正私教课' })
  })

  it('创建结果未知且带编号、按编号核实一致：直接进入新模板的详情面板', async () => {
    const created: CourseView = { ...COURSE_A, id: '9', name: '新增拉伸课' }
    const createCourse = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用，请联系维护人员检查。', 'OutcomeUnknownError', 'verify', '9'))
    const getCourse = vi.fn().mockResolvedValue(created)
    const { wrapper, queryClient } = await mountPage('/admin/courses', { createCourse, getCourse })
    await wrapper.findAll('button').find(button => button.text() === '新建模板')!.trigger('click')
    await flushPromises()
    await wrapper.get('input[name="name"]').setValue('新增拉伸课')
    await wrapper.get('input[name="durationMinutes"]').setValue('60')
    await wrapper.get('form.course-create').trigger('submit')
    await flushPromises()
    // 面板按编号核实：查到的新模板与提交内容一致，页面按成功处理。
    expect(getCourse).toHaveBeenCalledWith('9', expect.any(AbortSignal))
    expect(queryClient.getQueryData(['course', '4', '9'])).toEqual(created)
    expect(wrapper.findComponent(CourseDetailPanel).exists()).toBe(true)
    expect(wrapper.text()).toContain('「新增拉伸课」已建立，模板编号 9。')
  })

  it('新建面板结果待核实时离开先弹确认，确认后才离开；详情 404 显示「没有找到这个模板」', async () => {
    const { wrapper, router, getCourse } = await mountPage('/admin/courses', { getCourse: vi.fn().mockRejectedValue(failure(404, '课程模板不存在', 'NotFoundError')) })
    await wrapper.findAll('tbody tr')[0]!.trigger('click')
    await flushPromises()
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('没有找到这个模板')
    expect(alert.text()).toContain('这个课程模板不存在，请从列表重新进入。')
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.findComponent(CourseDetailPanel).exists()).toBe(false)

    // 新建面板结果待核实：离开本页先弹确认。
    const pending = await mountPage('/admin/courses', {
      listCourses: vi.fn().mockResolvedValue(reply([], 0)),
      getCourse,
      createCourse: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用，请联系维护人员检查。', 'OutcomeUnknownError', 'verify')),
    })
    await pending.wrapper.get('.state .btn-primary').trigger('click')
    await flushPromises()
    await pending.wrapper.get('#course-create-title').element
    await pending.wrapper.get('input[name="name"]').setValue('体态纠正私教课')
    await pending.wrapper.get('input[name="durationMinutes"]').setValue('60')
    await pending.wrapper.get('form.course-create').trigger('submit')
    await flushPromises()
    expect(pending.wrapper.get('.notice--warn').text()).toContain('创建结果待核实')

    const staying = pending.router.push('/admin/members')
    await flushPromises()
    expect(pending.router.currentRoute.value.path).toBe('/admin/courses')
    const dialog = pending.wrapper.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('提交结果还没有确认？')
    // 离开本页的说明不再提「列表会按名称筛选」——确认后不改地址栏、不收起面板。
    expect(dialog.text()).toContain('离开后请先在列表里按名称核对，再决定是否重新提交。')
    expect(dialog.text()).not.toContain('离开后列表会按这个模板的名称筛选')
    await dialog.findAll('button').find(button => button.text() === '仍然离开')!.trigger('click')
    await staying
    expect(pending.router.currentRoute.value.path).toBe('/admin/members')
  })

  it('待核实未核对时离开本页：「仍然离开」跳到目标页，不筛选列表也不发 verify 与 close', async () => {
    const pending = await mountPage('/admin/courses', {
      listCourses: vi.fn().mockResolvedValue(reply([], 0)),
      createCourse: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用，请联系维护人员检查。', 'OutcomeUnknownError', 'verify')),
    })
    await pending.wrapper.get('.state .btn-primary').trigger('click')
    await flushPromises()
    await pending.wrapper.get('input[name="name"]').setValue('体态纠正私教课')
    await pending.wrapper.get('input[name="durationMinutes"]').setValue('60')
    await pending.wrapper.get('form.course-create').trigger('submit')
    await flushPromises()
    expect(pending.wrapper.get('.notice--warn').text()).toContain('创建结果待核实')
    const panel = pending.wrapper.findComponent(CourseCreatePanel)

    // push 返回的 Promise 在守卫通过前不结束，这里只发起导航，不等它。
    void pending.router.push('/sessions')
    await flushPromises()
    const confirm = pending.wrapper.get('dialog')

    // 「仍然离开」：正常跳转，面板不做筛选与收起——守卫等待期间改地址栏会另起一次导航，把这次跳转取消掉。
    await confirm.findAll('button').find(button => button.text() === '仍然离开')!.trigger('click')
    await flushPromises()
    expect(pending.router.currentRoute.value.path).toBe('/sessions')
    expect(pending.router.currentRoute.value.query).toEqual({})
    expect(panel.emitted('verify')).toBeUndefined()
    expect(panel.emitted('close')).toBeUndefined()
  })

  it('待核实未核对时离开本页：「留在此页」停在原地，面板与待核实提示保留', async () => {
    const pending = await mountPage('/admin/courses', {
      listCourses: vi.fn().mockResolvedValue(reply([], 0)),
      createCourse: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用，请联系维护人员检查。', 'OutcomeUnknownError', 'verify')),
    })
    await pending.wrapper.get('.state .btn-primary').trigger('click')
    await flushPromises()
    await pending.wrapper.get('input[name="name"]').setValue('体态纠正私教课')
    await pending.wrapper.get('input[name="durationMinutes"]').setValue('60')
    await pending.wrapper.get('form.course-create').trigger('submit')
    await flushPromises()

    void pending.router.push('/sessions')
    await flushPromises()
    const confirm = pending.wrapper.get('dialog')
    await confirm.findAll('button').find(button => button.text() === '留在此页')!.trigger('click')
    await flushPromises()
    expect(pending.router.currentRoute.value.path).toBe('/admin/courses')
    expect(pending.wrapper.findComponent(CourseCreatePanel).exists()).toBe(true)
    expect(pending.wrapper.get('.notice--warn').text()).toContain('创建结果待核实')
  })

  it('身份已清空时离开守卫直接放行：全局处理器接管后的跳转不弹确认对话框', async () => {
    const createCourse = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用，请联系维护人员检查。', 'OutcomeUnknownError', 'verify'))
    const { wrapper, router, auth } = await mountPage('/admin/courses', {
      listCourses: vi.fn().mockResolvedValue(reply([], 0)),
      createCourse,
    })
    await wrapper.get('.state .btn-primary').trigger('click')
    await flushPromises()
    await wrapper.get('input[name="name"]').setValue('体态纠正私教课')
    await wrapper.get('input[name="durationMinutes"]').setValue('60')
    await wrapper.get('form.course-create').trigger('submit')
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('创建结果待核实')

    // 401 / 503 exit 的全局处理器会先清空账号再跳转：守卫只拦用户主动离开，身份已清空就不再拦。
    auth.actor = null
    await router.push('/admin/members')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/members')
    expect(wrapper.find('dialog').exists()).toBe(false)
  })
})
