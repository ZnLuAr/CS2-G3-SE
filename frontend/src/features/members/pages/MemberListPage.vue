<template>
  <div class="page">
    <!-- 只有替换式错误态才撤掉记分牌；后台刷新失败时表格与分页都保留，记分牌也保留。
         翻页或改条件期间 data 还是上一查询的占位数据，总数不能和新的筛选摘要并排显示，先给骨架条 -->
    <Scoreboard
      v-if="!isError || settled"
      label="会员"
      unit="位"
      :total="settled && data ? data.total : null"
      :page="list.page"
      :page-size="list.pageSize"
      :filters="activeFilters"
    />
    <MemberListFilters
      :keyword="list.keyword"
      :member-id="list.memberId"
      :status="list.status"
      :show-clear="filtered"
      :create-primary="!emptyWithoutFilters"
      @apply="applyFilters"
      @clear="clearFilters"
    />
    <LoadingState v-if="isPending" message="正在加载会员列表…" />
    <!-- 当前查询还没有自己的结果（首次加载、翻页或改条件）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !settled"
      title="会员列表加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 当前查询已有结果，后台刷新失败：保留表格与分页，只在上方补错误与重试入口 -->
      <ErrorState
        v-if="isError"
        title="会员列表刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <!-- 空状态只对当前查询的完整结果下结论；翻页或改条件期间拿到的还是上一页的占位数据 -->
      <EmptyState
        v-if="settled && data.items.length === 0"
        :title="filtered ? '没有找到匹配的会员' : emptyWithoutFilters ? '还没有会员档案' : '这一页没有会员记录'"
        :message="filtered ? '换个姓名或编号再搜，或清除筛选查看全部。' : emptyWithoutFilters ? '建立第一份档案后，就可以给会员办卡、约课。' : '页码超出了范围，正在回到第 1 页。'"
      >
        <template #actions>
          <button v-if="filtered" type="button" class="btn btn-secondary" @click="clearFilters">清除筛选</button>
          <RouterLink v-else-if="emptyWithoutFilters" class="btn btn-primary" :to="CREATE_MEMBER_PATH">建档</RouterLink>
        </template>
      </EmptyState>
      <template v-else>
        <div class="table-block">
          <!-- 重新请求期间浮在筛选条与表格之间间隙的右侧；放在 .sheet 外面，因为 .sheet 为了圆角裁切溢出 -->
          <span v-if="isFetching" class="updating" role="status">正在更新…</span>
          <div class="sheet">
            <MemberTable :rows="data.items" />
          </div>
        </div>
        <PaginationBar
          :page="data.page"
          :page-size="data.pageSize"
          :total="data.total"
          noun="位会员"
          :page-size-options="PAGE_SIZES"
          @update:page="changePage"
          @update:page-size="changePageSize"
        />
      </template>
    </template>
    <p class="footnote">时间按浏览器时区显示。</p>
  </div>
</template>
<script setup lang="ts">
import { computed, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import EmptyState from '../../../shared/components/EmptyState.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import PaginationBar from '../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../shared/components/Scoreboard.vue'
import { loadFailureMessage } from '../../../shared/api/errors'
import type { MemberListParams } from '../api'
import { useMemberApi } from '../api'
import {
  CREATE_MEMBER_PATH, PAGE_SIZES, hasListFilters, parseListQuery, toListParams, toLocationQuery,
  type MemberListQuery,
} from '../listQuery'
import type { MemberFilterDraft } from '../components/MemberListFilters.vue'
import MemberListFilters from '../components/MemberListFilters.vue'
import MemberTable from '../components/MemberTable.vue'

const api = useMemberApi()
const route = useRoute()
const router = useRouter()
// 查询键带上当前账号：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页并清空缓存。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

/** 筛选与分页以地址栏为准，刷新和分享链接都能还原同一页。 */
const list = computed<MemberListQuery>(() => parseListQuery(route.query))
const filtered = computed(() => hasListFilters(list.value))
const params = computed<MemberListParams>(() => toListParams(list.value))
// useQuery 返回的是一组 ref，解构后在模板里直接使用；取消信号交给接口适配，查询键变化时旧请求被中止。
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['members', owner, params],
  queryFn: ({ queryKey, signal }) => api.listMembers(queryKey[2] as MemberListParams, signal),
  placeholderData: keepPreviousData,
})

/** 当前查询已经拿到自己的结果；翻页或改条件期间 data 是上一页的占位数据，不能拿它下「空库」「越界」这类结论。 */
const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)

/**
 * 地址栏里的页码超出范围（收藏的链接在数据变少后打开、手改地址栏）时回到第 1 页，不停在一张空页上。
 * 只 watch data：筛选变化不会触发它，页码从 list 读；只对当前查询的完整结果生效，占位的空结果不算。
 * immediate：两条会员列表路由共用查询缓存，退回到某个越界页时挂载就可能直接命中缓存的空结果，
 * 之后的数据引用不变，不立即检查一次就一直停在「正在回到第 1 页」。
 */
watch(data, (value) => {
  if (value && settled.value && value.items.length === 0 && list.value.page > 1) writeQuery({ page: 1 })
}, { immediate: true })

/** 记分牌第三格的筛选摘要，只复述地址栏里已有的条件，每个条件一段。 */
const activeFilters = computed(() => {
  const parts: string[] = []
  if (list.value.keyword) parts.push(`关键词「${list.value.keyword}」`)
  if (list.value.memberId) parts.push(`编号 ${list.value.memberId}`)
  if (list.value.status) parts.push(`状态 ${list.value.status === 'archived' ? '已归档' : '有效'}`)
  return parts
})

/** 空库且没有筛选条件：空状态里的「建档」是本页主按钮，筛选条上的降为次按钮。同样只对当前查询的完整结果下结论。 */
const emptyWithoutFilters = computed(() => settled.value && !filtered.value && data.value?.total === 0)

function writeQuery(next: Partial<MemberListQuery>): void {
  void router.replace({ query: toLocationQuery({ ...list.value, ...next }) })
}

/** 任何筛选条件变化都回到第一页。 */
function applyFilters(draft: MemberFilterDraft): void {
  writeQuery({ keyword: draft.keyword, memberId: draft.memberId, status: draft.status, page: 1 })
}

function clearFilters(): void {
  writeQuery({ keyword: '', memberId: '', status: undefined, page: 1 })
}

function changePage(page: number): void {
  writeQuery({ page })
}

function changePageSize(pageSize: number): void {
  writeQuery({ pageSize, page: 1 })
}
</script>
