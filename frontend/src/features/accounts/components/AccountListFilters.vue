<template>
  <form class="filters" aria-label="筛选账号" @submit.prevent="submit">
    <label class="search">
      <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><circle cx="8" cy="8" r="5.25" fill="none" stroke="currentColor" stroke-width="1.5" /><path d="M12 12l3.5 3.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" /></svg>
      <input v-model="keyword" class="input" type="search" placeholder="按用户名搜索" aria-label="用户名" :maxlength="KEYWORD_MAX_LENGTH" />
      <kbd>回车</kbd>
    </label>
    <div class="seg" role="group" aria-label="账号状态">
<!-- isActive 是布尔，分段选项的值是字符串：先转成同一种类型再比较，false 才能点亮「停用」 -->
      <button v-for="option in STATUS_OPTIONS" :key="option.value" type="button" :aria-pressed="(isActive === undefined ? 'all' : String(isActive)) === option.value" @click="select(option.value)">{{ option.label }}</button>
    </div>
    <span class="btns">
      <button v-if="showClear" type="button" class="btn btn-quiet" @click="clear">清除筛选</button>
      <button type="submit" class="btn btn-secondary">搜索</button>
      <button ref="createButton" type="button" class="btn" :class="createPrimary ? 'btn-primary' : 'btn-secondary'" @click="emit('create')">新建账号</button>
    </span>
  </form>
</template>
<script setup lang="ts">
import { ref, watch } from 'vue'
import { KEYWORD_MAX_LENGTH } from '../listQuery'

export interface AccountFilterDraft {
  keyword: string
  isActive: boolean | undefined
}

const STATUS_OPTIONS: ReadonlyArray<{ value: 'all' | 'true' | 'false'; label: string }> = [
  { value: 'all', label: '全部' }, { value: 'true', label: '启用' }, { value: 'false', label: '停用' },
]

/** createPrimary：空库时「新建账号」的主按钮在空状态里，筛选条上的这份降为次按钮，保证一页一个主按钮。 */
const props = withDefaults(defineProps<{ keyword: string; isActive?: boolean; showClear: boolean; createPrimary?: boolean }>(), {
  createPrimary: true,
})
const emit = defineEmits<{ apply: [draft: AccountFilterDraft]; clear: []; create: [] }>()

const keyword = ref(props.keyword)
/** 「新建账号」按钮：新建面板关闭后由列表页把焦点移回这里。 */
const createButton = ref<HTMLButtonElement | null>(null)

// 地址栏变化（前进后退、清除筛选）时同步到输入框。
watch(() => props.keyword, next => { keyword.value = next })

function draft(status: boolean | undefined): AccountFilterDraft {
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

function select(value: 'all' | 'true' | 'false'): void {
  // 点状态分段立即生效的是状态：关键字用地址栏里已生效的值，输入框里没提交的草稿不带上，用户点「搜索」时才生效。
  emit('apply', { keyword: props.keyword.trim(), isActive: value === 'all' ? undefined : value === 'true' })
}

/** 列表页另一个「清除筛选」入口（空状态里的按钮）调用：那个入口不经过本组件的 clear()，输入框里没提交的草稿要在这里清掉。 */
function resetDraft(): void {
  keyword.value = ''
}

/** 新建面板关闭后把焦点移到「新建账号」：面板里带着焦点的按钮已随面板移除，不处理的话焦点落回文档开头。 */
function focusCreate(): void {
  createButton.value?.focus()
}

defineExpose({ resetDraft, focusCreate })
</script>
