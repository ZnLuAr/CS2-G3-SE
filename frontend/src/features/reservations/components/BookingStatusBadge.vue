<template>
  <span :class="bookingStatusTone(status)">{{ BOOKING_STATUS_LABELS[status] }}</span>
</template>
<script lang="ts">
import type { BookingStatus } from '../api'

/** 预约状态的中文名，与到课名单页同一口径：一个状态一个词。 */
export const BOOKING_STATUS_LABELS: Record<BookingStatus, string> = {
  reserved: '已预约',
  checked_in: '已签到',
  completed: '已完成',
  cancelled: '已取消',
  no_show: '缺席',
}

/** 状态徽标的色调类：已预约与已签到是进行中的绿点徽标，已完成灰描边，已取消与缺席红字描边。 */
export function bookingStatusTone(status: BookingStatus): string {
  if (status === 'reserved' || status === 'checked_in') return 'badge badge-ok'
  if (status === 'completed') return 'badge badge-muted'
  return 'badge badge-off'
}
</script>
<script setup lang="ts">
// BookingStatus 从上面的普通 script 块导入，两个块共享同一份模块作用域。
defineProps<{ status: BookingStatus }>()
</script>
