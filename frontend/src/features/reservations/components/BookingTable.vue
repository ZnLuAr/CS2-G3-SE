<template>
  <table class="data booking-table">
    <thead>
      <tr>
        <th class="c-time" scope="col">时间</th>
        <th v-if="mode === 'front'" class="c-member" scope="col">会员</th>
        <th class="c-name" scope="col">课程</th>
        <th class="c-coach" scope="col">教练</th>
        <th class="c-status" scope="col">状态</th>
        <th class="c-action" scope="col">操作</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="row in rows" :key="row.id">
        <td class="c-time">
          <span class="num">{{ sessionTimeParts(row.session.startsAt, row.session.endsAt).date }}</span>
          <small>{{ sessionTimeParts(row.session.startsAt, row.session.endsAt).time }}</small>
        </td>
        <td v-if="mode === 'front'" class="c-member" data-label="会员">{{ row.memberName }}</td>
        <td class="c-name">
          <RouterLink v-if="mode === 'member'" class="name" :to="sessionDetailPath(row.session.id)">{{ row.session.courseName }}</RouterLink>
          <template v-else>{{ row.session.courseName }}</template>
        </td>
        <td class="c-coach" data-label="教练">{{ row.session.coach.name }}</td>
        <td class="c-status"><BookingStatusBadge :status="row.status" /></td>
        <td class="c-action">
          <!-- 已预约且未开课可取消；已开课未下课可签到；其余状态没有可做的动作 -->
          <span class="booking-actions">
            <button v-if="actionOf(row) === 'cancel'" type="button" class="btn btn-secondary" @click="emit('cancel', row)">
              {{ mode === 'member' ? '取消预约' : '代取消' }}
            </button>
            <button v-else-if="actionOf(row) === 'checkIn'" type="button" class="btn btn-secondary" @click="emit('checkIn', row)">
              {{ mode === 'member' ? '签到' : '代签到' }}
            </button>
            <span v-else class="empty-cell">—</span>
          </span>
        </td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { RouterLink } from 'vue-router'
import type { BookingView } from '../api'
import { sessionDetailPath } from '../../courses/sessions/listQuery'
import { sessionTimeParts } from '../../courses/sessions/sessionFormat'
import BookingStatusBadge from './BookingStatusBadge.vue'

/**
 * 预约表格，会员的我的预约与前台办理共用；动作按钮的文字按 mode 区分（取消预约/代取消、签到/代签到）。
 * 课程名在会员模式下链接到课次详情页（该路由只允许会员进入），前台模式渲染纯文本。
 */
defineProps<{ rows: BookingView[]; mode: 'member' | 'front' }>()
const emit = defineEmits<{ cancel: [booking: BookingView]; checkIn: [booking: BookingView] }>()

/** 行动作：已预约且未到开课时间是取消；已开课未下课是签到；已下课或其他状态没有动作。 */
function actionOf(row: BookingView): 'cancel' | 'checkIn' | null {
  if (row.status !== 'reserved') return null
  const start = new Date(row.session.startsAt).getTime()
  const end = new Date(row.session.endsAt).getTime()
  if (Number.isNaN(start) || Number.isNaN(end)) return null
  const now = Date.now()
  if (now < start) return 'cancel'
  if (now < end) return 'checkIn'
  return null
}
</script>
