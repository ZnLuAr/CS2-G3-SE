<template>
  <div class="field">
    <label class="field__label" :for="id">
      {{ label }}<span v-if="required" class="field__req" aria-hidden="true">*</span>
    </label>
    <span v-if="hint && !error" :id="`${id}-hint`" class="field__hint">{{ hint }}</span>
    <slot
      :id="id"
      :invalid="error ? true : undefined"
      :required="required ? true : undefined"
      :describedby="error ? `${id}-error` : hint ? `${id}-hint` : undefined"
    />
    <span v-if="error" :id="`${id}-error`" class="field__error" role="alert">
      <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
        <circle cx="8" cy="8" r="7" fill="none" stroke="currentColor" stroke-width="2" />
        <path d="M8 4.5v5M8 11.5v.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
      </svg>
      {{ error }}
    </span>
  </div>
</template>
<script setup lang="ts">
/**
 * 表单字段外壳，纵向依次是标签、帮助、控件、错误；有错误时帮助让位给错误，两者不同时出现。
 * 控件由默认插槽提供：插槽给出 id、aria-describedby、aria-invalid 与 aria-required 的取值，控件把它们绑到自己的属性上。
 */
defineProps<{ id: string; label: string; required?: boolean; hint?: string; error?: string }>()
</script>
