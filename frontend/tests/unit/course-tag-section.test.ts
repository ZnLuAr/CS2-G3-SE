import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import CourseTagSection from '../../src/features/courses/templates/components/CourseTagSection.vue'
import { appContextKey } from '../../src/app/context'
import { courseApiKey, type CourseApi, type CourseTagView } from '../../src/features/courses/templates/api'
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

const CREATED = '2026-10-19T02:00:00Z'
const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }
const COURSE_NAME = '体态纠正私教课'

function tag(courseId: string, name: string): CourseTagView {
  return { courseId, tag: name, createdAt: CREATED }
}

const TAG_PAGE = { items: [tag('7', 'fat-loss'), tag('7', 'hiit_45')], total: 2, page: 1, pageSize: 20 }

function failure(status: number | null, message: string, options: { errorType?: string; action?: 'continue' | 'login' | 'exit' | 'verify'; fields?: string[] } = {}) {
  return new ApiError(
    { message, action: options.action ?? 'continue', errorType: options.errorType ?? 'NetworkError', requestId: null, recordId: null, ...(options.fields ? { fields: options.fields } : {}) },
    status,
  )
}

interface Harness {
  wrapper: VueWrapper
  queryClient: QueryClient
  listCourseTags: ReturnType<typeof vi.fn>
  addCourseTag: ReturnType<typeof vi.fn>
  removeCourseTag: ReturnType<typeof vi.fn>
  listAllCourseTags: ReturnType<typeof vi.fn>
}

async function mountSection(options: {
  listCourseTags?: ReturnType<typeof vi.fn>
  addCourseTag?: ReturnType<typeof vi.fn>
  removeCourseTag?: ReturnType<typeof vi.fn>
  listAllCourseTags?: ReturnType<typeof vi.fn>
  holdsPrimary?: boolean
  courseId?: string
} = {}): Promise<Harness> {
  const listCourseTags = options.listCourseTags ?? vi.fn().mockResolvedValue(TAG_PAGE)
  const addCourseTag = options.addCourseTag ?? vi.fn()
  const removeCourseTag = options.removeCourseTag ?? vi.fn()
  const listAllCourseTags = options.listAllCourseTags ?? vi.fn().mockResolvedValue([])
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 0 } } })
  const wrapper = mount(CourseTagSection, {
    // 对话框与分页条的交互不依赖挂载点；焦点断言要求元素挂在 document 里。
    attachTo: document.body,
    props: {
      courseId: options.courseId ?? '7',
      courseName: COURSE_NAME,
      holdsPrimary: options.holdsPrimary ?? true,
    },
    global: {
      plugins: [[VueQueryPlugin, { queryClient }]],
      provide: {
        [courseApiKey as symbol]: { listCourseTags, addCourseTag, removeCourseTag, listAllCourseTags } as unknown as CourseApi,
        [appContextKey as symbol]: { auth: reactive({ actor: ADMIN }), fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, queryClient, listCourseTags, addCourseTag, removeCourseTag, listAllCourseTags }
}

async function clickButton(wrapper: VueWrapper, label: string): Promise<void> {
  const button = wrapper.findAll('button').find(candidate => candidate.text() === label)
  expect(button, `找不到按钮「${label}」`).toBeDefined()
  await button!.trigger('click')
  await flushPromises()
}

async function fillAndSubmit(wrapper: VueWrapper, value: string): Promise<void> {
  await wrapper.get('input').setValue(value)
  await wrapper.get('form').trigger('submit')
  await flushPromises()
}

afterAll(() => { document.body.innerHTML = '' })

describe('课程标签分区（模拟响应）', () => {
  it('首次加载先显示加载反馈，随后渲染标题、添加表单、三列标签表格与分页条', async () => {
    let resolve!: (value: typeof TAG_PAGE) => void
    const pending = new Promise<typeof TAG_PAGE>(done => { resolve = done })
    const { wrapper, listCourseTags } = await mountSection({ listCourseTags: vi.fn().mockReturnValue(pending) })
    expect(listCourseTags).toHaveBeenCalledWith('7', { page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(wrapper.get('[role="status"]').text()).toBe('正在加载课程标签…')

    resolve(TAG_PAGE)
    await flushPromises()
    expect(wrapper.get('#course-tags-title').text()).toBe('课程标签')
    expect(wrapper.get('form').element.getAttribute('novalidate')).toBe('')
    expect(wrapper.get('.field__label').text()).toContain('新标签')
    expect(wrapper.get('.field__hint').text()).toContain('以字母开头')
    expect(wrapper.findAll('thead th').map(th => th.text())).toEqual(['标签', '添加时间', '操作'])
    expect(wrapper.findAll('tbody tr')).toHaveLength(2)
    expect(wrapper.findAll('tbody tr td.c-tag').map(td => td.text())).toEqual(['fat-loss', 'hiit_45'])
    // 标签是标识符不是数字：不加 num 类；时间列带 num 类。
    expect(wrapper.findAll('tbody td').map(td => td.classes().includes('num'))).toEqual([false, true, false, false, true, false])
    expect(wrapper.get('.pager').text()).toContain('共 2 个标签')
    // 分区常态没有主按钮：添加是次按钮，移除是弱按钮。
    expect(wrapper.findAll('.btn-primary')).toHaveLength(0)
  })

  it('翻页发新请求且查询键带页码；切换每页条数回到第 1 页', async () => {
    const pageOf = (pageNumber: number) => ({
      items: Array.from({ length: pageNumber === 1 ? 20 : 5 }, (_, index) => tag('7', `tag-${pageNumber}-${index}`)),
      total: 25,
      page: pageNumber,
      pageSize: 20,
    })
    const listCourseTags = vi.fn().mockImplementation((_courseId: string, params: { page: number }) => Promise.resolve(pageOf(params.page)))
    const { wrapper, listAllCourseTags } = await mountSection({ listCourseTags })
    expect(wrapper.findAll('tbody tr')).toHaveLength(20)

    await clickButton(wrapper, '下一页')
    expect(listCourseTags).toHaveBeenLastCalledWith('7', { page: 2, pageSize: 20 }, expect.any(AbortSignal))
    expect(wrapper.findAll('tbody tr')).toHaveLength(5)
    expect(wrapper.get('.pager').text()).toContain('共 25 个标签')

    await wrapper.find('select').setValue('50')
    await flushPromises()
    expect(listCourseTags).toHaveBeenLastCalledWith('7', { page: 1, pageSize: 50 }, expect.any(AbortSignal))
    expect(listAllCourseTags).not.toHaveBeenCalled()
  })

  it('空模板显示空状态', async () => {
    const { wrapper } = await mountSection({ listCourseTags: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 20 }) })
    expect(wrapper.get('.state--empty').text()).toContain('这个模板还没有标签')
    expect(wrapper.get('.state--empty').text()).toContain('添加标签后，推荐课程时可以按标签匹配。')
  })

  it('首次加载失败显示替换式错误与重试；重试成功后渲染表格', async () => {
    const listCourseTags = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务。请检查网络后重试。'))
      .mockResolvedValueOnce(TAG_PAGE)
    const { wrapper } = await mountSection({ listCourseTags })
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('课程标签加载失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')

    await clickButton(wrapper, '重试')
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.findAll('tbody tr')).toHaveLength(2)
  })

  it('已有列表后的刷新失败保留表格并在上方提示', async () => {
    const listCourseTags = vi.fn()
      .mockResolvedValueOnce(TAG_PAGE)
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务。请检查网络后重试。'))
    const { wrapper, queryClient } = await mountSection({ listCourseTags })
    expect(wrapper.findAll('tbody tr')).toHaveLength(2)

    // 同一条查询刷新失败（失效重取）：已有数据保留，错误显示在表格上方。
    await queryClient.refetchQueries({ queryKey: ['course-tags'] })
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('课程标签刷新失败')
    expect(wrapper.findAll('tbody tr')).toHaveLength(2)
  })

  it('标签接口返回 404 时发出 not-found（分区由详情面板卸载）', async () => {
    const { wrapper } = await mountSection({ listCourseTags: vi.fn().mockRejectedValue(failure(404, '课程模板不存在', { errorType: 'NotFoundError' })) })
    expect(wrapper.emitted('not-found')).toHaveLength(1)
  })

  it('添加：格式不合法不发请求；通过后发请求体 { tag }，成功后清空输入、显示提示并让标签缓存失效', async () => {
    const addCourseTag = vi.fn().mockResolvedValue(tag('7', 'core-strength'))
    const { wrapper, addCourseTag: add, listCourseTags, listAllCourseTags } = await mountSection({ addCourseTag })

    await fillAndSubmit(wrapper, '   ')
    expect(wrapper.get('.field__error').text()).toBe('请填写标签。')
    expect(add).not.toHaveBeenCalled()

    await fillAndSubmit(wrapper, 'Core_Strength')
    expect(wrapper.get('.field__error').text()).toContain('标签须为 1～32 位小写字母、数字、下划线或短横线，并以字母开头。')
    expect(add).not.toHaveBeenCalled()

    await fillAndSubmit(wrapper, '  core-strength  ')
    expect(add).toHaveBeenCalledTimes(1)
    expect(add).toHaveBeenCalledWith('7', 'core-strength')
    expect(wrapper.get('.notice--ok').text()).toContain('标签已添加')
    expect(wrapper.get('.notice--ok').text()).toContain(`「core-strength」已添加到「${COURSE_NAME}」。`)
    expect((wrapper.get('input').element as HTMLInputElement).value).toBe('')
    // 失效后的重取会再调一次列表接口；核实用的全量键也被失效。
    expect(listCourseTags).toHaveBeenCalledTimes(2)
    expect(listAllCourseTags).not.toHaveBeenCalled()
  })

  it('添加：重复标签返回 409 时提示并刷新现有标签，输入保留方便对照', async () => {
    const addCourseTag = vi.fn().mockRejectedValue(failure(409, '该课程已存在相同标签。', { errorType: 'ConflictError' }))
    const { wrapper, listCourseTags } = await mountSection({ addCourseTag })
    await fillAndSubmit(wrapper, 'fat-loss')

    expect(wrapper.get('.notice--err').text()).toContain('该课程已存在相同标签。列表已刷新，可以直接使用已有标签。')
    expect((wrapper.get('input').element as HTMLInputElement).value).toBe('fat-loss')
    expect(listCourseTags).toHaveBeenCalledTimes(2)
  })

  it('添加：422 且 fields 只有 tag 时显示在输入框下；403 显示在分区提示条', async () => {
    const addCourseTag = vi.fn()
      .mockRejectedValueOnce(failure(422, '标签格式不正确', { errorType: 'ValidationError', fields: ['tag'] }))
      .mockRejectedValueOnce(failure(403, '只有管理员可以维护课程标签。', { errorType: 'PermissionDeniedError' }))
    const { wrapper } = await mountSection({ addCourseTag })

    // 前端校验只查形状；用形状合法的值让请求发出去，由后端 422 给行内错误。
    await fillAndSubmit(wrapper, 'x-tag')
    expect(wrapper.get('.field__error').text()).toBe('标签格式不正确')

    await fillAndSubmit(wrapper, 'y-tag')
    expect(wrapper.get('.notice--err').text()).toBe('只有管理员可以维护课程标签。')
    expect(wrapper.find('.field__error').exists()).toBe(false)
  })

  it('移除：确认对话框写明目标标签与后果；确认后发移除请求，成功显示提示并失效缓存', async () => {
    const removeCourseTag = vi.fn().mockResolvedValue({ courseId: '7', tag: 'fat-loss', removed: true })
    const { wrapper, removeCourseTag: remove, listCourseTags } = await mountSection({ removeCourseTag })

    await clickButton(wrapper, '移除')
    const dialog = wrapper.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('移除标签？')
    expect(dialog.get('.dialog__message').text())
      .toBe(`将从「${COURSE_NAME}」移除标签「fat-loss」。移除后推荐课程时不再按这个标签匹配；之后可以重新添加。`)
    expect(remove).not.toHaveBeenCalled()

    await clickButton(wrapper, '确认移除')
    expect(remove).toHaveBeenCalledTimes(1)
    expect(remove).toHaveBeenCalledWith('7', 'fat-loss')
    expect(wrapper.get('.notice--ok').text()).toContain('标签已移除')
    expect(wrapper.get('.notice--ok').text()).toContain(`「fat-loss」已从「${COURSE_NAME}」移除。`)
    expect(listCourseTags).toHaveBeenCalledTimes(2)
  })

  it('移除：对话框取消不触发请求；标签已不在（removed=false）按信息提示条说明并刷新', async () => {
    const removeCourseTag = vi.fn()
      .mockResolvedValueOnce({ courseId: '7', tag: 'fat-loss', removed: false })
    const { wrapper, removeCourseTag: remove, listCourseTags } = await mountSection({ removeCourseTag })

    await clickButton(wrapper, '移除')
    await clickButton(wrapper, '取消')
    expect(remove).not.toHaveBeenCalled()

    await clickButton(wrapper, '移除')
    await clickButton(wrapper, '确认移除')
    expect(remove).toHaveBeenCalledTimes(1)
    expect(wrapper.get('.notice--info').text()).toContain(`标签「fat-loss」已经不在这个模板上，列表已刷新。`)
    expect(listCourseTags).toHaveBeenCalledTimes(2)
  })

  it('移除：403 显示后端说明并保留列表；移除后当前页为空时自动回到最后一页', async () => {
    const removeCourseTag = vi.fn()
      .mockRejectedValueOnce(failure(403, '只有管理员可以维护课程标签。', { errorType: 'PermissionDeniedError' }))
      .mockResolvedValueOnce({ courseId: '7', tag: 'tag-0', removed: true })
    // 25 个标签两页；移除 6 个后只剩 19 个（一页），当前第 2 页自动回到第 1 页。
    let total = 25
    const listCourseTags = vi.fn().mockImplementation((_courseId: string, params: { page: number; pageSize: number }) =>
      Promise.resolve({
        items: Array.from({ length: Math.max(0, Math.min(params.pageSize, total - (params.page - 1) * params.pageSize)) }, (_, index) =>
          tag('7', `tag-${(params.page - 1) * params.pageSize + index}`)),
        total,
        page: params.page,
        pageSize: params.pageSize,
      }))
    const { wrapper } = await mountSection({ removeCourseTag, listCourseTags })

    // 翻到第 2 页（5 条）。
    await clickButton(wrapper, '下一页')
    expect(wrapper.findAll('tbody tr')).toHaveLength(5)

    await clickButton(wrapper, '移除')
    await clickButton(wrapper, '确认移除')
    expect(wrapper.get('.notice--err').text()).toBe('只有管理员可以维护课程标签。')
    expect(wrapper.findAll('tbody tr')).toHaveLength(5)

    total = 19
    await clickButton(wrapper, '移除')
    await clickButton(wrapper, '确认移除')
    expect(wrapper.get('.notice--ok').text()).toContain('标签已移除')
    // 回到最后一页（此时只有第 1 页）并渲染剩余的 19 条。
    expect(listCourseTags).toHaveBeenLastCalledWith('7', { page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(wrapper.findAll('tbody tr')).toHaveLength(19)
  })

  it('添加结果未知：全量列表里有这个标签按成功处理并提示经核实确认，离开待核实时补发 pending-change(false)', async () => {
    const addCourseTag = vi.fn().mockRejectedValue(failure(null, '网络错误', { errorType: 'NetworkError' }))
    const listAllCourseTags = vi.fn().mockResolvedValue([tag('7', 'core-strength')])
    const { wrapper, addCourseTag: add, listAllCourseTags: verifyAll } = await mountSection({ addCourseTag, listAllCourseTags })

    await fillAndSubmit(wrapper, 'core-strength')
    // 进入待核实：自动核实一次；核对一致随即按成功处理，pending-change 先真后假。
    expect(verifyAll).toHaveBeenCalledTimes(1)
    expect(wrapper.emitted('pending-change')?.map(call => call[0])).toEqual([true, false])
    expect(wrapper.get('.notice--ok').text()).toContain('结果经重新确认核实')
    expect(add).toHaveBeenCalledTimes(1)
  })

  it('添加结果未知：全量列表里没有这个标签停在待核实；「重新提交」用同一标签再发一次并按 409 处理', async () => {
    const addCourseTag = vi.fn()
      .mockRejectedValueOnce(failure(null, '网络错误', { errorType: 'NetworkError' }))
      .mockRejectedValueOnce(failure(409, '该课程已存在相同标签。', { errorType: 'ConflictError' }))
    const listAllCourseTags = vi.fn().mockResolvedValue([])
    const { wrapper, listCourseTags } = await mountSection({ addCourseTag, listAllCourseTags })

    await fillAndSubmit(wrapper, 'core-strength')
    expect(wrapper.get('.notice--warn').text()).toContain('这个模板上还没有标签「core-strength」')
    expect(wrapper.emitted('pending-change')?.map(call => call[0])).toEqual([true])
    // 待核实期间输入只读。
    expect(wrapper.get('input').element.getAttribute('readonly')).not.toBeNull()

    await clickButton(wrapper, '重新提交')
    expect(addCourseTag).toHaveBeenLastCalledWith('7', 'core-strength')
    expect(wrapper.get('.notice--err').text()).toContain('该课程已存在相同标签。列表已刷新，可以直接使用已有标签。')
    expect(wrapper.emitted('pending-change')?.map(call => call[0])).toEqual([true, false])
    expect(listCourseTags).toHaveBeenCalledTimes(2)
  })

  it('移除结果未知：全量列表里还有这个标签停在待核实；「重新确认」再核实一遍，一致后按成功处理', async () => {
    const removeCourseTag = vi.fn().mockRejectedValue(failure(null, '网络错误', { errorType: 'NetworkError' }))
    const listAllCourseTags = vi.fn()
      .mockResolvedValueOnce([tag('7', 'fat-loss')])
      .mockResolvedValueOnce([])
    const { wrapper } = await mountSection({ removeCourseTag, listAllCourseTags })

    await clickButton(wrapper, '移除')
    await clickButton(wrapper, '确认移除')
    expect(wrapper.get('.notice--warn').text()).toContain(`标签「fat-loss」仍在这个模板上`)

    await clickButton(wrapper, '重新确认')
    expect(wrapper.get('.notice--ok').text()).toContain('标签已移除')
    expect(wrapper.emitted('pending-change')?.map(call => call[0])).toEqual([true, false])
  })

  it('核实查询在途：「重新确认」置 aria-disabled 且焦点保持，重复点击被守卫拦住不重发', async () => {
    let resolve!: (value: ReturnType<typeof tag>) => void
    const pending = new Promise<ReturnType<typeof tag>>(done => { resolve = done })
    const removeCourseTag = vi.fn().mockRejectedValue(failure(null, '网络错误', { errorType: 'NetworkError' }))
    const listAllCourseTags = vi.fn().mockReturnValue(pending)
    const { wrapper } = await mountSection({ removeCourseTag, listAllCourseTags })

    await clickButton(wrapper, '移除')
    await clickButton(wrapper, '确认移除')
    const recheck = wrapper.findAll('button').find(button => ['重新确认', '正在查询…'].includes(button.text()))!
    expect(recheck.attributes('aria-disabled')).toBe('true')
    expect(recheck.attributes('aria-busy')).toBe('true')

    // 焦点断言要求元素连着文档：jsdom 只让文档里的元素获得焦点。
    recheck.element.focus()
    expect(document.activeElement, '聚焦后焦点立即落在按钮上').toBe(recheck.element)
    await recheck.trigger('keydown', { key: 'Enter' })
    await recheck.trigger('click')
    await flushPromises()
    // 在途的重复点击被守卫拦住：全量列表仍只请求了一次，焦点没有掉回 body。
    expect(listAllCourseTags).toHaveBeenCalledTimes(1)
    expect(document.activeElement, '查询期间焦点保持在按钮上').toBe(recheck.element)
    wrapper.unmount()
  })

  it('提交在途：「重新提交」置 aria-disabled 与 aria-busy、不带 disabled，焦点保持在按钮上', async () => {
    // 第一次添加网络错误进入待核实；「重新提交」的请求挂起在途——按钮不能真禁用，禁用会把键盘用户的焦点交回 body。
    const addCourseTag = vi.fn()
      .mockRejectedValueOnce(failure(null, '网络错误', { errorType: 'NetworkError' }))
      .mockImplementationOnce(() => new Promise<never>(() => {}))
    const listAllCourseTags = vi.fn().mockResolvedValue([])
    const { wrapper } = await mountSection({ addCourseTag, listAllCourseTags })

    await fillAndSubmit(wrapper, 'core-strength')
    expect(wrapper.get('.notice--warn').text()).toContain('这个模板上还没有标签「core-strength」')

    const resubmit = wrapper.findAll('button').find(button => button.text() === '重新提交')!
    resubmit.element.focus()
    expect(document.activeElement, '聚焦后焦点立即落在按钮上').toBe(resubmit.element)
    await resubmit.trigger('click')
    await flushPromises()
    expect(addCourseTag).toHaveBeenCalledTimes(2)
    expect(resubmit.attributes('aria-disabled')).toBe('true')
    expect(resubmit.attributes('aria-busy')).toBe('true')
    expect(resubmit.attributes('disabled')).toBeUndefined()
    expect(document.activeElement, '提交期间焦点保持在按钮上').toBe(resubmit.element)
    wrapper.unmount()
  })

  it('标签太多（取满 2000 条）时不做自动判定，停在待核实并提示翻页核对', async () => {
    const removeCourseTag = vi.fn().mockRejectedValue(failure(null, '网络错误', { errorType: 'NetworkError' }))
    const listAllCourseTags = vi.fn().mockResolvedValue(Array.from({ length: 2000 }, (_, index) => tag('7', `tag-${index}`)))
    const { wrapper } = await mountSection({ removeCourseTag, listAllCourseTags })

    await clickButton(wrapper, '移除')
    await clickButton(wrapper, '确认移除')
    expect(wrapper.get('.notice--warn').text()).toContain('这个模板的标签太多，无法自动核对')
    expect(wrapper.emitted('pending-change')?.map(call => call[0])).toEqual([true])
  })

  it('离线时的核实查询不挂起等联网：直接落到「暂时无法查询」', async () => {
    // 断网状态下结果未知：核实查询照常发出并失败，提示条落到「暂时无法查询」而不是停在「正在查询…」。
    const removeCourseTag = vi.fn().mockRejectedValue(failure(null, '网络错误', { errorType: 'NetworkError' }))
    const listAllCourseTags = vi.fn().mockRejectedValue(new TypeError('offline'))
    const { wrapper, listAllCourseTags: verifyAll } = await mountSection({ removeCourseTag, listAllCourseTags })

    // 挂载后的列表查询已经订阅了联网状态：派发 offline 事件模拟断网。
    window.dispatchEvent(new Event('offline'))
    try {
      await clickButton(wrapper, '移除')
      await clickButton(wrapper, '确认移除')
      // networkMode: 'always' 让查询照常发出（离线不挂起），失败后停在「暂时无法查询」。
      expect(verifyAll).toHaveBeenCalledTimes(1)
      expect(wrapper.get('.notice--warn').text()).toContain('暂时无法查询，请稍后再点「重新确认」。')
      const recheck = wrapper.findAll('button').find(button => button.text() === '重新确认')!
      expect(recheck.attributes('aria-disabled')).toBeUndefined()
      expect(recheck.attributes('aria-busy')).toBeUndefined()
    } finally {
      window.dispatchEvent(new Event('online'))
    }
  })

  it('主按钮让渡：holdsPrimary 为真时分区提示条里的主按钮跟着结论走；否则分区没有主按钮', async () => {
    // 全量列表里标签仍在：移除待核实停在 mismatch，「重新提交」升为主、「重新确认」降为次。
    const removeCourseTag = vi.fn().mockRejectedValue(failure(null, '网络错误', { errorType: 'NetworkError' }))
    const listAllCourseTags = vi.fn().mockResolvedValue([tag('7', 'fat-loss')])

    const held = await mountSection({ removeCourseTag: vi.fn().mockRejectedValue(failure(null, '网络错误', { errorType: 'NetworkError' })), listAllCourseTags, holdsPrimary: true })
    await clickButton(held.wrapper, '移除')
    await clickButton(held.wrapper, '确认移除')
    expect(held.wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['重新提交'])
    expect(held.wrapper.findAll('.btn-secondary').map(button => button.text())).toContain('重新确认')

    // 查询失败不是结论：主按钮回到「重新确认」、「重新提交」为次。
    const failed = await mountSection({ removeCourseTag, listAllCourseTags: vi.fn().mockRejectedValue(new TypeError('adapter crashed')), holdsPrimary: true })
    await clickButton(failed.wrapper, '移除')
    await clickButton(failed.wrapper, '确认移除')
    expect(failed.wrapper.get('.notice--warn').text()).toContain('暂时无法查询，请稍后再点「重新确认」。')
    expect(failed.wrapper.findAll('.btn-primary').map(button => button.text())).toEqual(['重新确认'])
    expect(failed.wrapper.findAll('.btn-secondary').map(button => button.text())).toContain('重新提交')

    const yielded = await mountSection({ removeCourseTag, listAllCourseTags, holdsPrimary: false })
    await clickButton(yielded.wrapper, '移除')
    await clickButton(yielded.wrapper, '确认移除')
    expect(yielded.wrapper.findAll('.btn-primary')).toHaveLength(0)
    expect(yielded.wrapper.get('.notice--warn').text()).toContain('移除结果待核实')
  })

  it('分区卸载后，在途请求的回调不再发 pending-change（父组件已在进编辑态时重置让渡）', async () => {
    let reject!: (cause: unknown) => void
    // 添加请求一直挂在途：卸载后再让它以结果未知失败。
    const addCourseTag = vi.fn().mockReturnValue(new Promise<never>((_, rej) => { reject = rej }))
    const { wrapper } = await mountSection({ addCourseTag, listAllCourseTags: vi.fn().mockResolvedValue([]) })

    await wrapper.get('input').setValue('core-strength')
    wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('pending-change')).toBeUndefined()

    // 卸载分区（对应详情面板进编辑态替换查看态），随后在途请求失败。
    wrapper.unmount()
    reject(failure(null, '网络错误', { errorType: 'NetworkError' }))
    await flushPromises()
    expect(wrapper.emitted('pending-change')).toBeUndefined()
  })

  it('分区卸载后，迟到 404 的写请求不再发出 not-found', async () => {
    let reject!: (cause: unknown) => void
    // 添加请求一直挂在途：卸载后再让它以 404 失败。
    const addCourseTag = vi.fn().mockReturnValue(new Promise<never>((_, rej) => { reject = rej }))
    const { wrapper } = await mountSection({ addCourseTag, listAllCourseTags: vi.fn().mockResolvedValue([]) })

    await wrapper.get('input').setValue('core-strength')
    wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('not-found')).toBeUndefined()

    // 卸载分区（对应详情面板进编辑态替换查看态），随后在途请求以 404 失败：分区已不在，不再通知父组件。
    wrapper.unmount()
    reject(failure(404, '课程模板不存在', { errorType: 'NotFoundError' }))
    await flushPromises()
    expect(wrapper.emitted('not-found')).toBeUndefined()
  })
})
