<template>
  <span class="plate num">{{ id }}</span>
</template>
<script setup lang="ts">
import type { EntityId } from '../../../shared/api/types'
defineProps<{ id: EntityId }>()
</script>
