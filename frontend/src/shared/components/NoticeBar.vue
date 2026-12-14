<template>
  <div class="notice" :class="`notice--${variant}`" :role="variant === 'err' ? 'alert' : 'status'">
    <div class="notice__text">
      <svg class="notice__icon" width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
        <template v-if="variant === 'warn'">
          <path d="M8 2l7 12H1z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" />
          <path d="M8 6.5v4M8 12.5v.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
        </template>
        <template v-else-if="variant === 'err'">
          <circle cx="8" cy="8" r="7" fill="none" stroke="currentColor" stroke-width="2" />
          <path d="M8 4.5v5M8 11.5v.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
        </template>
        <template v-else-if="variant === 'ok'">
          <circle cx="8" cy="8" r="7" fill="none" stroke="currentColor" stroke-width="2" />
          <path d="M4.5 8.5l2.5 2.5 4.5-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
        </template>
        <template v-else>
          <circle cx="8" cy="8" r="7" fill="none" stroke="currentColor" stroke-width="2" />
          <path d="M8 7.5v4M8 4.5v.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
        </template>
      </svg>
      <div class="notice__body">
        <p v-if="title" class="notice__title">{{ title }}</p>
        <slot />
      </div>
    </div>
    <div v-if="$slots.actions" class="notice__actions">
      <slot name="actions" />
    </div>
  </div>
</template>
<script setup lang="ts">
/**
 * 提示条：variant 选语义色（成功 / 警告 / 错误 / 信息），title 是可选的一行标题，默认插槽放正文，actions 插槽放按钮。
 * 错误用 role="alert" 让读屏软件立即播报，其余用 role="status"。
 */
defineProps<{ variant: 'ok' | 'warn' | 'err' | 'info'; title?: string }>()
</script>
