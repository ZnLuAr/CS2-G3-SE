<template>
  <div class="board">
    <div class="board__cell board__cell--big" aria-hidden="true">
      <span class="board__label">{{ label }}</span>
    </div>
    <div class="board__cell">
      <span class="board__label">实收合计</span>
      <span class="board__row">
        <span class="board__big num">{{ total === null ? '' : formatAmount(total) }}</span>
        <span class="board__unit">元</span>
        <span v-if="total === null" class="skeleton" aria-hidden="true"><i></i></span>
      </span>
    </div>
    <div class="board__cell">
      <span class="board__label">收款笔数</span>
      <span class="board__row">
        <span class="board__mid num">{{ count === null ? '' : formatCount(count) }}</span>
        <span class="board__unit">笔</span>
        <span v-if="count === null" class="skeleton" aria-hidden="true"><i></i></span>
      </span>
    </div>
    <div class="board__cell">
      <span class="board__label">日期范围</span>
      <span class="board__text num">{{ rangeText }}</span>
    </div>
  </div>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { formatAmount, formatCount } from '../format'

/**
 * 实收汇总的记分牌：直接用 .board* 类（Scoreboard 组件固定为列表的总数 / 页码 / 筛选三格，不适配）。
 * total / count 为 null 表示当前查询还没有自己的结果，金额与笔数先给骨架条，日期范围始终显示。
 */
const props = defineProps<{ label: string; total: string | null; count: number | null; from: string; to: string }>()

const rangeText = computed(() => `${props.from} 至 ${props.to}`)
</script>
