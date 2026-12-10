<template>
  <div class="page">
    <!-- 「没有找到这个课次」时状态卡自己带返回动作，顶部链接让位，避免同一页面出现两个同名链接 -->
    <RouterLink v-if="!notFound" class="back" :to="backTarget">返回课程安排</RouterLink>

    <ErrorState v-if="notFound" title="没有找到这个课次" :message="notFoundMessage">
      <template #actions>
        <RouterLink class="btn btn-secondary" :to="backTarget">返回课程安排</RouterLink>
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
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import ConfirmDialog from '../../../../shared/components/ConfirmDialog.vue'
import { useLeaveGuard } from '../../../../shared/leaveGuard'
import { ApiError, loadFailureMessage } from '../../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../../shared/api/types'
import { formatDateTime } from '../../../../shared/format'
import { invalidCourseSessionResponse, isCourseSessionView, useCourseSessionApi } from '../api'
import { sessionTimeParts } from '../sessionFormat'
import SessionStatusBadge from '../components/SessionStatusBadge.vue'
import SessionCompleteDialog from '../../scheduling/components/SessionCompleteDialog.vue'
import { canCompleteSession, COMPLETE_LEAVE, rosterPathFor, sessionsPathFor } from '../../scheduling/sessionActions'

const api = useCourseSessionApi()
const route = useRoute()
const queryClient = useQueryClient()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页并清空缓存，所以账号只在 setup 读一次。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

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

const notFoundMessage = computed(() => {
  if (sessionId.value !== undefined) return '这个课次不存在，或当前账号无法查看。'
  return '课次编号应是不以 0 开头的正整数，请从课程安排重新进入。'
})

// ---------- 本课教练的操作：学员名单、结束课次 ----------

const router = useRouter()
// 角色与教练编号只在 setup 读一次：切换账号会卸载本页。
const { auth } = useAppContext()
const role = auth.actor?.role
const coachId = auth.actor?.coachId

/** 头部返回链接的目标：会员回课程安排，教练回我的课表。这条路由只对会员与教练开放。 */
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
