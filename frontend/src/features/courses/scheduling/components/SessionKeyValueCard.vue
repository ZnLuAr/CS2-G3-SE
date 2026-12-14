<template>
  <section class="sheet scheduling-card" :aria-labelledby="headingId">
    <h2 :id="headingId" class="scheduling-card__title">{{ title }}</h2>
    <slot name="actions" />
    <p class="scheduling-card__name">
      <span>{{ session.courseName }}</span>
      <SessionStatusBadge :status="session.status" />
    </p>
    <dl class="kv">
      <template v-for="row in rows" :key="row.label">
        <dt>{{ row.label }}</dt>
        <dd :class="row.numeric ? 'num' : undefined">{{ row.value }}</dd>
      </template>
    </dl>
  </section>
</template>
<script setup lang="ts">
import { computed, useId } from 'vue'
import { formatDateTime } from '../../../../shared/format'
import type { CourseSessionView } from '../../sessions/api'
import { seatsText, sessionTimeParts } from '../../sessions/sessionFormat'
import SessionStatusBadge from '../../sessions/components/SessionStatusBadge.vue'

interface CardRow {
  label: string
  value: string
  numeric?: boolean
}

/**
 * 课次键值卡：标题下是课程名与状态徽标，再往下逐行列出课次的字段。
 * compact 只列编号、时间、教练、场地（创建成功后的新课次）；默认列出管理课次要看的全部字段（列表里选中的课次）。
 * actions 插槽放在标题下，供页面放这节课次的操作按钮。
 */
const props = withDefaults(defineProps<{ title: string; session: CourseSessionView; compact?: boolean }>(), { compact: false })

// 同一页会有几张卡（新课次、所选课次）：标题的 id 各自生成，区域靠它报出名称。
const headingId = useId()

const rows = computed<CardRow[]>(() => {
  const { session } = props
  const parts = sessionTimeParts(session.startsAt, session.endsAt)
  const idRow: CardRow = { label: '编号', value: session.id, numeric: true }
  if (props.compact) {
    return [
      idRow,
      { label: '时间', value: `${parts.date} ${parts.time}`, numeric: true },
      { label: '教练', value: session.coach.name },
      { label: '场地', value: session.room.name },
    ]
  }
  return [
    idRow,
    { label: '开始时间', value: formatDateTime(session.startsAt), numeric: true },
    { label: '结束时间', value: formatDateTime(session.endsAt), numeric: true },
    { label: '时长', value: `${session.durationMinutes} 分钟`, numeric: true },
    { label: '教练', value: session.coach.name },
    { label: '场地', value: session.room.location ? `${session.room.name}（${session.room.location}）` : session.room.name },
    { label: '名额', value: seatsText(session.occupiedCount, session.capacity), numeric: true },
    { label: '余位', value: String(session.availableCount), numeric: true },
  ]
})
</script>
