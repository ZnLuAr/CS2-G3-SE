<template>
  <table ref="root" class="data room-table data--row-click" tabindex="-1">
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
      <tr
        v-for="room in rows"
        :key="room.id"
        tabindex="0"
        :aria-expanded="isOpen(room) ? 'true' : undefined"
        :aria-controls="isOpen(room) ? 'room-detail-panel' : undefined"
        @click="rowOpen(room, $event)"
        @keydown.enter.prevent="rowOpen(room, $event)"
      >
        <td class="c-id"><span class="plate num">{{ room.id }}</span></td>
        <td class="c-name" :title="room.name">{{ room.name }}</td>
        <td class="c-location" :class="{ 'empty-cell': !room.location }">
          <!-- 位置最多两行截断，完整内容在悬停提示与详情面板里；空值显示占位符，不给悬停提示 -->
          <span class="clamp-2" :title="room.location || undefined">{{ room.location ?? '—' }}</span>
        </td>
        <td class="c-status"><RoomStatusBadge :active="room.isActive" /></td>
        <td class="c-created num">{{ formatDateTime(room.createdAt) }}</td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { ref } from 'vue'
import { formatDateTime } from '../../../../shared/format'
import { focusBelowTopbar } from '../../../../shared/focus'
import type { EntityId } from '../../../../shared/api/types'
import type { RoomView } from '../api'
import RoomStatusBadge from './RoomStatusBadge.vue'

/**
 * rows 是当前页的场地；openId 是页面里正打开详情的场地编号，没有打开的面板时为 null。
 * 每一行都能打开详情面板，面板的固定编号是 room-detail-panel；只有打开的那一行输出 aria-expanded 与
 * aria-controls，没打开的行不输出这两个属性。表格带 data--row-click 修饰类：整行都能点开详情，
 * 行才显示手形光标。
 */
const props = defineProps<{ rows: RoomView[]; openId?: EntityId | null }>()
const emit = defineEmits<{ open: [roomId: RoomView['id'], row: HTMLTableRowElement] }>()

function isOpen(room: RoomView): boolean {
  return props.openId !== null && props.openId === room.id
}

/** 行本身可聚焦：点击或在这一行按回车都打开详情面板；触发行的元素随事件带给页面，收起面板后焦点回到它。 */
function rowOpen(room: RoomView, event: Event): void {
  emit('open', room.id, event.currentTarget as HTMLTableRowElement)
}

/** 详情面板收起而触发行已不在文档里（翻页、筛选变化）时，焦点退回到表格容器，表格上沿保持在吸顶顶栏下方。 */
const root = ref<HTMLTableElement | null>(null)
function focusTable(): void {
  if (root.value) focusBelowTopbar(root.value)
}
defineExpose({ focusTable })
</script>
