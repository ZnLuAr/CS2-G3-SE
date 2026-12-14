<template>
  <table class="data" :class="[mode === 'coach' ? 'session-table session-table--static' : 'session-table', { 'data--row-click': mode === 'member' }]">
    <thead>
      <tr>
        <th class="c-time" scope="col">时间</th>
        <th class="c-name" scope="col">课程</th>
        <th v-if="mode === 'member'" class="c-coach" scope="col">教练</th>
        <th class="c-room" scope="col">场地</th>
        <th class="c-seats" scope="col">{{ mode === 'member' ? '余位' : '名额' }}</th>
        <th class="c-status" scope="col">状态</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="row in rows" :key="row.id" :class="{ 'is-clickable': mode === 'member' }" @click="mode === 'member' && open(row.id)">
        <td class="c-time">
          <span class="num">{{ sessionTimeParts(row.startsAt, row.endsAt).date }}</span>
          <small>{{ sessionTimeParts(row.startsAt, row.endsAt).time }}</small>
        </td>
        <td class="c-name">
          <RouterLink v-if="mode === 'member'" class="name" :to="sessionDetailPath(row.id)" @click.stop>{{ row.courseName }}</RouterLink>
          <RouterLink v-else class="name" :to="`/coach/sessions/${row.id}/attendees`">{{ row.courseName }}</RouterLink>
        </td>
        <td v-if="mode === 'member'" class="c-coach" data-label="教练">
          <button type="button" class="session-coach-button" :aria-label="`只看 ${row.coach.name} 的课次`" @click.stop="coach(row.coach)">{{ row.coach.name }}</button>
        </td>
        <td class="c-room" data-label="场地">{{ row.room.name }}</td>
        <td v-if="mode === 'member'" class="c-seats num" data-label="余位">
          <span v-if="row.status === 'scheduled' && row.availableCount > 0" class="num">{{ availabilityText(row.status, row.availableCount) }}</span>
          <span v-else-if="row.status === 'scheduled'" class="badge badge-muted">已满</span>
          <span v-else class="empty-cell">—</span>
        </td>
        <td v-else class="c-seats num" data-label="名额">{{ seatsText(row.occupiedCount, row.capacity) }}</td>
        <td class="c-status"><SessionStatusBadge :status="row.status" /></td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { RouterLink, useRouter } from 'vue-router'
import type { CourseSessionCoach, CourseSessionView } from '../api'
import { sessionDetailPath } from '../listQuery'
import { availabilityText, seatsText, sessionTimeParts } from '../sessionFormat'
import SessionStatusBadge from './SessionStatusBadge.vue'

/**
 * 课次表格。会员态课程名是指向详情的链接并可点行，教练列是「只看这位教练」的入口；
 * 教练态课程名是指向学员名单的链接（行本身不可点），没有教练列、名额替代余位。
 */
defineProps<{ rows: CourseSessionView[]; mode: 'member' | 'coach' }>()
const emit = defineEmits<{ selectCoach: [coach: CourseSessionCoach] }>()
const router = useRouter()

function open(sessionId: string): void {
  void router.push(sessionDetailPath(sessionId))
}

/** 点教练名把该教练写进地址栏筛选；@click.stop 让它不触发行点击（键盘触发同样只走这里）。 */
function coach(coach: CourseSessionCoach): void {
  emit('selectCoach', coach)
}
</script>
