<template>
  <table ref="root" class="data room-table" tabindex="-1">
    <thead>
      <tr>
        <th class="c-id" scope="col">场地编号</th>
        <th class="c-name" scope="col">名称</th>
        <th class="c-location" scope="col">位置</th>
        <th class="c-status" scope="col">状态</th>
        <th class="c-created" scope="col">建档时间</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="room in rows" :key="room.id" tabindex="0" @click="rowOpen(room, $event)" @keydown.enter.prevent="rowOpen(room, $event)">
        <td class="c-id"><span class="plate num">{{ room.id }}</span></td>
        <td class="c-name">{{ room.name }}</td>
        <td class="c-location" :class="{ 'empty-cell': !room.location }">{{ room.location ?? '—' }}</td>
        <td class="c-status"><RoomStatusBadge :active="room.isActive" /></td>
        <td class="c-created num">{{ formatDateTime(room.createdAt) }}</td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { ref } from 'vue'
import { formatDateTime } from '../../../../shared/format'
import type { RoomView } from '../api'
import RoomStatusBadge from './RoomStatusBadge.vue'

defineProps<{ rows: RoomView[] }>()
const emit = defineEmits<{ open: [roomId: RoomView['id'], row: HTMLTableRowElement] }>()

/** 行本身可聚焦：点击或在这一行按回车都打开详情面板；触发行的元素随事件带给页面，收起面板后焦点回到它。 */
function rowOpen(room: RoomView, event: Event): void {
  emit('open', room.id, event.currentTarget as HTMLTableRowElement)
}

/** 详情面板收起而触发行已不在文档里（翻页、筛选变化）时，焦点退回到表格容器。 */
const root = ref<HTMLTableElement | null>(null)
function focusTable(): void {
  root.value?.focus()
}
defineExpose({ focusTable })
</script>
