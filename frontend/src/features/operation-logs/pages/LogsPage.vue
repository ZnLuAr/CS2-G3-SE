<template>
  <div class="page">
    <LoadingState v-if="snapshotPending" message="正在创建日志快照…" />
    <ErrorState
      v-else-if="snapshotError"
      title="日志快照创建失败"
      :message="snapshotFailure(snapshotError)"
      retryable
      retry-label="重试"
      @retry="recreateSnapshot()"
    />
    <template v-else-if="snapshot">
      <section class="sheet log-snapshot">
        <dl class="kv">
          <dt>快照时间</dt>
          <dd class="num">{{ formatDateTime(snapshot.capturedAt) }}</dd>
          <dt>快照内条目</dt>
          <dd class="num">{{ snapshot.totalCount }}</dd>
          <dt>跳过行数</dt>
          <dd class="num">{{ snapshot.skippedLines }}</dd>
        </dl>
        <button
          type="button"
          class="btn btn-secondary"
          :disabled="refreshing"
          @click="recreateSnapshot()"
        >{{ refreshing ? '正在刷新…' : '刷新快照' }}</button>
      </section>
      <NoticeBar v-if="snapshot.skippedLines > 0" variant="info" role="status">
        有 {{ snapshot.skippedLines }} 行日志无法解析，已从快照中跳过。
      </NoticeBar>

      <LogFilters
        :start="list.start"
        :end="list.end"
        :level="list.level"
        :operation="list.operation"
        :actor-id="list.actorId"
        :request-id="list.requestId"
        :operations="operations"
        :show-clear="filtered"
        @apply="applyFilters"
        @select="applySelect"
        @clear="clearFilters"
      />

      <Scoreboard
        label="日志"
        unit="条"
        :total="settled && data ? data.total : null"
        :page="list.page"
        :page-size="list.pageSize"
        :filters="activeFilters"
      />

      <NoticeBar v-if="snapshotStale" variant="warn" title="日志快照已失效">
        {{ staleMessage }}
        <template #actions>
          <button type="button" class="btn btn-secondary" @click="recreateSnapshot()">重新创建</button>
        </template>
      </NoticeBar>
      <template v-else>
        <LoadingState v-if="entriesPending" message="正在加载日志条目…" />
        <ErrorState
          v-else-if="entriesError && !settled"
          title="日志条目加载失败"
          :message="loadFailureMessage(entriesError)"
          retryable
          retry-label="重试"
          @retry="refetch()"
        />
        <template v-else-if="data">
          <ErrorState
            v-if="entriesError"
            title="日志条目刷新失败"
            :message="loadFailureMessage(entriesError)"
            retryable
            retry-label="重试"
            @retry="refetch()"
          />
          <EmptyState
            v-if="settled && data.items.length === 0"
            :title="filtered ? '没有找到匹配的日志条目' : emptyWithoutFilters ? '日志还是空的' : '这一页没有日志条目'"
            :message="filtered ? '调整筛选条件后重试。' : emptyWithoutFilters ? '系统运行并记录一段时间操作后，这里会出现日志条目。' : '页码超出了范围，正在回到第 1 页。'"
          >
            <template #actions>
              <button v-if="filtered" type="button" class="btn btn-secondary" @click="clearFilters">清除筛选</button>
            </template>
          </EmptyState>
          <template v-else>
            <div class="table-block">
              <span v-if="isFetching" class="updating" role="status">正在更新…</span>
              <div class="sheet">
                <LogTable :rows="data.items" />
              </div>
            </div>
            <PaginationBar
              :page="data.page"
              :page-size="data.pageSize"
              :total="data.total"
              noun="条日志"
              :page-size-options="PAGE_SIZES"
              @update:page="changePage"
              @update:page-size="changePageSize"
            />
          </template>
        </template>
      </template>
    </template>
    <p class="footnote">时间按浏览器时区显示。</p>
  </div>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import EmptyState from '../../../shared/components/EmptyState.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import PaginationBar from '../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../shared/components/Scoreboard.vue'
import { loadFailureMessage, ApiError } from '../../../shared/api/errors'
import type { Page } from '../../../shared/api/types'
import { formatDateTime } from '../../../shared/format'
import { isLogSnapshotInfo, useLogsApi, type LogLevel, type LogEntryView, type LogSnapshotInfo } from '../api'
import LogFilters, { type LogFilterDraft } from '../components/LogFilters.vue'
import LogTable from '../components/LogTable.vue'
import {
  PAGE_SIZES, hasLogFilters, logFilterSummary, parseLogQuery, toEntryParams, toLogLocationQuery,
  type LogListQuery,
} from '../snapshotQuery'

const api = useLogsApi()
const route = useRoute()
const router = useRouter()
// 查询键带上当前账号：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页并清空缓存。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

/** 筛选与分页以地址栏为准，刷新和后退都能还原同一页；快照标识是内存状态，不进地址栏。 */
const list = computed<LogListQuery>(() => parseLogQuery(route.query))
const filtered = computed(() => hasLogFilters(list.value))
const params = computed(() => toEntryParams(list.value))

/**
 * 快照查询用 useQuery 承载 POST：语义是「读一份固定数据」，查询缓存天然给「刷新 = 失效重取」。
 * 创建快照的时刻只有三种：进入页面（挂载）、点「刷新快照」、失效态点「重新创建」。
 * 应用全局默认 staleTime 30 秒且聚焦 / 重连重取开启（createApplication.ts），这里必须显式关掉，
 * 否则管理员停留超 30 秒后切走再切回就会再发 POST，快照被替换、页面被弹回第 1 页。
 * refetchOnMount: 'always' 保证暂离后重新挂载时重建快照。
 */
const {
  data: snapshotData,
  isPending: snapshotPending,
  isError: snapshotIsError,
  error: snapshotError,
  refetch: refetchSnapshot,
} = useQuery({
  queryKey: ['logs-snapshot', owner],
  queryFn: async ({ signal }): Promise<LogSnapshotInfo> => {
    const value = await api.createSnapshot(signal)
    if (!isLogSnapshotInfo(value)) throw new Error('快照响应格式不正确')
    return value
  },
  refetchOnWindowFocus: false,
  refetchOnReconnect: false,
  refetchOnMount: 'always',
  staleTime: Infinity,
  gcTime: 0,
})

const snapshot = computed(() => (snapshotIsError.value ? null : snapshotData.value ?? null))
/** 快照创建失败的原因：业务错误显示后端消息，响应体形状不对（不是 ApiError）显示针对性说明。 */
function snapshotFailure(error: unknown): string {
  return error instanceof ApiError ? loadFailureMessage(error) : '快照响应格式不正确，请重试。'
}
/** 刷新快照期间按钮显示「正在刷新…」并禁用；refetch 完成后新标识生效。 */
const refreshing = ref(false)

async function recreateSnapshot(): Promise<void> {
  refreshing.value = true
  try {
    // 先回到第 1 页（沿用当前筛选），再重取快照；新标识生效后条目查询键随之变化，
    // 地址栏里失效的 operation 由 snapshotData 的 watch 静默回落。
    await writeQuery({ page: 1 })
    await refetchSnapshot()
  } finally {
    refreshing.value = false
  }
}

/** 快照内条目的去重操作名，供操作筛选下拉使用。 */
const operations = computed<readonly string[]>(() => snapshot.value?.operations ?? [])

/** 「刷新快照」取得新快照后，地址栏里的 operation 不在新列表时静默回落为未筛选。 */
watch(snapshotData, (value) => {
  if (value && list.value.operation && !value.operations.includes(list.value.operation)) {
    void writeQuery({ operation: '' })
  }
})

const {
  data, isPending: entriesPending, isError: entriesIsError, error: entriesError,
  isFetching, isPlaceholderData, refetch,
} = useQuery<Page<LogEntryView>, ApiError>({
  queryKey: ['logs-entries', owner, computed(() => snapshot.value?.snapshotId ?? null), params],
  queryFn: ({ queryKey, signal }) => {
    const snapshotId = queryKey[2] as string | null
    if (!snapshotId) throw new ApiError({ message: '快照尚未创建', action: 'continue', errorType: 'InvalidState', requestId: null, recordId: null }, null)
    return api.listEntries(snapshotId, queryKey[3] as ReturnType<typeof toEntryParams>, signal)
  },
  enabled: computed(() => snapshot.value !== null),
  placeholderData: keepPreviousData,
})

/** 当前查询已经拿到自己的结果；翻页或改条件期间 data 是上一页的占位数据，不能拿它下「越界」这类结论。 */
const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)

/**
 * 地址栏里的页码超出范围时回到第 1 页，不停在一张空页上。只对当前查询自己的完整结果判断，
 * 占位的空结果不算；immediate：暂离回来重新挂载时可能直接命中缓存的空结果。
 */
watch(data, (value) => {
  if (value && settled.value && value.items.length === 0 && list.value.page > 1) void writeQuery({ page: 1 })
}, { immediate: true })

/** 快照失效：条目查询失败且是快照维度（409 过期 / 404 不存在或已被替换），保留筛选控件，表格区换成提示条。 */
const snapshotStale = computed(() => {
  if (!entriesIsError.value || !(entriesError.value?.status === 409 || entriesError.value?.status === 404)) return false
  return entriesError.value.payload.errorType === 'ConflictError' || entriesError.value.payload.errorType === 'NotFoundError'
})
const staleMessage = computed(() => {
  const status = entriesError.value?.status
  return status === 409
    ? '快照创建已超过 10 分钟，为避免数据不完整，请重新创建。'
    : '快照不存在或已被新的刷新替换，请重新创建。'
})

/** 记分牌第三格的筛选摘要，只复述地址栏里已有的条件，每个条件一段。 */
const activeFilters = computed(() => logFilterSummary(list.value))

/** 空库且没有筛选条件：区别于「筛选无结果」，只对当前查询的完整结果下结论。 */
const emptyWithoutFilters = computed(() => settled.value && !filtered.value && data.value?.total === 0)

async function writeQuery(next: Partial<LogListQuery>): Promise<void> {
  // 等待 replace 落地再返回：连续两次写回（如刷新快照先回第 1 页、再回落失效操作）时，
  // 后一次要基于前一次之后的地址栏状态合并，否则旧页码会被写回。
  await router.replace({ query: toLogLocationQuery({ ...list.value, ...next }) })
}

/** 时间范围与文本编号点「查询」提交；任何筛选生效都回到第 1 页。 */
function applyFilters(draft: LogFilterDraft): void {
  void writeQuery({ start: draft.start, end: draft.end, actorId: draft.actorId, requestId: draft.requestId, page: 1 })
}

/** 级别与操作下拉 change 即生效；操作不在新快照的 operations 列表时静默回落由 parseLogQuery 兜住。 */
function applySelect(change: { level?: LogLevel } | { operation: string }): void {
  if ('operation' in change) {
    void writeQuery({ operation: change.operation, page: 1 })
  } else {
    void writeQuery({ level: change.level, page: 1 })
  }
}

function clearFilters(): void {
  void writeQuery({ start: '', end: '', level: undefined, operation: '', actorId: '', requestId: '', page: 1 })
}

function changePage(page: number): void {
  void writeQuery({ page })
}

function changePageSize(pageSize: number): void {
  void writeQuery({ pageSize, page: 1 })
}
</script>
