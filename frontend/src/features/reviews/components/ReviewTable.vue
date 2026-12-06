<template>
  <table class="data">
    <thead>
      <tr>
        <th v-if="showMember" class="c-member" scope="col">会员</th>
        <th class="c-session" scope="col">课次</th>
        <th class="c-coach" scope="col">教练</th>
        <th class="c-rating" scope="col">评分</th>
        <th class="c-comment" scope="col">留言</th>
        <th class="c-created" scope="col">提交时间</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="review in rows" :key="review.id">
        <td v-if="showMember" class="c-member num">{{ review.memberId }}</td>
        <td class="c-session num">{{ review.sessionId }}</td>
        <td class="c-coach num">{{ review.coachId }}</td>
        <td class="c-rating"><span class="rating-badge" aria-hidden="true">★</span><span class="num">{{ review.rating }}</span></td>
        <td class="c-comment" :class="review.comment ? '' : 'empty-cell'" :title="review.comment || undefined">{{ review.comment || '—' }}</td>
        <td class="c-created num">{{ formatDateTime(review.createdAt) }}</td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { formatDateTime } from '../../../shared/format'
import type { ReviewView } from '../api'

/**
 * 评价表格：showMember 控制会员列（教练与管理员页显示，会员页不显示）。
 * 评价没有详情页，行不可点击。课次与教练只有编号，姓名等预约接口接入后再补。
 */
defineProps<{ rows: ReviewView[]; showMember: boolean }>()
</script>
