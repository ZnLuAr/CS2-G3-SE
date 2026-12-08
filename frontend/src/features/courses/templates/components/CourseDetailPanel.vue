<template>
  <section v-if="mode === 'view'" class="sheet course-panel" aria-labelledby="course-detail-title">
    <!-- 标题是面板的可视标题：资料加载后显示模板名，加载前与失败时仍是「课程模板详情」；面板打开时焦点落在这里。 -->
    <h2 id="course-detail-title" class="section-title" tabindex="-1">{{ data?.name ?? '课程模板详情' }}</h2>
    <LoadingState v-if="isPending" message="正在加载课程模板…" />
    <ErrorState v-else-if="notFound" title="没有找到这个模板" message="这个课程模板不存在，请从列表重新进入。">
      <template #actions>
        <button type="button" class="btn btn-secondary" @click="backToList">返回列表</button>
      </template>
    </ErrorState>
    <!-- 还没有任何资料（首次加载）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !data"
      title="课程模板加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <!-- 标签接口对不存在的模板同样返回 404：分区发现后整个面板转「没有找到这个模板」。 -->
    <ErrorState v-else-if="tagNotFound" title="没有找到这个模板" message="这个课程模板不存在，请从列表重新进入。">
      <template #actions>
        <button type="button" class="btn btn-secondary" @click="backToList">返回列表</button>
      </template>
    </ErrorState>
    <template v-else-if="data && !tagNotFound">
      <!-- 已有资料后的后台刷新失败：保留下方资料，只在上方补原因与重试入口 -->
      <ErrorState
        v-if="isError"
        title="课程模板刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <NoticeBar v-if="pendingKind" variant="warn" :title="PENDING_TITLES[pendingKind]">
        <p>{{ pendingBody }}</p>
      </NoticeBar>
      <NoticeBar v-else-if="notice" variant="ok" :title="notice.title">{{ notice.message }}</NoticeBar>
      <NoticeBar v-else-if="panelError" variant="err">{{ panelError }}</NoticeBar>

      <dl class="kv">
        <dt>模板编号</dt>
        <dd class="num">{{ data.id }}</dd>
        <dt>名称</dt>
        <dd>{{ data.name }}</dd>
        <dt>类型</dt>
        <dd>{{ COURSE_KIND_LABELS[data.kind] }}</dd>
        <dt>默认时长</dt>
        <dd><span class="num">{{ data.durationMinutes }}</span> 分钟</dd>
        <dt>状态</dt>
        <dd><CourseStatusBadge :active="data.isActive" /></dd>
        <dt>课程说明</dt>
        <!-- 说明按填写时的换行显示；没有填写时显示占位符 -->
        <dd v-if="data.description" class="course-panel__desc">{{ data.description }}</dd>
        <dd v-else class="empty-cell">—</dd>
        <dt>创建时间</dt>
        <dd class="num">{{ formatDateTime(data.createdAt) }}</dd>
        <dt>更新时间</dt>
        <dd class="num">{{ formatDateTime(data.updatedAt) }}</dd>
      </dl>

      <div class="course-panel__actions">
        <!-- 模板写操作待核实时分区不显示；分区自己待核实时主按钮让给分区提示条里的「重新确认」。 -->
        <template v-if="pendingKind">
          <!-- 按结论切换主次，只换类名、按钮元素不重建（重建会让键盘焦点掉回页面）：没有结论与查询失败时主查「重新确认」；不一致说明上次写入没有生效，「重新提交」升为主；查不到说明这次写入没有落地，不提供「重新提交」（按钮保留、置禁用外观并说明原因），主按钮换成收起面板回列表核对。 -->
          <!-- 在途的按钮不用 disabled：真禁用会把键盘用户的焦点交回 body，查询或提交结束也不回来，点击由 refreshVerify、resubmit、close 开头的守卫拦住；「重新提交」查不到时同样置禁用外观并附 title 说明原因。 -->
          <button type="button" class="btn" :class="verifyNote === 'mismatch' || verifyNote === 'not-found' ? 'btn-secondary' : 'btn-primary'" :aria-disabled="busy ? 'true' : undefined" :aria-busy="busy ? 'true' : undefined" @click="refreshVerify">{{ verifying ? '正在查询…' : '重新确认' }}</button>
          <button type="button" class="btn" :class="verifyNote === 'mismatch' ? 'btn-primary' : 'btn-secondary'" :aria-disabled="(busy || verifyNote === 'not-found') ? 'true' : undefined" :aria-busy="busy ? 'true' : undefined" :title="verifyNote === 'not-found' ? '没有查到这个课程的档案，重新提交没有意义，请先返回列表核对。' : undefined" @click="resubmit">重新提交</button>
          <button v-if="verifyNote === 'not-found'" type="button" class="btn btn-primary" :aria-disabled="busy ? 'true' : undefined" :aria-busy="busy ? 'true' : undefined" @click="close">返回列表核对</button>
          <button type="button" class="btn btn-quiet" :aria-disabled="busy ? 'true' : undefined" :aria-busy="busy ? 'true' : undefined" @click="close">收起</button>
        </template>
        <template v-else>
          <!-- 已归档模板的恢复是唯一的正向动作，用主按钮；归档用红字次按钮，实色红只出现在确认对话框里 -->
          <button v-if="data.isActive" type="button" class="btn btn-danger" :disabled="writing" @click="askDialog('archive')">归档模板</button>
          <button v-else type="button" class="btn" :class="restorePrimary ? 'btn-primary' : 'btn-secondary'" :disabled="writing" @click="askDialog('restore')">恢复模板</button>
          <button ref="editButton" type="button" class="btn btn-secondary" :disabled="writing" @click="enterEdit">修改模板</button>
          <button type="button" class="btn btn-quiet" :disabled="writing" @click="close">收起</button>
        </template>
      </div>

      <!-- 标签分区在资料与动作之下、脚注之上；模板写操作待核实时（pendingKind）不显示。 -->
      <CourseTagSection
        v-if="!pendingKind"
        :course-id="props.courseId"
        :course-name="data.name"
        holds-primary
        @not-found="tagNotFound = true"
        @pending-change="tagPending = $event"
      />

      <p class="footnote">时间按浏览器时区显示。</p>
    </template>
  </section>

  <!-- 编辑态整块替换查看态：类型是只读输入框，三个输入与新建面板共用同一组校验 -->
  <form v-else ref="editFormEl" class="sheet form course-edit" novalidate aria-labelledby="course-edit-title" @submit.prevent="submitEdit">
    <h2 id="course-edit-title" class="section-title" tabindex="-1">修改课程模板</h2>
    <NoticeBar v-if="editFormError" variant="err">{{ editFormError }}</NoticeBar>
    <p class="form__legend">带 * 的为必填项</p>
    <CourseInputFields :values="editValues" :errors="editErrors" :readonly="saving" @update:values="updateEditValues" />
    <div class="form__actions">
      <button type="button" class="btn btn-secondary" :disabled="saving" @click="cancelEdit">取消</button>
      <button type="submit" class="btn btn-primary" :disabled="saving">{{ saving ? '正在保存…' : '保存' }}</button>
    </div>
    <p class="footnote">修改只影响之后的排课，已有课次的时间与时长不变。</p>
  </form>

  <ConfirmDialog
    v-if="dialogKind"
    v-model:open="dialogOpen"
    :title="dialog.title"
    :message="dialog.message"
    :confirm-label="dialog.confirmLabel"
    :danger="dialog.danger"
    @confirm="onDialogConfirm"
  />
</template>
<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import ConfirmDialog from '../../../../shared/components/ConfirmDialog.vue'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../../shared/components/NoticeBar.vue'
import { ApiError, invalidFields, isUnknownOutcome, loadFailureMessage } from '../../../../shared/api/errors'
import type { EntityId } from '../../../../shared/api/types'
import { formatDateTime } from '../../../../shared/format'
import { revealThenFocus } from '../../../../shared/focus'
import { useAppContext } from '../../../../app/context'
import { COURSE_KIND_LABELS, isCourseView, useCourseApi, type CourseInput, type CourseView } from '../api'
import { normalizeCourseInput, type CourseFormErrors, type CourseFormValues } from '../validation'
import CourseInputFields from './CourseInputFields.vue'
import CourseStatusBadge from './CourseStatusBadge.vue'
import CourseTagSection from './CourseTagSection.vue'

/** 详情面板的两种模式：view 查看资料与操作，edit 整块换成修改表单。 */
type Mode = 'view' | 'edit'
/** 结果待核实的写操作：修改比对提交的输入，归档与恢复比对目标状态。 */
type PendingKind = 'update' | 'archive' | 'restore'
/** 待核实提示条的说明：unchecked 刚进入，querying 正在核实，mismatch 查到但与目标不一致，not-found 查不到，failed 查询本身失败。 */
type VerifyNote = 'unchecked' | 'querying' | 'mismatch' | 'not-found' | 'failed'
/** 面板里的三种确认对话框：归档、恢复与放弃已修改的内容。 */
type DialogKind = 'archive' | 'restore' | 'discard'

const PENDING_TITLES: Record<PendingKind, string> = {
  update: '修改结果待核实',
  archive: '归档结果待核实',
  restore: '恢复结果待核实',
}

const props = defineProps<{ courseId: EntityId; initialNotice?: { title: string; message: string } | null }>()
const emit = defineEmits<{ close: []; 'refresh-list': [] }>()

const api = useCourseApi()
const queryClient = useQueryClient()
const { auth } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页并清空缓存，所以账号只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'

const mode = ref<Mode>('view')
/** 创建成功转入详情时由页面带进来的一条成功提示（标题「模板已创建」），之后的提示由面板自己产生。 */
const notice = ref<{ title: string; message: string } | null>(props.initialNotice ?? null)
const panelError = ref<string | null>(null)
/** 标签分区是否处于结果待核实：待核实时分区持有页面的主按钮，「恢复模板」降为次按钮。 */
const tagPending = ref(false)
/** 标签接口返回 404（模板不存在或越权）：整个面板转「没有找到这个模板」。 */
const tagNotFound = ref(false)

// useQuery 返回一组 ref，解构后在模板里直接使用；查询键带上当前账号，取消信号交给接口适配。
const { data, isPending, isError, error, refetch } = useQuery({
  queryKey: computed(() => ['course', owner, props.courseId]),
  queryFn: ({ queryKey, signal }) => api.getCourse(queryKey[2] as EntityId, signal),
})

/** 后端对「模板不存在」和「越权查看」统一返回 404（不泄露模板是否存在）。 */
const notFound = computed(() => isError.value && error.value instanceof ApiError && error.value.status === 404)

// ===== 结果待核实（修改、归档、恢复共用一套核实流程） =====

const pendingKind = ref<PendingKind | null>(null)
/** 修改待核实时要核对的提交输入；归档恢复只用 pendingTarget。 */
const pendingInput = ref<CourseInput | null>(null)
const verifyNote = ref<VerifyNote>('unchecked')

// 模板写操作进入待核实时标签分区被卸载，收不到它离开待核实的通知，这里直接重置主按钮让渡状态。
watch(pendingKind, value => { if (value) tagPending.value = false })

const verifying = computed(() => verifyNote.value === 'querying')
const busy = computed(() => verifying.value || saving.value || writing.value)
/** 已归档模板的恢复是查看态的主按钮；模板写操作或标签分区待核实时，主按钮让给提示条里的「重新确认」。 */
const restorePrimary = computed(() => mode.value === 'view' && data.value !== undefined && !data.value.isActive && !pendingKind.value && !tagPending.value)

const pendingBody = computed(() => {
  switch (verifyNote.value) {
    case 'unchecked': return '上次提交没有收到明确结果。请先重新确认，再决定是否重新提交。'
    case 'querying': return '正在查询课程模板…'
    case 'mismatch':
      if (pendingKind.value === 'update') return '刚刚查询过，资料还是修改前的内容。要改就点「重新提交」。'
      if (pendingKind.value === 'archive') return '刚刚查询过，这个模板仍是启用状态。要归档就点「重新提交」。'
      return '刚刚查询过，这个模板仍是已归档状态。要恢复就点「重新提交」。'
    case 'not-found': return '没有查到这个课程模板，这次写入没有落地。点「返回列表核对」收起面板，在列表里核对。'
    case 'failed': return '暂时无法查询，请稍后再点「重新确认」。'
  }
})

function startPending(kind: PendingKind): void {
  // 修改的待核实从编辑态进入：退出编辑态显示资料，资料保持只读。
  mode.value = 'view'
  pendingKind.value = kind
  verifyNote.value = 'unchecked'
}

function enterUpdatePending(input: CourseInput): void {
  startPending('update')
  pendingInput.value = input
  void verifyTarget()
}

function enterStatusPending(kind: 'archive' | 'restore'): void {
  startPending(kind)
  void verifyTarget()
}

/** 名称与说明都按「去空白、纯空白算没填」的同一规则比对，避免服务端保留原样空白时误判不一致。 */
function sameText(a: string | null, b: string | null): boolean {
  const left = a !== null && a.trim() !== '' ? a.trim() : null
  const right = b !== null && b.trim() !== '' ? b.trim() : null
  return left === right
}

function matchesTarget(course: CourseView, kind: PendingKind): boolean {
  if (kind === 'archive') return course.isActive === false
  if (kind === 'restore') return course.isActive === true
  const input = pendingInput.value
  if (!input) return false
  return sameText(course.name, input.name) && sameText(course.description, input.description) && course.durationMinutes === input.durationMinutes
}

/** 按模板编号重新查询一次详情（绕过 30 秒新鲜期），与目标比对后确认成功或停在待核实。 */
async function verifyTarget(): Promise<void> {
  const kind = pendingKind.value
  if (!kind || verifying.value) return
  notice.value = null
  panelError.value = null
  verifyNote.value = 'querying'
  try {
    // 核实查询用独立的键：复用详情键的话，查不到（404）会把错误写进同一条缓存，
    // 正在观察详情的 useQuery 会被连带打成 404 错误态，整个面板被替换，停不到待核实。
    // 核实是一次性的主动查询，离线时不挂起等联网，直接落到「暂时无法查询」。
    const course = await queryClient.fetchQuery({
      queryKey: ['course', owner, props.courseId, 'verify'],
      queryFn: ({ signal }) => api.getCourse(props.courseId, signal),
      staleTime: 0,
      retry: false,
      networkMode: 'always',
    })
    // 2xx 但响应体不是课程模板：这次查询不算数，按查询失败处理，停在待核实。
    if (!isCourseView(course)) {
      verifyNote.value = 'failed'
      return
    }
    queryClient.setQueryData(['course', owner, props.courseId], course)
    if (matchesTarget(course, kind)) concludePending(course, kind)
    else verifyNote.value = 'mismatch'
  } catch (cause) {
    verifyNote.value = cause instanceof ApiError && cause.status === 404 ? 'not-found' : 'failed'
  }
}

/** 核实确认写入已生效：按操作给成功提示条，通知页面让列表缓存失效。 */
function concludePending(course: CourseView, kind: PendingKind): void {
  queryClient.setQueryData(['course', owner, props.courseId], course)
  emit('refresh-list')
  if (kind === 'update') {
    notice.value = { title: '模板已保存', message: `「${course.name}」的资料已保存。之后的排课按新的内容，已有课次的时间与时长不变。` }
    void nextTick(() => editButton.value?.focus())
  } else if (kind === 'archive') {
    notice.value = { title: '模板已归档', message: `「${course.name}」已归档，不能再据此新排课；之后可以恢复。` }
  } else {
    notice.value = { title: '模板已恢复', message: `「${course.name}」已恢复，可以重新据此排课。` }
  }
  pendingKind.value = null
  pendingInput.value = null
}

/** 「重新提交」：修改用同一份输入再发一次 PUT，归档恢复用同一个目标状态再发一次，两者都幂等。 */
async function resubmit(): Promise<void> {
  const kind = pendingKind.value
  if (!kind || busy.value) return
  if (kind === 'update') {
    const input = pendingInput.value
    if (input) await sendUpdate(input)
    return
  }
  await sendActive(kind === 'restore')
}

async function refreshVerify(): Promise<void> {
  if (!pendingKind.value || busy.value) return
  await verifyTarget()
}

// ===== 修改模板（编辑态） =====

const saving = ref(false)
const editButton = ref<HTMLButtonElement | null>(null)
const editFormEl = ref<HTMLFormElement | null>(null)
const editValues = reactive<CourseFormValues>({ name: '', description: '', durationMinutes: '' })
/** 进入编辑态时预填的原值；「取消」用它判断有没有改动。 */
let editOriginal: CourseFormValues = { name: '', description: '', durationMinutes: '' }
const editErrors = reactive<CourseFormErrors>({})
const editFormError = ref<string | null>(null)

// 用户改动了某个字段，这个字段上的错误说明就不再对应输入内容，先清掉；表单顶部的说明留到下次提交时更新。
watch(() => editValues.name, () => { delete editErrors.name })
watch(() => editValues.description, () => { delete editErrors.description })
watch(() => editValues.durationMinutes, () => { delete editErrors.durationMinutes })

function updateEditValues(next: CourseFormValues): void {
  Object.assign(editValues, next)
}

function clearEditErrors(): void {
  delete editErrors.name
  delete editErrors.description
  delete editErrors.durationMinutes
  editFormError.value = null
}

function editDirty(): boolean {
  return editValues.name !== editOriginal.name
    || editValues.description !== editOriginal.description
    || editValues.durationMinutes !== editOriginal.durationMinutes
}

function enterEdit(): void {
  const course = data.value
  if (!course || writing.value) return
  notice.value = null
  panelError.value = null
  // 编辑态替换查看态时标签分区被卸载，收不到它离开待核实的通知，这里直接重置主按钮让渡状态。
  tagPending.value = false
  editOriginal = { name: course.name, description: course.description ?? '', durationMinutes: String(course.durationMinutes) }
  Object.assign(editValues, editOriginal)
  clearEditErrors()
  mode.value = 'edit'
  // 「修改模板」按钮随查看态一起消失了，把焦点移到课程名称输入框，不让它掉到页面顶部。
  // 从已滚动的列表进来时输入框可能已在视口内但被吸顶顶栏盖住，聚焦滚动这时不滚：先按表单的 scroll-margin-top 滚到顶栏下方，再不滚动地聚焦。
  void nextTick(() => {
    const form = editFormEl.value
    const nameInput = form?.querySelector<HTMLInputElement>('input[name="name"]')
    if (form && nameInput) revealThenFocus(form, nameInput)
  })
}

function exitEdit(): void {
  mode.value = 'view'
  clearEditErrors()
  // 「放弃修改」的「取消」按钮随编辑表单卸载，焦点会掉到 body：与打开详情时一样交还给面板标题。
  void nextTick(() => {
    const title = document.getElementById('course-detail-title')
    title?.focus()
    title?.scrollIntoView({ block: 'nearest' })
  })
}

async function submitEdit(): Promise<void> {
  if (saving.value) return
  clearEditErrors()
  const normalized = normalizeCourseInput(editValues)
  // 前端校验不通过时不发请求，输入保留，焦点不移走。
  if (normalized.input === null) {
    Object.assign(editErrors, normalized.errors)
    // 校验失败时把第一个出错字段所在的整块（标签、输入框、错误说明）滚到视口中部：滚到字段本身会被吸顶顶栏盖住。
    void nextTick(() => {
      const field = (['name', 'description', 'durationMinutes'] as const).find(key => normalized.errors[key])
      if (field) editFormEl.value?.querySelector(`[name="${field}"]`)?.closest('.field')?.scrollIntoView({ block: 'center' })
    })
    return
  }
  await sendUpdate(normalized.input)
}

async function sendUpdate(input: CourseInput): Promise<void> {
  notice.value = null
  panelError.value = null
  saving.value = true
  try {
    const course = await api.updateCourse(props.courseId, input)
    // 2xx 但响应体不是课程模板：结果按未知处理，停在待核实。
    if (!isCourseView(course)) {
      enterUpdatePending(input)
      return
    }
    updateSucceeded(course)
  } catch (cause) {
    handleUpdateError(cause, input)
  } finally {
    saving.value = false
  }
}

/** 修改成功：详情缓存写入服务端返回的模板，回到查看态，焦点回到「修改模板」按钮。 */
function updateSucceeded(course: CourseView): void {
  pendingKind.value = null
  pendingInput.value = null
  mode.value = 'view'
  queryClient.setQueryData(['course', owner, props.courseId], course)
  emit('refresh-list')
  notice.value = { title: '模板已保存', message: `「${course.name}」的资料已保存。之后的排课按新的内容，已有课次的时间与时长不变。` }
  void nextTick(() => editButton.value?.focus())
}

function handleUpdateError(cause: unknown, input: CourseInput): void {
  // 接口适配把请求失败都包成 ApiError；走到这里的是意料之外的异常，结果同样按未知处理。
  if (!(cause instanceof ApiError)) {
    enterUpdatePending(input)
    return
  }
  // 结果未知（网络错误、超时、503 verify）：不自动重发，先按模板编号核实。
  if (isUnknownOutcome(cause)) {
    enterUpdatePending(input)
    return
  }
  // 401 由全局处理器回登录页。
  if (cause.status === 401) return
  // 目标模板不存在：切回查看态再重新拉详情，让查看态里的「没有找到这个模板」渲染出来。
  if (cause.status === 404) {
    mode.value = 'view'
    void refetch()
    return
  }
  // 明确被拒绝（422 / 403 等）：留在编辑态，行内错误对应输入框，其余显示在表单顶部。
  pendingKind.value = null
  mode.value = 'edit'
  const fields = cause.status === 422 ? invalidFields(cause) : []
  const inline: Array<'name' | 'description' | 'durationMinutes'> = []
  for (const field of fields) {
    if (field === 'name' || field === 'description' || field === 'durationMinutes') {
      editErrors[field] = cause.payload.message
      inline.push(field)
    }
  }
  if (fields.length === 0 || inline.length !== fields.length) editFormError.value = cause.payload.message
}

function cancelEdit(): void {
  if (saving.value) return
  // 三个输入都没改动时直接回到查看态；有改动时先确认。
  if (!editDirty()) {
    exitEdit()
    return
  }
  askDialog('discard')
}

// ===== 归档与恢复 =====

const writing = ref(false)

async function sendActive(target: boolean): Promise<void> {
  notice.value = null
  panelError.value = null
  writing.value = true
  try {
    const course = await api.setCourseActive(props.courseId, target)
    // 2xx 但响应体不是课程模板：结果按未知处理，停在待核实。
    if (!isCourseView(course)) {
      enterStatusPending(target ? 'restore' : 'archive')
      return
    }
    activeSucceeded(course, target)
  } catch (cause) {
    handleStatusError(cause, target)
  } finally {
    writing.value = false
  }
}

/** 归档与恢复成功（含同状态重复提交返回当前模板）：按返回的模板显示，提示条按动作给文案。 */
function activeSucceeded(course: CourseView, target: boolean): void {
  pendingKind.value = null
  queryClient.setQueryData(['course', owner, props.courseId], course)
  emit('refresh-list')
  notice.value = target
    ? { title: '模板已恢复', message: `「${course.name}」已恢复，可以重新据此排课。` }
    : { title: '模板已归档', message: `「${course.name}」已归档，不能再据此新排课；之后可以恢复。` }
}

function handleStatusError(cause: unknown, target: boolean): void {
  const kind: 'archive' | 'restore' = target ? 'restore' : 'archive'
  if (!(cause instanceof ApiError)) {
    enterStatusPending(kind)
    return
  }
  if (isUnknownOutcome(cause)) {
    enterStatusPending(kind)
    return
  }
  if (cause.status === 401) return
  if (cause.status === 404) {
    void refetch()
    return
  }
  // 403 与其他 4xx：顶部显示后端说明原文，状态不变。
  panelError.value = cause.payload.message
}

// ===== 确认对话框（归档、恢复、放弃修改） =====

const dialogKind = ref<DialogKind | null>(null)
const dialogOpen = ref(false)

const dialog = computed(() => {
  const course = data.value
  if (dialogKind.value === 'archive') {
    return {
      title: '归档模板？',
      message: course ? `将归档「${course.name}」（模板编号 ${course.id}）。归档后不能再据此新排课，已有课次与预约保留；之后可以恢复。` : '',
      confirmLabel: '确认归档',
      danger: true,
    }
  }
  if (dialogKind.value === 'restore') {
    return {
      title: '恢复模板？',
      message: course ? `将恢复「${course.name}」（模板编号 ${course.id}）。恢复后可以重新据此排课。` : '',
      confirmLabel: '确认恢复',
      danger: false,
    }
  }
  return {
    title: '放弃已修改的内容？',
    message: '名称、说明和默认时长还没有保存，回到模板详情后需要重新填写。',
    confirmLabel: '放弃修改',
    danger: true,
  }
})

function askDialog(kind: DialogKind): void {
  dialogKind.value = kind
  dialogOpen.value = true
}

function onDialogConfirm(): void {
  const kind = dialogKind.value
  if (kind === 'archive') void sendActive(false)
  else if (kind === 'restore') void sendActive(true)
  else exitEdit()
}

// 对话框被关闭（Esc、点遮罩、「取消」）时只关掉，不做动作。
watch(dialogOpen, open => { if (!open) dialogKind.value = null })

// ===== 收起与返回列表 =====

function backToList(): void {
  // 让列表缓存与这条详情缓存失效，收起面板后重新打开时看到的是最新资料。
  void queryClient.invalidateQueries({ queryKey: ['course', owner, props.courseId] })
  emit('refresh-list')
  emit('close')
}

function close(): void {
  // aria-disabled 不拦点击：查询或提交在途时收起会把还在等结果的提示条连同面板一起卸掉，这里守住。
  if (busy.value) return
  // 待核实时收起不弹确认（重新提交是幂等的），但要让两条缓存失效，再打开时看到的是最新资料。
  if (pendingKind.value) {
    void queryClient.invalidateQueries({ queryKey: ['course', owner, props.courseId] })
    emit('refresh-list')
  }
  emit('close')
}

defineExpose({
  focusPanel: () => {
    // 打开面板时同样先滚到顶栏下方再聚焦：焦点滚动不管吸顶顶栏，标题贴视口顶时面板上沿会被盖住。
    const title = document.getElementById('course-detail-title')
    const panel = title?.closest<HTMLElement>('.course-panel')
    if (title && panel) revealThenFocus(panel, title)
  },
  // 页面在点行与「新建模板」前检查：保存、归档、恢复或核实在途时不切换目标，与面板内按钮的禁用一致。
  isBusy: busy,
})
</script>
