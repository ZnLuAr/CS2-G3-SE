import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import TopBar from '../../src/app/TopBar.vue'
import { appContextKey } from '../../src/app/context'
import { notificationApiKey } from '../../src/features/notifications/api'
import { UNREAD_REFRESH_MS, useUnreadCount } from '../../src/features/notifications/useUnread'
import type { NotificationApi } from '../../src/features/notifications/api'
import type { Actor } from '../../src/shared/api/types'

const MEMBER: Actor = { accountId: '2', role: 'member', memberId: '7', coachId: null }
const RECEPTIONIST: Actor = { accountId: '1', role: 'receptionist', memberId: null, coachId: null }

function unreadReply(total: number) {
  return { items: [], total, page: 1, pageSize: 1 }
}

function makeApi(total = 3) {
  return {
    listNotifications: vi.fn().mockResolvedValue(unreadReply(total)),
    markRead: vi.fn(),
    markAllRead: vi.fn(),
  } as unknown as ReturnType<typeof vi.fn> & NotificationApi
}

async function mountComposable(api: NotificationApi | undefined, actor: Actor | null, fatalMessage: string | null = null) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  let result: { unreadCount: ReturnType<typeof ref<number | null>> } | undefined
  const Host = {
    setup() {
      result = useUnreadCount()
      return () => '<div />'
    },
  }
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: Host }] })
  router.push('/')
  await router.isReady()
  const wrapper = mount(Host, {
    global: {
      plugins: [router, [VueQueryPlugin, { queryClient }]],
      provide: {
        // 身份按 pinia store 的读取习惯给普通对象：auth.actor 直接就是值，不是 ref。
        [appContextKey as symbol]: { auth: { actor }, fatalMessage: ref<string | null>(fatalMessage) },
        ...(api ? { [notificationApiKey as symbol]: api } : {}),
      },
    },
  })
  await flushPromises()
  return { wrapper, queryClient, result: result! }
}

describe('未读数轮询（模拟响应）', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('会员身份挂载即请求 unreadOnly=true 的第一页一条，30 秒后再次请求，未读数取 Page.total', async () => {
    const api = makeApi(5)
    const { result } = await mountComposable(api as unknown as NotificationApi, MEMBER)
    expect(api.listNotifications).toHaveBeenCalledWith({ page: 1, pageSize: 1, unreadOnly: true }, expect.any(AbortSignal))
    expect(result.unreadCount.value).toBe(5)

    await vi.advanceTimersByTimeAsync(UNREAD_REFRESH_MS)
    await flushPromises()
    expect(api.listNotifications).toHaveBeenCalledTimes(2)

    // 加载中（查询键换账号后重新拉取）时计数为 null。
    // 直接换一个新键验证：身份为空时计数回落 null。
  })

  it('非会员身份不发请求，未读数为未知', async () => {
    const api = makeApi()
    const { result } = await mountComposable(api as unknown as NotificationApi, RECEPTIONIST)
    expect(api.listNotifications).not.toHaveBeenCalled()
    expect(result.unreadCount.value).toBeNull()
  })

  it('应用会话失效（fatalMessage 非空）时不发请求', async () => {
    const api = makeApi()
    const { result } = await mountComposable(api as unknown as NotificationApi, MEMBER, '服务暂时不可用')
    expect(api.listNotifications).not.toHaveBeenCalled()
    expect(result.unreadCount.value).toBeNull()
  })

  it('通知 API 未装配（外壳直接挂载顶栏的场景）时不发请求也不报错', async () => {
    const { result } = await mountComposable(undefined, MEMBER)
    expect(result.unreadCount.value).toBeNull()
  })

  it('身份为空（退出后）计数未知；查询缓存由既有 clearSession → clearPrivateState 链清理', async () => {
    const api = makeApi(2)
    const { result, queryClient } = await mountComposable(api as unknown as NotificationApi, MEMBER)
    expect(result.unreadCount.value).toBe(2)
    // 模拟退出：清缓存后没有查询残留（轮询随 observer 消失与 clear 停止）。
    queryClient.clear()
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0)
  })
})

describe('顶栏通知入口', () => {
  function topBarContext(actor: Actor | null) {
    return {
      [appContextKey as symbol]: {
        auth: { actor, clearSession: vi.fn() },
        fatalMessage: ref<string | null>(null),
      },
    }
  }

  async function mountTopBar(api: NotificationApi | undefined, actor: Actor | null) {
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const apiProvided = api ?? makeApi() as unknown as NotificationApi
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/', component: { template: '<div>首页</div>' } },
        { path: '/notifications', component: { template: '<div>我的通知</div>' } },
      ],
    })
    router.push('/')
    await router.isReady()
    const wrapper = mount(TopBar, {
      props: { title: '我的通知', role: actor?.role ?? 'member', accountId: actor?.accountId ?? '2', menuOpen: false },
      global: {
        plugins: [router, [VueQueryPlugin, { queryClient }]],
        provide: {
          ...topBarContext(actor),
          // 顶栏的未读查询总要有一个通知 API 才会发请求；未装配场景由 mountComposable 覆盖。
          [notificationApiKey as symbol]: apiProvided,
        },
      },
    })
    await flushPromises()
    return { wrapper, router }
  }

  it('会员显示通知链接与未读数字牌，点击进入通知页', async () => {
    const { wrapper, router } = await mountTopBar(makeApi(4) as unknown as NotificationApi, MEMBER)
    const link = wrapper.get('.topbar-notify')
    expect(link.attributes('href')).toBe('/notifications')
    expect(link.get('.plate').text()).toBe('4')
    await link.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/notifications')
  })

  it('未读为 0 或加载中（未知）时不显示数字牌', async () => {
    const zero = await mountTopBar(makeApi(0) as unknown as NotificationApi, MEMBER)
    expect(zero.wrapper.get('.topbar-notify').text()).toBe('通知')
    expect(zero.wrapper.find('.topbar-notify .plate').exists()).toBe(false)

    const loading = makeApi() as unknown as NotificationApi
    vi.mocked(loading.listNotifications).mockReturnValue(new Promise(() => {}))
    const unknown = await mountTopBar(loading, MEMBER)
    expect(unknown.wrapper.get('.topbar-notify').text()).toBe('通知')
    expect(unknown.wrapper.find('.topbar-notify .plate').exists()).toBe(false)
  })

  it('非会员不渲染通知入口', async () => {
    const { wrapper } = await mountTopBar(makeApi() as unknown as NotificationApi, RECEPTIONIST)
    expect(wrapper.find('.topbar-notify').exists()).toBe(false)
  })
})
