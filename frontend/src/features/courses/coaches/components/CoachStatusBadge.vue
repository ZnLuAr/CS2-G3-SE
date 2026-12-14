<template>
  <span class="badge" :class="active ? 'badge-ok' : 'badge-muted'">{{ active ? '启用' : '停用' }}</span>
</template>
<script setup lang="ts">
/** 教练档案的启用状态徽标；共享的 StatusBadge 只认会员的「有效 / 已归档」，不改它。 */
defineProps<{ active: boolean }>()
</script>
