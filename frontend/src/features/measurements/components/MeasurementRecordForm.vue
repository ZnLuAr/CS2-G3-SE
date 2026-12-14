<template>
  <!-- 空白 / 校验错误 / 待核实三态共用一张表单卡：.form 网格直接铺在 form 上，与会员建档页同一结构 -->
  <form v-if="!saved" class="sheet form" novalidate aria-label="录入体测表单" @submit.prevent="submit">
    <!-- 待核实与校验错误的提示条是网格的前两个子项，排在图例之前 -->
    <NoticeBar v-if="panel" variant="warn" title="保存结果待核实">
      <p v-if="note === 'noRecord'">刚才的提交没有收到明确结果。请先刷新下方列表确认是否已生成记录；确认没有后再重新提交（若已保存成功，重新提交会再生成一条记录）。</p>
      <p v-else-if="note === 'notFound'">刚才的提交没有收到明确结果，也没有查到新记录。可以再查一次；确认没有保存成功后可按原内容重新提交（若已保存成功，重新提交会再生成一条记录）。</p>
      <p v-else-if="note === 'failed'">暂时无法查询，请稍后再试。</p>
    </NoticeBar>
    <NoticeBar v-if="formError" variant="err">{{ formError }}</NoticeBar>

    <p class="form__legend">带 * 的为必填项</p>
    <FormField id="measurement-member" label="会员编号" :hint="panel ? FROZEN_HINT : undefined">
    <template #default="{ id, describedby }">
      <input :id="id" class="input" type="text" name="memberId" :value="memberId" readonly :aria-describedby="describedby" />
    </template>
  </FormField>
  <FormField id="measurement-time" label="测量时间" required :hint="panel ? FROZEN_HINT : '默认当前时刻，不能是未来时间。'" :error="errors.measuredAt">
    <template #default="{ id, invalid, required, describedby }">
      <input
        :id="id"
        v-model="measuredAt"
        class="input"
        type="datetime-local"
        name="measuredAt"
        :readonly="frozen"
        :aria-invalid="invalid"
        :aria-required="required"
        :aria-describedby="describedby"
      />
    </template>
  </FormField>
  <!-- 冻结期间身高 / 体重 / 体脂率的帮助位同样换成冻结提示：数值单位说明此时没有意义 -->
  <FormField id="measurement-height" label="身高" required :hint="panel ? FROZEN_HINT : '单位：厘米，100～250。'" :error="errors.heightCm">
    <template #default="{ id, invalid, required, describedby }">
      <input
        :id="id"
        v-model="heightCm"
        class="input"
        type="text"
        inputmode="decimal"
        name="heightCm"
        autocomplete="off"
        :readonly="frozen"
        :aria-invalid="invalid"
        :aria-required="required"
        :aria-describedby="describedby"
      />
    </template>
  </FormField>
  <FormField id="measurement-weight" label="体重" required :hint="panel ? FROZEN_HINT : '单位：公斤，30～150。'" :error="errors.weightKg">
    <template #default="{ id, invalid, required, describedby }">
      <input
        :id="id"
        v-model="weightKg"
        class="input"
        type="text"
        inputmode="decimal"
        name="weightKg"
        autocomplete="off"
        :readonly="frozen"
        :aria-invalid="invalid"
        :aria-required="required"
        :aria-describedby="describedby"
      />
    </template>
  </FormField>
  <FormField id="measurement-fat" label="体脂率" :hint="panel ? FROZEN_HINT : '单位：%，可留空表示未测。'" :error="errors.bodyFatPct">
    <template #default="{ id, invalid, describedby }">
      <input
        :id="id"
        v-model="bodyFatPct"
        class="input"
        type="text"
        inputmode="decimal"
        name="bodyFatPct"
        autocomplete="off"
        :readonly="frozen"
        :aria-invalid="invalid"
        :aria-describedby="describedby"
      />
    </template>
  </FormField>

  <div class="form__actions">
    <template v-if="panel">
      <button v-if="recordId !== null" type="button" class="btn btn-primary" :disabled="busy" @click="verify(attempt)">
        {{ phase === 'verifying' ? '正在查询…' : '再查一次' }}
      </button>
      <button v-if="recordId === null" type="button" class="btn btn-primary" :disabled="busy" @click="refreshList">刷新列表核对</button>
      <button type="button" class="btn btn-secondary" :disabled="busy" @click="resubmit">重新提交（可能重复）</button>
    </template>
    <template v-else>
      <button type="submit" class="btn btn-primary" :disabled="submitting">{{ submitting ? '正在保存…' : '保存体测记录' }}</button>
    </template>
  </div>
  <p class="footnote">只有当前授课教练可以录入体测；录入成功后记录不可修改。</p>
</form>

<!-- 成功态换成记录卡：提示条、记录卡（含会员编号）与两个动作都是 result-block 网格的子项 -->
<section v-else-if="result" class="sheet result-block" aria-label="录入成功">
  <NoticeBar variant="ok" title="已保存体测记录">{{ successNotice }}</NoticeBar>
  <MeasurementDetail :record="result" :show-member="true" />
  <div class="form__actions">
    <button type="button" class="btn btn-primary" @click="$emit('compare-with', result)">查看对比</button>
    <button type="button" class="btn btn-secondary" @click="reset">再录一次</button>
  </div>
</section>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import FormField from '../../../shared/components/FormField.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { ApiError, invalidFields, isUnknownOutcome } from '../../../shared/api/errors'
import type { EntityId } from '../../../shared/api/types'
import { isMeasurementView, useMeasurementApi, type MeasurementInput, type MeasurementView } from '../api'
import { decimalInRange, normalizeDecimal } from '../listQuery'
import { formatDate } from '../../../shared/format'
import MeasurementDetail from './MeasurementDetail.vue'

const FROZEN_HINT = '核实期间输入不能修改。'

/**
 * 页面阶段：form 填写；submitting 正在发 POST；verifying 正在按记录编号核实；
 * pending 结果仍未知，等用户核实或重试；success 已保存。
 */
type Phase = 'form' | 'submitting' | 'verifying' | 'pending' | 'success'
/** 待核实面板里的说明：noRecord 没有 recordId，靠刷新列表核对；notFound 核实查到未保存；failed 核实本身失败。 */
type Note = 'noRecord' | 'notFound' | 'failed'

const props = defineProps<{ memberId: EntityId }>()
const emit = defineEmits<{ 'compare-with': [record: MeasurementView] }>()

const api = useMeasurementApi()
const queryClient = useQueryClient()
const { auth } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页并清空缓存，账号只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'

const measuredAt = ref('')
const heightCm = ref('')
const weightKg = ref('')
const bodyFatPct = ref('')
const errors = reactive<Record<'measuredAt' | 'heightCm' | 'weightKg' | 'bodyFatPct', string | undefined>>({
  measuredAt: undefined, heightCm: undefined, weightKg: undefined, bodyFatPct: undefined,
})

watch(measuredAt, () => { delete errors.measuredAt })
watch(heightCm, () => { delete errors.heightCm })
watch(weightKg, () => { delete errors.weightKg })
watch(bodyFatPct, () => { delete errors.bodyFatPct })

const formError = ref<string | null>(null)
const phase = ref<Phase>('form')
const panel = ref(false)
const note = ref<Note>('noRecord')
const recordId = ref<EntityId | null>(null)
/** 结果未知时冻结的原输入；重新提交复用这一份。 */
const frozenInput = ref<MeasurementInput | null>(null)
const result = ref<MeasurementView | null>(null)
/** 提交代号：开始提交、换会员重置、卸载时自增；在途请求醒来后代号不一致就丢弃结果，不再写页面状态。 */
let attempt = 0

const busy = computed(() => phase.value === 'submitting' || phase.value === 'verifying')
const submitting = computed(() => phase.value === 'submitting')
const frozen = computed(() => panel.value || submitting.value)
const saved = computed(() => phase.value === 'success')
const successNotice = ref<string | null>(null)

function localInputToUtc(value: string): string | null {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(value)) return null
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return null
  return date.toISOString()
}

/** 挂载时把测量时间填成当前本地时刻（datetime-local 的格式，到分钟）。 */
function resetMeasuredAt(): void {
  const now = new Date()
  const pad = (value: number) => String(value).padStart(2, '0')
  measuredAt.value = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}T${pad(now.getHours())}:${pad(now.getMinutes())}`
}
resetMeasuredAt()

function clearErrors(): void {
  delete errors.measuredAt
  delete errors.heightCm
  delete errors.weightKg
  delete errors.bodyFatPct
  formError.value = null
}

/** 前端校验并规范化输入；不通过时 errors 里有对应字段的提示，返回 null。 */
function normalizeInput(): MeasurementInput | null {
  clearErrors()
  const errors2 = errors
  const measuredIso = localInputToUtc(measuredAt.value)
  if (!measuredAt.value) errors2.measuredAt = '请选择测量时间。'
  else if (measuredIso === null) errors2.measuredAt = '请选择测量时间。'
  else if (new Date(measuredIso).getTime() > Date.now() + 60_000) errors2.measuredAt = '测量时间不能晚于现在。'

  const height = normalizeDecimal(heightCm.value)
  if (!heightCm.value.trim()) errors2.heightCm = '请填写身高。'
  else if (height === null) errors2.heightCm = '身高需是数字，最多两位小数。'
  else if (!decimalInRange(height, 100, 250)) errors2.heightCm = '身高需在 100～250 厘米之间。'

  const weight = normalizeDecimal(weightKg.value)
  if (!weightKg.value.trim()) errors2.weightKg = '请填写体重。'
  else if (weight === null) errors2.weightKg = '体重需是数字，最多两位小数。'
  else if (!decimalInRange(weight, 30, 150)) errors2.weightKg = '体重需在 30～150 公斤之间。'

  let fat: string | null = null
  if (bodyFatPct.value.trim()) {
    fat = normalizeDecimal(bodyFatPct.value)
    if (fat === null) errors2.bodyFatPct = '体脂率需是数字，最多两位小数。'
    else if (!decimalInRange(fat, 0, 100)) errors2.bodyFatPct = '体脂率需在 0～100% 之间。'
  }

  if (errors.measuredAt || errors.heightCm || errors.weightKg || errors.bodyFatPct) return null
  return {
    memberId: props.memberId,
    measuredAt: measuredIso!,
    heightCm: height!,
    weightKg: weight!,
    bodyFatPct: fat,
  }
}

async function submit(): Promise<void> {
  if (busy.value) return
  const input = normalizeInput()
  if (input === null) return
  const mine = ++attempt
  frozenInput.value = input
  recordId.value = null
  phase.value = 'submitting'
  await send(input, mine)
}

/** 结果未知后的重新提交：复用冻结的原输入，按钮文案已点明可能重复。 */
async function resubmit(): Promise<void> {
  const input = frozenInput.value
  if (!input || busy.value) return
  const mine = ++attempt
  phase.value = 'submitting'
  await send(input, mine)
}

async function send(input: MeasurementInput, mine: number): Promise<void> {
  let record: MeasurementView
  try {
    record = await api.recordMeasurement(input)
  } catch (error) {
    // 在途期间重置 / 换会员 / 卸载：迟到的失败与结果未知不再写页面状态。
    if (mine !== attempt) {
      // 迟到的结果未知（网络错误、5xx、action=verify）：后端可能已经写入，让该会员的体测查询缓存失效后再丢弃这个结果。
      if (!(error instanceof ApiError) || isUnknownOutcome(error)) {
        void queryClient.invalidateQueries({ queryKey: ['measurements', owner] })
      }
      return
    }
    if (!(error instanceof ApiError)) {
      enterPanel('noRecord')
      return
    }
    if (isUnknownOutcome(error)) {
      if (error.payload.action === 'exit') {
        // exit 由全局处理跳服务不可用页；这里停住不再发请求。
        enterPanel('noRecord')
        return
      }
      // 本路由的核实带记录编号而非请求编号：有 recordId 先核实，没有则靠刷新列表。
      recordId.value = error.payload.recordId ?? null
      if (recordId.value !== null) {
        await verify(mine)
        return
      }
      enterPanel('noRecord')
      return
    }
    if (error.status === 401) {
      // 401 由全局处理器回登录页。
      return
    }
    rejected(error)
    return
  }
  if (mine !== attempt) {
    // 迟到的成功：结果仍算数，失效缓存让列表重取；不再写页面状态。
    void queryClient.invalidateQueries({ queryKey: ['measurements', owner] })
    return
  }
  // 2xx 但响应体不是记录对象：结果按未知处理，停在待核实面板。
  if (!isMeasurementView(record)) {
    enterPanel('noRecord')
    return
  }
  confirmed(record)
}

/** 明确被拒绝（422 / 403 / 404 / 409）：表单恢复可编辑，保留已填内容。 */
function rejected(error: ApiError): void {
  panel.value = false
  phase.value = 'form'
  const fields = error.status === 422 ? invalidFields(error) : []
  const aliases: Record<string, 'measuredAt' | 'heightCm' | 'weightKg' | 'bodyFatPct'> = {
    measuredAt: 'measuredAt', heightCm: 'heightCm', weightKg: 'weightKg', bodyFatPct: 'bodyFatPct',
  }
  const inline: string[] = []
  for (const field of fields) {
    if (field === 'memberId') continue
    const target = aliases[field]
    if (target) {
      errors[target] = error.payload.message
      inline.push(field)
    }
  }
  // 422 且每个字段都对得上输入框时只显示行内错误；其余情况在表单顶部显示后端说明。
  if (fields.length === 0 || inline.length !== fields.length) formError.value = error.payload.message
}

function enterPanel(which: Note): void {
  phase.value = 'pending'
  panel.value = true
  note.value = which
}

/** 按记录编号查详情核实：查到进成功态；404 停在面板说明没查到；其余失败停面板提示稍后再试。 */
async function verify(mine: number): Promise<void> {
  const id = recordId.value
  if (!id) return
  panel.value = true
  phase.value = 'verifying'
  try {
    const record = await api.getMeasurement(id)
    if (mine !== attempt) {
      // 迟到的核实成功：只失效缓存，不写页面状态。
      void queryClient.invalidateQueries({ queryKey: ['measurements', owner] })
      return
    }
    if (!isMeasurementView(record)) {
      enterPanel(recordId.value !== null ? 'failed' : 'noRecord')
      return
    }
    confirmed(record)
  } catch (error) {
    // 在途期间重置 / 换会员 / 卸载：迟到的核实结果不再碰页面状态。
    if (mine !== attempt) return
    if (error instanceof ApiError && error.status === 404) {
      enterPanel('notFound')
      return
    }
    enterPanel('failed')
  }
}

/** 无 recordId 的结果未知：失效缓存并重取列表，让用户在列表里直接核对是否已生成。 */
async function refreshList(): Promise<void> {
  await queryClient.invalidateQueries({ queryKey: ['measurements', owner] })
}

function confirmed(record: MeasurementView): void {
  // 录入成功后该会员的列表与对比缓存一并失效（键前缀覆盖两者）。
  void queryClient.invalidateQueries({ queryKey: ['measurements', owner] })
  // 提交在途时离开了页面，请求在卸载后才成功：只失效缓存，不再动界面。
  if (unmounted) return
  // 提交在途时换了会员（直跳地址栏）：结果属于原会员，只失效缓存，不写进新会员的页面。
  // attempt 已在 send / verify 的每个 await 之后拦住迟到的结果，这条会员归属判断是第二道保险。
  if (record.memberId !== props.memberId) return
  clearErrors()
  result.value = record
  successNotice.value = `测量时间 ${formatDate(record.measuredAt)}，记录编号 ${record.id}。`
  phase.value = 'success'
  panel.value = false
}

// 同一路由记录内手改地址栏直跳其他会员（组件不重挂载）时整体重置：待核实面板、冻结输入与成功态都不带进新会员。
watch(() => props.memberId, () => reset())

/** 「再录一次」：回到空表单，测量时间重置为当前时刻。 */
function reset(): void {
  // 代号自增：在途的提交与核实醒来后不再写状态（无在途时自增没有副作用）。
  attempt += 1
  result.value = null
  successNotice.value = null
  panel.value = false
  phase.value = 'form'
  recordId.value = null
  frozenInput.value = null
  heightCm.value = ''
  weightKg.value = ''
  bodyFatPct.value = ''
  clearErrors()
  resetMeasuredAt()
}

/** 页面已卸载：之后请求才成功时只失效缓存。 */
let unmounted = false
onBeforeUnmount(() => { unmounted = true; attempt += 1 })
</script>
