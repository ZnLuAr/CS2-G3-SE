<template>
  <table class="data session-table">
    <thead>
      <tr>
        <th class="c-time" scope="col">时间</th>
        <th class="c-name" scope="col">课程</th>
        <th v-if="mode === 'admin'" class="c-coach" scope="col">教练</th>
        <th class="c-room" scope="col">场地</th>
        <th class="c-seats" scope="col">名额</th>
        <th class="c-status" scope="col">状态</th>
        <th class="c-action" scope="col">操作</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="row in rows" :key="row.id">
        <td class="c-time">
          <span class="num">{{ sessionTimeParts(row.startsAt, row.endsAt).date }}</span>
          <small>{{ sessionTimeParts(row.startsAt, row.endsAt).time }}</small>
        </td>
        <td class="c-name">{{ row.courseName }}</td>
        <td v-if="mode === 'admin'" class="c-coach" data-label="教练">{{ row.coach.name }}</td>
        <td class="c-room" data-label="场地">{{ row.room.name }}</td>
        <td class="c-seats num" data-label="名额">{{ seatsText(row.occupiedCount, row.capacity) }}</td>
        <td class="c-status"><SessionStatusBadge :status="row.status" /></td>
        <td class="c-action" data-label="操作">
          <RouterLink class="btn btn-secondary" :to="rosterPath(row.id)">学员名单</RouterLink>
        </td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { RouterLink } from 'vue-router'
import type { CourseSessionView } from '../../courses/sessions/api'
import { seatsText, sessionTimeParts } from '../../courses/sessions/sessionFormat'
import SessionStatusBadge from '../../courses/sessions/components/SessionStatusBadge.vue'

/**
 * 到课列表表格：列结构照课表的教练态（行不可点），加一列「学员名单」入口。
 * 教练态没有教练列（只显示本人授课的课次）；管理员态显示教练列。
 * SessionStatusBadge 与 sessionFormat 是叶子展示组件和纯函数，跨域复用（设计 8.1 的既定例外）。
 */
const props = defineProps<{ rows: CourseSessionView[]; mode: 'coach' | 'admin' }>()

/** 名单入口按模式跳对应路径：教练走我的课表下的名单页，管理员走到课管理下的名单页。 */
function rosterPath(sessionId: string): string {
  return props.mode === 'coach' ? `/coach/sessions/${sessionId}/attendees` : `/admin/attendance/sessions/${sessionId}`
}
</script>
