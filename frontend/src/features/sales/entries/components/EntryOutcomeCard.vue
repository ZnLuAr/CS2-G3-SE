<template>
  <div class="sheet entry-outcome">
    <p class="entry-outcome__title">{{ title }}</p>
    <dl class="kv">
      <template v-if="heading">
        <dt>{{ headingLabel }}</dt><dd>{{ heading }}</dd>
      </template>
      <dt>会员</dt><dd class="num">{{ view.memberId }}</dd>
      <dt>来源</dt><dd>{{ sourceLabel }}</dd>
      <template v-if="view.authorization.kind === 'visit_gym_card'">
        <dt>扣减后剩余</dt><dd class="num">{{ view.authorization.remainingEntries }} 次</dd>
      </template>
      <dt>业务日期</dt><dd class="num">{{ formatDate(view.businessDate) }}</dd>
      <dt>入场时间</dt><dd>{{ formatDateTime(view.enteredAt) }}</dd>
    </dl>
    <slot />
  </div>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { formatDate, formatDateTime } from '../../../../shared/format'
import type { EntryView } from '../api'

const props = defineProps<{
  /** 结果卡的标题：「今日已入场」「登记成功」「找到入场记录」等，由调用方按语境命名。 */
  title: string
  view: EntryView
  /** 匹配到的来源名称（卡名）；预约来源或匹配不到时留空，显示编号。 */
  sourceName?: string
  /** 标题上方的一行说明（如待核实面板里的提示）；不需要时不传。 */
  heading?: string
  headingLabel?: string
}>()

const sourceKindLabels: Record<string, string> = {
  duration_gym_card: '期限卡',
  visit_gym_card: '次卡',
  booking: '当日预约',
}

const sourceLabel = computed(() => {
  const authorization = props.view.authorization
  const kindLabel = sourceKindLabels[authorization.kind] ?? '未知来源'
  if (authorization.kind === 'booking') return `${kindLabel} ${authorization.bookingId}`
  const name = props.sourceName ?? ''
  return name !== '' ? `${kindLabel} ${name}（编号 ${authorization.gymCardId}）` : `${kindLabel} 编号 ${authorization.gymCardId}`
})
</script>
