<template>
  <div class="page">
    <!-- 顶部提示条：成功结论与明确被拒的说明；本页的待核实记录不进全局横幅（前台代操作按当前账号内联核实），面板也在页面自己画 -->
    <NoticeBar v-if="notice" :variant="notice.variant"><p>{{ notice.text }}</p></NoticeBar>

    <NoticeBar v-for="entry in pendingEntries" :key="entry.requestId" variant="warn" title="候补结果待核实">
      <p>{{ entry.subject }}，提交结果还没有核实。再查一次只做查询，不会重复提交。</p>
      <p v-if="entry.note === 'notFound'">刚刚查询过，还没有查到这次提交的结果，可以稍后再查。</p>
      <p v-else-if="entry.note === 'failed'">暂时无法查询，请稍后再试。</p>
      <template #actions>
        <button type="button" class="btn btn-secondary" :disabled="entry.checking" @click="verifyEntry(entry)">
          {{ entry.checking ? '正在查询…' : '再查一次' }}
        </button>
        <button type="button" class="btn btn-secondary" @click="refreshQueue">去队列查看</button>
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

    <p class="waitlist-intro">为会员查询与办理候补。</p>

    <div class="booking-layout">
      <!-- 左栏：选会员与代候补表单；未选会员时只有选人面板 -->
      <section class="booking-col" aria-label="代候补办理">
        <MemberPicker
          v-if="!selectedMember"
          :search-members="searchMembers"
          submit-label="办理候补"
          @select="selectMember"
        />
        <p v-else-if="memberLoading" class="loading" role="status">正在查询会员资料…</p>
        <form v-else class="sheet form" novalidate aria-label="代候补" @submit.prevent="openJoinDialog">
          <div class="booking-context">
            <span class="num">{{ selectedMember.id }}</span>
            <span>{{ selectedMember.name }}</span>
            <span v-if="selectedMember.status === 'active'" class="badge badge-ok">有效</span>
            <span v-else class="badge badge-muted">已归档</span>
            <button type="button" class="btn btn-secondary" @click="clearMember">更换会员</button>
          </div>
          <FormField id="front-waitlist-session-id" label="课次编号" required :error="formErrors.sessionId">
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
          <FormField id="front-waitlist-package-id" label="私教课包编号" required :hint="LESSON_PACKAGE_HINT" :error="formErrors.lessonPackageId">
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
            <button type="submit" class="btn btn-primary">代候补</button>
          </div>
        </form>
      </section>

      <!-- 右栏：候补队列列表，筛选与分页以地址栏为准 -->
      <section class="booking-col" aria-label="候补队列">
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

        <form class="filters booking-filters" aria-label="筛选候补记录" @submit.prevent="applyFilters">
          <div class="field">
            <label class="field__label" for="waitlist-filter-member">会员编号</label>
            <input
              id="waitlist-filter-member"
              v-model="draftMemberId"
              class="input"
              type="text"
              inputmode="numeric"
              :aria-invalid="frontErrors.memberId ? true : undefined"
              :aria-describedby="frontErrors.memberId ? 'waitlist-filter-id-error' : undefined"
              @input="clearFrontError('memberId')"
            />
          </div>
          <div class="field">
            <label class="field__label" for="waitlist-filter-session">课次编号</label>
            <input
              id="waitlist-filter-session"
              v-model="draftSessionId"
              class="input"
              type="text"
              inputmode="numeric"
              :aria-invalid="frontErrors.sessionId ? true : undefined"
              :aria-describedby="frontErrors.sessionId ? 'waitlist-filter-id-error' : undefined"
              @input="clearFrontError('sessionId')"
            />
          </div>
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
            <button type="submit" class="btn btn-secondary">查询</button>
          </span>
          <p v-if="frontErrors.memberId || frontErrors.sessionId" id="waitlist-filter-id-error" class="field__error" role="alert">
            {{ frontErrors.memberId ?? frontErrors.sessionId }}
          </p>
        </form>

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
            </template>
          </EmptyState>
          <template v-else>
            <div class="table-block">
              <span v-if="isFetching" class="updating" role="status">正在更新…</span>
              <div class="sheet">
                <WaitlistTable :rows="data.items" mode="front" @leave="askLeave" />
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
      </section>
    </div>

    <BookingCancelDialog
      :open="joinDialogOpen"
      title="为会员加入候补？"
      :lines="joinLines"
      :pending="joinPending"
      pending-label="正在提交…"
      confirm-label="加入候补"
      :error="joinError"
      @update:open="onJoinDialogOpen"
      @confirm="confirmJoin"
    />

    <BookingCancelDialog
      :open="leaveTarget !== null"
      title="退出候补？"
      :lines="leaveLines"
      :pending="leavePending"
      pending-label="正在退出…"
      confirm-label="代退出"
      :error="leaveError"
      @update:open="onLeaveDialogOpen"
      @confirm="confirmLeave"
    />

    <!-- 离开确认：代候补内容与待核实记录都没提交完成时，站内离开先问一次 -->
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
import { useAppContext } from '../../../../app/context'
import { ApiError, isUnknownOutcome, loadFailureMessage } from '../../../../shared/api/errors'
import { isEntityId } from '../../../../shared/api/types'
import BookingCancelDialog from '../../../reservations/components/BookingCancelDialog.vue'
import ConfirmDialog from '../../../../shared/components/ConfirmDialog.vue'
import EmptyState from '../../../../shared/components/EmptyState.vue'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import FormField from '../../../../shared/components/FormField.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import MemberPicker, { type MemberPickerOption } from '../../../../shared/components/MemberPicker.vue'
import NoticeBar from '../../../../shared/components/NoticeBar.vue'
import PaginationBar from '../../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../../shared/components/Scoreboard.vue'
import { useLeaveGuard } from '../../../../shared/leaveGuard'
import { isMemberView, useMemberApi } from '../../../members/api'
import { newRequestId } from '../../../../shared/requests'
import { formatDateTime } from '../../../../shared/format'
import { LESSON_PACKAGE_HINT, normalizeBookingInput, type BookingFormErrors } from '../../validation'
import {
  invalidWaitlistResponse, isWaitlistPage, isWaitlistView, useWaitlistApi, waitlistErrorText, waitlistJoinedText, type WaitlistView,
} from '../api'
import WaitlistTable from '../components/WaitlistTable.vue'
import { WAITLIST_STATUS_LABELS } from '../components/WaitlistStatusBadge.vue'
import {
  PAGE_SIZES, hasWaitlistFilters, parseWaitlistListQuery, toWaitlistListParams, toWaitlistLocationQuery,
  type WaitlistListQuery,
} from '../listQuery'

/**
 * 前台候补办理：为会员代加入候补、代退出，并按会员 / 课次 / 状态查询队列。
 * 左栏选会员与填代候补表单，右栏队列的筛选与分页以地址栏为准。
 * 前台代操作的结果不进全局待核实横幅（横幅按账号隔离，语义是「本人业务」），
 * 加入结果未知时在本页内联面板按请求编号核实，退出按候补编号重读详情比对状态；核实只发查询，不重发命令。
 */
const api = useWaitlistApi()
const memberApi = useMemberApi()
const queryClient = useQueryClient()
const route = useRoute()
const router = useRouter()
const { auth } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页并清空缓存，账号只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'

const STATUS_OPTIONS: ReadonlyArray<{ value: WaitlistListQuery['status']; label: string }> = [
  { value: 'all', label: '全部' },
  { value: 'waiting', label: '排队中' },
  { value: 'promoted', label: '已转正' },
  { value: 'cancelled', label: '已退出' },
  { value: 'closed', label: '已关闭' },
]

// ===== 右栏：候补队列列表 =====

/** 筛选与分页从地址栏解析；无效值静默回落，不报错。 */
const list = computed<WaitlistListQuery>(() => parseWaitlistListQuery(route.query, 'front'))
const filtered = computed(() => hasWaitlistFilters(list.value, 'front'))
const params = computed(() => toWaitlistListParams(list.value, 'front'))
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
const activeFilters = computed(() => {
  const parts: string[] = []
  if (list.value.memberId) parts.push(`会员 ${list.value.memberId}`)
  if (list.value.sessionId) parts.push(`课次 ${list.value.sessionId}`)
  if (list.value.status !== 'all') parts.push(`状态 ${WAITLIST_STATUS_LABELS[list.value.status]}`)
  return parts
})

const emptyTitle = computed(() => (filtered.value ? '这个筛选条件下没有候补记录' : '还没有候补记录'))
const emptyMessage = computed(() => (filtered.value
  ? '换个条件再查，或清除筛选查看全部。'
  : '从左栏选一名会员办理候补，办好的记录会显示在这里。'))

function writeQuery(next: Partial<WaitlistListQuery>): void {
  void router.replace({ query: toWaitlistLocationQuery({ ...list.value, ...next }, 'front') })
}

// 编号草稿：点「查询」提交时生效；地址栏变化（前进后退、清除筛选）时同步回输入框。
const draftMemberId = ref(list.value.memberId)
const draftSessionId = ref(list.value.sessionId)
watch(() => [list.value.memberId, list.value.sessionId], ([nextMemberId, nextSessionId]) => {
  draftMemberId.value = nextMemberId
  draftSessionId.value = nextSessionId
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

/** 编号在点「查询」提交时生效；状态分段点击立即生效；任何变化都回到第 1 页。 */
function applyFilters(): void {
  if (!validateIdDrafts()) return
  writeQuery({ memberId: draftMemberId.value, sessionId: draftSessionId.value, page: 1 })
}

function select(status: WaitlistListQuery['status']): void {
  writeQuery({ status, page: 1 })
}

/** 清除筛选前先清掉输入框里的草稿：地址栏变化后的 watch 只同步已提交的值，未提交的草稿要显式清。 */
function clearAllFilters(): void {
  draftMemberId.value = ''
  draftSessionId.value = ''
  frontErrors.value = {}
  writeQuery({ memberId: '', sessionId: '', status: 'all', page: 1 })
}

function changePage(page: number): void {
  writeQuery({ page })
}

function changePageSize(pageSize: number): void {
  writeQuery({ pageSize, page: 1 })
}

/** 待核实面板的「去队列查看」：只刷新队列缓存，让用户自己在记录里核对。 */
function refreshQueue(): void {
  void queryClient.invalidateQueries({ queryKey: ['waitlist'] })
}

// ===== 左栏：选会员与代候补 =====

/** 已选会员：编号、姓名与有效状态；选人面板收起后显示在表单上方。 */
const selectedMember = ref<{ id: string; name: string; status: 'active' | 'archived' } | null>(null)
const memberLoading = ref(false)

// 选会员的资料查询在途时用户可能改选了另一名会员，也可能经全局跳转离开本页；
// 作用域销毁置位、每次选择记序号，迟到的续体不改地址栏、不覆盖更新的选择。
let memberScopeDisposed = false
let memberSelectSeq = 0
onScopeDispose(() => { memberScopeDisposed = true })

/** 姓名关键字搜索，交给选人面板展示候选。 */
async function searchMembers(keyword: string): Promise<MemberPickerOption[]> {
  const page = await memberApi.listMembers({ page: 1, pageSize: 10, ...(keyword === '' ? {} : { keyword }) })
  return page.items.map(member => ({ id: member.id, name: member.name, status: member.status }))
}

/** 从面板选会员（编号提交或搜索结果点「选择」）：按编号查资料回显姓名与状态，查不到不进入表单；资料返回时已换选择或页面已卸载就不再改写。 */
async function selectMember(memberId: string): Promise<void> {
  const seq = ++memberSelectSeq
  memberLoading.value = true
  try {
    const view = await memberApi.getMember(memberId)
    if (memberScopeDisposed || seq !== memberSelectSeq) return
    if (!isMemberView(view)) {
      notice.value = { variant: 'err', text: '会员资料格式不正确，请稍后再试。' }
      return
    }
    notice.value = null
    selectedMember.value = { id: view.id, name: view.name, status: view.status }
    // 右栏队列跟随选中的会员：会员筛选写进地址栏并回到第 1 页；输入框草稿由已有的地址栏 watch 同步。
    writeQuery({ memberId: view.id, page: 1 })
  } catch (caught) {
    if (memberScopeDisposed || seq !== memberSelectSeq) return
    if (handledGlobally(caught)) return
    if (caught instanceof ApiError && caught.status === 404) {
      notice.value = { variant: 'err', text: '会员档案不存在，请核对编号。' }
      return
    }
    notice.value = { variant: 'err', text: loadFailureMessage(caught) }
  } finally {
    if (!memberScopeDisposed && seq === memberSelectSeq) memberLoading.value = false
  }
}

/** 更换会员：清掉已选与表单草稿，回到选人面板；右栏跟着去掉会员筛选。 */
function clearMember(): void {
  selectedMember.value = null
  sessionIdDraft.value = ''
  lessonPackageIdDraft.value = ''
  formErrors.value = {}
  joinDialogOpen.value = false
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

/** 加入与退出成功后的缓存失效：队列列表、该条详情与课次候补人数（队列长度变化）。 */
function invalidateAfterJoin(waitlistId: string, sessionId: string): void {
  void queryClient.invalidateQueries({ queryKey: ['waitlist'] })
  void queryClient.invalidateQueries({ queryKey: ['waitlistEntry', owner, waitlistId] })
  void queryClient.invalidateQueries({ queryKey: ['sessionWaitlistSummary', owner, sessionId] })
}

// ===== 代候补 =====

const joinDialogOpen = ref(false)
const joinPending = ref(false)
const joinError = ref<string | null>(null)
/** 校验通过、等待确认的代候补输入；对话框打开期间固定这份值，用户再改表单不影响本次确认。 */
const pendingJoinInput = ref<{ memberId: string; sessionId: string; lessonPackageId: string } | null>(null)

const joinLines = computed<readonly string[]>(() => {
  const input = pendingJoinInput.value
  if (!input) return []
  return [
    `会员 ${input.memberId}`,
    `课次 ${input.sessionId}`,
    `课包 ${input.lessonPackageId}`,
    '候补期间不占用课包课节，转正为预约时才占用。',
  ]
})

function openJoinDialog(): void {
  if (!selectedMember.value || joinPending.value) return
  // 加入候补的输入与代预约同形（三个编号），复用同一份校验。
  const { input, errors } = normalizeBookingInput({
    memberId: selectedMember.value.id,
    sessionId: sessionIdDraft.value,
    lessonPackageId: lessonPackageIdDraft.value,
  })
  formErrors.value = errors
  if (!input) return
  pendingJoinInput.value = input
  joinError.value = null
  joinDialogOpen.value = true
}

/** 对话框被关闭（Esc、遮罩、「再想想」）时收起。 */
function onJoinDialogOpen(open: boolean): void {
  if (!open) joinDialogOpen.value = false
}

async function confirmJoin(): Promise<void> {
  const input = pendingJoinInput.value
  if (!input || joinPending.value) return
  joinPending.value = true
  joinError.value = null
  const requestId = newRequestId()
  let view: unknown
  try {
    view = await api.joinWaitlist(input, requestId)
  } catch (caught) {
    joinPending.value = false
    if (handledGlobally(caught)) return
    if (isUnknownOutcome(caught) || !(caught instanceof ApiError)) {
      // 结果未知：不重发，进本页内联面板按请求编号核实。
      joinDialogOpen.value = false
      startPendingEntry(requestId, `为会员 ${input.memberId} 加入课次 ${input.sessionId} 的候补`)
      return
    }
    if (caught.status === 409 && caught.payload.errorType === 'SessionNotFull') {
      // 课次还有空位时服务端按专用的错误类型拒绝入队：候补用不上，收起对话框并引导去预约办理页直接代预约。
      joinDialogOpen.value = false
      notice.value = { variant: 'warn', text: `${caught.payload.message}请到预约办理页为会员直接预约。` }
      return
    }
    joinError.value = waitlistErrorText(caught)
    return
  }
  joinPending.value = false
  // 2xx 但响应体不是合同形状的候补对象：结果按未知处理，不当作已加入。
  if (!isWaitlistView(view)) {
    joinDialogOpen.value = false
    startPendingEntry(requestId, `为会员 ${input.memberId} 加入课次 ${input.sessionId} 的候补`)
    return
  }
  joinDialogOpen.value = false
  sessionIdDraft.value = ''
  lessonPackageIdDraft.value = ''
  formErrors.value = {}
  invalidateAfterJoin(view.id, view.sessionId)
  notice.value = { variant: 'ok', text: waitlistJoinedText(view) }
}

// ===== 内联待核实面板（代候补的加入命令） =====

interface PendingEntry {
  requestId: string
  /** 面板正文里对这笔提交的描述，如「为会员 12 加入课次 3 的候补」。 */
  subject: string
  /** 核实说明：unchecked 还没有查询结论，notFound 查到「没有记录」，failed 查询本身失败。 */
  note: 'unchecked' | 'notFound' | 'failed'
  checking: boolean
}

const pendingEntries = ref<PendingEntry[]>([])

/** 登记一笔结果未知的提交并立即核实一次。 */
function startPendingEntry(requestId: string, subject: string): void {
  // 条目必须是响应式代理：核实流程直接改 checking 与 note，改在原始对象上不会触发面板重渲染。
  const entry = reactive<PendingEntry>({ requestId, subject, note: 'unchecked', checking: false })
  pendingEntries.value.push(entry)
  void verifyEntry(entry)
}

function removeEntry(entry: PendingEntry): void {
  pendingEntries.value = pendingEntries.value.filter(item => item !== entry)
}

/** 按请求编号核实一次：查到给结论并撤下面板；查不到保持未确认，不重发命令。 */
async function verifyEntry(entry: PendingEntry): Promise<void> {
  if (entry.checking) return
  entry.checking = true
  try {
    const view = await api.getWaitlistByRequest(entry.requestId)
    if (!isWaitlistView(view)) {
      entry.note = 'failed'
      return
    }
    removeEntry(entry)
    invalidateAfterJoin(view.id, view.sessionId)
    notice.value = { variant: 'ok', text: `服务端记录：${waitlistJoinedText(view)}` }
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

// ===== 代退出 =====

const leaveTarget = ref<WaitlistView | null>(null)
const leavePending = ref(false)
const leaveError = ref<string | null>(null)

const leaveLines = computed<readonly string[]>(() => {
  const row = leaveTarget.value
  if (!row) return []
  return [
    `会员 ${row.memberId}`,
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
    // 状态类拒绝说明候补当前状态已变：刷新队列让背景数据跟上。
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
  invalidateAfterJoin(row.id, row.sessionId)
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
    invalidateAfterJoin(state.waitlistId, state.sessionId)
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

// ===== 离开确认 =====

/**
 * 有没提交完成的代候补内容（已选会员、资料查询在途、表单草稿）、提交在途、还有待核实记录或退出的核实面板时，站内离开先弹确认；
 * 刷新或关闭标签页的拦截用同一份判定。
 */
const dirty = computed(() => (
  selectedMember.value !== null
  || memberLoading.value
  || sessionIdDraft.value !== ''
  || lessonPackageIdDraft.value !== ''
  || joinPending.value
  || leavePending.value
  || leaveVerify.value !== null
  || pendingEntries.value.length > 0
))

const {
  confirming: leaveConfirming,
  resolveLeave,
  message: leaveMessage,
} = useLeaveGuard(dirty, '返回后未提交的代候补内容与待核实的记录会丢失。')

/** 刷新或关闭标签页（beforeunload）的监听：需要拦时取消事件并给 returnValue 赋值，确认框由浏览器自己显示。 */
function handleBeforeUnload(event: BeforeUnloadEvent): void {
  if (!dirty.value) return
  event.preventDefault()
  event.returnValue = ''
}

onMounted(() => window.addEventListener('beforeunload', handleBeforeUnload))
onBeforeUnmount(() => window.removeEventListener('beforeunload', handleBeforeUnload))
</script>
