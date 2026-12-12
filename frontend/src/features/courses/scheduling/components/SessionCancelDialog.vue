<template>
  <ConfirmDialog
    v-if="open"
    :open="true"
    title="取消课次"
    :message="message"
    confirm-label="确认取消"
    cancel-label="不取消"
    danger
    @update:open="emit('update:open', $event)"
    @confirm="submit"
  />
  <!-- 点确认或关闭后对话框立即撤掉；提交中与提交后的说明接在原来的位置（页面把它放在所选课次卡下方） -->
  <div v-if="submitting || failure || cancelled" class="scheduling-result">
    <p v-if="submitting" class="scheduling-hint" role="status">正在取消课次…</p>
    <NoticeBar v-else-if="failure" variant="err" title="没有取消课次">{{ failure }}</NoticeBar>
    <NoticeBar v-else variant="ok" title="已取消课次" />
  </div>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import ConfirmDialog from '../../../../shared/components/ConfirmDialog.vue'
import NoticeBar from '../../../../shared/components/NoticeBar.vue'
import { ApiError, isUnknownOutcome } from '../../../../shared/api/errors'
import type { PendingCommand } from '../../../../shared/pendingCommands'
import { newRequestId } from '../../../../shared/requests'
import { isCourseSessionView, type CourseSessionView } from '../../sessions/api'
import { useSchedulingApi, type SessionCancelInput } from '../api'
import { sessionTarget } from '../sessionActions'

const STORAGE_ERROR = '浏览器存储不可用，无法记录本次取消的请求编号。请允许本站使用站点存储后刷新页面再试。'
const RELEASE_NOTE = '取消后：预约将被取消并释放课包占用，候补队列将关闭。'

/**
 * 取消课次的确认对话框：正文写明是哪节课次、当前已约多少人、取消后的影响，确认后发送取消课次命令。
 * 对话框只在 open 为 true 时存在，点确认或关闭后立即撤掉，提交中与提交后的说明接在原来的位置。
 * 结果未知时这里不重发：待核实记录保留，由页面按请求编号核实并显示说明面板。
 */
const props = defineProps<{ open: boolean; session: CourseSessionView }>()
const emit = defineEmits<{
  'update:open': [open: boolean]
  /** 请求已经带着待核实记录发出；之后结果未知时页面按这个请求编号核实。 */
  sent: [requestId: string]
  /** 服务端确认课次已取消。 */
  confirmed: [session: CourseSessionView]
  /** 请求已经发出但没有拿到明确结果（含登录失效）：待核实记录保留，由页面按请求编号核实。 */
  unknown: [requestId: string]
}>()

const api = useSchedulingApi()
const queryClient = useQueryClient()
const { pendingCommands } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号只在 setup 读一次。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

/**
 * 已约人数：对话框打开时读一次课次名单接口的总数。
 * 还没读到或读取失败时正文不写人数那一句，取消照常可以确认。
 */
const booked = useQuery({
  queryKey: ['sessionBookings', owner, props.session.id, 'count'],
  queryFn: ({ signal }) => api.countSessionBookings(props.session.id, signal),
  enabled: computed(() => props.open),
})

const message = computed(() => {
  const count = booked.data.value
  const impact = count === undefined ? RELEASE_NOTE : `该课次当前已约 ${count} 人。${RELEASE_NOTE}`
  return sessionTarget(props.session) + impact
})

const submitting = ref(false)
/** 明确被拒绝的原因：后端的说明，或浏览器存储不可用时的说明。 */
const failure = ref<string | null>(null)
/** 服务端已确认取消：说明留到下一次打开对话框或换一节课次。 */
const cancelled = ref(false)

// 每次打开都从干净的说明开始：上一次提交的提示留到这时才撤掉。
watch(() => props.open, (open) => {
  if (!open) return
  failure.value = null
  cancelled.value = false
})

async function submit(): Promise<void> {
  if (submitting.value) return
  const command: PendingCommand<SessionCancelInput> = {
    requestId: newRequestId(), operation: 'cancel_session', input: { sessionId: props.session.id }, savedAt: new Date().toISOString(),
  }
  // 先存记录再发请求：存不下来就不发，避免结果未知时没有编号可查。
  try {
    pendingCommands.save(owner, command)
  } catch {
    failure.value = STORAGE_ERROR
    return
  }
  submitting.value = true
  failure.value = null
  emit('sent', command.requestId)
  try {
    const session = await api.cancelSession(command.input.sessionId, command.requestId)
    // 2xx 但拿到的不是已取消的课次视图：结果按未知处理，记录保留，交给按请求编号核实。
    if (!isCourseSessionView(session) || session.status !== 'cancelled') {
      unknown(command.requestId)
      return
    }
    confirmed(command, session)
  } catch (error) {
    // 接口适配把请求失败都包成 ApiError；意料之外的异常同样按未知处理。
    if (!(error instanceof ApiError) || isUnknownOutcome(error)) {
      unknown(command.requestId)
      return
    }
    // 401 由全局处理器回登录页，记录留给原账号重新登录后核实。
    if (error.status === 401) {
      unknown(command.requestId)
      return
    }
    rejected(command, error)
  } finally {
    submitting.value = false
  }
}

/** 已取消：记录清除；服务端返回的课次就是最新状态，详情缓存直接换成它，列表、详情与课次名单再重新读取；页面还在时把结果显示出来。 */
function confirmed(command: PendingCommand<SessionCancelInput>, session: CourseSessionView): void {
  pendingCommands.remove(owner, command)
  queryClient.setQueryData(['courseSession', owner, session.id], session)
  void queryClient.invalidateQueries({ queryKey: ['courseSessions'] })
  void queryClient.invalidateQueries({ queryKey: ['courseSession', owner, session.id] })
  void queryClient.invalidateQueries({ queryKey: ['sessionBookings'] })
  if (unmounted) return
  cancelled.value = true
  emit('confirmed', session)
}

/** 结果未知：记录保留，由页面按请求编号核实；这里不重发。 */
function unknown(requestId: string): void {
  if (unmounted) return
  emit('unknown', requestId)
}

/**
 * 明确被拒绝（403 / 404 / 409）：记录清除，显示后端说明。
 * 课次状态已经变了（已取消、已完成）或课次不存在时，让列表与详情按服务端现状重新读取。
 */
function rejected(command: PendingCommand<SessionCancelInput>, error: ApiError): void {
  pendingCommands.remove(owner, command)
  if (error.status === 409 || error.status === 404) {
    void queryClient.invalidateQueries({ queryKey: ['courseSessions'] })
    void queryClient.invalidateQueries({ queryKey: ['courseSession', owner, command.input.sessionId] })
  }
  if (unmounted) return
  failure.value = error.payload.message
}

/** 页面已卸载：之后请求才有结果时不再改界面（记录的去留见 confirmed 与 unknown）。 */
let unmounted = false
onBeforeUnmount(() => { unmounted = true })

defineExpose({ submitting })
</script>
