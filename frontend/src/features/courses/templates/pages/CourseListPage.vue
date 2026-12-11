<template>
  <div class="page">
    <!-- 只有替换式错误态才撤掉记分牌；后台刷新失败时表格与分页都保留，记分牌也保留。
         翻页或改条件期间 data 还是上一查询的占位数据，总数不能和新的筛选摘要并排显示，先给骨架条 -->
    <Scoreboard
      v-if="!isError || settled"
      label="模板"
      unit="个"
      :total="settled && data ? data.total : null"
      :page="list.page"
      :page-size="list.pageSize"
      :filters="activeFilters"
    />
    <CourseListFilters
      ref="filtersEl"
      :keyword="list.keyword"
      :is-active="list.isActive"
      :show-clear="filtered"
      :create-primary="panel === 'none' && !emptyWithoutFilters"
      @apply="applyFilters"
      @clear="clearFilters"
      @create="openCreate"
    />

    <!-- 页内面板：新建与详情同一时刻只开一个；详情面板按编号整建重建，换目标时上一位的提示与待核实状态一起清掉 -->
    <CourseCreatePanel v-if="panel === 'create'" ref="createPanelEl" @close="closeCreate" @created="onCreated" @verify="onVerify" />
    <CourseDetailPanel
      v-else-if="detailId"
      ref="detailPanelEl"
      :key="detailId"
      :course-id="detailId"
      :initial-notice="detailNotice"
      @close="onDetailClosed"
      @refresh-list="refreshList"
    />

    <LoadingState v-if="isPending" message="正在加载课程模板…" />
    <!-- 当前查询还没有自己的结果（首次加载、翻页或改条件）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !settled"
      title="课程模板加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 当前查询已有结果，后台刷新失败：保留表格与分页，只在上方补错误与重试入口 -->
      <ErrorState
        v-if="isError"
        title="课程模板刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <!-- 越界的空页单独一支：回第 1 页的请求在路上时，占位的还是那张越界空页，提示要一直挂着；
           其余空态只对当前查询的完整结果下结论，翻页或改条件期间拿到的占位数据不下结论 -->
      <EmptyState v-if="overflowing" :title="EMPTY_TEXT.overflow.title" :message="EMPTY_TEXT.overflow.message" />
      <EmptyState v-else-if="settled && data.items.length === 0" :title="emptyText.title" :message="emptyText.message">
        <template #actions>
          <button v-if="emptyText === EMPTY_TEXT.filtered" type="button" class="btn btn-secondary" @click="clearFilters">清除筛选</button>
          <button
            v-else-if="emptyText === EMPTY_TEXT.empty"
            type="button"
            class="btn"
            :class="panel === 'none' ? 'btn-primary' : 'btn-secondary'"
            @click="openCreate"
          >新建模板</button>
        </template>
      </EmptyState>
      <template v-else>
        <div class="table-block">
          <!-- 重新请求期间浮在筛选条与表格之间间隙的右侧；放在 .sheet 外面，因为 .sheet 为了圆角裁切溢出 -->
          <span v-if="isFetching" class="updating" role="status">正在更新…</span>
          <div class="sheet">
            <CourseTable ref="tableEl" :rows="data.items" @open="openRow" />
          </div>
        </div>
        <PaginationBar
          :page="data.page"
          :page-size="data.pageSize"
          :total="data.total"
          noun="个模板"
          :page-size-options="PAGE_SIZES"
          @update:page="changePage"
          @update:page-size="changePageSize"
        />
        <p class="footnote">时间按浏览器时区显示。</p>
      </template>
    </template>
  </div>
</template>
<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/vue-query'
import EmptyState from '../../../../shared/components/EmptyState.vue'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import PaginationBar from '../../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../../shared/components/Scoreboard.vue'
import { loadFailureMessage } from '../../../../shared/api/errors'
import { useAppContext } from '../../../../app/context'
import { useCourseApi, type CourseView } from '../api'
import { PAGE_SIZES, hasListFilters, parseListQuery, toListParams, toLocationQuery } from '../listQuery'
import CourseCreatePanel from '../components/CourseCreatePanel.vue'
import CourseDetailPanel from '../components/CourseDetailPanel.vue'
import CourseListFilters from '../components/CourseListFilters.vue'
import type { CourseFilterDraft } from '../components/CourseListFilters.vue'
import CourseTable from '../components/CourseTable.vue'

/** 页级状态：无面板、新建面板、详情面板三种；courseId 是详情面板的目标模板。 */
type Panel = 'none' | 'create' | 'detail'

/** 三种空状态共用一个 EmptyState，标题与说明成对切换；越界的「正在回到第 1 页」只停留到地址栏改写完成。 */
const EMPTY_TEXT = {
  empty: { title: '还没有课程模板', message: '建立第一个模板后，排课时就能按模板带入默认时长。' },
  filtered: { title: '没有找到匹配的课程模板', message: '换个名称或状态再查，或清除筛选查看全部。' },
  overflow: { title: '这一页没有课程模板记录', message: '页码超出了范围，正在回到第 1 页。' },
} as const

const api = useCourseApi()
const queryClient = useQueryClient()
const route = useRoute()
const router = useRouter()
const { auth, fatalMessage } = useAppContext()
// 查询键带上当前账号：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页并清空缓存。
const owner = auth.actor?.accountId ?? 'anonymous'

const panel = ref<Panel>('none')
const courseId = ref<string | null>(null)
/** 创建成功转入详情面板时给它的一条成功提示（标题「模板已创建」）；点行进入的详情没有提示。 */
const detailNotice = ref<{ title: string; message: string } | null>(null)

const detailId = computed(() => (panel.value === 'detail' ? courseId.value : null))

const createPanelEl = ref<InstanceType<typeof CourseCreatePanel> | null>(null)
const detailPanelEl = ref<InstanceType<typeof CourseDetailPanel> | null>(null)
const tableEl = ref<InstanceType<typeof CourseTable> | null>(null)
const filtersEl = ref<InstanceType<typeof CourseListFilters> | null>(null)

/** 筛选与分页以地址栏为准，刷新和分享链接都能还原同一页。 */
const list = computed(() => parseListQuery(route.query))
const filtered = computed(() => hasListFilters(list.value))
const params = computed(() => toListParams(list.value))
// useQuery 返回的是一组 ref，解构后在模板里直接使用；取消信号交给接口适配，查询键变化时旧请求被中止。
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: computed(() => ['courses', owner, params.value]),
  queryFn: ({ queryKey, signal }) => api.listCourses(queryKey[2] as Parameters<typeof api.listCourses>[0], signal),
  placeholderData: keepPreviousData,
})

/** 当前查询已经拿到自己的结果；翻页或改条件期间 data 是上一页的占位数据，不能拿它下「空库」「越界」这类结论。 */
const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)

/**
 * 地址栏里的页码超出范围（收藏的链接在数据变少后打开、手改地址栏）时回到第 1 页，不停在一张空页上。
 * 只 watch data：筛选变化不会触发它，页码从 list 读；只对当前查询的完整结果生效，占位的空结果不算。
 * immediate：挂载时就可能直接命中缓存的空结果，之后的数据引用不变，不立即检查一次就一直停在「正在回到第 1 页」。
 */
watch(data, (value) => {
  if (value && settled.value && value.items.length === 0 && list.value.page > 1) writeQuery({ page: 1 })
}, { immediate: true })

const emptyText = computed(() => {
  if (!data.value) return EMPTY_TEXT.empty
  return filtered.value ? EMPTY_TEXT.filtered : EMPTY_TEXT.empty
})

/**
 * 越界的空页：结果为空、总数说明还有数据、页码超出第 1 页。
 * 回第 1 页的请求完成前，占位数据一直是这张越界空页，提示保持显示。
 */
const overflowing = computed(() => data.value !== undefined
  && data.value.items.length === 0 && data.value.total > 0 && data.value.page > 1)

/** 记分牌第三格的筛选摘要，只复述地址栏里已有的条件，每个条件一段。 */
const activeFilters = computed(() => {
  const parts: string[] = []
  if (list.value.keyword) parts.push(`名称含「${list.value.keyword}」`)
  if (list.value.isActive !== undefined) parts.push(list.value.isActive ? '仅启用' : '仅已归档')
  return parts
})

/** 空库且没有筛选条件：空状态里的「新建模板」是本页主按钮，筛选条上的降为次按钮。同样只对当前查询的完整结果下结论。 */
const emptyWithoutFilters = computed(() => settled.value && !filtered.value && data.value?.total === 0)

function writeQuery(next: { page?: number; pageSize?: number; keyword?: string; isActive?: boolean | undefined }): void {
  void router.replace({ query: toLocationQuery({ ...list.value, ...next }) })
}

/** 任何筛选条件变化都回到第一页；每页条数沿用当前选择。 */
function applyFilters(draft: CourseFilterDraft): void {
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

// ===== 面板切换 =====

async function openCreate(): Promise<void> {
  if (panel.value === 'create') return
  // 详情面板的保存、归档、恢复或核实在途时不切换目标：迟到的结果随面板卸载会丢，与面板内按钮的禁用一致。
  if (detailPanelEl.value?.isBusy) return
  // 详情面板开着时直接换面板：待核实的详情面板收起时让两条缓存失效，再打开时看到的是最新资料。
  dismissDetail()
  panel.value = 'create'
  detailNotice.value = null
  await nextTick()
  createPanelEl.value?.focusPanel()
}

/**
 * 点行打开详情；详情面板在途时不切换，新建面板提交或核实在途时被面板拦下
 * （没有编号且点过「重新确认」的视为已核对，直接放行）。
 */
async function openRow(id: string): Promise<void> {
  if (detailPanelEl.value?.isBusy) return
  if (panel.value === 'create') {
    const allow = await createPanelEl.value?.openRow()
    if (!allow) return
  }
  dismissDetail()
  detailNotice.value = null
  panel.value = 'detail'
  courseId.value = id
  await nextTick()
  detailPanelEl.value?.focusPanel()
}

/** 详情面板自己发起的收起：焦点回到打开前的那一行；行不在当前列表（例如归档后不再匹配筛选）时回落到「新建模板」。 */
function onDetailClosed(): void {
  const opened = courseId.value
  panel.value = 'none'
  courseId.value = null
  detailNotice.value = null
  if (opened) {
    void nextTick(() => {
      if (!tableEl.value?.focusRow(opened)) filtersEl.value?.focusCreate()
    })
  }
}

function closeCreate(): void {
  panel.value = 'none'
  // 被聚焦的「取消」按钮随面板卸载，焦点会掉到页面顶部：交还给筛选条上的「新建模板」（与详情面板收起时 focusRow 同一做法）。
  void nextTick(() => filtersEl.value?.focusCreate())
}

/** 绕过详情面板自身收起动作换面板（点「新建模板」、点另一行）时，让两条缓存失效，再打开时看到的是最新资料。 */
function dismissDetail(): void {
  const opened = detailId.value
  if (opened) {
    void queryClient.invalidateQueries({ queryKey: ['course', owner, opened] })
    refreshList()
  }
}

function refreshList(): void {
  void queryClient.invalidateQueries({ queryKey: ['courses', owner] })
}

// ===== 创建成功的去向 =====

/** 创建成功：模板写进详情缓存、列表缓存失效，关掉新建面板，直接进入这个模板的详情面板。 */
function onCreated(course: CourseView): void {
  queryClient.setQueryData(['course', owner, course.id], course)
  refreshList()
  detailNotice.value = { title: '模板已创建', message: `「${course.name}」已建立，模板编号 ${course.id}。` }
  panel.value = 'detail'
  courseId.value = course.id
  void nextTick(() => detailPanelEl.value?.focusPanel())
}

/** 创建结果待核实时的「重新确认」：地址栏改成按提交名称筛选，页码回第 1 页、状态回「全部」，每页条数不变。 */
function onVerify(name: string): void {
  writeQuery({ keyword: name, isActive: undefined, page: 1 })
}

// ===== 离开拦截 =====

// 新建面板结果待核实时离开本页先弹确认（面板填写中直接放行，与「取消直接关闭」一致）。
// 身份已清空或服务不可用提示已置说明是全局处理器接管后的跳转（401 / 503 exit），守卫只拦用户主动离开，这里直接放行。
onBeforeRouteLeave(() => {
  if (auth.actor === null || fatalMessage.value !== null) return true
  if (panel.value !== 'create') return true
  return createPanelEl.value?.confirmLeave().then(allow => allow !== false) ?? true
})
</script>
