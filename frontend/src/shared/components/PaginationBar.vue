<template>
  <nav class="pager" aria-label="分页">
    <div class="pager-left">
      <label class="pager-size">每页
        <select class="select" :value="pageSize" aria-label="每页条数" @change="onSize">
          <option v-for="size in pageSizeOptions" :key="size" :value="size">{{ size }}</option>
        </select>
        条
      </label>
      <span>共 {{ total }} {{ noun }}</span>
    </div>
    <div class="pages">
      <button type="button" :disabled="page <= 1" @click="go(page - 1)">上一页</button>
      <template v-for="(entry, index) in entries" :key="`${entry}-${index}`">
        <span v-if="entry === null" class="gap">…</span>
        <button v-else type="button" :aria-current="entry === page ? 'page' : undefined" @click="go(entry)">{{ entry }}</button>
      </template>
      <button type="button" :disabled="page >= totalPages" @click="go(page + 1)">下一页</button>
    </div>
  </nav>
</template>
<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(defineProps<{
  page: number
  pageSize: number
  total: number
  pageSizeOptions?: readonly number[]
  /** 计数单位的中文说法，例如“位会员”。 */
  noun?: string
}>(), { pageSizeOptions: () => [20, 50, 100], noun: '条记录' })
const emit = defineEmits<{ 'update:page': [page: number]; 'update:pageSize': [size: number] }>()

const totalPages = computed(() => Math.max(1, Math.ceil(props.total / props.pageSize)))

function range(from: number, to: number): number[] {
  return Array.from({ length: to - from + 1 }, (_, index) => from + index)
}

/** 页码窗口：最多 5 个连续页码，首尾用省略号衔接；null 表示省略号。 */
const entries = computed<(number | null)[]>(() => {
  const last = totalPages.value
  const current = props.page
  if (last <= 5) return range(1, last)
  if (current <= 3) return [...range(1, 5), null, last]
  if (current >= last - 2) return [1, null, ...range(last - 4, last)]
  return [1, null, current - 1, current, current + 1, null, last]
})

function go(page: number): void {
  if (page >= 1 && page <= totalPages.value && page !== props.page) emit('update:page', page)
}

function onSize(event: Event): void {
  const size = Number((event.target as HTMLSelectElement).value)
  if (size !== props.pageSize) emit('update:pageSize', size)
}
</script>
