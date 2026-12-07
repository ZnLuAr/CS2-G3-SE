<template>
  <section aria-labelledby="report-coaches-title">
    <SectionHead title="教练授课统计" title-id="report-coaches-title">
      <button type="button" class="btn btn-secondary" :disabled="exporting" @click="$emit('export')">
        {{ exporting ? '正在导出…' : '导出教练统计' }}
      </button>
    </SectionHead>
    <!-- 导出反馈条放在触发它的分区内：点「导出教练统计」后不用回页面顶部找提示 -->
    <NoticeBar v-if="notice" :variant="notice.variant" :title="notice.title">
      {{ notice.text }}
    </NoticeBar>
    <LoadingState v-if="isPending" message="正在加载教练授课统计…" />
    <ErrorState
      v-else-if="isError && !settled"
      title="教练授课统计加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <ErrorState
        v-if="isError"
        title="教练授课统计刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <EmptyState
        v-if="settled && data.items.length === 0"
        :title="overRange ? '这一页没有教练统计' : '还没有教练档案'"
        :message="overRange ? '页码超出了范围，正在回到第 1 页。' : '教练建档后，这里会按教练统计完成课次与到课人次。'"
      />
      <template v-else>
        <div class="table-block">
          <span v-if="isFetching" class="updating" role="status">正在更新…</span>
          <div class="sheet">
            <CoachStatsTable :rows="data.items" />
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
import { useReportsApi, type CoachStatsParams } from '../api'
import type { ExportNotice } from '../download'
import { PAGE_SIZES, toCoachParams, type ReportsQuery } from '../query'
import CoachStatsTable from './CoachStatsTable.vue'
import SectionHead from './SectionHead.vue'

const props = defineProps<{ query: ReportsQuery; owner: string; exporting: boolean; notice: ExportNotice | null }>()
const emit = defineEmits<{ 'update-query': [patch: Partial<ReportsQuery>]; export: [] }>()

const api = useReportsApi()
const params = computed<CoachStatsParams>(() => toCoachParams(props.query))
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['reports', props.owner, 'coaches', params],
  queryFn: ({ queryKey, signal }) => api.getCoachStats(queryKey[3] as CoachStatsParams, signal),
  placeholderData: keepPreviousData,
})

const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)
const overRange = computed(() => settled.value && data.value?.items.length === 0 && props.query.coachPage > 1)

watch(data, (value) => {
  if (value && settled.value && value.items.length === 0 && props.query.coachPage > 1) {
    emit('update-query', { coachPage: 1 })
  }
}, { immediate: true })

function changePage(page: number): void {
  emit('update-query', { coachPage: page })
}

function changePageSize(pageSize: number): void {
  // 每页条数两张表共用：改动时两张表的页码都回 1（设计 §5.2.3）。
  emit('update-query', { pageSize, page: 1, coachPage: 1 })
}
</script>
