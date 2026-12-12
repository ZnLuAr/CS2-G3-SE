<template>
  <span :class="tone">{{ BOOKING_STATUS_LABELS[status] }}</span>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { BOOKING_STATUS_LABELS, type BookingStatus } from '../api'

/**
 * 预约状态徽标：已预约与已完成用灰描边，已签到用绿点徽标，已取消与缺席用红字描边。
 * 色调规则与课次状态徽标（sessionStatusTone）一致。
 */
const props = defineProps<{ status: BookingStatus }>()

const tone = computed(() => {
  if (props.status === 'checked_in') return 'badge badge-ok'
  if (props.status === 'cancelled' || props.status === 'no_show') return 'badge badge-off'
  return 'badge badge-muted'
})
</script>
