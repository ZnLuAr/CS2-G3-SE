<template>
  <article class="sheet rec-card" :aria-label="`课程 ${course.courseName} 的推荐`">
    <header class="rec-card__head">
      <p class="rec-card__name">{{ course.courseName }}</p>
      <p class="rec-card__score">推荐分数 <span class="num">{{ course.score.toFixed(2) }}</span></p>
    </header>
    <p class="rec-card__reason">{{ course.reason }}</p>
    <table v-if="course.upcomingSessions.length > 0" class="data rec-card__sessions">
      <thead>
        <tr>
          <th scope="col">时间</th>
          <th scope="col">教练</th>
          <th scope="col">场地</th>
          <th scope="col">余位</th>
          <th scope="col">操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="{ session, parts } in rows" :key="session.id">
          <td class="rec-card__time" data-label="时间">
            <span class="num">{{ parts.date }}</span>
            <small>{{ parts.time }}</small>
          </td>
          <td data-label="教练">{{ session.coach.name }}</td>
          <td class="rec-card__room" data-label="场地">{{ session.room.name }}</td>
          <td class="rec-card__seats" data-label="余位">
            <span v-if="session.status === 'scheduled' && session.availableCount > 0" class="num">{{ availabilityText(session.status, session.availableCount) }}</span>
            <span v-else-if="session.status === 'scheduled'" class="badge badge-muted">已满</span>
            <span v-else class="empty-cell">—</span>
          </td>
          <td class="rec-card__action" data-label="操作">
            <RouterLink class="rec-card__view" :to="`/sessions/${session.id}`">查看课次</RouterLink>
          </td>
        </tr>
      </tbody>
    </table>
    <p v-else class="rec-card__none">这门课暂时没有可约课次。</p>
  </article>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import type { RecommendedCourseView } from '../api'
import { availabilityText, sessionTimeParts } from '../../courses/sessions/sessionFormat'

/**
 * 单张推荐卡：课程名与推荐分数、推荐理由，以及即将开始的课次小表。
 * 分数只显示两位小数（与命令行口径一致），不画进度条、不换算百分比、不分档。
 */
const props = defineProps<{ course: RecommendedCourseView }>()

// 每行的课次时间只格式化一次：日期与时分从同一个结果里取，不在模板里重复计算。
const rows = computed(() =>
  props.course.upcomingSessions.map(session => ({ session, parts: sessionTimeParts(session.startsAt, session.endsAt) })))
</script>
