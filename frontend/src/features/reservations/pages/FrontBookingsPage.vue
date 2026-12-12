<template>
  <div class="page">
    <!-- 顶部提示条：成功结论与明确被拒的说明；本页的待核实记录不进全局横幅（前台代操作按当前账号内联核实），面板也在页面自己画 -->
    <NoticeBar v-if="notice" :variant="notice.variant"><p>{{ notice.text }}</p></NoticeBar>

    <NoticeBar
      v-for="entry in pendingEntries"
      :key="entry.requestId"
      variant="warn"
      :title="entry.operation === 'join_waitlist' ? '候补结果待核实' : entry.operation === 'book' ? '预约结果待核实' : '取消预约结果待核实'"
    >
      <p>{{ entry.subject }}，提交结果还没有核实。再查一次只做查询，不会重复提交。</p>
      <!-- 候补的面板说明去向：候补办理页不会自动定位到这条记录，写明按会员编号查看 -->
      <p v-if="entry.operation === 'join_waitlist'">在候补办理页按会员编号查看这条候补并核实。</p>
      <p v-if="entry.note === 'notFound'">刚刚查询过，还没有查到这次提交的结果，可以稍后再查。</p>
      <p v-else-if="entry.note === 'failed'">暂时无法查询，请稍后再试。</p>
      <template #actions>
        <button type="button" class="btn btn-secondary" :disabled="entry.checking" @click="verifyEntry(entry)">
          {{ entry.checking ? '正在查询…' : '再查一次' }}
        </button>
        <button v-if="entry.operation === 'join_waitlist'" type="button" class="btn btn-secondary" @click="goWaitlistPage">前往候补办理页</button>
        <button v-else type="button" class="btn btn-secondary" @click="refreshList">去列表查看</button>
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

    <div class="booking-layout">
      <!-- 左栏：选会员与代预约表单；未选会员时只有选人面板 -->
      <section class="booking-col" aria-label="代预约办理">
        <MemberPicker
          v-if="!selectedMember"
          :search-members="searchMembers"
          submit-label="查询预约"
          @select="selectMember"
        />
        <p v-else-if="memberLoading" class="loading" role="status">正在查询会员资料…</p>
        <form v-else class="sheet form booking-form" novalidate aria-label="代预约" @submit.prevent="openBookDialog">
          <p class="form__legend">带 * 的为必填项</p>
          <div class="booking-context">
            <span class="num">{{ selectedMember.id }}</span>
            <span>{{ selectedMember.name }}</span>
            <span v-if="selectedMember.status === 'active'" class="badge badge-ok">有效</span>
            <span v-else class="badge badge-muted">已归档</span>
            <button type="button" class="btn btn-secondary" @click="clearMember">更换会员</button>
          </div>
          <FormField id="front-session-id" label="课次编号" required :error="formErrors.sessionId">
            <template #default="{ id, invalid, required, describedby }">
              <input
                :id="id"
                v-model="sessionIdDraft"
                class="input"
                type="text"
                inputmode="numeric"
                name="sessionId"
                autocomplete="off"
                :aria-invalid="invalid"
                :aria-required="required"
                :aria-describedby="describedby"
                @input="clearFieldError('sessionId')"
              />
            </template>
          </FormField>
          <FormField id="front-package-id" label="私教课包编号" required :hint="LESSON_PACKAGE_HINT" :error="formErrors.lessonPackageId">
            <template #default="{ id, invalid, required, describedby }">
              <input
                :id="id"
                v-model="lessonPackageIdDraft"
                class="input"
                type="text"
                inputmode="numeric"
                name="lessonPackageId"
                autocomplete="off"
                :aria-invalid="invalid"
                :aria-required="required"
                :aria-describedby="describedby"
                @input="clearFieldError('lessonPackageId')"
              />
            </template>
          </FormField>
          <div class="form__actions">
            <button type="submit" class="btn btn-primary">代预约</button>
          </div>
        </form>
      </section>

      <!-- 右栏：预约记录列表，筛选与分页以地址栏为准 -->
      <section class="booking-col" aria-label="预约记录">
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
          <div class="field">
            <label class="field__label" for="booking-filter-member">会员编号</label>
            <input
              id="booking-filter-member"
              v-model="draftMemberId"
              class="input"
              type="text"
              inputmode="numeric"
              :aria-invalid="frontErrors.memberId ? true : undefined"
              :aria-describedby="frontErrors.memberId ? 'booking-filter-id-error' : undefined"
              @input="clearFrontError('memberId')"
            />
          </div>
          <div class="field">
            <label class="field__label" for="booking-filter-session">课次编号</label>
            <input
              id="booking-filter-session"
              v-model="draftSessionId"
              class="input"
              type="text"
              inputmode="numeric"
              :aria-invalid="frontErrors.sessionId ? true : undefined"
              :aria-describedby="frontErrors.sessionId ? 'booking-filter-id-error' : undefined"
              @input="clearFrontError('sessionId')"
            />
          </div>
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
          <p v-if="frontErrors.memberId || frontErrors.sessionId" id="booking-filter-id-error" class="field__error" role="alert">
            {{ frontErrors.memberId ?? frontErrors.sessionId }}
          </p>
          <p v-else-if="dateError === 'missing'" id="booking-filter-date-error" class="field__error" role="alert">请同时填写开始日期和结束日期。</p>
          <p v-else-if="dateError === 'order'" id="booking-filter-date-error" class="field__error" role="alert">结束日期不能早于开始日期。</p>
          <p v-else-if="dateError === 'maxDay'" id="booking-filter-date-error" class="field__error" role="alert">起止日期不能都是 9999-12-31，请选更早的日期。</p>
        </form>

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
            </template>
          </EmptyState>
          <template v-else>
            <div class="table-block">
              <span v-if="isFetching" class="updating" role="status">正在更新…</span>
              <div class="sheet">
                <BookingTable :rows="data.items" mode="front" @cancel="askCancel" @check-in="askCheckIn" />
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
      </section>
    </div>

    <BookDialog
      ref="bookDialog"
      :open="bookDialogOpen"
      role="front"
      :member="selectedMember"
      :session-id="pendingInput.sessionId"
      :lesson-package-id="pendingInput.lessonPackageId"
      :pending="bookPending"
      :error="bookError"
      @update:open="onBookDialogOpen"
      @confirm="confirmBook"
    />

    <BookingCancelDialog
      :open="cancelTarget !== null"
      title="取消预约"
      :lines="cancelLines"
      :pending="cancelPending"
      confirm-label="代取消"
      :error="cancelError"
      @update:open="onCancelDialogOpen"
      @confirm="confirmCancel"
    />

    <ConfirmDialog
      v-if="checkInTarget"
      v-model:open="checkInOpen"
      title="确认到场签到？"
      :message="checkInMessage"
      confirm-label="代签到"
      @confirm="confirmCheckIn"
    />

    <!-- 离开确认：代预约内容与待核实记录都没提交完成时，站内离开先问一次 -->
    <ConfirmDialog
      v-model:open="leaveConfirming"
      title="放弃已填写的内容？"
      :message="leaveMessage"
      confirm-label="放弃"
      cancel-label="继续填写"
      danger
      @confirm="resolveLeave(true)"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, onScopeDispose, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import { ApiError, isUnknownOutcome, loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId } from '../../../shared/api/types'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import EmptyState from '../../../shared/components/EmptyState.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import FormField from '../../../shared/components/FormField.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import MemberPicker, { type MemberPickerOption } from '../../../shared/components/MemberPicker.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import PaginationBar from '../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../shared/components/Scoreboard.vue'
import { useLeaveGuard } from '../../../shared/leaveGuard'
import { isMemberView, useMemberApi } from '../../members/api'
import { newRequestId } from '../../../shared/requests'
import { BOOKING_STATUS_LABELS } from '../components/BookingStatusBadge.vue'
import BookingCancelDialog from '../components/BookingCancelDialog.vue'
import BookingTable from '../components/BookingTable.vue'
import BookDialog from '../components/BookDialog.vue'
import { bookingErrorText, invalidBookingResponse, isBookingPage, isBookingView, useReservationsApi, type BookingView } from '../api'
import { isWaitlistView, useWaitlistApi, waitlistErrorText, waitlistJoinedText } from '../waitlist/api'
import {
  isCalendarDate, PAGE_SIZES, hasBookingFilters, parseBookingListQuery,
  toBookingListParams, toBookingLocationQuery,
  type BookingListQuery,
} from '../listQuery'
import { LESSON_PACKAGE_HINT, normalizeBookingInput, type BookingFormErrors } from '../validation'
import { sessionTimeParts } from '../../courses/sessions/sessionFormat'

/**
 * 前台预约办理：为会员代预约、代取消、代签到，并按条件查询预约记录。
 * 左栏选会员与填代预约表单，右栏列表筛选与分页以地址栏为准。
 * 前台代操作的结果不进全局待核实横幅（横幅按账号隔离，语义是「本人业务」），
 * 结果未知时在本页内联面板按请求编号核实，核实只发查询，不重发命令。
 */
const api = useReservationsApi()
const memberApi = useMemberApi()
const waitlistApi = useWaitlistApi()
const queryClient = useQueryClient()
const route = useRoute()
const router = useRouter()
const { auth } = useAppContext()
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

// ===== 右栏：预约记录列表 =====

/** 筛选与分页从地址栏解析；无效值静默回落，不报错。 */
const list = computed<BookingListQuery>(() => parseBookingListQuery(route.query, 'front'))
const filtered = computed(() => hasBookingFilters(list.value, 'front'))
const params = computed(() => toBookingListParams(list.value, 'front'))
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
  if (list.value.memberId) parts.push(`会员 ${list.value.memberId}`)
  if (list.value.sessionId) parts.push(`课次 ${list.value.sessionId}`)
  if (list.value.start && list.value.end) parts.push(`${list.value.start} 至 ${list.value.end}`)
  if (list.value.status !== 'all') parts.push(`状态 ${BOOKING_STATUS_LABELS[list.value.status]}`)
  return parts
})

const emptyTitle = computed(() => (filtered.value ? '这个筛选条件下没有预约记录' : '还没有预约记录'))
const emptyMessage = computed(() => (filtered.value
  ? '换个条件再查，或清除筛选查看全部。'
  : '先选一名会员，再办理预约；办好的记录会显示在这里。'))

function writeQuery(next: Partial<BookingListQuery>): void {
  void router.replace({ query: toBookingLocationQuery({ ...list.value, ...next }, 'front') })
}

// 编号草稿：点「查询」提交时生效；地址栏变化（前进后退、清除筛选）时同步回输入框。
const draftMemberId = ref(list.value.memberId)
const draftSessionId = ref(list.value.sessionId)
watch(() => [list.value.memberId, list.value.sessionId], ([nextMemberId, nextSessionId]) => {
  draftMemberId.value = nextMemberId
  draftSessionId.value = nextSessionId
})

// 日期草稿：点「查询」提交时生效；地址栏变化时同步回输入框。
const draftStart = ref(list.value.start)
const draftEnd = ref(list.value.end)
watch(() => [list.value.start, list.value.end], ([nextStart, nextEnd]) => {
  draftStart.value = nextStart
  draftEnd.value = nextEnd
})

// 起止都是最大日期 9999-12-31 时窗口发不去（结束日期无法再加一天），按校验错误处理。
const dateError = computed((): 'missing' | 'order' | 'maxDay' | null => {
  if (draftStart.value === '' && draftEnd.value === '') return null
  if (draftStart.value === '' || draftEnd.value === '') return 'missing'
  if (!isCalendarDate(draftStart.value) || !isCalendarDate(draftEnd.value)) return null
  if (draftStart.value > draftEnd.value) return 'order'
  if (draftStart.value === '9999-12-31' && draftEnd.value === '9999-12-31') return 'maxDay'
  return null
})

/** 编号筛选的格式校验：填了就要是完整的业务编号，否则查询发出去也会被静默丢弃，用户不知道为什么没生效。 */
const frontErrors = ref<{ memberId?: string; sessionId?: string }>({})

function clearFrontError(field: 'memberId' | 'sessionId'): void {
  frontErrors.value[field] = undefined
}

function validateIdDrafts(): boolean {
  const errors: { memberId?: string; sessionId?: string } = {}
  if (draftMemberId.value !== '' && !isEntityId(draftMemberId.value)) errors.memberId = '会员编号应是不以 0 开头的正整数。'
  if (draftSessionId.value !== '' && !isEntityId(draftSessionId.value)) errors.sessionId = '课次编号应是不以 0 开头的正整数。'
  frontErrors.value = errors
  return errors.memberId === undefined && errors.sessionId === undefined
}

/** 日期与编号在点「查询」提交时生效；状态分段点击立即生效；任何变化都回到第 1 页。 */
function applyFilters(): void {
  if (dateError.value !== null || !validateIdDrafts()) return
  writeQuery({ memberId: draftMemberId.value, sessionId: draftSessionId.value, start: draftStart.value, end: draftEnd.value, page: 1 })
}

function select(status: BookingListQuery['status']): void {
  if (dateError.value !== null) return
  writeQuery({ status, page: 1 })
}

/** 清除筛选前先清掉输入框里的草稿：地址栏变化后的 watch 只同步已提交的值，未提交的草稿要显式清。 */
function clearAllFilters(): void {
  draftMemberId.value = ''
  draftSessionId.value = ''
  draftStart.value = ''
  draftEnd.value = ''
  frontErrors.value = {}
  writeQuery({ memberId: '', sessionId: '', start: '', end: '', status: 'all', page: 1 })
}

function changePage(page: number): void {
  writeQuery({ page })
}

function changePageSize(pageSize: number): void {
  writeQuery({ pageSize, page: 1 })
}

/** 待核实面板的「去列表查看」：只刷新列表缓存，让用户自己在记录里核对。 */
function refreshList(): void {
  void queryClient.invalidateQueries({ queryKey: ['bookings'] })
}

/** 候补待核实面板的「前往候补办理页」：先失效候补列表缓存再跳转，那边的队列按会员编号可查到这笔结果。 */
function goWaitlistPage(): void {
  void queryClient.invalidateQueries({ queryKey: ['waitlist'] })
  void router.push('/front/waitlist')
}

// ===== 左栏：选会员与代预约 =====

/** 已选会员：编号、姓名与有效状态；选人面板收起后显示在表单上方。 */
const selectedMember = ref<{ id: string; name: string; status: 'active' | 'archived' } | null>(null)
const memberLoading = ref(false)

// 选会员的资料查询在途时没有已选会员也没有草稿，离开确认不会拦，页面可能已卸载；
// 作用域销毁时置位，迟到的续体不再写地址栏与任何页面状态。
let memberScopeDisposed = false
onScopeDispose(() => { memberScopeDisposed = true })

/** 姓名关键字搜索，交给选人面板展示候选。 */
async function searchMembers(keyword: string): Promise<MemberPickerOption[]> {
  const page = await memberApi.listMembers({ page: 1, pageSize: 10, ...(keyword === '' ? {} : { keyword }) })
  return page.items.map(member => ({ id: member.id, name: member.name, status: member.status }))
}

/** 从面板选会员（编号提交或搜索结果点「选择」）：按编号查资料回显姓名与状态，查不到不进入表单；资料返回时页面已卸载就不再改写。 */
async function selectMember(memberId: string): Promise<void> {
  if (memberLoading.value) return
  memberLoading.value = true
  try {
    const view = await memberApi.getMember(memberId)
    if (memberScopeDisposed) return
    if (!isMemberView(view)) {
      notice.value = { variant: 'err', text: '会员资料格式不正确，请稍后再试。' }
      return
    }
    notice.value = null
    selectedMember.value = { id: view.id, name: view.name, status: view.status }
    // 右栏列表跟随选中的会员：会员筛选写进地址栏并回到第 1 页；输入框草稿由已有的地址栏 watch 同步。
    writeQuery({ memberId: view.id, page: 1 })
  } catch (caught) {
    if (memberScopeDisposed) return
    if (handledGlobally(caught)) return
    if (caught instanceof ApiError && caught.status === 404) {
      notice.value = { variant: 'err', text: '会员档案不存在，请核对编号。' }
      return
    }
    notice.value = { variant: 'err', text: loadFailureMessage(caught) }
  } finally {
    if (!memberScopeDisposed) memberLoading.value = false
  }
}

/** 更换会员：清掉已选与表单草稿，回到选人面板；右栏跟着去掉会员筛选。 */
function clearMember(): void {
  selectedMember.value = null
  sessionIdDraft.value = ''
  lessonPackageIdDraft.value = ''
  formErrors.value = {}
  bookDialogOpen.value = false
  if (list.value.memberId !== '') writeQuery({ memberId: '', page: 1 })
}

const sessionIdDraft = ref('')
const lessonPackageIdDraft = ref('')
const formErrors = ref<BookingFormErrors>({})

function clearFieldError(field: keyof BookingFormErrors): void {
  formErrors.value[field] = undefined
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

// ===== 代预约 =====

const bookDialogOpen = ref(false)
const bookPending = ref(false)
const bookError = ref<string | null>(null)
/** 预约对话框的引用：满员拒绝后用它把对话框切到候补确认态，被告知尚有空位后切回预约态。 */
const bookDialog = ref<{ switchMode: (mode: 'book' | 'waitlist') => void } | null>(null)
/** 校验通过、等待确认的代预约输入；对话框打开期间固定这份值，用户再改表单不影响本次确认。 */
const pendingInput = ref<{ memberId: string; sessionId: string; lessonPackageId: string }>({ memberId: '', sessionId: '', lessonPackageId: '' })

function openBookDialog(): void {
  if (!selectedMember.value || bookPending.value) return
  const { input, errors } = normalizeBookingInput({
    memberId: selectedMember.value.id,
    sessionId: sessionIdDraft.value,
    lessonPackageId: lessonPackageIdDraft.value,
  })
  formErrors.value = errors
  if (!input) return
  pendingInput.value = input
  bookError.value = null
  bookDialogOpen.value = true
}

/** 对话框被关闭（Esc、遮罩、「再想想」）时收起。 */
function onBookDialogOpen(open: boolean): void {
  if (!open) bookDialogOpen.value = false
}

async function confirmBook({ mode }: { lessonPackageId: string; mode: 'book' | 'waitlist' }): Promise<void> {
  if (mode === 'waitlist') {
    await confirmWaitlistJoin()
    return
  }
  if (bookPending.value) return
  bookPending.value = true
  bookError.value = null
  const input = pendingInput.value
  const requestId = newRequestId()
  let view: unknown
  try {
    view = await api.book(input, requestId)
  } catch (caught) {
    bookPending.value = false
    if (handledGlobally(caught)) return
    if (isUnknownOutcome(caught) || !(caught instanceof ApiError)) {
      // 结果未知：不重发，进本页内联面板按请求编号核实。
      bookDialogOpen.value = false
      startPendingEntry('book', requestId, `为会员 ${input.memberId} 预约课次 ${input.sessionId}`)
      return
    }
    if (caught.status === 409 && caught.payload.errorType === 'CapacityExceeded') {
      // 课次已满：同一对话框切到候补确认态，已填的课次与课包保留，由前台决定是否代加入候补。
      bookError.value = null
      bookDialog.value?.switchMode('waitlist')
      return
    }
    bookError.value = bookingErrorText(caught)
    return
  }
  bookPending.value = false
  // 2xx 但响应体不是合同形状的预约对象：结果按未知处理，不当作已预约。
  if (!isBookingView(view)) {
    bookDialogOpen.value = false
    startPendingEntry('book', requestId, `为会员 ${input.memberId} 预约课次 ${input.sessionId}`)
    return
  }
  bookDialogOpen.value = false
  sessionIdDraft.value = ''
  lessonPackageIdDraft.value = ''
  formErrors.value = {}
  invalidateAfterWrite(view.id, view.session.id)
  notice.value = { variant: 'ok', text: '已预约。' }
}

/** 候补确认态的提交：用新的请求编号代加入候补（两步不共享事务，不复用预约提交的编号）。 */
async function confirmWaitlistJoin(): Promise<void> {
  if (bookPending.value) return
  bookPending.value = true
  bookError.value = null
  const input = pendingInput.value
  const requestId = newRequestId()
  let view: unknown
  try {
    view = await waitlistApi.joinWaitlist(input, requestId)
  } catch (caught) {
    bookPending.value = false
    if (handledGlobally(caught)) return
    if (isUnknownOutcome(caught) || !(caught instanceof ApiError)) {
      // 结果未知：不重发，进本页内联面板按请求编号核实。
      bookDialogOpen.value = false
      startPendingEntry('join_waitlist', requestId, `为会员 ${input.memberId} 加入课次 ${input.sessionId} 的候补`)
      return
    }
    if (caught.status === 409 && caught.payload.errorType === 'SessionNotFull') {
      // 空位刚被释放：服务端按专用的错误类型拒绝入队，提示并切回预约态，刷新课次数据让余位跟上。
      bookError.value = waitlistErrorText(caught)
      bookDialog.value?.switchMode('book')
      void queryClient.invalidateQueries({ queryKey: ['courseSession'] })
      void queryClient.invalidateQueries({ queryKey: ['courseSessions'] })
      return
    }
    bookError.value = waitlistErrorText(caught)
    return
  }
  bookPending.value = false
  // 2xx 但响应体不是合同形状的候补对象：结果按未知处理，不当作已加入。
  if (!isWaitlistView(view)) {
    bookDialogOpen.value = false
    startPendingEntry('join_waitlist', requestId, `为会员 ${input.memberId} 加入课次 ${input.sessionId} 的候补`)
    return
  }
  bookDialogOpen.value = false
  sessionIdDraft.value = ''
  lessonPackageIdDraft.value = ''
  formErrors.value = {}
  invalidateForWaitlist(view.id, input.sessionId)
  notice.value = { variant: 'ok', text: waitlistJoinedText(view) }
}

/** 加入候补后的缓存失效：候补列表、该条详情与课次候补人数；入队不占容量，预约与课次余位缓存不动。 */
function invalidateForWaitlist(waitlistId: string, sessionId: string): void {
  void queryClient.invalidateQueries({ queryKey: ['waitlist'] })
  void queryClient.invalidateQueries({ queryKey: ['waitlistEntry', owner, waitlistId] })
  void queryClient.invalidateQueries({ queryKey: ['sessionWaitlistSummary', owner, sessionId] })
}

// ===== 内联待核实面板（代预约、代取消与代加入候补共用） =====

interface PendingEntry {
  requestId: string
  operation: 'book' | 'cancel_booking' | 'join_waitlist'
  /** 面板正文里对这笔提交的描述，如「为会员 12 预约课次 3」。 */
  subject: string
  /** 核实说明：unchecked 还没有查询结论，notFound 查到「没有记录」，failed 查询本身失败。 */
  note: 'unchecked' | 'notFound' | 'failed'
  checking: boolean
}

const pendingEntries = ref<PendingEntry[]>([])

/** 登记一笔结果未知的提交并立即核实一次。 */
function startPendingEntry(operation: PendingEntry['operation'], requestId: string, subject: string): void {
  // 条目必须是响应式代理：核实流程直接改 checking 与 note，改在原始对象上不会触发面板重渲染。
  const entry = reactive<PendingEntry>({ requestId, operation, subject, note: 'unchecked', checking: false })
  pendingEntries.value.push(entry)
  void verifyEntry(entry)
}

function removeEntry(entry: PendingEntry): void {
  pendingEntries.value = pendingEntries.value.filter(item => item !== entry)
}

/** 按请求编号核实一次：查到按操作与状态给出结论并撤下面板；查不到保持未确认，不重发命令。 */
async function verifyEntry(entry: PendingEntry): Promise<void> {
  if (entry.checking) return
  entry.checking = true
  try {
    if (entry.operation === 'join_waitlist') {
      // 加入候补的核实走候补接口：查到给加入结论并撤下面板。
      const waitlistView = await waitlistApi.getWaitlistByRequest(entry.requestId)
      if (!isWaitlistView(waitlistView)) {
        entry.note = 'failed'
        return
      }
      removeEntry(entry)
      invalidateForWaitlist(waitlistView.id, waitlistView.sessionId)
      notice.value = { variant: 'ok', text: `服务端记录：${waitlistJoinedText(waitlistView)}` }
      return
    }
    const view = await api.getBookingByRequest(entry.requestId)
    if (!isBookingView(view)) {
      entry.note = 'failed'
      return
    }
    removeEntry(entry)
    invalidateAfterWrite(view.id, view.session.id)
    notice.value = { variant: 'ok', text: verifiedText(entry.operation, view) }
  } catch (caught) {
    if (handledGlobally(caught)) return
    if (caught instanceof ApiError && caught.status === 409) {
      // 编号被别的操作占用：这笔记录已无法核实，撤下面板。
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
function verifiedText(operation: PendingEntry['operation'], view: BookingView): string {
  if (operation === 'book' && view.status === 'reserved') return '预约已生效。'
  if (operation === 'cancel_booking' && view.status === 'cancelled') return '预约已取消。'
  return `服务端记录：该预约当前状态为「${BOOKING_STATUS_LABELS[view.status]}」。`
}

// ===== 代取消 =====

const cancelTarget = ref<BookingView | null>(null)
const cancelPending = ref(false)
const cancelError = ref<string | null>(null)

const cancelLines = computed<readonly string[]>(() => {
  const row = cancelTarget.value
  if (!row) return []
  const time = sessionTimeParts(row.session.startsAt, row.session.endsAt)
  return [`会员 ${row.memberName}`, `课程《${row.session.courseName}》`, `时间 ${time.date} ${time.time}`, '取消后释放课包占用，课节不扣除。']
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
      // 结果未知：不重发，进本页内联面板按请求编号核实。
      cancelTarget.value = null
      startPendingEntry('cancel_booking', requestId, `取消会员 ${row.memberName} 的预约 ${row.id}`)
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
    cancelTarget.value = null
    startPendingEntry('cancel_booking', requestId, `取消会员 ${row.memberName} 的预约 ${row.id}`)
    return
  }
  cancelTarget.value = null
  invalidateAfterWrite(row.id, row.session.id)
  notice.value = { variant: 'ok', text: '预约已取消。' }
}

// ===== 代签到 =====

const checkInTarget = ref<BookingView | null>(null)
const checkInOpen = ref(false)
const checkInPending = ref(false)

const checkInMessage = computed(() => {
  const row = checkInTarget.value
  if (!row) return ''
  const time = sessionTimeParts(row.session.startsAt, row.session.endsAt)
  return `会员 ${row.memberName}，课程《${row.session.courseName}》，时间 ${time.date} ${time.time}。`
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
    subject: `会员 ${row.memberName}，课程《${row.session.courseName}》，时间 ${time.date} ${time.time}`,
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

// ===== 离开确认 =====

/**
 * 有没提交完成的代预约内容（已选会员、表单草稿）、提交在途、还有待核实记录或签到的核实面板时，站内离开先弹确认；
 * 刷新或关闭标签页的拦截用同一份判定。
 */
const dirty = computed(() => (
  selectedMember.value !== null
  || sessionIdDraft.value !== ''
  || lessonPackageIdDraft.value !== ''
  || bookPending.value
  || cancelPending.value
  || checkInPending.value
  || checkInVerify.value !== null
  || pendingEntries.value.length > 0
))

const {
  confirming: leaveConfirming,
  resolveLeave,
  message: leaveMessage,
} = useLeaveGuard(dirty, '返回后未提交的代预约内容与待核实的记录会丢失。')

/** 刷新或关闭标签页（beforeunload）的监听：需要拦时取消事件并给 returnValue 赋值，确认框由浏览器自己显示。 */
function handleBeforeUnload(event: BeforeUnloadEvent): void {
  if (!dirty.value) return
  event.preventDefault()
  event.returnValue = ''
}

onMounted(() => window.addEventListener('beforeunload', handleBeforeUnload))
onBeforeUnmount(() => window.removeEventListener('beforeunload', handleBeforeUnload))
</script>
