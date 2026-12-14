<template>
  <form class="filters" aria-label="筛选课程模板" @submit.prevent="submit">
    <label class="search">
      <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><circle cx="8" cy="8" r="5.25" fill="none" stroke="currentColor" stroke-width="1.5" /><path d="M12 12l3.5 3.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" /></svg>
      <input v-model="keyword" class="input" type="search" placeholder="按名称搜索" aria-label="模板名称" :maxlength="KEYWORD_MAX_LENGTH" />
      <kbd>回车</kbd>
    </label>
    <div class="seg" role="group" aria-label="模板状态">
      <button v-for="option in STATUS_OPTIONS" :key="option.value" type="button" :aria-pressed="currentStatus === option.value" @click="select(option.value)">{{ option.label }}</button>
    </div>
    <span class="btns">
      <button v-if="showClear" type="button" class="btn btn-quiet" @click="clear">清除筛选</button>
      <button type="submit" class="btn btn-secondary">搜索</button>
      <button ref="createButton" type="button" class="btn" :class="createPrimary ? 'btn-primary' : 'btn-secondary'" @click="emit('create')">新建模板</button>
    </span>
  </form>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { KEYWORD_MAX_LENGTH } from '../listQuery'

export interface CourseFilterDraft {
  keyword: string
  isActive: boolean | undefined
}

const STATUS_OPTIONS: ReadonlyArray<{ value: 'all' | 'active' | 'archived'; label: string }> = [
  { value: 'all', label: '全部' }, { value: 'active', label: '启用' }, { value: 'archived', label: '已归档' },
]

/** createPrimary：空库且无面板时「新建模板」的主按钮在空状态卡里，筛选条上的这份降为次按钮，保证一页一个主按钮。 */
const props = withDefaults(defineProps<{ keyword: string; isActive?: boolean; showClear: boolean; createPrimary?: boolean }>(), {
  createPrimary: true,
})
const emit = defineEmits<{ apply: [draft: CourseFilterDraft]; clear: []; create: [] }>()

// 当前分段的高亮：地址栏里没有 isActive 就是「全部」。
const currentStatus = computed(() => (props.isActive === undefined ? 'all' : props.isActive ? 'active' : 'archived'))

const keyword = ref(props.keyword)

// 地址栏变化（前进后退、清除筛选）时同步到输入框。
watch(() => props.keyword, next => { keyword.value = next })

function draft(status: boolean | undefined): CourseFilterDraft {
  return { keyword: keyword.value.trim(), isActive: status }
}

function submit(): void {
  emit('apply', draft(props.isActive))
}

/** 清除筛选前先清掉输入框里的草稿：只按状态筛选时 props 里的关键词没变，地址栏清空后 watch 不会触发。 */
function clear(): void {
  keyword.value = ''
  emit('clear')
}

function select(value: 'all' | 'active' | 'archived'): void {
  emit('apply', draft(value === 'active' ? true : value === 'archived' ? false : undefined))
}

/** 新建面板关闭后把焦点交还「新建模板」按钮（页面在面板卸载后的 nextTick 里调用）。 */
const createButton = ref<HTMLButtonElement | null>(null)
function focusCreate(): void {
  createButton.value?.focus()
}
defineExpose({ focusCreate })
</script>
