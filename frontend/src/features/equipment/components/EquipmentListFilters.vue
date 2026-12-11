<template>
  <form class="filters" aria-label="筛选器械" @submit.prevent="submit">
    <label class="search">
      <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><circle cx="8" cy="8" r="5.25" fill="none" stroke="currentColor" stroke-width="1.5" /><path d="M12 12l3.5 3.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" /></svg>
      <input v-model="keyword" class="input" type="search" placeholder="按资产编号、名称或位置搜索" aria-label="关键词" />
      <kbd>回车</kbd>
    </label>
    <div class="seg" role="group" aria-label="器械状态">
      <button v-for="option in STATUS_OPTIONS" :key="option.value" type="button" :aria-pressed="(status ?? 'all') === option.value" @click="select(option.value)">{{ option.label }}</button>
    </div>
    <span class="btns">
      <button v-if="showClear" type="button" class="btn btn-quiet" @click="clear">清除筛选</button>
      <button type="submit" class="btn btn-secondary">搜索</button>
      <RouterLink v-if="showCreate" class="btn" :class="createPrimary ? 'btn-primary' : 'btn-secondary'" :to="CREATE_EQUIPMENT_PATH">录入器械</RouterLink>
    </span>
  </form>
</template>
<script setup lang="ts">
import { ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import type { EquipmentStatus } from '../api'
import { CREATE_EQUIPMENT_PATH, KEYWORD_MAX_LENGTH, truncateCodePoints } from '../listQuery'

export interface EquipmentFilterDraft {
  keyword: string
  status: EquipmentStatus | undefined
}

const STATUS_OPTIONS: ReadonlyArray<{ value: 'all' | EquipmentStatus; label: string }> = [
  { value: 'all', label: '全部' }, { value: 'available', label: '可用' }, { value: 'maintenance', label: '维修中' }, { value: 'retired', label: '已报废' },
]

/** showCreate 只对管理员渲染「录入器械」；createPrimary：空库时主按钮在空状态块里，筛选条上的这份降为次按钮，保证一页一个主按钮。 */
const props = withDefaults(defineProps<{ keyword: string; status?: EquipmentStatus; showClear: boolean; showCreate?: boolean; createPrimary?: boolean }>(), {
  showCreate: false, createPrimary: true,
})
const emit = defineEmits<{ apply: [draft: EquipmentFilterDraft]; clear: [] }>()

const keyword = ref(props.keyword)

// 地址栏变化（前进后退、清除筛选）时同步到输入框。
watch(() => props.keyword, next => { keyword.value = next })

// 输入按码点截断到上限：原生 maxlength 按 UTF-16 单元计数，增补平面字符会被当成两个字符，改用与解析同一个函数。
watch(keyword, next => {
  const truncated = truncateCodePoints(next, KEYWORD_MAX_LENGTH)
  if (truncated !== next) keyword.value = truncated
})

function draft(status: EquipmentStatus | undefined): EquipmentFilterDraft {
  return { keyword: keyword.value.trim(), status }
}

function submit(): void {
  emit('apply', draft(props.status))
}

/** 清除筛选前先清掉输入框里的草稿：只按状态筛选时 props 里的关键词没变，地址栏清空后 watch 不会触发。 */
function clear(): void {
  keyword.value = ''
  emit('clear')
}

function select(value: 'all' | EquipmentStatus): void {
  emit('apply', draft(value === 'all' ? undefined : value))
}
</script>
