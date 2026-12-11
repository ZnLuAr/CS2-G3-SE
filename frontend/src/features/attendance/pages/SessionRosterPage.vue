<template>
  <div class="page">
    <!-- 「没有找到这个课次」时状态卡自己带返回动作，顶部链接让位，避免同一页面出现两个同名链接 -->
    <RouterLink v-if="!notFound" class="back" :to="copy.backPath">返回{{ copy.backName }}</RouterLink>

    <ErrorState v-if="notFound" title="没有找到这个课次" :message="notFoundMessage">
      <template #actions>
        <RouterLink class="btn btn-secondary" :to="copy.backPath">返回{{ copy.backName }}</RouterLink>
      </template>
    </ErrorState>
    <LoadingState v-else-if="sessionQuery.isPending.value" message="正在加载课次详情…" />
    <!-- 还没有任何资料（首次加载）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="sessionQuery.isError.value && !sessionQuery.data.value"
      title="课次信息加载失败"
      :message="loadFailureMessage(sessionQuery.error.value)"
      retryable
      retry-label="重试"
      @retry="sessionQuery.refetch()"
    />
    <template v-else-if="sessionQuery.data.value">
      <!-- 已有资料后后台刷新失败：保留课次头与名单，只在上方补原因与重试入口 -->
      <ErrorState
        v-if="sessionQuery.isError.value"
        title="课次信息刷新失败"
        :message="loadFailureMessage(sessionQuery.error.value)"
        retryable
        retry-label="重试"
        @retry="sessionQuery.refetch()"
      />
      <section class="detail-block" aria-label="课次信息">
        <div class="sheet detail detail--session">
          <header class="session-identity">
            <p class="session-identity__name">{{ sessionQuery.data.value.courseName }}</p>
            <p class="session-identity__meta">
              <span class="num">{{ sessionTime.date }} {{ sessionTime.time }}</span>
              <SessionStatusBadge :status="sessionQuery.data.value.status" />
            </p>
            <p class="session-identity__id">课次编号 <span class="num">{{ sessionQuery.data.value.id }}</span></p>
          </header>
          <dl class="kv">
            <dt>类型</dt>
            <dd>{{ sessionQuery.data.value.kind === 'private' ? '私教课' : sessionQuery.data.value.kind }}</dd>
            <dt>时长</dt>
            <dd><span class="num">{{ sessionQuery.data.value.durationMinutes }}</span> 分钟</dd>
            <dt>教练</dt>
            <dd>{{ sessionQuery.data.value.coach.name }}</dd>
            <dt>场地</dt>
            <dd>{{ sessionQuery.data.value.room.name }}</dd>
            <dt>位置</dt>
            <dd :class="sessionQuery.data.value.room.location ? '' : 'empty-cell'">{{ sessionQuery.data.value.room.location || '—' }}</dd>
            <dt>开始时间</dt>
            <dd class="num">{{ formatDateTime(sessionQuery.data.value.startsAt) || '—' }}</dd>
            <dt>结束时间</dt>
            <dd class="num">{{ formatDateTime(sessionQuery.data.value.endsAt) || '—' }}</dd>
            <dt>容量</dt>
            <dd class="num">{{ sessionQuery.data.value.capacity }}</dd>
            <dt>已约</dt>
            <dd class="num">{{ sessionQuery.data.value.occupiedCount }}</dd>
            <dt>余位</dt>
            <dd><span class="num">{{ sessionQuery.data.value.availableCount }}</span></dd>
          </dl>
        </div>
      </section>

      <!-- 操作反馈区：成功 / 被拒绝走提示条（一次一条，新操作覆盖旧的）；结果未知走待核实面板 -->
      <NoticeBar v-if="notice" :variant="notice.variant">{{ notice.text }}</NoticeBar>
      <RosterVerifyPanel
        v-if="verify"
        :action="verify.action"
        :booking="verify.booking"
        :phase="verify.phase"
        @recheck="recheck"
      />

      <!-- 名单区：课次头没好不渲染（查询门控），这里只在课次头就绪后出现 -->
      <LoadingState v-if="bookingsQuery.isPending.value" message="正在加载学员名单…" />
      <ErrorState
        v-else-if="bookingsQuery.isError.value && !rosterSettled"
        title="学员名单加载失败"
        :message="loadFailureMessage(bookingsQuery.error.value)"
        retryable
        retry-label="重试"
        @retry="bookingsQuery.refetch()"
      />
      <template v-else-if="bookingsQuery.data.value">
        <ErrorState
          v-if="bookingsQuery.isError.value"
          title="学员名单刷新失败"
          :message="loadFailureMessage(bookingsQuery.error.value)"
          retryable
          retry-label="重试"
          @retry="bookingsQuery.refetch()"
        />
        <EmptyState
          v-if="rosterSettled && bookingsQuery.data.value.items.length === 0"
          title="这节课还没有预约记录"
          message="会员预约后会出现在这里。"
        />
        <template v-else>
          <div class="table-block">
            <span v-if="bookingsQuery.isFetching.value" class="updating" role="status">正在更新…</span>
            <div class="sheet">
              <table class="data roster-table">
                <thead>
                  <tr>
                    <th class="c-name" scope="col">会员</th>
                    <th class="c-id" scope="col">会员编号</th>
                    <th class="c-phone" scope="col">课包编号</th>
                    <th class="c-status" scope="col">状态</th>
                    <th class="c-created" scope="col">签到时间</th>
                    <th class="c-created" scope="col">结算 / 关闭时间</th>
                    <th scope="col">动作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in bookingsQuery.data.value.items" :key="row.id">
                    <td class="c-name">{{ row.memberName }}</td>
                    <td class="c-id num">{{ row.memberId }}</td>
                    <td class="c-phone num" data-label="课包编号">{{ row.lessonPackageId }}</td>
                    <td class="c-status"><BookingStatusBadge :status="row.status" /></td>
                    <td class="c-created num" data-label="签到时间" :class="{ 'empty-cell': row.checkedInAt === null }">{{ formatDateTime(row.checkedInAt) || '—' }}</td>
                    <td class="c-created num" data-label="结算 / 关闭时间" :class="{ 'empty-cell': row.closedAt === null }">{{ formatDateTime(row.closedAt) || '—' }}</td>
                    <td>
                      <BookingActions :booking="row" :now="now" :busy="busyFor(row.id)" :any-busy="actionState !== null" @submit="action => submit(row, action)" />
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
          <PaginationBar
            :page="bookingsQuery.data.value.page"
            :page-size="bookingsQuery.data.value.pageSize"
            :total="bookingsQuery.data.value.total"
            noun="条预约"
            :page-size-options="PAGE_SIZES"
            @update:page="changePage"
            @update:page-size="changePageSize"
          />
        </template>
      </template>
      <p class="footnote">时间按浏览器时区显示。消课与缺席的课包变动以结算结果为准；课包余额查询入口随后续功能提供。</p>
    </template>
  </div>
</template>
<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import EmptyState from '../../../shared/components/EmptyState.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import PaginationBar from '../../../shared/components/PaginationBar.vue'
import { ApiError, isUnknownOutcome, loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../shared/api/types'
import { formatDateTime } from '../../../shared/format'
import { invalidCourseSessionResponse, isCourseSessionView, useCourseSessionApi } from '../../courses/sessions/api'
import { sessionTimeParts } from '../../courses/sessions/sessionFormat'
import SessionStatusBadge from '../../courses/sessions/components/SessionStatusBadge.vue'
import {
  invalidAttendanceResponse, isBookingPage, isBookingView, isConsumptionView, useAttendanceApi,
} from '../api'
import type { BookingView, ConsumptionView, RosterActionType, VerifyPhase } from '../api'
import { PAGE_SIZES } from '../listQuery'
import BookingActions from '../components/BookingActions.vue'
import BookingStatusBadge from '../components/BookingStatusBadge.vue'
import RosterVerifyPanel from '../components/RosterVerifyPanel.vue'

/**
 * 学员名单页本体：教练（/coach/sessions/:sessionId/attendees）与管理员
 * （/admin/attendance/sessions/:sessionId）共用，模式只影响返回目标。
 * 两个查询：课次头复用课表域的详情键（写操作后失效它刷新占用与余位）；名单按课次分页。
 * 写操作提交结果未知时绝不重发：进入待核实面板，用只读名单重取按预约编号比对状态字段（硬要求一）。
 */
const props = defineProps<{ mode: 'coach' | 'admin' }>()

const api = useAttendanceApi()
const sessionApi = useCourseSessionApi()
const route = useRoute()
const queryClient = useQueryClient()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页并清空缓存，所以账号只在 setup 读一次。
// Pinia store 的状态属性在实例上是解包后的值（与会员、课表页同口径）；测试提供方也用解包后的形状。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

const copy = computed(() => props.mode === 'coach'
  ? { backPath: '/coach/attendance', backName: '到课记录' }
  : { backPath: '/admin/attendance', backName: '到课管理' })

/** 要查询的课次编号：从路由参数取，不是规范编号时不发请求。 */
const sessionId = computed<EntityId | undefined>(() => {
  const param = route.params.sessionId
  return typeof param === 'string' && isEntityId(param) ? param : undefined
})

// useQuery 返回一组 ref；解构后在模板里用 .value 访问。2xx 响应体先过形状校验，不过按读取失败处理。
const sessionQuery = useQuery({
  queryKey: ['courseSession', owner, sessionId],
  queryFn: ({ queryKey, signal }) => {
    const requested = queryKey[2] as EntityId
    return sessionApi.getSession(requested, signal).then((view) => {
      if (!isCourseSessionView(view)) throw invalidCourseSessionResponse()
      return view
    })
  },
  // 编号不合法时根本不发请求，页面直接显示「没有找到这个课次」。
  enabled: computed(() => sessionId.value !== undefined),
})

/** 后端对「不存在」和「越权查看」统一返回 404（不泄露课次是否存在），编号不合法也归到同一种展示。 */
const notFound = computed(() => sessionId.value === undefined
  || (sessionQuery.isError.value && sessionQuery.error.value instanceof ApiError && sessionQuery.error.value.status === 404))

const notFoundMessage = computed(() => {
  if (sessionId.value !== undefined) return '这个课次不存在，或当前账号无法查看。'
  return '课次编号应是不以 0 开头的正整数，请从课程安排重新进入。'
})

/** 课次头标识区的起止时间两段（日期与时分），课次数据变化时跟随重算。 */
const sessionTime = computed(() => {
  const view = sessionQuery.data.value
  return view !== undefined
    ? sessionTimeParts(view.startsAt, view.endsAt)
    : { date: '', time: '' }
})

// 名单分页用页面内的局部状态：名单极短（私教课容量 1），换页不是要分享的界面状态，不进地址栏。
const rosterPage = ref(1)
const rosterPageSize = ref(20)

// 名单查询与课次头共用门控：课次头没好不发名单请求（页面也不渲染名单区）。
const bookingsQuery = useQuery({
  queryKey: ['sessionBookings', owner, sessionId, rosterPage, rosterPageSize],
  queryFn: async ({ queryKey, signal }) => {
    // 查询键里的 ref 由 vue-query 解包成原始值，这里拿到的就是页码数字本身。
    const requested = { page: queryKey[3] as number, pageSize: queryKey[4] as number }
    const page = await api.listSessionBookings(queryKey[2] as EntityId, requested, signal)
    if (!isBookingPage(page)) throw invalidAttendanceResponse()
    return page
  },
  placeholderData: keepPreviousData,
  enabled: computed(() => sessionId.value !== undefined && sessionQuery.data.value !== undefined),
})

/** 当前名单查询已经拿到自己的结果；翻页期间 data 是上一页的占位数据。 */
const rosterSettled = computed(() => bookingsQuery.data.value !== undefined && !bookingsQuery.isPlaceholderData.value)

/** 页面持有的当前时钟（毫秒）：动作显隐按它与课次起止时间比较；每 60 秒更新，数据返回时 computed 随依赖自动重算。 */
const now = ref(Date.now())
let clockTimer: number | undefined
onMounted(() => {
  clockTimer = window.setInterval(() => { now.value = Date.now() }, 60_000)
})
onUnmounted(() => window.clearInterval(clockTimer))

// ---- 操作反馈与提交状态 -------------------------------------------------

interface ActionFeedback { variant: 'ok' | 'err' | 'info'; text: string }
interface VerifyState { action: RosterActionType; bookingId: EntityId; phase: VerifyPhase; booking: BookingView }

/** 一次一条的操作反馈；null 表示没有待展示的反馈。 */
const notice = ref<ActionFeedback | null>(null)
/** 待核实的动作与当前结论；null 表示没有在核实的提交。 */
const verify = ref<VerifyState | null>(null)
/** 全表唯一在途的动作；提交期间该行按钮禁用，其余行不锁。 */
const actionState = ref<{ action: RosterActionType; bookingId: EntityId } | null>(null)
/** 提交序号：迟到响应按序号丢弃，不写页面状态（页面卸载或换课次后返回的响应同样作废）。 */
let submissionSeq = 0

function busyFor(bookingId: EntityId): RosterActionType | null {
  return actionState.value !== null && actionState.value.bookingId === bookingId ? actionState.value.action : null
}

// 同一条路由记录内只换课次编号（手改地址栏、历史记录回到另一课次）时组件实例复用、不重新挂载：
// 提示条、核实面板、在途动作与名单页码都不带进新课次；提交序号自增让在途提交的迟到响应不再写状态。
watch(sessionId, () => {
  submissionSeq += 1
  notice.value = null
  verify.value = null
  actionState.value = null
  rosterPage.value = 1
})

function callAction(action: RosterActionType, bookingId: EntityId): Promise<BookingView | ConsumptionView> {
  switch (action) {
    case 'check-in': return api.checkIn(bookingId)
    case 'present': return api.correctAttendance(bookingId, true)
    case 'absent': return api.correctAttendance(bookingId, false)
    case 'complete': return api.completeLesson(bookingId)
    case 'no-show': return api.markNoShow(bookingId)
  }
}

/** 成功反馈只陈述返回记录的事实（时间、编号来自服务端响应）。 */
function successText(action: RosterActionType, result: BookingView | ConsumptionView): string {
  switch (action) {
    case 'check-in': return `已为 ${(result as BookingView).memberName} 签到，签到时间 ${formatDateTime((result as BookingView).checkedInAt)}。`
    case 'present': return `已补签：${(result as BookingView).memberName} 到场，签到时间 ${formatDateTime((result as BookingView).checkedInAt)}。`
    case 'absent': return `已更正为未到场：${(result as BookingView).memberName} 的签到记录已撤销。`
    case 'complete': return `已完成消课：课包 ${(result as ConsumptionView).lessonPackageId} 扣除 1 节，完成时间 ${formatDateTime((result as ConsumptionView).completedAt)}，操作者账号 ${(result as ConsumptionView).operatorId}。`
    case 'no-show': return '已标记缺席：已释放 1 节课包占用，不扣除课节。'
  }
}

/** 写操作之后的缓存失效范围：该课次名单、课次详情（占用与余位）、课表与到课列表（名额列）。
 * 键里用 sessionId.value 而非 ref 本身：invalidateQueries 按键做哈希匹配，不解包查询键里的 ref。 */
function refreshAfterWrite(): void {
  void queryClient.invalidateQueries({ queryKey: ['sessionBookings', owner, sessionId.value] })
  void queryClient.invalidateQueries({ queryKey: ['courseSession', owner, sessionId.value] })
  void queryClient.invalidateQueries({ queryKey: ['courseSessions', owner] })
}

/** 名单与课次头两个查询的失效（名单刷新由待核实流程自己触发时不重复失效课次列表）。 */
function refreshOccupancy(): void {
  void queryClient.invalidateQueries({ queryKey: ['courseSession', owner, sessionId.value] })
  void queryClient.invalidateQueries({ queryKey: ['courseSessions', owner] })
}

/** 进入结果待核实：立即用只读名单路由重取（绕过 staleTime），面板等待名单返回后按状态字段比对。 */
function enterVerify(action: RosterActionType, booking: BookingView): void {
  verify.value = { action, bookingId: booking.id, phase: 'checking', booking }
  void queryClient.invalidateQueries({ queryKey: ['sessionBookings', owner, sessionId.value] })
}

/** 名单重取返回后按动作的目标状态比对：能确认的只是「服务端记录现状」，不声称由本次提交建立（不变量 I4）。 */
function targetAchieved(action: RosterActionType, row: BookingView): boolean {
  if (action === 'check-in' || action === 'present') return row.status === 'checked_in'
  if (action === 'absent') return row.status === 'reserved' && row.checkedInAt === null
  if (action === 'complete') return row.status === 'completed'
  return row.status === 'no_show'
}

// 监听源里带上 dataUpdatedAt：重取结果与上次深相等时结构共享让 data 引用不变，
// 没有它面板会停在「正在核对」，永远等不到结论推进。
watch(() => [bookingsQuery.data.value, bookingsQuery.isError.value, bookingsQuery.dataUpdatedAt.value] as const, ([page, hasError]) => {
  const current = verify.value
  // 只在结论未定（查询中或查询失败）时自动推进；已有结论保持不变，「再查一次」会把它重置回 checking。
  if (!current || (current.phase !== 'checking' && current.phase !== 'unavailable')) return
  if (hasError) {
    verify.value = { ...current, phase: 'unavailable' }
    return
  }
  if (!page) return
  const row = page.items.find(item => item.id === current.bookingId)
  if (!row) {
    // 名单里找不到：预约已不在（可能被取消），收起面板并把事实写进提示条。
    verify.value = null
    notice.value = { variant: 'info', text: '这条预约不在当前名单里（可能已被取消），名单已刷新。' }
    refreshOccupancy()
    return
  }
  const achieved = targetAchieved(current.action, row)
  verify.value = { ...current, phase: achieved ? 'confirmed' : 'unconfirmed', booking: row }
  if (achieved) refreshOccupancy()
})

/** 面板上的「再查一次」：只重跑只读名单查询，不发任何写请求。 */
function recheck(): void {
  const current = verify.value
  if (!current) return
  verify.value = { ...current, phase: 'checking' }
  void queryClient.invalidateQueries({ queryKey: ['sessionBookings', owner, sessionId.value] })
}

/** 名单行的动作入口：确认对话框确认后走到这里。同一时刻只允许一个在途动作。 */
async function submit(row: BookingView, action: RosterActionType): Promise<void> {
  if (actionState.value !== null) return
  actionState.value = { action, bookingId: row.id }
  notice.value = null
  verify.value = null
  const seq = ++submissionSeq
  try {
    const result = await callAction(action, row.id)
    if (seq !== submissionSeq) return
    // 2xx 响应体也过形状校验：形状不对时不能声称成功，按结果未知进入核实流程。
    const shapeOk = action === 'complete' ? isConsumptionView(result) : isBookingView(result)
    if (!shapeOk) {
      enterVerify(action, row)
      return
    }
    notice.value = { variant: 'ok', text: successText(action, result) }
    refreshAfterWrite()
  } catch (error) {
    if (seq !== submissionSeq) return
    if (isUnknownOutcome(error)) {
      // 网络错误、超时、5xx、action=verify：同一次提交绝不重发，进核实面板。
      enterVerify(action, row)
      return
    }
    // 明确被拒绝（4xx）：显示后端原句；409 与 404 之后名单可能已被他人改变，刷新名单与占用。
    notice.value = { variant: 'err', text: error instanceof ApiError ? error.message : '操作没有完成，请稍后重试。' }
    if (error instanceof ApiError && (error.status === 409 || error.status === 404)) refreshAfterWrite()
  } finally {
    if (seq === submissionSeq) actionState.value = null
  }
}

function changePage(page: number): void {
  rosterPage.value = page
}

function changePageSize(pageSize: number): void {
  rosterPageSize.value = pageSize
  rosterPage.value = 1
}
</script>
