<template>
  <span :class="sessionStatusTone(status)">{{ SESSION_STATUS_LABELS[status] }}</span>
</template>
<script setup lang="ts">
import { SESSION_STATUS_LABELS, sessionStatusTone } from '../sessionFormat'
import type { SessionStatus } from '../api'

defineProps<{ status: SessionStatus }>()
</script>
