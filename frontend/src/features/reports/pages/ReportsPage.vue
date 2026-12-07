<template>
  <div class="page page--reports">
    <DateRangeForm
      :from="list.from"
      :to="list.to"
      :is-default="isDefault"
      @apply="applyRange"
      @reset="resetRange"
    />
    <!-- 导出中（info）与导出结果（ok | warn | err）共用一条提示，按 kind 显示在触发它的那个分区内；下一次点击导出时清空 -->
    <RevenueSection
      :params="revenueParams"
      :from="list.from"
      :to="list.to"
      :owner="owner"
      :exporting="exporting !== null"
      :notice="revenueNotice"
      @export="exportCsv"
    />
    <EntitlementsSection
      :owner="owner"
      :exporting="exporting !== null"
      :notice="entitlementsNotice"
      @export="exportCsv('memberships')"
    />
    <SessionStatsSection
      :query="list"
      :owner="owner"
      :exporting="exporting !== null"
      :notice="sessionsNotice"
      @update-query="patchQuery"
      @export="exportCsv('sessions')"
    />
    <CoachStatsSection
      :query="list"
      :owner="owner"
      :exporting="exporting !== null"
      :notice="coachesNotice"
      @update-query="patchQuery"
      @export="exportCsv('coaches')"
    />
    <p class="footnote">时间按浏览器时区显示。统计日期按门店营业时区计算。</p>
  </div>
</template>
<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAppContext } from '../../../app/context'
import { ApiError } from '../../../shared/api/errors'
import DateRangeForm, { type DateRangeDraft } from '../components/DateRangeForm.vue'
import CoachStatsSection from '../components/CoachStatsSection.vue'
import EntitlementsSection from '../components/EntitlementsSection.vue'
import RevenueSection from '../components/RevenueSection.vue'
import SessionStatsSection from '../components/SessionStatsSection.vue'
import { EXPORT_LABELS, FALLBACK_FILENAMES, exportFailureMessage, saveBlob, type ExportNotice } from '../download'
import { useReportsApi, type ExportKind, type ExportParams } from '../api'
import {
  isDefaultRange, parseReportsQuery, toLocationQuery, toRevenueParams, toWindowParams, type ReportsQuery,
} from '../query'

const api = useReportsApi()
const route = useRoute()
const router = useRouter()
// 查询键带上当前账号：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页并清空缓存。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

/** 筛选与分页以地址栏为准，刷新和分享链接都能还原同一页。 */
const list = computed<ReportsQuery>(() => parseReportsQuery(route.query))
const isDefault = computed(() => isDefaultRange(list.value))
const revenueParams = computed(() => toRevenueParams(list.value))

/**
 * 写地址栏由各分区 emit 的补丁统一处理。两张分页表可能在同一次数据更新里各自要求回到第 1 页，
 * 两次 replace 排队执行：后一次补丁在前一次导航完成后才读地址栏，不会把先写回的值又覆盖掉。
 */
let writeQueue: Promise<void> = Promise.resolve()

function patchQuery(patch: Partial<ReportsQuery>): void {
  writeQueue = writeQueue.then(async () => {
    await router.replace({ query: toLocationQuery({ ...list.value, ...patch }) })
  })
}

function applyRange(draft: DateRangeDraft): void {
  patchQuery({ from: draft.from, to: draft.to, page: 1, coachPage: 1 })
}

function resetRange(): void {
  // 空字符串在 parseReportsQuery 里非法，整体回落默认范围；页码一并回 1。
  patchQuery({ from: '', to: '', page: 1, coachPage: 1 })
}

/** 一次只导出一个：五个按钮全部禁用，反馈条在下一次点击时清空。 */
const exporting = ref<ExportKind | null>(null)

const notice = ref<ExportNotice | null>(null)

// 同一时刻只有一条提示：按 kind 挑出该显示它的分区，其余分区拿到 null。
const revenueNotice = computed(() =>
  notice.value !== null && (notice.value.kind === 'payments' || notice.value.kind === 'revenue') ? notice.value : null)
const entitlementsNotice = computed(() => (notice.value?.kind === 'memberships' ? notice.value : null))
const sessionsNotice = computed(() => (notice.value?.kind === 'sessions' ? notice.value : null))
const coachesNotice = computed(() => (notice.value?.kind === 'coaches' ? notice.value : null))

/** 导出参数取点击时的地址栏状态：请求按点击那一刻的筛选发出，导出中途改筛选不影响它。 */
function exportParams(kind: ExportKind, query: ReportsQuery): ExportParams {
  const window = toWindowParams(query.from, query.to)
  if (kind === 'payments' || kind === 'revenue' || kind === 'coaches') return window
  if (kind === 'memberships') return {}
  return {
    ...window,
    coachId: query.coachId || undefined,
    roomId: query.roomId || undefined,
    status: query.status,
  }
}

async function exportCsv(kind: ExportKind): Promise<void> {
  if (exporting.value !== null) return
  exporting.value = kind
  notice.value = { kind, variant: 'info', text: `正在导出${EXPORT_LABELS[kind]}，请稍候…` }
  // 筛选与文案范围取点击时的地址栏状态：导出中途改筛选不影响已发出的请求与结果文案。
  const clickedQuery = list.value
  try {
    const result = await api.exportCsv(kind, exportParams(kind, clickedQuery))
    if (result.blob.size === 0) {
      notice.value = { kind, variant: 'err', title: `导出${EXPORT_LABELS[kind]}失败`, text: '下载失败：收到的文件是空的，请重试。' }
      return
    }
    const filename = result.filename ?? FALLBACK_FILENAMES[kind]
    saveBlob(result.blob, filename)
    notice.value = {
      kind,
      variant: 'ok',
      text: `已导出${kind === 'memberships' ? '当前快照的' : `${clickedQuery.from} 至 ${clickedQuery.to} 的`}${EXPORT_LABELS[kind]}，文件 ${filename}。`,
    }
  } catch (error) {
    // 超出导出行数上限这类 422 是可以由用户缩小范围解决的，用 warn；其余失败用 err。失败提示带标题写明是哪一种导出失败。
    const status = error instanceof ApiError ? error.status : null
    notice.value = { kind, variant: status === 422 ? 'warn' : 'err', title: `导出${EXPORT_LABELS[kind]}失败`, text: exportFailureMessage(error) }
  } finally {
    exporting.value = null
  }
}
</script>
