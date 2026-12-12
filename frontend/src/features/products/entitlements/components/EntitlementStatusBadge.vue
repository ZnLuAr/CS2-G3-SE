<template>
  <span class="badge" :class="status === 'active' ? 'badge-ok' : 'badge-muted'">{{ label }}</span>
</template>
<script setup lang="ts">
import { computed } from 'vue'

/** 权益状态：生效中用既有成功色，已作废用既有中性色，不新增色板。 */
type EntitlementStatus = 'active' | 'void'

const props = defineProps<{ status: EntitlementStatus }>()
const label = computed(() => (props.status === 'active' ? '生效中' : '已作废'))
</script>
