<template>
  <section class="state state-err" role="alert">
    <h2>{{ title }}</h2>
    <p>{{ message }}</p>
    <div v-if="retryable || $slots.actions" class="actions">
      <button v-if="retryable" type="button" class="btn btn-secondary" @click="$emit('retry')">{{ retryLabel }}</button>
      <slot name="actions" />
    </div>
    <slot />
  </section>
</template>
<script setup lang="ts">
withDefaults(defineProps<{ title?: string; message: string; retryable?: boolean; retryLabel?: string }>(), {
  title: '暂时无法加载', retryable: false, retryLabel: '重试身份验证',
})
defineEmits<{ retry: [] }>()
</script>
