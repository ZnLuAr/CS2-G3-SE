import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useAppContext } from '../../app/context'
import { useNotificationApi } from './api'

/** 合同 frontend.md §5：通知列表使用查询缓存的定时刷新更新未读数，默认间隔为 30 秒。 */
export const UNREAD_REFRESH_MS = 30_000

/**
 * 未读数轮询：固定请求 `unreadOnly=true&page=1&pageSize=1`，只读 Page.total。
 * 仅当前角色是 member、应用会话未被 exit 打断时启用；轮询失败静默，保留上次值，下一轮或窗口聚焦自愈。
 * 查询键含当前账号并供顶栏与通知页共享：同键多 observer 只有一份轮询，退出或切换账号时
 * 由既有的 clearSession → clearPrivateState（queryClient.clear）清掉缓存，定时器随顶栏卸载停止，这里不另写清理。
 */
export function useUnreadCount() {
  const api = useNotificationApi()
  const { auth, fatalMessage } = useAppContext()
  const owner = computed(() => auth.actor?.accountId ?? 'anonymous')
  const enabled = computed(() => auth.actor?.role === 'member' && fatalMessage.value === null)
  const { data } = useQuery({
    queryKey: ['notifications', owner, 'unread'],
    queryFn: ({ signal }) => api.listNotifications({ page: 1, pageSize: 1, unreadOnly: true }, signal),
    refetchInterval: UNREAD_REFRESH_MS,
    enabled,
  })
  // null = 未知（加载中、从未取到过未读数或非会员），调用方不显示数字牌；轮询失败保留上次值。
  const unreadCount = computed(() => data.value?.total ?? null)
  return { unreadCount }
}
