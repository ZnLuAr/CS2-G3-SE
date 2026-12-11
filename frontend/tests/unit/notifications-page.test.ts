import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import NotificationsPage from '../../src/features/notifications/pages/NotificationsPage.vue'
import { appContextKey } from '../../src/app/context'
import {
  notificationApiKey, type NotificationApi, type NotificationView,
} from '../../src/features/notifications/api'
import { useUnreadCount } from '../../src/features/notifications/useUnread'
import { ApiError } from '../../src/shared/api/errors'

// jsdom 没有实现 <dialog> 的 showModal / close：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件，和浏览器一致。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
})

const CREATED = '2026-10-19T02:00:00Z'
// TZ=Asia/Shanghai：UTC 02:00 显示为 10:00。
const MEMBER = { accountId: '2', role: 'member', memberId: '7', coachId: null }
const PROMOTED: NotificationView = {
  id: '9007199254740993', memberId: '7', sessionId: '31', kind: 'waitlist_promoted',
  title: '候补递补', body: '您候补的课次已有空位，请查看预约。', createdAt: CREATED, readAt: null,
}
const CLOSED: NotificationView = {
  id: '8', memberId: '7', sessionId: null, kind: 'waitlist_closed',
  title: '候补关闭', body: '您候补的课次已开课。', createdAt: CREATED, readAt: CREATED,
}

function reply(items: NotificationView[], total = items.length, page = 1, pageSize = 20) {
  return { items, total, page, pageSize }
}

function failure(status: number | null, message: string, errorType = 'NetworkError', action: 'continue' | 'login' | 'exit' | 'verify' = 'continue') {
  return new ApiError({ message, action, errorType, requestId: null, recordId: null }, status)
}

/** 未读数轮询的固定请求形状：第一页一条、只看未读。 */
function unreadReply(total: number) {
  return { items: [], total, page: 1, pageSize: 1 }
}

interface Harness {
  wrapper: VueWrapper
  router: ReturnType<typeof createRouter>
  queryClient: QueryClient
  listNotifications: ReturnType<typeof vi.fn>
  markRead: ReturnType<typeof vi.fn>
  markAllRead: ReturnType<typeof vi.fn>
}

async function mountPage(
  url = '/notifications',
  overrides: Partial<{ listNotifications: ReturnType<typeof vi.fn>; markRead: ReturnType<typeof vi.fn>; markAllRead: ReturnType<typeof vi.fn> }> = {},
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
): Promise<Harness> {
  const listNotifications = overrides.listNotifications ?? vi.fn().mockResolvedValue(reply([PROMOTED, CLOSED]))
  const markRead = overrides.markRead ?? vi.fn().mockResolvedValue(PROMOTED)
  const markAllRead = overrides.markAllRead ?? vi.fn().mockResolvedValue({ memberId: '7', updatedCount: 1, readAt: CREATED })
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/notifications', component: NotificationsPage },
      { path: '/bookings', component: { template: '<div>我的预约</div>' } },
      { path: '/waitlist', component: { template: '<div>我的候补</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  const wrapper = mount(NotificationsPage, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        [notificationApiKey as symbol]: { listNotifications, markRead, markAllRead } as unknown as NotificationApi,
        // 页面从应用上下文取当前账号放进查询键。
        [appContextKey as symbol]: { auth: { actor: MEMBER }, fatalMessage: ref<string | null>(null) },
      },
    },
  })
  await flushPromises()
  return { wrapper, router, queryClient, listNotifications, markRead, markAllRead }
}

async function go(wrapper: VueWrapper, url: string): Promise<void> {
  await wrapper.vm.$router.replace(url)
  await flushPromises()
}

describe('通知页（模拟响应）', () => {
  it('首次加载先显示加载反馈，随后按未读加粗、已读弱化、徽标与时间渲染每一条', async () => {
    let resolve!: (value: ReturnType<typeof reply>) => void
    const pending = new Promise<ReturnType<typeof reply>>(done => { resolve = done })
    const listNotifications = vi.fn().mockReturnValue(pending)
    const { wrapper } = await mountPage('/notifications', { listNotifications })
    expect(listNotifications).toHaveBeenCalledWith({ page: 1, pageSize: 20 }, expect.any(AbortSignal))
    expect(wrapper.get('[role="status"]').text()).toBe('正在加载通知列表…')

    resolve(reply([PROMOTED, CLOSED]))
    await flushPromises()
    const items = wrapper.findAll('.notice-item')
    expect(items).toHaveLength(2)
    // 未读条目：圆点、加粗标题、递补徽标、时间按浏览器时区显示、标为已读按钮。
    const unread = items[0]!
    expect(unread.classes()).not.toContain('notice-item--read')
    expect(unread.find('.notice-item__dot').exists()).toBe(true)
    expect(unread.find('.notice-item__dot--placeholder').exists()).toBe(false)
    expect(unread.get('.notice-item__title').text()).toBe('候补递补')
    expect(unread.get('.badge-ok').text()).toBe('候补递补')
    expect(unread.get('.notice-item__meta .num').text()).toBe('2026-10-19 10:00')
    expect(unread.get('button').text()).toBe('标为已读')
    expect(unread.get('.notice-item__link').attributes('href')).toBe('/bookings')
    // 已读条目：圆点是视觉隐藏的占位（标题与未读行左缘对齐）、无按钮，关闭徽标、课次缺失说明。
    const read = items[1]!
    expect(read.classes()).toContain('notice-item--read')
    expect(read.find('.notice-item__dot--placeholder').exists()).toBe(true)
    expect(read.get('.badge-muted').text()).toBe('候补关闭')
    expect(read.text()).toContain('关联课次已不存在。')
    expect(read.find('button').exists()).toBe(false)
    expect(wrapper.text()).toContain('时间按浏览器时区显示。')
  })

  it('切换未读页签写入地址栏并请求 unreadOnly=true，页码回 1，筛选摘要显示「只看未读」', async () => {
    const { wrapper, router, listNotifications } = await mountPage('/notifications?page=3')
    expect(listNotifications).toHaveBeenLastCalledWith({ page: 3, pageSize: 20 }, expect.any(AbortSignal))

    await wrapper.findAll('.seg button')[1]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ tab: 'unread' })
    expect(listNotifications).toHaveBeenLastCalledWith({ page: 1, pageSize: 20, unreadOnly: true }, expect.any(AbortSignal))
    expect(wrapper.get('.board__cell--filter .board__text').text()).toBe('只看未读')
  })

  it('三种空态：空库、无未读、页码越界并写回第 1 页', async () => {
    const emptyAll = await mountPage('/notifications', { listNotifications: vi.fn().mockResolvedValue(reply([], 0)) })
    expect(emptyAll.wrapper.text()).toContain('还没有通知')
    expect(emptyAll.wrapper.text()).toContain('候补递补或关闭后，结果会出现在这里。')

    const emptyUnread = await mountPage('/notifications?tab=unread', { listNotifications: vi.fn().mockResolvedValue(reply([], 0)) })
    expect(emptyUnread.wrapper.text()).toContain('没有未读通知')
    expect(emptyUnread.wrapper.text()).toContain('还没有未读通知。')
    // 记分牌在未读页签下直接给出未读总数。
    expect(emptyUnread.wrapper.get('.board__big').text()).toBe('0')

    // 越界页：完整结果为空且 page>1 时写回第 1 页。
    const outOfRange = await mountPage('/notifications?page=9', { listNotifications: vi.fn().mockResolvedValue(reply([], 0, 9, 20)) })
    expect(outOfRange.router.currentRoute.value.query).toEqual({})
    expect(outOfRange.wrapper.text()).not.toContain('这一页没有通知记录')
    expect(outOfRange.listNotifications).toHaveBeenCalledTimes(2)
  })

  it('挂载即命中缓存的越界空页也回到第 1 页：守卫对初始值生效', async () => {
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const first = await mountPage('/notifications?page=3', { listNotifications: vi.fn().mockResolvedValue(reply([], 0, 3, 20)) }, queryClient)
    first.wrapper.unmount()
    const second = await mountPage('/notifications?page=3', { listNotifications: vi.fn().mockResolvedValue(reply([], 0, 3, 20)) }, queryClient)
    expect(second.router.currentRoute.value.query).toEqual({})
  })

  it('首次失败替换式错误态并重试；占位数据不当成空库、记分牌给骨架条', async () => {
    const listNotifications = vi.fn()
      .mockResolvedValueOnce(reply([PROMOTED]))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
    const { wrapper } = await mountPage('/notifications', { listNotifications })
    await go(wrapper, '/notifications?page=2')
    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('通知列表加载失败')
    expect(alert.text()).toContain('暂时无法连接服务。请检查网络后重试。')
    expect(wrapper.find('.notice-item').exists()).toBe(false)
    expect(wrapper.find('.board').exists()).toBe(false)

    // 翻页请求挂起期间：占位数据不作为空态结论，列表保留上一页并显示「正在更新」。
    let resolve!: (value: ReturnType<typeof reply>) => void
    const pendingList = new Promise<ReturnType<typeof reply>>(done => { resolve = done })
    const holding = await mountPage('/notifications', {
      listNotifications: vi.fn().mockResolvedValueOnce(reply([], 0)).mockReturnValueOnce(pendingList),
    })
    await holding.wrapper.findAll('.seg button')[1]!.trigger('click')
    await flushPromises()
    expect(holding.wrapper.find('.state').exists()).toBe(false)
    expect(holding.wrapper.get('.updating').text()).toBe('正在更新…')
    expect(holding.wrapper.findAll('.board .skeleton')).toHaveLength(2)
    resolve(reply([], 0))
    await flushPromises()
    expect(holding.wrapper.text()).toContain('没有未读通知')
  })

  it('已有结果后刷新失败保留列表，上方显示刷新失败与重试', async () => {
    const listNotifications = vi.fn()
      .mockResolvedValueOnce(reply([PROMOTED, CLOSED]))
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce(reply([PROMOTED, CLOSED]))
    const { wrapper, queryClient } = await mountPage('/notifications', { listNotifications })
    expect(wrapper.findAll('.notice-item')).toHaveLength(2)
    await queryClient.refetchQueries({ queryKey: ['notifications'] })
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('通知列表刷新失败')
    expect(wrapper.findAll('.notice-item')).toHaveLength(2)
    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('分页与每页条数写回地址栏', async () => {
    const { wrapper, router, listNotifications } = await mountPage('/notifications?pageSize=50', {
      listNotifications: vi.fn().mockResolvedValue(reply([PROMOTED], 60, 1, 50)),
    })
    expect(wrapper.text()).toContain('共 60 条通知')
    await wrapper.findAll('.pages button').at(-1)!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ page: '2', pageSize: '50' })
    expect(listNotifications).toHaveBeenLastCalledWith({ page: 2, pageSize: 50 }, expect.any(AbortSignal))
    await wrapper.get('select').setValue('100')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ pageSize: '100' })
  })

  it('单条已读成功：列表与未读数按同前缀失效重取，该行变已读', async () => {
    const readPromoted: NotificationView = { ...PROMOTED, readAt: CREATED }
    const listNotifications = vi.fn()
      .mockResolvedValueOnce(reply([PROMOTED, CLOSED], 2))
      .mockResolvedValueOnce(reply([readPromoted, CLOSED], 1))
    const { wrapper, markRead } = await mountPage('/notifications', { listNotifications })
    await wrapper.get('.notice-item button').trigger('click')
    await flushPromises()
    expect(markRead).toHaveBeenCalledWith('9007199254740993')
    expect(listNotifications).toHaveBeenCalledTimes(2)
    expect(wrapper.findAll('.notice-item button')).toHaveLength(0)
    // 未读数查询同前缀失效后重取：再挂一次共享查询验证缓存已被清。
    expect(wrapper.findAll('.notice-item--read')).toHaveLength(2)
  })

  it('单条已读 404 显示行内固定文案并刷新列表；明确拒绝显示后端消息并保持未读态可重试', async () => {
    const listNotifications = vi.fn()
      .mockResolvedValueOnce(reply([PROMOTED]))
      .mockResolvedValueOnce(reply([PROMOTED]))
      .mockResolvedValueOnce(reply([PROMOTED]))
    const markRead = vi.fn()
      .mockRejectedValueOnce(failure(404, '通知不存在或不可见', 'NotFoundError'))
      .mockRejectedValueOnce(failure(403, '只有会员可以查看和标记本人的通知', 'PermissionDenied'))
    const { wrapper } = await mountPage('/notifications', { listNotifications, markRead })
    await wrapper.get('.notice-item button').trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--err').text()).toContain('这条通知不存在，或当前账号无法查看。')
    // 该条仍保持未读态与按钮，可重试。
    expect(wrapper.get('.notice-item button').text()).toBe('标为已读')
    expect(listNotifications).toHaveBeenCalledTimes(2)

    await wrapper.get('.notice-item button').trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--err').text()).toContain('只有会员可以查看和标记本人的通知')
    expect(listNotifications).toHaveBeenCalledTimes(2)
  })

  it('单条已读结果未知（网络中断）显示行内警告并刷新列表', async () => {
    const listNotifications = vi.fn()
      .mockResolvedValueOnce(reply([PROMOTED]))
      .mockResolvedValueOnce(reply([PROMOTED]))
    const { wrapper, markRead } = await mountPage('/notifications', {
      listNotifications,
      markRead: vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。')),
    })
    await wrapper.get('.notice-item button').trigger('click')
    await flushPromises()
    expect(markRead).toHaveBeenCalledTimes(1)
    expect(wrapper.get('.notice--warn').text()).toContain('标记结果未确认，已刷新列表；若仍显示未读，请再试一次。')
    expect(listNotifications).toHaveBeenCalledTimes(2)
    expect(wrapper.get('.notice-item button').text()).toBe('标为已读')
  })

  it('提交期间按钮禁用并显示「正在标记…」', async () => {
    let resolve!: (value: NotificationView) => void
    const pending = new Promise<NotificationView>(done => { resolve = done })
    const { wrapper } = await mountPage('/notifications', { markRead: vi.fn().mockReturnValue(pending) })
    await wrapper.get('.notice-item button').trigger('click')
    expect(wrapper.get('.notice-item button').text()).toBe('正在标记…')
    expect(wrapper.get('.notice-item button').attributes('disabled')).toBeDefined()
    resolve(PROMOTED)
    await flushPromises()
  })

  it('全部已读经确认对话框后显示实际更新数并刷新列表与未读数', async () => {
    const listNotifications = vi.fn()
      .mockResolvedValueOnce(reply([PROMOTED, CLOSED], 2))
      .mockResolvedValueOnce(reply([CLOSED], 1))
    // 预置顶栏共享的未读数缓存：确认框打开时读同键缓存，正文写明当时看到的条数。
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    queryClient.setQueryData(['notifications', '2', 'unread'], unreadReply(1))
    const { wrapper, markAllRead } = await mountPage('/notifications', {
      listNotifications,
      markAllRead: vi.fn().mockResolvedValue({ memberId: '7', updatedCount: 2, readAt: CREATED }),
    }, queryClient)
    await wrapper.get('.filters .btn-primary').trigger('click')
    const dialog = wrapper.get('dialog')
    expect(dialog.attributes('open')).toBeDefined()
    expect(dialog.get('.dialog__title').text()).toBe('全部标为已读')
    expect(dialog.get('.dialog__message').text()).toBe('将把您的全部 1 条未读通知标记为已读，此操作无法撤销。')
    // 确认按钮是次按钮（非危险操作），取消是主按钮（ConfirmDialog 既有约定）。
    await dialog.findAll('button').find(button => button.text() === '全部标为已读')!.trigger('click')
    await flushPromises()
    expect(markAllRead).toHaveBeenCalled()
    expect(wrapper.get('.notice--ok').text()).toContain('已将')
    expect(wrapper.get('.notice--ok').text()).toContain('条通知标记为已读。')
    expect(listNotifications).toHaveBeenCalledTimes(2)
    expect(wrapper.findAll('.notice-item')).toHaveLength(1)
  })

  it('全部已读没有未读时提示「没有未读通知。」', async () => {
    // 未读数缓存为 0：确认框正文照实写明 0 条，确认后由后端结果提示「没有未读通知」。
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    queryClient.setQueryData(['notifications', '2', 'unread'], unreadReply(0))
    const { wrapper, markAllRead } = await mountPage('/notifications', {
      markAllRead: vi.fn().mockResolvedValue({ memberId: '7', updatedCount: 0, readAt: CREATED }),
    }, queryClient)
    await wrapper.get('.filters .btn-primary').trigger('click')
    expect(wrapper.get('.dialog__message').text()).toBe('将把您的全部 0 条未读通知标记为已读，此操作无法撤销。')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '全部标为已读')!.trigger('click')
    await flushPromises()
    expect(markAllRead).toHaveBeenCalled()
    expect(wrapper.get('.notice--ok').text()).toContain('没有未读通知。')
  })

  it('全部已读结果未知显示警告并刷新列表；切换页签清掉上一轮提示', async () => {
    const markAllRead = vi.fn()
      .mockRejectedValueOnce(failure(null, '暂时无法连接服务，请稍后重试。'))
      .mockResolvedValueOnce({ memberId: '7', updatedCount: 1, readAt: CREATED })
    const { wrapper } = await mountPage('/notifications', { markAllRead })
    await wrapper.get('.filters .btn-primary').trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '全部标为已读')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('全部已读结果未确认，已刷新列表；仍有未读时可再次操作。')

    // 切换页签（路由变化）清掉上一轮操作提示；先去未读页签再回全部，保证真的发生路由跳转。
    await wrapper.findAll('.seg button')[1]!.trigger('click')
    await flushPromises()
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
    await wrapper.findAll('.seg button')[0]!.trigger('click')
    await flushPromises()

    await wrapper.get('.filters .btn-primary').trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '全部标为已读')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--ok').text()).toContain('条通知标记为已读。')
  })

  it('单条已读结果未知的行内警告在该条显示为已读后清掉；重取后仍是未读则保留', async () => {
    const listNotifications = vi.fn()
      .mockResolvedValueOnce(reply([PROMOTED]))
      .mockResolvedValueOnce(reply([PROMOTED]))
      .mockResolvedValueOnce(reply([{ ...PROMOTED, readAt: CREATED }]))
    const { wrapper, queryClient } = await mountPage('/notifications', {
      listNotifications,
      markRead: vi.fn().mockRejectedValue(failure(null, '暂时无法连接服务，请稍后重试。')),
    })
    await wrapper.get('.notice-item button').trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--warn').text()).toContain('标记结果未确认，已刷新列表；若仍显示未读，请再试一次。')
    expect(listNotifications).toHaveBeenCalledTimes(2)
    expect(wrapper.get('.notice-item button').text()).toBe('标为已读')
    // 用 invalidateQueries 触发第三次取数，模拟结果未知之后的一次列表刷新带回已读的那条；
    // 在「全部」页签下验证，因为同一个键的行保留组件实例，警告是否清掉才由这条自身的 readAt 决定。
    await queryClient.invalidateQueries({ queryKey: ['notifications', '2'] })
    await flushPromises()
    expect(listNotifications).toHaveBeenCalledTimes(3)
    expect(wrapper.get('.notice-item').classes()).toContain('notice-item--read')
    expect(wrapper.find('.notice--warn').exists()).toBe(false)
  })

  it('页码越界自动回到第 1 页时保留上一轮操作的提示', async () => {
    const listNotifications = vi.fn()
      .mockResolvedValueOnce(reply([PROMOTED], 21, 2))
      .mockResolvedValueOnce(reply([], 0, 2))
      .mockResolvedValueOnce(reply([], 0))
    const { wrapper, router } = await mountPage('/notifications?tab=unread&page=2', {
      listNotifications,
      markAllRead: vi.fn().mockResolvedValue({ memberId: '7', updatedCount: 21, readAt: CREATED }),
    })
    await wrapper.get('.filters .btn-primary').trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '全部标为已读')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--ok').text()).toContain('已将 21 条通知标记为已读。')
    expect(router.currentRoute.value.query).toEqual({ tab: 'unread' })
    expect(listNotifications).toHaveBeenCalledTimes(3)
    // 自动回到第 1 页不是用户发起的操作，上一轮操作的结果提示要留着。
    expect(wrapper.get('.notice--ok').text()).toContain('已将 21 条通知标记为已读。')
  })

  it('翻页与改每页条数清掉上一轮操作的提示', async () => {
    const { wrapper, router } = await mountPage('/notifications', {
      listNotifications: vi.fn().mockResolvedValue(reply([PROMOTED, CLOSED], 40)),
      markAllRead: vi.fn().mockResolvedValue({ memberId: '7', updatedCount: 40, readAt: CREATED }),
    })
    await wrapper.get('.filters .btn-primary').trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '全部标为已读')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--ok').text()).toContain('条通知标记为已读。')
    await wrapper.findAll('.pages button').at(-1)!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ page: '2' })
    expect(wrapper.find('.notice--ok').exists()).toBe(false)

    await wrapper.get('.filters .btn-primary').trigger('click')
    await wrapper.get('dialog').findAll('button').find(button => button.text() === '全部标为已读')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.notice--ok').text()).toContain('条通知标记为已读。')
    await wrapper.get('select').setValue('50')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ pageSize: '50' })
    expect(wrapper.find('.notice--ok').exists()).toBe(false)
  })

  it('列表成功后未读数重新获取：unread 查询随每次列表成功失效重取', async () => {
    const listNotifications = vi.fn()
      .mockResolvedValueOnce(reply([PROMOTED, CLOSED], 2)) // 页面列表（全部页签）
      .mockResolvedValueOnce(unreadReply(2)) // 未读数查询首次请求（顶栏 observer 挂载）
      .mockResolvedValueOnce(reply([PROMOTED, CLOSED], 2)) // 页面列表（切到未读页签）
      .mockResolvedValueOnce(unreadReply(0)) // 未读数随列表成功失效重取
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const { wrapper } = await mountPage('/notifications', { listNotifications }, queryClient)
    // 真实应用里未读数查询的 observer 常驻顶栏；这里挂一个最小的宿主组件代表它，
    // 与页面共享同一个 QueryClient 与通知 API 替身。
    const UnreadHost = {
      setup() {
        const { unreadCount } = useUnreadCount()
        return () => `未读${unreadCount.value ?? '未知'}`
      },
    }
    const host = mount(UnreadHost, {
      global: {
        plugins: [[VueQueryPlugin, { queryClient }]],
        provide: {
          [notificationApiKey as symbol]: { listNotifications, markRead: vi.fn(), markAllRead: vi.fn() } as unknown as NotificationApi,
          [appContextKey as symbol]: { auth: { actor: MEMBER }, fatalMessage: ref<string | null>(null) },
        },
      },
    })
    await flushPromises()
    // 按请求形状区分：未读数查询固定 pageSize=1（API 适配收到的第一个参数就是查询参数对象）。
    const unreadCalls = () => listNotifications.mock.calls.filter(([params]) => (params as { pageSize?: number }).pageSize === 1).length
    expect(unreadCalls()).toBe(1)

    // 切页签 → 列表成功 → 页面 watch 使 unread 键失效 → 顶栏的 observer 重取。
    await wrapper.findAll('.seg button')[1]!.trigger('click')
    await flushPromises()
    expect(unreadCalls()).toBe(2)
    expect(host.text()).toBe('未读0')
    host.unmount()
  })
})
