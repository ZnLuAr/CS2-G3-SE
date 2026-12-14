<template>
  <div class="page">
    <!-- 只有替换式错误态才撤掉记分牌；后台刷新失败时表格与分页都保留。翻页或改条件期间先给骨架条 -->
    <Scoreboard
      v-if="!isError || settled"
      label="预约"
      unit="条"
      :total="settled && data ? data.total : null"
      :page="list.page"
      :page-size="list.pageSize"
      :filters="activeFilters"
    />

    <form class="filters booking-filters" aria-label="筛选预约记录" @submit.prevent="applyFilters">
      <div class="field field--date">
        <label class="field__label" for="booking-filter-start">开始日期</label>
        <input
          id="booking-filter-start"
          v-model="draftStart"
          class="input"
          type="date"
          :aria-invalid="dateError ? true : undefined"
          :aria-describedby="dateError ? 'booking-filter-date-error' : undefined"
        />
      </div>
      <div class="field field--date">
        <label class="field__label" for="booking-filter-end">结束日期</label>
        <input
          id="booking-filter-end"
          v-model="draftEnd"
          class="input"
          type="date"
          :aria-invalid="dateError ? true : undefined"
          :aria-describedby="dateError ? 'booking-filter-date-error' : undefined"
        />
      </div>
      <div class="seg" role="group" aria-label="预约状态">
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
        <button type="submit" class="btn btn-secondary">查询</button>
      </span>
      <p v-if="dateError === 'missing'" id="booking-filter-date-error" class="field__error" role="alert">请同时填写开始日期和结束日期。</p>
      <p v-else-if="dateError === 'order'" id="booking-filter-date-error" class="field__error" role="alert">结束日期不能早于开始日期。</p>
      <p v-else-if="dateError === 'maxDay'" id="booking-filter-date-error" class="field__error" role="alert">起止日期不能都是 9999-12-31，请选更早的日期。</p>
    </form>

    <!-- 本页是预约与取消待核实记录的处理页，外壳横幅在这里不出现，面板由页面自己画 -->
    <NoticeBar
      v-for="entry in pendingEntries"
      :key="entry.record.requestId"
      variant="warn"
      :title="specOf(entry.record.operation).label"
    >
      <p>{{ specOf(entry.record.operation).describe(entry.record.input) }}，提交结果还没有核实。再查一次只做查询，不会重复提交。</p>
      <p v-if="entry.note === 'notFound'">刚刚查询过，还没有查到这次提交的结果，可以稍后再查。</p>
      <p v-else-if="entry.note === 'failed'">暂时无法查询，请稍后再试。</p>
      <template #actions>
        <button type="button" class="btn btn-secondary" :disabled="entry.checking" @click="verifyEntry(entry)">
          {{ entry.checking ? '正在查询…' : '再查一次' }}
        </button>
      </template>
    </NoticeBar>

    <!-- 签到没有请求编号，结果未知按预约编号重读详情比对状态；对象在发起时从点击的行记下，不另发请求 -->
    <NoticeBar v-if="checkInVerify" variant="warn" title="签到结果待核实">
      <p>{{ checkInVerify.subject }}的签到，提交结果还没有核实。再查一次只做查询，不会重复签到。</p>
      <p v-if="checkInVerify.note === 'failed'">暂时无法确认签到结果，请稍后再查。</p>
      <p v-else>刚刚查询过，还没有查到已签到的记录。</p>
      <template #actions>
        <button type="button" class="btn btn-secondary" :disabled="checkInVerify.checking" @click="verifyCheckIn()">
          {{ checkInVerify.checking ? '正在查询…' : '再查一次' }}
        </button>
      </template>
    </NoticeBar>

    <NoticeBar v-if="notice" :variant="notice.variant"><p>{{ notice.text }}</p></NoticeBar>

    <LoadingState v-if="isPending" message="正在加载预约记录…" />
    <ErrorState
      v-else-if="isError && !settled"
      title="预约记录加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <ErrorState
        v-if="isError"
        title="预约记录刷新失败"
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
            <BookingTable :rows="data.items" mode="member" @cancel="askCancel" @check-in="askCheckIn" />
          </div>
        </div>
        <PaginationBar
          :page="data.page"
          :page-size="data.pageSize"
          :total="data.total"
          noun="条预约"
          :page-size-options="PAGE_SIZES"
          @update:page="changePage"
          @update:page-size="changePageSize"
        />
      </template>
    </template>
    <p class="footnote">时间按浏览器时区显示；日期筛选按门店营业时区计算。</p>

    <BookingCancelDialog
      :open="cancelTarget !== null"
      title="取消预约"
      :lines="cancelLines"
      :pending="cancelPending"
      :error="cancelError"
      @update:open="onCancelDialogOpen"
      @confirm="confirmCancel"
    />

    <ConfirmDialog
      v-if="checkInTarget"
      v-model:open="checkInOpen"
      title="确认到场签到？"
      :message="checkInMessage"
      confirm-label="签到"
      @confirm="confirmCheckIn"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import EmptyState from '../../../shared/components/EmptyState.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import PaginationBar from '../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../shared/components/Scoreboard.vue'
import { ApiError, isUnknownOutcome, loadFailureMessage } from '../../../shared/api/errors'
import type { PendingCommand } from '../../../shared/pendingCommands'
import { newRequestId } from '../../../shared/requests'
import { BOOKING_STATUS_LABELS } from '../components/BookingStatusBadge.vue'
import BookingCancelDialog from '../components/BookingCancelDialog.vue'
import BookingTable from '../components/BookingTable.vue'
import { bookingErrorText, invalidBookingResponse, isBookingPage, isBookingView, useReservationsApi, type BookingView } from '../api'
import {
  isCalendarDate, PAGE_SIZES, hasBookingFilters, parseBookingListQuery,
  toBookingListParams, toBookingLocationQuery,
  type BookingListQuery,
} from '../listQuery'
import { sessionTimeParts } from '../../courses/sessions/sessionFormat'

/**
 * 会员的我的预约：列表、按状态与日期筛选、取消预约与到场签到。
 * 筛选与分页以地址栏为准；本页同时是预约与取消待核实记录的处理页。
 */
const api = useReservationsApi()
const queryClient = useQueryClient()
const route = useRoute()
const router = useRouter()
const { auth, pendingCommands, pendingSpecs } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页并清空缓存，账号只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'

const STATUS_OPTIONS: ReadonlyArray<{ value: BookingListQuery['status']; label: string }> = [
  { value: 'all', label: '全部' },
  { value: 'reserved', label: '已预约' },
  { value: 'checked_in', label: '已签到' },
  { value: 'completed', label: '已完成' },
  { value: 'cancelled', label: '已取消' },
  { value: 'no_show', label: '缺席' },
]

/** 筛选与分页从地址栏解析；无效值静默回落，不报错。 */
const list = computed<BookingListQuery>(() => parseBookingListQuery(route.query, 'member'))
const filtered = computed(() => hasBookingFilters(list.value, 'member'))
const params = computed(() => toBookingListParams(list.value, 'member'))
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['bookings', owner, params],
  queryFn: async ({ queryKey, signal }) => {
    const requested = queryKey[2] as ReturnType<typeof toBookingListParams>
    const page = await api.listBookings(requested, signal)
    if (!isBookingPage(page)) throw invalidBookingResponse()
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
const activeFilters = computed(() => {
  const parts: string[] = []
  if (list.value.start && list.value.end) parts.push(`${list.value.start} 至 ${list.value.end}`)
  if (list.value.status !== 'all') parts.push(`状态 ${BOOKING_STATUS_LABELS[list.value.status]}`)
  return parts
})

const emptyTitle = computed(() => (filtered.value ? '这个筛选条件下没有预约记录' : '还没有预约记录'))
const emptyMessage = computed(() => {
  if (filtered.value) return '换个状态或日期再查，或清除筛选查看全部。'
  const base = '从课程安排里选一节有余位的课次预约，记录会显示在这里。'
  // 列表为空但还有预约或取消的待核实记录：先核实再决定是否重新预约，避免对着未知结果重复提交。
  return pendingEntries.value.length > 0 ? `${base}刚提交的预约还没有核实，核实后再决定是否重新预约。` : base
})

function writeQuery(next: Partial<BookingListQuery>): void {
  void router.replace({ query: toBookingLocationQuery({ ...list.value, ...next }, 'member') })
}

// 日期草稿：点「查询」提交时生效；地址栏变化（前进后退、清除筛选）时同步回输入框。
const draftStart = ref(list.value.start)
const draftEnd = ref(list.value.end)
watch(() => [list.value.start, list.value.end], ([nextStart, nextEnd]) => {
  draftStart.value = nextStart
  draftEnd.value = nextEnd
})

// 起止都是最大日期 9999-12-31 时窗口发不出去（结束日期无法再加一天），按校验错误处理。
const dateError = computed((): 'missing' | 'order' | 'maxDay' | null => {
  if (draftStart.value === '' && draftEnd.value === '') return null
  if (draftStart.value === '' || draftEnd.value === '') return 'missing'
  if (!isCalendarDate(draftStart.value) || !isCalendarDate(draftEnd.value)) return null
  if (draftStart.value > draftEnd.value) return 'order'
  if (draftStart.value === '9999-12-31' && draftEnd.value === '9999-12-31') return 'maxDay'
  return null
})

/** 日期在点「查询」提交时生效；状态分段点击立即生效；任何变化都回到第 1 页。 */
function applyFilters(): void {
  if (dateError.value !== null) return
  writeQuery({ start: draftStart.value, end: draftEnd.value, page: 1 })
}

function select(status: BookingListQuery['status']): void {
  if (dateError.value !== null) return
  writeQuery({ status, page: 1 })
}

/** 清除筛选前先清掉输入框里的日期草稿：地址栏变化后的 watch 只同步已提交的值，未提交的草稿要显式清。 */
function clearAllFilters(): void {
  draftStart.value = ''
  draftEnd.value = ''
  writeQuery({ start: '', end: '', status: 'all', page: 1 })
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

/** 预约与取消成功后的缓存失效：列表、详情、课次详情与课表、课次名单（余位与占用变化）。 */
function invalidateAfterWrite(bookingId: string, sessionId: string): void {
  void queryClient.invalidateQueries({ queryKey: ['bookings'] })
  void queryClient.invalidateQueries({ queryKey: ['booking', owner, bookingId] })
  void queryClient.invalidateQueries({ queryKey: ['courseSession', owner, sessionId] })
  void queryClient.invalidateQueries({ queryKey: ['courseSessions'] })
  void queryClient.invalidateQueries({ queryKey: ['sessionBookings'] })
}

function invalidateCheckIn(bookingId: string): void {
  void queryClient.invalidateQueries({ queryKey: ['bookings'] })
  void queryClient.invalidateQueries({ queryKey: ['booking', owner, bookingId] })
  void queryClient.invalidateQueries({ queryKey: ['sessionBookings'] })
}

// ===== 待核实记录（预约与取消）：本页是处理页 =====

interface PendingEntry {
  record: PendingCommand
  /** 核实说明：unchecked 还没有查询结论，notFound 查到「没有记录」，failed 查询本身失败。 */
  note: 'unchecked' | 'notFound' | 'failed'
  checking: boolean
}

const pendingEntries = ref<PendingEntry[]>([])

function specOf(operation: PendingCommand['operation']) {
  return pendingSpecs[operation]
}

/** 进入页面时恢复本账号的预约与取消待核实记录（横幅「去处理」或刷新后进来），逐条自动查询一次。 */
for (const command of pendingCommands.listFor(owner)) {
  if (command.operation !== 'book' && command.operation !== 'cancel_booking') continue
  // 条目必须是响应式代理：核实流程直接改 checking 与 note，改在原始对象上不会触发面板重渲染。
  const entry = reactive<PendingEntry>({ record: command, note: 'unchecked', checking: false })
  pendingEntries.value.push(entry)
  void verifyEntry(entry)
}

/** 存待核实记录：存不下来（浏览器存储不可用）就不进入核实流程，给出说明。 */
function savePendingRecord(command: PendingCommand): boolean {
  try {
    pendingCommands.save(owner, command)
  } catch {
    notice.value = { variant: 'err', text: '浏览器存储不可用，无法记录本次请求编号。请允许本站使用站点存储后刷新页面再试。' }
    return false
  }
  return true
}

function removeEntry(entry: PendingEntry): void {
  pendingCommands.remove(owner, { operation: entry.record.operation, requestId: entry.record.requestId })
  pendingEntries.value = pendingEntries.value.filter(item => item !== entry)
}

/** 按请求编号核实一次：查到按操作与状态给出结论并清除记录；查不到保持未确认，不重发命令。 */
async function verifyEntry(entry: PendingEntry): Promise<void> {
  if (entry.checking) return
  entry.checking = true
  try {
    const view = await api.getBookingByRequest(entry.record.requestId)
    if (!isBookingView(view)) {
      entry.note = 'failed'
      return
    }
    removeEntry(entry)
    invalidateAfterWrite(view.id, view.session.id)
    notice.value = { variant: 'ok', text: resolveText(entry.record.operation, view) }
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

/** 核实结论的文字：预约生效、取消生效；状态与预期不符时只陈述服务端现状。 */
function resolveText(operation: PendingCommand['operation'], view: BookingView): string {
  if (operation === 'book' && view.status === 'reserved') return '预约已生效。'
  if (operation === 'cancel_booking' && view.status === 'cancelled') return '预约已取消。'
  return `服务端记录：该预约当前状态为「${BOOKING_STATUS_LABELS[view.status]}」。`
}

// ===== 取消预约 =====

const cancelTarget = ref<BookingView | null>(null)
const cancelPending = ref(false)
const cancelError = ref<string | null>(null)

const cancelLines = computed<readonly string[]>(() => {
  const row = cancelTarget.value
  if (!row) return []
  const time = sessionTimeParts(row.session.startsAt, row.session.endsAt)
  return [`课程《${row.session.courseName}》`, `时间 ${time.date} ${time.time}`, '取消后释放课包占用，课节不扣除。']
})

function askCancel(row: BookingView): void {
  // 已有取消请求在途时不再开新对话框：上一个请求的迟到拒绝会落在针对另一行的对话框里。
  if (cancelPending.value) return
  cancelTarget.value = row
  cancelError.value = null
}

/** 对话框被关闭（Esc、遮罩、「再想想」）时收起目标。 */
function onCancelDialogOpen(open: boolean): void {
  if (!open) cancelTarget.value = null
}

async function confirmCancel(): Promise<void> {
  const row = cancelTarget.value
  if (!row || cancelPending.value) return
  cancelPending.value = true
  cancelError.value = null
  const requestId = newRequestId()
  let view: unknown
  try {
    view = await api.cancelBooking(row.id, requestId)
  } catch (caught) {
    cancelPending.value = false
    if (handledGlobally(caught)) return
    if (isUnknownOutcome(caught) || !(caught instanceof ApiError)) {
      // 结果未知：不重发，记一条待核实记录，交给面板按编号核实。
      startUnknownCancel(row.id, requestId)
      return
    }
    cancelError.value = bookingErrorText(caught)
    // 状态类拒绝说明预约当前状态已变：刷新列表让背景数据跟上。
    void queryClient.invalidateQueries({ queryKey: ['bookings'] })
    return
  }
  cancelPending.value = false
  // 2xx 但响应体不是合同形状的预约对象：结果按未知处理，不当作已取消。
  if (!isBookingView(view)) {
    startUnknownCancel(row.id, requestId)
    return
  }
  cancelTarget.value = null
  invalidateAfterWrite(row.id, row.session.id)
  notice.value = { variant: 'ok', text: '预约已取消。' }
}

function startUnknownCancel(bookingId: string, requestId: string): void {
  cancelTarget.value = null
  cancelPending.value = false
  const command: PendingCommand = {
    requestId,
    operation: 'cancel_booking',
    input: { bookingId },
    savedAt: new Date().toISOString(),
  }
  if (!savePendingRecord(command)) return
  const entry = reactive<PendingEntry>({ record: command, note: 'unchecked', checking: false })
  pendingEntries.value.push(entry)
  void verifyEntry(entry)
}

// ===== 到场签到 =====

const checkInTarget = ref<BookingView | null>(null)
const checkInOpen = ref(false)
const checkInPending = ref(false)

const checkInMessage = computed(() => {
  const row = checkInTarget.value
  if (!row) return ''
  const time = sessionTimeParts(row.session.startsAt, row.session.endsAt)
  return `课程《${row.session.courseName}》，时间 ${time.date} ${time.time}。`
})

function askCheckIn(row: BookingView): void {
  checkInTarget.value = row
  checkInOpen.value = true
}

async function confirmCheckIn(): Promise<void> {
  const row = checkInTarget.value
  if (!row || checkInPending.value) return
  checkInPending.value = true
  let view: unknown
  try {
    view = await api.checkIn(row.id)
  } catch (caught) {
    checkInPending.value = false
    checkInTarget.value = null
    checkInOpen.value = false
    if (handledGlobally(caught)) return
    if (isUnknownOutcome(caught) || !(caught instanceof ApiError)) {
      // 结果未知：按预约编号重读详情比对状态，不重发签到。
      startCheckInVerify(row)
      return
    }
    notice.value = { variant: 'err', text: bookingErrorText(caught) }
    void queryClient.invalidateQueries({ queryKey: ['bookings'] })
    return
  }
  checkInPending.value = false
  checkInTarget.value = null
  checkInOpen.value = false
  // 2xx 但响应体不是合同形状的预约对象：结果按未知处理。
  if (!isBookingView(view)) {
    startCheckInVerify(row)
    return
  }
  invalidateCheckIn(row.id)
  notice.value = { variant: 'ok', text: '已签到。' }
}

/** 签到没有请求编号，结果未知按预约编号重读详情比对 status === 'checked_in'；subject 是发起时记下的对象描述。 */
const checkInVerify = ref<{ bookingId: string; subject: string; note: 'unchecked' | 'failed'; checking: boolean } | null>(null)

function startCheckInVerify(row: BookingView): void {
  const time = sessionTimeParts(row.session.startsAt, row.session.endsAt)
  checkInVerify.value = {
    bookingId: row.id,
    subject: `课程《${row.session.courseName}》，时间 ${time.date} ${time.time}`,
    note: 'unchecked',
    checking: false,
  }
  void verifyCheckIn()
}

async function verifyCheckIn(): Promise<void> {
  const state = checkInVerify.value
  if (!state || state.checking) return
  state.checking = true
  try {
    const view = await api.getBooking(state.bookingId)
    // 响应到达时面板可能已换成另一条预约的核实：不是发起查询的那一条就不动当前面板。
    if (checkInVerify.value !== state) return
    if (!isBookingView(view)) {
      state.note = 'failed'
      return
    }
    checkInVerify.value = null
    if (view.status === 'checked_in') {
      invalidateCheckIn(state.bookingId)
      notice.value = { variant: 'ok', text: `预约 ${state.bookingId} 已签到。` }
    } else {
      notice.value = { variant: 'warn', text: `服务端记录：预约 ${state.bookingId} 当前状态为「${BOOKING_STATUS_LABELS[view.status]}」。` }
    }
  } catch (caught) {
    if (handledGlobally(caught)) return
    if (checkInVerify.value !== state) return
    state.note = 'failed'
  } finally {
    if (checkInVerify.value === state) state.checking = false
  }
}
</script>
