<template>
  <div class="page scheduling-page">
    <!-- 只有替换式错误态才撤掉记分牌；当前查询已有结果后的刷新失败保留表格与分页 -->
    <Scoreboard
      v-if="!isError || settled"
      label="课次"
      unit="节"
      :total="settled && data ? data.total : null"
      :page="list.page"
      :page-size="list.pageSize"
      :filters="activeFilters"
    />

    <div class="scheduling-layout">
      <section class="scheduling-main" aria-label="课次列表">
        <form class="filters scheduling-filters" aria-label="筛选课次" @submit.prevent="applyFilters()">
          <div class="field">
            <label class="field__label" for="schedule-filter-start">开始日期</label>
            <input
              id="schedule-filter-start"
              v-model="draftStart"
              class="input"
              type="date"
              :aria-invalid="dateError ? true : undefined"
              :aria-describedby="dateError ? 'schedule-filter-date-error' : undefined"
            />
          </div>
          <div class="field">
            <label class="field__label" for="schedule-filter-end">结束日期</label>
            <input
              id="schedule-filter-end"
              v-model="draftEnd"
              class="input"
              type="date"
              :aria-invalid="dateError ? true : undefined"
              :aria-describedby="dateError ? 'schedule-filter-date-error' : undefined"
            />
          </div>
          <div class="seg" role="group" aria-label="课次状态">
            <button
              v-for="option in SCHEDULE_STATUS_OPTIONS"
              :key="option.value"
              type="button"
              :aria-pressed="list.status === option.value"
              @click="applyFilters(option.value)"
            >{{ option.label }}</button>
          </div>
          <div class="field">
            <label class="field__label" for="schedule-filter-coach">教练</label>
            <select
              id="schedule-filter-coach"
              class="select scheduling-filters__select"
              :value="list.coachId"
              :disabled="coachesLoading"
              :aria-describedby="coachesFailed ? 'schedule-filter-coach-error' : undefined"
              @change="selectCoach"
            >
              <option value="">{{ coachesLoading ? '正在加载…' : '全部教练' }}</option>
              <option v-if="coachMissing" :value="list.coachId">编号 {{ list.coachId }}</option>
              <option v-for="item in coachItems" :key="item.id" :value="item.id">{{ item.name }}</option>
            </select>
            <p v-if="coachesFailed" id="schedule-filter-coach-error" class="field__error" role="alert">
              <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
                <circle cx="8" cy="8" r="7" fill="none" stroke="currentColor" stroke-width="2" />
                <path d="M8 4.5v5M8 11.5v.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
              </svg>
              <span>教练列表暂时无法加载。</span>
              <button type="button" class="btn btn-quiet scheduling-retry" @click="refetchCoaches">重试</button>
            </p>
          </div>
          <div class="field">
            <label class="field__label" for="schedule-filter-room">场地</label>
            <select
              id="schedule-filter-room"
              class="select scheduling-filters__select"
              :value="list.roomId"
              :disabled="roomsLoading"
              :aria-describedby="roomsFailed ? 'schedule-filter-room-error' : undefined"
              @change="selectRoom"
            >
              <option value="">{{ roomsLoading ? '正在加载…' : '全部场地' }}</option>
              <option v-if="roomMissing" :value="list.roomId">编号 {{ list.roomId }}</option>
              <option v-for="item in roomItems" :key="item.id" :value="item.id">{{ item.name }}</option>
            </select>
            <p v-if="roomsFailed" id="schedule-filter-room-error" class="field__error" role="alert">
              <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
                <circle cx="8" cy="8" r="7" fill="none" stroke="currentColor" stroke-width="2" />
                <path d="M8 4.5v5M8 11.5v.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
              </svg>
              <span>场地列表暂时无法加载。</span>
              <button type="button" class="btn btn-quiet scheduling-retry" @click="refetchRooms">重试</button>
            </p>
          </div>
          <span class="btns">
            <button v-if="filtered" type="button" class="btn btn-quiet" @click="clearFilters">清除筛选</button>
            <button type="submit" class="btn btn-secondary">查询</button>
          </span>
          <p v-if="dateError === 'missing'" id="schedule-filter-date-error" class="field__error" role="alert">请同时填写开始日期和结束日期。</p>
          <p v-else-if="dateError === 'order'" id="schedule-filter-date-error" class="field__error" role="alert">结束日期不能早于开始日期。</p>
          <p v-else-if="dateError === 'maxDay'" id="schedule-filter-date-error" class="field__error" role="alert">起止日期不能都是 9999-12-31，请选更早的日期。</p>
        </form>

        <LoadingState v-if="isPending" message="正在加载课次列表…" />
        <!-- 当前查询还没有自己的结果（首次加载、翻页或改条件）就失败：用替换式的错误态 -->
        <ErrorState
          v-else-if="isError && !settled"
          title="课次列表加载失败"
          :message="loadFailureMessage(error)"
          retryable
          retry-label="重试"
          @retry="refetch()"
        />
        <template v-else-if="data">
          <!-- 当前查询已有结果，后台刷新失败：保留表格与分页，只在上方补错误与重试入口 -->
          <ErrorState
            v-if="isError"
            title="课次列表刷新失败"
            :message="loadFailureMessage(error)"
            retryable
            retry-label="重试"
            @retry="refetch()"
          />
          <EmptyState
            v-if="settled && data.items.length === 0"
            :title="filtered ? '没有符合条件的课次' : '还没有课次'"
            :message="filtered ? '换个日期、状态、教练或场地再查，或清除筛选查看全部。' : '创建课次后，课次会显示在这里。'"
          >
            <template v-if="filtered" #actions>
              <button type="button" class="btn btn-secondary" @click="clearFilters">清除筛选</button>
            </template>
          </EmptyState>
          <template v-else>
            <div class="table-block">
              <!-- 重新请求期间浮在筛选条与表格之间间隙的右侧 -->
              <span v-if="isFetching" class="updating" role="status">正在更新…</span>
              <div class="sheet">
                <!-- 点行或点课程名选中这节课次，详情显示在右侧操作区；整行可点，课程名是键盘可达的入口 -->
                <table class="data session-table data--row-click scheduling-table">
                  <thead>
                    <tr>
                      <th class="c-time" scope="col">时间</th>
                      <th class="c-name" scope="col">课程</th>
                      <th class="c-coach" scope="col">教练</th>
                      <th class="c-room" scope="col">场地</th>
                      <th class="c-seats" scope="col">名额</th>
                      <th class="c-status" scope="col">状态</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in data.items" :key="row.id" :class="{ 'is-selected': row.id === selectedId }" @click="select(row)">
                      <td class="c-time">
                        <span class="num">{{ sessionTimeParts(row.startsAt, row.endsAt).date }}</span>
                        <small>{{ sessionTimeParts(row.startsAt, row.endsAt).time }}</small>
                      </td>
                      <td class="c-name">
                        <button
                          type="button"
                          class="scheduling-row-button"
                          :aria-pressed="row.id === selectedId"
                          :disabled="busy"
                          @click.stop="select(row)"
                        >{{ row.courseName }}</button>
                      </td>
                      <td class="c-coach" data-label="教练">{{ row.coach.name }}</td>
                      <td class="c-room" data-label="场地">{{ row.room.name }}</td>
                      <td class="c-seats num" data-label="名额">{{ seatsText(row.occupiedCount, row.capacity) }}</td>
                      <td class="c-status"><SessionStatusBadge :status="row.status" /></td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
            <PaginationBar
              :page="data.page"
              :page-size="data.pageSize"
              :total="data.total"
              noun="节课次"
              :page-size-options="PAGE_SIZES"
              @update:page="changePage"
              @update:page-size="changePageSize"
            />
          </template>
        </template>
      </section>

      <aside class="scheduling-side" aria-label="排课操作">
        <SessionCreateForm
          ref="createForm"
          @sent="onSent"
          @created="onCreated"
          @unknown="onUnknown"
        >
          <template v-if="statusVisible" #status>
            <div ref="statusZone" class="scheduling-status">
              <!-- 待核实记录已无法再核实（编号对应别的操作或格式不合法）：记录清掉，提示从列表核对 -->
              <NoticeBar v-if="recordNotice" variant="err">{{ recordNotice }}</NoticeBar>
              <PendingSessionPanel
                v-for="panel in pendingPanels"
                :key="panel.record.requestId"
                :title="panel.title"
                :summary="panel.summary"
                :note="panel.note"
                @recheck="check(panel.record)"
                @browse="browse(panel.record)"
              />
              <template v-if="createOutcome">
                <NoticeBar variant="ok" :title="createOutcome.title" />
                <SessionKeyValueCard title="新课次" :session="createOutcome.session" compact />
              </template>
              <!-- 取消课次的待核实记录有了结论：结果说明显示在原来面板的位置 -->
              <NoticeBar v-if="cancelOutcome" variant="ok" :title="cancelOutcome" />
            </div>
          </template>
        </SessionCreateForm>

        <div ref="selectedZone" class="scheduling-side__selected">
          <SessionKeyValueCard v-if="selected" title="所选课次" :session="selected">
            <template #actions>
              <!-- 这节课次的操作：学员名单是链接，取消与结束先弹确认对话框；有请求在途或结束课次的结果待核实时暂停 -->
              <div class="scheduling-actions">
                <RouterLink class="btn btn-secondary" :to="rosterPath">学员名单</RouterLink>
                <template v-if="scheduled">
                  <button
                    type="button"
                    class="btn btn-secondary"
                    :disabled="busy || !canEnd"
                    :aria-describedby="canEnd ? undefined : 'schedule-end-hint'"
                    @click="completeOpen = true"
                  >结束课次</button>
                  <button type="button" class="btn btn-secondary" :disabled="busy" @click="cancelOpen = true">取消课次</button>
                </template>
              </div>
              <p v-if="scheduled && !canEnd" id="schedule-end-hint" class="scheduling-note">下课后才能结束课次。</p>
            </template>
          </SessionKeyValueCard>
          <p v-else class="scheduling-hint">点列表里的课次，这里会显示它的详细信息。</p>
          <!-- 两个对话框跟着所选课次走：换一节课次就换一份新的状态（上一次的提示不带到下一节课次） -->
          <template v-if="selected">
            <SessionCancelDialog
              :key="`cancel-${selected.id}`"
              ref="cancelDialog"
              v-model:open="cancelOpen"
              :session="selected"
              @sent="onSent"
              @confirmed="adopt"
              @unknown="onUnknown"
            />
            <SessionCompleteDialog
              :key="`complete-${selected.id}`"
              ref="completeDialog"
              v-model:open="completeOpen"
              :session="selected"
              @confirmed="adopt"
              @browse="refreshList"
            />
          </template>
        </div>
      </aside>
    </div>

    <p class="footnote">时间按浏览器时区显示；日期筛选按门店营业时区计算。</p>

    <ConfirmDialog
      v-if="confirming"
      v-model:open="confirming"
      :title="leaveCopy.title"
      :message="leaveCopy.message"
      :confirm-label="leaveCopy.confirm"
      :cancel-label="leaveCopy.cancel"
      danger
      @confirm="resolveLeave(true)"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import ConfirmDialog from '../../../../shared/components/ConfirmDialog.vue'
import EmptyState from '../../../../shared/components/EmptyState.vue'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../../shared/components/NoticeBar.vue'
import PaginationBar from '../../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../../shared/components/Scoreboard.vue'
import { ApiError, loadFailureMessage } from '../../../../shared/api/errors'
import type { EntityId, Page } from '../../../../shared/api/types'
import type { PendingCommand } from '../../../../shared/pendingCommands'
import { formatDate, formatShortDateTime } from '../../../../shared/format'
import { useLeaveGuard } from '../../../../shared/leaveGuard'
import SessionStatusBadge from '../../sessions/components/SessionStatusBadge.vue'
import { invalidCourseSessionResponse, isCourseSessionPage, isCourseSessionView, type CourseSessionView } from '../../sessions/api'
import { PAGE_SIZES, type SessionStatusView } from '../../sessions/listQuery'
import { SESSION_STATUS_LABELS, seatsText, sessionTimeParts } from '../../sessions/sessionFormat'
import { isSessionCancelInput, isSessionCreateInput, useSchedulingApi, type ScheduleListParams } from '../api'
import { useSchedulingCandidates } from '../candidates'
import PendingSessionPanel, { type PendingNote } from '../components/PendingSessionPanel.vue'
import SessionCancelDialog from '../components/SessionCancelDialog.vue'
import SessionCompleteDialog from '../components/SessionCompleteDialog.vue'
import SessionCreateForm from '../components/SessionCreateForm.vue'
import SessionKeyValueCard from '../components/SessionKeyValueCard.vue'
import { canCompleteSession, rosterPathFor } from '../sessionActions'
import {
  DEFAULT_SCHEDULE_STATUS, SCHEDULE_STATUS_OPTIONS, dateWindowError, hasScheduleFilters, parseScheduleQuery,
  toScheduleListParams, toScheduleLocationQuery, type ScheduleQuery,
} from '../listQuery'

const DRAFT_LEAVE = '排课内容还没有提交，离开后需要重新填写。'
const PENDING_LEAVE = '有提交还没有确认结果。离开后页面不再跟进核实；重新进入排课管理时会继续核实。'
const COMPLETE_LEAVE = '结束课次的请求还没有确认结果。离开后页面不再跟进核实；课次是否已结束，以列表里的状态为准。'
const REQUEST_ID_TAKEN = '请求编号已被其他操作使用，请从列表核对这次操作是否已生效。'
const REQUEST_ID_INVALID = '请求编号格式不对，请从列表核对这次操作是否已生效。'

/**
 * 排课管理页：左边是全部课次的列表（筛选与分页以地址栏为准），右边是创建课次表单与所选课次的详情。
 * 点列表里的行只是选中，不跳转——课次详情在这里的键值卡里看，取消与结束课次也从这张卡上发起。
 */
const api = useSchedulingApi()
const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
const { auth, pendingCommands, pendingSpecs } = useAppContext()
// 查询键与待核实记录都按账号隔离：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页。
const owner = auth.actor?.accountId ?? 'anonymous'
const candidates = useSchedulingCandidates()

/** 创建课次表单的模板引用：离开确认要读它公开的「有未提交内容」与「正在提交」。 */
const createForm = ref<InstanceType<typeof SessionCreateForm> | null>(null)
const statusZone = ref<HTMLElement | null>(null)
const selectedZone = ref<HTMLElement | null>(null)

/** 页面已卸载：之后才返回的请求只收拾记录与缓存，不再改这个页面的界面。 */
let unmounted = false

// ---------- 列表 ----------

/** 筛选与分页从地址栏解析；无效值静默回落，不报错。 */
const list = computed<ScheduleQuery>(() => parseScheduleQuery(route.query))
const filtered = computed(() => hasScheduleFilters(list.value))
const params = computed<ScheduleListParams>(() => toScheduleListParams(list.value))
// useQuery 返回的是一组 ref，解构后在模板里直接使用；取消信号交给接口适配，查询键变化时旧请求被中止。
// 2xx 响应体先过形状校验：不过就按读取失败处理，不渲染残缺内容。
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['courseSessions', owner, params],
  queryFn: async ({ queryKey, signal }): Promise<Page<CourseSessionView>> => {
    const requested = queryKey[2] as ScheduleListParams
    const page = await api.listSessions(requested, signal)
    if (!isCourseSessionPage(page)) throw invalidCourseSessionResponse()
    return page
  },
  placeholderData: keepPreviousData,
})

/** 当前查询已经拿到自己的结果；翻页或改条件期间 data 是上一页的占位数据，不能拿它下「空」「越界」这类结论。 */
const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)

/** 地址栏里的页码超出范围时回到第 1 页，不停在一张空页上；只对当前查询的完整结果生效。 */
watch(data, (value) => {
  if (value && settled.value && value.items.length === 0 && list.value.page > 1) writeQuery({ page: 1 })
}, { immediate: true })

/** 记分牌第三格的筛选摘要，只复述地址栏里已有的条件，每个条件一段；默认的「全部」状态不算筛选。 */
const activeFilters = computed(() => {
  const parts: string[] = []
  if (list.value.start && list.value.end) parts.push(`${list.value.start} 至 ${list.value.end}`)
  if (list.value.status !== DEFAULT_SCHEDULE_STATUS) parts.push(`状态：${SESSION_STATUS_LABELS[list.value.status]}`)
  // 名称未知（候选列表还没加载或这位教练已不在启用列表里）时写「编号 13」，与课表的教练摘要同一写法。
  if (list.value.coachId) parts.push(`教练：${coachItems.value.find(item => item.id === list.value.coachId)?.name ?? `编号 ${list.value.coachId}`}`)
  if (list.value.roomId) parts.push(`场地：${roomItems.value.find(item => item.id === list.value.roomId)?.name ?? `编号 ${list.value.roomId}`}`)
  return parts
})

// ---------- 筛选条 ----------

// 日期在输入框里是草稿，点「查询」提交时才生效。
const draftStart = ref(list.value.start)
const draftEnd = ref(list.value.end)
// 地址栏变化（前进后退、清除筛选、待核实面板的「去列表查看」）时同步到输入框。
watch(() => [list.value.start, list.value.end], ([start, end]) => {
  draftStart.value = start
  draftEnd.value = end
})
const dateError = computed(() => dateWindowError(draftStart.value, draftEnd.value))

const coachItems = computed(() => candidates.coaches.data.value ?? [])
const roomItems = computed(() => candidates.rooms.data.value ?? [])
const coachesLoading = computed(() => candidates.coaches.isPending.value)
const roomsLoading = computed(() => candidates.rooms.isPending.value)
const coachesFailed = computed(() => candidates.coaches.isError.value)
const roomsFailed = computed(() => candidates.rooms.isError.value)
/** 地址栏里的教练不在已加载的候选里：下拉单独补一项，选中的值有名字可显示。 */
const coachMissing = computed(() => list.value.coachId !== '' && !coachItems.value.some(item => item.id === list.value.coachId))
const roomMissing = computed(() => list.value.roomId !== '' && !roomItems.value.some(item => item.id === list.value.roomId))

function refetchCoaches(): void { void candidates.coaches.refetch() }
function refetchRooms(): void { void candidates.rooms.refetch() }

/** 已经交给路由、还没落到地址栏的改动。连续改动（如选完教练马上选场地）时，后一次叠加在前一次上。 */
let inflight: Partial<ScheduleQuery> = {}
let writes = 0
let navigating: Promise<unknown> = Promise.resolve()

function writeQuery(next: Partial<ScheduleQuery>): void {
  inflight = { ...inflight, ...next }
  // 跳转排在微任务里：不等上一次完成就能叠加这一次的改动；地址按调用时的页面写，之后的跳转依次执行。
  const location = { path: route.path, query: toScheduleLocationQuery({ ...list.value, ...inflight }) }
  const write = ++writes
  navigating = navigating
    .then(() => (unmounted ? undefined : router.replace(location)))
    .then(() => { if (write === writes) inflight = {} })
}

/** 日期在点「查询」提交时生效；状态分段点击立即生效；任何变化都回到第 1 页。日期草稿不合法时什么都不发。 */
function applyFilters(status: SessionStatusView = list.value.status): void {
  if (dateError.value !== null) return
  writeQuery({ start: draftStart.value, end: draftEnd.value, status, page: 1 })
}

function clearFilters(): void {
  draftStart.value = ''
  draftEnd.value = ''
  writeQuery({ start: '', end: '', status: DEFAULT_SCHEDULE_STATUS, coachId: '', roomId: '', page: 1 })
}

/** 教练与场地下拉改动立即生效，带上有效的日期草稿；日期草稿不合法时把控件改回地址栏里的值。 */
function selectCoach(event: Event): void {
  const select = event.target as HTMLSelectElement
  const coachId = select.value
  if (dateError.value !== null) {
    select.value = list.value.coachId
    return
  }
  writeQuery({ start: draftStart.value, end: draftEnd.value, coachId, page: 1 })
}

function selectRoom(event: Event): void {
  const select = event.target as HTMLSelectElement
  const roomId = select.value
  if (dateError.value !== null) {
    select.value = list.value.roomId
    return
  }
  writeQuery({ start: draftStart.value, end: draftEnd.value, roomId, page: 1 })
}

function changePage(page: number): void {
  writeQuery({ page })
}

function changePageSize(pageSize: number): void {
  writeQuery({ pageSize, page: 1 })
}

// ---------- 所选课次 ----------

const selectedId = ref<EntityId | null>(null)
/** 点选时那一行的数据：翻页或换筛选后列表里不再有这节课次时，卡片靠它继续显示。 */
const selectedSnapshot = shallowRef<CourseSessionView | null>(null)

/** 所选课次：列表当前页里有就用列表里的最新数据，否则用点选时的那一份。 */
const selected = computed<CourseSessionView | null>(() => {
  const id = selectedId.value
  if (id === null) return null
  return data.value?.items.find(item => item.id === id) ?? selectedSnapshot.value
})

async function select(session: CourseSessionView): Promise<void> {
  // 有请求在途或结束课次的结果待核实时不换所选课次：这两个对话框跟着所选课次走，换了会把还没返回的请求丢在一边。
  if (busy.value) return
  selectedId.value = session.id
  selectedSnapshot.value = session
  // 单列布局（1023 以下）时卡片排在列表后面，可能离点的行很远：把它带进视野。
  if (!singleColumn()) return
  await nextTick()
  selectedZone.value?.scrollIntoView?.({ block: 'nearest' })
}

/** 当前是否单列布局。jsdom 没有 matchMedia，按桌面处理。 */
function singleColumn(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia('(max-width: 1023px)').matches
}

// ---------- 待核实记录 ----------

type ScheduleOperation = 'create_session' | 'cancel_session'

function isScheduleOperation(operation: PendingCommand['operation']): operation is ScheduleOperation {
  return operation === 'create_session' || operation === 'cancel_session'
}

/** 本页负责核实的记录：排课与取消课次；别的操作的记录留给各自的页面。 */
const pendingRecords = computed(() => pendingCommands.listFor(owner).filter(record => isScheduleOperation(record.operation)))

/** 每条记录最近一次查询的说明，按请求编号索引；还没有条目的记录显示为正在查询。 */
const checks = reactive(new Map<string, PendingNote>())
const recordNotice = ref<string | null>(null)
const createOutcome = ref<{ title: string; session: CourseSessionView } | null>(null)
/** 取消课次的待核实记录有了结论后的说明（如「服务端记录：课次已取消。」）。 */
const cancelOutcome = ref<string | null>(null)

/** 已经发出、还没有结论的请求编号：这些记录还在等结果，不按待核实显示。 */
const inflightRequests = reactive(new Set<string>())

const pendingPanels = computed(() => pendingRecords.value
  .filter(record => !inflightRequests.has(record.requestId))
  .map(record => ({
    record,
    note: checks.get(record.requestId) ?? 'checking',
    title: pendingSpecs[record.operation].label,
    summary: summaryOf(record),
  })))

const statusVisible = computed(() => createOutcome.value !== null || cancelOutcome.value !== null
  || recordNotice.value !== null || pendingPanels.value.length > 0)

/** 面板的摘要行：那次提交是什么、什么时候提交的。 */
function summaryOf(record: PendingCommand): string {
  let what = '这次操作'
  if (record.operation === 'create_session' && isSessionCreateInput(record.input)) {
    what = `${formatShortDateTime(record.input.startsAt)} 开始的课次`
  } else if (record.operation === 'cancel_session' && isSessionCancelInput(record.input)) {
    what = `课次 ${record.input.sessionId}`
  }
  return `${what}，提交于 ${formatShortDateTime(record.savedAt)}。`
}

/** 创建、取消、结束课次成功后让课次列表与这节课次的详情缓存失效；取消还会改动课次名单，一并失效。 */
function refreshCaches(sessionId: EntityId, withBookings = false): void {
  void queryClient.invalidateQueries({ queryKey: ['courseSessions'] })
  void queryClient.invalidateQueries({ queryKey: ['courseSession', owner, sessionId] })
  if (withBookings) void queryClient.invalidateQueries({ queryKey: ['sessionBookings'] })
}

/**
 * 按请求编号核实一条记录（进入页面时的自动查询与「再查一次」都走这里）：只发 GET，不重发。
 * 查到课次就是有了结论；404 是还没查到，面板说明后等用户再查；409 与 422 的记录已无法核实，清掉并提示从列表核对。
 */
async function check(record: PendingCommand): Promise<void> {
  if (!isScheduleOperation(record.operation)) return
  const requestId = record.requestId
  if (checks.get(requestId) === 'checking') return
  checks.set(requestId, 'checking')
  try {
    const session = await api.getSessionByRequest(requestId)
    // 2xx 但响应体不是课次视图：这次查询不算数，按查询失败处理，记录保留。
    if (!isCourseSessionView(session)) {
      settleCheck(requestId, 'failed')
      return
    }
    verified(record, session)
  } catch (failure) {
    if (failure instanceof ApiError && failure.status === 404) {
      settleCheck(requestId, 'missing')
      return
    }
    if (failure instanceof ApiError && (failure.status === 409 || failure.status === 422)) {
      pendingCommands.remove(owner, record)
      checks.delete(requestId)
      if (!unmounted) recordNotice.value = failure.status === 409 ? REQUEST_ID_TAKEN : REQUEST_ID_INVALID
      return
    }
    settleCheck(requestId, 'failed')
  }
}

function settleCheck(requestId: string, note: 'missing' | 'failed'): void {
  // 页面已卸载就不改界面；记录原样留着，下次进入页面时再核实。
  if (unmounted) return
  checks.set(requestId, note)
}

/** 查询有了结论：记录清除，缓存失效；页面还在时把结果显示出来。 */
function verified(record: PendingCommand, session: CourseSessionView): void {
  pendingCommands.remove(owner, record)
  checks.delete(record.requestId)
  refreshCaches(session.id, record.operation === 'cancel_session')
  if (unmounted) return
  if (record.operation === 'create_session') {
    createOutcome.value = { title: '服务端记录：课次已创建。', session }
    return
  }
  cancelOutcome.value = session.status === 'cancelled' ? '服务端记录：课次已取消。' : '服务端记录：课次尚未取消。'
  adopt(session)
}

/** 「去列表查看」：让列表重新拉取；排课的记录再按那次提交的时间与教练筛选，同值的课次会出现在结果里。 */
function browse(record: PendingCommand): void {
  void queryClient.invalidateQueries({ queryKey: ['courseSessions'] })
  if (record.operation !== 'create_session' || !isSessionCreateInput(record.input)) return
  const start = formatDate(record.input.startsAt)
  const end = formatDate(record.input.endsAt)
  draftStart.value = start
  draftEnd.value = end
  writeQuery({ start, end, status: DEFAULT_SCHEDULE_STATUS, coachId: record.input.coachId, page: 1 })
}

/** 刚出现一块结果说明（提交结果未知、创建成功）：它在表单按钮下方，可能不在视野里，带进视野。 */
async function scrollToStatus(): Promise<void> {
  await nextTick()
  statusZone.value?.scrollIntoView?.({ block: 'nearest' })
}

/** 创建或取消课次的请求已经发出：撤掉上一次的结果说明，记下这个在途的请求编号。 */
function onSent(requestId: string): void {
  createOutcome.value = null
  cancelOutcome.value = null
  recordNotice.value = null
  // 记录已经清除（成功或被拒绝）的请求编号不再需要记作在途。
  for (const id of [...inflightRequests]) {
    if (!pendingRecords.value.some(record => record.requestId === id)) inflightRequests.delete(id)
  }
  inflightRequests.add(requestId)
}

function onCreated(session: CourseSessionView): void {
  createOutcome.value = { title: '已创建课次', session }
}

/** 创建或取消课次的请求已经发出但没有拿到明确结果：按请求编号核实一次，并把面板带进视野。 */
function onUnknown(requestId: string): void {
  recordNotice.value = null
  inflightRequests.delete(requestId)
  const record = pendingRecords.value.find(item => item.requestId === requestId)
  if (!record) return
  void check(record)
  void scrollToStatus()
}

// 进入页面时已有排课或取消课次的待核实记录（刷新、或从横幅进来）：各自动查询一次，并把说明面板带进视野。
for (const record of pendingRecords.value) void check(record)

// ---------- 取消与结束课次 ----------

const cancelOpen = ref(false)
const completeOpen = ref(false)
/** 两个确认对话框的模板引用：按钮是否可用与离开确认都要读它们公开的「正在提交」与「结果待核实」。 */
const cancelDialog = ref<InstanceType<typeof SessionCancelDialog> | null>(null)
const completeDialog = ref<InstanceType<typeof SessionCompleteDialog> | null>(null)

/** 现在能不能结束课次：已排课且已经下课。最终以后端的判断为准，这里只提前拦住明显不可用的情况。 */
const canEnd = computed(() => selected.value !== null && canCompleteSession(selected.value))

/** 还在已排课状态时才有取消与结束课次。 */
const scheduled = computed(() => selected.value?.status === 'scheduled')

/** 学员名单页的地址：管理员在到课管理里看这节课次的名单。 */
const rosterPath = computed(() => (selected.value === null ? '' : rosterPathFor('admin', selected.value.id)))

/** 结束课次的请求在途或结果待核实。结束课次没有请求编号，这个状态只留在本页。 */
const completeUncertain = computed(() => completeDialog.value?.submitting === true
  || (completeDialog.value?.pending ?? null) !== null)

/** 有请求在途，或结束课次的结果待核实：这节课次的操作暂停，也不能换成别的课次。 */
const busy = computed(() => cancelDialog.value?.submitting === true || completeUncertain.value)

/**
 * 取消或结束成功后用服务端返回的课次更新所选课次：列表里这一行与卡片立刻换成最新状态，
 * 不等重新读取；筛选或翻页后列表里不再有它时，卡片靠点选时的那一份快照继续显示。
 */
function adopt(session: CourseSessionView): void {
  if (selectedId.value !== session.id) return
  selectedSnapshot.value = session
  queryClient.setQueriesData<Page<CourseSessionView>>({ queryKey: ['courseSessions', owner] }, (page) => (
    page === undefined ? page : { ...page, items: page.items.map(item => (item.id === session.id ? session : item)) }
  ))
}

/** 结束课次待核实面板的「去列表查看」：让列表重新拉取，课次状态以列表为准。 */
function refreshList(): void {
  void queryClient.invalidateQueries({ queryKey: ['courseSessions'] })
}

// ---------- 离开确认 ----------

/** 有待核实的记录，或创建、取消课次的请求在途：这些提交都有记录，离开后回来还会继续核实。 */
const withRecord = computed(() => pendingRecords.value.length > 0
  || (createForm.value?.submitting ?? false) || (cancelDialog.value?.submitting ?? false))

/** 有未提交内容、正在提交，或还有待核实的记录时，离开页面要先确认。 */
function needsGuard(): boolean {
  return withRecord.value || completeUncertain.value || (createForm.value?.draft ?? false)
}

/** 刷新或关闭标签页（beforeunload）要不要拦：判定与站内离开守卫同源（needsGuard）。 */
function needsUnloadGuard(): boolean {
  return needsGuard()
}

/** beforeunload 的监听：需要拦时取消事件并给 returnValue 赋值，确认框由浏览器自己显示，页面不加自定义文案。 */
function handleBeforeUnload(event: BeforeUnloadEvent): void {
  if (!needsUnloadGuard()) return
  event.preventDefault()
  event.returnValue = ''
}

const { confirming, resolveLeave } = useLeaveGuard(needsGuard, DRAFT_LEAVE)

/** 对话框文案按原因分两种：只是没提交的内容，或还有提交没确认结果（此时若表单也有内容，一并说明会丢）。 */
const leaveCopy = computed(() => {
  if (withRecord.value || completeUncertain.value) {
    const message = createForm.value?.draft
      ? '有提交还没有确认结果，表单里也有未提交的内容。离开后页面不再跟进核实，返回时需要重新填写。'
      : withRecord.value ? PENDING_LEAVE : COMPLETE_LEAVE
    return { title: '离开排课管理？', confirm: '离开', cancel: '留在这页', message }
  }
  return { title: '放弃已填写的内容？', confirm: '放弃', cancel: '继续填写', message: DRAFT_LEAVE }
})

onMounted(() => {
  window.addEventListener('beforeunload', handleBeforeUnload)
  if (pendingRecords.value.length > 0) void scrollToStatus()
})
onBeforeUnmount(() => {
  unmounted = true
  window.removeEventListener('beforeunload', handleBeforeUnload)
})
</script>
