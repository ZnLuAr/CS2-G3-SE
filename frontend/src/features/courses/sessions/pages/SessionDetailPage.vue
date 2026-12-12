<template>
  <div class="page">
    <!-- 「没有找到这个课次」时状态卡自己带返回动作，顶部链接让位，避免同一页面出现两个同名链接 -->
    <RouterLink v-if="!notFound" class="back" :to="backLink.to">{{ backLink.label }}</RouterLink>

    <ErrorState v-if="notFound" title="没有找到这个课次" :message="notFoundMessage">
      <template #actions>
        <RouterLink class="btn btn-secondary" :to="backLink.to">{{ backLink.label }}</RouterLink>
      </template>
    </ErrorState>
    <LoadingState v-else-if="isPending" message="正在加载课次详情…" />
    <!-- 还没有任何资料（首次加载）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !data"
      title="课次详情加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 已有资料后后台刷新失败：保留下方详情，只在上方补原因与重试入口 -->
      <ErrorState
        v-if="isError"
        title="课次详情刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <section class="detail-block" aria-label="课次信息">
        <div class="sheet detail detail--session">
          <header class="session-identity">
            <p class="session-identity__name">{{ data.courseName }}</p>
            <p class="session-identity__meta">
              <span class="num">{{ sessionTimeParts(data.startsAt, data.endsAt).date }} {{ sessionTimeParts(data.startsAt, data.endsAt).time }}</span>
              <SessionStatusBadge :status="data.status" />
            </p>
            <p class="session-identity__id">课次编号 <span class="num">{{ data.id }}</span></p>
          </header>
          <dl class="kv">
            <dt>类型</dt>
            <dd>{{ data.kind === 'private' ? '私教课' : data.kind }}</dd>
            <dt>时长</dt>
            <dd><span class="num">{{ data.durationMinutes }}</span> 分钟</dd>
            <dt>教练</dt>
            <dd>{{ data.coach.name }}</dd>
            <dt>场地</dt>
            <dd>{{ data.room.name }}</dd>
            <dt>位置</dt>
            <dd :class="data.room.location ? '' : 'empty-cell'">{{ data.room.location || '—' }}</dd>
            <dt>开始时间</dt>
            <dd class="num">{{ formatDateTime(data.startsAt) || '—' }}</dd>
            <dt>结束时间</dt>
            <dd class="num">{{ formatDateTime(data.endsAt) || '—' }}</dd>
            <dt>容量</dt>
            <dd class="num">{{ data.capacity }}</dd>
            <dt>已约</dt>
            <dd class="num">{{ data.occupiedCount }}</dd>
            <dt>余位</dt>
            <dd>
              <span class="num">{{ data.availableCount }}</span>
              <span v-if="data.availableCount === 0" class="badge badge-muted">已满</span>
            </dd>
          </dl>
        </div>
        <!-- 会员预约动作：课次可约时显示「预约」；提交结果与去向说明在本区提示，不再另起区域 -->
        <section v-if="canBook || bookingNotice" class="booking-panel" aria-label="预约该课次">
          <NoticeBar v-if="bookingNotice" :variant="bookingNotice.variant">
            <p>{{ bookingNotice.text }}</p>
            <template v-if="bookingNotice.toBookings" #actions>
              <RouterLink class="btn btn-secondary" to="/bookings">查看我的预约</RouterLink>
            </template>
            <template v-else-if="bookingNotice.toWaitlist" #actions>
              <RouterLink class="btn btn-secondary" to="/waitlist">查看我的候补</RouterLink>
            </template>
          </NoticeBar>
          <button v-else type="button" class="btn btn-primary" :disabled="bookPending" @click="openBookingDialog">预约</button>
        </section>
        <!-- 动作区（本课教练）：学员名单、结束课次；会员的预约动作不在这一段。管理员的同一组动作在排课管理页 -->
        <section v-if="canManage" class="detail-block scheduling-action-area" aria-label="课次操作">
          <div class="scheduling-actions">
            <RouterLink class="btn btn-secondary" :to="rosterPathFor(role, data.id)">学员名单</RouterLink>
            <button
              v-if="data.status === 'scheduled'"
              type="button"
              class="btn btn-secondary"
              :disabled="ending || !canEnd"
              :aria-describedby="canEnd ? undefined : 'session-end-hint'"
              @click="completing = true"
            >结束课次</button>
          </div>
          <p v-if="data.status === 'scheduled' && !canEnd" id="session-end-hint" class="scheduling-note">下课后才能结束课次。</p>
          <SessionCompleteDialog :key="data.id" ref="completeDialog" v-model:open="completing" :session="data" @browse="goBack" />
        </section>
        <p class="footnote">时间按浏览器时区显示。</p>
      </section>

      <!-- 对话框随动作区一起挂载：非会员或课次不可约时不渲染，页面上不出现隐藏的主按钮 -->
      <BookDialog
        v-if="canBook || bookingNotice"
        ref="bookDialog"
        :open="bookDialogOpen"
        role="member"
        :session="data"
        :pending="bookPending"
        :error="bookError"
        @update:open="bookDialogOpen = $event"
        @confirm="confirmBooking"
      />
    </template>

    <!-- 离开确认：结束课次的请求在途或结果待核实时，站内离开与路由参数更新先弹确认 -->
    <ConfirmDialog
      v-if="confirming"
      v-model:open="confirming"
      title="离开课次详情？"
      :message="COMPLETE_LEAVE"
      confirm-label="离开"
      cancel-label="留在这页"
      danger
      @confirm="resolveLeave(true)"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../../shared/components/NoticeBar.vue'
import ConfirmDialog from '../../../../shared/components/ConfirmDialog.vue'
import { useLeaveGuard } from '../../../../shared/leaveGuard'
import { ApiError, isUnknownOutcome, loadFailureMessage } from '../../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../../shared/api/types'
import { formatDateTime } from '../../../../shared/format'
import { newRequestId } from '../../../../shared/requests'
import { bookingErrorText, isBookingView, useReservationsApi } from '../../../reservations/api'
import BookDialog from '../../../reservations/components/BookDialog.vue'
import {
  isWaitlistView, useWaitlistApi, waitlistErrorText, waitlistJoinedText,
} from '../../../reservations/waitlist/api'
import { invalidCourseSessionResponse, isCourseSessionView, useCourseSessionApi } from '../api'
import { sessionTimeParts } from '../sessionFormat'
import SessionStatusBadge from '../components/SessionStatusBadge.vue'
import SessionCompleteDialog from '../../scheduling/components/SessionCompleteDialog.vue'
import { canCompleteSession, COMPLETE_LEAVE, rosterPathFor, sessionsPathFor } from '../../scheduling/sessionActions'

const api = useCourseSessionApi()
const reservations = useReservationsApi()
const waitlist = useWaitlistApi()
const queryClient = useQueryClient()
const route = useRoute()
const { auth, pendingCommands } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页并清空缓存，所以账号只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'

/** 返回链接按角色区分：前台与管理员从课程推荐页下钻进入、回到课程推荐页，会员回课程安排，教练回自己的课表。 */
const backLink = computed(() => {
  const role = auth.actor?.role
  if (role === 'receptionist' || role === 'admin')
    return { to: '/front/recommendations', label: '返回课程推荐' }
  return { to: sessionsPathFor(role), label: '返回课程安排' }
})

/** 要查询的课次编号：从路由参数取，不是规范编号时不发请求。 */
const sessionId = computed<EntityId | undefined>(() => {
  const param = route.params.sessionId
  return typeof param === 'string' && isEntityId(param) ? param : undefined
})

// useQuery 返回一组 ref，解构后在模板里直接使用；查询键带上当前账号与编号，取消信号交给接口适配。
// 2xx 响应体先过形状校验：不过就按读取失败处理，不渲染残缺内容。
const { data, isPending, isError, error, refetch } = useQuery({
  queryKey: ['courseSession', owner, sessionId],
  queryFn: ({ queryKey, signal }) => {
    const requested = queryKey[2] as EntityId
    return api.getSession(requested, signal).then((view) => {
      if (!isCourseSessionView(view)) throw invalidCourseSessionResponse()
      return view
    })
  },
  // 编号不合法时根本不发请求，页面直接显示「没有找到这个课次」。
  enabled: computed(() => sessionId.value !== undefined),
})

/** 后端对「不存在」和「越权查看」统一返回 404（不泄露课次是否存在），编号不合法也归到同一种展示。 */
const notFound = computed(() => sessionId.value === undefined
  || (isError.value && error.value instanceof ApiError && error.value.status === 404))

// 编号非法的提示按角色指向来路：会员与教练分别从课程安排和课表进入，前台与管理员从课程推荐进入（与 backLink 同一判定）。
const notFoundMessage = computed(() => {
  if (sessionId.value !== undefined) return '这个课次不存在，或当前账号无法查看。'
  const fromRecommendations = backLink.value.to === '/front/recommendations'
  return fromRecommendations
    ? '课次编号应是不以 0 开头的正整数，请从课程推荐重新进入。'
    : '课次编号应是不以 0 开头的正整数，请从课表或课程安排重新进入。'
})

// ===== 会员预约（预约动作与确认对话框） =====

/** 预约入口的显示条件：会员登录、课次已排且未开课（开始时间在将来）。满员也显示，提交后由后端拒绝并说明。 */
const canBook = computed(() => {
  const actor = auth.actor
  if (actor === null || actor.role !== 'member' || actor.memberId === null) return false
  const session = data.value
  if (!session || session.status !== 'scheduled') return false
  const startsAt = new Date(session.startsAt).getTime()
  return !Number.isNaN(startsAt) && startsAt > Date.now()
})

const bookDialogOpen = ref(false)
const bookPending = ref(false)
const bookError = ref<string | null>(null)
/** 预约对话框的引用：满员拒绝后用它把对话框切到候补确认态，被告知尚有空位后切回预约态。 */
const bookDialog = ref<{ switchMode: (mode: 'book' | 'waitlist') => void } | null>(null)
/** 动作区的提示条：成功结论与结果未知的说明；服务端拒绝显示在对话框里，不上这里。 */
const bookingNotice = ref<{ variant: 'ok' | 'warn'; text: string; toBookings?: boolean; toWaitlist?: boolean } | null>(null)

// 课次编号变化时组件被复用（同一路由、参数不同，浏览器前进后退会触发）：上一课次的预约提示与提交状态不属于新课次，
// 动作区与对话框复位成干净状态；在途提交的迟到结果见 confirmBooking 里的处理。
watch(sessionId, () => {
  bookingNotice.value = null
  bookPending.value = false
  bookError.value = null
  bookDialogOpen.value = false
})

function openBookingDialog(): void {
  bookError.value = null
  bookDialogOpen.value = true
}

/** 后端要求回登录页或退出到服务不可用页的错误：全局处理器已接手，页面不再提示。 */
function handledGlobally(failure: unknown): boolean {
  return failure instanceof ApiError && (failure.payload.action === 'login' || failure.payload.action === 'exit')
}

async function confirmBooking({ lessonPackageId, mode }: { lessonPackageId: EntityId; mode: 'book' | 'waitlist' }): Promise<void> {
  if (mode === 'waitlist') {
    await confirmWaitlistJoin(lessonPackageId)
    return
  }
  const actor = auth.actor
  const session = data.value
  if (!session || actor === null || actor.memberId === null || bookPending.value) return
  bookPending.value = true
  bookError.value = null
  const input = { memberId: actor.memberId, sessionId: session.id, lessonPackageId }
  const requestId = newRequestId()
  // 记下提交时的课次：续体回来时路由若已换到别的课次（换课次的监听已把动作区复位），迟到的结果只做缓存写入与查询失效，不写提示、不动按钮与对话框。
  const submittedSessionId = session.id
  const movedToAnotherSession = (): boolean => sessionId.value !== submittedSessionId
  let view: unknown
  try {
    view = await reservations.book(input, requestId)
  } catch (caught) {
    if (!movedToAnotherSession()) bookPending.value = false
    if (handledGlobally(caught)) return
    if (isUnknownOutcome(caught) || !(caught instanceof ApiError)) {
      // 结果未知：不重发，请求编号存进待核实记录，交给「我的预约」页核实；换了课次也照存，只是不在页面上提示。
      if (!movedToAnotherSession()) bookDialogOpen.value = false
      startUnknownBooking(input, requestId, movedToAnotherSession())
      return
    }
    if (caught.status === 409 && caught.payload.errorType === 'CapacityExceeded') {
      // 课次已满：同一对话框切到候补确认态，已选课包保留，由用户决定是否加入候补。
      bookError.value = null
      bookDialog.value?.switchMode('waitlist')
      return
    }
    if (!movedToAnotherSession()) bookError.value = bookingErrorText(caught)
    return
  }
  if (!movedToAnotherSession()) bookPending.value = false
  // 2xx 但响应体不是合同形状的预约对象：结果按未知处理，不当作已预约。
  if (!isBookingView(view)) {
    if (!movedToAnotherSession()) bookDialogOpen.value = false
    startUnknownBooking(input, requestId, movedToAnotherSession())
    return
  }
  if (!movedToAnotherSession()) bookDialogOpen.value = false
  invalidateForBooking(session.id, view.id)
  // 迟到的成功结果只失效缓存，「已预约」提示不落在新课次的动作区上。
  if (!movedToAnotherSession()) bookingNotice.value = { variant: 'ok', text: '已预约。', toBookings: true }
}

/** 候补确认态的提交：用新的请求编号加入候补（两步不共享事务，不复用预约提交的编号）。 */
async function confirmWaitlistJoin(lessonPackageId: EntityId): Promise<void> {
  const actor = auth.actor
  const session = data.value
  if (!session || actor === null || actor.memberId === null || bookPending.value) return
  bookPending.value = true
  bookError.value = null
  const input = { memberId: actor.memberId, sessionId: session.id, lessonPackageId }
  const requestId = newRequestId()
  let view: unknown
  try {
    view = await waitlist.joinWaitlist(input, requestId)
  } catch (caught) {
    bookPending.value = false
    if (handledGlobally(caught)) return
    if (isUnknownOutcome(caught) || !(caught instanceof ApiError)) {
      // 结果未知：不重发，请求编号存进待核实记录，交给「我的候补」页核实。
      bookDialogOpen.value = false
      startUnknownWaitlist(input, requestId)
      return
    }
    if (caught.status === 409 && caught.payload.errorType === 'SessionNotFull') {
      // 空位刚被释放：服务端按专用的错误类型拒绝入队，提示并切回预约态，刷新课次数据让余位跟上。
      bookError.value = waitlistErrorText(caught)
      bookDialog.value?.switchMode('book')
      void queryClient.invalidateQueries({ queryKey: ['courseSession', owner, session.id] })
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
    startUnknownWaitlist(input, requestId)
    return
  }
  bookDialogOpen.value = false
  // 入队不占容量：只失效候补相关缓存，课次余位与预约缓存不动。
  void queryClient.invalidateQueries({ queryKey: ['waitlist'] })
  void queryClient.invalidateQueries({ queryKey: ['waitlistEntry', owner, view.id] })
  void queryClient.invalidateQueries({ queryKey: ['sessionWaitlistSummary', owner, session.id] })
  bookingNotice.value = { variant: 'ok', text: waitlistJoinedText(view), toWaitlist: true }
}

/** 候补提交结果未知时存待核实记录：存不下来（浏览器存储不可用）也要让用户知道去哪里核对。 */
function startUnknownWaitlist(input: { memberId: string; sessionId: string; lessonPackageId: string }, requestId: string): void {
  try {
    pendingCommands.save(owner, { requestId, operation: 'join_waitlist', input, savedAt: new Date().toISOString() })
  } catch {
    bookingNotice.value = {
      variant: 'warn',
      text: '浏览器存储不可用，无法记录本次请求编号。请允许本站使用站点存储后刷新页面，再核对候补结果。',
      toWaitlist: false,
    }
    return
  }
  bookingNotice.value = {
    variant: 'warn',
    text: '候补提交结果还没有核实。请到我的候补页核实结果，不要重复提交。',
    toWaitlist: true,
  }
}

/**
 * 结果未知时存待核实记录：存不下来（浏览器存储不可用）也要让用户知道去哪里核对。
 * 已换课次的迟到结果仍照存记录（到「我的预约」页核实），但不显示提示。
 */
function startUnknownBooking(input: { memberId: string; sessionId: string; lessonPackageId: string }, requestId: string, movedToAnotherSession: boolean): void {
  try {
    pendingCommands.save(owner, { requestId, operation: 'book', input, savedAt: new Date().toISOString() })
  } catch {
    if (!movedToAnotherSession) {
      bookingNotice.value = {
        variant: 'warn',
        text: '浏览器存储不可用，无法记录本次请求编号。请允许本站使用站点存储后刷新页面，再核对预约结果。',
        toBookings: false,
      }
    }
    return
  }
  if (!movedToAnotherSession) {
    bookingNotice.value = {
      variant: 'warn',
      text: '预约提交结果还没有核实。请到我的预约页核实结果，不要重复提交。',
      toBookings: true,
    }
  }
}

/** 预约提交后的缓存失效：课次详情与课表（余位变化）、我的预约列表与详情、课次名单。 */
function invalidateForBooking(sessionIdValue: EntityId, bookingId: EntityId): void {
  void queryClient.invalidateQueries({ queryKey: ['courseSession', owner, sessionIdValue] })
  void queryClient.invalidateQueries({ queryKey: ['courseSessions'] })
  void queryClient.invalidateQueries({ queryKey: ['bookings'] })
  void queryClient.invalidateQueries({ queryKey: ['booking', owner, bookingId] })
  void queryClient.invalidateQueries({ queryKey: ['sessionBookings'] })
}

// ---------- 本课教练的操作：学员名单、结束课次 ----------

const router = useRouter()
// 角色与教练编号只在 setup 读一次：切换账号会卸载本页。
const role = auth.actor?.role
const coachId = auth.actor?.coachId

/** 结束课次后「去列表查看」的目标：教练回我的课表。头部返回链接按进入路径区分，见 backLink。 */
const backTarget = computed(() => sessionsPathFor(role))

/** 动作区只对这节课的教练显示（会员看不到）；管理员的同一组动作在排课管理页的所选课次卡上。 */
const canManage = computed(() => {
  if (data.value === undefined) return false
  return role === 'coach' && coachId === data.value.coach.id
})

/** 现在能不能结束课次：已排课且已经下课。最终以后端的判断为准，这里只提前拦住明显不可用的情况。 */
const canEnd = computed(() => data.value !== undefined && canCompleteSession(data.value))

const completing = ref(false)
const completeDialog = ref<InstanceType<typeof SessionCompleteDialog> | null>(null)

/** 结束课次的请求在途或结果待核实：结束入口暂停，结果未确认前不重发。 */
const ending = computed(() => completeDialog.value?.submitting === true
  || (completeDialog.value?.pending ?? null) !== null)

// ---------- 离开确认 ----------

/** 用户已确认离开（如待核实面板的「去列表查看」）：这次导航结束之前，站内离开守卫不再拦。 */
const departing = ref(false)

/** 结束课次的请求在途或结果待核实、又不是已确认的离开时，站内离开要先确认。 */
const needsGuard = computed(() => ending.value && !departing.value)

const { confirming, resolveLeave } = useLeaveGuard(needsGuard, COMPLETE_LEAVE)

/** 刷新或关闭标签页（beforeunload）要不要拦：结束课次的请求在途或结果待核实时要拦，离开会丢掉拿到结果的机会。 */
function needsUnloadGuard(): boolean {
  return ending.value
}

/** beforeunload 的监听：需要拦时取消事件并给 returnValue 赋值，确认框由浏览器自己显示，页面不加自定义文案。 */
function handleBeforeUnload(event: BeforeUnloadEvent): void {
  if (!needsUnloadGuard()) return
  event.preventDefault()
  event.returnValue = ''
}

/** 待核实面板的「去列表查看」：回到当前角色的课次列表，课次状态以列表为准。 */
function goBack(): void {
  departing.value = true
  // 全局 staleTime 是 30 秒，不失效的话回到列表看到的仍是操作前的状态；结束课次结果未知或核实失败时
  // 不会经由别的路径失效，所以在这里让课次列表与这节课次的详情都重新读取。
  void queryClient.invalidateQueries({ queryKey: ['courseSessions'] })
  const requested = sessionId.value
  if (requested !== undefined) {
    void queryClient.invalidateQueries({ queryKey: ['courseSession', owner, requested] })
  }
  void router.push(backTarget.value)
}

// 已确认的离开以失败收场而页面还在时复位 departing，之后的离开确认恢复原判定；导航成功则页面卸载。
const removeAfterEach = router.afterEach(() => { departing.value = false })
const removeOnError = router.onError(() => { departing.value = false })

onMounted(() => window.addEventListener('beforeunload', handleBeforeUnload))
onBeforeUnmount(() => {
  removeAfterEach()
  removeOnError()
  window.removeEventListener('beforeunload', handleBeforeUnload)
})
</script>
