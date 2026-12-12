<template>
  <section aria-labelledby="report-revenue-title">
    <SectionHead title="实收汇总" title-id="report-revenue-title">
      <button type="button" class="btn btn-secondary" :disabled="exporting" @click="$emit('export', 'payments')">
        {{ exporting ? '正在导出…' : '导出收款明细' }}
      </button>
      <button type="button" class="btn btn-secondary" :disabled="exporting" @click="$emit('export', 'revenue')">
        {{ exporting ? '正在导出…' : '导出实收汇总' }}
      </button>
    </SectionHead>
    <!-- 导出反馈条放在触发它的分区内：点「导出收款明细 / 导出实收汇总」后不用回页面顶部找提示 -->
    <NoticeBar v-if="notice" :variant="notice.variant" :title="notice.title">
      {{ notice.text }}
    </NoticeBar>
    <LoadingState v-if="isPending" message="正在加载实收汇总…" />
    <ErrorState
      v-else-if="isError && !settled"
      title="实收汇总加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <ErrorState
        v-if="isError"
        title="实收汇总刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <!-- 空数据保持固定口径：总额 0.00、笔数 0、分类表固定两行，不出空状态块 -->
      <RevenueBoard
        :total="settled ? data.totalAmount : null"
        :count="settled ? data.totalPaymentCount : null"
        :from="from"
        :to="to"
      />
      <div class="table-block">
        <span v-if="isFetching" class="updating" role="status">正在更新…</span>
        <div class="sheet">
          <table class="data data--stats">
            <thead>
              <tr>
                <th scope="col">销售类别</th>
                <th scope="col" class="c-num">笔数</th>
                <th scope="col" class="c-num">金额（元）</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in data.breakdowns" :key="row.saleKind">
                <td class="c-main">{{ SALE_KIND_LABELS[row.saleKind] ?? row.saleKind }}</td>
                <td class="c-stat c-num num" data-label="笔数">{{ formatCount(row.paymentCount) }}</td>
                <td class="c-stat c-num num" data-label="金额（元）">{{ formatAmount(row.totalAmount) }}</td>
              </tr>
            </tbody>
          </table>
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
import { useReportsApi, type ExportKind, type RevenueParams } from '../api'
import { formatAmount, formatCount, SALE_KIND_LABELS } from '../format'
import type { ExportNotice } from '../download'
import RevenueBoard from './RevenueBoard.vue'
import SectionHead from './SectionHead.vue'

const props = defineProps<{ params: RevenueParams; from: string; to: string; owner: string; exporting: boolean; notice: ExportNotice | null }>()
const emit = defineEmits<{ export: [kind: ExportKind] }>()

const api = useReportsApi()
// queryKey 里放 computed 引用而不是 props.params 的快照：vue-query 解包 ref 时才建立响应依赖，日期范围变化能触发重新请求。
const params = computed<RevenueParams>(() => props.params)
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['reports', props.owner, 'revenue', params],
  queryFn: ({ queryKey, signal }) => api.getRevenue(queryKey[3] as RevenueParams, signal),
  placeholderData: keepPreviousData,
})

const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)
</script>
