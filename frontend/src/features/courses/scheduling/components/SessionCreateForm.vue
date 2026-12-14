<template>
  <form class="sheet form scheduling-form" novalidate aria-label="创建课次" @submit.prevent="submit">
    <h2 class="scheduling-form__title">创建课次</h2>
    <NoticeBar v-if="formError" variant="err">{{ formError }}</NoticeBar>
    <p class="form__legend">带 * 的为必填项</p>

    <template v-for="field in candidateFields" :key="field.id">
      <FormField :id="field.id" :label="field.label" required :error="errors[field.key]">
        <template #default="{ id, invalid, required, describedby }">
          <select
            :id="id"
            v-model="choice[field.key]"
            class="select scheduling-form__select"
            :name="field.key"
            :disabled="submitting || field.pending || field.unavailable"
            :aria-invalid="invalid"
            :aria-required="required"
            :aria-describedby="describe(describedby, field)"
          >
            <option value="">{{ field.pending ? '正在加载…' : field.failed ? '暂时无法加载' : `请选择${field.label}` }}</option>
            <option v-for="option in field.options" :key="option.id" :value="option.id">{{ option.label }}</option>
          </select>
        </template>
      </FormField>
      <!-- 候选列表读取失败：字段下方说明原因并给重试；一个选项都没有时下拉禁用，提交会被「请选择…」拦住 -->
      <p v-if="field.failed" :id="`${field.id}-load-error`" class="field__error scheduling-form__load-error" role="alert">
        <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
          <circle cx="8" cy="8" r="7" fill="none" stroke="currentColor" stroke-width="2" />
          <path d="M8 4.5v5M8 11.5v.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
        </svg>
        <span>{{ field.label }}暂时无法加载。</span>
        <button type="button" class="btn btn-quiet scheduling-retry" @click="field.refetch()">重试</button>
      </p>
    </template>

    <FormField id="session-create-start" label="开始时间" required hint="按浏览器时区填写，不能早于当前时间。" :error="errors.startsAt">
      <template #default="{ id, invalid, required, describedby }">
        <input
          :id="id"
          v-model="startsAt"
          class="input"
          type="datetime-local"
          name="startsAt"
          step="60"
          :min="minStart"
          :readonly="submitting"
          :aria-invalid="invalid"
          :aria-required="required"
          :aria-describedby="[describedby, 'session-create-end'].filter(Boolean).join(' ') || undefined"
        />
        <!-- 结束时间只读展示：由开始时间和课程模板时长推算，不能单独修改 -->
        <span id="session-create-end" class="field__hint">结束时间 {{ endPreview || '先选择课程模板和开始时间' }}</span>
      </template>
    </FormField>

    <div class="form__actions">
      <button type="submit" class="btn btn-primary" :disabled="submitting">{{ submitting ? '正在创建…' : '创建课次' }}</button>
    </div>
    <p class="footnote">课次时长取自课程模板。时间按浏览器时区输入，提交时换算成 UTC。</p>
    <!-- 提交结果放在按钮下方：成功后的新课次卡片、结果待核实的说明面板都由页面放这里，离刚点的按钮最近 -->
    <slot name="status" />
  </form>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import FormField from '../../../../shared/components/FormField.vue'
import NoticeBar from '../../../../shared/components/NoticeBar.vue'
import { ApiError, invalidFields, isUnknownOutcome } from '../../../../shared/api/errors'
import type { PendingCommand } from '../../../../shared/pendingCommands'
import { newRequestId } from '../../../../shared/requests'
import { formatDateTime } from '../../../../shared/format'
import { isCourseSessionView, type CourseSessionView } from '../../sessions/api'
import { toCandidateOption, useSchedulingCandidates, type CandidateOption } from '../candidates'
import { useSchedulingApi, type SessionCreateInput } from '../api'
import { MAX_SESSION_MINUTES, parseLocalInput, toLocalInput } from '../timeInput'

const STORAGE_ERROR = '浏览器存储不可用，无法记录本次排课的请求编号。请允许本站使用站点存储后刷新页面再试。'
const CONFLICT = '教练或场地在该时段已有课次，请调整时间。'

type ChoiceKey = 'courseId' | 'coachId' | 'roomId'

/** 三个候选下拉各自的字段描述。 */
interface CandidateField {
  key: ChoiceKey
  id: string
  label: string
  options: CandidateOption[]
  pending: boolean
  failed: boolean
  /** 选不了：候选读取失败且一个选项都没有。后台刷新失败但手里已有选项时不禁用。 */
  unavailable: boolean
  refetch: () => void
}

/** 字段错误。结束时间由开始时间推算，后端指向它的错误显示在开始时间下方，所以这里没有 endsAt。 */
type FormErrors = Partial<Record<ChoiceKey | 'startsAt', string>>

const emit = defineEmits<{
  /** 请求已经带着待核实记录发出；之后结果未知时页面按这个请求编号核实。 */
  sent: [requestId: string]
  /** 服务端确认课次已创建。 */
  created: [session: CourseSessionView]
  /** 请求已经发出但没有拿到明确结果（含登录失效）：待核实记录保留，由页面按请求编号核实。 */
  unknown: [requestId: string]
}>()

const api = useSchedulingApi()
const queryClient = useQueryClient()
const { pendingCommands } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号只在 setup 读一次。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'
const candidates = useSchedulingCandidates()

const choice = reactive<Record<ChoiceKey, string>>({ courseId: '', coachId: '', roomId: '' })
/** datetime-local 输入框的值，如 2026-12-10T10:00，按浏览器时区解释。 */
const startsAt = ref('')
const errors = reactive<FormErrors>({})
const formError = ref<string | null>(null)
const submitting = ref(false)

const courseOptions = computed<CandidateOption[]>(() => (candidates.courses.data.value ?? []).map(toCandidateOption))
const coachOptions = computed<CandidateOption[]>(() => (candidates.coaches.data.value ?? []).map(toCandidateOption))
const roomOptions = computed<CandidateOption[]>(() => (candidates.rooms.data.value ?? []).map(toCandidateOption))

const template = computed(() => (candidates.courses.data.value ?? []).find(item => item.id === choice.courseId))

/** 开始时间按浏览器时区解析成的时间；格式不对或不是真实日期时间时为 null。 */
const start = computed(() => parseLocalInput(startsAt.value))

/** 结束时间的预览：开始时间加上课程模板的时长。 */
const endPreview = computed(() => {
  if (!start.value || !template.value) return ''
  return formatDateTime(new Date(start.value.getTime() + template.value.durationMinutes * 60_000).toISOString())
})

/** 输入框最早可选的分钟：进入页面时的当前时间（到分钟）。 */
const minStart = toLocalInput(new Date())

/** 三个候选下拉共用的描述：编号、标签、选项，以及候选列表的加载状态与重试。 */
function candidateField(
  key: ChoiceKey, id: string, label: string, options: CandidateOption[],
  query: { isPending: { value: boolean }; isError: { value: boolean }; refetch: () => unknown },
): CandidateField {
  return {
    key, id, label, options,
    pending: query.isPending.value,
    failed: query.isError.value,
    unavailable: query.isError.value && options.length === 0,
    refetch: () => { void query.refetch() },
  }
}

const candidateFields = computed<CandidateField[]>(() => [
  candidateField('courseId', 'session-create-course', '课程模板', courseOptions.value, candidates.courses),
  candidateField('coachId', 'session-create-coach', '教练', coachOptions.value, candidates.coaches),
  candidateField('roomId', 'session-create-room', '场地', roomOptions.value, candidates.rooms),
])

/** 控件的 aria-describedby：字段自己的帮助或错误在前，候选读取失败的说明在后。 */
function describe(describedby: string | undefined, field: { id: string; failed: boolean }): string | undefined {
  const ids = [describedby, field.failed ? `${field.id}-load-error` : undefined].filter(Boolean)
  return ids.length > 0 ? ids.join(' ') : undefined
}

// 用户改动了某个字段，这个字段上的错误说明就不再对应输入内容，先清掉；表单顶部的说明留到下次提交时更新。
watch(() => choice.courseId, () => { delete errors.courseId })
watch(() => choice.coachId, () => { delete errors.coachId })
watch(() => choice.roomId, () => { delete errors.roomId })
// 撞期提示针对的是刚才那个时间：时间一改就撤掉，避免调完时间后还挂着「请调整时间」。
watch(startsAt, () => {
  delete errors.startsAt
  if (formError.value === CONFLICT) formError.value = null
})

/** 上一次提交（成功或结果未知）时表单里的三项选择；之后的选择与它相同就不算有未提交内容。 */
const kept = ref<Record<ChoiceKey, string>>({ courseId: '', coachId: '', roomId: '' })

/** 表单里有还没发出去的内容：填了时间，或三项选择与上一次提交时不同。页面据此做离开确认。 */
const draft = computed(() => startsAt.value !== ''
  || choice.courseId !== kept.value.courseId || choice.coachId !== kept.value.coachId || choice.roomId !== kept.value.roomId)

function clearErrors(): void {
  for (const key of Object.keys(errors) as Array<keyof FormErrors>) delete errors[key]
  formError.value = null
}

/** 前端校验：各项错误同时显示；通过时返回提交用的输入，起止时间写成带时区（UTC）的 ISO 8601 字符串。 */
function validate(): SessionCreateInput | null {
  if (!courseOptions.value.some(option => option.id === choice.courseId)) errors.courseId = '请选择课程模板'
  else if ((template.value?.durationMinutes ?? 0) > MAX_SESSION_MINUTES) errors.courseId = `课次时长不能超过 ${MAX_SESSION_MINUTES} 分钟`
  if (!coachOptions.value.some(option => option.id === choice.coachId)) errors.coachId = '请选择教练'
  if (!roomOptions.value.some(option => option.id === choice.roomId)) errors.roomId = '请选择场地'
  const begun = start.value
  if (!begun) errors.startsAt = '请选择开始时间'
  // 输入框按分钟填写；粘贴或脚本赋值可能带上秒、毫秒，提交前拦住。
  else if (begun.getSeconds() !== 0 || begun.getMilliseconds() !== 0) errors.startsAt = '开始时间应当是整分钟。'
  else if (begun.getTime() <= Date.now()) errors.startsAt = '开始时间不能早于当前时间。'
  const selected = template.value
  // 任何一项有错误都不提交。
  if (Object.keys(errors).length > 0 || !begun || !selected) return null
  return {
    courseId: choice.courseId,
    coachId: choice.coachId,
    roomId: choice.roomId,
    startsAt: begun.toISOString(),
    endsAt: new Date(begun.getTime() + selected.durationMinutes * 60_000).toISOString(),
  }
}

async function submit(): Promise<void> {
  if (submitting.value) return
  clearErrors()
  const input = validate()
  // 前端校验不通过时不生成请求编号，也不发请求。
  if (!input) return
  const command: PendingCommand<SessionCreateInput> = {
    requestId: newRequestId(), operation: 'create_session', input, savedAt: new Date().toISOString(),
  }
  // 先存记录再发请求：存不下来就不发，避免结果未知时没有编号可查。
  try {
    pendingCommands.save(owner, command)
  } catch {
    formError.value = STORAGE_ERROR
    return
  }
  submitting.value = true
  emit('sent', command.requestId)
  try {
    const session = await api.createSession(command.input, command.requestId)
    // 2xx 但响应体不是课次视图（空串、null 等）：结果按未知处理，记录保留，不能带着它进成功态。
    if (!isCourseSessionView(session)) {
      unknown(command)
      return
    }
    confirmed(command, session)
  } catch (error) {
    // 接口适配把请求失败都包成 ApiError；意料之外的异常同样按未知处理。
    if (!(error instanceof ApiError) || isUnknownOutcome(error)) {
      unknown(command)
      return
    }
    // 401 由全局处理器回登录页，记录留给原账号重新登录后核实。
    if (error.status === 401) {
      unknown(command)
      return
    }
    rejected(command, error)
  } finally {
    submitting.value = false
  }
}

/** 已创建：让课次列表与这节课次的详情缓存失效；表单清掉时间、保留三项选择，下一次提交用新的请求编号。 */
function confirmed(command: PendingCommand<SessionCreateInput>, session: CourseSessionView): void {
  void queryClient.invalidateQueries({ queryKey: ['courseSessions'] })
  void queryClient.invalidateQueries({ queryKey: ['courseSession', owner, session.id] })
  // 提交在途时离开了页面，请求在卸载后才成功：记录留给下次进入排课管理时核实，这里若删掉就没有凭证说明这次提交有了结果。
  if (unmounted) return
  pendingCommands.remove(owner, command)
  keepChoice()
  emit('created', session)
}

/** 结果未知：记录保留，由页面按请求编号核实；这里不重发。时间清掉，同一次内容不会被再点一次就发出去。 */
function unknown(command: PendingCommand<SessionCreateInput>): void {
  if (unmounted) return
  keepChoice()
  emit('unknown', command.requestId)
}

/** 明确被拒绝（422 / 403 / 404 / 409）：记录清除，表单恢复可编辑，已填内容保留。 */
function rejected(command: PendingCommand<SessionCreateInput>, error: ApiError): void {
  pendingCommands.remove(owner, command)
  const fields = invalidFields(error)
  let inline = 0
  for (const field of fields) {
    if (field === 'startsAt' || field === 'endsAt') {
      // 结束时间由开始时间推算：指向它的错误显示在开始时间下方。
      errors.startsAt = error.payload.message
      inline += 1
    } else if (field === 'courseId' || field === 'coachId' || field === 'roomId') {
      errors[field] = error.payload.message
      inline += 1
    }
  }
  // 撞期用固定的说明；其余 422 且每个字段都对得上输入框时只显示行内错误，否则在表单顶部显示后端说明。
  if (error.status === 409 && error.payload.errorType === 'ScheduleConflict') formError.value = CONFLICT
  else if (fields.length === 0 || inline !== fields.length) formError.value = error.payload.message
}

function keepChoice(): void {
  startsAt.value = ''
  kept.value = { courseId: choice.courseId, coachId: choice.coachId, roomId: choice.roomId }
}

/** 页面已卸载：之后请求才有结果时不再向页面发事件（记录的去留见 confirmed 与 unknown）。 */
let unmounted = false
onBeforeUnmount(() => { unmounted = true })

defineExpose({ draft, submitting })
</script>
