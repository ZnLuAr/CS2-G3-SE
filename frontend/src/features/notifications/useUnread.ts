import { computed, inject, ref } from 'vue'
import { VUE_QUERY_CLIENT, useQuery } from '@tanstack/vue-query'
import type { Ref } from 'vue'
import type { Page } from '../../shared/api/types'
import type { NotificationView } from './api'
import { useAppContext } from '../../app/context'
import { notificationApiKey } from './api'

/** 合同 frontend.md §5：通知列表使用查询缓存的定时刷新更新未读数，默认间隔为 30 秒。 */
export const UNREAD_REFRESH_MS = 30_000

/**
 * 未读数轮询：固定请求 `unreadOnly=true&page=1&pageSize=1`，只读 Page.total。
 * 仅当前角色是 member、应用会话未被 exit 打断、通知 API 与查询缓存都已装配时启用；
 * 轮询失败静默，保留上次值，下一轮或窗口聚焦自愈。
 * 查询键含当前账号并供顶栏与通知页共享：同键多 observer 只有一份轮询，退出或切换账号时
 * 由既有的 clearSession → clearPrivateState（queryClient.clear）清掉缓存与定时器，这里不另写清理。
 */
export function useUnreadCount() {
  // 顶栏也会出现在没有装配查询缓存或通知 API 的场景（部分外壳用例只挂外壳）：未读数保持未知、不发请求，不当作装配错误。
  const api = inject(notificationApiKey)
  const hasQueryClient = inject<string | null>(VUE_QUERY_CLIENT, null) !== null
  const { auth, fatalMessage } = useAppContext()
  const owner = computed(() => auth.actor?.accountId ?? 'anonymous')
  const enabled = computed(() =>
    api !== undefined && hasQueryClient && auth.actor?.role === 'member' && fatalMessage.value === null)
  // useQuery 自身要求查询缓存已装配，与 enabled 无关，所以装配缺失时整体不进入查询。
  const { data } = enabled.value
    ? useQuery({
      queryKey: ['notifications', owner, 'unread'],
      queryFn: ({ signal }) => api!.listNotifications({ page: 1, pageSize: 1, unreadOnly: true }, signal),
      refetchInterval: UNREAD_REFRESH_MS,
      enabled,
    })
    : { data: ref<Page<NotificationView> | undefined>(undefined) as Ref<Page<NotificationView> | undefined> }
  // null = 未知（加载中 / 失败 / 非会员），调用方不显示数字牌。
  const unreadCount = computed(() => data.value?.total ?? null)
  return { unreadCount }
}
