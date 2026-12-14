import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createPinia } from 'pinia'
import SalesDeskPage from '../../src/features/sales/pages/SalesDeskPage.vue'
import MemberPicker from '../../src/shared/components/MemberPicker.vue'
import { appContextKey } from '../../src/app/context'
import { pendingSpecs } from '../../src/app/pendingOperations'
import { createPendingCommandsStore, pendingKey, type PendingCommand, type PendingCommandsStore } from '../../src/shared/pendingCommands'
import { memberApiKey, type MemberApi, type MemberView } from '../../src/features/members/api'
import { salesApiKey, type SalesApi } from '../../src/features/sales/api'
import type {
  GymCardProduct, GymCardSaleResult, LessonPackageProduct, LessonPackageSaleResult,
} from '../../src/features/sales/types'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor, Page } from '../../src/shared/api/types'

// jsdom 没有实现 <dialog> 的 showModal / close：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件，和浏览器一致。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
})

const CREATED = '2026-11-30T12:00:00Z'
const RECEPTIONIST: Actor = { accountId: '3', role: 'receptionist', memberId: null, coachId: null }
const MEMBER_VIEW: MemberView = { id: '1062', name: '顾清言', phone: '13800000001', status: 'active', archivedAt: null, createdAt: CREATED, updatedAt: CREATED }
const REQUEST_ID = '550e8400-e29b-41d4-a716-446655440000'
const STORED_CARD: PendingCommand = {
  requestId: REQUEST_ID, operation: 'sell_gym_card',
  input: { memberId: '1062', gymCardProductId: '201', method: 'cash' }, savedAt: '2026-12-10T06:32:00.000Z',
}

const CARD_PRODUCTS: Page<GymCardProduct> = {
  page: 1, pageSize: 100, total: 2,
  items: [
    { kind: 'duration', id: '201', name: '季卡', price: '1500.00', validDays: 90, startPolicy: 'immediate', isSaleEnabled: true, isGiftEnabled: false, createdAt: CREATED, updatedAt: CREATED },
    { kind: 'visit', id: '202', name: '30 次卡', price: '900.00', totalEntries: 30, isSaleEnabled: true, createdAt: CREATED, updatedAt: CREATED },
  ],
}

const LESSON_PRODUCTS: Page<LessonPackageProduct> = {
  page: 1, pageSize: 100, total: 2,
  items: [
    { id: '301', name: '12 节私教课包', price: '2400.00', lessonCredits: 12, validDays: 180, isSaleEnabled: true, createdAt: CREATED, updatedAt: CREATED },
    { id: '302', name: '长期私教课包', price: '4800.00', lessonCredits: 30, validDays: null, isSaleEnabled: true, createdAt: CREATED, updatedAt: CREATED },
  ],
}

const CARD_RESULT: GymCardSaleResult = {
  order: { id: '5001', memberId: '1062', kind: 'gym_card', totalAmount: '1500.00', soldAt: '2026-12-10T04:00:00Z', operatorId: '3' },
  item: { id: '6001', saleOrderId: '5001', kind: 'gym_card', productId: '201', productName: '季卡', quantity: 1, unitPrice: '1500.00', lineAmount: '1500.00' },
  payment: { id: '7001', saleOrderId: '5001', memberId: '1062', amount: '1500.00', method: 'cash', paidAt: '2026-12-10T04:00:00Z', operatorId: '3' },
  card: {
    kind: 'duration', id: '8001', memberId: '1062', productId: '201', name: '季卡',
    origin: { originKind: 'purchase', saleOrderId: '5001', saleItemId: '6001' },
    status: 'active', validDays: 90, startPolicy: 'immediate',
    validFrom: '2026-12-10', validUntil: '2027-03-09', createdAt: CREATED, updatedAt: CREATED,
  },
}

const PACKAGE_RESULT: LessonPackageSaleResult = {
  order: { id: '5002', memberId: '1062', kind: 'lesson_package', totalAmount: '2400.00', soldAt: '2026-12-10T04:00:00Z', operatorId: '3' },
  item: { id: '6002', saleOrderId: '5002', kind: 'lesson_package', productId: '301', productName: '12 节私教课包', quantity: 1, unitPrice: '2400.00', lineAmount: '2400.00' },
  payment: { id: '7002', saleOrderId: '5002', memberId: '1062', amount: '2400.00', method: 'transfer', paidAt: '2026-12-10T04:00:00Z', operatorId: '3' },
  package: {
    id: '8101', memberId: '1062', productId: '301', saleOrderId: '5002', saleItemId: '6002',
    name: '12 节私教课包', totalLessons: 12, remainingLessons: 12, reservedLessons: 0,
    validFrom: '2026-12-10', validUntil: '2027-06-08', status: 'active', createdAt: CREATED, updatedAt: CREATED,
  },
  giftGrants: [
    { id: '9101', memberId: '1062', triggerSaleOrderId: '5002', triggerSaleItemId: '6002', giftRuleId: '401', sequence: 1, gymCardId: '8201', grantedAt: CREATED },
    { id: '9102', memberId: '1062', triggerSaleOrderId: '5002', triggerSaleItemId: '6002', giftRuleId: '401', sequence: 2, gymCardId: '8202', grantedAt: CREATED },
  ],
  giftedCards: [
    {
      kind: 'duration', id: '8201', memberId: '1062', productId: '203', name: '赠周卡',
      origin: { originKind: 'gift', giftGrantId: '9101', triggerSaleOrderId: '5002', triggerSaleItemId: '6002', giftRuleId: '401' },
      status: 'active', validDays: 7, startPolicy: 'immediate', validFrom: '2026-12-10', validUntil: '2026-12-16', createdAt: CREATED, updatedAt: CREATED,
    },
    {
      kind: 'duration', id: '8202', memberId: '1062', productId: '203', name: '赠周卡',
      origin: { originKind: 'gift', giftGrantId: '9102', triggerSaleOrderId: '5002', triggerSaleItemId: '6002', giftRuleId: '401' },
      status: 'active', validDays: 7, startPolicy: 'immediate', validFrom: '2026-12-11', validUntil: '2026-12-17', createdAt: CREATED, updatedAt: CREATED,
    },
  ],
}

function failure(status: number | null, message: string, action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType: 'HttpError', requestId: null, recordId: null, fields: undefined }, status)
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (error: unknown) => void
  const promise = new Promise<T>((done, fail) => { resolve = done; reject = fail })
  return { promise, resolve, reject }
}

interface Harness {
  root: VueWrapper
  page: VueWrapper
  router: ReturnType<typeof createRouter>
  api: Record<string, ReturnType<typeof vi.fn>>
  memberApi: Record<string, ReturnType<typeof vi.fn>>
  pendingCommands: PendingCommandsStore
  queryClient: QueryClient
}

interface MountOptions {
  seed?: PendingCommand[]
  sales?: Partial<Record<keyof SalesApi, ReturnType<typeof vi.fn>>>
  /** 默认用 jsdom 的 sessionStorage；要模拟存储写入失败时换成自己的实现。 */
  storage?: Storage
}

/** 只实现 Storage 接口，setItem 可以按需抛错。 */
function throwingStorage(): Storage {
  const map = new Map<string, string>()
  return {
    get length() { return map.size },
    key: index => [...map.keys()][index] ?? null,
    getItem: key => map.get(key) ?? null,
    setItem: () => { throw new DOMException('QuotaExceededError') },
    removeItem: key => { map.delete(key) },
    clear: () => { map.clear() },
  }
}

/** 挂载办理页：产品候选与销售接口都换成模拟，页面经 RouterView 渲染（路由守卫才挂得上）。 */
async function mountDesk(options: MountOptions = {}): Promise<Harness> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/front/sales', component: SalesDeskPage },
      { path: '/front/orders', component: { template: '<div>订单查询</div>' } },
    ],
  })
  router.push('/front/sales')
  await router.isReady()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const storage = options.storage ?? sessionStorage
  for (const record of options.seed ?? []) {
    storage.setItem(pendingKey(RECEPTIONIST.accountId, record), JSON.stringify(record))
  }
  const pendingCommands = createPendingCommandsStore({ storage, specs: pendingSpecs })(createPinia())
  const api = {
    listSaleOrders: vi.fn(),
    getSaleOrder: vi.fn(),
    sellGymCard: vi.fn().mockResolvedValue(CARD_RESULT),
    sellLessonPackage: vi.fn().mockResolvedValue(PACKAGE_RESULT),
    verifyGymCardSale: vi.fn().mockResolvedValue(CARD_RESULT),
    verifyLessonPackageSale: vi.fn().mockResolvedValue(PACKAGE_RESULT),
    listGymCardProducts: vi.fn().mockResolvedValue(CARD_PRODUCTS),
    listLessonPackageProducts: vi.fn().mockResolvedValue(LESSON_PRODUCTS),
    ...options.sales,
  }
  const memberApi = {
    listMembers: vi.fn().mockResolvedValue({ items: [MEMBER_VIEW], total: 1, page: 1, pageSize: 10 }),
    getMember: vi.fn().mockResolvedValue(MEMBER_VIEW),
  }
  const wrapper = mount({ template: '<RouterView />' }, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [salesApiKey as symbol]: api as unknown as SalesApi,
        [memberApiKey as symbol]: memberApi as unknown as MemberApi,
        [appContextKey as symbol]: {
          auth: reactive({ actor: RECEPTIONIST }), fatalMessage: ref<string | null>(null), pendingCommands, pendingSpecs,
        },
      },
    },
  })
  await flushPromises()
  return {
    root: wrapper, page: wrapper.findComponent(SalesDeskPage), router,
    api, memberApi, pendingCommands, queryClient,
  }
}

function storedKeys(): string[] {
  return Array.from({ length: sessionStorage.length }, (_, index) => sessionStorage.key(index) ?? '')
}

/** 第 1 步：在共用选择器里输入编号并提交。 */
async function pickMember(page: VueWrapper, id = '1062'): Promise<void> {
  const picker = page.findComponent(MemberPicker)
  await picker.find('#picker-member-id').setValue(id)
  await picker.find('form').trigger('submit')
  await flushPromises()
}

/** 第 2 步：单选候选产品；第 3 步：付款方式默认选现金。 */
async function chooseProduct(page: VueWrapper, index = 0): Promise<void> {
  await page.findAll('input[name="sales-product"]')[index]!.setValue(true)
}

async function chooseMethod(page: VueWrapper, label = '现金'): Promise<void> {
  const buttons = page.findAll('[aria-label="付款方式"] button')
  await buttons.find(button => button.text() === label)!.trigger('click')
}

/** 选齐三项后点「确认销售」，再在确认对话框里点「确认」。 */
async function confirmSale(page: VueWrapper): Promise<void> {
  await page.get('.sales-submit').trigger('click')
  await flushPromises()
  const dialog = page.get('dialog')
  await dialog.findAll('button').find(button => button.text() === '确认')!.trigger('click')
  await flushPromises()
}

/** 选齐会员、第一个候选产品与现金付款。 */
async function fillForm(page: VueWrapper): Promise<void> {
  await pickMember(page)
  await chooseProduct(page)
  await chooseMethod(page)
}

const noticeText = (page: VueWrapper) => page.get('.notice').text()

beforeEach(() => sessionStorage.clear())

describe('销售办理页（模拟响应）', () => {
  it('空闲：未选会员只见第 1 步与「选择会员」主按钮；选齐三项前不出现确认按钮，分段切换候选列表', async () => {
    const { page, api } = await mountDesk()
    expect(page.get('.sales-form').attributes('aria-label')).toBe('销售办理')
    expect(page.findComponent(MemberPicker).exists()).toBe(true)
    // 只有第 1 步：产品分段与确认按钮都不在（第 1 步自己的提交按钮在选择器里）。
    expect(page.find('[aria-label="产品种类"]').exists()).toBe(false)
    expect(page.find('.sales-submit').exists()).toBe(false)
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['选择会员'])
    // 辅列的所选摘要还是未选。
    expect(page.get('.sales-box').text()).toContain('未选择')

    await pickMember(page)
    expect(page.findComponent(MemberPicker).exists()).toBe(false)
    expect(page.get('.sales-member__line').text()).toContain('顾清言')
    expect(page.get('.sales-member__line').text()).toContain('1062')
    // 候选产品加载后出现单选列表与条款摘要；没选产品前没有第 3 步。
    expect(page.findAll('input[name="sales-product"]')).toHaveLength(2)
    expect(page.get('.sales-products__item').text()).toContain('90 天 · 立即生效')
    expect(page.find('[aria-label="付款方式"]').exists()).toBe(false)
    expect(page.find('button[type="submit"]').exists()).toBe(false)

    // 分段切换到私教课包：候选换来源，条款含长期课包的「长期」。
    await page.findAll('[aria-label="产品种类"] button').find(button => button.text() === '私教课包')!.trigger('click')
    await flushPromises()
    expect(api.listLessonPackageProducts).toHaveBeenCalledTimes(1)
    expect(page.findAll('input[name="sales-product"]')).toHaveLength(2)
    expect(page.get('.sales-products__item').text()).toContain('12 节 · 有效期 180 天')
    expect(page.findAll('.sales-products__item')[1]!.text()).toContain('30 节 · 长期')
    // 切回健身房卡后旧选择已清，仍不能确认。
    await page.findAll('[aria-label="产品种类"] button').find(button => button.text() === '健身房卡')!.trigger('click')
    await flushPromises()
    expect(page.find('.sales-submit').exists()).toBe(false)

    await chooseProduct(page)
    await chooseMethod(page)
    expect(page.get('.sales-submit').text()).toBe('确认销售')
    expect(page.get('.sales-amount').text()).toContain('1500.00 元')
  })

  it('提交时序：POST 发出时记录已写入存储且键里带这次编号；确认对话框摘要列出会员、产品、合计与付款方式', async () => {
    const pending = deferred<GymCardSaleResult>()
    const sellGymCard = vi.fn(async (_input: unknown, requestId: string) => {
      expect(storedKeys()).toEqual([`gym.pending.3.sell_gym_card.${requestId}`])
      return pending.promise
    })
    const { page } = await mountDesk({ sales: { sellGymCard } })
    await fillForm(page)
    // 点「确认销售」先出确认对话框：页面主按钮降为次按钮，任一时刻可见的主按钮只有一个。
    await page.get('.sales-submit').trigger('click')
    await flushPromises()
    const dialog = page.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('确认销售？')
    expect(dialog.get('.dialog__message').text()).toContain('顾清言')
    expect(dialog.get('.dialog__message').text()).toContain('季卡（90 天 · 立即生效）')
    expect(dialog.get('.dialog__message').text()).toContain('合计 1500.00 元')
    expect(dialog.get('.dialog__message').text()).toContain('付款方式：现金')
    expect(page.findAll('.btn-primary')).toHaveLength(1)
    // 对话框里点「确认」才发 POST。
    expect(sellGymCard).not.toHaveBeenCalled()
    await dialog.findAll('button').find(button => button.text() === '确认')!.trigger('click')
    await flushPromises()
    expect(sellGymCard).toHaveBeenCalledTimes(1)
    expect(sellGymCard.mock.calls[0]![0]).toEqual({ memberId: '1062', gymCardProductId: '201', method: 'cash' })
  })

  it('提交成功：进结果面板，原样显示服务端算出的订单、付款与生效期，清除记录并失效六组缓存键', async () => {
    const { page, queryClient } = await mountDesk()
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await fillForm(page)
    await confirmSale(page)
    expect(page.find('form.sales-form').exists()).toBe(false)
    const panelText = page.get('.sale-result').text()
    expect(panelText).toContain('健身房卡已售出')
    expect(panelText).toContain('5001')
    expect(panelText).toContain('1500.00')
    expect(panelText).toContain('2026-12-10 至 2027-03-09')
    expect(panelText).toContain('立即生效')
    expect(panelText).toContain('现金')
    expect(page.get('a.btn-primary').attributes('href')).toBe('/front/orders/5001')
    expect(storedKeys()).toEqual([])
    // invalidateQueries 的过滤条件允许传函数形态（惰性求值）：按两种形态分别取出 queryKey。
    const invalidated = invalidate.mock.calls.map(([filters]) => {
      const applied = typeof filters === 'function' ? filters() : filters
      return applied!.queryKey
    })
    for (const key of [['saleOrders', '3'], ['saleOrder', '3'], ['gym-cards', '3'], ['lesson-packages', '3'], ['gym-membership', '3'], ['member', '3']]) {
      expect(invalidated).toContainEqual(key)
    }

    // 再办一笔：回到空表单，第 1 步重新选会员。
    await page.findAll('button').find(button => button.text() === '再办一笔')!.trigger('click')
    await flushPromises()
    expect(page.findComponent(MemberPicker).exists()).toBe(true)
    expect(page.find('.sale-result').exists()).toBe(false)
  })

  it('售课包：结果面板列出课包条款与两张赠卡各自的生效期', async () => {
    const { page } = await mountDesk()
    await pickMember(page)
    await page.findAll('[aria-label="产品种类"] button').find(button => button.text() === '私教课包')!.trigger('click')
    await flushPromises()
    await chooseProduct(page)
    await chooseMethod(page, '转账')
    await confirmSale(page)
    const panelText = page.get('.sale-result').text()
    expect(panelText).toContain('私教课包已售出')
    expect(panelText).toContain('12 节私教课包')
    expect(panelText).toContain('2027-06-08')
    expect(panelText).toContain('自 2026-12-10 起')
    expect(panelText).toContain('转账')
    const gifts = page.findAll('.gift-list li')
    expect(gifts).toHaveLength(2)
    expect(gifts[0]!.text()).toContain('2026-12-10 至 2026-12-16')
    expect(gifts[1]!.text()).toContain('2026-12-11 至 2026-12-17')
  })

  it('503 结果未知：记录保留，自动按同一编号 GET 核实；404 进未确认态，再核实 200 进结果面板并清记录', async () => {
    const sellGymCard = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify'))
    const verifyGymCardSale = vi.fn()
      .mockRejectedValueOnce(failure(404, '未找到'))
      .mockResolvedValueOnce(CARD_RESULT)
    const { page } = await mountDesk({ sales: { sellGymCard, verifyGymCardSale } })
    await fillForm(page)
    await confirmSale(page)
    expect(sellGymCard).toHaveBeenCalledTimes(1)
    expect(verifyGymCardSale).toHaveBeenCalledTimes(1)
    expect(verifyGymCardSale.mock.calls[0]![0]).toBe(sellGymCard.mock.calls[0]![1])
    // 未确认态：待核实面板、冻结摘要与三个按钮，记录保留。
    expect(page.find('.sale-pending').exists()).toBe(true)
    expect(page.get('.notice--warn').text()).toContain('销售结果待核实')
    expect(noticeText(page)).toContain('还没有查到这次提交的结果')
    const summary = page.get('.sale-summary').text()
    expect(summary).toContain('1062')
    expect(summary).toContain('201')
    expect(summary).toContain('现金')
    expect(summary).toContain(sellGymCard.mock.calls[0]![1] as string)
    expect(page.findAll('.btn-primary').map(button => button.text())).toEqual(['查询销售结果'])
    expect(storedKeys()).toEqual([`gym.pending.3.sell_gym_card.${sellGymCard.mock.calls[0]![1]}`])

    // 再点「查询销售结果」：查到后进结果面板，记录清除。
    await page.findAll('button').find(button => button.text() === '查询销售结果')!.trigger('click')
    await flushPromises()
    expect(verifyGymCardSale).toHaveBeenCalledTimes(2)
    expect(page.get('.sale-result').text()).toContain('健身房卡已售出')
    expect(storedKeys()).toEqual([])
  })

  it('核实查询自身失败（网络错误或带 action 的 503）：记录保留、面板提示暂时无法查询，稍后再查成功照常进结果面板', async () => {
    const sellGymCard = vi.fn().mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
    const verifyGymCardSale = vi.fn()
      .mockRejectedValueOnce(new TypeError('adapter crashed'))
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockResolvedValueOnce(CARD_RESULT)
    const { page } = await mountDesk({ sales: { sellGymCard, verifyGymCardSale } })
    await fillForm(page)
    await confirmSale(page)
    expect(noticeText(page)).toContain('暂时无法查询，请稍后再查')
    expect(page.find('.sale-pending').exists()).toBe(true)
    expect(storedKeys()).toHaveLength(1)

    // 带 action 的 503 同样按暂时无法查询处理：不新建、不改写待核实记录。
    await page.findAll('button').find(button => button.text() === '查询销售结果')!.trigger('click')
    await flushPromises()
    expect(noticeText(page)).toContain('暂时无法查询，请稍后再查')
    expect(storedKeys()).toHaveLength(1)

    // 稍后再查成功：照常进结果面板。
    await page.findAll('button').find(button => button.text() === '查询销售结果')!.trigger('click')
    await flushPromises()
    expect(page.get('.sale-result').text()).toContain('健身房卡已售出')
    expect(storedKeys()).toEqual([])
  })

  it('未确认态点「按原内容重试」：用同一编号与同一载荷重发，成功进结果面板并清记录', async () => {
    const sellGymCard = vi.fn()
      .mockRejectedValueOnce(failure(503, '服务暂时不可用', 'verify'))
      .mockResolvedValueOnce(CARD_RESULT)
    const verifyGymCardSale = vi.fn().mockRejectedValue(failure(404, '未找到'))
    const { page } = await mountDesk({ sales: { sellGymCard, verifyGymCardSale } })
    await fillForm(page)
    await confirmSale(page)
    const first = sellGymCard.mock.calls[0]!
    expect(noticeText(page)).toContain('还没有查到这次提交的结果')

    await page.findAll('button').find(button => button.text() === '按原内容重试')!.trigger('click')
    await flushPromises()
    expect(sellGymCard).toHaveBeenCalledTimes(2)
    expect(sellGymCard.mock.calls[1]).toEqual(first)
    expect(page.get('.sale-result').text()).toContain('健身房卡已售出')
    expect(storedKeys()).toEqual([])
  })

  it('核实 409：清除记录回表单并提示请求编号已被其他操作占用；核实 2xx 形状不符按损坏记录清除并回表单', async () => {
    const first = await mountDesk({
      seed: [STORED_CARD],
      sales: { verifyGymCardSale: vi.fn().mockRejectedValue(failure(409, '请求编号已被其他操作使用')) },
    })
    expect(first.api.verifyGymCardSale).toHaveBeenCalledWith(REQUEST_ID)
    expect(noticeText(first.page)).toBe('请求编号已被其他操作使用，请重新提交。')
    expect(first.page.find('.sale-pending').exists()).toBe(false)
    expect(storedKeys()).toEqual([])

    sessionStorage.clear()
    const second = await mountDesk({
      seed: [STORED_CARD],
      sales: { verifyGymCardSale: vi.fn().mockResolvedValue({ order: CARD_RESULT.order }) },
    })
    expect(second.page.find('.sale-result').exists()).toBe(false)
    expect(second.page.find('.sale-pending').exists()).toBe(false)
    expect(noticeText(second.page)).toContain('这条待核实记录已清除')
    expect(storedKeys()).toEqual([])
  })

  it('提交被拒（422 / 403 / 404 / 409）：显示后端原句、清除记录、表单保留已选内容', async () => {
    for (const error of [
      failure(422, '请求字段格式不正确'),
      failure(403, '当前账号无法办理销售'),
      failure(404, '会员不存在'),
      failure(409, '该产品已停售'),
    ]) {
      sessionStorage.clear()
      const { page } = await mountDesk({ sales: { sellGymCard: vi.fn().mockRejectedValue(error) } })
      await fillForm(page)
      await confirmSale(page)
      expect(noticeText(page)).toBe(error.payload.message)
      expect(page.find('.sale-pending').exists()).toBe(false)
      expect(storedKeys()).toEqual([])
      // 表单保留：会员摘要、产品选择与付款方式还在，主按钮还是「确认销售」。
      expect(page.get('.sales-member__line').text()).toContain('顾清言')
      expect((page.find('input[name="sales-product"]').element as HTMLInputElement).checked).toBe(true)
      expect(page.get('.sales-submit').text()).toBe('确认销售')
    }
  })

  it('提交在途换会员：迟到的成功只做账号级收尾（清记录、失效缓存），不写结果面板，表单留在第 1 步', async () => {
    const pending = deferred<GymCardSaleResult>()
    const { page, queryClient } = await mountDesk({ sales: { sellGymCard: vi.fn().mockReturnValue(pending.promise) } })
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    await fillForm(page)
    await confirmSale(page)
    expect(page.get('.sales-submit').text()).toBe('正在销售…')

    await page.findAll('button').find(button => button.text() === '更换会员')!.trigger('click')
    await flushPromises()
    pending.resolve(CARD_RESULT)
    await flushPromises()
    // 账号级收尾照常：记录清除、缓存失效。
    expect(storedKeys()).toEqual([])
    expect(invalidate).toHaveBeenCalled()
    // 展示不写：没有结果面板，回到第 1 步重新选会员。
    expect(page.find('.sale-result').exists()).toBe(false)
    expect(page.findComponent(MemberPicker).exists()).toBe(true)
  })

  it('提交在途离开页面：请求在卸载后成功时记录保留，重新进入收养并自动核实（只 GET，不重发 POST）', async () => {
    const pending = deferred<GymCardSaleResult>()
    const sellGymCard = vi.fn().mockReturnValue(pending.promise)
    const verifyGymCardSale = vi.fn().mockResolvedValue(CARD_RESULT)
    const { root, page, router } = await mountDesk({ sales: { sellGymCard, verifyGymCardSale } })
    await fillForm(page)
    await confirmSale(page)
    const requestId = sellGymCard.mock.calls[0]![1] as string

    // 提交中直接离开（不弹离开确认）。
    await router.push('/front/orders')
    expect(router.currentRoute.value.path).toBe('/front/orders')
    pending.resolve(CARD_RESULT)
    await flushPromises()
    expect(storedKeys()).toEqual([`gym.pending.3.sell_gym_card.${requestId}`])

    // 重新进入：新实例收养记录并自动核实一次，查到后进结果面板，不再发第二次 POST。
    await router.push('/front/sales')
    await flushPromises()
    const again = root.findComponent(SalesDeskPage)
    expect(verifyGymCardSale).toHaveBeenCalledWith(requestId)
    expect(again.get('.sale-result').text()).toContain('健身房卡已售出')
    expect(sellGymCard).toHaveBeenCalledTimes(1)
    expect(storedKeys()).toEqual([])
  })

  it('503 服务不可用（exit）与非 ApiError 异常：停在待核实面板，记录保留且不自动核实', async () => {
    const exit = await mountDesk({ sales: { sellGymCard: vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'exit')) } })
    await fillForm(exit.page)
    await confirmSale(exit.page)
    expect(exit.api.verifyGymCardSale).not.toHaveBeenCalled()
    expect(exit.page.find('.sale-pending').exists()).toBe(true)
    expect(storedKeys()).toHaveLength(1)

    sessionStorage.clear()
    const crashed = await mountDesk({ sales: { sellGymCard: vi.fn().mockRejectedValue(new TypeError('adapter crashed')) } })
    await fillForm(crashed.page)
    await confirmSale(crashed.page)
    expect(crashed.api.verifyGymCardSale).not.toHaveBeenCalled()
    expect(crashed.page.find('.sale-pending').exists()).toBe(true)
    expect(storedKeys()).toHaveLength(1)
  })

  it('待核实面板的「不再等待」：清除记录回表单，可重新开始新的一笔', async () => {
    const sellGymCard = vi.fn().mockRejectedValue(failure(503, '服务暂时不可用', 'verify'))
    const verifyGymCardSale = vi.fn().mockRejectedValue(failure(404, '未找到'))
    const { page } = await mountDesk({ sales: { sellGymCard, verifyGymCardSale } })
    await fillForm(page)
    await confirmSale(page)
    expect(noticeText(page)).toContain('还没有查到这次提交的结果')

    await page.findAll('button').find(button => button.text() === '不再等待')!.trigger('click')
    await flushPromises()
    expect(page.find('.sale-pending').exists()).toBe(false)
    expect(storedKeys()).toEqual([])
    // 回到表单，已选内容保留，主按钮回到「确认销售」。
    expect(page.get('.sales-member__line').text()).toContain('顾清言')
    expect(page.get('.sales-submit').text()).toBe('确认销售')
  })

  it('候选产品读取失败：显示可重试的错误态，重试后恢复；没有可售产品时显示空态且进不了确认', async () => {
    const listGymCardProducts = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(CARD_PRODUCTS)
    const { page, api } = await mountDesk({ sales: { listGymCardProducts } })
    await pickMember(page)
    expect(page.get('.state-err').text()).toContain('候选产品加载失败')
    expect(page.find('.sales-submit').exists()).toBe(false)

    await page.findAll('button').find(button => button.text() === '重试')!.trigger('click')
    await flushPromises()
    expect(api.listGymCardProducts).toHaveBeenCalledTimes(2)
    expect(page.findAll('input[name="sales-product"]')).toHaveLength(2)

    sessionStorage.clear()
    const empty = await mountDesk({ sales: { listGymCardProducts: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 100 }) } })
    await pickMember(empty.page)
    expect(empty.page.get('.state--empty').text()).toContain('没有可售产品')
    expect(empty.page.find('input[name="sales-product"]').exists()).toBe(false)
    expect(empty.page.find('.sales-submit').exists()).toBe(false)
  })

  it('离开确认：有未提交内容时先询问，继续办理留在页面、放弃后离开；提交中与待核实阶段直接离开', async () => {
    const { page, router } = await mountDesk()
    await pickMember(page)
    const staying = router.push('/front/orders')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/front/sales')
    const dialog = page.get('dialog')
    expect(dialog.get('.dialog__title').text()).toBe('放弃已填写的内容？')
    await dialog.findAll('button').find(button => button.text() === '继续办理')!.trigger('click')
    await staying
    expect(router.currentRoute.value.path).toBe('/front/sales')
    expect(page.find('dialog').exists()).toBe(false)
    expect(page.get('.sales-member__line').text()).toContain('顾清言')

    const leaving = router.push('/front/orders')
    await flushPromises()
    await page.get('dialog').findAll('button').find(button => button.text() === '放弃')!.trigger('click')
    await leaving
    expect(router.currentRoute.value.path).toBe('/front/orders')
    expect(storedKeys()).toEqual([])

    // 提交中直接离开（命令已写入记录，不需要确认）。
    sessionStorage.clear()
    const submitting = await mountDesk({ sales: { sellGymCard: vi.fn().mockReturnValue(deferred<GymCardSaleResult>().promise) } })
    await fillForm(submitting.page)
    await confirmSale(submitting.page)
    await submitting.router.push('/front/orders')
    expect(submitting.router.currentRoute.value.path).toBe('/front/orders')
    expect(submitting.page.find('dialog').exists()).toBe(false)
    expect(storedKeys()).toHaveLength(1)

    // 待核实阶段（有记录、面板打开）直接离开，记录保留给下次进入。
    sessionStorage.clear()
    const waiting = await mountDesk({
      seed: [STORED_CARD],
      sales: { verifyGymCardSale: vi.fn().mockRejectedValue(failure(404, '未找到')) },
    })
    await waiting.router.push('/front/orders')
    expect(waiting.router.currentRoute.value.path).toBe('/front/orders')
    expect(waiting.page.find('dialog').exists()).toBe(false)
    expect(storedKeys()).toEqual([pendingKey('3', STORED_CARD)])
  })

  it('浏览器存储不可用：提示恢复存储，不生成记录也不发请求，表单照常可编辑', async () => {
    const storage = throwingStorage()
    const sellGymCard = vi.fn()
    const { page } = await mountDesk({ storage, sales: { sellGymCard } })
    await fillForm(page)
    await confirmSale(page)
    expect(noticeText(page)).toContain('浏览器存储不可用')
    expect(sellGymCard).not.toHaveBeenCalled()
    expect(storage.length).toBe(0)
    expect(storedKeys()).toHaveLength(0)
    // 表单保留：会员、所选产品与付款方式不变，仍可再点「确认销售」。
    expect(page.get('.sales-member__line').text()).toContain('顾清言')
    expect((page.find('input[name="sales-product"]').element as HTMLInputElement).checked).toBe(true)
    expect(page.findAll('[aria-label="付款方式"] button').find(button => button.text() === '现金')!.attributes('aria-pressed')).toBe('true')
    expect(page.get('.sales-submit').text()).toBe('确认销售')
  })

  it('提交返回 401：登录失效交给全局处理，停在待核实面板，记录保留且不自动核实、不重发', async () => {
    const sellGymCard = vi.fn().mockRejectedValue(failure(401, '登录已失效', 'login'))
    const { page, api } = await mountDesk({ sales: { sellGymCard } })
    await fillForm(page)
    await confirmSale(page)
    expect(sellGymCard).toHaveBeenCalledTimes(1)
    expect(api.verifyGymCardSale).not.toHaveBeenCalled()
    expect(page.get('.notice--warn').text()).toContain('销售结果待核实')
    expect(page.find('.sale-pending').exists()).toBe(true)
    expect(storedKeys()).toHaveLength(1)
  })
})
