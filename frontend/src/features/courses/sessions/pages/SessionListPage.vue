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
    <!-- 教练课表的范围说明：页面头部没有现成的说明位，放在记分牌与筛选条之间，不占筛选条宽度 -->
    <p v-if="mode === 'coach'" class="session-scope">只显示本人授课的课次。</p>
    <SessionFilters
      ref="filters"
      :start="list.start"
      :end="list.end"
      :status="list.status"
      :with-status="mode === 'coach'"
      :show-clear="filtered"
      :coach-tag-id="list.coachId"
      :coach-tag-name="coachTagName"
      @apply="applyFilters"
      @clear="clearFilters"
      @remove-coach="removeCoach"
    />
    <LoadingState v-if="isPending" :message="`正在加载${copy.pageName}…`" />
    <!-- 当前查询还没有自己的结果（首次加载、翻页或改条件）就失败：用替换式的错误态。
         TanStack Query 的失败查询不带占位数据，翻页失败与首载失败同样整页替换，与会员列表页一致。 -->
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
            <SessionTable :rows="data.items" :mode="mode" @select-coach="selectCoach" />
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
import { useAppContext } from '../../../../app/context'
import EmptyState from '../../../../shared/components/EmptyState.vue'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import PaginationBar from '../../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../../shared/components/Scoreboard.vue'
import { loadFailureMessage } from '../../../../shared/api/errors'
import { invalidCourseSessionResponse, isCourseSessionPage, useCourseSessionApi } from '../api'
import type { CourseSessionCoach, CourseSessionListParams, CourseSessionView } from '../api'
import type { Page } from '../../../../shared/api/types'
import SessionFilters, { type SessionFilterDraft } from '../components/SessionFilters.vue'
import SessionTable from '../components/SessionTable.vue'
import {
  DEFAULT_STATUS_VIEW, PAGE_SIZES, hasSessionFilters, parseSessionListQuery,
  toSessionListParams, toSessionLocationQuery,
  type SessionListQuery,
} from '../listQuery'
import { SESSION_STATUS_LABELS } from '../sessionFormat'

/**
 * 课表页本体：会员课程安排与教练我的课表共用，模式由装配页传入。
 * 筛选与分页以地址栏为准；刷新和分享链接都能还原同一页。
 */
const props = defineProps<{ mode: 'member' | 'coach' }>()

// 筛选条的模板引用：空状态里的「清除筛选」要调用子组件公开的 clear() 重置日期草稿。
const filters = ref<InstanceType<typeof SessionFilters> | null>(null)

const api = useCourseSessionApi()
const route = useRoute()
const router = useRouter()
// 查询键带上当前账号：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页并清空缓存。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

const copy = computed(() => props.mode === 'coach'
  ? { pageName: '我的课表' }
  : { pageName: '课程安排' })

/** 筛选与分页从地址栏解析；无效值静默回落，不报错。 */
const list = computed<SessionListQuery>(() => parseSessionListQuery(route.query, props.mode))
const filtered = computed(() => hasSessionFilters(list.value, props.mode))
const params = computed<CourseSessionListParams>(() => toSessionListParams(list.value, props.mode))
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
  if (props.mode === 'coach') {
    parts.push(list.value.status === DEFAULT_STATUS_VIEW ? '状态：已排课'
      : list.value.status === 'all' ? '状态：全部'
        : `状态：${SESSION_STATUS_LABELS[list.value.status]}`)
  }
  // 教练名未知（筛选无结果拿不到记录）时写「教练：编号 <编号>」，避免读作「教练：教练 13」。
  if (props.mode === 'member' && list.value.coachId) parts.push(`教练：${coachTagName.value ?? `编号 ${list.value.coachId}`}`)
  return parts
})

/** 教练筛选标签里的教练名称：取当前页第一条记录的教练名，没有记录时为 null（标签写「教练 编号」）。 */
const coachTagName = computed(() => {
  if (!list.value.coachId) return null
  const first = settled.value ? data.value?.items[0] : undefined
  return first ? first.coach.name : null
})

/** 空状态标题：会员未筛选是「现在没有可约的课次」；有日期筛选是「这个日期范围内没有课次」；只有教练条件是「这位教练暂时没有可约的课次」。 */
const emptyTitle = computed(() => {
  if (filtered.value) {
    if (props.mode === 'member' && list.value.coachId && !(list.value.start && list.value.end)) return '这位教练暂时没有可约的课次'
    return '这个日期范围内没有课次'
  }
  if (props.mode === 'coach') {
    if (list.value.status === 'completed') return '没有已完成的课次'
    if (list.value.status === 'cancelled') return '没有已取消的课次'
    if (list.value.status === 'all') return '课表里还没有课次'
    return '现在没有已排课的课次'
  }
  return '现在没有可约的课次'
})

const emptyMessage = computed(() => {
  if (filtered.value) {
    return props.mode === 'coach' ? '换个日期或状态再查，或清除筛选查看全部。' : '换个日期再查，或清除筛选查看全部。'
  }
  if (props.mode === 'coach') {
    if (list.value.status === 'completed') return '完成的课次会显示在这里。'
    if (list.value.status === 'cancelled') return '被取消的课次会显示在这里。'
    if (list.value.status === 'all') return '有排课时会显示在这里。'
    return '有新的排课时会显示在这里。'
  }
  return '暂时没有未开始的课程，稍后再来看看。'
})

function writeQuery(next: Partial<SessionListQuery>): void {
  void router.replace({ query: toSessionLocationQuery({ ...list.value, ...next }, props.mode) })
}

/** 日期在点「查询」提交时生效；状态分段点击立即生效；任何变化都回到第 1 页。 */
function applyFilters(draft: SessionFilterDraft): void {
  writeQuery({ start: draft.start, end: draft.end, status: props.mode === 'coach' ? draft.status : list.value.status, page: 1 })
}

function clearFilters(): void {
  // 清空日期与教练条件；教练页的状态选择不变。
  writeQuery({ start: '', end: '', coachId: '', page: 1 })
}

/**
 * 空状态里的「清除筛选」：与筛选条自己的清除按钮走同一条路——先清输入框里的日期草稿再清地址栏条件。
 * 已应用的日期本来就是空、只按教练筛选时地址栏没有变化，watch 不会触发，输入框里的未提交草稿要靠显式重置清掉。
 */
function clearAllFilters(): void {
  if (filters.value) filters.value.clear()
  else clearFilters()
}

function removeCoach(): void {
  writeQuery({ coachId: '', page: 1 })
}

/** 点教练名把该教练写进地址栏：与日期条件一起生效，页码回到 1。 */
function selectCoach(coach: CourseSessionCoach): void {
  if (props.mode !== 'member') return
  writeQuery({ coachId: coach.id, page: 1 })
}

function changePage(page: number): void {
  writeQuery({ page })
}

function changePageSize(pageSize: number): void {
  writeQuery({ pageSize, page: 1 })
}
</script>
