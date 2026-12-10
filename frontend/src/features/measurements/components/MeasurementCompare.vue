<template>
  <section class="sheet compare" aria-label="体测对比">
    <h2 class="section-title">两次体测对比</h2>

    <!-- 选项读取失败且手头没有两条可用的旧选项：给出说明与重试，不显示「记录不足」 -->
    <NoticeBar v-if="optionsFailed" variant="err">
      体测记录读取失败，暂时无法选择要对比的两次记录。
      <template #actions>
        <button type="button" class="btn btn-secondary" @click="optionsQuery.refetch()">重试</button>
      </template>
    </NoticeBar>

    <!-- 记录不足两条：不渲染选择器与结果；选项还没返回时先不显示，避免先闪一下空态 -->
    <EmptyState v-else-if="optionsReady && options.length < 2" title="记录不足，暂时无法对比" message="至少需要两条可见的体测记录才能对比。" />

    <template v-else-if="optionsReady">
      <p v-if="truncated" class="footnote compare-note">教练授权范围内最多显示最近 100 条，这里只列出最近 100 条。</p>
      <div class="compare-selects">
        <label class="field">
          <span class="field__label">较早一次</span>
          <select v-model="beforeId" class="select" aria-label="较早一次">
            <option v-for="option in sortedOptions" :key="`b-${option.id}`" :value="option.id">{{ label(option) }}</option>
          </select>
        </label>
        <label class="field">
          <span class="field__label">较晚一次</span>
          <select v-model="afterId" class="select" aria-label="较晚一次">
            <option v-for="option in sortedOptions" :key="`a-${option.id}`" :value="option.id">{{ label(option) }}</option>
          </select>
        </label>
      </div>

      <NoticeBar v-if="isError" variant="err">{{ failureMessage }}</NoticeBar>
      <template v-if="comparison">
        <div class="board compare-board" aria-label="对比结果">
          <div class="board__cell">
            <span class="board__label">身高差</span>
            <div class="board__row">
              <span class="board__big num">{{ signed(comparison.heightDeltaCm) }}</span>
              <span class="board__unit">cm</span>
            </div>
            <span class="compare-detail num">{{ heightOf(comparison.before) }} → {{ heightOf(comparison.after) }}</span>
          </div>
          <div class="board__cell">
            <span class="board__label">体重差</span>
            <div class="board__row">
              <span class="board__big num">{{ signed(comparison.weightDeltaKg) }}</span>
              <span class="board__unit">kg</span>
            </div>
            <span class="compare-detail num">{{ weightOf(comparison.before) }} → {{ weightOf(comparison.after) }}</span>
          </div>
          <div class="board__cell">
            <span class="board__label">体脂差</span>
            <div class="board__row">
              <span v-if="comparison.bodyFatDeltaPct === null" class="board__big empty-cell">—</span>
              <template v-else>
                <span class="board__big num">{{ signed(comparison.bodyFatDeltaPct) }}</span>
                <span class="board__unit">%</span>
              </template>
            </div>
            <span v-if="comparison.bodyFatDeltaPct === null" class="compare-detail">体脂未测，无法对比</span>
            <span v-else class="compare-detail num">{{ fatOf(comparison.before) }} → {{ fatOf(comparison.after) }}</span>
          </div>
        </div>
      </template>
    </template>
  </section>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import EmptyState from '../../../shared/components/EmptyState.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { ApiError, loadFailureMessage } from '../../../shared/api/errors'
import type { EntityId } from '../../../shared/api/types'
import { formatDateTime } from '../../../shared/format'
import {
  isMeasurementComparison, useMeasurementApi, type MeasurementComparison, type MeasurementView,
} from '../api'

const api = useMeasurementApi()
const props = defineProps<{ memberId: EntityId; owner: string }>()

// 会员编号做成 computed：queryKey 内嵌 ref 才会响应变化，同一路由记录内直跳换会员后按新编号重取。
const memberId = computed(() => props.memberId)

// 选项来自最近 100 条（授权范围内）；选项键与列表页分开，避免互相挤掉缓存。
const optionsQuery = useQuery({
  queryKey: ['measurements', props.owner, 'options', memberId],
  queryFn: ({ queryKey, signal }) =>
    api.listMeasurements({ memberId: queryKey[3] as EntityId, page: 1, pageSize: 100 }, signal),
})

const options = computed<MeasurementView[]>(() => optionsQuery.data.value?.items ?? [])
/** 选项查询失败且手头没有两条可用的旧选项：显示错误说明与重试。 */
const optionsFailed = computed(() => optionsQuery.isError.value && options.value.length < 2)
/** 选项到过一次；之后后台刷新失败时仍可用旧选项。 */
const optionsReady = computed(() => optionsQuery.data.value !== undefined)
const truncated = computed(() => (optionsQuery.data.value?.total ?? 0) > 100)

/** 选项按 (measuredAt, id) 升序排，与 Service 的稳定顺序一致；发参时较小者作 before，后端顺序错误只可能因数据变化出现。 */
const sortedOptions = computed(() =>
  [...options.value].sort((a, b) =>
    a.measuredAt === b.measuredAt ? Number(BigInt(a.id) - BigInt(b.id)) : a.measuredAt < b.measuredAt ? -1 : 1))

const beforeId = ref<EntityId | null>(null)
const afterId = ref<EntityId | null>(null)

function label(record: MeasurementView): string {
  // 与列表表格、详情卡一致按浏览器时区显示，直接截取 UTC 字符串会在跨天时差一天。
  return `${formatDateTime(record.measuredAt)}（编号 ${record.id}）`
}

// 记录达到两条后自动选最早与最晚各一条；用户改动后以用户为准（watch 只在值为空时兜底）。
watch(sortedOptions, items => {
  // 同一路由记录内手改地址栏直跳其他会员（组件不重挂载）时，旧会员的选中编号不在新选项里，清掉后按新记录重新兜底。
  if (beforeId.value !== null && !items.some(item => item.id === beforeId.value)) beforeId.value = null
  if (afterId.value !== null && !items.some(item => item.id === afterId.value)) afterId.value = null
  if (items.length >= 2 && beforeId.value === null && afterId.value === null) {
    beforeId.value = items[0]!.id
    afterId.value = items[items.length - 1]!.id
  }
}, { immediate: true })

/** 对比结果的两个编号：渲染时始终把 (measuredAt, id) 较小者作为 before 发出，用户乱选也自动纠正为从早到晚。 */
const pair = computed<[EntityId, EntityId] | null>(() => {
  const before = beforeId.value
  const after = afterId.value
  if (before === null || after === null || before === after) return null
  const first = sortedOptions.value.find(item => item.id === before)
  const second = sortedOptions.value.find(item => item.id === after)
  // 刚录入的记录还没进选项列表（缓存重取前）时先不算对比；列表重取后这两个编号都在，对比自动出现。
  if (first === undefined || second === undefined) return null
  const firstIsEarlier = first.measuredAt === second.measuredAt
    ? BigInt(first.id) <= BigInt(second.id)
    : first.measuredAt < second.measuredAt
  return firstIsEarlier ? [before, after] : [after, before]
})

const comparisonQuery = useQuery({
  queryKey: ['measurements', props.owner, 'compare', memberId, pair],
  queryFn: ({ queryKey, signal }) => {
    const [before, after] = queryKey[4] as [EntityId, EntityId]
    return api.compare(before, after, signal)
  },
  enabled: computed(() => pair.value !== null),
})

const comparison = computed(() => {
  const value = comparisonQuery.data.value
  return value !== undefined && isMeasurementComparison(value) ? value : null
})
const isError = computed(() => comparisonQuery.isError.value)
const failureMessage = computed(() => {
  const error = comparisonQuery.error.value
  if (error instanceof ApiError && error.status === 404) return '体测记录不存在或不可见。'
  if (error instanceof ApiError) return error.payload.message
  return loadFailureMessage(error)
})

function signed(delta: string): string {
  const numeric = Number(delta)
  if (numeric === 0) return delta
  return numeric > 0 ? `+${delta}` : delta
}

const heightOf = (record: MeasurementView) => `${record.heightCm} cm`
const weightOf = (record: MeasurementView) => `${record.weightKg} kg`
const fatOf = (record: MeasurementView) => (record.bodyFatPct === null ? '未测' : `${record.bodyFatPct} %`)

defineExpose({
  /** 录入成功后的「查看对比」：把这条记录设为对比的较晚一条（早于当前 before 时设为较早一条）。 */
  selectRecord(record: MeasurementView): void {
    const currentBefore = beforeId.value === null
      ? null
      : sortedOptions.value.find(item => item.id === beforeId.value) ?? null
    if (currentBefore === null || currentBefore.measuredAt < record.measuredAt
      || (currentBefore.measuredAt === record.measuredAt && BigInt(currentBefore.id) < BigInt(record.id))) {
      // 新记录不早于当前较早一条：成为较晚一条。
      afterId.value = record.id
    } else {
      // 新记录早于当前较早一条：成为较早一条，原较早一条退到较晚。
      beforeId.value = record.id
      afterId.value = currentBefore.id
    }
  },
})
</script>
