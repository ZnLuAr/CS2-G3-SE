<template>
  <div class="page">
    <!-- 只有替换式错误态才撤掉记分牌；后台刷新失败时表格与分页都保留。翻页或改条件期间先给骨架条 -->
    <Scoreboard
      v-if="!isError || settled"
      label="课次"
      unit="节"
      :total="settled && data ? data.total : null"
      :page="list.page"
      :page-size="list.pageSize"
      :filters="activeFilters"
    />
    <p class="session-scope">只显示本人授课的课次；候补人数是当前排队中的记录数。</p>
    <SessionFilters
      ref="filters"
      :start="list.start"
      :end="list.end"
      :status="list.status"
      with-status
      :show-clear="filtered"
      @apply="applyFilters"
      @clear="clearFilters"
    />
    <LoadingState v-if="isPending" message="正在加载课次…" />
    <!-- 当前查询还没有自己的结果（首次加载、翻页或改条件）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !settled"
      title="课次加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 当前查询已有结果，后台刷新失败：保留表格与分页，只在上方补错误与重试入口 -->
      <ErrorState
        v-if="isError"
        title="课次刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <!-- 空状态只对当前查询的完整结果下结论；翻页或改条件期间拿到的还是上一页的占位数据 -->
      <EmptyState v-if="settled && data.items.length === 0" :title="emptyTitle" :message="emptyMessage">
        <template #actions>
          <button v-if="filtered" type="button" class="btn btn-secondary" @click="clearAllFilters">清除筛选</button>
        </template>
      </EmptyState>
      <template v-else>
        <div class="table-block">
          <span v-if="isFetching" class="updating" role="status">正在更新…</span>
          <div class="sheet">
            <table class="data session-table waitlist-summary-table">
              <thead>
                <tr>
                  <th class="c-time" scope="col">时间</th>
                  <th class="c-name" scope="col">课程</th>
                  <th class="c-room" scope="col">场地</th>
                  <th class="c-seats" scope="col">名额</th>
                  <th class="c-status" scope="col">状态</th>
                  <th class="c-count" scope="col">候补人数</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(row, index) in data.items" :key="row.id">
                  <td class="c-time">
                    <span class="num">{{ sessionTimeParts(row.startsAt, row.endsAt).date }}</span>
                    <small>{{ sessionTimeParts(row.startsAt, row.endsAt).time }}</small>
                  </td>
                  <td class="c-name">{{ row.courseName }}</td>
                  <td class="c-room" data-label="场地">{{ row.room.name }}</td>
                  <td class="c-seats num" data-label="名额">{{ seatsText(row.occupiedCount, row.capacity) }}</td>
                  <td class="c-status"><SessionStatusBadge :status="row.status" /></td>
                  <td class="c-count" data-label="候补人数">
                    <!-- 人数是辅助信息：单行查询失败（越权课次、课次消失）显示「—」，不阻塞整页 -->
                    <span v-if="summaryOf(index)" class="num">{{ summaryOf(index)?.waitingCount }}</span>
                    <span v-else class="empty-cell">—</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <PaginationBar
          :page="data.page"
          :page-size="data.pageSize"
          :total="data.total"
          noun="节课次"
          :page-size-options="SESSION_PAGE_SIZES"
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
import { keepPreviousData, useQueries, useQuery } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import EmptyState from '../../../../shared/components/EmptyState.vue'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import PaginationBar from '../../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../../shared/components/Scoreboard.vue'
import { loadFailureMessage } from '../../../../shared/api/errors'
import type { Page } from '../../../../shared/api/types'
import { invalidCourseSessionResponse, isCourseSessionPage, useCourseSessionApi } from '../../../courses/sessions/api'
import type { CourseSessionListParams, CourseSessionView } from '../../../courses/sessions/api'
import SessionFilters, { type SessionFilterDraft } from '../../../courses/sessions/components/SessionFilters.vue'
import SessionStatusBadge from '../../../courses/sessions/components/SessionStatusBadge.vue'
import {
  PAGE_SIZES as SESSION_PAGE_SIZES, hasSessionFilters, parseSessionListQuery,
  toSessionListParams, toSessionLocationQuery,
  type SessionListQuery,
} from '../../../courses/sessions/listQuery'
import { SESSION_STATUS_LABELS, seatsText, sessionTimeParts } from '../../../courses/sessions/sessionFormat'
import { isWaitlistSummary, useWaitlistApi, type WaitlistSummaryView } from '../api'

/**
 * 教练的课次候补人数：按日期与状态浏览本人授课的课次（教练课表同款筛选），
 * 每行显示该课次当前排队中的人数。人数按课次逐个查询（人数汇总接口），
 * 教练只见人数，不见队列明细；单行查询失败显示「—」，不阻塞整页。
 * 本页是纯查询页，没有写操作，也没有主按钮。
 */
const sessionApi = useCourseSessionApi()
const api = useWaitlistApi()
const route = useRoute()
const router = useRouter()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页并清空缓存，账号只在 setup 读一次。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

// 筛选条的模板引用：空状态里的「清除筛选」要调用子组件公开的 clear() 重置日期草稿。
const filters = ref<InstanceType<typeof SessionFilters> | null>(null)

/** 筛选与分页从地址栏解析；无效值静默回落。教练角色由服务端强制限定本人课次。 */
const list = computed<SessionListQuery>(() => parseSessionListQuery(route.query, 'coach'))
const filtered = computed(() => hasSessionFilters(list.value, 'coach'))
const params = computed<CourseSessionListParams>(() => toSessionListParams(list.value, 'coach'))
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['courseSessions', owner, params],
  queryFn: async ({ queryKey, signal }): Promise<Page<CourseSessionView>> => {
    const requested = queryKey[2] as CourseSessionListParams
    const page = await sessionApi.listSessions(requested, signal)
    if (!isCourseSessionPage(page)) throw invalidCourseSessionResponse()
    return page
  },
  placeholderData: keepPreviousData,
})

/** 当前查询已经拿到自己的结果；翻页或改条件期间 data 是上一页的占位数据，不能拿它下结论。 */
const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)

/** 地址栏里的页码超出范围时回到第 1 页；只对当前查询的完整结果生效，占位的空结果不算。 */
watch(data, (value) => {
  if (value && settled.value && value.items.length === 0 && list.value.page > 1) writeQuery({ page: 1 })
}, { immediate: true })

/** 当前页每个课次一个人数查询：查询键带当前账号与课次编号，并行 GET，失败的行为显示「—」。
 *  查询列表包成 computed：翻页或改条件后课次数组变化时重新求值，新页的课次各自发起查询。
 *  useQueries 返回的是指向结果数组的只读 ref，脚本里经 .value 取行，模板里自动解包。 */
const summaryQueries = useQueries({
  queries: computed(() => (data.value?.items ?? []).map(session => ({
    queryKey: ['sessionWaitlistSummary', owner, session.id],
    queryFn: ({ signal }: { signal?: AbortSignal }) => api.getWaitlistSummary(session.id, signal).then(
      (view): WaitlistSummaryView | null => (isWaitlistSummary(view) ? view : null),
    ),
    retry: false,
  }))),
})

/** 行内人数：查询成功且形状合法返回汇总，失败或形状不对返回 null（显示「—」）。 */
function summaryOf(index: number): WaitlistSummaryView | null {
  const result = summaryQueries.value[index]
  return result && result.data ? result.data : null
}

/** 记分牌第三格的筛选摘要，只复述地址栏里已有的条件。 */
const activeFilters = computed(() => {
  const parts: string[] = []
  if (list.value.start && list.value.end) parts.push(`${list.value.start} 至 ${list.value.end}`)
  parts.push(list.value.status === 'scheduled' ? '状态：已排课'
    : list.value.status === 'all' ? '状态：全部'
      : `状态：${SESSION_STATUS_LABELS[list.value.status]}`)
  return parts
})

/** 空状态标题：有日期筛选是「这个日期范围内没有课次」；无筛选时按所选状态分支（与教练课表一致）。 */
const emptyTitle = computed(() => {
  if (filtered.value) return '这个日期范围内没有课次'
  if (list.value.status === 'completed') return '没有已完成的课次'
  if (list.value.status === 'cancelled') return '没有已取消的课次'
  if (list.value.status === 'all') return '课表里还没有课次'
  return '现在没有已排课的课次'
})

const emptyMessage = computed(() => {
  if (filtered.value) return '换个日期或状态再查，或清除筛选查看全部。'
  if (list.value.status === 'completed') return '完成的课次会显示在这里。'
  if (list.value.status === 'cancelled') return '被取消的课次会显示在这里。'
  if (list.value.status === 'all') return '有排课时会显示在这里。'
  return '有新的排课时会显示在这里。'
})

function writeQuery(next: Partial<SessionListQuery>): void {
  void router.replace({ query: toSessionLocationQuery({ ...list.value, ...next }, 'coach') })
}

/** 日期在点「查询」提交时生效；状态分段点击立即生效；任何变化都回到第 1 页。 */
function applyFilters(draft: SessionFilterDraft): void {
  writeQuery({ start: draft.start, end: draft.end, status: draft.status, page: 1 })
}

function clearFilters(): void {
  // 清空日期条件；教练页的状态选择不变。
  writeQuery({ start: '', end: '', page: 1 })
}

/** 空状态里的「清除筛选」：与筛选条自己的清除按钮走同一条路——先清输入框里的日期草稿再清地址栏条件。 */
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
