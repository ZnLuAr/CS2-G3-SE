<template>
  <NoticeBar variant="warn" :title="phase === 'confirmed' ? '已核对服务端记录' : '操作结果待核实'">
    <p>{{ line }}</p>
    <template #actions>
      <button type="button" class="btn btn-secondary" :disabled="phase === 'checking'" @click="$emit('recheck')">再查一次</button>
    </template>
  </NoticeBar>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { formatDateTime } from '../../../shared/format'
import { BOOKING_STATUS_LABELS, type BookingView, type RosterActionType, type VerifyPhase } from '../api'

/**
 * 「操作结果待核实」面板（核实达成后标题换成「已核对服务端记录」）。提交结果未知（网络错误、超时、5xx、action=verify）后进入；
 * 结论只来自只读重取的学员名单按预约编号比对状态字段，文案只陈述服务端记录现状，
 * 不声称「本次提交已生效」；面板只有「再查一次」（只发 GET），不提供对同一次提交的重发按钮。
 */
const props = defineProps<{
  /** 触发核实的动作。 */
  action: RosterActionType
  /** 名单重取后按预约编号找到的那一行；面板显示期间预约一定还在名单里（被取消时页面直接收起面板）。 */
  booking: BookingView
  /** 核实结论：checking 查询中、confirmed 达成目标状态、unconfirmed 未达成、unavailable 名单查询失败。 */
  phase: VerifyPhase
}>()
defineEmits<{ recheck: [] }>()

/** 签到与补签在文案里分开称呼；更正为未到场、消课、缺席各用各的说法。 */
const ACTION_NOUNS: Record<RosterActionType, string> = {
  'check-in': '签到',
  'present': '补签',
  'absent': '更正',
  'complete': '消课',
  'no-show': '缺席标记',
}

/** 「再查一次」只重新读取一次名单：未达成与名单读取失败时的句子都写明这一点，读者不必靠按钮文字推断不会重复提交。 */
const RECHECK_HINT = '点「再查一次」只会重新读取名单，不会重复提交上次的操作。'

const line = computed(() => {
  if (props.phase === 'checking') return '正在重读学员名单，核对上次操作的结果…'
  if (props.phase === 'unavailable') return `暂时读不到名单。${RECHECK_HINT}`
  const status = props.booking.status
  if (props.action === 'absent') {
    return props.phase === 'confirmed' && status === 'reserved' && props.booking.checkedInAt === null
      ? '服务端记录：这条预约已回到已预约，签到时间已清空。结果以服务端记录为准。'
      : `名单上这条预约仍是${BOOKING_STATUS_LABELS[status]}，上次的更正可能没有生效，或还在处理中。${RECHECK_HINT}`
  }
  if (props.action === 'complete') {
    return props.phase === 'confirmed' && status === 'completed'
      ? `服务端记录：这条预约已完成消课，结算完成时间 ${formatDateTime(props.booking.closedAt) || '—'}，课包扣除 1 节。结果以服务端记录为准。`
      : `名单上这条预约是${BOOKING_STATUS_LABELS[status]}，上次的消课可能没有生效，或还在处理中。${RECHECK_HINT}`
  }
  if (props.action === 'no-show') {
    return props.phase === 'confirmed' && status === 'no_show'
      ? `服务端记录：这条预约已标记缺席，处理时间 ${formatDateTime(props.booking.closedAt) || '—'}，不扣除课节。结果以服务端记录为准。`
      : `名单上这条预约仍是${BOOKING_STATUS_LABELS[status]}，上次的缺席标记可能没有生效，或还在处理中。${RECHECK_HINT}`
  }
  // 签到与补签：目标状态都是 checked_in，文案按入口称呼区分。
  const noun = ACTION_NOUNS[props.action]
  return props.phase === 'confirmed' && status === 'checked_in'
    ? `服务端记录：这条预约已签到，签到时间 ${formatDateTime(props.booking.checkedInAt) || '—'}。结果以服务端记录为准。`
    : `名单上这条预约仍是${BOOKING_STATUS_LABELS[status]}，上次的${noun}可能没有生效，或还在处理中。${RECHECK_HINT}`
})
</script>
