<template>
  <form class="sheet form course-create" novalidate aria-labelledby="course-create-title" @submit.prevent="submit">
    <h2 id="course-create-title" class="sr-only" tabindex="-1">新建课程模板</h2>
    <NoticeBar v-if="phase === 'unknown'" variant="warn" title="创建结果待核实">
      <p v-if="verifyNote === 'unchecked'">上次提交没有收到明确结果，模板可能已经建立。请先刷新核对，确认没有创建再重新提交；重复提交会建出两份同名模板。</p>
      <p v-else-if="verifyNote === 'filtered'">下方列表已按名称「{{ submittedName }}」筛选。列表里有这个模板就点开查看；确认没有，再用「重新提交」按原内容再提交一次。</p>
    </NoticeBar>
    <NoticeBar v-else-if="formError" variant="err">{{ formError }}</NoticeBar>

    <p class="form__legend">带 * 的为必填项</p>
    <CourseInputFields :values="values" :errors="errors" :readonly="frozen" @update:values="updateValues" />

    <div class="form__actions">
      <template v-if="phase === 'unknown'">
        <button type="button" class="btn btn-secondary" @click="cancel">取消</button>
        <button type="button" class="btn btn-secondary" @click="resubmit">重新提交</button>
        <button type="button" class="btn btn-primary" @click="emitVerify">刷新核对</button>
      </template>
      <template v-else>
        <button type="button" class="btn btn-secondary" :disabled="submitting" @click="cancel">取消</button>
        <button type="submit" class="btn btn-primary" :disabled="submitting">{{ submitting ? '正在创建…' : '创建模板' }}</button>
      </template>
    </div>
    <p class="footnote">课程模板用于排课时带入默认时长。</p>
  </form>

  <ConfirmDialog
    v-if="confirming"
    v-model:open="confirming"
    title="提交结果还没有确认？"
    message="上次提交的结果还没有确认，课程模板可能已经建立。离开后请先在列表里按名称核对，再决定是否重新提交。"
    confirm-label="仍然离开"
    cancel-label="留在此页"
    danger
    @confirm="resolveLeave(true)"
  />
</template>
<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import ConfirmDialog from '../../../../shared/components/ConfirmDialog.vue'
import NoticeBar from '../../../../shared/components/NoticeBar.vue'
import { ApiError, invalidFields, isUnknownOutcome } from '../../../../shared/api/errors'
import { isCourseView, useCourseApi, type CourseInput, type CourseView } from '../api'
import { normalizeCourseInput, type CourseFormErrors, type CourseFormValues } from '../validation'
import CourseInputFields from './CourseInputFields.vue'

/**
 * 新建面板的三个阶段：form 填写、submitting 提交中、unknown 结果待核实（创建事务不带核实编号，靠人工按名称核对）。
 * 关闭与离开的确认经 requestClose / confirmLeave 由父组件调用。
 */
type Phase = 'form' | 'submitting' | 'unknown'

const api = useCourseApi()
const emit = defineEmits<{ close: []; created: [view: CourseView]; verify: [name: string] }>()

const emptyValues = (): CourseFormValues => ({ name: '', description: '', durationMinutes: '' })
const values = reactive<CourseFormValues>(emptyValues())
const errors = reactive<CourseFormErrors>({})
const formError = ref<string | null>(null)
const phase = ref<Phase>('form')
/** 提交时定稿的规范化输入；「重新提交」用同一份输入再发一次。 */
let submitted: CourseInput | null = null
const submittedName = ref('')
/** 待核实提示条的说明：unchecked 刚进入，filtered 已按名称刷新列表。 */
const verifyNote = ref<'unchecked' | 'filtered'>('unchecked')

const submitting = computed(() => phase.value === 'submitting')
const busy = computed(() => phase.value !== 'form')
const frozen = computed(() => phase.value !== 'form')

// 用户改动了某个字段，这个字段上的错误说明就不再对应输入内容，先清掉；表单顶部的说明留到下次提交时更新。
watch(() => values.name, () => { delete errors.name })
watch(() => values.description, () => { delete errors.description })
watch(() => values.durationMinutes, () => { delete errors.durationMinutes })

function updateValues(next: CourseFormValues): void {
  Object.assign(values, next)
}

function reset(): void {
  Object.assign(values, emptyValues())
  clearErrors()
  phase.value = 'form'
  submitted = null
  submittedName.value = ''
  verifyNote.value = 'unchecked'
}

function clearErrors(): void {
  delete errors.name
  delete errors.description
  delete errors.durationMinutes
  formError.value = null
}

async function submit(): Promise<void> {
  if (busy.value) return
  clearErrors()
  const normalized = normalizeCourseInput(values)
  // 前端校验不通过时不发请求，输入保留，焦点不移走。
  if (normalized.input === null) {
    Object.assign(errors, normalized.errors)
    return
  }
  submitted = normalized.input
  submittedName.value = normalized.input.name
  phase.value = 'submitting'
  await send(normalized.input)
}

async function send(input: CourseInput): Promise<void> {
  try {
    const course = await api.createCourse(input)
    // 2xx 但响应体不是课程模板：结果按未知处理，停在待核实，不能带着它进成功态。
    if (!isCourseView(course)) {
      enterUnknown()
      return
    }
    succeeded(course)
  } catch (error) {
    // 接口适配把请求失败都包成 ApiError；走到这里的是意料之外的异常，结果同样按未知处理。
    if (!(error instanceof ApiError)) {
      enterUnknown()
      return
    }
    // 结果未知（网络错误、超时、503 verify）：不自动重发，创建靠人工按名称核对。
    if (isUnknownOutcome(error)) {
      enterUnknown()
      return
    }
    // 401 由全局处理器回登录页。
    if (error.status === 401) return
    rejected(error)
  }
}

/** 明确被拒绝（422 / 403）：表单恢复可编辑，输入保留；行内错误对应输入框，其余显示在表单顶部。 */
function rejected(error: ApiError): void {
  phase.value = 'form'
  const fields = error.status === 422 ? invalidFields(error) : []
  const inline: Array<'name' | 'description' | 'durationMinutes'> = []
  for (const field of fields) {
    if (field === 'name' || field === 'description' || field === 'durationMinutes') {
      errors[field] = error.payload.message
      inline.push(field)
    }
  }
  if (fields.length === 0 || inline.length !== fields.length) formError.value = error.payload.message
}

function enterUnknown(): void {
  phase.value = 'unknown'
  verifyNote.value = 'unchecked'
}

function succeeded(course: CourseView): void {
  clearErrors()
  reset()
  emit('created', course)
}

/** 结果待核实时的「刷新核对」：交给页面把地址栏改成按提交名称筛选。 */
function emitVerify(): void {
  verifyNote.value = 'filtered'
  emit('verify', submittedName.value)
}

/** 「重新提交」用同一份输入再发一次，之后按提交与反馈的同样路径处理。 */
async function resubmit(): Promise<void> {
  // 待核实阶段没有在途请求，submitting 恒为假；这里只挡住意外的并发调用。
  if (!submitted || submitting.value) return
  phase.value = 'submitting'
  await send(submitted)
}

// 离开确认：填写中直接关；结果待核实先弹同一个确认对话框。
const confirming = ref(false)
let closeResolver: ((leave: boolean) => void) | null = null

function cancel(): void {
  if (submitting.value) return
  if (phase.value === 'unknown') {
    void requestClose().then(leave => { if (leave) emit('close') })
    return
  }
  emit('close')
}

/** 面板内的关闭请求（取消按钮、点行、再点新建）：待核实时先弹确认，返回是否真的关闭。 */
function requestClose(): Promise<boolean> {
  if (phase.value !== 'unknown') return Promise.resolve(true)
  resolveLeave(false)
  confirming.value = true
  return new Promise<boolean>(resolve => { closeResolver = resolve })
}

/** 路由离开前的拦截复用同一个确认对话框。 */
function confirmLeave(): Promise<boolean> {
  return requestClose()
}

/** 点表格的行打开详情：点过「刷新核对」的视为管理员已经核对过，直接放行；其余与 requestClose 相同。 */
function openRow(): Promise<boolean> {
  if (phase.value === 'unknown' && verifyNote.value === 'filtered') return Promise.resolve(true)
  return requestClose()
}

function resolveLeave(leave: boolean): void {
  confirming.value = false
  const resolve = closeResolver
  closeResolver = null
  resolve?.(leave)
}

// 对话框被关闭（Esc、点遮罩、「留在此页」）都视为不离开。
watch(confirming, open => { if (!open) resolveLeave(false) })

defineExpose({
  focusPanel: () => {
    const title = document.getElementById('course-create-title')
    title?.focus()
    title?.scrollIntoView({ block: 'nearest' })
  },
  requestClose,
  confirmLeave,
  openRow,
})
</script>
