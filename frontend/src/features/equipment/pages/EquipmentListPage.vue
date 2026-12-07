<template>
  <div class="page">
    <!-- 只有替换式错误态才撤掉记分牌；后台刷新失败时表格与分页都保留，记分牌也保留。
         翻页或改条件期间 data 还是上一查询的占位数据，总数不能和新的筛选摘要并排显示，先给骨架条 -->
    <Scoreboard
      v-if="!isError || settled"
      label="器械"
      unit="件"
      :total="settled && data ? data.total : null"
      :page="list.page"
      :page-size="list.pageSize"
      :filters="activeFilters"
    />
    <EquipmentListFilters
      :keyword="list.keyword"
      :status="list.status"
      :show-clear="filtered"
      :show-create="isAdmin"
      :create-primary="!emptyWithoutFilters"
      @apply="applyFilters"
      @clear="clearFilters"
    />
    <LoadingState v-if="isPending" message="正在加载器械列表…" />
    <!-- 当前查询还没有自己的结果（首次加载、翻页或改条件）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !settled"
      title="器械列表加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 当前查询已有结果，后台刷新失败：保留表格与分页，只在上方补错误与重试入口 -->
      <ErrorState
        v-if="isError"
        title="器械列表刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <!-- 空状态只对当前查询的完整结果下结论；翻页或改条件期间拿到的还是上一页的占位数据 -->
      <EmptyState
        v-if="settled && data.items.length === 0"
        :title="filtered ? '没有找到匹配的器械' : emptyWithoutFilters ? '还没有器械档案' : '这一页没有器械记录'"
        :message="filtered ? '换个关键词或状态再筛，或清除筛选查看全部。' : emptyWithoutFilters ? emptyMessage : '页码超出了范围，正在回到第 1 页。'"
      >
        <template #actions>
          <button v-if="filtered" type="button" class="btn btn-secondary" @click="clearFilters">清除筛选</button>
          <RouterLink v-else-if="emptyWithoutFilters && isAdmin" class="btn btn-primary" :to="CREATE_EQUIPMENT_PATH">录入器械</RouterLink>
        </template>
      </EmptyState>
      <template v-else>
        <div class="table-block equipment-list-block">
          <!-- 重新请求期间浮在筛选条与表格之间间隙的右侧；放在 .sheet 外面，因为 .sheet 为了圆角裁切溢出 -->
          <span v-if="isFetching" class="updating" role="status">正在更新…</span>
          <div class="sheet equipment-list-sheet">
            <EquipmentTable :rows="data.items" />
          </div>
        </div>
        <PaginationBar
          :page="data.page"
          :page-size="data.pageSize"
          :total="data.total"
          noun="件器械"
          :page-size-options="PAGE_SIZES"
          @update:page="changePage"
          @update:page-size="changePageSize"
        />
      </template>
    </template>
    <!-- 页脚说明时区，只在页面上真有时间（表格）时才出现；空态、错误态没有时间可读 -->
    <p v-if="hasTable" class="footnote">时间按浏览器时区显示。</p>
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
import type { EquipmentListParams } from '../api'
import { useEquipmentApi } from '../api'
import {
  CREATE_EQUIPMENT_PATH, PAGE_SIZES, hasListFilters, parseListQuery, toListParams, toLocationQuery,
  type EquipmentListQuery,
} from '../listQuery'
import type { EquipmentFilterDraft } from '../components/EquipmentListFilters.vue'
import EquipmentListFilters from '../components/EquipmentListFilters.vue'
import EquipmentTable from '../components/EquipmentTable.vue'

const api = useEquipmentApi()
const route = useRoute()
const router = useRouter()
// 查询键带上当前账号：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页并清空缓存。
const { auth } = useAppContext()
const owner = auth.actor?.accountId ?? 'anonymous'
// 器械由管理员录入：录入入口与空库说明按角色区分，其余（查询、筛选、进入详情）四角色一致。
const isAdmin = auth.actor?.role === 'admin'
const emptyMessage = isAdmin ? '录入第一件器械后，会员、教练和前台就能在这里查询和报修。' : '器械由管理员录入，录入后就可以在这里查询和报修。'

/** 筛选与分页以地址栏为准，刷新和分享链接都能还原同一页。 */
const list = computed<EquipmentListQuery>(() => parseListQuery(route.query))
const filtered = computed(() => hasListFilters(list.value))
const params = computed<EquipmentListParams>(() => toListParams(list.value))
// useQuery 返回的是一组 ref，解构后在模板里直接使用；取消信号交给接口适配，查询键变化时旧请求被中止。
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['equipment', owner, 'list', params],
  queryFn: ({ queryKey, signal }) => api.listEquipment(queryKey[3] as EquipmentListParams, signal),
  placeholderData: keepPreviousData,
})

/** 当前查询已经拿到自己的结果；翻页或改条件期间 data 是上一页的占位数据，不能拿它下「空库」「越界」这类结论。 */
const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)
/** 当前查询的完整结果里有记录（表格在渲染）：空态与错误态不显示时区页脚。 */
const hasTable = computed(() => settled.value && (data.value?.items.length ?? 0) > 0)

/**
 * 地址栏里的页码超出范围（收藏的链接在数据变少后打开、手改地址栏）时回到第 1 页，不停在一张空页上。
 * 只 watch data：筛选变化不会触发它，页码从 list 读；只对当前查询的完整结果生效，占位的空结果不算。
 * immediate：两条器械列表路由共用查询缓存，退回到某个越界页时挂载就可能直接命中缓存的空结果，
 * 之后的数据引用不变，不立即检查一次就一直停在「正在回到第 1 页」。
 */
watch(data, (value) => {
  if (value && settled.value && value.items.length === 0 && list.value.page > 1) writeQuery({ page: 1 })
}, { immediate: true })

/** 记分牌第三格的筛选摘要，只复述地址栏里已有的条件，每个条件一段。 */
const activeFilters = computed(() => {
  const parts: string[] = []
  if (list.value.keyword) parts.push(`关键词「${list.value.keyword}」`)
  if (list.value.status) parts.push(`状态 ${list.value.status === 'available' ? '可用' : list.value.status === 'maintenance' ? '维修中' : '已报废'}`)
  return parts
})

/** 空库且没有筛选条件：管理员的空状态块里「录入器械」是本页主按钮，筛选条上的降为次按钮。同样只对当前查询的完整结果下结论。 */
const emptyWithoutFilters = computed(() => settled.value && !filtered.value && data.value?.total === 0)

function writeQuery(next: Partial<EquipmentListQuery>): void {
  void router.replace({ query: toLocationQuery({ ...list.value, ...next }) })
}

/** 任何筛选条件变化都回到第一页。 */
function applyFilters(draft: EquipmentFilterDraft): void {
  writeQuery({ keyword: draft.keyword, status: draft.status, page: 1 })
}

function clearFilters(): void {
  writeQuery({ keyword: '', status: undefined, page: 1 })
}

function changePage(page: number): void {
  writeQuery({ page })
}

function changePageSize(pageSize: number): void {
  writeQuery({ pageSize, page: 1 })
}
</script>
