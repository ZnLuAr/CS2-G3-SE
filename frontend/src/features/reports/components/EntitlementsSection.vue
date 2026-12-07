<template>
  <section aria-labelledby="report-entitlements-title">
    <SectionHead title="会员与权益统计" title-id="report-entitlements-title">
      <button type="button" class="btn btn-secondary" :disabled="exporting" @click="$emit('export')">
        {{ exporting ? '正在导出…' : '导出权益统计' }}
      </button>
    </SectionHead>
    <!-- 导出反馈条放在触发它的分区内：点「导出权益统计」后不用回页面顶部找提示 -->
    <NoticeBar v-if="notice" :variant="notice.variant" :title="notice.title">
      {{ notice.text }}
    </NoticeBar>
    <p v-if="data" class="footnote">
      统计时刻 {{ formatDateTime(data.asOf) }}（统计日期 {{ data.businessDate }}）<span v-if="isFetching">，正在更新…</span>
    </p>
    <LoadingState v-if="isPending" message="正在加载会员与权益统计…" />
    <ErrorState
      v-else-if="isError && !settled"
      title="会员与权益统计加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <ErrorState
        v-if="isError"
        title="会员与权益统计刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <!-- 空数据保持固定口径：各指标显示 0，不出空状态块 -->
      <div class="stat-grid">
        <div v-for="group in ENTITLEMENT_GROUPS" :key="group.title" class="sheet stat">
          <h3>{{ group.title }}</h3>
          <dl class="kv">
            <template v-for="entry in group.entries" :key="entry[0]">
              <dt>{{ entry[1] }}</dt>
              <dd class="num">{{ formatCount(data[entry[0]] as number) }}</dd>
            </template>
          </dl>
        </div>
      </div>
    </template>
  </section>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { loadFailureMessage } from '../../../shared/api/errors'
import { formatDateTime } from '../../../shared/format'
import { useReportsApi } from '../api'
import { ENTITLEMENT_GROUPS, formatCount } from '../format'
import type { ExportNotice } from '../download'
import SectionHead from './SectionHead.vue'

/** 会员与权益统计：当前快照，无筛选参数；统计时刻说明数据的新鲜度。 */
const props = defineProps<{ owner: string; exporting: boolean; notice: ExportNotice | null }>()
const emit = defineEmits<{ export: [] }>()

const api = useReportsApi()
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['reports', props.owner, 'entitlements'],
  queryFn: ({ signal }) => api.getMembershipStats(signal),
  placeholderData: keepPreviousData,
})

const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)
</script>
