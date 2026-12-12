<template>
  <form class="filters" aria-label="统计日期范围" @submit.prevent="submit">
    <div class="field-id">
      <label class="field__label" for="report-from">开始日期</label>
      <input
        id="report-from"
        v-model="from"
        class="input"
        type="date"
        :aria-invalid="fromInvalid || undefined"
        :aria-describedby="fromInvalid ? 'report-from-error' : undefined"
      />
      <p v-if="fromInvalid" id="report-from-error" class="field__error">{{ fromError }}</p>
    </div>
    <div class="field-id">
      <label class="field__label" for="report-to">结束日期</label>
      <input
        id="report-to"
        v-model="to"
        class="input"
        type="date"
        :aria-invalid="toInvalid || undefined"
        :aria-describedby="toInvalid ? 'report-to-error' : undefined"
      />
      <p v-if="toInvalid" id="report-to-error" class="field__error">{{ toError }}</p>
    </div>
    <span class="btns">
      <button v-if="!isDefault" type="button" class="btn btn-quiet" @click="reset">最近 7 天</button>
      <button type="submit" class="btn btn-secondary">应用</button>
    </span>
  </form>
  <p class="footnote">日期范围用于实收汇总、预约与到课统计和教练授课统计；会员与权益统计是当前快照。</p>
</template>
<script setup lang="ts">
import { ref, watch } from 'vue'
import { defaultRange } from '../query'

export interface DateRangeDraft { from: string; to: string }

const props = defineProps<{ from: string; to: string; isDefault: boolean }>()
const emit = defineEmits<{ apply: [draft: DateRangeDraft]; reset: [] }>()

// 草稿不立即生效：点「应用」或回车才提交；props 变化（地址栏被改写）时同步草稿。
const from = ref(props.from)
const to = ref(props.to)
watch(() => [props.from, props.to] as const, ([nextFrom, nextTo]) => {
  from.value = nextFrom
  to.value = nextTo
})

const fromInvalid = ref(false)
const toInvalid = ref(false)
const fromError = ref('')
const toError = ref('')

/** 前端校验不过就不发请求：错误显示在对应字段下。 */
function submit(): void {
  fromInvalid.value = false
  toInvalid.value = false
  let valid = true
  if (!from.value) {
    fromInvalid.value = true
    fromError.value = '请填写开始日期。'
    valid = false
  }
  if (!to.value) {
    toInvalid.value = true
    toError.value = '请填写结束日期。'
    valid = false
  }
  if (valid && from.value > to.value) {
    fromInvalid.value = true
    fromError.value = '开始日期不能晚于结束日期。'
    valid = false
  }
  if (!valid) return
  emit('apply', { from: from.value, to: to.value })
}

/** 回到默认的最近 7 天。 */
function reset(): void {
  const fallback = defaultRange()
  from.value = fallback.from
  to.value = fallback.to
  fromInvalid.value = false
  toInvalid.value = false
  emit('reset')
}
</script>
