<template>
  <div class="member-picker">
    <form class="sheet form" novalidate aria-label="选择会员" @submit.prevent="query">
      <p class="form__legend">带 * 的为必填项</p>
      <!-- 会员编号是纯数字，没有格式可示例，输入框不带占位符（标签已经写了「会员编号」） -->
      <FormField id="picker-member-id" label="会员编号" required :error="idError">
        <template #default="{ id, invalid, describedby }">
          <input
            :id="id"
            v-model="memberIdDraft"
            class="input"
            type="text"
            inputmode="numeric"
            :aria-invalid="invalid"
            :aria-describedby="describedby"
            @input="onIdInput"
          />
        </template>
      </FormField>
      <FormField id="picker-keyword" label="姓名关键字" hint="可留空">
        <template #default="{ id, describedby }">
          <input
            :id="id"
            v-model="keywordDraft"
            class="input"
            type="search"
            placeholder="按姓名搜索"
            :aria-describedby="describedby"
          />
        </template>
      </FormField>
      <div class="member-picker__btns">
        <button type="submit" class="btn btn-primary" :disabled="!idValid">{{ submitLabel }}</button>
        <button type="button" class="btn btn-secondary" :disabled="searching" @click="search">搜索会员</button>
      </div>
    </form>

    <!-- 搜索结果收在面板内：加载、无结果、失败都不影响已选会员与调用方自己的查询结果区；候选表在下方的独立纸面里 -->
    <div v-if="searching" class="member-picker__search-state loading" role="status">正在搜索会员…</div>
    <ErrorState v-else-if="searchError" title="搜索会员失败" :message="loadFailureMessage(searchError)" retryable retry-label="重新搜索" @retry="search" />
    <p v-else-if="searched && results.length === 0" class="member-picker__search-state">没有找到匹配的会员，换个关键字再搜。</p>
    <!-- 外层 table-block 与内层 sheet 是数据表的既有滚动结构：列超宽时候选表在纸面内横向滚动 -->
    <div v-else-if="results.length > 0" class="table-block">
      <div class="sheet">
        <table class="data member-picker__results">
          <thead>
            <tr>
              <th scope="col">会员编号</th>
              <th scope="col">姓名</th>
              <th scope="col">状态</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="member in results" :key="member.id">
              <td class="c-id" data-label="会员编号"><span class="plate num">{{ member.id }}</span></td>
              <td class="c-name" data-label="姓名">{{ member.name }}</td>
              <td class="c-status" data-label="状态"><StatusBadge :status="member.status" /></td>
              <td class="member-picker__action" data-label="操作">
                <button type="button" class="btn btn-secondary" @click="emit('select', member.id)">选择</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>
<script setup lang="ts">
import { computed, ref } from 'vue'
import FormField from './FormField.vue'
import ErrorState from './ErrorState.vue'
import StatusBadge from './StatusBadge.vue'
import { loadFailureMessage } from '../api/errors'
import { isEntityId, type EntityId } from '../api/types'
import { truncateCodePoints } from '../format'

/** 搜索候选的最小结构：调用方的会员视图类型满足它即可传入，本目录不依赖任何功能域。 */
export interface MemberPickerOption {
  id: EntityId
  name: string
  status: 'active' | 'archived'
}

/**
 * 员工选择会员的面板：输入会员编号，或按姓名关键字搜索后点「选择」。
 * 编号合法后点提交按钮，把编号交给调用方处理（select 事件），「查询」做什么由调用方决定；
 * 搜索不自己调会员列表接口，由调用方传入搜索函数，关键字去首尾空白并按码点截到 100（空串表示不过滤）。
 */
const props = withDefaults(defineProps<{
  /** 会员搜索函数：入参是处理过的关键字，返回候选列表；失败时抛出错误，面板显示可重试的错误态。 */
  searchMembers: (keyword: string) => Promise<MemberPickerOption[]>
  /** 提交按钮的文字，按调用页的动作取名。 */
  submitLabel?: string
}>(), { submitLabel: '查询' })

const emit = defineEmits<{ select: [memberId: EntityId] }>()

/** 编号输入草稿：「更换会员」回到面板态时保留，用户不必重输。 */
const memberIdDraft = ref('')
const keywordDraft = ref('')
const idValid = computed(() => isEntityId(memberIdDraft.value))
const idError = computed(() => memberIdDraft.value !== '' && !idValid.value
  ? '会员编号应是不以 0 开头的正整数。'
  : undefined)

const searching = ref(false)
const searched = ref(false)
const searchError = ref<unknown>(null)
const results = ref<MemberPickerOption[]>([])

/** 姓名搜索：关键字去首尾空白后按码点截到 100，不设原生 maxlength；搜索期间按钮不可再点。 */
async function search(): Promise<void> {
  searching.value = true
  searchError.value = null
  try {
    const keyword = truncateCodePoints(keywordDraft.value.trim(), 100)
    results.value = await props.searchMembers(keyword)
    searched.value = true
  } catch (error) {
    searchError.value = error
  } finally {
    searching.value = false
  }
}

/** 只保留数字；值没变化时也把输入框里的非法字符去掉。 */
function onIdInput(event: Event): void {
  const input = event.target as HTMLInputElement
  const next = input.value.replace(/\D/g, '')
  if (input.value !== next) input.value = next
  memberIdDraft.value = next
}

/** 编号合法才可提交：把编号交给调用方，搜索结果与草稿保留。 */
function query(): void {
  if (!idValid.value) return
  emit('select', memberIdDraft.value)
}
</script>
