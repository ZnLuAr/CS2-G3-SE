<template>
  <div class="page"><NotImplementedState :message="route.meta.description" /></div>
</template>
<script setup lang="ts">
import { useRoute } from 'vue-router'
import NotImplementedState from './NotImplementedState.vue'
const route = useRoute()
</script>
