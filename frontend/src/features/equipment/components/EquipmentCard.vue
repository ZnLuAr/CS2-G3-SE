<template>
  <div class="asset-card on-dark">
    <div class="asset-card__top">
      <span class="asset-card__label">器械编号</span>
      <EquipmentStatusBadge :status="equipment.status" on-dark />
    </div>
    <div class="asset-card__num num">{{ equipment.id }}</div>
    <div class="asset-card__name">{{ equipment.name }}</div>
    <div class="asset-card__meta">
      <span>资产编号 <span class="num">{{ equipment.assetCode }}</span></span>
      <span>位置 {{ equipment.location }}</span>
    </div>
  </div>
</template>
<script setup lang="ts">
import type { EquipmentView } from '../api'
import EquipmentStatusBadge from './EquipmentStatusBadge.vue'

/**
 * 资产卡是器械台账的记号：炭黑底、左缘青柠跑道斜线，与会员卡同一套尺寸；右下不放条码。
 * 详情页使用。
 */
defineProps<{ equipment: EquipmentView }>()
</script>
