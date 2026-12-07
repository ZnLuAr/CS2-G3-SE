<template>
  <table class="data data--stats">
    <thead>
      <tr>
        <th scope="col">课次编号</th>
        <th scope="col">开始时刻</th>
        <th scope="col" class="c-num">待签到</th>
        <th scope="col" class="c-num">已签到</th>
        <th scope="col" class="c-num">已消课</th>
        <th scope="col" class="c-num">缺席</th>
        <th scope="col" class="c-num">取消</th>
        <th scope="col" class="c-num">到课率</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="row in rows" :key="row.sessionId">
        <td class="c-id"><span class="plate num">{{ row.sessionId }}</span></td>
        <td class="c-main num">{{ formatDateTime(row.startsAt) }}</td>
        <td class="c-stat c-num num" data-label="待签到">{{ formatCount(row.reservedCount) }}</td>
        <td class="c-stat c-num num" data-label="已签到">{{ formatCount(row.checkedInCount) }}</td>
        <td class="c-stat c-num num" data-label="已消课">{{ formatCount(row.completedCount) }}</td>
        <td class="c-stat c-num num" data-label="缺席">{{ formatCount(row.noShowCount) }}</td>
        <td class="c-stat c-num num" data-label="取消">{{ formatCount(row.cancelledCount) }}</td>
        <td class="c-stat c-num num" data-label="到课率" :class="{ 'empty-cell': row.attendanceRate === null }">{{ formatRate(row.attendanceRate) }}</td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { formatDateTime } from '../../../shared/format'
import { formatCount, formatRate } from '../format'
import type { SessionStatsView } from '../api'

/** 预约与到课统计的 8 列只读表：到课率不能计算时显示「—」。 */
defineProps<{ rows: SessionStatsView[] }>()
</script>
