<template>
  <form class="filters entitlement-filters form" :aria-label="`筛选${noun}`" @submit.prevent="submit">
    <div v-if="withKind" class="seg entitlement-filters__seg" role="group" aria-label="卡种类">
      <button
        v-for="option in KIND_OPTIONS"
        :key="option.value"
        type="button"
        :aria-pressed="kind === option.value"
        @click="selectKind(option.value)"
      >{{ option.label }}</button>
    </div>
    <div class="seg entitlement-filters__seg" role="group" aria-label="状态">
      <button
        v-for="option in STATUS_OPTIONS"
        :key="option.value"
        type="button"
        :aria-pressed="status === option.value"
        @click="selectStatus(option.value)"
      >{{ option.label }}</button>
    </div>
    <div v-if="withOriginKind" class="seg entitlement-filters__seg" role="group" aria-label="来源">
      <button
        v-for="option in ORIGIN_OPTIONS"
        :key="option.value"
        type="button"
        :aria-pressed="originKind === option.value"
        @click="selectOrigin(option.value)"
      >{{ option.label }}</button>
    </div>
    <div class="field">
      <label class="field__label" for="entitlement-filter-valid-on">生效日期</label>
      <input id="entitlement-filter-valid-on" v-model="draftValidOn" class="input" type="date" />
    </div>
    <div class="field">
      <label class="field__label" for="entitlement-filter-expires-before">到期早于</label>
      <input id="entitlement-filter-expires-before" v-model="draftExpiresBefore" class="input" type="date" />
    </div>
    <p v-if="dateError" class="field__error" role="alert">请填写真实公历日期，或清空该条件。</p>
    <span class="btns">
      <button v-if="showClear" type="button" class="btn btn-quiet" @click="clear">清除筛选</button>
      <button type="submit" class="btn btn-primary">查询</button>
    </span>
  </form>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { isCalendarDate } from '../listQuery'
import type { GymCardKindView, OriginKindView, StatusView } from '../listQuery'

export interface EntitlementFilterDraft {
  kind: GymCardKindView
  status: StatusView
  originKind: OriginKindView
  validOn: string
  expiresBefore: string
}

const KIND_OPTIONS: ReadonlyArray<{ value: GymCardKindView; label: string }> = [
  { value: 'all', label: '全部种类' },
  { value: 'duration', label: '期限卡' },
  { value: 'visit', label: '次卡' },
]
const STATUS_OPTIONS: ReadonlyArray<{ value: StatusView; label: string }> = [
  { value: 'all', label: '全部状态' },
  { value: 'active', label: '生效中' },
  { value: 'void', label: '已作废' },
]
const ORIGIN_OPTIONS: ReadonlyArray<{ value: OriginKindView; label: string }> = [
  { value: 'all', label: '全部来源' },
  { value: 'purchase', label: '购买' },
  { value: 'gift', label: '赠送' },
]

/**
 * 权益筛选面板，健身卡与课包两个列表复用：种类与来源只有卡用（`withKind` / `withOriginKind`）。
 * 分段条件点击立即生效；日期在点「查询」或回车提交时生效。地址栏里带不进 date 输入框的
 * 无效日期在解析处已回落，这里只拦输入框里的草稿：不是真实公历日期时不发请求。
 */
const props = withDefaults(defineProps<{
  /** 页面名词，用于无障碍标签（如「筛选我的健身卡」）。 */
  noun: string
  kind?: GymCardKindView
  status?: StatusView
  originKind?: OriginKindView
  validOn?: string
  expiresBefore?: string
  withKind?: boolean
  withOriginKind?: boolean
  showClear: boolean
}>(), { kind: 'all', status: 'all', originKind: 'all', validOn: '', expiresBefore: '', withKind: false, withOriginKind: false })
const emit = defineEmits<{ apply: [draft: EntitlementFilterDraft]; clear: [] }>()

const draftValidOn = ref(props.validOn)
const draftExpiresBefore = ref(props.expiresBefore)

// 地址栏变化（前进后退、清除筛选）时同步到输入框。
watch(() => [props.validOn, props.expiresBefore], ([nextValidOn, nextExpiresBefore]) => {
  draftValidOn.value = nextValidOn
  draftExpiresBefore.value = nextExpiresBefore
})

/** 两个日期条件各自独立（不是窗口），只要求填了的是真实公历日期。 */
const dateError = computed(() => {
  if (draftValidOn.value !== '' && !isCalendarDate(draftValidOn.value)) return true
  if (draftExpiresBefore.value !== '' && !isCalendarDate(draftExpiresBefore.value)) return true
  return false
})

function submit(): void {
  if (dateError.value) return
  emit('apply', {
    kind: props.kind, status: props.status, originKind: props.originKind,
    validOn: draftValidOn.value, expiresBefore: draftExpiresBefore.value,
  })
}

function selectKind(value: GymCardKindView): void {
  if (dateError.value) return
  emit('apply', { kind: value, status: props.status, originKind: props.originKind, validOn: draftValidOn.value, expiresBefore: draftExpiresBefore.value })
}

function selectStatus(value: StatusView): void {
  if (dateError.value) return
  emit('apply', { kind: props.kind, status: value, originKind: props.originKind, validOn: draftValidOn.value, expiresBefore: draftExpiresBefore.value })
}

function selectOrigin(value: OriginKindView): void {
  if (dateError.value) return
  emit('apply', { kind: props.kind, status: props.status, originKind: value, validOn: draftValidOn.value, expiresBefore: draftExpiresBefore.value })
}

/** 清除筛选先清掉输入框里的日期草稿，再交页面重置地址栏条件。 */
function clear(): void {
  draftValidOn.value = ''
  draftExpiresBefore.value = ''
  emit('clear')
}

defineExpose({ clear })
</script>
