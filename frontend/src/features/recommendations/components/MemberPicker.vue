<template>
  <div class="member-picker">
    <form class="sheet form" novalidate aria-label="选择会员" @submit.prevent="query">
      <p class="form__legend">带 * 的为必填项</p>
      <!-- 会员编号：必填；标签已经写了「会员编号」，编号是纯数字、没有格式可示例，输入框不带占位符 -->
      <FormField id="picker-member-id" label="会员编号" required :error="idError">
        <template #default="{ id, invalid, required, describedby }">
          <input
            :id="id"
            v-model="memberIdDraft"
            class="input"
            type="text"
            inputmode="numeric"
            :aria-invalid="invalid"
            :aria-required="required"
            :aria-describedby="describedby"
            @input="onIdInput"
          />
        </template>
      </FormField>
      <FormField id="picker-keyword" label="姓名关键字" hint="可留空">
        <template #default="{ id }">
          <!-- 回车只调搜索：拦下表单对回车的隐式提交，否则编号框留有草稿时会按旧编号查询推荐；
               输入法组合期间的上屏回车（isComposing）不触发搜索 -->
          <input :id="id" v-model="keywordDraft" class="input" type="search" placeholder="按姓名搜索" @keydown.enter.prevent="!$event.isComposing && onKeywordEnter()" />
        </template>
      </FormField>
      <div class="member-picker__btns">
        <button type="submit" class="btn btn-primary" :disabled="!idValid">查询推荐</button>
        <button type="button" class="btn btn-secondary" :disabled="searching" @click="search">搜索会员</button>
      </div>
    </form>

    <!-- 搜索结果收在面板内：加载、无结果、失败都不影响已选会员与推荐结果区 -->
    <div v-if="searching" class="member-picker__search-state loading" role="status">正在搜索会员…</div>
    <ErrorState v-else-if="searchError" title="搜索会员失败" :message="loadFailureMessage(searchError)" retryable retry-label="重新搜索" @retry="search" />
    <p v-else-if="searched && results.length === 0" class="member-picker__search-state">没有找到匹配的会员，换个关键字再搜。</p>
    <div v-else-if="results.length > 0" class="sheet">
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
              <button type="button" class="btn btn-secondary" @click="choose(member.id)">选择</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
<script setup lang="ts">
import { computed, ref } from 'vue'
import FormField from '../../../shared/components/FormField.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import StatusBadge from '../../../shared/components/StatusBadge.vue'
import { loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId, type EntityId, type Page } from '../../../shared/api/types'
import { useMemberApi, type MemberView } from '../../members/api'
import { truncateCodePoints } from '../listQuery'

/**
 * 前台课程推荐页的选会员面板：输入会员编号或按姓名搜索（复用会员列表接口，固定 10 条不翻页），
 * 点「查询推荐」把编号交给页面写进地址栏；搜索只影响选择，不改动推荐查询，
 * 关键字框里按回车也只调搜索，不触发「查询推荐」。
 */
const emit = defineEmits<{ select: [memberId: EntityId] }>()

const memberApi = useMemberApi()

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
const results = ref<MemberView[]>([])

/** 姓名搜索：关键字去首尾空白后按码点截到 100，不设原生 maxlength；搜索期间按钮不可再点。 */
async function search(): Promise<void> {
  searching.value = true
  searchError.value = null
  try {
    const keyword = truncateCodePoints(keywordDraft.value.trim(), 100)
    const params = { page: 1, pageSize: 10, keyword: keyword || undefined }
    const page = await memberApi.listMembers(params)
    results.value = page.items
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

/** 关键字框按回车调搜索，搜索进行中不重复触发。 */
function onKeywordEnter(): void {
  if (!searching.value) void search()
}

/** 搜索结果点「选择」：编号草稿先同步成所选会员（回面板时草稿与所选一致），再把编号交给页面写进地址栏。 */
function choose(id: EntityId): void {
  memberIdDraft.value = id
  emit('select', id)
}

/** 编号合法才可提交：把编号交给页面写进地址栏，搜索结果与草稿保留。 */
function query(): void {
  if (!idValid.value) return
  emit('select', memberIdDraft.value)
}
</script>
