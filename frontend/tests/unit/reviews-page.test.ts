import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import MemberReviewsPage from '../../src/features/reviews/pages/MemberReviewsPage.vue'
import { appContextKey } from '../../src/app/context'
import { reviewApiKey, type ReviewApi, type ReviewView } from '../../src/features/reviews/api'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor } from '../../src/shared/api/types'

const CREATED = '2026-11-30T12:00:00Z'
const MEMBER: Actor = { accountId: '2', role: 'member', memberId: '11', coachId: null }
const REVIEW: ReviewView = {
  id: '1062', bookingId: '8', memberId: '11', sessionId: '5', coachId: '13',
  rating: 4, comment: '教练很专业', createdAt: CREATED,
}
const EMPTY_PAGE = { items: [] as ReviewView[], total: 0, page: 1, pageSize: 20 }

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue', fields?: string[], errorType = 'HttpError', recordId: string | null = null) {
  return new ApiError({ message, action, errorType, requestId: null, recordId, fields }, status)
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (error: unknown) => void
  const promise = new Promise<T>((done, fail) => { resolve = done; reject = fail })
  return { promise, resolve, reject }
}

interface Harness {
  root: VueWrapper
  router: ReturnType<typeof createRouter>
  page: VueWrapper
  createReview: ReturnType<typeof vi.fn>
  getReview: ReturnType<typeof vi.fn>
  listReviews: ReturnType<typeof vi.fn>
  queryClient: QueryClient
}

interface MountOptions {
  createReview?: ReturnType<typeof vi.fn>
  getReview?: ReturnType<typeof vi.fn>
  listReviews?: ReturnType<typeof vi.fn>
}

/** 会员页经 RouterView 宿主渲染；评价 API 用 vi.fn() 对象经 provide 注入。 */
async function mountPage(options: MountOptions = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/reviews', component: MemberReviewsPage },
      { path: '/front/bookings', component: { template: '<div>预约</div>' } },
    ],
  })
  router.push('/reviews')
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const createReview = options.createReview ?? vi.fn().mockResolvedValue(REVIEW)
  const getReview = options.getReview ?? vi.fn().mockResolvedValue(REVIEW)
  const listReviews = options.listReviews ?? vi.fn().mockResolvedValue(EMPTY_PAGE)
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [reviewApiKey as symbol]: { createReview, getReview, listReviews } as unknown as ReviewApi,
        [appContextKey as symbol]: {
          auth: reactive({ actor: MEMBER }), fatalMessage: ref<string | null>(null),
        },
      },
    },
  })
  await flushPromises()
  // page 用 findComponent 取会员页实例：查卸载标志与组件内部状态时才指向页面而不是宿主。
  return { page: wrapper.findComponent(MemberReviewsPage), root: wrapper, router, createReview, getReview, listReviews, queryClient }
}

async function submit(page: VueWrapper): Promise<void> {
  await page.get('form[aria-label="提交评价"]').trigger('submit')
  await flushPromises()
}

/** 填预约编号、选第 N 颗星、填留言。 */
async function fill(page: VueWrapper, bookingId: string, rating: number, comment: string): Promise<void> {
  await page.get('#review-booking').setValue(bookingId)
  if (rating > 0) await page.findAll('input[name="rating"]')[rating - 1]!.setValue()
  await page.get('#review-comment').setValue(comment)
}

beforeEach(() => sessionStorage.clear())

describe('评价提交表单（模拟响应）', () => {
  it('空闲态：三字段渲染、评分控件是 5 个 radio 的 radiogroup、留言计数显示、一个提交主按钮', async () => {
    const { page } = await mountPage()
    expect(page.get('form').attributes('aria-label')).toBe('提交评价')
    expect(page.get('[role="radiogroup"]').attributes('aria-label')).toBe('评分')
    const radios = page.findAll('input[name="rating"]')
    expect(radios).toHaveLength(5)
    expect(radios[0]!.attributes('aria-label')).toBe('1 星')
    expect(radios[4]!.attributes('aria-label')).toBe('5 星')
    expect(page.get('#review-comment-count').text()).toBe('已输入 0 / 1000 字')
    expect(page.get('#review-comment-hint').text()).toBe('可留空，最多 1000 字。')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['提交评价'])
    // 未选评分不显示「0 星」（radio 的 aria-label 已提供可访问名称）。
    expect(page.find('.rating__value').exists()).toBe(false)
    // 表单段与列表段各有区块标题，列表段不与页面标题逐字重复。
    expect(page.findAll('.section-title').map(title => title.text())).toEqual(['提交评价', '已提交的评价'])
    expect(page.text()).toContain('还没有提交过评价')
    expect(page.text()).toContain('完成并结课的预约可以在这里评价。')
  })

  it('列表段的加载与失败文案用「已提交的评价」称谓：加载中显示状态文本，首次失败替换为错误标题', async () => {
    let resolveList!: (value: unknown) => void
    const pending = vi.fn().mockReturnValue(new Promise<unknown>(done => { resolveList = done }))
    const loading = await mountPage({ listReviews: pending })
    expect(loading.page.get('[role="status"]').text()).toBe('正在加载已提交的评价…')
    resolveList(undefined)
    await flushPromises()

    const failing = await mountPage({ listReviews: vi.fn().mockRejectedValue(failure(403, '当前角色无权查看评价')) })
    expect(failing.page.get('[role="alert"]').text()).toContain('已提交的评价加载失败')
    expect(failing.page.get('[role="alert"]').text()).toContain('当前角色无权查看评价')
  })

  it('前端校验：空编号、未选评分、超长留言都在字段下提示且不发请求；修正后错误消失', async () => {
    const { page, createReview } = await mountPage()
    await submit(page)
    expect(page.get('#review-booking-error').text()).toBe('请填写预约编号。')
    expect(page.get('#review-rating-error').text()).toBe('请选择 1～5 星的评分。')

    await fill(page, '8', 4, 'x'.repeat(1001))
    expect(page.get('#review-comment-count').text()).toBe('已输入 1001 / 1000 字')
    await submit(page)
    expect(page.get('#review-comment-error').text()).toBe('评价留言最多 1000 字。')
    expect(createReview).not.toHaveBeenCalled()

    await fill(page, '8', 4, '教练很专业')
    expect(page.find('#review-booking-error').exists()).toBe(false)
    expect(page.find('#review-comment-error').exists()).toBe(false)
    await submit(page)
    expect(createReview).toHaveBeenCalledTimes(1)
  })

  it('编号输入只保留数字并去前导 0：非数字输入被清空后按空编号提示', async () => {
    const { page, createReview } = await mountPage()
    const booking = page.get('#review-booking')
    await booking.setValue('12ab34')
    expect((booking.element as HTMLInputElement).value).toBe('1234')
    await booking.setValue('012')
    expect((booking.element as HTMLInputElement).value).toBe('12')
    await page.findAll('input[name="rating"]')[2]!.setValue()
    await submit(page)
    expect(createReview.mock.calls[0]![0]).toEqual({ bookingId: '12', rating: 3, comment: '' })
  })

  it('提交成功：请求体原样（留言不 strip、无 requestId），成功面板显示结果并失效列表缓存，「再评价一条」回到空表单', async () => {
    const { page, createReview, queryClient } = await mountPage()
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await fill(page, '8', 4, ' 教练很专业 ')
    await submit(page)
    expect(createReview).toHaveBeenCalledTimes(1)
    expect(createReview.mock.calls[0]![0]).toEqual({ bookingId: '8', rating: 4, comment: ' 教练很专业 ' })
    expect(page.get('.result-block').text()).toContain('已提交')
    expect(page.get('.result-block').text()).toContain('预约 8 的评价已提交，评价编号 1062。')
    expect(page.get('.kv').text()).toContain('4 星')
    // 成功面板是单个 640px 卡片：列表为空时页面上的 .sheet 只有结果面板这一个，不再卡片套卡片。
    expect(page.findAll('.sheet')).toHaveLength(1)
    expect(page.find('.sheet .sheet').exists()).toBe(false)
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['再评价一条'])
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['reviews', '2'] })

    await page.findAll('button').find(button => button.text() === '再评价一条')!.trigger('click')
    await flushPromises()
    expect(page.get('form').attributes('aria-label')).toBe('提交评价')
    expect((page.get('#review-booking').element as HTMLInputElement).value).toBe('')
    expect((page.get('#review-comment-count').element as HTMLElement).textContent).toContain('0 / 1000')
  })

  it('提交成功后列表段保留：「查看已提交的评价」滚动到列表锚点，成功面板不退出', async () => {
    // jsdom 没有实现 scrollIntoView：记下原值、用替身收集调用，用完恢复原状。
    const originalScrollIntoView = Element.prototype.scrollIntoView
    const scrollIntoView = vi.fn()
    Element.prototype.scrollIntoView = scrollIntoView
    const { page } = await mountPage()
    await fill(page, '8', 4, '')
    await submit(page)
    expect(page.get('.result-block').text()).toContain('已提交')
    // 成功态下方的本人评价列表仍在渲染（未被卸载）。
    expect(page.findAll('.section-title').map(title => title.text())).toEqual(['提交评价', '已提交的评价'])
    expect(page.text()).toContain('还没有提交过评价')

    await page.findAll('button').find(button => button.text() === '查看已提交的评价')!.trigger('click')
    await flushPromises()
    expect(scrollIntoView).toHaveBeenCalledTimes(1)
    expect(page.get('.result-block').text()).toContain('已提交')
    expect(page.find('form[aria-label="提交评价"]').exists()).toBe(false)
    Element.prototype.scrollIntoView = originalScrollIntoView
  })

  it('422 的 fields 对上输入框时行内显示；404 / 403 在表单顶部显示后端说明', async () => {
    const createReview = vi.fn()
      .mockRejectedValueOnce(failure(422, '评分必须是 1 至 5 的整数', 'continue', ['rating']))
      .mockRejectedValueOnce(failure(422, '评价留言最多 1000 字', 'continue', ['comment']))
      .mockRejectedValueOnce(failure(404, '预约不存在或不可见'))
      .mockRejectedValueOnce(failure(403, '只有会员可以提交本人课程的评价'))
    const { page } = await mountPage({ createReview })
    await fill(page, '8', 4, '好')
    await submit(page)
    expect(page.get('#review-rating-error').text()).toBe('评分必须是 1 至 5 的整数')
    expect(page.find('.notice--err').exists()).toBe(false)

    await submit(page)
    expect(page.get('#review-comment-error').text()).toBe('评价留言最多 1000 字')

    await submit(page)
    expect(page.get('.notice--err').text()).toBe('预约不存在或不可见')

    await submit(page)
    expect(page.get('.notice--err').text()).toBe('只有会员可以提交本人课程的评价')
  })

  it('409 InvalidState 提示预约未完成；409 ConflictError 提示已评价并刷新列表', async () => {
    const createReview = vi.fn()
      .mockRejectedValueOnce(failure(409, '只有已完成的预约可以评价', 'continue', undefined, 'InvalidState'))
      .mockRejectedValueOnce(failure(409, '这条预约已有评价', 'continue', undefined, 'ConflictError'))
    const { page, queryClient } = await mountPage({ createReview })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await fill(page, '8', 4, '')
    await submit(page)
    expect(page.get('.notice--err').text()).toBe('只有已完成的预约可以评价')

    await submit(page)
    // 页面不透传后端消息「这条预约已有评价」，固定按「上次提交已成功」的结论提示。
    expect(page.get('.notice--err').text()).toBe('这条预约已经评价过了。')
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['reviews', '2'] })
  })

  it('503 verify 带 recordId：只发一次 POST，自动按编号 GET 核实，查到进成功面板', async () => {
    const createReview = vi.fn().mockRejectedValue(failure(503, '提交结果未知', 'verify', undefined, 'OutcomeUnknownError', '1062'))
    const getReview = vi.fn().mockResolvedValue(REVIEW)
    const { page } = await mountPage({ createReview, getReview })
    await fill(page, '8', 4, '')
    await submit(page)
    expect(createReview).toHaveBeenCalledTimes(1)
    expect(getReview).toHaveBeenCalledTimes(1)
    expect(getReview.mock.calls[0]![0]).toBe('1062')
    expect(page.get('.result-block').text()).toContain('已提交')
  })

  it('核实 404 停在待核实面板：「再查一次」是主按钮、「按原内容重试」重发同一请求体，重试成功进成功面板', async () => {
    const createReview = vi.fn()
      .mockRejectedValueOnce(failure(503, '提交结果未知', 'verify', undefined, 'OutcomeUnknownError', '1062'))
      .mockResolvedValueOnce(REVIEW)
    const getReview = vi.fn().mockRejectedValue(failure(404, '未找到'))
    const { page } = await mountPage({ createReview, getReview })
    await fill(page, '8', 4, '教练很专业')
    await submit(page)

    expect(page.get('.notice--warn').text()).toContain('评价结果待核实')
    expect(page.get('.notice--warn').text()).toContain('刚刚查询过')
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['再查一次'])
    expect(page.findAll('.btn-secondary').map(button => button.text())).toEqual(['按原内容重试'])
    // 清单上方一句衔接说明，与清单同条件渲染。
    expect(page.get('.result-block .pending-note').text()).toBe('以下是将要按原内容重新提交的内容。')
    // 面板显示将要重发的原内容：预约编号、评分、留言三项。
    const kv = page.get('.result-block .kv')
    expect(kv.text()).toContain('预约编号')
    expect(kv.text()).toContain('8')
    expect(kv.text()).toContain('4 星')
    expect(kv.text()).toContain('教练很专业')

    await page.findAll('button').find(button => button.text() === '按原内容重试')!.trigger('click')
    await flushPromises()
    expect(createReview).toHaveBeenCalledTimes(2)
    expect(createReview.mock.calls[1]![0]).toEqual(createReview.mock.calls[0]![0])
    expect(page.get('.result-block').text()).toContain('已提交')
  })

  it('503 verify 自动核实进行中：面板保持渲染并显示原内容，两个按钮禁用', async () => {
    const createReview = vi.fn().mockRejectedValue(failure(503, '提交结果未知', 'verify', undefined, 'OutcomeUnknownError', '1062'))
    const detail = deferred<ReviewView>()
    const getReview = vi.fn().mockReturnValue(detail.promise)
    const { page } = await mountPage({ createReview, getReview })
    await fill(page, '8', 4, '教练很专业')
    await submit(page)
    // 核实在途：面板渲染（不是可编辑的空表单），上次提交的原内容与两个动作都在。
    expect(page.get('.notice--warn').text()).toContain('评价结果待核实')
    expect(page.get('.result-block .kv').text()).toContain('教练很专业')
    expect(page.find('form[aria-label="提交评价"]').exists()).toBe(false)
    const buttons = page.findAll('.result-block .form__actions button')
    expect(buttons.map(button => button.text())).toEqual(['正在查询…', '按原内容重试'])
    expect(buttons.every(button => button.attributes('disabled') !== undefined)).toBe(true)

    detail.resolve(REVIEW)
    await flushPromises()
    expect(page.get('.result-block').text()).toContain('已提交')
  })

  it('待核实面板点「再查一次」：核实进行中面板不被空表单替换，原内容保留，查到后进成功面板', async () => {
    const createReview = vi.fn().mockRejectedValue(failure(503, '提交结果未知', 'verify', undefined, 'OutcomeUnknownError', '1062'))
    const first = deferred<ReviewView>()
    const second = deferred<ReviewView>()
    const getReview = vi.fn().mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    const { page } = await mountPage({ createReview, getReview })
    await fill(page, '8', 4, '教练很专业')
    await submit(page)
    // 自动核实 404：停在待核实面板。
    first.reject(failure(404, '评价不存在或不可见'))
    await flushPromises()
    expect(page.get('.notice--warn').text()).toContain('刚刚查询过')

    await page.findAll('button').find(button => button.text() === '再查一次')!.trigger('click')
    await flushPromises()
    // 核实在途：面板保持渲染，原内容不丢，主按钮显示进行中文案。
    expect(page.get('.result-block .kv').text()).toContain('教练很专业')
    expect(page.find('form[aria-label="提交评价"]').exists()).toBe(false)
    expect(page.findAll('.result-block .btn-primary').map(button => button.text())).toEqual(['正在查询…'])

    second.resolve(REVIEW)
    await flushPromises()
    expect(page.get('.result-block').text()).toContain('已提交')
  })

  it('面板「按原内容重试」被拒：留在面板显示原因、原内容可见；再次重发在途时原因仍显示，成功后清掉', async () => {
    const createReview = vi.fn()
      .mockRejectedValueOnce(failure(503, '提交结果未知', 'verify', undefined, 'OutcomeUnknownError', '1062'))
    const getReview = vi.fn().mockRejectedValue(failure(404, '评价不存在或不可见'))
    const { page } = await mountPage({ createReview, getReview })
    await fill(page, '8', 4, '教练很专业')
    await submit(page)
    expect(page.get('.notice--warn').text()).toContain('刚刚查询过')

    const resending = deferred<ReviewView>()
    createReview.mockReturnValue(resending.promise)
    await page.findAll('button').find(button => button.text() === '按原内容重试')!.trigger('click')
    await flushPromises()
    // 重发在途：面板保持渲染，按钮显示进行中文案。
    expect(page.get('.result-block .kv').text()).toContain('教练很专业')
    expect(page.findAll('.result-block .btn-secondary').map(button => button.text())).toEqual(['正在提交…'])

    resending.reject(failure(404, '预约不存在或不可见'))
    await flushPromises()
    // 被拒：留在面板显示后端原因，只读清单里的原内容仍可见，不换回空表单。
    expect(page.get('.notice--err').text()).toBe('预约不存在或不可见')
    expect(page.get('.result-block .kv').text()).toContain('教练很专业')
    expect(page.find('form[aria-label="提交评价"]').exists()).toBe(false)

    // 再次重发：在途期间上一次被拒的原因仍显示；这次成功确认后清掉并进成功面板。
    const confirmedSend = deferred<ReviewView>()
    createReview.mockReturnValue(confirmedSend.promise)
    await page.findAll('button').find(button => button.text() === '按原内容重试')!.trigger('click')
    await flushPromises()
    expect(page.get('.notice--err').text()).toBe('预约不存在或不可见')
    confirmedSend.resolve(REVIEW)
    await flushPromises()
    expect(page.find('.notice--err').exists()).toBe(false)
    expect(page.get('.result-block').text()).toContain('已提交')
  })

  it('网络错误（无 recordId）：待核实面板只有「按原内容重试」与说明；重试收到 409 已评价按成功处理', async () => {
    const createReview = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockRejectedValueOnce(failure(409, '这条预约已有评价', 'continue', undefined, 'ConflictError'))
    const { page, getReview } = await mountPage({ createReview })
    await fill(page, '8', 4, '')
    await submit(page)
    expect(getReview).not.toHaveBeenCalled()
    expect(page.get('.notice--warn').text()).toContain('暂时无法查询这次提交的结果')
    // 留言为空时原内容照常显示（占位「（无留言）」）。
    expect(page.get('.result-block .kv').text()).toContain('（无留言）')
    expect(page.findAll('.btn-primary')).toHaveLength(0)
    expect(page.findAll('.btn-secondary').map(button => button.text())).toEqual(['按原内容重试'])

    await page.findAll('button').find(button => button.text() === '按原内容重试')!.trigger('click')
    await flushPromises()
    // 重试的 409 用与页面固定文案不同的后端消息 mock，断言页面显示的仍是固定结论。
    expect(page.get('.notice--err').text()).toBe('这条预约已经评价过了。')
    // 面板发起的重发被拒：留在待核实面板（不换回表单），只读清单里的原内容仍可见。
    expect(page.get('.result-block .kv').text()).toContain('（无留言）')
    expect(page.find('form[aria-label="提交评价"]').exists()).toBe(false)
  })

  it('2xx 但响应体不是评价对象：按结果未知进入待核实面板', async () => {
    const createReview = vi.fn().mockResolvedValue(null)
    const getReview = vi.fn().mockRejectedValue(failure(404, '未找到'))
    const { page } = await mountPage({ createReview, getReview })
    await fill(page, '8', 4, '')
    await submit(page)
    expect(page.find('[aria-label="评价结果"]').exists()).toBe(false)
    expect(page.get('.notice--warn').text()).toContain('评价结果待核实')
  })

  it('提交在途离开页面：迟到的成功只失效列表缓存、无结果面板；迟到失败不报错', async () => {
    const pending = deferred<ReviewView>()
    const createReview = vi.fn().mockReturnValue(pending.promise)
    const { page, root, router, queryClient } = await mountPage({ createReview })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await fill(page, '8', 4, '')
    page.get('form[aria-label="提交评价"]').trigger('submit')
    await flushPromises()

    await router.push('/front/bookings')
    expect((page.vm as unknown as { $: { isUnmounted: boolean } }).$.isUnmounted).toBe(true)
    pending.resolve(REVIEW)
    await flushPromises()
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['reviews', '2'] })
    expect(root.find('[aria-label="评价结果"]').exists()).toBe(false)

    // 迟到的失败同样不提示：页面已卸载，DOM 里不出现错误或待核实面板。
    const failing = deferred<ReviewView>()
    const second = await mountPage({ createReview: vi.fn().mockReturnValue(failing.promise) })
    await fill(second.page, '8', 4, '')
    second.page.get('form[aria-label="提交评价"]').trigger('submit')
    await flushPromises()
    await second.router.push('/front/bookings')
    failing.reject(new TypeError('adapter crashed'))
    await flushPromises()
    expect(second.root.find('.notice--err').exists()).toBe(false)
    expect(second.root.find('.notice--warn').exists()).toBe(false)
  })

  it('提交失败回到表单时保留已填内容，输入不再只读', async () => {
    const createReview = vi.fn().mockRejectedValue(failure(404, '预约不存在或不可见'))
    const { page } = await mountPage({ createReview })
    await fill(page, '8', 4, '教练很专业')
    await submit(page)
    expect(page.get('.notice--err').text()).toBe('预约不存在或不可见')
    expect((page.get('#review-booking').element as HTMLInputElement).value).toBe('8')
    expect((page.get('#review-comment').element as HTMLTextAreaElement).value).toBe('教练很专业')
    expect(page.get('#review-booking').attributes('readonly')).toBeUndefined()
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['提交评价'])
  })
})
