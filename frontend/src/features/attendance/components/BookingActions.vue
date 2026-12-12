<template>
  <span class="roster-actions">
    <template v-if="available.length > 0">
      <button
        v-for="action in available"
        :key="action"
        type="button"
        class="btn"
        :class="DANGER_ACTIONS.has(action) ? 'btn-danger' : 'btn-secondary'"
        :disabled="busy !== null || anyBusy === true"
        @click="ask(action)"
      >{{ BUTTON_LABELS[action] }}</button>
    </template>
    <span v-else-if="hint" class="roster-hint">{{ hint }}</span>
  </span>
  <!-- 确认对话框放在动作单元格外：面板的选择器只数动作按钮，对话框的取消 / 确认按钮不在其中 -->
  <ConfirmDialog
    :open="pending !== null"
    :title="dialog.title"
    :message="dialog.message"
    :confirm-label="dialog.confirmLabel"
    :danger="dialog.danger"
    @update:open="closeDialog"
    @confirm="submitDialog"
  />
</template>
<script setup lang="ts">
import { computed, ref } from 'vue'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import type { BookingView, RosterActionType } from '../api'

/**
 * 名单行的动作按钮组与确认对话框宿主。按钮显隐按预约状态、课次状态与当前时段组合计算（引导用，
 * 服务端是判定方）；每个动作先弹确认对话框，确认后才发出动作事件。
 * 同一时刻全表只允许一个在途动作：busy（本行）非空或 anyBusy（全表任一行）为真时按钮禁用。
 */
const props = defineProps<{
  booking: BookingView
  /** 页面持有的当前时钟（毫秒）；每 60 秒更新，查询返回时立即重算。 */
  now: number
  /** 本行在途的动作；null 表示本行没有在途提交。 */
  busy: RosterActionType | null
  /** 全表是否存在在途动作（不限本行）：为真时所有行的按钮都禁用，避免确认后被页面静默丢弃。 */
  anyBusy?: boolean
}>()
const emit = defineEmits<{ submit: [action: RosterActionType] }>()

/** 破坏性动作（消课、标记缺席）用红字次按钮；确认对话框里它们的确认键是实色红。 */
const DANGER_ACTIONS: ReadonlySet<RosterActionType> = new Set(['complete', 'no-show'])

const BUTTON_LABELS: Record<RosterActionType, string> = {
  'check-in': '签到',
  'present': '补签',
  'absent': '更正为未到场',
  'complete': '消课',
  'no-show': '标记缺席',
}

/** 五个动作各自的确认对话框文案（正文写明目标记录与后果，不变量 I9）；按当前行数据计算，名单重取后文案跟着行走。 */
function dialogFor(action: RosterActionType): { title: string; message: string; confirmLabel: string; danger: boolean } {
  switch (action) {
    case 'check-in':
      return {
        title: '确认为会员签到？',
        message: `将为 ${props.booking.memberName}（会员编号 ${props.booking.memberId}）记录签到，签到时间为当前时刻；重复签到返回当前记录，不改变原时间。`,
        confirmLabel: '签到',
        danger: false,
      }
    case 'present':
      return {
        title: '确认补签？',
        message: `${props.booking.memberName} 未在课中签到。补签把预约改为已签到，签到时间记录为现在；结算前可再更正为未到场。`,
        confirmLabel: '补签',
        danger: false,
      }
    case 'absent':
      return {
        title: '确认更正为未到场？',
        message: `将清空 ${props.booking.memberName} 的签到时间，预约回到已预约；之后可重新签到、消课或标记缺席。`,
        confirmLabel: '更正',
        danger: false,
      }
    case 'complete':
      return {
        title: '确认消课？',
        message: `将为 ${props.booking.memberName}（会员编号 ${props.booking.memberId}）从课包（编号 ${props.booking.lessonPackageId}）扣除 1 节并完成结算；结算后不能再更正到场状态。`,
        confirmLabel: '消课',
        danger: true,
      }
    case 'no-show':
      return {
        title: '确认标记为缺席？',
        message: `将为 ${props.booking.memberName}（会员编号 ${props.booking.memberId}）标记缺席：释放 1 节课包占用、不扣除课节；标记后不能再补签。`,
        confirmLabel: '标记缺席',
        danger: true,
      }
  }
}

/** 当前时段：0 开课前、1 课中、2 课后。课次被取消或已结束时为 null（一律无动作）。 */
const phase = computed<0 | 1 | 2 | null>(() => {
  if (props.booking.session.status !== 'scheduled') return null
  const start = Date.parse(props.booking.session.startsAt)
  const end = Date.parse(props.booking.session.endsAt)
  if (Number.isNaN(start) || Number.isNaN(end)) return null
  if (props.now < start) return 0
  if (props.now < end) return 1
  return 2
})

/**
 * 动作显隐矩阵（设计 5.2.3）：reserved 课中可签到、课后可补签与标记缺席；
 * checked_in 课中可更正为未到场、课后可消课与更正为未到场；结算终态（已完成、已取消、缺席）不再提供动作。
 */
const available = computed<RosterActionType[]>(() => {
  const status = props.booking.status
  const at = phase.value
  if (at === null || status === 'completed' || status === 'cancelled' || status === 'no_show') return []
  if (status === 'reserved') {
    if (at === 1) return ['check-in']
    if (at === 2) return ['present', 'no-show']
    return []
  }
  // status === 'checked_in'：开课前按状态机不可达，不渲染动作。
  if (at === 1) return ['absent']
  if (at === 2) return ['complete', 'absent']
  return []
})

/** 开课前对已预约行的弱提示：告诉教练为什么这里没有按钮。 */
const hint = computed(() => {
  if (props.booking.status === 'reserved' && phase.value === 0) return '开课后可签到'
  return null
})

/** 待确认的动作；null 表示对话框关闭。 */
const pending = ref<RosterActionType | null>(null)

const dialog = computed(() => pending.value !== null ? dialogFor(pending.value) : dialogFor('check-in'))

function ask(action: RosterActionType): void {
  if (props.busy !== null || props.anyBusy === true) return
  pending.value = action
}

function closeDialog(open: boolean): void {
  if (!open) pending.value = null
}

function submitDialog(): void {
  const action = pending.value
  pending.value = null
  if (action !== null) emit('submit', action)
}
</script>
