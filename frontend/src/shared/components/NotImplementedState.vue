<template>
  <section class="state">
    <h2>相关功能未实现</h2>
    <p v-if="message">{{ message }}</p>
    <div class="actions"><RouterLink class="btn btn-secondary" to="/">返回首页</RouterLink></div>
  </section>
</template>
<script setup lang="ts">
import { RouterLink } from 'vue-router'
defineProps<{ message?: string | null }>()
</script>
