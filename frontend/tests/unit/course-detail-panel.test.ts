import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import CourseDetailPanel from '../../src/features/courses/templates/components/CourseDetailPanel.vue'
import { appContextKey } from '../../src/app/context'
import { courseApiKey, type CourseApi, type CourseView } from '../../src/features/courses/templates/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor } from '../../src/shared/api/types'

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
const COURSE: CourseView = {
  id: '7', name: '体态纠正私教课', description: '一次一节，\n按体测结果调整动作。', kind: 'private', durationMinutes: 60,
  isActive: true, createdAt: CREATED, updatedAt: UPDATED,
}
const ARCHIVED: CourseView = { ...COURSE, isActive: false }
const UPDATED_COURSE: CourseView = { ...COURSE, name: '体态纠正强化课', durationMinutes: 90, updatedAt: '2026-11-02T02:00:00Z' }

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

// 编辑用例只改名称与默认时长；说明按「原值不去空白」原样带回，kind 固定私教。
const EDIT_INPUT = { name: '体态纠正强化课', description: '一次一节，\n按体测结果调整动作。', kind: 'private' as const, durationMinutes: 90 }

interface Harness {
  wrapper: VueWrapper
  queryClient: QueryClient
  getCourse: ReturnType<typeof vi.fn>
}

async function mountPanel(options: {
  getCourse?: ReturnType<typeof vi.fn>
  courseId?: string
  initialNotice?: { title: string; message: string } | null
  listCourseTags?: ReturnType<typeof vi.fn>
  removeCourseTag?: ReturnType<typeof vi.fn>
  listAllCourseTags?: ReturnType<typeof vi.fn>
} = {}): Promise<Harness> {
  const getCourse = options.getCourse ?? vi.fn().mockResolvedValue(COURSE)
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 0 } } })
  const wrapper = mount(CourseDetailPanel, {
    // 焦点断言要求元素挂在 document 里，jsdom 的 focus 只对已连接的节点生效。
    attachTo: document.body,
    props: { courseId: options.courseId ?? '7', initialNotice: options.initialNotice ?? null },
    global: {
      plugins: [[VueQueryPlugin, { queryClient }]],
      provide: {
        [courseApiKey as symbol]: {
          getCourse,
          updateCourse: vi.fn().mockResolvedValue(UPDATED_COURSE),
          setCourseActive: vi.fn().mockResolvedValue(ARCHIVED),
          // 查看态会挂出课程标签分区：默认给一个空页替身，标签行为在 course-tag-section.test.ts 里专门覆盖。
          listCourseTags: options.listCourseTags ?? vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 20 }),
          addCourseTag: vi.fn(),
          removeCourseTag: options.removeCourseTag ?? vi.fn(),
          listAllCourseTags: options.listAllCourseTags ?? vi.fn().mockResolvedValue([]),
        } as unknown as CourseApi,
        [appContextKey as symbol]: { auth: reactive({ actor: ADMIN }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, queryClient, getCourse }
}

async function clickButton(wrapper: VueWrapper, label: string): Promise<void> {
  const button = wrapper.findAll('button').find(candidate => candidate.text() === label)
  expect(button, `找不到按钮「${label}」`).toBeDefined()
  await button!.trigger('click')
  await flushPromises()
}

// 写方法在挂载后替换：按注入键从 provide 记录里取出 api 对象本身，再覆盖它的方法。
const apiOf = (wrapper: VueWrapper): CourseApi => (wrapper.getCurrentComponent().appContext.provides as Record<symbol, CourseApi>)[courseApiKey]

afterAll(() => { document.body.innerHTML = '' })

describe('课程模板详情面板（模拟响应）', () => {
  it('首次加载先显示加载反馈，随后渲染八行键值、两行脚注与操作按钮', async () => {
    let resolve!: (value: CourseView) => void
    const pending = new Promise<CourseView>(done => { resolve = done })
    const getCourse = vi.fn().mockReturnValue(pending)
    const { wrapper } = await mountPanel({ getCourse })
    expect(getCourse).toHaveBeenCalledWith('7', expect.any(AbortSignal))
    expect(wrapper.get('[role="status"]').text()).toBe('正在加载课程模板…')
    // 资料加载前标题还是「课程模板详情」。
    expect(wrapper.get('#course-detail-title').text()).toBe('课程模板详情')

    resolve(COURSE)
    await flushPromises()
    expect(wrapper.find('.loading').exists()).toBe(false)
    // 标题是面板的可视标题：加载后显示模板名。
    expect(wrapper.get('#course-detail-title').text()).toBe('体态纠正私教课')
    expect(wrapper.findAll('dl.kv dt').map(dt => dt.text()))
      .toEqual(['模板编号', '名称', '类型', '默认时长', '状态', '课程说明', '创建时间', '更新时间'])
    // 类型是键值对里的普通条目（表单里的类型是只读输入框）。
    expect(wrapper.findAll('dl.kv dd')[2].text()).toBe('私教')
    // 多行说明保留换行；数字与时间带 num 类。
    expect(wrapper.get('.course-panel__desc').text()).toBe('一次一节，\n按体测结果调整动作。')
    expect(wrapper.findAll('dl.kv dd').map(dd => dd.classes()).map(classes => classes.includes('num')))
      .toEqual([true, false, false, false, false, false, true, true])
    expect(wrapper.get('.badge').text()).toBe('启用')
    // 归档后果只在归档对话框正文里说明，面板脚注只剩时区一条。
    expect(wrapper.findAll('.footnote').map(item => item.text())).toEqual(['时间按浏览器时区显示。'])
    // 启用模板的查看态没有主按钮，动作是归档 / 修改 / 收起。
    expect(wrapper.findAll('.btn-primary')).toHaveLength(0)
    expect(wrapper.findAll('.course-panel__actions .btn').map(button => button.text())).toEqual(['归档模板', '修改模板', '收起'])
  })

  it('说明未填写显示占位符；已归档模板显示恢复主按钮', async () => {
    const noDesc = { ...COURSE, description: null, isActive: false }
    const { wrapper } = await mountPanel({ getCourse: vi.fn().mockResolvedValue(noDesc) })
    expect(wrapper.get('dl.kv .empty-cell').text()).toBe('—')
    expect(wrapper.get('.badge').text()).toBe('已归档')
    expect(wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['恢复模板'])
    expect(wrapper.findAll('.course-panel__actions .btn').map(button => button.text())).toEqual(['恢复模板', '修改模板', '收起'])
    // 归档的模板不显示「归档模板」按钮。
    expect(wrapper.text()).not.toContain('归档模板？')
  })

  it('404 显示「没有找到这个模板」与「返回列表」，返回时发出 close 与 refresh-list', async () => {
    const { wrapper } = await mountPanel({ getCourse: vi.fn().mockRejectedValue(failure(404, '课程模板不存在', 'NotFoundError')) })
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('没有找到这个模板')
    expect(alert.text()).toContain('这个课程模板不存在，请从列表重新进入。')
    expect(alert.get('button').text()).toBe('返回列表')
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.emitted('close')).toHaveLength(1)
    expect(wrapper.emitted('refresh-list')).toHaveLength(1)
  })

  it('首次加载失败与刷新失败分别显示加载失败 / 刷新失败，重试重新请求', async () => {
    const getCourse = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(COURSE)
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(COURSE)
    const { wrapper, queryClient } = await mountPanel({ getCourse })
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('课程模板加载失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    await alert.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.find('dl.kv').exists()).toBe(true)

    // 已有资料后的后台刷新失败：资料保留，上方补刷新失败。
    await queryClient.refetchQueries({ queryKey: ['course'] })
    await flushPromises()
    const refresh = wrapper.get('[role="alert"]')
    expect(refresh.text()).toContain('课程模板刷新失败')
    expect(wrapper.find('dl.kv').exists()).toBe(true)
    await refresh.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(getCourse).toHaveBeenCalledTimes(4)
  })

  it('归档：确认对话框写明目标与后果，确认按钮是实色红；返回已归档模板（首次成功或同状态重复提交）都按归档显示，详情缓存写入、列表失效、提示条出现、按钮换向', async () => {
    // 首次归档成功与「另一个管理员已经归档」的同状态重复提交，服务端都返回当前（已归档）模板，客户端反馈一致。
    const setCourseActive = vi.fn().mockResolvedValue(ARCHIVED)
    const { wrapper, queryClient } = await mountPanel()
    apiOf(wrapper).setCourseActive = setCourseActive
    const setQuery = vi.spyOn(queryClient, 'setQueryData')
    await clickButton(wrapper, '归档模板')
    const dialog = wrapper.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('归档模板？')
    expect(dialog.get('.dialog__message').text())
      .toBe('将归档「体态纠正私教课」（模板编号 7）。归档后不能再据此新排课，已有课次与预约保留；之后可以恢复。')
    expect(dialog.get('.btn-primary').text()).toBe('取消')
    expect(dialog.get('.btn-danger').text()).toBe('确认归档')

    await dialog.findAll('button').find(button => button.text() === '确认归档')!.trigger('click')
    await flushPromises()
    expect(setCourseActive).toHaveBeenCalledWith('7', false)
    expect(wrapper.find('dialog').exists()).toBe(false)
    expect(wrapper.get('.notice--ok').text())
      .toContain('「体态纠正私教课」已归档，不能再据此新排课；之后可以恢复。')
    expect(wrapper.get('.badge').text()).toBe('已归档')
    expect(wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['恢复模板'])
    expect(setQuery).toHaveBeenCalledWith(['course', '4', '7'], ARCHIVED)
    expect(wrapper.emitted('refresh-list')).toHaveLength(1)
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('恢复：确认对话框不是危险色，成功后恢复主按钮换回归档次按钮', async () => {
    const setCourseActive = vi.fn().mockResolvedValue(COURSE)
    const { wrapper } = await mountPanel({ getCourse: vi.fn().mockResolvedValue(ARCHIVED) })
    apiOf(wrapper).setCourseActive = setCourseActive
    await clickButton(wrapper, '恢复模板')
    const dialog = wrapper.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('恢复模板？')
    expect(dialog.get('.dialog__message').text()).toBe('将恢复「体态纠正私教课」（模板编号 7）。恢复后可以重新据此排课。')
    expect(dialog.find('.btn-danger').exists()).toBe(false)
    expect(dialog.get('.btn-secondary').text()).toBe('确认恢复')
    await dialog.findAll('button').find(button => button.text() === '确认恢复')!.trigger('click')
    await flushPromises()
    expect(setCourseActive).toHaveBeenCalledWith('7', true)
    expect(wrapper.get('.notice--ok').text()).toContain('「体态纠正私教课」已恢复，可以重新据此排课。')
    expect(wrapper.get('.badge').text()).toBe('启用')
    expect(wrapper.findAll('.btn-primary')).toHaveLength(0)
  })

  it('修改成功后只写本模板的详情缓存，别的模板的详情缓存不被失效', async () => {
    const other = { ...COURSE, id: '12', name: '另一门课' }
    const { wrapper, queryClient } = await mountPanel()
    queryClient.setQueryData(['course', '4', '12'], other)
    await clickButton(wrapper, '修改模板')
    await wrapper.get('input[name="name"]').setValue('体态纠正强化课')
    await wrapper.get('input[name="durationMinutes"]').setValue('90')
    await wrapper.get('form.course-edit').trigger('submit')
    await flushPromises()
    expect(queryClient.getQueryData(['course', '4', '7'])).toEqual(UPDATED_COURSE)
    expect(queryClient.getQueryData(['course', '4', '12'])).toEqual(other)
  })

  it('403：顶部显示后端说明原文，状态不变', async () => {
    const setCourseActive = vi.fn().mockRejectedValue(failure(403, '只有管理员能修改课程模板状态', 'PermissionDenied'))
    const { wrapper } = await mountPanel()
    apiOf(wrapper).setCourseActive = setCourseActive
    await clickButton(wrapper, '归档模板')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认归档')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--err').text()).toBe('只有管理员能修改课程模板状态')
    expect(wrapper.get('.badge').text()).toBe('启用')
  })

  it('修改：进入编辑态焦点在课程名称，预填原值；保存成功回查看态、更新缓存、焦点回「修改模板」', async () => {
    const updateCourse = vi.fn().mockResolvedValue(UPDATED_COURSE)
    const { wrapper, queryClient } = await mountPanel()
    apiOf(wrapper).updateCourse = updateCourse
    await clickButton(wrapper, '修改模板')
    expect(wrapper.find('form.course-edit').exists()).toBe(true)
    // 编辑态的标题是可见的分区标题（查看态的标题是模板名）。
    expect(wrapper.get('#course-edit-title').text()).toBe('修改课程模板')
    expect(document.activeElement?.getAttribute('name')).toBe('name')
    expect((wrapper.get('input[name="name"]').element as HTMLInputElement).value).toBe('体态纠正私教课')
    expect((wrapper.get('textarea[name="description"]').element as HTMLTextAreaElement).value).toBe('一次一节，\n按体测结果调整动作。')
    expect((wrapper.get('input[name="durationMinutes"]').element as HTMLInputElement).value).toBe('60')
    expect(wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['保存'])

    await wrapper.get('input[name="name"]').setValue('体态纠正强化课')
    await wrapper.get('input[name="durationMinutes"]').setValue('90')
    await wrapper.get('form.course-edit').trigger('submit')
    await flushPromises()
    expect(updateCourse).toHaveBeenCalledWith('7', EDIT_INPUT)
    expect(wrapper.find('form.course-edit').exists()).toBe(false)
    expect(wrapper.get('.notice--ok').text())
      .toContain('「体态纠正强化课」的资料已保存。之后的排课按新的内容，已有课次的时间与时长不变。')
    expect(queryClient.getQueryData(['course', '4', '7'])).toEqual(UPDATED_COURSE)
    expect(wrapper.emitted('refresh-list')).toHaveLength(1)
    expect((document.activeElement as HTMLElement | null)?.textContent).toBe('修改模板')
  })

  it('修改的取消：无改动直接回查看态；有改动弹「放弃已修改的内容？」，放弃后才回', async () => {
    const { wrapper } = await mountPanel()
    await clickButton(wrapper, '修改模板')
    await clickButton(wrapper, '取消')
    expect(wrapper.find('form.course-edit').exists()).toBe(false)
    expect(wrapper.find('dialog').exists()).toBe(false)

    await clickButton(wrapper, '修改模板')
    await wrapper.get('input[name="name"]').setValue('改过的名称')
    await clickButton(wrapper, '取消')
    const dialog = wrapper.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('放弃已修改的内容？')
    expect(dialog.get('.dialog__message').text()).toBe('名称、说明和默认时长还没有保存，回到模板详情后需要重新填写。')
    await dialog.findAll('button').find(button => button.text() === '放弃修改')!.trigger('click')
    await flushPromises()
    expect(wrapper.find('form.course-edit').exists()).toBe(false)
    // 放弃修改回到查看态后，焦点交还面板标题（被点的「放弃修改」按钮随编辑表单卸载）。
    expect(document.activeElement?.id).toBe('course-detail-title')
    // 回到查看态显示的还是原资料。
    expect((wrapper.get('dl.kv dd:nth-of-type(2)').element as HTMLElement).textContent).toBe('体态纠正私教课')
  })

  it('修改的 422：fields 对得上输入框时行内显示，其余表单级；输入保留', async () => {
    const updateCourse = vi.fn()
      .mockRejectedValueOnce(new ApiError({ message: '课程名称须为 1 至 100 字', action: 'continue', errorType: 'InvalidInputError', requestId: null, recordId: null, fields: ['name'] }, 422))
      .mockRejectedValueOnce(failure(403, '只有管理员能修改课程模板', 'PermissionDenied'))
    const { wrapper } = await mountPanel()
    apiOf(wrapper).updateCourse = updateCourse
    await clickButton(wrapper, '修改模板')
    await wrapper.get('form.course-edit').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('课程名称须为 1 至 100 字')
    expect(wrapper.find('.notice--err').exists()).toBe(false)

    await wrapper.get('form.course-edit').trigger('submit')
    await flushPromises()
    expect(wrapper.get('.notice--err').text()).toBe('只有管理员能修改课程模板')
    expect((wrapper.get('input[name="name"]').element as HTMLInputElement).value).toBe('体态纠正私教课')
  })

  it('修改结果未知：自动按编号核实，一致按成功处理并回查看态', async () => {
    const updateCourse = vi.fn().mockRejectedValue(failure(503, '结果待核实', 'OutcomeUnknownError', 'verify'))
    const getCourse = vi.fn().mockResolvedValueOnce(COURSE).mockResolvedValueOnce(UPDATED_COURSE)
    const { wrapper } = await mountPanel({ getCourse })
    apiOf(wrapper).updateCourse = updateCourse
    await clickButton(wrapper, '修改模板')
    await wrapper.get('input[name="name"]').setValue('体态纠正强化课')
    await wrapper.get('input[name="durationMinutes"]').setValue('90')
    await wrapper.get('form.course-edit').trigger('submit')
    await flushPromises()
    // 结果未知后立刻自动核实一次：查到的资料与提交的输入一致，视为已生效。
    expect(getCourse).toHaveBeenCalledTimes(2)
    expect(wrapper.find('form.course-edit').exists()).toBe(false)
    expect(wrapper.get('.notice--ok').text()).toContain('模板已保存')
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
  })

  it('修改结果未知且核实不一致：停在待核实，资料只读保留，「重新提交」用同一份输入再发', async () => {
    const updateCourse = vi.fn().mockRejectedValue(failure(503, '结果待核实', 'OutcomeUnknownError', 'verify'))
    const getCourse = vi.fn().mockResolvedValue(COURSE)
    const { wrapper } = await mountPanel({ getCourse })
    apiOf(wrapper).updateCourse = updateCourse
    await clickButton(wrapper, '修改模板')
    await wrapper.get('input[name="name"]').setValue('体态纠正强化课')
    await wrapper.get('input[name="durationMinutes"]').setValue('90')
    await wrapper.get('form.course-edit').trigger('submit')
    await flushPromises()
    const warn = wrapper.get('.notice--warn')
    expect(warn.text()).toContain('修改结果待核实')
    expect(warn.text()).toContain('刚刚查询过，资料还是修改前的内容。要改就点「重新提交」。')
    expect(wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['重新提交'])
    expect(wrapper.findAll('.btn-secondary').map(button => button.text())).toEqual(['重新确认'])
    expect(wrapper.findAll('.btn-quiet').map(button => button.text())).toEqual(['收起'])
    // 待核实期间不显示归档 / 恢复 / 修改按钮。
    expect(wrapper.text()).not.toContain('归档模板')

    await clickButton(wrapper, '重新提交')
    await flushPromises()
    expect(updateCourse).toHaveBeenCalledTimes(2)
    expect(updateCourse.mock.calls[1]).toEqual(['7', EDIT_INPUT])
    // 这次核实仍不一致，停在待核实。
    expect(wrapper.get('.notice--warn').text()).toContain('刚刚查询过')
  })

  it('归档结果未知：核实一致按成功处理；恢复结果未知且查不到模板时主按钮换成「返回列表核对」且「重新提交」禁用', async () => {
    const setCourseActive = vi.fn().mockRejectedValue(failure(503, '结果待核实', 'OutcomeUnknownError', 'verify'))
    const getCourse = vi.fn().mockResolvedValueOnce(COURSE).mockResolvedValueOnce(ARCHIVED)
    const { wrapper } = await mountPanel({ getCourse })
    apiOf(wrapper).setCourseActive = setCourseActive
    await clickButton(wrapper, '归档模板')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认归档')!.trigger('click')
    await flushPromises()
    expect(getCourse).toHaveBeenCalledTimes(2)
    expect(wrapper.get('.notice--ok').text()).toContain('已归档')
    wrapper.unmount()

    const restore = await mountPanel({
      getCourse: vi.fn().mockResolvedValueOnce(ARCHIVED).mockRejectedValueOnce(failure(404, '课程模板不存在', 'NotFoundError')),
    })
    apiOf(restore.wrapper).setCourseActive = vi.fn().mockRejectedValue(failure(503, '结果待核实', 'OutcomeUnknownError', 'verify'))
    await clickButton(restore.wrapper, '恢复模板')
    await restore.wrapper.get('dialog').findAll('button').find(button => button.text() === '确认恢复')!.trigger('click')
    await flushPromises()
    expect(restore.wrapper.get('.notice--warn').text()).toContain('恢复结果待核实')
    expect(restore.wrapper.get('.notice--warn').text()).toContain('没有查到这个课程模板，这次写入没有落地。点「返回列表核对」收起面板，在列表里核对。')
    // 查不到说明写入没有落地：主按钮「返回列表核对」、「重新确认」降为次、「重新提交」不提供（按钮保留在原位，置禁用外观并附 title 说明原因）。
    expect(restore.wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['返回列表核对'])
    expect(restore.wrapper.findAll('.btn-secondary').map(button => button.text())).toEqual(['重新确认', '重新提交'])
    const blocked = restore.wrapper.findAll('button').find(button => button.text() === '重新提交')!
    expect(blocked.attributes('aria-disabled')).toBe('true')
    expect(blocked.attributes('title')).toBe('没有查到这个课程的档案，重新提交没有意义，请先返回列表核对。')
    expect(blocked.attributes('disabled')).toBeUndefined()
  })

  it('归档结果未知且查询失败：停在待核实；「重新确认」再核实一次，一致转成功', async () => {
    const setCourseActive = vi.fn().mockRejectedValue(failure(503, '结果待核实', 'OutcomeUnknownError', 'verify'))
    const getCourse = vi.fn()
      .mockResolvedValueOnce(COURSE)
      .mockRejectedValueOnce(new TypeError('adapter crashed'))
      .mockResolvedValueOnce(ARCHIVED)
    const { wrapper } = await mountPanel({ getCourse })
    apiOf(wrapper).setCourseActive = setCourseActive
    await clickButton(wrapper, '归档模板')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '确认归档')!.trigger('click')
    await flushPromises()
    const warn = wrapper.get('.notice--warn')
    expect(warn.text()).toContain('归档结果待核实')
    expect(warn.text()).toContain('暂时无法查询，请稍后再点「重新确认」。')
    // 查询失败不是结论：主按钮仍是「重新确认」、「重新提交」为次。
    expect(wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['重新确认'])
    expect(wrapper.findAll('.btn-secondary').map(button => button.text())).toEqual(['重新提交'])

    await clickButton(wrapper, '重新确认')
    await flushPromises()
    expect(getCourse).toHaveBeenCalledTimes(3)
    expect(wrapper.get('.notice--ok').text()).toContain('已归档')
  })

  it('创建成功转入的提示条由 initialNotice 带入，显示后随下一次操作消失', async () => {
    const { wrapper } = await mountPanel({ initialNotice: { title: '模板已创建', message: '「体态纠正私教课」已建立，模板编号 7。' } })
    expect(wrapper.get('.notice--ok').text()).toContain('「体态纠正私教课」已建立，模板编号 7。')
    // 下一次操作（打开编辑态）后提示条撤掉。
    await clickButton(wrapper, '修改模板')
    await clickButton(wrapper, '取消')
    expect(wrapper.find('.notice--ok').exists()).toBe(false)
  })

  it('核实查询在途时提示条里的按钮置 aria-disabled 与 aria-busy、不带 disabled，焦点保持在按钮上', async () => {
    let resolveVerify!: (value: CourseView) => void
    const pending = new Promise<CourseView>(done => { resolveVerify = done })
    const updateCourse = vi.fn().mockRejectedValue(failure(503, '结果待核实', 'OutcomeUnknownError', 'verify'))
    const getCourse = vi.fn().mockResolvedValueOnce(COURSE).mockReturnValueOnce(pending)
    const { wrapper } = await mountPanel({ getCourse })
    apiOf(wrapper).updateCourse = updateCourse
    await clickButton(wrapper, '修改模板')
    await wrapper.get('input[name="name"]').setValue('体态纠正强化课')
    await wrapper.get('input[name="durationMinutes"]').setValue('90')
    await wrapper.get('form.course-edit').trigger('submit')
    await flushPromises()
    // 自动核实进行中：提示条显示查询中，在场的三个按钮都置 aria-disabled 与 aria-busy、不带 disabled（真禁用会把键盘用户的焦点交回 body）。
    expect(wrapper.get('.notice--warn').text()).toContain('正在查询课程模板…')
    const inFlight = ['重新确认', '重新提交', '收起'].map(label => {
      // 查询中「重新确认」的文字已切到「正在查询…」，按别名认。
      const button = wrapper.findAll('button').find(candidate => candidate.text() === label || (label === '重新确认' && candidate.text() === '正在查询…'))!
      expect(button.attributes('aria-disabled')).toBe('true')
      expect(button.attributes('aria-busy')).toBe('true')
      expect(button.attributes('disabled')).toBeUndefined()
      return button
    })

    // aria-disabled 不拦点击也不掉焦点：聚焦「重新确认」后触发，在途点击被守卫拦住不重发，焦点仍在按钮上。
    const recheck = inFlight[0]
    recheck.element.focus()
    expect(document.activeElement, '聚焦后焦点立即落在按钮上').toBe(recheck.element)
    await recheck.trigger('click')
    await flushPromises()
    expect(getCourse).toHaveBeenCalledTimes(2)
    expect(document.activeElement, '查询期间焦点保持在按钮上').toBe(recheck.element)

    resolveVerify(COURSE)
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('刚刚查询过，资料还是修改前的内容')
    for (const button of inFlight) {
      expect(button.attributes('aria-disabled')).toBeUndefined()
      expect(button.attributes('aria-busy')).toBeUndefined()
    }
    wrapper.unmount()
  })

  it('标签待核实时「恢复模板」让出主按钮；进编辑态再退出后「恢复模板」仍是主按钮', async () => {
    // 已归档模板 + 一个标签：移除结果未知，全量列表里标签还在，分区停在待核实。
    const fatLoss = { courseId: '7', tag: 'fat-loss', createdAt: CREATED }
    const listCourseTags = vi.fn().mockResolvedValue({ items: [fatLoss], total: 1, page: 1, pageSize: 20 })
    const removeCourseTag = vi.fn().mockRejectedValue(failure(null, '网络错误', 'OutcomeUnknownError'))
    const listAllCourseTags = vi.fn().mockResolvedValue([fatLoss])
    const { wrapper } = await mountPanel({
      getCourse: vi.fn().mockResolvedValue(ARCHIVED),
      listCourseTags,
      removeCourseTag,
      listAllCourseTags,
    })

    // 初始：已归档、无待核实，「恢复模板」是主按钮。
    const restore = () => wrapper.findAll('button').find(button => button.text() === '恢复模板')!
    expect(restore().classes()).toContain('btn-primary')

    await clickButton(wrapper, '移除')
    await clickButton(wrapper, '确认移除')
    // 分区待核实（标签仍在，结论不一致）：页面的主按钮让渡给分区提示条里升为主的「重新提交」。
    expect(wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['重新提交'])
    expect(restore().classes()).toContain('btn-secondary')

    // 进编辑态再退出：分区卸载后让渡状态不残留，「恢复模板」回到主按钮。
    await clickButton(wrapper, '修改模板')
    expect(wrapper.find('form.course-edit').exists()).toBe(true)
    await clickButton(wrapper, '取消')
    expect(wrapper.find('form.course-edit').exists()).toBe(false)
    expect(restore().classes()).toContain('btn-primary')
  })

  it('待核实时收起：不弹确认，直接发出 close 与 refresh-list', async () => {
    const updateCourse = vi.fn().mockRejectedValue(failure(503, '结果待核实', 'OutcomeUnknownError', 'verify'))
    const getCourse = vi.fn().mockResolvedValue(COURSE)
    const { wrapper } = await mountPanel({ getCourse })
    apiOf(wrapper).updateCourse = updateCourse
    await clickButton(wrapper, '修改模板')
    await wrapper.get('input[name="name"]').setValue('体态纠正强化课')
    await wrapper.get('input[name="durationMinutes"]').setValue('90')
    await wrapper.get('form.course-edit').trigger('submit')
    await flushPromises()
    await clickButton(wrapper, '收起')
    expect(wrapper.find('dialog').exists()).toBe(false)
    expect(wrapper.emitted('close')).toHaveLength(1)
    expect(wrapper.emitted('refresh-list')).toHaveLength(1)
  })
})
