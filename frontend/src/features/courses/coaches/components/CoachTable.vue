<template>
  <table ref="root" class="data data--row-click coach-table" tabindex="-1">
    <thead>
      <tr>
        <th class="c-id" scope="col">教练编号</th>
        <th class="c-name" scope="col">姓名</th>
        <th class="c-phone" scope="col">联系方式</th>
        <th class="c-status" scope="col">状态</th>
        <th class="c-created" scope="col">建档时间</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="coach in rows" :key="coach.id" tabindex="0" @click="rowOpen(coach, $event)" @keydown.enter.prevent="rowOpen(coach, $event)">
        <td class="c-id"><span class="plate num">{{ coach.id }}</span></td>
        <td class="c-name"><span class="name-clip" :title="coach.name">{{ coach.name }}</span></td>
        <td class="c-phone" :class="coach.phone ? 'num' : 'empty-cell'">{{ maskPhone(coach.phone) }}</td>
        <td class="c-status"><CoachStatusBadge :active="coach.isActive" /></td>
        <td class="c-created num">{{ formatDateTime(coach.createdAt) }}</td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { ref } from 'vue'
import { formatDateTime, maskPhone } from '../../../../shared/format'
import { focusBelowTopbar } from '../../../../shared/focus'
import type { CoachView } from '../api'
import CoachStatusBadge from './CoachStatusBadge.vue'

defineProps<{ rows: CoachView[] }>()
const emit = defineEmits<{ open: [coachId: CoachView['id'], row: HTMLTableRowElement] }>()

/** 行本身可聚焦：点击或在这一行按回车都打开详情面板；触发行的元素随事件带给页面，收起面板后焦点回到它。 */
function rowOpen(coach: CoachView, event: Event): void {
  emit('open', coach.id, event.currentTarget as HTMLTableRowElement)
}

/** 详情面板收起而触发行已不在文档里（翻页、筛选变化）时，焦点退回到表格容器，表头与第一行留在吸顶顶栏下方。 */
const root = ref<HTMLTableElement | null>(null)
function focusTable(): void {
  if (root.value) focusBelowTopbar(root.value)
}
defineExpose({ focusTable })
</script>
