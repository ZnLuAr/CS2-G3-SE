<template>
  <section class="sheet result-block" aria-label="评价结果">
    <NoticeBar variant="ok" title="已提交">
      预约 {{ review.bookingId }} 的评价已提交，评价编号 {{ review.id }}。
    </NoticeBar>
    <dl class="kv">
      <dt>评分</dt><dd><span class="rating-badge" aria-hidden="true">★</span><span class="num">{{ review.rating }}</span> 星</dd>
      <dt>课次编号</dt><dd class="num">{{ review.sessionId }}</dd>
      <dt>教练编号</dt><dd class="num">{{ review.coachId }}</dd>
      <dt>留言</dt><dd>{{ review.comment || '（无留言）' }}</dd>
      <dt>提交时间</dt><dd class="num">{{ formatDateTime(review.createdAt) }}</dd>
    </dl>
    <div class="form__actions">
      <button type="button" class="btn btn-primary" @click="emit('again')">再评价一条</button>
      <button type="button" class="btn btn-secondary" @click="emit('browse')">查看我的评价</button>
    </div>
    <p class="footnote">时间按浏览器时区显示。</p>
  </section>
</template>
<script setup lang="ts">
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { formatDateTime } from '../../../shared/format'
import type { ReviewView } from '../api'

/** 提交成功（或核实到结果）后的面板：展示这条评价，提供回到空表单与滚动到列表两个动作。 */
defineProps<{ review: ReviewView }>()
const emit = defineEmits<{ again: []; browse: [] }>()
</script>
