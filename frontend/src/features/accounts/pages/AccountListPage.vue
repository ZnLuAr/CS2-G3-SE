<template>
  <div class="page">
    <!-- 只有替换式错误态才撤掉记分牌；后台刷新失败时表格与分页都保留，记分牌也保留。
         翻页或改条件期间 data 还是上一查询的占位数据，总数不能和新的筛选摘要并排显示，先给骨架条 -->
    <Scoreboard
      v-if="!isError || settled"
      label="账号"
      unit="个"
      :total="settled && data ? data.total : null"
      :page="list.page"
      :page-size="list.pageSize"
      :filters="activeFilters"
    />
    <AccountListFilters
      ref="filtersRef"
      :keyword="list.keyword"
      :is-active="list.isActive"
      :show-clear="filtered"
      :create-primary="!emptyWithoutFilters && !showCreate && !openAccountId"
      @apply="applyFilters"
      @clear="clearFilters"
      @create="toggleCreate"
    />
    <AccountCreatePanel
      v-if="showCreate"
      ref="createPanel"
      @close="closeCreate"
      @go-link="goLinkFromCreate"
    />
    <!-- 按账号编号分键：换账号时是新实例，上一个账号在途的命令、待核实状态与「是否当前登录账号」不会带到新账号的面板上 -->
    <AccountDetailPanel
      v-else-if="openAccountId"
      :key="openAccountId"
      ref="detailPanel"
      :account-id="openAccountId"
      :open-link="openLinkOnOpen"
      @close="closeDetail"
      @refresh-list="refetch()"
    />

    <!-- 面板打开时列表照常显示：新建与详情都在表格上方展开，操作结果直接反映在同一屏。
         首次加载与替换式错误不随面板开关变化，面板和列表状态互不依赖 -->
    <LoadingState v-if="isPending" message="正在加载账号列表…" />
    <!-- 当前查询还没有自己的结果（首次加载、翻页或改条件）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !settled"
      title="账号列表加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 当前查询已有结果，后台刷新失败：保留表格与分页，只在上方补错误与重试入口 -->
      <ErrorState
        v-if="isError"
        title="账号列表刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <!-- 空状态只对当前查询的完整结果下结论；翻页或改条件期间拿到的还是上一页的占位数据 -->
      <EmptyState
        v-if="settled && data.items.length === 0"
        :title="filtered ? '没有找到匹配的账号' : emptyWithoutFilters ? '还没有账号' : '这一页没有账号记录'"
        :message="filtered ? '换个关键字或状态再筛，或清除筛选查看全部。' : emptyWithoutFilters ? '建立第一个账号后，会员、教练和前台就能登录使用。' : '页码超出了范围，正在回到第 1 页。'"
      >
        <template #actions>
          <button v-if="filtered" type="button" class="btn btn-secondary" @click="clearFilters">清除筛选</button>
          <button v-else-if="emptyWithoutFilters" type="button" class="btn" :class="showCreate || openAccountId ? 'btn-secondary' : 'btn-primary'" @click="showCreate = true">新建账号</button>
        </template>
      </EmptyState>
      <template v-else>
        <div class="table-block">
          <!-- 重新请求期间浮在筛选条与表格之间间隙的右侧；放在 .sheet 外面，因为 .sheet 为了圆角裁切溢出 -->
          <span v-if="isFetching" class="updating" role="status">正在更新…</span>
          <div class="sheet">
            <AccountTable ref="tableRef" :rows="data.items" @open="openDetail" />
          </div>
        </div>
        <PaginationBar
          :page="data.page"
          :page-size="data.pageSize"
          :total="data.total"
          noun="个账号"
          :page-size-options="PAGE_SIZES"
          @update:page="changePage"
          @update:page-size="changePageSize"
        />
      </template>
    </template>
  </div>
</template>
<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import EmptyState from '../../../shared/components/EmptyState.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import PaginationBar from '../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../shared/components/Scoreboard.vue'
import { loadFailureMessage } from '../../../shared/api/errors'
import { useAccountApi, type AccountListParams } from '../api'
import {
  PAGE_SIZES, hasListFilters, parseListQuery, toListParams, toLocationQuery,
  type AccountListQuery,
} from '../listQuery'
import type { AccountFilterDraft } from '../components/AccountListFilters.vue'
import AccountListFilters from '../components/AccountListFilters.vue'
import AccountTable from '../components/AccountTable.vue'
import AccountCreatePanel from '../components/AccountCreatePanel.vue'
import AccountDetailPanel from '../components/AccountDetailPanel.vue'

const api = useAccountApi()
const route = useRoute()
const router = useRouter()
// 查询键带上当前账号：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页并清空缓存。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

/** 筛选与分页以地址栏为准，刷新和分享链接都能还原同一页。 */
const list = computed<AccountListQuery>(() => parseListQuery(route.query))
const filtered = computed(() => hasListFilters(list.value))
const params = computed<AccountListParams>(() => toListParams(list.value))
// useQuery 返回的是一组 ref，解构后在模板里直接使用；取消信号交给接口适配，查询键变化时旧请求被中止。
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['accounts', owner, params],
  queryFn: ({ queryKey, signal }) => api.listAccounts(queryKey[2] as AccountListParams, signal),
  placeholderData: keepPreviousData,
})

/** 当前查询已经拿到自己的结果；翻页或改条件期间 data 是上一页的占位数据，不能拿它下「空库」「越界」这类结论。 */
const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)

/**
 * 地址栏里的页码超出范围（收藏的链接在数据变少后打开、手改地址栏）时回到第 1 页，不停在一张空页上。
 * 只 watch data：筛选变化不会触发它，页码从 list 读；只对当前查询的完整结果生效，占位的空结果不算。
 * immediate：面板关闭回到列表时挂载就可能直接命中缓存的空结果，不立即检查一次就一直停在「正在回到第 1 页」。
 */
watch(data, (value) => {
  if (value && settled.value && value.items.length === 0 && list.value.page > 1) writeQuery({ page: 1 })
}, { immediate: true })

/** 记分牌第三格的筛选摘要，只复述地址栏里已有的条件，每个条件一段。 */
const activeFilters = computed(() => {
  const parts: string[] = []
  if (list.value.keyword) parts.push(`关键词「${list.value.keyword}」`)
  if (list.value.isActive !== undefined) parts.push(`状态 ${list.value.isActive ? '启用' : '停用'}`)
  return parts
})

/** 空库且没有筛选条件：空状态里的「新建账号」是本页主按钮，筛选条上的降为次按钮。同样只对当前查询的完整结果下结论。 */
const emptyWithoutFilters = computed(() => settled.value && !filtered.value && data.value?.total === 0)

/** 打开的面板同一时间只有一个：新建面板或详情面板。 */
const showCreate = ref(false)
const openAccountId = ref<string | null>(null)
/** 打开详情面板时是否直接展开关联面板（从创建结果面板的「去关联档案」进来时）。 */
const openLinkOnOpen = ref(false)
/** 打开详情面板的那一行：收起面板后焦点回到这里。 */
const triggerRow = ref<HTMLElement | null>(null)
const detailPanel = ref<InstanceType<typeof AccountDetailPanel> | null>(null)
const createPanel = ref<InstanceType<typeof AccountCreatePanel> | null>(null)
const filtersRef = ref<InstanceType<typeof AccountListFilters> | null>(null)
const tableRef = ref<InstanceType<typeof AccountTable> | null>(null)

/** 面板打开或切换目标后把它滚进视口并把焦点移到面板标题：列表滚动后再点行，面板不再落在视口外。 */
watch([openAccountId, showCreate], () => {
  if (openAccountId.value !== null) detailPanel.value?.focusPanel()
  else if (showCreate.value) createPanel.value?.focusPanel()
}, { flush: 'post' })

function writeQuery(next: Partial<AccountListQuery>): void {
  void router.replace({ query: toLocationQuery({ ...list.value, ...next }) })
}

/** 任何筛选条件变化都回到第一页。 */
function applyFilters(draft: AccountFilterDraft): void {
  writeQuery({ keyword: draft.keyword, isActive: draft.isActive, page: 1 })
}

/** 两个「清除筛选」入口都走这里：筛选条上的按钮已经自己清过草稿，空状态里的按钮没有，所以先把输入框里没提交的关键字清掉。 */
function clearFilters(): void {
  filtersRef.value?.resetDraft()
  writeQuery({ keyword: '', isActive: undefined, page: 1 })
}

function changePage(page: number): void {
  writeQuery({ page })
}

function changePageSize(pageSize: number): void {
  writeQuery({ pageSize, page: 1 })
}

function toggleCreate(): void {
  showCreate.value = !showCreate.value
  if (showCreate.value) {
    openAccountId.value = null
    triggerRow.value = null
  }
}

/** 新建面板的「取消」与结果面板的「完成」：面板里带着焦点的按钮随面板移除，焦点回到筛选条上的「新建账号」。 */
function closeCreate(): void {
  showCreate.value = false
  void nextTick(() => filtersRef.value?.focusCreate())
}

/** 收起面板后焦点回到打开面板的那一行；行已不在文档里（翻页、筛选变化）时回到列表表格，表格也不在（筛选无结果）时回到筛选条的「新建账号」。 */
function returnFocusToRow(): void {
  void nextTick(() => {
    const row = triggerRow.value
    if (row?.isConnected) row.focus()
    else if (tableRef.value) tableRef.value.focusTable()
    else filtersRef.value?.focusCreate()
  })
}

/** 点行打开详情，再点同一行收回；打开新面板时详情关闭（设计 §详情面板）。 */
function openDetail(accountId: string, row: HTMLElement | null): void {
  openLinkOnOpen.value = false
  showCreate.value = false
  triggerRow.value = row
  if (openAccountId.value === accountId) {
    openAccountId.value = null
    returnFocusToRow()
  } else {
    openAccountId.value = accountId
  }
}

function closeDetail(): void {
  openAccountId.value = null
  openLinkOnOpen.value = false
  returnFocusToRow()
}

/** 创建成功面板的「去关联档案」：打开该账号的详情面板并展开关联面板。 */
function goLinkFromCreate(accountId: string): void {
  openLinkOnOpen.value = true
  openAccountId.value = accountId
  showCreate.value = false
  triggerRow.value = null
}
</script>
