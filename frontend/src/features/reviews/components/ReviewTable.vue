<template>
  <table class="data review-table">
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
        <td v-if="showMember" class="c-member" data-label="会员"><MemberPlate :id="review.memberId" /></td>
        <td class="c-session num" data-label="课次"><span class="plate num">{{ review.sessionId }}</span></td>
        <td class="c-coach num" data-label="教练"><span class="plate num">{{ review.coachId }}</span></td>
        <td class="c-rating"><span class="rating-badge" aria-hidden="true">★</span><span class="num">{{ review.rating }}</span></td>
        <td class="c-comment" :class="review.comment ? '' : 'empty-cell'" :title="review.comment || undefined"><span class="comment-clip">{{ review.comment || '—' }}</span></td>
        <td class="c-created num">{{ formatDateTime(review.createdAt) }}</td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { formatDateTime } from '../../../shared/format'
import MemberPlate from '../../members/components/MemberPlate.vue'
import type { ReviewView } from '../api'

/**
 * 评价表格：showMember 控制会员列（教练与管理员页显示，会员页不显示）。
 * 评价没有详情页，行不可点击。课次与教练只有编号，姓名等预约接口接入后再补。
 * 留言格外面包一层 span 承担限宽与省略：td 的 max-width 在表格布局里不可靠，格内块级元素才受约束；
 * 窄屏卡片下这层 span 改为折行显示全文，data-label 提供卡片上的列名。
 */
defineProps<{ rows: ReviewView[]; showMember: boolean }>()
</script>
