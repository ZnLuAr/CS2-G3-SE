<template>
  <table class="data data--stats">
    <thead>
      <tr>
        <th scope="col">教练编号</th>
        <th scope="col">教练</th>
        <th scope="col" class="c-num">完成课次</th>
        <th scope="col" class="c-num">到课人次</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="row in rows" :key="row.coachId">
        <td class="c-id"><span class="plate num">{{ row.coachId }}</span></td>
        <td class="c-main">{{ row.coachName }}</td>
        <td class="c-stat c-num num" data-label="完成课次">{{ formatCount(row.completedSessions) }}</td>
        <td class="c-stat c-num num" data-label="到课人次">{{ formatCount(row.attendedMembers) }}</td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { formatCount } from '../format'
import type { CoachStatsView } from '../api'

/** 教练授课统计的 4 列只读表：包含零业绩教练。 */
defineProps<{ rows: CoachStatsView[] }>()
</script>
