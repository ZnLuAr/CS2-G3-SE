<template>
  <div class="page">
    <!-- 只有替换式错误态才撤掉记分牌；后台刷新失败时表格与分页都保留，记分牌也保留。
         翻页或改条件期间 data 还是上一查询的占位数据，总数不能和新的筛选摘要并排显示，先给骨架条 -->
    <Scoreboard
      v-if="!isError || settled"
      label="场地"
      unit="间"
      :total="settled && data ? data.total : null"
      :page="list.page"
      :page-size="list.pageSize"
      :filters="activeFilters"
    />
    <RoomListFilters
      :keyword="list.keyword"
      :is-active="list.isActive"
      :show-clear="filtered"
      :create-primary="createPrimary"
      :create-expanded="showCreate"
      @apply="applyFilters"
      @clear="clearFilters"
      @create="toggleCreate"
    />
    <!-- 页码越界被守卫改回第 1 页的提示；翻页、改每页条数或改筛选时清除 -->
    <NoticeBar v-if="pageReset" variant="info">这一页没有场地记录，已回到第 1 页。</NoticeBar>
    <!-- 新建与详情同一时刻只开一个：两个面板的标题都是 sr-only 标题，叠开会读乱。面板在筛选条之后、列表之前，与合同一致 -->
    <RoomCreatePanel
      v-if="showCreate"
      ref="createPanel"
      @close="closeCreate"
      @created="openCreated"
      @verify="searchForVerify"
    />
    <RoomDetailPanel
      v-else-if="openRoomId"
      ref="detailPanel"
      :room-id="openRoomId"
      :initial-notice="createdNotice"
      @close="closeDetail"
      @refresh-list="refetch()"
    />
    <LoadingState v-if="isPending" message="正在加载场地列表…" />
    <!-- 当前查询还没有自己的结果（首次加载、翻页或改条件）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !settled"
      title="场地列表加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 当前查询已有结果，后台刷新失败：保留表格与分页，只在上方补错误与重试入口 -->
      <ErrorState
        v-if="isError"
        title="场地列表刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <!-- 空状态只对当前查询的完整结果下结论；翻页或改条件期间拿到的还是上一页的占位数据 -->
      <EmptyState
        v-if="settled && data.items.length === 0"
        :title="filtered ? '没有找到符合条件的场地' : emptyWithoutFilters ? '还没有场地档案' : '这一页没有场地记录'"
        :message="filtered ? '换个关键词或状态再查，或清除筛选查看全部。' : emptyWithoutFilters ? '建立场地档案后，排课时就可以选择它。' : '页码超出了范围，已回到第 1 页。'"
      >
        <template #actions>
          <button v-if="filtered" type="button" class="btn btn-secondary" @click="clearFilters">清除筛选</button>
          <button v-else-if="emptyWithoutFilters" type="button" class="btn" :class="emptyCardPrimary ? 'btn-primary' : 'btn-secondary'" @click="toggleCreate">新建场地</button>
        </template>
      </EmptyState>
      <template v-else>
        <div class="table-block">
          <!-- 重新请求期间浮在筛选条与表格之间间隙的右侧；放在 .sheet 外面，因为 .sheet 为了圆角裁切溢出 -->
          <span v-if="isFetching" class="updating" role="status">正在更新…</span>
          <div class="sheet">
            <RoomTable ref="table" :rows="data.items" :open-id="openRoomId" @open="openFromRow" />
          </div>
        </div>
        <PaginationBar
          :page="data.page"
          :page-size="data.pageSize"
          :total="data.total"
          noun="间场地"
          :page-size-options="PAGE_SIZES"
          @update:page="changePage"
          @update:page-size="changePageSize"
        />
      </template>
    </template>
    <!-- 表格或任一面板渲染时才显示：纯加载与替换式错误态下页面上没有任何时间，这句说明不对应内容 -->
    <p v-if="data || showCreate || openRoomId" class="footnote">时间按浏览器时区显示。</p>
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
import NoticeBar from '../../../../shared/components/NoticeBar.vue'
import PaginationBar from '../../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../../shared/components/Scoreboard.vue'
import { loadFailureMessage } from '../../../../shared/api/errors'
import type { EntityId } from '../../../../shared/api/types'
import type { RoomListParams, RoomView } from '../api'
import { useRoomApi } from '../api'
import {
  PAGE_SIZES, hasListFilters, parseListQuery, toListParams, toLocationQuery,
  type RoomListQuery,
} from '../listQuery'
import type { RoomFilterDraft } from '../components/RoomListFilters.vue'
import RoomListFilters from '../components/RoomListFilters.vue'
import RoomCreatePanel from '../components/RoomCreatePanel.vue'
import RoomDetailPanel from '../components/RoomDetailPanel.vue'
import RoomTable from '../components/RoomTable.vue'

const api = useRoomApi()
const route = useRoute()
const router = useRouter()
// 查询键带上当前账号：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页并清空缓存。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

/** 筛选与分页以地址栏为准，刷新和分享链接都能还原同一页。 */
const list = computed<RoomListQuery>(() => parseListQuery(route.query))
const filtered = computed(() => hasListFilters(list.value))
const params = computed<RoomListParams>(() => toListParams(list.value))
// useQuery 返回的是一组 ref，解构后在模板里直接使用；取消信号交给接口适配，查询键变化时旧请求被中止。
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['rooms', owner, params],
  queryFn: ({ queryKey, signal }) => api.listRooms(queryKey[2] as RoomListParams, signal),
  placeholderData: keepPreviousData,
})

/** 当前查询已经拿到自己的结果；翻页或改条件期间 data 是上一页的占位数据，不能拿它下「空库」「越界」这类结论。 */
const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)

/**
 * 地址栏里的页码超出范围（收藏的链接在数据变少后打开、手改地址栏）时回到第 1 页，不停在一张空页上。
 * 回写页码时置 pageReset，让提示条真的绘制出来（守卫在渲染前跑，不置标记的话空页连同提示都没有机会出现）。
 * 只 watch data：筛选变化不会触发它，页码从 list 读；只对当前查询的完整结果生效，占位的空结果不算。
 */
const pageReset = ref(false)
watch(data, (value) => {
  if (value && settled.value && value.items.length === 0 && list.value.page > 1) {
    pageReset.value = true
    writeQuery({ page: 1 })
  }
}, { immediate: true })

/** 记分牌第三格的筛选摘要，只复述地址栏里已有的条件，每个条件一段。 */
const activeFilters = computed(() => {
  const parts: string[] = []
  if (list.value.keyword) parts.push(`关键词「${list.value.keyword}」`)
  if (list.value.isActive !== undefined) parts.push(`状态 ${list.value.isActive ? '启用' : '停用'}`)
  return parts
})

/** 空库且没有筛选条件：只在这种情况下空状态卡里的「新建场地」是本页主按钮，筛选条上的降为次按钮。 */
const emptyWithoutFilters = computed(() => settled.value && !filtered.value && data.value?.total === 0)
/** 任一面板打开时筛选条与空状态卡里的「新建场地」都降为次按钮，把主按钮让给面板内的动作。 */
const panelOpen = computed(() => showCreate.value || openRoomId.value !== null)
const emptyCardPrimary = computed(() => !panelOpen.value)
const createPrimary = computed(() => !panelOpen.value && !emptyWithoutFilters.value)

function writeQuery(next: Partial<RoomListQuery>): void {
  void router.replace({ query: toLocationQuery({ ...list.value, ...next }) })
}

/** 任何筛选条件变化都回到第一页；越界回写产生的提示随之清除。 */
function applyFilters(draft: RoomFilterDraft): void {
  pageReset.value = false
  writeQuery({ keyword: draft.keyword, isActive: draft.isActive, page: 1 })
}

function clearFilters(): void {
  pageReset.value = false
  writeQuery({ keyword: '', isActive: undefined, page: 1 })
}

function changePage(page: number): void {
  pageReset.value = false
  writeQuery({ page })
}

function changePageSize(pageSize: number): void {
  pageReset.value = false
  writeQuery({ pageSize, page: 1 })
}

// ===== 页内面板：新建与详情互斥 =====

const showCreate = ref(false)
const openRoomId = ref<EntityId | null>(null)
/** 建档成功落地详情时的提示：面板新挂载时读一次；从别的入口打开详情不带提示。 */
const createdNotice = ref<{ variant: 'ok' | 'err'; title: string; message?: string } | null>(null)
/** 打开详情面板的表格行：收起面板后焦点回到它，翻页或筛选后行不在了就退回表格容器。 */
let triggerRow: HTMLTableRowElement | null = null

const createPanel = ref<InstanceType<typeof RoomCreatePanel> | null>(null)
const detailPanel = ref<InstanceType<typeof RoomDetailPanel> | null>(null)
const table = ref<InstanceType<typeof RoomTable> | null>(null)

/** 切换新建面板：面板开着时先走它自己的关闭确认（结果待核实且未核对过要确认），管理员选择留下就不动。 */
async function toggleCreate(): Promise<void> {
  if (showCreate.value) {
    const ok = (await createPanel.value?.requestClose()) ?? true
    if (!ok) return
    showCreate.value = false
    restoreFocus()
    return
  }
  openRoomId.value = null
  showCreate.value = true
}

function closeCreate(): void {
  showCreate.value = false
  restoreFocus()
}

function openDetail(roomId: EntityId, row: HTMLTableRowElement): void {
  // 再点同一行是收起面板，焦点留在这一行。
  if (openRoomId.value === roomId) {
    openRoomId.value = null
    row.focus()
    return
  }
  if (showCreate.value) {
    // 新建面板在结果待核实且未核对时收起要先确认；确认留在面板就不切换到详情。核对过的直接切换。
    if (createPanel.value?.hasVerified()) {
      showCreate.value = false
      triggerRow = row
      openRoomId.value = roomId
      return
    }
    void createPanel.value?.requestClose().then((ok) => {
      if (!ok) return
      showCreate.value = false
      triggerRow = row
      openRoomId.value = roomId
    })
    return
  }
  triggerRow = row
  openRoomId.value = roomId
}

/** 点行打开详情不带建档提示：那是建档成功落地时才有的一次性说明。 */
function openFromRow(roomId: EntityId, row: HTMLTableRowElement): void {
  createdNotice.value = null
  openDetail(roomId, row)
}

/** 建档成功：关新建面板，直接打开这个场地的详情（没有触发行，收起时焦点退回表格容器）。 */
function openCreated(view: RoomView): void {
  showCreate.value = false
  triggerRow = null
  createdNotice.value = {
    variant: 'ok',
    title: '场地已建档',
    message: `「${view.name}」的档案已建立，场地编号 ${view.id}。新场地默认启用。`,
  }
  openRoomId.value = view.id
}

/** 建档待核实的「重新确认」：地址栏换成提交的名称、清状态、回第 1 页，列表按新键重新请求。 */
function searchForVerify(name: string): void {
  pageReset.value = false
  writeQuery({ keyword: name, isActive: undefined, page: 1 })
}

function closeDetail(): void {
  openRoomId.value = null
  restoreFocus()
}

/** 面板收起后焦点回到打开它的表格行；行已经不在文档里（翻页、筛选变化）时退回表格容器。 */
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

// 打开面板（或换目标场地）后把它滚进视口、焦点移进面板；post 让 ref 先挂上。
watch([openRoomId, showCreate], ([roomId, creating]) => {
  if (!roomId && !creating) return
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
