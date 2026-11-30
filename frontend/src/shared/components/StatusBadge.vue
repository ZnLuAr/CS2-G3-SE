<template>
  <span class="badge" :class="[variant === 'ok' ? 'badge-ok' : 'badge-muted', { 'on-dark': onDark }]">{{ label }}</span>
</template>
<script setup lang="ts">
import { computed } from 'vue'

/** 档案类状态：有效 / 已归档。其他业务的状态（订单、预约）出现时再扩展。 */
type StatusValue = 'active' | 'archived'

const props = withDefaults(defineProps<{ status: StatusValue; onDark?: boolean }>(), { onDark: false })
const label = computed(() => (props.status === 'archived' ? '已归档' : '有效'))
const variant = computed(() => (props.status === 'active' ? 'ok' : 'muted'))
</script>
