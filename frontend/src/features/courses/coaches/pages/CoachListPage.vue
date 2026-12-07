<template>
  <div class="page">
    <!-- 只有替换式错误态才撤掉记分牌；后台刷新失败时表格与分页都保留，记分牌也保留。
         翻页或改条件期间 data 还是上一查询的占位数据，总数不能和新的筛选摘要并排显示，先给骨架条 -->
    <Scoreboard
      v-if="!isError || settled"
      label="教练"
      unit="位"
      :total="settled && data ? data.total : null"
      :page="list.page"
      :page-size="list.pageSize"
      :filters="activeFilters"
    />
    <CoachListFilters
      ref="filters"
      :keyword="list.keyword"
      :is-active="list.isActive"
      :show-clear="filtered"
      :create-primary="createPrimary"
      :create-expanded="showCreate"
      @apply="applyFilters"
      @clear="clearFilters"
      @create="toggleCreate"
    />
    <!-- 面板区在列表区上方（合同：在表格上方展开详情面板）：列表滚到一半再点靠下的行，面板也不会落到视口外。
         新建与详情同一时刻只开一个：两个面板的标题都是 sr-only 标题，叠开会读乱 -->
    <CoachCreatePanel
      v-if="showCreate"
      ref="createPanel"
      @close="closeCreate"
      @created="openCreated"
      @verify="searchForVerify"
    />
    <CoachDetailPanel
      v-else-if="openCoachId"
      ref="detailPanel"
      :coach-id="openCoachId"
      :initial-notice="createdNotice"
      @close="closeDetail"
    />
    <LoadingState v-if="isPending" message="正在加载教练列表…" />
    <!-- 当前查询还没有自己的结果（首次加载、翻页或改条件）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !settled"
      title="教练列表加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 当前查询已有结果，后台刷新失败：保留表格与分页，只在上方补错误与重试入口 -->
      <ErrorState
        v-if="isError"
        title="教练列表刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <!-- 空状态只对当前查询的完整结果下结论；翻页或改条件期间拿到的还是上一页的占位数据 -->
      <EmptyState
        v-if="settled && data.items.length === 0"
        :title="filtered ? '没有找到符合条件的教练' : emptyWithoutFilters ? '还没有教练档案' : '这一页没有教练记录'"
        :message="filtered ? '换个关键词或状态再查，或清除筛选查看全部。' : emptyWithoutFilters ? '建立教练档案后，就可以给教练排课。' : '页码超出了范围，正在回到第 1 页。'"
      >
        <template #actions>
          <button v-if="filtered" type="button" class="btn btn-secondary" @click="clearFilters">清除筛选</button>
          <button v-else-if="emptyWithoutFilters" type="button" class="btn" :class="emptyCardPrimary ? 'btn-primary' : 'btn-secondary'" @click="toggleCreate">新建教练</button>
        </template>
      </EmptyState>
      <template v-else>
        <div class="table-block">
          <!-- 重新请求期间浮在筛选条与表格之间间隙的右侧；放在 .sheet 外面，因为 .sheet 为了圆角裁切溢出 -->
          <span v-if="isFetching" class="updating" role="status">正在更新…</span>
          <div class="sheet">
            <CoachTable ref="table" :rows="data.items" @open="openFromRow" />
          </div>
        </div>
        <PaginationBar
          :page="data.page"
          :page-size="data.pageSize"
          :total="data.total"
          noun="位教练"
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
import { computed, nextTick, ref, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import EmptyState from '../../../../shared/components/EmptyState.vue'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import PaginationBar from '../../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../../shared/components/Scoreboard.vue'
import { loadFailureMessage } from '../../../../shared/api/errors'
import type { EntityId } from '../../../../shared/api/types'
import type { CoachListParams, CoachView } from '../api'
import { useCoachApi } from '../api'
import {
  PAGE_SIZES, hasListFilters, parseListQuery, toListParams, toLocationQuery,
  type CoachListQuery,
} from '../listQuery'
import type { CoachFilterDraft } from '../components/CoachListFilters.vue'
import CoachListFilters from '../components/CoachListFilters.vue'
import CoachCreatePanel from '../components/CoachCreatePanel.vue'
import CoachDetailPanel from '../components/CoachDetailPanel.vue'
import CoachTable from '../components/CoachTable.vue'

const api = useCoachApi()
const route = useRoute()
const router = useRouter()
// 查询键带上当前账号：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页并清空缓存。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

/** 筛选与分页以地址栏为准，刷新和分享链接都能还原同一页。 */
const list = computed<CoachListQuery>(() => parseListQuery(route.query))
const filtered = computed(() => hasListFilters(list.value))
const params = computed<CoachListParams>(() => toListParams(list.value))
// useQuery 返回的是一组 ref，解构后在模板里直接使用；取消信号交给接口适配，查询键变化时旧请求被中止。
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['coaches', owner, params],
  queryFn: ({ queryKey, signal }) => api.listCoaches(queryKey[2] as CoachListParams, signal),
  placeholderData: keepPreviousData,
})

/** 当前查询已经拿到自己的结果；翻页或改条件期间 data 是上一页的占位数据，不能拿它下「空库」「越界」这类结论。 */
const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)

/**
 * 地址栏里的页码超出范围（收藏的链接在数据变少后打开、手改地址栏）时回到第 1 页，不停在一张空页上。
 * 只 watch data：筛选变化不会触发它，页码从 list 读；只对当前查询的完整结果生效，占位的空结果不算。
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

/** 空库且没有筛选条件：只在这种情况下空状态卡里的「新建教练」是本页主按钮，筛选条上的降为次按钮。 */
const emptyWithoutFilters = computed(() => settled.value && !filtered.value && data.value?.total === 0)
/** 任一面板打开时筛选条与空状态卡里的「新建教练」都降为次按钮，把主按钮让给面板内的动作。 */
const panelOpen = computed(() => showCreate.value || openCoachId.value !== null)
const emptyCardPrimary = computed(() => !panelOpen.value)
const createPrimary = computed(() => !panelOpen.value && !emptyWithoutFilters.value)

function writeQuery(next: Partial<CoachListQuery>): void {
  void router.replace({ query: toLocationQuery({ ...list.value, ...next }) })
}

/** 任何筛选条件变化都回到第一页。 */
function applyFilters(draft: CoachFilterDraft): void {
  writeQuery({ keyword: draft.keyword, isActive: draft.isActive, page: 1 })
}

function clearFilters(): void {
  writeQuery({ keyword: '', isActive: undefined, page: 1 })
}

function changePage(page: number): void {
  writeQuery({ page })
}

function changePageSize(pageSize: number): void {
  writeQuery({ pageSize, page: 1 })
}

// ===== 页内面板：新建与详情互斥 =====

const showCreate = ref(false)
const openCoachId = ref<EntityId | null>(null)
/** 建档成功落地详情时的提示：面板新挂载时读一次；从别的入口打开详情不带提示。 */
const createdNotice = ref<{ variant: 'ok' | 'err'; title: string; message?: string } | null>(null)
/** 打开详情面板的表格行：收起面板后焦点回到它，翻页或筛选后行不在了就退回表格容器。 */
let triggerRow: HTMLTableRowElement | null = null

const createPanel = ref<InstanceType<typeof CoachCreatePanel> | null>(null)
const detailPanel = ref<InstanceType<typeof CoachDetailPanel> | null>(null)
const table = ref<InstanceType<typeof CoachTable> | null>(null)
const filters = ref<InstanceType<typeof CoachListFilters> | null>(null)

/** 新建面板收起后焦点回到筛选条的「新建教练」：面板里的「取消」随面板卸载、焦点会掉到页面顶部，
    这个按钮是真按钮、在 Tab 序里，聚焦它浏览器只做最小滚动，表格的表头不会被吸顶顶栏盖住。 */
function focusCreateButton(): void {
  void nextTick(() => filters.value?.focusCreate())
}

/** 切换新建面板：面板开着时先走它自己的关闭确认（结果待核实且未核对过要确认），管理员选择留下就不动。 */
async function toggleCreate(): Promise<void> {
  if (showCreate.value) {
    const ok = (await createPanel.value?.requestClose()) ?? true
    if (!ok) return
    showCreate.value = false
    focusCreateButton()
    return
  }
  openCoachId.value = null
  showCreate.value = true
}

function closeCreate(): void {
  showCreate.value = false
  focusCreateButton()
}

function openDetail(coachId: EntityId, row: HTMLTableRowElement): void {
  // 再点同一行是收起面板，焦点留在这一行。
  if (openCoachId.value === coachId) {
    openCoachId.value = null
    row.focus()
    return
  }
  if (showCreate.value) {
    // 新建面板在结果待核实且未核对时收起要先确认；确认留在面板就不切换到详情。
    void createPanel.value?.requestClose().then((ok) => {
      if (!ok) return
      showCreate.value = false
      triggerRow = row
      openCoachId.value = coachId
    })
    return
  }
  triggerRow = row
  openCoachId.value = coachId
}

/** 点行打开详情不带建档提示：那是建档成功落地时才有的一次性说明。 */
function openFromRow(coachId: EntityId, row: HTMLTableRowElement): void {
  createdNotice.value = null
  openDetail(coachId, row)
}

/** 建档成功：关新建面板，直接打开这位教练的详情（没有触发行，收起时焦点退回表格容器）。 */
function openCreated(view: CoachView): void {
  showCreate.value = false
  triggerRow = null
  createdNotice.value = {
    variant: 'ok',
    title: '教练已建档',
    message: `${view.name}的档案已建立，教练编号 ${view.id}。教练账号需要在账号管理里关联这份档案。`,
  }
  openCoachId.value = view.id
}

/** 建档待核实的「刷新核对」：地址栏换成提交的姓名、清状态、回第 1 页，列表按新键重新请求。 */
function searchForVerify(name: string): void {
  writeQuery({ keyword: name, isActive: undefined, page: 1 })
}

function closeDetail(): void {
  openCoachId.value = null
  restoreFocus()
}

/** 详情面板收起后焦点回到打开它的表格行；行已经不在文档里（翻页、筛选变化）时退回表格容器。
    只服务详情面板——新建面板没有触发行，收起后由 focusCreateButton 交还给筛选条的「新建教练」。 */
function restoreFocus(): void {
  void nextTick(() => {
    if (triggerRow?.isConnected) {
      triggerRow.focus()
      triggerRow = null
      return
    }
    table.value?.focusTable()
  })
}

// 打开面板（或换目标教练）后把它滚进视口、焦点移进面板；post 让 ref 先挂上。
watch([openCoachId, showCreate], ([coachId, creating]) => {
  if (!coachId && !creating) return
  void nextTick(() => {
    if (creating) createPanel.value?.focusPanel()
    else detailPanel.value?.focusPanel()
  })
}, { flush: 'post' })

// 离开本页前：新建面板在结果待核实且未核对过时先弹确认，管理员选择留下就留在本页。
onBeforeRouteLeave(() => {
  if (!showCreate.value) return true
  return createPanel.value?.confirmLeave() ?? true
})
</script>
