<template>
  <section aria-labelledby="report-sessions-title">
    <SectionHead title="预约与到课统计" title-id="report-sessions-title">
      <button type="button" class="btn btn-secondary" :disabled="exporting" @click="$emit('export')">
        {{ exporting ? '正在导出…' : '导出课次统计' }}
      </button>
    </SectionHead>
    <!-- 导出反馈条放在触发它的分区内：点「导出课次统计」后不用回页面顶部找提示 -->
    <NoticeBar v-if="notice" :variant="notice.variant" :title="notice.title">
      {{ notice.text }}
    </NoticeBar>
    <SessionStatsFilters
      :status="query.status"
      :coach-id="query.coachId"
      :room-id="query.roomId"
      :show-clear="filtered"
      @apply="applyFilters"
      @clear="clearFilters"
    />
    <LoadingState v-if="isPending" message="正在加载预约与到课统计…" />
    <ErrorState
      v-else-if="isError && !settled"
      title="预约与到课统计加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <ErrorState
        v-if="isError"
        title="预约与到课统计刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <EmptyState
        v-if="settled && data.items.length === 0"
        :title="overRange ? '这一页没有课次统计' : '没有符合条件的课次统计'"
        :message="overRange ? '页码超出了范围，正在回到第 1 页。' : '换个日期范围或筛选条件再试。'"
      >
        <template #actions>
          <button v-if="!overRange && filtered" type="button" class="btn btn-secondary" @click="clearFilters">清除筛选</button>
        </template>
      </EmptyState>
      <template v-else>
        <div class="table-block">
          <span v-if="isFetching" class="updating" role="status">正在更新…</span>
          <div class="sheet">
            <SessionStatsTable :rows="data.items" />
          </div>
        </div>
        <PaginationBar
          :page="data.page"
          :page-size="data.pageSize"
          :total="data.total"
          noun="个课次"
          :page-size-options="PAGE_SIZES"
          @update:page="changePage"
          @update:page-size="changePageSize"
        />
        <p class="footnote">到课率只在课次已结束、且没有待签到或已签到的预约时计算（已消课 ÷（已消课 + 缺席））；「—」表示尚不能计算。</p>
      </template>
    </template>
  </section>
</template>
<script setup lang="ts">
import { computed, watch } from 'vue'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import EmptyState from '../../../shared/components/EmptyState.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import PaginationBar from '../../../shared/components/PaginationBar.vue'
import { loadFailureMessage } from '../../../shared/api/errors'
import { useReportsApi, type SessionStatsParams } from '../api'
import type { ExportNotice } from '../download'
import { PAGE_SIZES, hasSessionFilters, toSessionParams, type ReportsQuery } from '../query'
import SectionHead from './SectionHead.vue'
import SessionStatsFilters, { type SessionFilterDraft } from './SessionStatsFilters.vue'
import SessionStatsTable from './SessionStatsTable.vue'

const props = defineProps<{ query: ReportsQuery; owner: string; exporting: boolean; notice: ExportNotice | null }>()
const emit = defineEmits<{ 'update-query': [patch: Partial<ReportsQuery>]; export: [] }>()

const api = useReportsApi()
const params = computed<SessionStatsParams>(() => toSessionParams(props.query))
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['reports', props.owner, 'sessions', params],
  queryFn: ({ queryKey, signal }) => api.getSessionStats(queryKey[3] as SessionStatsParams, signal),
  placeholderData: keepPreviousData,
})

const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)
const filtered = computed(() => hasSessionFilters(props.query))
const overRange = computed(() => settled.value && data.value?.items.length === 0 && props.query.page > 1)

/** 地址栏里的页码超出范围时回到第 1 页，不停在一张空页上。 */
watch(data, (value) => {
  if (value && settled.value && value.items.length === 0 && props.query.page > 1) {
    emit('update-query', { page: 1 })
  }
}, { immediate: true })

function applyFilters(draft: SessionFilterDraft): void {
  emit('update-query', { status: draft.status, coachId: draft.coachId, roomId: draft.roomId, page: 1 })
}

function clearFilters(): void {
  emit('update-query', { status: undefined, coachId: '', roomId: '', page: 1 })
}

function changePage(page: number): void {
  emit('update-query', { page })
}

function changePageSize(pageSize: number): void {
  // 每页条数两张表共用：改动时两张表的页码都回 1（设计 §5.2.3）。
  emit('update-query', { pageSize, page: 1, coachPage: 1 })
}
</script>
