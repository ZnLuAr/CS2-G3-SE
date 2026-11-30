<template>
  <form class="filters" aria-label="筛选会员" @submit.prevent="submit">
    <label class="search">
      <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><circle cx="8" cy="8" r="5.25" fill="none" stroke="currentColor" stroke-width="1.5" /><path d="M12 12l3.5 3.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" /></svg>
      <input v-model="keyword" class="input" type="search" placeholder="按姓名搜索" aria-label="姓名" :maxlength="KEYWORD_MAX_LENGTH" />
      <kbd>回车</kbd>
    </label>
    <div class="field-id">
      <input
        :value="memberId"
        class="input"
        type="text"
        inputmode="numeric"
        placeholder="会员编号"
        aria-label="会员编号"
        maxlength="19"
        :aria-invalid="memberIdInvalid || undefined"
        :aria-describedby="memberIdInvalid ? 'member-id-error' : undefined"
        @input="onIdInput"
      />
      <p v-if="memberIdInvalid" id="member-id-error" class="field__error">会员编号应是不以 0 开头的正整数。</p>
    </div>
    <div class="seg" role="group" aria-label="档案状态">
      <button v-for="option in STATUS_OPTIONS" :key="option.value" type="button" :aria-pressed="(status ?? 'all') === option.value" @click="select(option.value)">{{ option.label }}</button>
    </div>
    <span class="btns">
      <button v-if="showClear" type="button" class="btn btn-quiet" @click="clear">清除筛选</button>
      <button type="submit" class="btn btn-secondary">搜索</button>
      <RouterLink class="btn" :class="createPrimary ? 'btn-primary' : 'btn-secondary'" :to="CREATE_MEMBER_PATH">建档</RouterLink>
    </span>
  </form>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { isEntityId } from '../../../shared/api/types'
import type { MemberStatus } from '../api'
import { CREATE_MEMBER_PATH, KEYWORD_MAX_LENGTH } from '../listQuery'

export interface MemberFilterDraft {
  keyword: string
  memberId: string
  status: MemberStatus | undefined
}

const STATUS_OPTIONS: ReadonlyArray<{ value: 'all' | MemberStatus; label: string }> = [
  { value: 'all', label: '全部' }, { value: 'active', label: '有效' }, { value: 'archived', label: '已归档' },
]

/** createPrimary：空库时「建档」的主按钮在空状态里，筛选条上的这份降为次按钮，保证一页一个主按钮。 */
const props = withDefaults(defineProps<{ keyword: string; memberId: string; status?: MemberStatus; showClear: boolean; createPrimary?: boolean }>(), {
  createPrimary: true,
})
const emit = defineEmits<{ apply: [draft: MemberFilterDraft]; clear: [] }>()

const keyword = ref(props.keyword)
const memberId = ref(props.memberId)
const memberIdInvalid = computed(() => memberId.value !== '' && !isEntityId(memberId.value))

// 地址栏变化（前进后退、清除筛选）时同步到输入框。
watch(() => [props.keyword, props.memberId], ([nextKeyword, nextId]) => {
  keyword.value = nextKeyword
  memberId.value = nextId
})

function draft(status: MemberStatus | undefined): MemberFilterDraft {
  return { keyword: keyword.value.trim(), memberId: memberId.value, status }
}

/** 只保留数字；值没变化时也把输入框里的非法字符去掉。 */
function onIdInput(event: Event): void {
  const input = event.target as HTMLInputElement
  const next = input.value.replace(/\D/g, '')
  if (input.value !== next) input.value = next
  memberId.value = next
}

function submit(): void {
  if (!memberIdInvalid.value) emit('apply', draft(props.status))
}

/** 清除筛选前先清掉输入框里的草稿：只按状态筛选时 props 里的关键词没变，地址栏清空后 watch 不会触发。 */
function clear(): void {
  keyword.value = ''
  memberId.value = ''
  emit('clear')
}

function select(value: 'all' | MemberStatus): void {
  if (!memberIdInvalid.value) emit('apply', draft(value === 'all' ? undefined : value))
}
</script>
