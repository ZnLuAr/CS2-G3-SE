<template>
  <dl class="kv">
    <dt>记录编号</dt>
    <dd class="num">{{ record.id }}</dd>
    <template v-if="showMember">
      <dt>会员编号</dt>
      <dd class="num">{{ record.memberId }}</dd>
    </template>
    <dt>教练编号</dt>
    <dd class="num">{{ record.coachId }}</dd>
    <dt>测量时间</dt>
    <dd class="num">{{ formatDateTime(record.measuredAt) || '—' }}</dd>
    <dt>录入时间</dt>
    <dd class="num">{{ formatDateTime(record.createdAt) || '—' }}</dd>
    <dt>身高</dt>
    <dd class="num">{{ record.heightCm }} cm</dd>
    <dt>体重</dt>
    <dd class="num">{{ record.weightKg }} kg</dd>
    <dt>体脂率</dt>
    <dd class="num">{{ record.bodyFatPct ?? '未测' }}<template v-if="record.bodyFatPct !== null"> %</template></dd>
  </dl>
</template>
<script setup lang="ts">
/**
 * 单条体测记录的键值展示：历史列表的行内展开详情与录入成功后的新记录卡共用。
 * 会员页的编号恒为本人，会员编号一行由 showMember 控制是否显示。
 */
import { formatDateTime } from '../../../shared/format'
import type { MeasurementView } from '../api'

defineProps<{ record: MeasurementView; showMember?: boolean }>()
</script>
