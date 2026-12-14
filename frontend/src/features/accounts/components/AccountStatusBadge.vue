<template>
  <span class="badge" :class="active ? 'badge-ok' : 'badge-muted'">{{ active ? '启用' : '停用' }}</span>
</template>
<script setup lang="ts">
/**
 * 账号启用状态徽标：启用 / 停用。账号域自建而不用共享的 StatusBadge，
 * 那个组件只认会员档案的「有效 / 已归档」，账号的启用状态是另一组词。
 */
defineProps<{ active: boolean }>()
</script>
