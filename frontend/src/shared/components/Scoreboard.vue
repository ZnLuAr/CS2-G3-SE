<template>
  <section class="board" aria-label="列表概览">
    <div class="board__cell board__cell--members">
      <span class="board__label">{{ label }}</span>
      <div class="board__row">
        <span v-if="total === null" class="skeleton" aria-hidden="true"><i></i></span>
        <template v-else>
          <span class="board__big num">{{ total }}</span>
          <span class="board__unit">{{ unit }}<span class="board__unit-extra">{{ label }}</span></span>
        </template>
      </div>
    </div>
    <div class="board__cell board__cell--page">
      <span class="board__label">每页 <span class="num">{{ pageSize }}</span> 条</span>
      <div class="board__row">
        <span v-if="total === null" class="skeleton" aria-hidden="true"><i></i></span>
        <template v-else>
          <span class="board__cn">第</span>
          <span class="board__mid num">{{ page }} / {{ pageCount }}</span>
          <span class="board__cn">页</span>
        </template>
      </div>
    </div>
    <div class="board__cell board__cell--filter" :class="{ 'is-empty': filters.length === 0 }">
      <span class="board__label">筛选</span>
      <div class="board__row">
        <span v-if="filters.length === 0" class="board__text">未筛选</span>
        <span v-for="item in filters" :key="item" class="board__text">{{ item }}</span>
      </div>
    </div>
  </section>
</template>
<script setup lang="ts">
import { computed } from 'vue'

/**
 * 列表页顶部的记分牌条：总数、页码与筛选摘要，数据全部来自列表接口的 Page[T] 与当前查询条件。
 * total 为 null 表示尚未拿到数据，显示骨架条；filters 是地址栏里生效的筛选条件，每条一段。
 */
const props = defineProps<{ label: string; unit: string; total: number | null; page: number; pageSize: number; filters: readonly string[] }>()

const pageCount = computed(() => Math.max(1, Math.ceil((props.total ?? 0) / props.pageSize)))
</script>
