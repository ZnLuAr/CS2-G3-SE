<template>
  <span class="badge" :class="[variant, { 'on-dark': onDark }]">{{ label }}</span>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { EQUIPMENT_STATUS_LABELS, type EquipmentStatus } from '../api'

/**
 * 器械状态徽标：可用（实心圆点）、维修中（空心圆环）、已报废（描边无记号）。
 * onDark 用于炭黑底的资产卡内。
 */
const props = withDefaults(defineProps<{ status: EquipmentStatus; onDark?: boolean }>(), { onDark: false })
const label = computed(() => EQUIPMENT_STATUS_LABELS[props.status])
const variant = computed(() => (props.status === 'available' ? 'badge-ok' : props.status === 'maintenance' ? 'badge-warn' : 'badge-muted'))
</script>
