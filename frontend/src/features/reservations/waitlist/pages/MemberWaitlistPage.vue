<template>
  <div class="page">
    <!-- 只有替换式错误态才撤掉记分牌；后台刷新失败时表格与分页都保留。翻页或改条件期间先给骨架条 -->
    <Scoreboard
      v-if="!isError || settled"
      label="候补"
      unit="条"
      :total="settled && data ? data.total : null"
      :page="list.page"
      :page-size="list.pageSize"
      :filters="activeFilters"
    />

    <form class="filters waitlist-filters" aria-label="筛选候补记录" @submit.prevent>
      <div class="seg" role="group" aria-label="候补状态">
        <button
          v-for="option in STATUS_OPTIONS"
          :key="option.value"
          type="button"
          :aria-pressed="list.status === option.value"
          @click="select(option.value)"
        >{{ option.label }}</button>
      </div>
      <span class="btns">
        <button v-if="filtered" type="button" class="btn btn-quiet" @click="clearAllFilters">清除筛选</button>
      </span>
    </form>

    <!-- 本页是加入候补待核实记录的处理页，外壳横幅在这里不出现，面板由页面自己画 -->
    <NoticeBar
      v-for="entry in pendingEntries"
      :key="entry.record.requestId"
      variant="warn"
      :title="pendingSpecs.join_waitlist.label"
    >
      <p>{{ pendingSpecs.join_waitlist.describe(entry.record.input) }}的候补提交结果还没有核实。再查一次只做查询，不会重复提交。</p>
      <p v-if="entry.note === 'notFound'">刚刚查询过，还没有查到这次提交的结果，可以稍后再查。</p>
      <p v-else-if="entry.note === 'failed'">暂时无法查询，请稍后再试。</p>
      <template #actions>
        <button type="button" class="btn btn-secondary" :disabled="entry.checking" @click="verifyEntry(entry)">
          {{ entry.checking ? '正在查询…' : '再查一次' }}
        </button>
      </template>
    </NoticeBar>

    <!-- 退出候补没有请求编号，结果未知按候补编号重读详情比对状态 -->
    <NoticeBar v-if="leaveVerify" variant="warn" title="退出结果待核实">
      <p v-if="leaveVerify.note === 'failed'">暂时无法确认退出结果，请稍后再查。</p>
      <p v-else>刚刚查询过，这条候补仍在队列中。</p>
      <template #actions>
        <button type="button" class="btn btn-secondary" :disabled="leaveVerify.checking" @click="verifyLeave()">
          {{ leaveVerify.checking ? '正在查询…' : '再查一次' }}
        </button>
      </template>
    </NoticeBar>

    <NoticeBar v-if="notice" :variant="notice.variant"><p>{{ notice.text }}</p></NoticeBar>

    <LoadingState v-if="isPending" message="正在加载候补记录…" />
    <ErrorState
      v-else-if="isError && !settled"
      title="候补记录加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <ErrorState
        v-if="isError"
        title="候补记录刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <!-- 空状态只对当前查询的完整结果下结论；翻页或改条件期间拿到的还是上一页的占位数据 -->
      <EmptyState v-if="settled && data.items.length === 0" :title="emptyTitle" :message="emptyMessage">
        <template #actions>
          <button v-if="filtered" type="button" class="btn btn-secondary" @click="clearAllFilters">清除筛选</button>
          <RouterLink v-else class="btn btn-primary" to="/sessions">去课程安排</RouterLink>
        </template>
      </EmptyState>
      <template v-else>
        <div class="table-block">
          <span v-if="isFetching" class="updating" role="status">正在更新…</span>
          <div class="sheet">
            <WaitlistTable :rows="data.items" mode="member" @leave="askLeave" />
          </div>
        </div>
        <PaginationBar
          :page="data.page"
          :page-size="data.pageSize"
          :total="data.total"
          noun="条候补"
          :page-size-options="PAGE_SIZES"
          @update:page="changePage"
          @update:page-size="changePageSize"
        />
      </template>
    </template>
    <p class="footnote">候补期间不占用课包课节，转正为预约时才占用。时间按浏览器时区显示。</p>

    <BookingCancelDialog
      :open="leaveTarget !== null"
      title="退出候补？"
      :lines="leaveLines"
      :pending="leavePending"
      pending-label="正在退出…"
      confirm-label="退出候补"
      :error="leaveError"
      @update:open="onLeaveDialogOpen"
      @confirm="confirmLeave"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import { pendingSpecs } from '../../../../app/pendingOperations'
import EmptyState from '../../../../shared/components/EmptyState.vue'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../../shared/components/NoticeBar.vue'
import PaginationBar from '../../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../../shared/components/Scoreboard.vue'
import { ApiError, isUnknownOutcome, loadFailureMessage } from '../../../../shared/api/errors'
import { formatDateTime } from '../../../../shared/format'
import type { PendingCommand } from '../../../../shared/pendingCommands'
import BookingCancelDialog from '../../../reservations/components/BookingCancelDialog.vue'
import { invalidWaitlistResponse, isWaitlistPage, isWaitlistView, useWaitlistApi, waitlistErrorText, waitlistJoinedText, type WaitlistView } from '../api'
import WaitlistTable from '../components/WaitlistTable.vue'
import { WAITLIST_STATUS_LABELS } from '../components/WaitlistStatusBadge.vue'
import {
  PAGE_SIZES, hasWaitlistFilters, parseWaitlistListQuery, toWaitlistListParams, toWaitlistLocationQuery,
  type WaitlistListQuery,
} from '../listQuery'

/**
 * 会员的我的候补：按状态筛选查看本人候补的位置与历史，排队中的记录可以退出。
 * 加入候补的结果未知记录在本页核实（按请求编号查询，不重发加入）；
 * 退出候补没有请求编号：结果未知时按候补编号重读详情比对状态，不重发退出。
 * 转正不是用户操作：本页只读展示状态，转正结果经站内通知告知。
 */
const api = useWaitlistApi()
const queryClient = useQueryClient()
const route = useRoute()
const router = useRouter()
const { auth, pendingCommands } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页并清空缓存，账号只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'

const STATUS_OPTIONS: ReadonlyArray<{ value: WaitlistListQuery['status']; label: string }> = [
  { value: 'all', label: '全部' },
  { value: 'waiting', label: '排队中' },
  { value: 'promoted', label: '已转正' },
  { value: 'cancelled', label: '已退出' },
  { value: 'closed', label: '已关闭' },
]

/** 筛选与分页从地址栏解析；无效值静默回落，不报错。 */
const list = computed<WaitlistListQuery>(() => parseWaitlistListQuery(route.query, 'member'))
const filtered = computed(() => hasWaitlistFilters(list.value, 'member'))
const params = computed(() => toWaitlistListParams(list.value, 'member'))
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['waitlist', owner, params],
  queryFn: async ({ queryKey, signal }) => {
    const requested = queryKey[2] as ReturnType<typeof toWaitlistListParams>
    const page = await api.listWaitlist(requested, signal)
    if (!isWaitlistPage(page)) throw invalidWaitlistResponse()
    return page
  },
  placeholderData: keepPreviousData,
})

/** 当前查询已经拿到自己的结果；翻页或改条件期间 data 是上一页的占位数据，不能拿它下「空」「越界」这类结论。 */
const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)

/** 地址栏里的页码超出范围时回到第 1 页；只对当前查询的完整结果生效，占位的空结果不算。 */
watch(data, (value) => {
  if (value && settled.value && value.items.length === 0 && list.value.page > 1) writeQuery({ page: 1 })
}, { immediate: true })

/** 记分牌第三格的筛选摘要，只复述地址栏里已有的条件。 */
const activeFilters = computed(() => (
  list.value.status === 'all' ? [] : [`状态 ${WAITLIST_STATUS_LABELS[list.value.status]}`]
))

const emptyTitle = computed(() => (filtered.value ? '这个筛选条件下没有候补记录' : '还没有候补记录'))
const emptyMessage = computed(() => (filtered.value
  ? '换个状态再查，或清除筛选查看全部。'
  : '满员课次加入候补后，记录会显示在这里。'))

function writeQuery(next: Partial<WaitlistListQuery>): void {
  void router.replace({ query: toWaitlistLocationQuery({ ...list.value, ...next }, 'member') })
}

/** 状态分段点击立即生效，回到第 1 页。 */
function select(status: WaitlistListQuery['status']): void {
  writeQuery({ status, page: 1 })
}

function clearAllFilters(): void {
  writeQuery({ status: 'all', page: 1 })
}

function changePage(page: number): void {
  writeQuery({ page })
}

function changePageSize(pageSize: number): void {
  writeQuery({ pageSize, page: 1 })
}

/** 顶部提示条：成功结论与明确被拒的说明。 */
const notice = ref<{ variant: 'ok' | 'warn' | 'err'; text: string } | null>(null)

/** 后端要求回登录页或退出到服务不可用页的错误：全局处理器已接手，页面不再提示。 */
function handledGlobally(error: unknown): boolean {
  return error instanceof ApiError && (error.payload.action === 'login' || error.payload.action === 'exit')
}

/** 退出与核实后的缓存失效：候补列表、该条详情与课次候补人数（退出会牵动队首）。 */
function invalidateAfterLeave(waitlistId: string, sessionId: string): void {
  void queryClient.invalidateQueries({ queryKey: ['waitlist'] })
  void queryClient.invalidateQueries({ queryKey: ['waitlistEntry', owner, waitlistId] })
  void queryClient.invalidateQueries({ queryKey: ['sessionWaitlistSummary', owner, sessionId] })
}

// ===== 加入候补的待核实记录：本页是处理页 =====

interface PendingEntry {
  record: PendingCommand
  /** 核实说明：unchecked 还没有查询结论，notFound 查到「没有记录」，failed 查询本身失败。 */
  note: 'unchecked' | 'notFound' | 'failed'
  checking: boolean
}

const pendingEntries = ref<PendingEntry[]>([])

/** 进入页面时恢复本账号的加入候补待核实记录（横幅「去处理」或刷新后进来），逐条自动查询一次。 */
for (const command of pendingCommands.listFor(owner)) {
  if (command.operation !== 'join_waitlist') continue
  // 条目必须是响应式代理：核实流程直接改 checking 与 note，改在原始对象上不会触发面板重渲染。
  const entry = reactive<PendingEntry>({ record: command, note: 'unchecked', checking: false })
  pendingEntries.value.push(entry)
  void verifyEntry(entry)
}

function removeEntry(entry: PendingEntry): void {
  pendingCommands.remove(owner, { operation: entry.record.operation, requestId: entry.record.requestId })
  pendingEntries.value = pendingEntries.value.filter(item => item !== entry)
}

/** 按请求编号核实一次：查到给加入结论并清除记录；查不到保持未确认，不重发命令。 */
async function verifyEntry(entry: PendingEntry): Promise<void> {
  if (entry.checking) return
  entry.checking = true
  try {
    const view = await api.getWaitlistByRequest(entry.record.requestId)
    if (!isWaitlistView(view)) {
      entry.note = 'failed'
      return
    }
    removeEntry(entry)
    invalidateAfterLeave(view.id, view.sessionId)
    notice.value = { variant: 'ok', text: `服务端记录：${waitlistJoinedText(view)}` }
  } catch (caught) {
    if (handledGlobally(caught)) return
    if (caught instanceof ApiError && caught.status === 409) {
      // 编号被别的操作占用：这份记录已无法核实，清掉。
      removeEntry(entry)
      notice.value = { variant: 'err', text: caught.payload.message }
      return
    }
    if (caught instanceof ApiError && caught.status === 404) entry.note = 'notFound'
    else entry.note = 'failed'
  } finally {
    entry.checking = false
  }
}

// ===== 退出候补 =====

const leaveTarget = ref<WaitlistView | null>(null)
const leavePending = ref(false)
const leaveError = ref<string | null>(null)

const leaveLines = computed<readonly string[]>(() => {
  const row = leaveTarget.value
  if (!row) return []
  return [
    `课次编号 ${row.sessionId}`,
    `加入时刻 ${formatDateTime(row.joinedAt) ?? '—'}`,
    '退出后释放候补位置，重新加入将排到队尾。',
  ]
})

function askLeave(row: WaitlistView): void {
  // 已有退出请求在途时不再开新对话框：上一个请求的迟到拒绝会落在针对另一行的对话框里。
  if (leavePending.value) return
  leaveTarget.value = row
  leaveError.value = null
}

/** 对话框被关闭（Esc、遮罩、「再想想」）时收起目标。 */
function onLeaveDialogOpen(open: boolean): void {
  if (!open) leaveTarget.value = null
}

async function confirmLeave(): Promise<void> {
  const row = leaveTarget.value
  if (!row || leavePending.value) return
  leavePending.value = true
  leaveError.value = null
  let view: unknown
  try {
    view = await api.leaveWaitlist(row.id)
  } catch (caught) {
    leavePending.value = false
    if (handledGlobally(caught)) return
    if (isUnknownOutcome(caught) || !(caught instanceof ApiError)) {
      // 结果未知：不重发退出，按候补编号重读详情比对状态。
      startLeaveVerify(row)
      return
    }
    leaveError.value = waitlistErrorText(caught)
    // 状态类拒绝说明候补当前状态已变：刷新列表让背景数据跟上。
    void queryClient.invalidateQueries({ queryKey: ['waitlist'] })
    return
  }
  leavePending.value = false
  // 2xx 但响应体不是合同形状的候补对象：结果按未知处理，不当作已退出。
  if (!isWaitlistView(view)) {
    startLeaveVerify(row)
    return
  }
  leaveTarget.value = null
  invalidateAfterLeave(row.id, row.sessionId)
  notice.value = { variant: 'ok', text: '已退出候补。' }
}

/** 退出结果未知：按候补编号重读详情比对 status，不重发退出。 */
const leaveVerify = ref<{ waitlistId: string; sessionId: string; note: 'unchecked' | 'failed'; checking: boolean } | null>(null)

function startLeaveVerify(row: WaitlistView): void {
  leaveTarget.value = null
  leaveVerify.value = { waitlistId: row.id, sessionId: row.sessionId, note: 'unchecked', checking: false }
  void verifyLeave()
}

async function verifyLeave(): Promise<void> {
  const state = leaveVerify.value
  if (!state || state.checking) return
  state.checking = true
  try {
    const view = await api.getWaitlist(state.waitlistId)
    // 响应到达时面板可能已换成另一条候补的核实：不是发起查询的那一条就不动当前面板。
    if (leaveVerify.value !== state) return
    if (!isWaitlistView(view)) {
      state.note = 'failed'
      return
    }
    if (view.status === 'waiting') {
      // 仍在队列中：只陈述查询结论，不声称失败，也不提供重发；面板保留供「再查一次」。
      state.note = 'unchecked'
      return
    }
    leaveVerify.value = null
    invalidateAfterLeave(state.waitlistId, state.sessionId)
    if (view.status === 'cancelled') {
      notice.value = { variant: 'ok', text: '服务端记录：已退出候补。' }
    } else {
      notice.value = { variant: 'warn', text: `服务端记录：该候补当前状态为「${WAITLIST_STATUS_LABELS[view.status]}」。` }
    }
  } catch (caught) {
    if (handledGlobally(caught)) return
    if (leaveVerify.value !== state) return
    state.note = 'failed'
  } finally {
    if (leaveVerify.value === state) state.checking = false
  }
}
</script>
