<template>
  <div class="page">
    <!-- 全部已读的结果反馈（成功 / 明确拒绝 / 结果未知），保留至下一次切换页签、翻页或改每页条数；
         从顶栏或侧栏的通知入口回到不带参数的通知页、直接改地址栏参数时不清：页面组件被复用，提示内容仍然属实 -->
    <NoticeBar v-if="topNotice" :variant="topNotice.variant">
      <!-- 成功提示用整句一个节点：默认插槽若拆成多个节点会被 .notice__body 的 grid 切成多行 -->
      <p v-if="topNotice.count !== undefined" class="notice__line">已将 {{ topNotice.count }} 条通知标记为已读。</p>
      <p v-else class="notice__line">{{ topNotice.message }}</p>
    </NoticeBar>
    <!-- 只有替换式错误态才撤掉记分牌；后台刷新失败时列表与分页都保留，记分牌也保留。
         翻页或改条件期间 data 还是上一查询的占位数据，总数不能和新的筛选摘要并排显示，先给骨架条 -->
    <Scoreboard
      v-if="!isError || settled"
      label="通知"
      unit="条"
      :total="settled && data ? data.total : null"
      :page="list.page"
      :page-size="list.pageSize"
      :filters="activeFilters"
    />
    <div class="filters">
      <div class="seg" role="group" aria-label="通知筛选">
        <button type="button" :aria-pressed="list.tab === 'all'" @click="switchTab('all')">全部</button>
        <button type="button" :aria-pressed="list.tab === 'unread'" @click="switchTab('unread')">未读</button>
      </div>
      <div class="btns">
        <!-- 始终可点：前端未读数可能过期（并发来了新通知），以操作后的后端实际结果为准，0 条时提示没有未读通知。 -->
        <button type="button" class="btn btn-primary" :disabled="readAllPending" @click="openConfirm()">
          {{ readAllPending ? '正在标记…' : '全部标为已读' }}
        </button>
      </div>
    </div>
    <LoadingState v-if="isPending" message="正在加载通知列表…" />
    <!-- 当前查询还没有自己的结果（首次加载、翻页或改条件）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !settled"
      title="通知列表加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 当前查询已有结果，后台刷新失败：保留列表与分页，只在上方补错误与重试入口 -->
      <ErrorState
        v-if="isError"
        title="通知列表刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <!-- 空状态只对当前查询的完整结果下结论；翻页或改条件期间拿到的还是上一页的占位数据 -->
      <EmptyState v-if="settled && data.items.length === 0" :title="emptyTitle" :message="emptyMessage" />
      <template v-else>
        <div class="table-block">
          <span v-if="isFetching" class="updating" role="status">正在更新…</span>
          <div class="sheet">
            <ul class="notice-list">
              <NotificationItem v-for="item in data.items" :key="item.id" :notification="item" :owner="owner" />
            </ul>
          </div>
        </div>
        <PaginationBar
          :page="data.page"
          :page-size="data.pageSize"
          :total="data.total"
          noun="条通知"
          :page-size-options="PAGE_SIZES"
          @update:page="changePage"
          @update:page-size="changePageSize"
        />
      </template>
    </template>
    <p class="footnote">时间按浏览器时区显示。</p>
    <ConfirmDialog
      v-model:open="confirmOpen"
      title="全部标为已读"
      :message="confirmMessage"
      confirm-label="全部标为已读"
      @confirm="readAll()"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import EmptyState from '../../../shared/components/EmptyState.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import PaginationBar from '../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../shared/components/Scoreboard.vue'
import { isUnknownOutcome, loadFailureMessage } from '../../../shared/api/errors'
import { type Page } from '../../../shared/api/types'
import { useNotificationApi, type NotificationView } from '../api'
import { PAGE_SIZES, parseNotificationQuery, toNotificationLocationQuery, toNotificationParams } from '../listQuery'
import NotificationItem from '../components/NotificationItem.vue'

/** 通知页：全部 / 未读两个页签与分页都以地址栏为准（刷新、后退、分享链接可还原）；
 * 未读数轮询由顶栏持有的共享查询负责，列表每次成功后让未读数失效重取，与列表对齐。 */
const api = useNotificationApi()
const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
// 查询键带上当前账号：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页并清空缓存。
const { auth } = useAppContext()
const owner = auth.actor?.accountId ?? 'anonymous'

/** 页签与分页以地址栏为准。 */
const list = computed(() => parseNotificationQuery(route.query))
const params = computed(() => toNotificationParams(list.value))
// useQuery 返回的是一组 ref，解构后在模板里直接使用；取消信号交给接口适配，查询键变化时旧请求被中止。
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['notifications', owner, params],
  queryFn: ({ queryKey, signal }) => api.listNotifications(queryKey[2] as ReturnType<typeof toNotificationParams>, signal),
  placeholderData: keepPreviousData,
})

/** 当前查询已经拿到自己的结果；翻页或改条件期间 data 是上一页的占位数据，不能拿它下「空库」「越界」这类结论。 */
const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)

/**
 * 地址栏里的页码超出范围（未读数随标记减少、旧链接越界常见）时回到第 1 页，不停在一张空页上。
 * 只 watch data：页签变化不触发它，页码从 list 读；只对当前查询的完整结果生效，占位的空结果不算。
 * immediate：挂载就可能直接命中缓存的空结果，之后的数据引用不变，不立即检查一次就一直停在「正在回到第 1 页」。
 */
watch(data, (value) => {
  if (value && settled.value && value.items.length === 0 && list.value.page > 1) writeQuery({ page: 1 })
  // 列表每次成功后未读数都重新获取，与列表对齐（合同：分页列表成功后重新获取计数）。
  if (value && settled.value) void queryClient.invalidateQueries({ queryKey: ['notifications', owner, 'unread'] })
}, { immediate: true })

/** 记分牌第三格的筛选摘要：未读页签复述「只看未读」。 */
const activeFilters = computed(() => (list.value.tab === 'unread' ? ['只看未读'] : []))

const emptyTitle = computed(() => (list.value.page > 1 ? '这一页没有通知记录' : list.value.tab === 'unread' ? '没有未读通知' : '还没有通知'))
// 未读页签的 total 就是未读数，分不清空库与全部已读；「还没有未读通知」对两种情形都成立。
const emptyMessage = computed(() =>
  list.value.page > 1
    ? '页码超出了范围，正在回到第 1 页。'
    : list.value.tab === 'unread'
      ? '还没有未读通知。'
      : '候补递补或关闭后，结果会出现在这里。')

function writeQuery(next: Partial<{ tab: 'all' | 'unread'; page: number; pageSize: number }>): void {
  void router.replace({ query: toNotificationLocationQuery({ ...list.value, ...next }) })
}

/** 切换页签、翻页、改每页条数是用户发起的新操作，先把上一轮操作的顶部提示（下方声明的 topNotice）清掉；
 * 页码越界时自动回到第 1 页不是用户发起的操作，提示保留，上一轮操作的结果要留到用户看见。 */
function switchTab(tab: 'all' | 'unread'): void {
  topNotice.value = null
  writeQuery({ tab, page: 1 })
}

function changePage(page: number): void {
  topNotice.value = null
  writeQuery({ page })
}

function changePageSize(pageSize: number): void {
  topNotice.value = null
  writeQuery({ pageSize, page: 1 })
}

// ---------- 全部已读：确认对话框 → mutation → 顶部提示 ----------

const confirmOpen = ref(false)
/** 打开确认框那一刻从顶栏共享的未读数缓存读到的条数；缓存未命中（未加载过）时为 null。 */
const confirmUnread = ref<number | null>(null)
/** 正文写明当时看到的未读条数，帮用户核对影响范围；实际更新数以操作后的后端结果为准。 */
const confirmMessage = computed(() => (confirmUnread.value === null
  ? '将把您的全部未读通知标记为已读，此操作无法撤销。'
  : `将把您的全部 ${confirmUnread.value} 条未读通知标记为已读，此操作无法撤销。`))

function openConfirm(): void {
  // 顶栏未读数与列表共享同一查询键（['notifications', 账号, 'unread']），直接读缓存即可，不新增观察者。
  const unread = queryClient.getQueryData<Page<NotificationView>>(['notifications', owner, 'unread'])
  confirmUnread.value = unread ? unread.total : null
  confirmOpen.value = true
}

const topNotice = ref<{ variant: 'ok' | 'err' | 'warn'; count?: number; message?: string } | null>(null)

const { mutate: readAll, isPending: readAllPending } = useMutation({
  mutationFn: () => api.markAllRead(),
  onSuccess: (result) => {
    // N 是后端实际更新数；并发新来的通知以失效重取后的列表与未读数为准。
    topNotice.value = result.updatedCount > 0
      ? { variant: 'ok', count: result.updatedCount }
      : { variant: 'ok', message: '没有未读通知。' }
    void queryClient.invalidateQueries({ queryKey: ['notifications', owner] })
  },
  onError: (mutationError) => {
    if (isUnknownOutcome(mutationError)) {
      // 结果未知：不重发命令，先刷新列表，仍有未读时可再次操作（重复标记安全）。
      void queryClient.invalidateQueries({ queryKey: ['notifications', owner] })
      topNotice.value = { variant: 'warn', message: '全部已读结果未确认，已刷新列表；仍有未读时可再次操作。' }
      return
    }
    topNotice.value = { variant: 'err', message: loadFailureMessage(mutationError) }
  },
})
</script>
