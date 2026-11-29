<template>
  <div class="loading" role="status" aria-live="polite">
    <span>{{ message }}</span>
    <span class="skeleton" aria-hidden="true"><i></i><i></i><i></i></span>
  </div>
</template>
<script setup lang="ts">
withDefaults(defineProps<{ message?: string }>(), { message: '正在加载，请稍候…' })
</script>
