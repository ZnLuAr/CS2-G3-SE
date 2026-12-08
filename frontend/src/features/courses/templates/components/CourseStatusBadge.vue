<template>
  <span class="badge" :class="active ? 'badge-ok' : 'badge-muted'">{{ label }}</span>
</template>
<script setup lang="ts">
import { computed } from 'vue'

/** 课程模板的状态徽标：启用 / 已归档。共享 StatusBadge 的文案是会员的「有效 / 已归档」，这里用课程自己的说法。 */
const props = defineProps<{ active: boolean }>()
const label = computed(() => (props.active ? '启用' : '已归档'))
</script>
