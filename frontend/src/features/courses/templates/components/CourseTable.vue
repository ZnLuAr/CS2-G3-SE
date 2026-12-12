<template>
  <table class="data data--row-click course-table">
    <thead>
      <tr>
        <th class="c-id" scope="col">模板编号</th>
        <th class="c-name" scope="col">名称</th>
        <th scope="col">类型</th>
        <th scope="col">默认时长</th>
        <th class="c-status" scope="col">状态</th>
        <th class="c-created" scope="col">创建时间</th>
      </tr>
    </thead>
    <tbody>
      <tr
        v-for="course in rows"
        :key="course.id"
        :ref="el => setRowRef(course.id, el)"
        tabindex="0"
        @click="emit('open', course.id, course)"
        @keydown.enter.prevent="emit('open', course.id, course)"
        @keydown.space.prevent="emit('open', course.id, course)"
      >
        <td class="c-id"><span class="plate num">{{ course.id }}</span></td>
        <!-- 名称列限宽省略：悬停用 title 显示全名，完整内容也可以点行进详情查看。 -->
        <td class="c-name name" :title="course.name">{{ course.name }}</td>
        <td>{{ COURSE_KIND_LABELS[course.kind] }}</td>
        <td><span class="num">{{ course.durationMinutes }}</span> 分钟</td>
        <td class="c-status"><CourseStatusBadge :active="course.isActive" /></td>
        <td class="c-created num">{{ formatDateTime(course.createdAt) }}</td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { formatDateTime } from '../../../../shared/format'
import { COURSE_KIND_LABELS, type CourseView } from '../api'
import CourseStatusBadge from './CourseStatusBadge.vue'

defineProps<{ rows: CourseView[] }>()
const emit = defineEmits<{ open: [courseId: string, row: CourseView] }>()

/** 行引用按编号登记，面板收起后焦点要回到原来那一行。 */
const rowRefs = new Map<string, HTMLElement>()
function setRowRef(courseId: string, element: unknown): void {
  if (element instanceof HTMLElement) rowRefs.set(courseId, element)
  else rowRefs.delete(courseId)
}

/** 聚焦指定的行；行不在当前列表（例如归档后不再匹配筛选）时返回假，由调用方决定焦点回落到哪。 */
function focusRow(courseId: string): boolean {
  const row = rowRefs.get(courseId)
  if (!row) return false
  row.focus()
  return true
}

defineExpose({ focusRow })
</script>
