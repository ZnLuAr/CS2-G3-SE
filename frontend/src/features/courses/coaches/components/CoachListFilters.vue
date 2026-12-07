<template>
  <form ref="root" class="filters coach-filters" aria-label="筛选教练" @submit.prevent="submit">
    <label class="search">
      <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><circle cx="8" cy="8" r="5.25" fill="none" stroke="currentColor" stroke-width="1.5" /><path d="M12 12l3.5 3.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" /></svg>
      <input v-model="keyword" class="input" type="search" placeholder="按姓名搜索" aria-label="姓名" :maxlength="KEYWORD_MAX_LENGTH" />
      <kbd>回车</kbd>
    </label>
    <div class="seg" role="group" aria-label="启用状态">
      <button v-for="option in STATUS_OPTIONS" :key="String(option.value)" type="button" :aria-pressed="(isActive ?? 'all') === option.value" @click="select(option.value)">{{ option.label }}</button>
    </div>
    <span class="btns">
      <button v-if="showClear" type="button" class="btn btn-quiet" @click="clear">清除筛选</button>
      <button type="submit" class="btn btn-secondary">搜索</button>
      <button
        ref="createButton"
        type="button"
        class="btn"
        :class="createPrimary ? 'btn-primary' : 'btn-secondary'"
        :aria-expanded="createExpanded ? 'true' : 'false'"
        @click="emit('create')"
      >新建教练</button>
    </span>
  </form>
</template>
<script setup lang="ts">
import { ref, watch } from 'vue'
import { KEYWORD_MAX_LENGTH } from '../listQuery'

export interface CoachFilterDraft {
  keyword: string
  isActive: boolean | undefined
}

const STATUS_OPTIONS: ReadonlyArray<{ value: boolean | 'all'; label: string }> = [
  { value: 'all', label: '全部' }, { value: true, label: '启用' }, { value: false, label: '停用' },
]

/** createPrimary：空库时「新建教练」的主按钮在空状态卡里，筛选条上的这份降为次按钮，保证一页一个主按钮。 */
const props = withDefaults(defineProps<{
  keyword: string
  isActive?: boolean
  showClear: boolean
  createPrimary?: boolean
  /** 新建面板由「新建教练」按钮切换展开，按钮随之声明 aria-expanded。 */
  createExpanded?: boolean
}>(), { createPrimary: true, createExpanded: false })
const emit = defineEmits<{ apply: [draft: CoachFilterDraft]; clear: []; create: [] }>()

const keyword = ref(props.keyword)

// 地址栏变化（前进后退、清除筛选、建档待核实的按姓名核对）时同步到输入框。
watch(() => props.keyword, next => { keyword.value = next })

function draft(isActive: boolean | undefined): CoachFilterDraft {
  return { keyword: keyword.value.trim(), isActive }
}

function submit(): void {
  emit('apply', draft(props.isActive))
}

/** 清除筛选前先清掉输入框里的草稿：只按状态筛选时 props 里的关键词没变，地址栏清空后 watch 不会触发。 */
function clear(): void {
  keyword.value = ''
  emit('clear')
}

/** 分段按钮点击即生效，同时带上搜索框里当前的关键词。 */
function select(value: boolean | 'all'): void {
  emit('apply', draft(value === 'all' ? undefined : value))
}

const createButton = ref<HTMLButtonElement | null>(null)
const root = ref<HTMLFormElement | null>(null)

/** 新建面板收起后焦点回到「新建教练」：面板里的「取消」随面板卸载，焦点会掉到页面顶部。
    打开面板时页面滚到面板上沿，收起后按钮可能停在吸顶顶栏下面（焦点环被盖住、看不见）：
    按钮上沿高于顶栏下沿时先把筛选条滚回顶栏下方（scroll-margin-top 留出间距），再聚焦不滚动。 */
function focusCreate(): void {
  const btn = createButton.value
  if (!btn) return
  const topbar = document.querySelector('.topbar')?.getBoundingClientRect()
  if (topbar && btn.getBoundingClientRect().top < topbar.bottom) root.value?.scrollIntoView({ block: 'start' })
  btn.focus({ preventScroll: true })
}

defineExpose({ focusCreate })
</script>
