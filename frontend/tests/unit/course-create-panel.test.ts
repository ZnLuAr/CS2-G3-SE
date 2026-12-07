import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import CourseCreatePanel from '../../src/features/courses/templates/components/CourseCreatePanel.vue'
import { courseApiKey, type CourseApi, type CourseView } from '../../src/features/courses/templates/api'
import { ApiError } from '../../src/shared/api/errors'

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
const COURSE: CourseView = { id: '7', name: '体态纠正私教课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: CREATED, updatedAt: UPDATED }

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', fields?: string[]) {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null, fields }, status)
}

interface Harness {
  wrapper: VueWrapper
  queryClient: QueryClient
  createCourse: ReturnType<typeof vi.fn>
}

async function mountPanel(createCourse: ReturnType<typeof vi.fn> = vi.fn().mockResolvedValue(COURSE)): Promise<Harness> {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount(CourseCreatePanel, {
    global: {
      plugins: [[VueQueryPlugin, { queryClient }]],
      provide: {
        [courseApiKey as symbol]: { createCourse } as unknown as CourseApi,
      },
    },
  })
  await flushPromises()
  return { wrapper, queryClient, createCourse }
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
  requestClose: () => Promise<boolean>
  confirmLeave: () => Promise<boolean>
  openRow: () => Promise<boolean>
}

const asVm = (wrapper: VueWrapper) => wrapper.vm as unknown as PanelVm

describe('新建课程模板面板（模拟响应）', () => {
  it('空闲：四个字段、只读的类型文字、图例与脚注，取消与「创建模板」主按钮', async () => {
    const { wrapper } = await mountPanel()
    expect(wrapper.get('form').classes()).toContain('course-create')
    expect(wrapper.get('#course-create-title').text()).toBe('新建课程模板')
    expect(wrapper.get('.form__legend').text()).toBe('带 * 的为必填项')
    expect((wrapper.get('input[name="name"]').element as HTMLInputElement).value).toBe('')
    expect(wrapper.get('input[name="name"]').attributes('autocomplete')).toBe('off')
    expect(wrapper.get('textarea[name="description"]').attributes('rows')).toBe('4')
    expect(wrapper.get('.course-kind').text()).toBe('私教')
    expect(wrapper.get('input[name="durationMinutes"]').attributes('min')).toBe('1')
    expect(wrapper.get('input[name="durationMinutes"]').attributes('max')).toBe('150')
    expect(wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['创建模板'])
    expect(wrapper.findAll('.btn-secondary').map(button => button.text())).toEqual(['取消'])
    expect(wrapper.get('.footnote').text()).toBe('课程模板用于排课时带入默认时长。')

    // 填写中点「取消」直接关闭，不弹确认。
    await clickButton(wrapper, '取消')
    expect(wrapper.emitted('close')).toHaveLength(1)
  })

  it('前端校验不通过：字段下提示，不发请求，输入保留', async () => {
    const createCourse = vi.fn()
    const { wrapper } = await mountPanel(createCourse)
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

  it('提交中：按钮变「正在创建…」并禁用、输入只读；成功发出 created 与规范化输入，表单清空', async () => {
    let resolve!: (value: CourseView) => void
    const pending = new Promise<CourseView>(done => { resolve = done })
    const createCourse = vi.fn().mockReturnValue(pending)
    const { wrapper } = await mountPanel(createCourse)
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
    const { wrapper } = await mountPanel(createCourse)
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

  it('结果未知（503 verify、网络错误、2xx 但响应体不是模板）：进入待核实、输入只读；「刷新核对」发出 verify(name) 并改提示正文', async () => {
    const createCourse = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用，请联系维护人员检查。', 'OutcomeUnknownError', 'verify'))
      .mockRejectedValueOnce(new TypeError('adapter crashed'))
      .mockResolvedValueOnce(null)
    const { wrapper } = await mountPanel(createCourse)
    await fillAndSubmit(wrapper)
    const warn = wrapper.get('.notice--warn')
    expect(warn.text()).toContain('创建结果待核实')
    expect(warn.text()).toContain('上次提交没有收到明确结果，模板可能已经建立。请先刷新核对，确认没有创建再重新提交；重复提交会建出两份同名模板。')
    expect(wrapper.get('input[name="name"]').attributes('readonly')).toBeDefined()
    expect((wrapper.get('input[name="name"]').element as HTMLInputElement).value).toBe(' 体态纠正私教课 ')
    expect(wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['刷新核对'])
    expect(wrapper.findAll('.btn-secondary').map(button => button.text())).toEqual(['取消', '重新提交'])

    await clickButton(wrapper, '刷新核对')
    expect(wrapper.emitted('verify')).toEqual([['体态纠正私教课']])
    expect(wrapper.get('.notice--warn').text())
      .toContain('下方列表已按名称「体态纠正私教课」筛选。列表里有这个模板就点开查看；确认没有，再用「重新提交」按原内容再提交一次。')
  })

  it('「重新提交」用同一份输入再发一次，结果未知继续核实、成功转 created', async () => {
    const createCourse = vi.fn()
      .mockRejectedValueOnce(new TypeError('adapter crashed'))
      .mockResolvedValueOnce(null)
      .mockRejectedValueOnce(new TypeError('adapter crashed'))
      .mockResolvedValueOnce(COURSE)
    const { wrapper } = await mountPanel(createCourse)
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

  it('关闭：待核实时 requestClose 先弹确认，「仍然离开」放行、「留在此页」留下；confirmLeave 复用同一个确认；填写中直接放行', async () => {
    const createCourse = vi.fn().mockRejectedValue(new TypeError('adapter crashed'))
    const { wrapper } = await mountPanel(createCourse)
    await fillAndSubmit(wrapper)

    const first = asVm(wrapper).requestClose()
    await flushPromises()
    const dialog = wrapper.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('提交结果还没有确认？')
    expect(dialog.get('.dialog__message').text())
      .toBe('上次提交的结果还没有确认，课程模板可能已经建立。离开后请先在列表里按名称核对，再决定是否重新提交。')
    // 「留在此页」是主按钮，「仍然离开」是实色红。
    expect(dialog.get('.btn-primary').text()).toBe('留在此页')
    expect(dialog.get('.btn-danger').text()).toBe('仍然离开')
    await dialog.findAll('button').find(button => button.text() === '仍然离开')!.trigger('click')
    await expect(first).resolves.toBe(true)

    const second = asVm(wrapper).requestClose()
    await flushPromises()
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '留在此页')!.trigger('click')
    await expect(second).resolves.toBe(false)
    expect(wrapper.find('dialog').exists()).toBe(false)

    const third = asVm(wrapper).confirmLeave()
    await flushPromises()
    expect(wrapper.get('dialog').get('.dialog__title').text()).toBe('提交结果还没有确认？')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '仍然离开')!.trigger('click')
    await expect(third).resolves.toBe(true)

    // 点过「刷新核对」再点表格的行：视为已经核对过，直接放行。
    await clickButton(wrapper, '刷新核对')
    await expect(asVm(wrapper).openRow()).resolves.toBe(true)
    expect(wrapper.find('dialog').exists()).toBe(false)

    // 填写中的面板：requestClose 直接放行，不弹对话框。
    const fresh = await mountPanel()
    await expect(asVm(fresh.wrapper).requestClose()).resolves.toBe(true)
    await expect(asVm(fresh.wrapper).openRow()).resolves.toBe(true)
    expect(fresh.wrapper.find('dialog').exists()).toBe(false)
  })

  it('待核实时点「取消」也先弹确认，「仍然离开」后发出 close', async () => {
    const createCourse = vi.fn().mockRejectedValue(new TypeError('adapter crashed'))
    const { wrapper } = await mountPanel(createCourse)
    await fillAndSubmit(wrapper)
    await clickButton(wrapper, '取消')
    const dialog = wrapper.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('提交结果还没有确认？')
    await dialog.findAll('button').find(button => button.text() === '仍然离开')!.trigger('click')
    await flushPromises()
    expect(wrapper.emitted('close')).toHaveLength(1)
  })
})
