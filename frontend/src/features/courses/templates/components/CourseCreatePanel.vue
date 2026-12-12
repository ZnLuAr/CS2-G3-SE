<template>
  <form ref="formEl" class="sheet form course-create" novalidate aria-labelledby="course-create-title" @submit.prevent="submit">
    <h2 id="course-create-title" class="sr-only" tabindex="-1">新建课程模板</h2>
    <NoticeBar v-if="phase === 'unknown'" variant="warn" title="创建结果待核实">
      <p v-if="verifyNote === 'unchecked'">上次提交没有收到明确结果，模板可能已经建立。点「重新确认」把列表按名称筛选，或点「取消」收起表单，列表同样按名称筛选；确认没有再重新填写，重复提交会建出两份同名模板。</p>
      <p v-else-if="verifyNote === 'querying'">正在按模板编号核对…</p>
      <p v-else-if="verifyNote === 'not-found'">按模板编号 {{ pendingRecordId }} 没有查到记录，这次提交没有落地。点「重新提交」按原内容再提交，或稍后再点「重新确认」；也可以点「取消」收起表单，列表会按名称筛选，确认没有再重新填写。</p>
      <p v-else-if="verifyNote === 'mismatch'">按模板编号 {{ pendingRecordId }} 查到的模板与提交的内容不一致。点「去列表核对」收起表单，列表按提交的名称筛选；在列表里核对，确认没有再重新填写提交；重复提交会建出两份同名模板。</p>
      <p v-else-if="verifyNote === 'failed'">暂时无法查询。网络恢复后点「重新确认」；或点「取消」收起表单，列表按名称筛选，确认没有再重新填写提交。</p>
      <p v-else-if="verifyNote === 'filtered'">下方列表已按名称「{{ submittedName }}」筛选。列表里有这个模板就点开查看；确认没有，再用「重新提交」按原内容再提交一次。</p>
      <template #actions>
        <!-- 按结论切换主次，只换类名、按钮元素不重建（重建会让键盘焦点掉回页面）：没有结论（含已按名称筛选）与查询失败时主查「重新确认」；查不到说明这次提交没有落地，「重新提交」升为主；不一致时「重新提交」不可用（用 aria-disabled 而不是 disabled：按钮带 disabled 时浏览器会把正在聚焦的按钮的焦点交回 body，查询结束也不回来），主按钮换成收起面板去列表核对。 -->
        <button type="button" class="btn" :class="verifyNote === 'not-found' || verifyNote === 'mismatch' ? 'btn-secondary' : 'btn-primary'" :aria-disabled="verifying ? 'true' : undefined" :aria-busy="verifying ? 'true' : undefined" @click="emitVerify">{{ verifying ? '正在查询…' : '重新确认' }}</button>
        <button type="button" class="btn" :class="verifyNote === 'not-found' ? 'btn-primary' : 'btn-secondary'" :aria-disabled="verifying || verifyNote === 'mismatch' ? 'true' : undefined" :title="verifyNote === 'mismatch' ? '查到的模板与提交的内容不一致，再提交会建出两份同名模板，请先去列表核对' : undefined" @click="resubmit">重新提交</button>
        <button v-if="verifyNote === 'mismatch'" type="button" class="btn btn-primary" @click="closeAfterVerify">去列表核对</button>
      </template>
    </NoticeBar>
    <NoticeBar v-else-if="formError" variant="err">{{ formError }}</NoticeBar>

    <p class="form__legend">带 * 的为必填项</p>
    <CourseInputFields :values="values" :errors="errors" :readonly="frozen" @update:values="updateValues" />

    <div class="form__actions">
      <!-- 待核实的「重新确认」「重新提交」在提示条里，底部动作行只剩「取消」，提交按钮只在填写态出现。 -->
      <button type="button" class="btn btn-secondary" :disabled="submitting || verifying" @click="cancel">取消</button>
      <button v-if="phase !== 'unknown'" type="submit" class="btn btn-primary" :disabled="submitting">{{ submitting ? '正在创建…' : '创建模板' }}</button>
    </div>
    <p class="footnote">课程模板用于排课时带入默认时长。</p>
  </form>

  <ConfirmDialog
    v-if="confirming"
    v-model:open="confirming"
    title="提交结果还没有确认？"
    :message="confirmMessage"
    :cancel-label="confirmKind === 'leave' ? '留在此页' : undefined"
    confirm-label="仍然离开"
    danger
    @confirm="resolveLeave(true)"
  />
</template>
<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import ConfirmDialog from '../../../../shared/components/ConfirmDialog.vue'
import NoticeBar from '../../../../shared/components/NoticeBar.vue'
import { ApiError, invalidFields, isUnknownOutcome } from '../../../../shared/api/errors'
import type { EntityId } from '../../../../shared/api/types'
import { revealThenFocus } from '../../../../shared/focus'
import { useAppContext } from '../../../../app/context'
import { isCourseView, useCourseApi, type CourseInput, type CourseView } from '../api'
import { normalizeCourseInput, type CourseFormErrors, type CourseFormValues } from '../validation'
import CourseInputFields from './CourseInputFields.vue'

/**
 * 新建面板的三个阶段：form 填写、submitting 提交中、unknown 结果待核实。
 * 创建在提交阶段失败时，后端把新模板的编号回填进 503 verify 错误体：有编号的面板自己按编号查询详情，
 * 与提交内容比对，一致就按成功处理；没有编号的（网络错误、超时、服务返回前失败）交给页面按名称筛选列表人工核对。
 * 关闭与离开的确认经 confirmLeave / openRow 由父组件调用。
 */
type Phase = 'form' | 'submitting' | 'unknown'

const api = useCourseApi()
const queryClient = useQueryClient()
const { auth } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；换账号会卸载整个课程管理页并清空缓存，所以账号只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'
const emit = defineEmits<{ close: []; created: [view: CourseView]; verify: [name: string] }>()

const emptyValues = (): CourseFormValues => ({ name: '', description: '', durationMinutes: '' })
const values = reactive<CourseFormValues>(emptyValues())
/** 前端校验失败时把第一个出错字段滚进视口用。 */
const formEl = ref<HTMLFormElement | null>(null)
const errors = reactive<CourseFormErrors>({})
const formError = ref<string | null>(null)
const phase = ref<Phase>('form')
/** 提交时定稿的规范化输入；「重新提交」用同一份输入再发一次。 */
let submitted: CourseInput | null = null
const submittedName = ref('')
/** 提交阶段失败时错误体带回的新模板编号；网络错误、超时、服务返回前失败时为 null。 */
const pendingRecordId = ref<EntityId | null>(null)
/** 待核实提示条的说明：unchecked 刚进入，querying 正在按编号核对，filtered 已按名称刷新列表，mismatch 编号查到但内容不一致，not-found 编号查不到，failed 查询本身失败。 */
const verifyNote = ref<'unchecked' | 'querying' | 'filtered' | 'mismatch' | 'not-found' | 'failed'>('unchecked')

const submitting = computed(() => phase.value === 'submitting')
const verifying = computed(() => verifyNote.value === 'querying')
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
  pendingRecordId.value = null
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
    // 校验失败时把第一个出错字段所在的整块（标签、输入框、错误说明）滚到视口中部：滚到字段本身会被吸顶顶栏盖住。
    void nextTick(() => {
      const field = (['name', 'description', 'durationMinutes'] as const).find(key => normalized.errors[key])
      if (field) formEl.value?.querySelector(`[name="${field}"]`)?.closest('.field')?.scrollIntoView({ block: 'center' })
    })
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
      enterUnknown(null)
      return
    }
    succeeded(course)
  } catch (error) {
    // 接口适配把请求失败都包成 ApiError；走到这里的是意料之外的异常，结果同样按未知处理。
    if (!(error instanceof ApiError)) {
      enterUnknown(null)
      return
    }
    // 结果未知（网络错误、超时、503 verify）：不自动重发。提交阶段失败的 503 带回新模板的编号，按编号核实；
    // 没有编号的（服务返回前失败、网络错误、超时）没有可查的编号，交给页面按名称筛选。
    if (isUnknownOutcome(error)) {
      const recordId = error.payload.recordId
      if (recordId !== null) {
        enterUnknown(recordId)
        await verifyByRecord(recordId, input)
        return
      }
      enterUnknown(null)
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

function enterUnknown(recordId: EntityId | null): void {
  phase.value = 'unknown'
  pendingRecordId.value = recordId
  verifyNote.value = 'unchecked'
}

/** 名称与说明都按「去空白、纯空白算没填」的同一规则比对（与详情面板同一口径），避免服务端保留原样空白时误判不一致。 */
function sameText(a: string | null, b: string | null): boolean {
  const left = a !== null && a.trim() !== '' ? a.trim() : null
  const right = b !== null && b.trim() !== '' ? b.trim() : null
  return left === right
}

/** 编号查到的模板与提交输入一致：名称、说明按 sameText，默认时长严格相等。 */
function matchesSubmitted(course: CourseView, input: CourseInput): boolean {
  return sameText(course.name, input.name)
    && sameText(course.description, input.description)
    && course.durationMinutes === input.durationMinutes
}

/** 按提交阶段失败带回的模板编号重新查询一次详情（绕过 30 秒新鲜期），与提交内容比对后确认成功或停在待核实。 */
async function verifyByRecord(recordId: EntityId, input: CourseInput): Promise<void> {
  if (verifying.value) return
  verifyNote.value = 'querying'
  try {
    // 核实查询用独立的键：查不到（404）不能写进详情缓存，详情键里没有这条记录（与详情面板同一口径）。
    // 核实是一次性的主动查询，离线时不挂起等联网，直接落到「暂时无法查询」。
    const course = await queryClient.fetchQuery({
      queryKey: ['course', owner, recordId, 'verify'],
      queryFn: ({ signal }) => api.getCourse(recordId, signal),
      staleTime: 0,
      retry: false,
      networkMode: 'always',
    })
    // 2xx 但响应体不是课程模板：这次查询不算数，按查询失败处理，停在待核实。
    if (!isCourseView(course)) {
      verifyNote.value = 'failed'
      return
    }
    if (matchesSubmitted(course, input)) succeeded(course)
    else verifyNote.value = 'mismatch'
  } catch (cause) {
    // 「查不到说明这次写入没有落地」的结论已写进待核实提示；查询本身失败同样停在待核实。
    verifyNote.value = cause instanceof ApiError && cause.status === 404 ? 'not-found' : 'failed'
  }
}

function succeeded(course: CourseView): void {
  clearErrors()
  reset()
  emit('created', course)
}

/** 结果待核实时的「重新确认」：带模板编号的面板自己按编号查询比对；没有编号的交给页面把地址栏改成按提交名称筛选。 */
async function emitVerify(): Promise<void> {
  // aria-disabled 不拦点击：查询中重复触发会发出并发核实，这里守住。
  if (verifying.value) return
  const recordId = pendingRecordId.value
  const input = submitted
  if (recordId !== null && input) {
    await verifyByRecord(recordId, input)
    return
  }
  verifyNote.value = 'filtered'
  emit('verify', submittedName.value)
}

/** 「重新提交」用同一份输入再发一次，之后按提交与反馈的同样路径处理（带编号的会再走一次按编号核实）。 */
async function resubmit(): Promise<void> {
  // 核实在途或上次查询已判为不一致时不重发（aria-disabled 不拦点击，这里守住）；待核实阶段没有其他在途请求。
  if (!submitted || verifying.value || verifyNote.value === 'mismatch') return
  phase.value = 'submitting'
  await send(submitted)
}

// 关闭确认：结果待核实时点「取消」、点行切换与离开本页都先弹这个对话框；kind 区分收起与离开，两种路径的说明不同。
const confirming = ref(false)
const confirmKind = ref<'close' | 'leave'>('close')
const confirmMessage = computed(() => confirmKind.value === 'leave'
  ? '上次提交的结果还没有确认，课程模板可能已经建立。离开后请先在列表里按名称核对，再决定是否重新提交。'
  : '上次提交的结果还没有确认，课程模板可能已经建立。离开后列表会按这个模板的名称筛选，请先核对，再决定是否重新填写提交。')
let closeResolver: ((leave: boolean) => void) | null = null

/** 底部「取消」：填写中直接收起；待核实时先弹确认，确认离开后先让列表按提交的名称筛选再收起（与教练页同一口径）。 */
function cancel(): void {
  if (submitting.value || verifying.value) return
  if (phase.value !== 'unknown') {
    emit('close')
    return
  }
  void requestClose()
}

/**
 * 面板内的关闭请求（取消按钮、点行）：提交在途与核实在途时不离开，与取消按钮的禁用一致；
 * 结果待核实先弹确认，返回是否真的关闭。填写态放行时面板随页面换面板卸载，这里不发 close。
 */
async function requestClose(): Promise<boolean> {
  if (submitting.value || verifying.value) return false
  if (phase.value !== 'unknown') return true
  const leave = await askConfirm('close')
  if (leave) closeAfterVerify()
  return leave
}

/** 收起待核实的面板：先让页面把列表按提交的名称筛选（带编号的不一致、查不到、查询失败与没有编号的同样处理），再收起。 */
function closeAfterVerify(): void {
  if (submittedName.value) emit('verify', submittedName.value)
  emit('close')
}

/**
 * 路由离开前的拦截只决定是否离开：确认后不改地址栏、不收起面板。守卫等待期间 emit('verify') 会让页面
 * router.replace 改地址栏关键词，这个另起的导航会让 vue-router 把正在进行的跳转按「已取消」丢掉，
 * 管理员点了「仍然离开」却留在本页；离开时页面随路由卸载，筛选与收起都不需要再做。
 */
async function confirmLeave(): Promise<boolean> {
  if (submitting.value || verifying.value) return false
  if (phase.value !== 'unknown') return true
  return askConfirm('leave')
}

/** 点表格的行打开详情：没有编号且点过「重新确认」的视为管理员已经核对过，直接放行；其余与 requestClose 相同。 */
function openRow(): Promise<boolean> {
  if (phase.value === 'unknown' && pendingRecordId.value === null && verifyNote.value === 'filtered') return Promise.resolve(true)
  return requestClose()
}

function askConfirm(kind: 'close' | 'leave'): Promise<boolean> {
  // 上一次还没回答的关闭请求按「不离开」处理，只保留最新的一次。
  resolveLeave(false)
  confirmKind.value = kind
  confirming.value = true
  return new Promise<boolean>(resolve => { closeResolver = resolve })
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
    // 打开面板时先滚到顶栏下方再聚焦：焦点滚动不管吸顶顶栏，从已滚动的列表进来时面板上沿会被盖住。
    const title = document.getElementById('course-create-title')
    const form = title?.closest<HTMLElement>('.course-create')
    if (title && form) revealThenFocus(form, title)
  },
  confirmLeave,
  openRow,
})
</script>
