import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import CourseCreatePanel from '../../src/features/courses/templates/components/CourseCreatePanel.vue'
import { appContextKey } from '../../src/app/context'
import { courseApiKey, type CourseApi, type CourseView } from '../../src/features/courses/templates/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor, EntityId } from '../../src/shared/api/types'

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
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const COURSE: CourseView = { id: '7', name: '体态纠正私教课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: CREATED, updatedAt: UPDATED }
/** 提交阶段失败时错误体带回的新模板编号对应的详情（与提交输入一致）。 */
const RECORD_COURSE: CourseView = { ...COURSE, id: '9' }

function failure(
  status: number | null,
  message: string,
  errorType = 'NetworkError',
  action: 'continue' | 'login' | 'exit' | 'verify' = 'continue',
  fields?: string[],
  recordId: EntityId | null = null,
) {
  return new ApiError({ message, action, errorType, requestId: null, recordId, fields }, status)
}

interface Harness {
  wrapper: VueWrapper
  queryClient: QueryClient
  createCourse: ReturnType<typeof vi.fn>
  getCourse: ReturnType<typeof vi.fn>
}

async function mountPanel(options: { createCourse?: ReturnType<typeof vi.fn>; getCourse?: ReturnType<typeof vi.fn>; attachToBody?: boolean } = {}): Promise<Harness> {
  const createCourse = options.createCourse ?? vi.fn().mockResolvedValue(COURSE)
  const getCourse = options.getCourse ?? vi.fn().mockResolvedValue(COURSE)
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount(CourseCreatePanel, {
    attachTo: options.attachToBody ? document.body : undefined,
    global: {
      plugins: [[VueQueryPlugin, { queryClient }]],
      provide: {
        [courseApiKey as symbol]: { createCourse, getCourse } as unknown as CourseApi,
        [appContextKey as symbol]: { auth: reactive({ actor: ADMIN }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, queryClient, createCourse, getCourse }
}

/** 填入合法输入并提交；说明留空（规范化后是 null）。 */
async function fillAndSubmit(wrapper: VueWrapper, name = ' 体态纠正私教课 ', duration = '60'): Promise<void> {
  await wrapper.get('input[name="name"]').setValue(name)
  await wrapper.get('input[name="durationMinutes"]').setValue(duration)
  await wrapper.get('form').trigger('submit')
  await flushPromises()
}

async function clickButton(wrapper: VueWrapper, label: string): Promise<void> {
  const button = wrapper.findAll('button').find(candidate => candidate.text() === label)
  expect(button, `找不到按钮「${label}」`).toBeDefined()
  await button!.trigger('click')
  await flushPromises()
}

interface PanelVm {
  confirmLeave: () => Promise<boolean>
  openRow: () => Promise<boolean>
}

const asVm = (wrapper: VueWrapper) => wrapper.vm as unknown as PanelVm

describe('新建课程模板面板（模拟响应）', () => {
  afterAll(() => { document.body.innerHTML = '' })

  it('空闲：四个字段、只读的类型输入框、图例与脚注，取消与「创建模板」主按钮', async () => {
    const { wrapper } = await mountPanel()
    expect(wrapper.get('form').classes()).toContain('course-create')
    expect(wrapper.get('#course-create-title').text()).toBe('新建课程模板')
    expect(wrapper.get('.form__legend').text()).toBe('带 * 的为必填项')
    expect((wrapper.get('input[name="name"]').element as HTMLInputElement).value).toBe('')
    expect(wrapper.get('input[name="name"]').attributes('autocomplete')).toBe('off')
    expect(wrapper.get('textarea[name="description"]').attributes('rows')).toBe('4')
    // 类型是只读输入框，与其他字段同一「标签 → 帮助 → 输入」结构。
    const kindInput = wrapper.get('input[name="kind"]').element as HTMLInputElement
    expect(kindInput.readOnly).toBe(true)
    expect(kindInput.value).toBe('私教')
    expect(wrapper.get('input[name="durationMinutes"]').attributes('min')).toBe('1')
    expect(wrapper.get('input[name="durationMinutes"]').attributes('max')).toBe('150')
    expect(wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['创建模板'])
    expect(wrapper.findAll('.btn-secondary').map(button => button.text())).toEqual(['取消'])
    expect(wrapper.get('.footnote').text()).toBe('课程模板用于排课时带入默认时长。')

    // 填写中点「取消」直接关闭，不弹确认，也没有按名称筛选（还没有提交过）。
    await clickButton(wrapper, '取消')
    expect(wrapper.emitted('close')).toHaveLength(1)
    expect(wrapper.emitted('verify')).toBeUndefined()
  })

  it('前端校验不通过：字段下提示，不发请求，输入保留', async () => {
    const createCourse = vi.fn()
    const { wrapper } = await mountPanel({ createCourse })
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('请填写课程名称。')
    expect(wrapper.text()).toContain('请填写默认时长。')
    expect(createCourse).not.toHaveBeenCalled()

    await wrapper.get('input[name="name"]').setValue('体态纠正私教课')
    await wrapper.get('input[name="durationMinutes"]').setValue('1.5')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('默认时长须为 1 至 150 的整数分钟。')
    expect(wrapper.text()).not.toContain('请填写课程名称。')
    expect(createCourse).not.toHaveBeenCalled()
    expect((wrapper.get('input[name="name"]').element as HTMLInputElement).value).toBe('体态纠正私教课')
  })

  it('提交中：按钮变「正在创建…」并禁用、输入只读、点行与路由离开被拦下；成功发出 created，表单清空', async () => {
    let resolve!: (value: CourseView) => void
    const pending = new Promise<CourseView>(done => { resolve = done })
    const createCourse = vi.fn().mockReturnValue(pending)
    const { wrapper } = await mountPanel({ createCourse })
    await wrapper.get('input[name="name"]').setValue(' 体态纠正私教课 ')
    await wrapper.get('textarea[name="description"]').setValue('   ')
    await wrapper.get('input[name="durationMinutes"]').setValue('60')
    wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(createCourse).toHaveBeenCalledWith({ name: '体态纠正私教课', description: null, kind: 'private', durationMinutes: 60 })
    expect(wrapper.get('button[type="submit"]').text()).toBe('正在创建…')
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('input[name="name"]').attributes('readonly')).toBeDefined()
    expect(wrapper.findAll('button').every(button => button.attributes('disabled') !== undefined)).toBe(true)

    // 提交在途：页面点行与路由离开都被面板拦下，不弹确认对话框（迟到的结果不丢失）。
    await expect(asVm(wrapper).openRow()).resolves.toBe(false)
    await expect(asVm(wrapper).confirmLeave()).resolves.toBe(false)
    expect(wrapper.find('dialog').exists()).toBe(false)

    resolve(COURSE)
    await flushPromises()
    expect(wrapper.emitted('created')).toEqual([[COURSE]])
    expect((wrapper.get('input[name="name"]').element as HTMLInputElement).value).toBe('')
    expect(wrapper.get('button[type="submit"]').text()).toBe('创建模板')
  })

  it('422 按 fields 显示行内或表单级错误，403 表单级；输入保留，可修正后再提交', async () => {
    const createCourse = vi.fn()
      .mockRejectedValueOnce(failure(422, '课程名称须为 1 至 100 字', 'InvalidInputError', 'continue', ['name']))
      .mockRejectedValueOnce(failure(422, '请求字段格式不正确', 'InvalidInputError', 'continue', ['kind']))
      .mockRejectedValueOnce(failure(403, '只有管理员能创建课程模板', 'PermissionDenied'))
      .mockResolvedValueOnce(COURSE)
    const { wrapper } = await mountPanel({ createCourse })
    await fillAndSubmit(wrapper)
    expect(wrapper.text()).toContain('课程名称须为 1 至 100 字')
    expect(wrapper.find('.notice--err').exists()).toBe(false)
    expect(wrapper.get('button[type="submit"]').text()).toBe('创建模板')

    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('.notice--err').text()).toBe('请求字段格式不正确')

    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('.notice--err').text()).toBe('只有管理员能创建课程模板')
    expect((wrapper.get('input[name="name"]').element as HTMLInputElement).value).toBe(' 体态纠正私教课 ')
    expect(wrapper.get('input[name="name"]').attributes('readonly')).toBeUndefined()

    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('created')).toEqual([[COURSE]])
    expect(createCourse).toHaveBeenCalledTimes(4)
  })

  it('结果未知且没有编号（503 verify 不带编号、网络错误、2xx 但响应体不是模板）：进入待核实；「重新确认」交给页面按名称筛选', async () => {
    const createCourse = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用，请联系维护人员检查。', 'OutcomeUnknownError', 'verify'))
      .mockRejectedValueOnce(new TypeError('adapter crashed'))
      .mockResolvedValueOnce(null)
    const { wrapper, getCourse } = await mountPanel({ createCourse })
    await fillAndSubmit(wrapper)
    const warn = wrapper.get('.notice--warn')
    expect(warn.text()).toContain('创建结果待核实')
    expect(warn.text())
      .toContain('上次提交没有收到明确结果，模板可能已经建立。点「重新确认」把列表按名称筛选，或点「取消」收起表单，列表同样按名称筛选；确认没有再重新填写，重复提交会建出两份同名模板。')
    expect(wrapper.get('input[name="name"]').attributes('readonly')).toBeDefined()
    expect((wrapper.get('input[name="name"]').element as HTMLInputElement).value).toBe(' 体态纠正私教课 ')
    // 待核实的动作在提示条内：没有结论时主按钮「重新确认」、次按钮「重新提交」；底部动作行只剩「取消」。
    expect(wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['重新确认'])
    expect(wrapper.findAll('.btn-secondary').map(button => button.text())).toEqual(['重新提交', '取消'])
    expect(wrapper.get('.notice--warn').get('.btn-primary').text()).toBe('重新确认')
    expect(wrapper.get('.notice--warn').get('.btn-secondary').text()).toBe('重新提交')
    expect(wrapper.get('.form__actions').findAll('button').map(button => button.text())).toEqual(['取消'])

    await clickButton(wrapper, '重新确认')
    expect(wrapper.emitted('verify')).toEqual([['体态纠正私教课']])
    expect(wrapper.get('.notice--warn').text())
      .toContain('下方列表已按名称「体态纠正私教课」筛选。列表里有这个模板就点开查看；确认没有，再用「重新提交」按原内容再提交一次。')
    // 没有编号时不查详情。
    expect(getCourse).not.toHaveBeenCalled()
  })

  it('结果未知且带编号：自动按编号查详情，与提交内容一致按成功处理（发出 created，面板回到填写态）', async () => {
    const createCourse = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用，请联系维护人员检查。', 'OutcomeUnknownError', 'verify', undefined, '9'))
      .mockResolvedValueOnce(COURSE)
    const getCourse = vi.fn().mockResolvedValue(RECORD_COURSE)
    const { wrapper } = await mountPanel({ createCourse, getCourse })
    await fillAndSubmit(wrapper)

    expect(getCourse).toHaveBeenCalledWith('9', expect.any(AbortSignal))
    expect(wrapper.emitted('created')).toEqual([[RECORD_COURSE]])
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
    expect((wrapper.get('input[name="name"]').element as HTMLInputElement).value).toBe('')
    expect(wrapper.get('button[type="submit"]').text()).toBe('创建模板')
  })

  it('结果未知且带编号：查到的模板与提交内容不一致时停在待核实，主按钮换成「去列表核对」', async () => {
    const createCourse = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用，请联系维护人员检查。', 'OutcomeUnknownError', 'verify', undefined, '9'))
    const getCourse = vi.fn().mockResolvedValue({ ...RECORD_COURSE, durationMinutes: 90 })
    const { wrapper } = await mountPanel({ createCourse, getCourse })
    await fillAndSubmit(wrapper)

    expect(wrapper.emitted('created')).toBeUndefined()
    expect(wrapper.get('.notice--warn').text())
      .toContain('按模板编号 9 查到的模板与提交的内容不一致。点「去列表核对」收起表单，列表按提交的名称筛选；在列表里核对，确认没有再重新填写提交；重复提交会建出两份同名模板。')
    // 不一致时主按钮是「去列表核对」，「重新确认」降为次，「重新提交」不可用（这个结论下不提供，按钮保留在原位）。
    expect(wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['去列表核对'])
    expect(wrapper.findAll('.btn-secondary').map(button => button.text())).toEqual(['重新确认', '重新提交', '取消'])
    expect(wrapper.findAll('button').find(button => button.text() === '重新提交')!.attributes('aria-disabled')).toBe('true')

    // 点「去列表核对」：走面板自己的收起路径——列表先按提交名称筛选，再关面板，不弹确认。
    await clickButton(wrapper, '去列表核对')
    await flushPromises()
    expect(getCourse).toHaveBeenCalledTimes(1)
    expect(wrapper.emitted('verify')).toEqual([['体态纠正私教课']])
    expect(wrapper.emitted('close')).toHaveLength(1)
    expect(wrapper.emitted('created')).toBeUndefined()
  })

  it('结果未知且带编号：按编号查不到（404）停在待核实并提示提交大概率没有生效，「重新提交」升为主按钮', async () => {
    const createCourse = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用，请联系维护人员检查。', 'OutcomeUnknownError', 'verify', undefined, '9'))
    const getCourse = vi.fn().mockRejectedValue(failure(404, '课程模板不存在', 'NotFoundError'))
    const { wrapper } = await mountPanel({ createCourse, getCourse })
    await fillAndSubmit(wrapper)

    expect(wrapper.emitted('created')).toBeUndefined()
    expect(wrapper.get('.notice--warn').text())
      .toContain('按模板编号 9 没有查到记录，这次提交没有落地。点「重新提交」按原内容再提交，或稍后再点「重新确认」；也可以点「取消」收起表单，列表会按名称筛选，确认没有再重新填写。')
    // 查不到说明写入没有落地：主按钮「重新提交」、「重新确认」降为次（提示条在前，底部只剩「取消」）。
    expect(wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['重新提交'])
    expect(wrapper.findAll('.btn-secondary').map(button => button.text())).toEqual(['重新确认', '取消'])
  })

  it('带编号核实查询本身失败（非 404）：停在待核实并提示「暂时无法查询」，不发出 created', async () => {
    const createCourse = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用，请联系维护人员检查。', 'OutcomeUnknownError', 'verify', undefined, '9'))
    const getCourse = vi.fn().mockRejectedValue(failure(503, '课程模板详情暂时无法读取', 'StorageError'))
    const { wrapper } = await mountPanel({ createCourse, getCourse })
    await fillAndSubmit(wrapper)

    expect(getCourse).toHaveBeenCalledWith('9', expect.any(AbortSignal))
    expect(wrapper.emitted('created')).toBeUndefined()
    expect(wrapper.get('.notice--warn').text()).toContain('创建结果待核实')
    expect(wrapper.get('.notice--warn').text())
      .toContain('暂时无法查询。网络恢复后点「重新确认」；或点「取消」收起表单，列表按名称筛选，确认没有再重新填写提交。')
    // 查询失败不是结论：主按钮仍是「重新确认」、「重新提交」为次（提示条在前，底部只剩「取消」）。
    expect(wrapper.findAll('.btn-secondary').map(button => button.text())).toEqual(['重新提交', '取消'])
    expect(wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['重新确认'])
  })

  it('带编号核实查询在途：「取消」禁用，两个待核实按钮置 aria-disabled 且焦点保持，点行与路由离开被拦下且不弹对话框；放行后核实结果落定', async () => {
    let resolve!: (value: CourseView) => void
    const pending = new Promise<CourseView>(done => { resolve = done })
    const createCourse = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用，请联系维护人员检查。', 'OutcomeUnknownError', 'verify', undefined, '9'))
    const getCourse = vi.fn().mockReturnValue(pending)
    // 焦点断言要求元素连着文档：jsdom 只让文档里的元素获得焦点，这条用例挂到 document.body 上跑。
    const { wrapper } = await mountPanel({ createCourse, getCourse, attachToBody: true })
    await fillAndSubmit(wrapper)

    // 核实在途：「取消」仍是 disabled；「重新确认」「重新提交」置 aria-disabled（不用 disabled，
    // 禁用会把正在聚焦的按钮的焦点交回 body，查询结束也不回来），文字变成「正在查询…」。
    // 按文字精确匹配（「重新确认」在途时的文字是「正在查询…」），避免把提示条按钮错当成底部动作。
    expect(getCourse).toHaveBeenCalledWith('9', expect.any(AbortSignal))
    const buttonByLabel = (label: string) =>
      wrapper.findAll('button').find(button =>
        button.text() === label || (label === '重新确认' && button.text() === '正在查询…'))
    expect(buttonByLabel('取消')!.attributes('disabled')).toBeDefined()
    for (const label of ['重新提交', '重新确认']) {
      expect(buttonByLabel(label)!.attributes('aria-disabled')).toBe('true')
    }
    // 键盘操作者在「重新确认」上按回车（jsdom 不把回车换算成点击，keydown 之外补一次 click 代表回车激活）：
    // 查询期间焦点始终停在按钮上（disabled 会把它交回 body），在途时再点也被守卫拦住，不重发核实。
    // 查询结束（结论落定）后面板离开待核实态、提示条连同按钮卸载，焦点由浏览器清回 body，这里不断言。
    const recheck = buttonByLabel('重新确认')!
    recheck.element.focus()
    expect(document.activeElement, '聚焦后焦点立即落在按钮上').toBe(recheck.element)
    await recheck.trigger('keydown', { key: 'Enter' })
    await recheck.trigger('click')
    await flushPromises()
    expect(getCourse).toHaveBeenCalledTimes(1)
    expect(document.activeElement, '查询期间焦点保持在按钮上').toBe(recheck.element)
    // 点行与路由离开被拦下，不弹确认对话框（迟到的核实结果不丢失）。
    await expect(asVm(wrapper).openRow()).resolves.toBe(false)
    await expect(asVm(wrapper).confirmLeave()).resolves.toBe(false)
    expect(wrapper.find('dialog').exists()).toBe(false)

    // 放行后核实结果落定：查到的模板与提交内容一致，按成功处理。
    resolve(RECORD_COURSE)
    await flushPromises()
    expect(wrapper.emitted('created')).toEqual([[RECORD_COURSE]])
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
    wrapper.unmount()
  })

  it('「重新提交」用同一份输入再发一次，结果未知继续核实、成功转 created', async () => {
    const createCourse = vi.fn()
      .mockRejectedValueOnce(new TypeError('adapter crashed'))
      .mockResolvedValueOnce(null)
      .mockRejectedValueOnce(new TypeError('adapter crashed'))
      .mockResolvedValueOnce(COURSE)
    const { wrapper } = await mountPanel({ createCourse })
    await fillAndSubmit(wrapper)
    await clickButton(wrapper, '重新提交')
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('创建结果待核实')

    await clickButton(wrapper, '重新提交')
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('创建结果待核实')

    await clickButton(wrapper, '重新提交')
    await flushPromises()
    expect(wrapper.emitted('created')).toEqual([[COURSE]])
    expect(createCourse).toHaveBeenCalledTimes(4)
    for (const call of createCourse.mock.calls) {
      expect(call).toEqual([{ name: '体态纠正私教课', description: null, kind: 'private', durationMinutes: 60 }])
    }
  })

  it('关闭：待核实时点行与路由离开先弹确认，「仍然离开」放行、「留在此页」留下；点过「重新确认」后点行直接放行', async () => {
    const createCourse = vi.fn().mockRejectedValue(new TypeError('adapter crashed'))
    const { wrapper } = await mountPanel({ createCourse })
    await fillAndSubmit(wrapper)

    const first = asVm(wrapper).openRow()
    await flushPromises()
    const dialog = wrapper.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('提交结果还没有确认？')
    // 面板内收起（点行、取消）的说明写「列表会按名称筛选」；取消按钮用默认的「取消」。
    expect(dialog.get('.dialog__message').text())
      .toBe('上次提交的结果还没有确认，课程模板可能已经建立。离开后列表会按这个模板的名称筛选，请先核对，再决定是否重新填写提交。')
    expect(dialog.get('.btn-primary').text()).toBe('取消')
    expect(dialog.get('.btn-danger').text()).toBe('仍然离开')
    await dialog.findAll('button').find(button => button.text() === '仍然离开')!.trigger('click')
    await expect(first).resolves.toBe(true)

    const second = asVm(wrapper).openRow()
    await flushPromises()
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await expect(second).resolves.toBe(false)
    expect(wrapper.find('dialog').exists()).toBe(false)

    const third = asVm(wrapper).confirmLeave()
    await flushPromises()
    expect(wrapper.get('dialog').get('.dialog__title').text()).toBe('提交结果还没有确认？')
    // 路由离开只决定是否离开：说明不再提筛选，取消按钮是「留在此页」。
    expect(wrapper.get('dialog').get('.dialog__message').text())
      .toBe('上次提交的结果还没有确认，课程模板可能已经建立。离开后请先在列表里按名称核对，再决定是否重新提交。')
    expect(wrapper.get('dialog').get('.btn-primary').text()).toBe('留在此页')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '仍然离开')!.trigger('click')
    await expect(third).resolves.toBe(true)

    // 没有编号且点过「重新确认」：视为管理员已经核对过，点行直接放行。
    await clickButton(wrapper, '重新确认')
    await expect(asVm(wrapper).openRow()).resolves.toBe(true)
    expect(wrapper.find('dialog').exists()).toBe(false)

    // 填写中的面板：点行与路由离开直接放行，不弹对话框。
    const fresh = await mountPanel()
    await expect(asVm(fresh.wrapper).openRow()).resolves.toBe(true)
    await expect(asVm(fresh.wrapper).confirmLeave()).resolves.toBe(true)
    expect(fresh.wrapper.find('dialog').exists()).toBe(false)
  })

  it('待核实时点「取消」也先弹确认，「仍然离开」后先让列表按名称筛选再发出 close', async () => {
    const createCourse = vi.fn().mockRejectedValue(new TypeError('adapter crashed'))
    const { wrapper } = await mountPanel({ createCourse })
    await fillAndSubmit(wrapper)
    await clickButton(wrapper, '取消')
    const dialog = wrapper.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('提交结果还没有确认？')
    expect(dialog.get('.dialog__message').text()).toContain('离开后列表会按这个模板的名称筛选')
    await dialog.findAll('button').find(button => button.text() === '仍然离开')!.trigger('click')
    await flushPromises()
    expect(wrapper.emitted('verify')).toEqual([['体态纠正私教课']])
    expect(wrapper.emitted('close')).toHaveLength(1)
  })
})
