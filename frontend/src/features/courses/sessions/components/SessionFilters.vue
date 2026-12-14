<template>
  <form class="filters session-filters" :aria-label="withStatus ? '筛选我的课表' : '筛选课程安排'" @submit.prevent="submit">
    <div class="field">
      <label class="field__label" for="session-filter-start">开始日期</label>
      <input
        id="session-filter-start"
        v-model="draftStart"
        class="input"
        type="date"
        :aria-invalid="dateError ? true : undefined"
        :aria-describedby="dateError ? 'session-filter-date-error' : undefined"
      />
    </div>
    <div class="field">
      <label class="field__label" for="session-filter-end">结束日期</label>
      <input
        id="session-filter-end"
        v-model="draftEnd"
        class="input"
        type="date"
        :aria-invalid="dateError ? true : undefined"
        :aria-describedby="dateError ? 'session-filter-date-error' : undefined"
      />
    </div>
    <div v-if="withStatus" class="seg" role="group" aria-label="课次状态">
      <button
        v-for="option in STATUS_OPTIONS"
        :key="option.value"
        type="button"
        :aria-pressed="status === option.value"
        @click="select(option.value)"
      >{{ option.label }}</button>
    </div>
    <!-- 教练筛选生效时显示可移除的筛选标签；移除后教练条件清掉、日期条件不变 -->
    <span v-if="coachTagId" class="session-coach-tag">
      <template v-if="coachTagName">教练：{{ coachTagName }}</template>
      <template v-else>教练 <span class="num">{{ coachTagId }}</span></template>
      <button type="button" class="session-coach-tag__remove" aria-label="移除教练筛选" @click="removeCoach">×</button>
    </span>
    <span class="btns">
      <button v-if="showClear" type="button" class="btn btn-quiet" @click="clear">清除筛选</button>
      <button type="submit" class="btn btn-secondary">查询</button>
    </span>
    <p v-if="dateError === 'missing'" id="session-filter-date-error" class="field__error" role="alert">请同时填写开始日期和结束日期。</p>
    <p v-else-if="dateError === 'order'" id="session-filter-date-error" class="field__error" role="alert">结束日期不能早于开始日期。</p>
    <p v-else-if="dateError === 'maxDay'" id="session-filter-date-error" class="field__error" role="alert">起止日期不能都是 9999-12-31，请选更早的日期。</p>
  </form>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { isCalendarDate } from '../listQuery'

export interface SessionFilterDraft {
  start: string
  end: string
  status: 'all' | 'scheduled' | 'completed' | 'cancelled'
}

const STATUS_OPTIONS: ReadonlyArray<{ value: 'all' | 'scheduled' | 'completed' | 'cancelled'; label: string }> = [
  { value: 'all', label: '全部' },
  { value: 'scheduled', label: '已排课' },
  { value: 'completed', label: '已完成' },
  { value: 'cancelled', label: '已取消' },
]

/**
 * 课表筛选条：日期在点「查询」或回车提交时生效，状态分段点击立即生效。
 * 输入校验不通过时不发请求，输入全部留在筛选条里；不直接改地址栏。
 */
const props = withDefaults(defineProps<{
  start?: string
  end?: string
  status?: 'all' | 'scheduled' | 'completed' | 'cancelled'
  withStatus?: boolean
  showClear: boolean
  /** 教练筛选生效时的教练编号；空串表示没有教练筛选。 */
  coachTagId?: string
  /** 教练名称：取当前页第一条记录的教练名；没有记录时为 null，标签写「教练 编号」。 */
  coachTagName?: string | null
}>(), { start: '', end: '', status: 'scheduled', withStatus: false, coachTagId: '', coachTagName: null })
const emit = defineEmits<{ apply: [draft: SessionFilterDraft]; clear: []; removeCoach: [] }>()

const draftStart = ref(props.start)
const draftEnd = ref(props.end)

// 地址栏变化（前进后退、清除筛选）时同步到输入框。
watch(() => [props.start, props.end], ([nextStart, nextEnd]) => {
  draftStart.value = nextStart
  draftEnd.value = nextEnd
})

// 用户改动日期后对应的错误说明消失。
// 起止都是最大日期 9999-12-31 时窗口发不出去（结束日期无法再加一天，接口只接受 start < end），按校验错误处理。
const dateError = computed((): 'missing' | 'order' | 'maxDay' | null => {
  if (draftStart.value === '' && draftEnd.value === '') return null
  if (draftStart.value === '' || draftEnd.value === '') return 'missing'
  if (!isCalendarDate(draftStart.value) || !isCalendarDate(draftEnd.value)) return null
  if (draftStart.value > draftEnd.value) return 'order'
  if (draftStart.value === '9999-12-31' && draftEnd.value === '9999-12-31') return 'maxDay'
  return null
})

function submit(): void {
  if (dateError.value !== null) return
  emit('apply', { start: draftStart.value, end: draftEnd.value, status: props.status })
}

function select(value: 'all' | 'scheduled' | 'completed' | 'cancelled'): void {
  if (dateError.value !== null) return
  emit('apply', { start: draftStart.value, end: draftEnd.value, status: value })
}

/** 点标签上的移除按钮：只清教练条件，日期条件保持不变。 */
function removeCoach(): void {
  emit('removeCoach')
}

/** 清除筛选前先清掉输入框里的草稿：只清日期时地址栏变化后的 watch 会同步，但输入框里的未提交值要一并清掉。
 *  公开给页面：空状态里的「清除筛选」也要走这里，地址栏的日期本来是空时 watch 不触发，草稿只有这里能清。 */
function clear(): void {
  draftStart.value = ''
  draftEnd.value = ''
  emit('clear')
}

defineExpose({ clear })
</script>
