<template>
  <section v-if="mode !== 'edit'" ref="root" class="sheet coach-panel" aria-labelledby="coach-detail-title">
    <h2 id="coach-detail-title" ref="heading" class="sr-only" tabindex="-1">教练详情</h2>
    <LoadingState v-if="isPending" message="正在加载教练资料…" />
    <ErrorState
      v-else-if="notFound"
      title="没有找到这位教练"
      message="这位教练的档案不存在，请从列表重新进入。"
    >
      <template #actions>
        <button type="button" class="btn btn-secondary" @click="backToList">返回列表</button>
      </template>
    </ErrorState>
    <!-- 还没有任何资料（首次加载或换目标后）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !data"
      title="教练资料加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 已有资料后的后台刷新失败：保留下方资料，只在上方补原因与重试入口 -->
      <ErrorState
        v-if="isError"
        title="教练资料刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <NoticeBar v-if="notice" :variant="notice.variant" :title="notice.title">
        <p v-if="notice.message">{{ notice.message }}</p>
      </NoticeBar>
      <!-- 写操作结果待核实：有教练编号可以核实，比对查到的资料与提交的目标 -->
      <NoticeBar v-else-if="pendingVerify" variant="warn" :title="verifyTitle">
        <p>{{ verifyMessage }}</p>
        <!-- 按钮的 DOM 顺序固定，主次只换类名；不适用的结论下「重新提交」禁用而不是移除，结论切换时键盘焦点不会因重建掉回页面 -->
        <template #actions>
          <!-- 核实期间不禁用这个按钮：verifyOnce 入口的在途守卫已经挡住重复查询，而禁用会丢掉
               进入待核实时放到按钮上的焦点（禁用中的元素不能聚焦，聚焦中的元素被禁用时焦点掉回页面）；
               在途与不可用状态用 aria 标注传达，按钮保持可聚焦、可被读屏定位 -->
          <button ref="verifyButton" type="button" class="btn" :class="verifyPrimary ? 'btn-primary' : 'btn-secondary'" :aria-busy="verifyChecking" :aria-disabled="verifyChecking" @click="verifyOnce()">
            {{ verifyChecking ? '正在查询…' : '重新确认' }}
          </button>
          <button type="button" class="btn" :class="resubmitPrimary ? 'btn-primary' : 'btn-secondary'" :aria-disabled="resubmitBlocked" :title="resubmitBlocked ? '这次写入没有落地，没有可重新提交的内容' : undefined" @click="resubmitPending">重新提交</button>
          <button v-if="verifyNote === 'notFound'" type="button" class="btn btn-primary" @click="backToList">返回列表核对</button>
        </template>
      </NoticeBar>

      <dl class="kv">
        <dt>教练编号</dt>
        <dd class="num">{{ data.id }}</dd>
        <dt>姓名</dt>
        <dd>{{ data.name }}</dd>
        <!-- 详情给管理员看完整号码；列表里的脱敏只是列表口径 -->
        <dt>联系方式</dt>
        <dd :class="data.phone ? 'num' : 'empty-cell'">{{ data.phone ?? '—' }}</dd>
        <dt>状态</dt>
        <dd><CoachStatusBadge :active="data.isActive" /></dd>
        <dt>建档时间</dt>
        <dd class="num">{{ formatDateTime(data.createdAt) || '—' }}</dd>
        <dt>更新时间</dt>
        <dd class="num">{{ formatDateTime(data.updatedAt) || '—' }}</dd>
      </dl>
      <div v-if="!pendingVerify" class="coach-panel__actions">
        <!-- 「恢复教练」是停用教练详情里唯一的正向动作，做主按钮；「停用教练」是破坏性动作，用红字次按钮；实色红只出现在确认对话框里 -->
        <button v-if="data.isActive" ref="activeButton" type="button" class="btn btn-danger" :disabled="busy" @click="askDeactivate">停用教练</button>
        <button v-else ref="activeButton" type="button" class="btn btn-primary" :disabled="busy" @click="askActivate">恢复教练</button>
        <button ref="editButton" type="button" class="btn btn-secondary" :disabled="busy" @click="startEdit">修改资料</button>
        <button type="button" class="btn btn-quiet" @click="requestClose">收起</button>
      </div>
      <div v-else class="coach-panel__actions">
        <button type="button" class="btn btn-quiet" @click="requestClose">收起</button>
      </div>
    </template>
  </section>

  <!-- 编辑态：查看态整块换成表单，预填当前值（原样，不去空白） -->
  <form v-else ref="root" class="sheet form coach-edit" novalidate aria-labelledby="coach-edit-title" @submit.prevent="save">
    <h2 id="coach-edit-title" ref="heading" class="sr-only" tabindex="-1">修改教练资料</h2>
    <!-- 顶部错误提示条可以承接焦点：只在表单顶部有说明（422 字段对不上输入框等）时出现 -->
    <div v-if="formError" ref="formNotice" class="coach-form__notice" tabindex="-1">
      <NoticeBar variant="err">{{ formError }}</NoticeBar>
    </div>
    <div class="coach-form__main">
      <p class="form__legend">带 * 的为必填项</p>
      <CoachInputFields ref="fields" :model-value="draft" :errors="errors" :readonly="saving" @update:model-value="patchDraft" />
      <div class="form__actions">
        <button type="button" class="btn btn-secondary" :disabled="saving" @click="cancelEdit">取消</button>
        <button type="submit" class="btn btn-primary" :disabled="saving">{{ saving ? '正在保存…' : '保存' }}</button>
      </div>
    </div>
    <!-- 宽屏下的右列说明，按编辑场景写；窄屏单列时排在表单之后 -->
    <aside class="coach-form__aside">
      <p class="footnote">本次只改姓名与联系方式，教练编号不变。</p>
      <p class="footnote">保存成功后，详情与列表一起更新。</p>
    </aside>
  </form>

  <ConfirmDialog
    v-if="confirmation"
    v-model:open="confirmationOpen"
    :title="confirmation.title"
    :message="confirmation.message"
    :confirm-label="confirmation.confirmLabel"
    :danger="confirmation.danger"
    @confirm="runConfirmation"
  />
</template>
<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import ConfirmDialog from '../../../../shared/components/ConfirmDialog.vue'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../../shared/components/NoticeBar.vue'
import { ApiError, invalidFields, isUnknownOutcome, loadFailureMessage } from '../../../../shared/api/errors'
import type { EntityId } from '../../../../shared/api/types'
import { formatDateTime } from '../../../../shared/format'
import { isCoachView, useCoachApi, type CoachInput, type CoachView } from '../api'
import CoachInputFields from './CoachInputFields.vue'
import CoachStatusBadge from './CoachStatusBadge.vue'
import { normalizeCoachInput, type CoachFormErrors } from '../validation'

/** 修改与启停的结果待核实各自要记的东西：修改比提交的输入，启停比目标状态。 */
type VerifyKind = 'update' | 'activate' | 'deactivate'

const props = withDefaults(defineProps<{
  coachId: EntityId
  /** 打开面板时带的初始提示：建档成功直接落到详情时显示「教练已建档」，换目标或操作后清空。 */
  initialNotice?: { variant: 'ok' | 'err'; title: string; message?: string } | null
}>(), { initialNotice: null })
const emit = defineEmits<{ close: [] }>()

const api = useCoachApi()
const queryClient = useQueryClient()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号只在 setup 读一次。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

// 查询键放在 computed 里引用 props：直接写 props.coachId 取的是 setup 时的快照，换目标后不会重新请求。
// 换目标会重新求值出新的数组引用，写操作与核实据此用引用比对判断「还是发请求时的那位教练吗」。
const queryKey = computed(() => ['coach', owner, props.coachId])
const { data, isPending, isError, error, refetch } = useQuery({
  queryKey,
  queryFn: ({ queryKey: key, signal }) => api.getCoach(key[2] as EntityId, signal),
})

/** 后端对「不存在」和「非管理员查停用的教练」统一返回 404，页面按同一种展示。只在还没有资料可显示时用替换式；已有资料后的 404（档案被删）保留资料，由待核实或刷新失败的提示说明。 */
const notFound = computed(() => isError.value && data.value === undefined && error.value instanceof ApiError && error.value.status === 404)

const mode = ref<'view' | 'edit'>('view')
/** 顶部提示条：建档落地的初始提示、成功（保存、停用、恢复）与失败（409 处理要求、403 等）共用，保留到下一次操作或面板关闭。 */
const notice = ref<{ variant: 'ok' | 'err'; title: string; message?: string } | null>(props.initialNotice)
const pendingVerify = ref<{ kind: VerifyKind; input: CoachInput | null; target: boolean | null } | null>(null)
const verifyNote = ref<'unchecked' | 'checking' | 'mismatch' | 'notFound' | 'failed'>('unchecked')
/** 待核实按钮的主次跟着结论走：「不一致」把主按钮换成「重新提交」、「查不到」换成「返回列表核对」；
    其余（还没查、查询中、查询失败）主按钮都是「重新确认」，它始终保留。 */
const resubmitPrimary = computed(() => verifyNote.value === 'mismatch')
const verifyPrimary = computed(() => !resubmitPrimary.value && verifyNote.value !== 'notFound')
/** 「查不到」的结论下「重新提交」不可用：这次写入没有落地，没有可重新提交的内容；按钮保留并用 aria-disabled
    标注（不用原生 disabled，避免键盘焦点因禁用掉回页面），悬浮说明写明原因，入口按同一条件挡住点击。 */
const resubmitBlocked = computed(() => verifyNote.value === 'notFound')
const verifyChecking = ref(false)
const saving = ref(false)
const setting = ref(false)
const busy = computed(() => saving.value || setting.value)

const draft = reactive({ name: '', phone: '' })
// 输入框组件按「整份值」发出更新，这里落回两个字段：draft 是 const reactive，整体替换会丢掉响应性。
function patchDraft(value: { name: string; phone: string }): void {
  draft.name = value.name
  draft.phone = value.phone
}
const original = reactive({ name: '', phone: '' })
const errors = reactive<CoachFormErrors>({})
const formError = ref<string | null>(null)
/** 编辑表单有未保存的改动：点「取消」先弹确认。 */
const dirty = computed(() => mode.value === 'edit' && (draft.name !== original.name || draft.phone !== original.phone))

// 换目标教练时清掉上一位的提示、命令、编辑状态与在途标志；在途请求回来后按发请求时的键比对丢弃。
watch(() => props.coachId, () => {
  mode.value = 'view'
  notice.value = null
  pendingVerify.value = null
  verifyNote.value = 'unchecked'
  saving.value = false
  setting.value = false
  verifyChecking.value = false
  clearErrors()
})

// 用户改动了某个字段，这个字段上的错误说明就不再对应输入内容，先清掉。
watch(() => draft.name, () => { delete errors.name })
watch(() => draft.phone, () => { delete errors.phone })

function clearErrors(): void {
  delete errors.name
  delete errors.phone
  formError.value = null
}

/** 写成功后的统一处理：详情缓存写入服务端返回的档案、列表缓存失效重取、回查看态并提示。 */
function applied(view: CoachView, entry: { title: string; message?: string }): void {
  queryClient.setQueryData(['coach', owner, view.id], view)
  void queryClient.invalidateQueries({ queryKey: ['coaches', owner] })
  notice.value = { variant: 'ok', ...entry }
  pendingVerify.value = null
  verifyNote.value = 'unchecked'
  mode.value = 'view'
  // 保存成功回到查看态后焦点回到「修改资料」按钮：它刚随查看态一起重新出现。
  void nextTick(() => editButton.value?.focus())
}

/** 换目标后迟到的成功只走缓存这一半：详情缓存写入服务端返回的档案、列表缓存失效重取。
    不给当前面板提示、不进待核实、不动焦点——那些属于换目标后的新一轮交互。 */
function cacheRemotely(view: CoachView): void {
  queryClient.setQueryData(['coach', owner, view.id], view)
  void queryClient.invalidateQueries({ queryKey: ['coaches', owner] })
}

/** 意料之外的异常与 5xx / verify 都按结果未知处理；401 由全局处理器回登录页。 */
function handleWriteError(error: unknown, handlers: { unknown: () => void; rejected: (error: ApiError) => void }): void {
  if (!(error instanceof ApiError)) {
    handlers.unknown()
    return
  }
  if (isUnknownOutcome(error)) {
    handlers.unknown()
    return
  }
  if (error.status === 401) return
  handlers.rejected(error)
}

// ===== 编辑 =====

function startEdit(): void {
  if (!data.value) return
  original.name = data.value.name
  original.phone = data.value.phone ?? ''
  draft.name = data.value.name
  draft.phone = data.value.phone ?? ''
  clearErrors()
  mode.value = 'edit'
  // 「修改资料」按钮随查看态一起消失，焦点主动移到姓名输入，不掉到页面顶部。
  void nextTick(() => fields.value?.focusName())
}

function cancelEdit(): void {
  if (!dirty.value) {
    mode.value = 'view'
    void nextTick(() => editButton.value?.focus())
    return
  }
  askConfirm({
    title: '放弃已修改的内容？',
    message: '姓名和联系方式还没有保存，回到资料页后需要重新填写。',
    confirmLabel: '放弃修改',
    danger: true,
    action: () => {
      mode.value = 'view'
      void nextTick(() => editButton.value?.focus())
    },
  })
}

async function save(): Promise<void> {
  if (saving.value) return
  clearErrors()
  const normalized = normalizeCoachInput({ ...draft })
  if (!normalized.input) {
    Object.assign(errors, normalized.errors)
    return
  }
  await sendUpdate(normalized.input)
}

async function sendUpdate(input: CoachInput): Promise<void> {
  // 发请求前记下查询键；await 期间换了目标教练，迟到的结果属于上一位，直接丢弃。
  const key = queryKey.value
  saving.value = true
  try {
    const view = await api.updateCoach(props.coachId, input)
    if (queryKey.value !== key) {
      // 迟到的成功属于上一位教练：写入已经落在服务端，只把它的详情缓存与列表失效补上，
      // 提示、模式、焦点与在途标志都归当前面板，不碰。
      if (isCoachView(view)) cacheRemotely(view)
      return
    }
    // 2xx 但响应体不是教练档案：结果按未知处理，不能带着它进成功态。
    if (!isCoachView(view)) {
      enterVerify('update', { input })
      return
    }
    applied(view, { title: '教练资料已保存' })
  } catch (writeError) {
    if (queryKey.value !== key) return
    handleWriteError(writeError, {
      unknown: () => enterVerify('update', { input }),
      rejected: rejectEdit,
    })
  } finally {
    // 只在目标没换时清在途标志：换目标后标志已归新面板，迟到返回不能误清它。
    if (queryKey.value === key) saving.value = false
  }
}

/** 明确被拒绝（403、422）：表单留在编辑态，输入保留。保存按钮在请求期间被禁用、焦点已掉到页面，
    失败后把焦点移到出错的输入（行内错误时）或表单顶部的提示条，不让焦点停在页面顶部。 */
function rejectEdit(writeError: ApiError): void {
  const fieldNames = writeError.status === 422 ? invalidFields(writeError) : []
  const inline: Array<'name' | 'phone'> = []
  for (const field of fieldNames) {
    if (field === 'name' || field === 'phone') {
      errors[field] = writeError.payload.message
      inline.push(field)
    }
  }
  // 422 且每个字段都对得上输入框时只显示行内错误；其余情况在表单顶部显示后端说明。
  if (fieldNames.length === 0 || inline.length !== fieldNames.length) formError.value = writeError.payload.message
  void nextTick(() => {
    // 管理员已把焦点移到面板外（例如侧栏）就不拉回：迟到的失败不抢焦点。
    if (!canTakeFocus()) return
    if (inline.length > 0) fields.value?.focusField(inline[0])
    else formNotice.value?.focus({ preventScroll: true })
  })
}

// ===== 停用与恢复 =====

function askDeactivate(): void {
  const coach = data.value
  if (!coach) return
  askConfirm({
    title: '停用教练？',
    message: `将停用${coach.name}（教练编号 ${coach.id}）。停用后不能再给他排新课，已有的课次记录保留；之后可以恢复。`,
    confirmLabel: '确认停用',
    danger: true,
    action: () => void sendActive(false),
  })
}

function askActivate(): void {
  const coach = data.value
  if (!coach) return
  askConfirm({
    title: '恢复教练？',
    message: `将恢复${coach.name}（教练编号 ${coach.id}）。恢复后可以重新给他排课。`,
    confirmLabel: '确认恢复',
    danger: false,
    action: () => void sendActive(true),
  })
}

async function sendActive(isActive: boolean): Promise<void> {
  const kind: VerifyKind = isActive ? 'activate' : 'deactivate'
  // 发请求前记下查询键；await 期间换了目标教练，迟到的结果属于上一位，直接丢弃。
  const key = queryKey.value
  setting.value = true
  try {
    const view = await api.setCoachActive(props.coachId, isActive)
    if (queryKey.value !== key) {
      // 迟到的成功属于上一位教练：写入已经落在服务端，只把它的详情缓存与列表失效补上。
      if (isCoachView(view)) cacheRemotely(view)
      return
    }
    if (!isCoachView(view)) {
      enterVerify(kind, { target: isActive })
      return
    }
    applied(view, isActive
      ? { title: '教练已恢复', message: `${view.name}已恢复，可以重新给他排课。` }
      : { title: '教练已停用', message: `${view.name}已停用，不能再给他排新课；之后可以恢复。` })
  } catch (writeError) {
    if (queryKey.value !== key) return
    // 仍有未结束课次：状态不变，提示处理要求；第一句是后端说明原文，第二句是处理要求。
    if (writeError instanceof ApiError && writeError.status === 409) {
      const reason = writeError.payload.message.endsWith('。') ? writeError.payload.message : `${writeError.payload.message}。`
      notice.value = {
        variant: 'err',
        title: '不能停用这位教练',
        message: `${reason}请先到排课管理取消或结束这些课次，再回来停用。`,
      }
      void refetch()
      // 按钮在请求期间被禁用、确认框关闭时焦点已掉到页面；提示出现后把焦点放回动作按钮。
      // 管理员已把焦点移到面板外（例如侧栏）就不拉回。
      void nextTick(() => { if (canTakeFocus()) activeButton.value?.focus() })
      return
    }
    // 404：重新拉详情，展示按 notFound 规则定——还没有资料时面板整个换成「没有找到这位教练」，
    // 已有资料则保留资料、只在上方显示「教练资料刷新失败」与重试。
    if (writeError instanceof ApiError && writeError.status === 404) {
      void refetch()
      return
    }
    handleWriteError(writeError, {
      unknown: () => enterVerify(kind, { target: isActive }),
      rejected: (rejected) => {
        notice.value = { variant: 'err', title: '操作没有成功', message: rejected.payload.message }
        // 管理员已把焦点移到面板外（例如侧栏）就不拉回。
        void nextTick(() => { if (canTakeFocus()) activeButton.value?.focus() })
      },
    })
  } finally {
    if (queryKey.value === key) setting.value = false
  }
}

// ===== 结果待核实 =====

/** 进入待核实：回查看态（编辑表单收起）、清掉成功提示，并立刻按教练编号自动核实一次。
    触发按钮在请求期间被禁用、焦点已掉到页面；待核实的按钮挂载后先把焦点放上去，再启动核实。 */
function enterVerify(kind: VerifyKind, payload: { input?: CoachInput | null; target?: boolean | null }): void {
  pendingVerify.value = { kind, input: payload.input ?? null, target: payload.target ?? null }
  verifyNote.value = 'checking'
  notice.value = null
  mode.value = 'view'
  clearErrors()
  void nextTick(() => {
    // 管理员已把焦点移到面板外（例如侧栏）就不拉回。
    if (canTakeFocus()) verifyButton.value?.focus()
    void verifyOnce()
  })
}

const verifyTitle = computed(() => {
  const kind = pendingVerify.value?.kind
  if (kind === 'update') return '修改资料结果待核实'
  if (kind === 'activate') return '恢复结果待核实'
  return '停用结果待核实'
})

const verifyMessage = computed(() => {
  const kind = pendingVerify.value?.kind
  switch (verifyNote.value) {
    case 'checking':
      return '正在查询教练档案…'
    case 'mismatch':
      if (kind === 'update') return '刚刚查询过，资料还是修改前的内容。要改就点「重新提交」。'
      if (kind === 'activate') return '刚刚查询过，这位教练仍是停用状态。要恢复就点「重新提交」。'
      return '刚刚查询过，这位教练仍是启用状态。要停用就点「重新提交」。'
    case 'notFound':
      return '没有查到这位教练的档案，请返回列表核对。'
    case 'failed':
      return '暂时无法查询，请稍后再点「重新确认」。'
    default:
      return '上次提交没有收到明确结果。请先点「重新确认」，再决定是否重新提交。'
  }
})

/**
 * 按教练编号核实：绕过 30 秒新鲜期，查到的数据直接落进详情缓存。
 * 核实是一次性的主动查询，离线时不挂起等联网，直接落到暂时无法查询（networkMode: 'always'）。
 * 核实查询用独立的键（详情键加 'verify' 后缀）：核实的 404 与查询失败只记在核实自己的键上，
 * 不把详情键的查询状态记成错误，资料上方不会再多渲染一块「教练资料刷新失败」。
 */
async function verifyOnce(): Promise<void> {
  const pending = pendingVerify.value
  if (!pending || verifyChecking.value) return
  // 发请求前记下查询键与待核实的命令；await 期间换了目标或换了命令，迟到的结果直接丢弃，
  // 不写缓存、不显示提示、不切回查看态。
  const key = queryKey.value
  verifyChecking.value = true
  verifyNote.value = 'checking'
  try {
    const view = await queryClient.fetchQuery({
      queryKey: [...key, 'verify'],
      queryFn: ({ signal }) => api.getCoach(key[2] as EntityId, signal),
      staleTime: 0,
      retry: false,
      networkMode: 'always',
    })
    if (queryKey.value !== key || pendingVerify.value !== pending) return
    if (!isCoachView(view)) {
      verifyNote.value = 'failed'
      return
    }
    queryClient.setQueryData(key, view)
    // 修改比提交的输入，启停比目标状态；一致视为这次写入已经生效，按成功处理。
    const matches = pending.kind === 'update'
      ? view.name === pending.input?.name && (view.phone ?? null) === (pending.input?.phone ?? null)
      : view.isActive === pending.target
    if (matches) {
      applied(view, pending.kind === 'update'
        ? { title: '教练资料已保存' }
        : pending.kind === 'activate'
          ? { title: '教练已恢复', message: `${view.name}已恢复，可以重新给他排课。` }
          : { title: '教练已停用', message: `${view.name}已停用，不能再给他排新课；之后可以恢复。` })
    } else {
      verifyNote.value = 'mismatch'
    }
  } catch (queryError) {
    if (queryKey.value !== key || pendingVerify.value !== pending) return
    if (queryError instanceof ApiError && queryError.status === 404) {
      verifyNote.value = 'notFound'
      return
    }
    verifyNote.value = 'failed'
  } finally {
    // 只在目标没换时清在途标志：换目标后标志已归新面板，迟到返回不能误清它。
    if (queryKey.value === key) verifyChecking.value = false
    // 同一位教练的命令在核实期间被「重新提交」换掉：新命令的自动核实刚才被在途标志挡住，这里替它补一次。
    if (queryKey.value === key && pendingVerify.value !== null && pendingVerify.value !== pending) void verifyOnce()
  }
}

/** 修改与启停都是幂等的：用同一份输入或同一个目标状态再发一次是安全的。
    「查不到」的结论下没有可重新提交的内容，aria-disabled 之外由这里挡住点击。 */
async function resubmitPending(): Promise<void> {
  const pending = pendingVerify.value
  if (!pending || resubmitBlocked.value) return
  pendingVerify.value = null
  verifyNote.value = 'unchecked'
  if (pending.kind === 'update' && pending.input) await sendUpdate(pending.input)
  else if (pending.target !== null) await sendActive(pending.target)
}

// ===== 关闭与确认 =====

/** 收起面板：待核实时收起不弹确认（重新提交是安全的），但让列表与这条详情缓存失效，再打开时看到的是最新档案。 */
function requestClose(): void {
  if (pendingVerify.value) {
    pendingVerify.value = null
    verifyNote.value = 'unchecked'
    void queryClient.invalidateQueries({ queryKey: ['coaches', owner] })
    void queryClient.invalidateQueries({ queryKey: queryKey.value })
  }
  emit('close')
}

/** 404 态的「返回列表」：列表缓存失效（重新打开时重取）并收起面板。 */
function backToList(): void {
  void queryClient.invalidateQueries({ queryKey: ['coaches', owner] })
  emit('close')
}

const confirmation = ref<{ title: string; message: string; confirmLabel: string; danger: boolean; action: () => void } | null>(null)
const confirmationOpen = ref(false)

function askConfirm(config: { title: string; message: string; confirmLabel: string; danger: boolean; action: () => void }): void {
  confirmation.value = config
  confirmationOpen.value = true
}

function runConfirmation(): void {
  const config = confirmation.value
  confirmation.value = null
  config?.action()
}

// 对话框被关闭（Esc、点遮罩、「取消」）都不执行确认动作。
watch(confirmationOpen, open => { if (!open) confirmation.value = null })

// ===== 焦点 =====

const root = ref<HTMLElement | null>(null)
const heading = ref<HTMLHeadingElement | null>(null)

/** 焦点是否还在页面主体或本面板内：请求在途时管理员可能已把焦点移到别处（例如侧栏），
    这时迟到的失败或结果不把焦点拉回，只有焦点还在这两处时才移动它。 */
function canTakeFocus(): boolean {
  const active = document.activeElement
  return active === document.body || (active !== null && root.value?.contains(active) === true)
}
const editButton = ref<HTMLButtonElement | null>(null)
/** 停用 / 恢复按钮与待核实的「重新确认」按钮：写失败或结果未知后焦点回到这里。 */
const activeButton = ref<HTMLButtonElement | null>(null)
const verifyButton = ref<HTMLButtonElement | null>(null)
/** 编辑表单顶部的提示条外壳：只在表单顶部有说明时出现，失败后承接焦点。 */
const formNotice = ref<HTMLDivElement | null>(null)
const fields = ref<InstanceType<typeof CoachInputFields> | null>(null)

/** 打开面板或换目标后把它滚进视口并把焦点移到面板标题。 */
async function focusPanel(): Promise<void> {
  root.value?.scrollIntoView({ block: 'start' })
  await nextTick()
  heading.value?.focus({ preventScroll: true })
}

defineExpose({ focusPanel })
</script>
