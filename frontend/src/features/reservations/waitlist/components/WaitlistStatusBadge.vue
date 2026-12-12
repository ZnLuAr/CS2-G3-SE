<template>
  <span :class="waitlistStatusTone(status)">{{ WAITLIST_STATUS_LABELS[status] }}</span>
</template>
<script lang="ts">
import type { WaitlistStatus } from '../api'

/** 候补状态的中文名，全站一个状态一个词（与 CLI 的格式化一致）。 */
export const WAITLIST_STATUS_LABELS: Record<WaitlistStatus, string> = {
  waiting: '排队中',
  promoted: '已转正',
  cancelled: '已退出',
  closed: '已关闭',
}

/** 状态徽标的色调类：排队中与已转正是绿点徽标，已退出红字描边，已关闭灰描边。 */
export function waitlistStatusTone(status: WaitlistStatus): string {
  if (status === 'waiting' || status === 'promoted') return 'badge badge-ok'
  if (status === 'closed') return 'badge badge-muted'
  return 'badge badge-off'
}
</script>
<script setup lang="ts">
// WaitlistStatus 从上面的普通 script 块导入，两个块共享同一份模块作用域。
defineProps<{ status: WaitlistStatus }>()
</script>
