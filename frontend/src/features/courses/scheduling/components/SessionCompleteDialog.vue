<template>
  <ConfirmDialog
    v-if="open"
    :open="true"
    title="结束课次"
    :message="message"
    confirm-label="确认结束"
    cancel-label="不结束"
    @update:open="emit('update:open', $event)"
    @confirm="submit"
  />
  <!-- 点确认或关闭后对话框立即撤掉；提交中、结果待核实与提交后的说明接在原来的位置（页面把它放在课次卡下方） -->
  <div v-if="submitting || pending || result" class="scheduling-result">
    <p v-if="submitting" class="scheduling-hint" role="status">正在结束课次…</p>
    <PendingSessionPanel
      v-else-if="pending"
      title="结束课次结果待核实"
      :summary="summary"
      :note="pending.note"
      @recheck="recheck"
      @browse="emit('browse')"
    />
    <NoticeBar v-else-if="result" :variant="result.variant" :title="result.title">
      <p v-if="result.message">{{ result.message }}</p>
      <template v-if="result.link" #actions>
        <RouterLink class="btn btn-secondary" :to="result.link.to">{{ result.link.label }}</RouterLink>
      </template>
    </NoticeBar>
  </div>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { RouterLink } from 'vue-router'
import { useAppContext } from '../../../../app/context'
import ConfirmDialog from '../../../../shared/components/ConfirmDialog.vue'
import NoticeBar from '../../../../shared/components/NoticeBar.vue'
import { ApiError, isUnknownOutcome } from '../../../../shared/api/errors'
import type { Role } from '../../../../shared/api/types'
import { formatShortDateTime } from '../../../../shared/format'
import { isCourseSessionView, type CourseSessionView } from '../../sessions/api'
import { useSchedulingApi } from '../api'
import { rosterPathFor, sessionTarget } from '../sessionActions'
import PendingSessionPanel, { type PendingNote } from './PendingSessionPanel.vue'

/** 后端在仍有学员没结算时拒绝结束课次，说明以这一句开头。 */
const UNSETTLED = '仍有已预约或已签到的学员'

/**
 * 结束课次的确认对话框：正文写明是哪节课次与结束后的影响，确认后发送结束课次命令。
 * 结束课次没有请求编号（重复调用返回课次的当前状态），所以结果未知时按课次编号重读详情、
 * 比对状态是不是已结束；查到别的状态就展示服务端现状，不重发。
 * 对话框只在 open 为 true 时存在，点确认或关闭后立即撤掉，提交中与提交后的说明接在原来的位置。
 */
const props = defineProps<{ open: boolean; session: CourseSessionView }>()
const emit = defineEmits<{
  'update:open': [open: boolean]
  /** 服务端确认课次已结束。 */
  confirmed: [session: CourseSessionView]
  /** 待核实面板的「去列表查看」：回到哪个列表由页面决定。 */
  browse: []
}>()

interface Result {
  variant: 'ok' | 'warn' | 'err'
  title: string
  message?: string
  /** 需要去名单页处理时附带的入口。 */
  link?: { label: string; to: string }
}

const api = useSchedulingApi()
const queryClient = useQueryClient()
const { auth } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号与角色只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'
const role: Role | undefined = auth.actor?.role

const message = computed(() => sessionTarget(props.session) + '结束后不能再预约或签到。')

const submitting = ref(false)
/** 结果待核实：submittedAt 是那次提交的时间，note 是最近一次查询的说明；有结论后清掉。 */
const pending = ref<{ note: PendingNote; submittedAt: string } | null>(null)
const result = ref<Result | null>(null)

/** 面板的摘要行：哪节课次、什么时候提交的。 */
const summary = computed(() => {
  const submittedAt = pending.value?.submittedAt
  return submittedAt === undefined ? '' : `${sessionTarget(props.session)}提交于 ${formatShortDateTime(submittedAt)}。`
})

// 每次打开都从干净的说明开始：上一次提交的结论留到这时才撤掉。
watch(() => props.open, (open) => {
  if (open) result.value = null
})

async function submit(): Promise<void> {
  if (submitting.value) return
  submitting.value = true
  result.value = null
  try {
    const session = await api.completeSession(props.session.id)
    // 2xx 但拿到的不是已结束的课次视图：结果按未知处理，交给按课次编号核实。
    if (isCourseSessionView(session) && session.status === 'completed') confirmed(session)
    else unknown()
  } catch (error) {
    // 网络错误、5xx、登录失效（401 由全局处理器回登录页），以及意料之外的异常：请求可能已经生效，按课次编号核实。
    if (!(error instanceof ApiError) || isUnknownOutcome(error) || error.status === 401) {
      unknown()
      return
    }
    rejected(error)
  } finally {
    submitting.value = false
  }
}

/** 结果未知：先自动查一次；面板留着等用户「再查一次」或去列表核对，这里不重发。 */
function unknown(): void {
  if (unmounted) return
  pending.value = { note: 'unchecked', submittedAt: new Date().toISOString() }
  void recheck()
}

/** 按课次编号重读详情（自动查询与「再查一次」都走这里）：只发 GET。 */
async function recheck(): Promise<void> {
  const current = pending.value
  if (current === null || current.note === 'checking') return
  pending.value = { ...current, note: 'checking' }
  try {
    const session = await api.getSession(props.session.id)
    // 2xx 但响应体不是课次视图：这次查询不算数，按查询失败处理。
    if (!isCourseSessionView(session)) {
      settle('failed')
      return
    }
    if (session.status === 'completed') confirmed(session)
    else notCompleted(session)
  } catch (error) {
    // 404 是查不到这节课次，其余是查询本身失败；两种都不下结论，面板留着。
    settle(error instanceof ApiError && error.status === 404 ? 'missing' : 'failed')
  }
}

function settle(note: PendingNote): void {
  // 页面已卸载或已经有结论就不改界面。
  if (unmounted || pending.value === null) return
  pending.value = { ...pending.value, note }
}

/** 让课次列表与这节课次的详情重新读取。 */
function refreshCaches(): void {
  void queryClient.invalidateQueries({ queryKey: ['courseSessions'] })
  void queryClient.invalidateQueries({ queryKey: ['courseSession', owner, props.session.id] })
}

/** 已结束：详情缓存直接换成服务端返回的课次（重新读取完成前就显示已结束），列表再重新读取；页面还在时把结果显示出来。核实得出的结论说明这是服务端记录的现状。 */
function confirmed(session: CourseSessionView): void {
  queryClient.setQueryData(['courseSession', owner, props.session.id], session)
  void queryClient.invalidateQueries({ queryKey: ['courseSessions'] })
  void queryClient.invalidateQueries({ queryKey: ['courseSession', owner, props.session.id] })
  if (unmounted) return
  const verified = pending.value !== null
  pending.value = null
  result.value = { variant: 'ok', title: verified ? '服务端记录：课次已结束。' : '已结束课次' }
  emit('confirmed', session)
}

/** 查到课次还不是已结束：说明服务端现状，不重发；详情换成读到的现状，列表重新读取。 */
function notCompleted(session: CourseSessionView): void {
  queryClient.setQueryData(['courseSession', owner, props.session.id], session)
  refreshCaches()
  if (unmounted) return
  pending.value = null
  result.value = {
    variant: 'warn',
    title: session.status === 'cancelled' ? '服务端记录：课次已取消。' : '服务端记录：课次尚未结束。',
  }
}

/**
 * 明确被拒绝（404 / 409）：显示后端说明。
 * 课次不存在或状态不允许结束时，列表与详情按服务端现状刷新；仍有学员没结算时附上去名单页的入口。
 */
function rejected(error: ApiError): void {
  if (error.status === 404 || error.status === 409) refreshCaches()
  if (unmounted) return
  result.value = { variant: 'err', title: '没有结束课次', message: error.payload.message, link: rosterLink(error) }
}

/** 仍有学员没结算时后端要求先去结算：教练在本课的学员名单页，管理员在到课管理的名单页办理。 */
function rosterLink(error: ApiError): Result['link'] {
  if (error.status !== 409 || !error.payload.message.startsWith(UNSETTLED)) return undefined
  const sessionId = props.session.id
  return role === 'coach'
    ? { label: '去学员名单', to: rosterPathFor('coach', sessionId) }
    : { label: '去名单页结算', to: rosterPathFor('admin', sessionId) }
}

/** 页面已卸载：之后请求才有结果时只让缓存失效，不再改界面。 */
let unmounted = false
onBeforeUnmount(() => { unmounted = true })

defineExpose({ submitting, pending })
</script>
