<template>
  <table class="data data--row-click">
    <thead>
      <tr>
        <th class="c-id" scope="col">器械编号</th>
        <th class="c-code" scope="col">资产编号</th>
        <th class="c-name c-eq-name" scope="col">名称</th>
        <th class="c-location" scope="col">位置</th>
        <th class="c-status" scope="col">状态</th>
        <th class="c-updated" scope="col">更新时间</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="equipment in rows" :key="equipment.id" @click="router.push(equipmentDetailPath(equipment.id))">
        <td class="c-id"><span class="plate num">{{ equipment.id }}</span></td>
        <td class="c-code"><span class="num cell-clip" :title="equipment.assetCode">{{ equipment.assetCode }}</span></td>
        <td class="c-name c-eq-name">
          <RouterLink class="name cell-clip" :to="equipmentDetailPath(equipment.id)" :title="equipment.name" @click.stop>{{ equipment.name }}</RouterLink>
        </td>
        <td class="c-location"><span class="cell-clip" :title="equipment.location">{{ equipment.location }}</span></td>
        <td class="c-status"><EquipmentStatusBadge :status="equipment.status" /></td>
        <td class="c-updated"><span class="num">{{ formatDateTime(equipment.updatedAt) }}</span></td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { RouterLink, useRouter } from 'vue-router'
import { formatDateTime } from '../../../shared/format'
import type { EquipmentView } from '../api'
import { equipmentDetailPath } from '../listQuery'
import EquipmentStatusBadge from './EquipmentStatusBadge.vue'

defineProps<{ rows: EquipmentView[] }>()
const router = useRouter()
</script>
