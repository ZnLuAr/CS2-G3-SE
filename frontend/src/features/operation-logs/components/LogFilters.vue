<template>
  <form class="filters" aria-label="筛选日志" @submit.prevent="submit">
    <label class="field-id">
      <span>开始时间</span>
      <input v-model="startDraft" class="input" type="datetime-local" aria-label="开始时间" @change="clearWindowError" />
    </label>
    <label class="field-id">
      <span>结束时间</span>
      <input v-model="endDraft" class="input" type="datetime-local" aria-label="结束时间" @change="clearWindowError" />
    </label>
    <p v-if="windowError" class="field__error" role="alert">{{ windowError }}</p>
    <label class="field-id">
      <span>级别</span>
      <select class="select" :value="level ?? ''" aria-label="日志级别" @change="applyLevel">
        <option value="">全部</option>
        <option v-for="option in LEVEL_OPTIONS" :key="option" :value="option">{{ option }}</option>
      </select>
    </label>
    <label class="field-id">
      <span>操作</span>
      <select class="select" :value="operation" aria-label="操作名称" @change="applyOperation">
        <option value="">全部</option>
        <option v-for="name in operations" :key="name" :value="name">{{ name }}</option>
      </select>
    </label>
    <div class="field-id">
      <span>操作者编号</span>
      <input
        v-model="actorIdDraft"
        class="input"
        type="text"
        inputmode="numeric"
        aria-label="操作者编号"
        :maxlength="ACTOR_ID_MAX_LENGTH"
        :aria-invalid="actorIdInvalid || undefined"
        :aria-describedby="actorIdInvalid ? 'log-actor-id-error' : undefined"
        @input="onActorIdInput"
      />
      <p v-if="actorIdInvalid" id="log-actor-id-error" class="field__error">操作者编号应是不以 0 开头的正整数。</p>
    </div>
    <div class="field-id">
      <span>请求编号</span>
      <input
        v-model="requestIdDraft"
        class="input"
        type="text"
        aria-label="请求编号"
        :maxlength="REQUEST_ID_MAX_LENGTH"
        :aria-invalid="requestIdInvalid || undefined"
        :aria-describedby="requestIdInvalid ? 'log-request-id-error' : undefined"
      />
      <p v-if="requestIdInvalid" id="log-request-id-error" class="field__error">请求编号应是 UUID 格式。</p>
    </div>
    <span class="btns">
      <button v-if="showClear" type="button" class="btn btn-quiet" @click="clear">清除筛选</button>
      <button type="submit" class="btn btn-secondary">查询</button>
    </span>
  </form>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ACTOR_ID_MAX_LENGTH, REQUEST_ID_MAX_LENGTH, UUID_PATTERN } from '../snapshotQuery'
import type { LogLevel } from '../api'

export interface LogFilterDraft {
  start: string
  end: string
  actorId: string
  requestId: string
}

const LEVEL_OPTIONS: readonly LogLevel[] = ['INFO', 'WARNING', 'ERROR']

/**
 * 日志筛选表单：时间范围与文本编号点「查询」生效，级别与操作下拉 change 即生效。
 * 操作下拉的选项由快照响应的 operations 传入（快照内条目的去重操作名），前端不维护常量表。
 */
const props = defineProps<{
  start: string
  end: string
  level?: LogLevel
  operation: string
  actorId: string
  requestId: string
  operations: readonly string[]
  showClear: boolean
}>()
const emit = defineEmits<{
  apply: [draft: LogFilterDraft]
  /** level 为 undefined 表示「全部」。 */
  select: [change: { level?: LogLevel } | { operation: string }]
  clear: []
}>()

const startDraft = ref(props.start)
const endDraft = ref(props.end)
const actorIdDraft = ref(props.actorId)
const requestIdDraft = ref(props.requestId)
const windowError = ref('')

const actorIdInvalid = computed(() => actorIdDraft.value !== '' && !/^[1-9][0-9]{0,18}$/.test(actorIdDraft.value))
const requestIdInvalid = computed(() => requestIdDraft.value !== '' && !UUID_PATTERN.test(requestIdDraft.value))

// 地址栏变化（前进后退、清除筛选、刷新快照后的回落）时同步到输入框。
watch(() => [props.start, props.end, props.actorId, props.requestId], ([nextStart, nextEnd, nextActorId, nextRequestId]) => {
  startDraft.value = nextStart
  endDraft.value = nextEnd
  actorIdDraft.value = nextActorId
  requestIdDraft.value = nextRequestId
  windowError.value = ''
})

function clearWindowError(): void {
  windowError.value = ''
}

/** 时间窗口成对且 start < end 才提交；不满足时提示且不发请求。 */
function submit(): void {
  if (actorIdInvalid.value || requestIdInvalid.value) return
  const hasStart = startDraft.value !== ''
  const hasEnd = endDraft.value !== ''
  if (hasStart !== hasEnd) {
    windowError.value = '时间范围的开始和结束需要同时填写。'
    return
  }
  if (hasStart && new Date(startDraft.value).getTime() >= new Date(endDraft.value).getTime()) {
    windowError.value = '时间范围的开始必须早于结束。'
    return
  }
  windowError.value = ''
  emit('apply', { start: startDraft.value, end: endDraft.value, actorId: actorIdDraft.value, requestId: requestIdDraft.value })
}

/** 只保留数字；值没变化时也把输入框里的非法字符去掉。 */
function onActorIdInput(event: Event): void {
  const input = event.target as HTMLInputElement
  const next = input.value.replace(/\D/g, '')
  if (input.value !== next) input.value = next
  actorIdDraft.value = next
}

function applyLevel(event: Event): void {
  const value = (event.target as HTMLSelectElement).value
  emit('select', { level: value === '' ? undefined : (value as LogLevel) })
}

function applyOperation(event: Event): void {
  emit('select', { operation: (event.target as HTMLSelectElement).value })
}

/** 清除筛选前先清掉输入框里的草稿：只按级别筛选时地址栏变化不会同步到这几个输入框。 */
function clear(): void {
  startDraft.value = ''
  endDraft.value = ''
  actorIdDraft.value = ''
  requestIdDraft.value = ''
  windowError.value = ''
  emit('clear')
}
</script>
