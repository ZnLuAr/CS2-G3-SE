<template>
  <div class="page">
    <!-- 只有替换式错误态才撤掉记分牌；当前查询已有结果后的刷新失败保留表格与分页。翻页或改条件期间先给骨架条 -->
    <Scoreboard
      v-if="!isError || settled"
      label="课次"
      unit="节"
      :total="settled && data ? data.total : null"
      :page="list.page"
      :page-size="list.pageSize"
      :filters="activeFilters"
    />
    <!-- 教练到课记录的可见范围说明：放在记分牌与筛选条之间，与我的课表同一文案位 -->
    <p v-if="mode === 'coach'" class="session-scope">只显示本人授课的课次。</p>
    <AttendanceFilters
      ref="filters"
      :start="list.start"
      :end="list.end"
      :status="list.status"
      :show-clear="filtered"
      @apply="applyFilters"
      @clear="clearFilters"
    />
    <LoadingState v-if="isPending" :message="`正在加载${copy.pageName}…`" />
    <!-- 当前查询还没有自己的结果（首次加载、翻页或改条件）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !settled"
      :title="`${copy.pageName}加载失败`"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 当前查询已有结果，后台刷新失败：保留表格与分页，只在上方补错误与重试入口 -->
      <ErrorState
        v-if="isError"
        :title="`${copy.pageName}刷新失败`"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <!-- 空状态只对当前查询的完整结果下结论；翻页或改条件期间拿到的还是上一页的占位数据 -->
      <EmptyState
        v-if="settled && data.items.length === 0"
        :title="emptyTitle"
        :message="emptyMessage"
      >
        <template #actions>
          <button v-if="filtered" type="button" class="btn btn-secondary" @click="clearAllFilters">清除筛选</button>
        </template>
      </EmptyState>
      <template v-else>
        <div class="table-block">
          <!-- 重新请求期间浮在筛选条与表格之间间隙的右侧 -->
          <span v-if="isFetching" class="updating" role="status">正在更新…</span>
          <div class="sheet">
            <AttendanceSessionTable :rows="data.items" :mode="mode" />
          </div>
        </div>
        <PaginationBar
          :page="data.page"
          :page-size="data.pageSize"
          :total="data.total"
          noun="节课次"
          :page-size-options="PAGE_SIZES"
          @update:page="changePage"
          @update:page-size="changePageSize"
        />
      </template>
    </template>
    <p class="footnote">时间按浏览器时区显示；日期筛选按门店营业时区计算。</p>
  </div>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import EmptyState from '../../../shared/components/EmptyState.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import PaginationBar from '../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../shared/components/Scoreboard.vue'
import { loadFailureMessage } from '../../../shared/api/errors'
import type { Page } from '../../../shared/api/types'
import { invalidCourseSessionResponse, isCourseSessionPage, useCourseSessionApi } from '../../courses/sessions/api'
import type { CourseSessionListParams, CourseSessionView } from '../../courses/sessions/api'
import { SESSION_STATUS_LABELS } from '../../courses/sessions/sessionFormat'
import AttendanceFilters, { type AttendanceFilterDraft } from '../components/AttendanceFilters.vue'
import AttendanceSessionTable from '../components/AttendanceSessionTable.vue'
import {
  DEFAULT_STATUS_VIEW, PAGE_SIZES, hasAttendanceFilters, parseAttendanceListQuery,
  toAttendanceListParams, toAttendanceLocationQuery,
  type AttendanceListQuery,
} from '../listQuery'

/**
 * 到课列表页本体：教练的到课记录与管理员的到课管理共用，模式由装配页传入。
 * 查询复用课表域的 `GET /api/sessions`（键也复用 `courseSessions`，缓存共享）；
 * 与课表页的差异只有默认状态视图（这里是「全部」，课表是「已排课」）和表格的操作列。
 */
const props = defineProps<{ mode: 'coach' | 'admin' }>()

// 筛选条的模板引用：空状态里的「清除筛选」要调用子组件公开的 clear() 重置日期草稿。
const filters = ref<InstanceType<typeof AttendanceFilters> | null>(null)

const api = useCourseSessionApi()
const route = useRoute()
const router = useRouter()
// 查询键带上当前账号：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页并清空缓存。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

const copy = computed(() => props.mode === 'coach'
  ? { pageName: '到课记录' }
  : { pageName: '到课管理' })

/** 筛选与分页从地址栏解析；无效值静默回落，不报错。 */
const list = computed<AttendanceListQuery>(() => parseAttendanceListQuery(route.query))
const filtered = computed(() => hasAttendanceFilters(list.value))
const params = computed<CourseSessionListParams>(() => toAttendanceListParams(list.value))
// useQuery 返回的是一组 ref，解构后在模板里直接使用；取消信号交给接口适配，查询键变化时旧请求被中止。
// 2xx 响应体先过形状校验：不过就按读取失败处理，不渲染残缺内容。返回类型显式标注，避免占位函数混进 data 的推断。
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['courseSessions', owner, params],
  queryFn: async ({ queryKey, signal }): Promise<Page<CourseSessionView>> => {
    const requested = queryKey[2] as CourseSessionListParams
    const page = await api.listSessions(requested, signal)
    if (!isCourseSessionPage(page)) throw invalidCourseSessionResponse()
    return page
  },
  placeholderData: keepPreviousData,
})

/** 当前查询已经拿到自己的结果；翻页或改条件期间 data 是上一页的占位数据，不能拿它下「空」「越界」这类结论。 */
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
  if (list.value.start && list.value.end) parts.push(`${list.value.start} 至 ${list.value.end}`)
  // 状态视图到这里一定不是 all（DEFAULT_STATUS_VIEW 已排除），字面量收窄后才能进标签表。
  const status = list.value.status
  if (status !== DEFAULT_STATUS_VIEW) parts.push(`状态：${SESSION_STATUS_LABELS[status]}`)
  return parts
})

/** 空状态标题：未筛选是「课表里还没有课次」；有日期是「这个日期范围内没有课次」；只按状态筛时按状态命名。 */
const emptyTitle = computed(() => {
  if (list.value.page > 1 && settled.value && data.value?.items.length === 0) return '这一页没有课次记录'
  if (filtered.value) {
    if (list.value.start && list.value.end) return '这个日期范围内没有课次'
    if (list.value.status === 'scheduled') return '没有已排课的课次'
    if (list.value.status === 'completed') return '没有已完成的课次'
    return '没有已取消的课次'
  }
  return '课表里还没有课次'
})

const emptyMessage = computed(() => {
  if (list.value.page > 1 && settled.value && data.value?.items.length === 0) return '页码超出了范围，正在回到第 1 页。'
  return filtered.value ? '换个日期或状态再查，或清除筛选查看全部。' : '有排课时会显示在这里。'
})

function writeQuery(next: Partial<AttendanceListQuery>): void {
  void router.replace({ query: toAttendanceLocationQuery({ ...list.value, ...next }) })
}

/** 日期在点「查询」提交时生效；状态分段点击立即生效；任何变化都回到第 1 页。 */
function applyFilters(draft: AttendanceFilterDraft): void {
  writeQuery({ start: draft.start, end: draft.end, status: draft.status, page: 1 })
}

function clearFilters(): void {
  // 清空日期并把状态视图回到「全部」。
  writeQuery({ start: '', end: '', status: DEFAULT_STATUS_VIEW, page: 1 })
}

/**
 * 空状态里的「清除筛选」：与筛选条自己的清除按钮走同一条路——先清输入框里的日期草稿再清地址栏条件。
 * 已应用的日期本来就是空、只按状态筛选时地址栏没有变化，watch 不会触发，输入框里的未提交草稿要靠显式重置清掉。
 */
function clearAllFilters(): void {
  if (filters.value) filters.value.clear()
  else clearFilters()
}

function changePage(page: number): void {
  writeQuery({ page })
}

function changePageSize(pageSize: number): void {
  writeQuery({ pageSize, page: 1 })
}
</script>
