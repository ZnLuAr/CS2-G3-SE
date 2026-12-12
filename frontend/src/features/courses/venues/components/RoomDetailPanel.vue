<template>
  <section v-if="mode !== 'edit'" id="room-detail-panel" ref="root" class="sheet room-panel" aria-labelledby="room-detail-title">
    <h2 id="room-detail-title" ref="heading" class="sr-only" tabindex="-1">场地详情</h2>
    <LoadingState v-if="isPending" message="正在加载场地资料…" />
    <ErrorState
      v-else-if="notFound"
      title="没有找到这个场地"
      message="这个场地的档案不存在，请从列表重新进入。"
    >
      <template #actions>
        <button type="button" class="btn btn-secondary" @click="backToList">返回列表</button>
      </template>
    </ErrorState>
    <!-- 还没有任何资料（首次加载或换目标后）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !data"
      title="场地资料加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 已有资料后的后台刷新失败：保留下方资料，只在上方补原因与重试入口 -->
      <ErrorState
        v-if="isError"
        title="场地资料刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <NoticeBar v-if="notice" :variant="notice.variant" :title="notice.title">
        <p v-if="notice.message">{{ notice.message }}</p>
      </NoticeBar>
      <!-- 写操作结果待核实：有场地编号可以核实，比对查到的资料与提交的目标 -->
      <NoticeBar v-else-if="pendingVerify" variant="warn" :title="verifyTitle" class="room-verify-notice">
        <p>{{ verifyMessage }}</p>
        <template #actions>
          <!-- 三个按钮的 DOM 顺序固定（重新确认、重新提交、返回列表核对），主次只切换类名：按钮元素不随结论重建，键盘焦点不会掉回页面；
               前两个按钮始终存在，第三个「返回列表核对」只在结论是查不到时出现；primaryKind 标出当前结论下的主按钮。
               查询中的「重新确认」与「重新提交」不可用时都用 aria-disabled 标注而不用 disabled：禁用的按钮不可聚焦，
               浏览器会把聚焦中的它的焦点交回 body，键盘焦点掉在页面上；保持可聚焦，焦点留在按钮上等结论落定
               （点击分别由 verifyOnce 与 resubmitPending 的入口守卫挡住） -->
          <button
            ref="recheckButton"
            type="button"
            class="btn"
            :class="primaryKind === 'recheck' ? 'btn-primary' : 'btn-secondary'"
            :aria-disabled="verifyChecking ? 'true' : undefined"
            :aria-busy="verifyChecking ? 'true' : undefined"
            @click="verifyOnce()"
          >{{ verifyChecking ? '正在查询…' : '重新确认' }}</button>
          <button
            type="button"
            class="btn"
            :class="primaryKind === 'resubmit' ? 'btn-primary' : 'btn-secondary'"
            :aria-disabled="resubmitDisabled ? 'true' : undefined"
            :title="resubmitDisabledTitle"
            @click="resubmitPending()"
          >重新提交</button>
          <button
            v-if="primaryKind === 'back-to-list'"
            type="button"
            class="btn btn-primary"
            @click="requestClose"
          >返回列表核对</button>
        </template>
      </NoticeBar>

      <dl class="kv">
        <dt>场地编号</dt>
        <dd class="num">{{ data.id }}</dd>
        <dt>名称</dt>
        <dd>{{ data.name }}</dd>
        <dt>位置</dt>
        <dd :class="{ 'empty-cell': !data.location }">{{ data.location ?? '—' }}</dd>
        <dt>状态</dt>
        <dd><RoomStatusBadge :active="data.isActive" /></dd>
        <dt>建档时间</dt>
        <dd class="num">{{ formatDateTime(data.createdAt) || '—' }}</dd>
        <dt>更新时间</dt>
        <dd class="num">{{ formatDateTime(data.updatedAt) || '—' }}</dd>
      </dl>
      <div v-if="!pendingVerify" class="room-panel__actions">
        <!-- 「恢复场地」是停用场地详情里唯一的正向动作，做主按钮；「停用场地」是破坏性动作，用红字次按钮；
             实色红只出现在确认对话框里。
             停用与恢复用同一个 <button> 元素，只按状态切换文案与类名（两个 v-if/v-else 按钮会互相卸载）；
             请求在途时按钮禁用，浏览器会把聚焦中的禁用元素的焦点交回 body，成功后由 applied() 把焦点放回它 -->
        <button ref="toggleButton" type="button" class="btn" :class="data.isActive ? 'btn-danger' : 'btn-primary'" :disabled="busy" @click="askToggleActive">
          {{ data.isActive ? '停用场地' : '恢复场地' }}
        </button>
        <button ref="editButton" type="button" class="btn btn-secondary" :disabled="busy" @click="startEdit">修改资料</button>
        <button type="button" class="btn btn-quiet" @click="requestClose">收起</button>
      </div>
      <div v-else class="room-panel__actions">
        <button type="button" class="btn btn-quiet" @click="requestClose">收起</button>
      </div>
    </template>
  </section>

  <!-- 编辑态：查看态整块换成表单，预填当前值（原样，不去空白）。
       编辑态沿用查看态的固定编号 room-detail-panel（v-if / v-else 不同时存在，编号始终只标在当前渲染的块上）：
       打开详情后进入编辑，表格行上的 aria-expanded 与 aria-controls 仍指向这个编号。 -->
  <form v-else id="room-detail-panel" ref="root" class="sheet form room-edit" novalidate aria-labelledby="room-edit-title" @submit.prevent="save">
    <h2 id="room-edit-title" ref="heading" class="sr-only" tabindex="-1">修改场地资料</h2>
    <NoticeBar v-if="formError" variant="err">{{ formError }}</NoticeBar>
    <p class="form__legend">带 * 的为必填项</p>
    <RoomInputFields ref="fields" :model-value="draft" :errors="errors" :readonly="saving" @update:model-value="patchDraft" />
    <div class="form__actions">
      <button type="button" class="btn btn-secondary" :disabled="saving" @click="cancelEdit">取消</button>
      <button type="submit" class="btn btn-primary" :disabled="saving">{{ saving ? '正在保存…' : '保存' }}</button>
    </div>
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
import { isRoomView, useRoomApi, type RoomInput, type RoomView } from '../api'
import RoomInputFields from './RoomInputFields.vue'
import RoomStatusBadge from './RoomStatusBadge.vue'
import { normalizeRoomInput, sameText, type RoomFormErrors } from '../validation'

/** 修改与启停的结果待核实各自要记的东西：修改比提交的输入，启停比目标状态。 */
type VerifyKind = 'update' | 'activate' | 'deactivate'

const props = withDefaults(defineProps<{
  roomId: EntityId
  /** 打开面板时带的初始提示：建档成功直接落到详情时显示「场地已建档」，换目标或操作后清空。 */
  initialNotice?: { variant: 'ok' | 'err'; title: string; message?: string } | null
}>(), { initialNotice: null })
const emit = defineEmits<{ close: []; 'refresh-list': [] }>()

const api = useRoomApi()
const queryClient = useQueryClient()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号只在 setup 读一次。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

// 查询键放在 computed 里引用 props：直接写 props.roomId 取的是 setup 时的快照，换目标后不会重新请求。
const queryKey = computed(() => ['room', owner, props.roomId])
const { data, isPending, isError, error, refetch } = useQuery({
  queryKey,
  queryFn: ({ queryKey: key, signal }) => api.getRoom(key[2] as EntityId, signal),
})

/** 后端对「不存在」和「非管理员查停用的场地」统一返回 404，页面按同一种展示。只在还没有资料可显示时用替换式；已有资料后的 404（档案被删）保留资料，由待核实或刷新失败的提示说明。 */
const notFound = computed(() => isError.value && data.value === undefined && error.value instanceof ApiError && error.value.status === 404)

const mode = ref<'view' | 'edit'>('view')
/** 顶部提示条：建档落地的初始提示、成功（保存、停用、恢复）与失败（409 处理要求、403 等）共用，保留到下一次操作或面板关闭。 */
const notice = ref<{ variant: 'ok' | 'err'; title: string; message?: string } | null>(props.initialNotice)
const pendingVerify = ref<{ kind: VerifyKind; input: RoomInput | null; target: boolean | null } | null>(null)
const verifyNote = ref<'unchecked' | 'checking' | 'mismatch' | 'notFound' | 'failed'>('unchecked')
const verifyChecking = ref(false)
const saving = ref(false)
const setting = ref(false)
const busy = computed(() => saving.value || setting.value)

const draft = reactive({ name: '', location: '' })
// 输入框组件按「整份值」发出更新，这里落回两个字段：draft 是 const reactive，整体替换会丢掉响应性。
function patchDraft(value: { name: string; location: string }): void {
  draft.name = value.name
  draft.location = value.location
}
const original = reactive({ name: '', location: '' })
const errors = reactive<RoomFormErrors>({})
const formError = ref<string | null>(null)
/** 编辑表单有未保存的改动：点「取消」先弹确认。 */
const dirty = computed(() => mode.value === 'edit' && (draft.name !== original.name || draft.location !== original.location))

// 换目标场地时清掉上一场的提示、命令与编辑状态，并把旧编号的详情缓存失效：结果待核实的核实可能还没回来，旧缓存里的状态可能已过期，切回时重取。
watch(() => props.roomId, (nextId, previousId) => {
  mode.value = 'view'
  notice.value = null
  pendingVerify.value = null
  verifyNote.value = 'unchecked'
  clearErrors()
  if (previousId !== undefined) void queryClient.invalidateQueries({ queryKey: ['room', owner, previousId] })
})

// 用户改动了某个字段，这个字段上的错误说明就不再对应输入内容，先清掉。
watch(() => draft.name, () => { delete errors.name })
watch(() => draft.location, () => { delete errors.location })

function clearErrors(): void {
  delete errors.name
  delete errors.location
  formError.value = null
}

/** 写成功后的统一处理：详情缓存写入服务端返回的档案、列表缓存失效重取、回查看态并提示。focusEdit 只在编辑保存成功时为真。 */
function applied(view: RoomView, entry: { title: string; message?: string }, options: { focusEdit?: boolean } = {}): void {
  queryClient.setQueryData(['room', owner, view.id], view)
  void queryClient.invalidateQueries({ queryKey: ['rooms', owner] })
  emit('refresh-list')
  notice.value = { variant: 'ok', ...entry }
  pendingVerify.value = null
  verifyNote.value = 'unchecked'
  mode.value = 'view'
  // 编辑保存成功回到查看态后焦点回到「修改资料」按钮：它刚随查看态一起重新出现。
  // 启停成功后焦点放回状态按钮：请求在途时它被禁用，浏览器在禁用瞬间把焦点交回 body，解除禁用不会自动恢复，
  // 不主动放回焦点就丢在页面上（停用与恢复是同一个按钮元素，只换文案与类名）。
  if (options.focusEdit) void nextTick(() => editButton.value?.focus())
  else void nextTick(() => toggleButton.value?.focus())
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
  original.location = data.value.location ?? ''
  draft.name = data.value.name
  draft.location = data.value.location ?? ''
  clearErrors()
  mode.value = 'edit'
  // 「修改资料」按钮随查看态一起消失，焦点主动移到名称输入，不掉到页面顶部。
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
    message: '名称和位置还没有保存，回到资料页后需要重新填写。',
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
  const normalized = normalizeRoomInput({ ...draft })
  if (!normalized.input) {
    Object.assign(errors, normalized.errors)
    return
  }
  await sendUpdate(normalized.input)
}

// 在途请求的目标核对：写请求与核实请求发起时记下目标编号（与缓存键），落定时编号已换（点列表切到另一间场地）就丢弃结果，
// 迟到的保存、启停结果与核实结论不写进新目标的缓存与界面。旧编号的详情缓存由换目标的监听失效，切回时重取。

async function sendUpdate(input: RoomInput): Promise<void> {
  const targetId = props.roomId
  saving.value = true
  try {
    const view = await api.updateRoom(targetId, input)
    if (targetId !== props.roomId) return
    // 2xx 但响应体不是场地档案：结果按未知处理，不能带着它进成功态。
    if (!isRoomView(view)) {
      enterVerify('update', { input })
      return
    }
    applied(view, { title: '场地资料已保存' }, { focusEdit: true })
  } catch (writeError) {
    if (targetId !== props.roomId) return
    handleWriteError(writeError, {
      unknown: () => enterVerify('update', { input }),
      rejected: rejectEdit,
    })
  } finally {
    saving.value = false
  }
}

/** 明确被拒绝（403、422）：表单留在编辑态，输入保留。 */
function rejectEdit(writeError: ApiError): void {
  const fields = writeError.status === 422 ? invalidFields(writeError) : []
  const inline: Array<'name' | 'location'> = []
  for (const field of fields) {
    if (field === 'name' || field === 'location') {
      errors[field] = writeError.payload.message
      inline.push(field)
    }
  }
  // 422 且每个字段都对得上输入框时只显示行内错误；其余情况在表单顶部显示后端说明。
  if (fields.length === 0 || inline.length !== fields.length) formError.value = writeError.payload.message
}

// ===== 停用与恢复 =====

/** 状态按钮的统一入口：按钮元素只有一个，按当前状态选择弹哪个确认对话框。 */
function askToggleActive(): void {
  if (data.value?.isActive) askDeactivate()
  else askActivate()
}

function askDeactivate(): void {
  const room = data.value
  if (!room) return
  askConfirm({
    title: '停用场地？',
    message: `将停用${room.name}（场地编号 ${room.id}）。停用后不能再给它排新课，已有的课次记录保留；之后可以恢复。`,
    confirmLabel: '确认停用',
    danger: true,
    action: () => void sendActive(false),
  })
}

function askActivate(): void {
  const room = data.value
  if (!room) return
  askConfirm({
    title: '恢复场地？',
    message: `将恢复${room.name}（场地编号 ${room.id}）。恢复后可以重新给它排课。`,
    confirmLabel: '确认恢复',
    danger: false,
    action: () => void sendActive(true),
  })
}

async function sendActive(isActive: boolean): Promise<void> {
  const kind: VerifyKind = isActive ? 'activate' : 'deactivate'
  const targetId = props.roomId
  setting.value = true
  try {
    const view = await api.setRoomActive(targetId, isActive)
    if (targetId !== props.roomId) return
    if (!isRoomView(view)) {
      enterVerify(kind, { target: isActive })
      return
    }
    applied(view, isActive
      ? { title: '场地已恢复', message: `「${view.name}」已恢复，可以重新给它排课。` }
      : { title: '场地已停用', message: `「${view.name}」已停用，不能再给它排新课；之后可以恢复。` })
  } catch (writeError) {
    if (targetId !== props.roomId) return
    // 仍有未结束课次：状态不变，提示处理要求；第一句是后端说明原文，第二句是处理要求。
    if (writeError instanceof ApiError && writeError.status === 409) {
      const reason = writeError.payload.message.endsWith('。') ? writeError.payload.message : `${writeError.payload.message}。`
      notice.value = {
        variant: 'err',
        title: '不能停用这个场地',
        message: `${reason}请先到排课管理取消或结束这些课次，再回来停用。`,
      }
      void refetch()
      return
    }
    // 404：重新拉详情。已有资料时显示「场地资料刷新失败」并保留资料（后端说明是「场地不存在」）；只有还没有资料的面板才切到「没有找到这个场地」。
    if (writeError instanceof ApiError && writeError.status === 404) {
      void refetch()
      return
    }
    handleWriteError(writeError, {
      unknown: () => enterVerify(kind, { target: isActive }),
      rejected: (rejected) => {
        notice.value = { variant: 'err', title: '操作没有成功', message: rejected.payload.message }
      },
    })
  } finally {
    setting.value = false
  }
}

// ===== 结果待核实 =====

/** 进入待核实：回查看态（编辑表单收起）、清掉成功提示，并立刻按场地编号自动核实一次。 */
function enterVerify(kind: VerifyKind, payload: { input?: RoomInput | null; target?: boolean | null }): void {
  pendingVerify.value = { kind, input: payload.input ?? null, target: payload.target ?? null }
  verifyNote.value = 'checking'
  notice.value = null
  mode.value = 'view'
  clearErrors()
  void verifyOnce()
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
      return '正在查询场地档案…'
    case 'mismatch':
      if (kind === 'update') return '刚刚查询过，资料还是修改前的内容。要改就点「重新提交」。'
      if (kind === 'activate') return '刚刚查询过，这个场地仍是停用状态。要恢复就点「重新提交」。'
      return '刚刚查询过，这个场地仍是启用状态。要停用就点「重新提交」。'
    case 'notFound':
      return '没有查到这个场地的档案，请返回列表核对。'
    case 'failed':
      return '暂时无法查询，请稍后再点「重新确认」。'
    default:
      return '上次提交没有收到明确结果。请先重新确认，再决定是否重新提交。'
  }
})

/** 待核实提示条的主按钮：按核实结论切换，按钮的 DOM 顺序固定不变（见模板 actions 区的注释）。 */
type PrimaryVerifyButton = 'recheck' | 'resubmit' | 'back-to-list'

/**
 * 每种结论下的主按钮（引导下一步的动作）：修改与启停都是幂等的（同一份输入或同一个目标状态再发一次），不一致时重新提交做主按钮；
 * 查不到时引导回列表核对档案；没有结论与查询失败时先重新确认一次再决定。
 */
const primaryKind = computed<PrimaryVerifyButton>(() => {
  switch (verifyNote.value) {
    case 'mismatch':
      return 'resubmit'
    case 'notFound':
      return 'back-to-list'
    default:
      return 'recheck'
  }
})

/** 「重新提交」不可用的条件：核实在途，或结论是查不到——档案可能已经不存在，重新提交没有意义。 */
const resubmitDisabled = computed(() => verifyChecking.value || primaryKind.value === 'back-to-list')
const resubmitDisabledTitle = computed(() =>
  primaryKind.value === 'back-to-list' ? '没有查到这个场地的档案，重新提交没有意义，请先返回列表核对。' : undefined)

/**
 * 按场地编号核实：绕过 30 秒新鲜期，查到的数据直接落进详情缓存。
 * 核实是一次性的主动查询，离线时不挂起等联网，直接落到暂时无法查询（networkMode: 'always'）。
 * 核实查询用独立的键（详情键加 'verify' 后缀）：查不到（404）只停在待核实说明，不把错误写进详情缓存。
 */
async function verifyOnce(): Promise<void> {
  const pending = pendingVerify.value
  if (!pending || verifyChecking.value) return
  verifyChecking.value = true
  verifyNote.value = 'checking'
  // 目标与缓存键在发起时定死：迟到的核实结论不写新目标的缓存，也不与新目标的待核实命令比对。
  const targetId = props.roomId
  const key = queryKey.value
  try {
    const view = await queryClient.fetchQuery({
      queryKey: [...key, 'verify'],
      queryFn: ({ signal }) => api.getRoom(targetId, signal),
      staleTime: 0,
      retry: false,
      networkMode: 'always',
    })
    if (targetId !== props.roomId) return
    if (!isRoomView(view)) {
      verifyNote.value = 'failed'
      return
    }
    queryClient.setQueryData(key, view)
    // 修改比提交的输入（sameText 与新建面板同一规则），启停比目标状态；一致视为这次写入已经生效，按成功处理。
    const matches = pending.kind === 'update'
      ? sameText(view.name, pending.input?.name ?? null) && sameText(view.location ?? null, pending.input?.location ?? null)
      : view.isActive === pending.target
    if (matches) {
      applied(view, pending.kind === 'update'
        ? { title: '场地资料已保存' }
        : pending.kind === 'activate'
          ? { title: '场地已恢复', message: `「${view.name}」已恢复，可以重新给它排课。` }
          : { title: '场地已停用', message: `「${view.name}」已停用，不能再给它排新课；之后可以恢复。` }, { focusEdit: pending.kind === 'update' })
    } else {
      verifyNote.value = 'mismatch'
    }
  } catch (queryError) {
    if (targetId !== props.roomId) return
    if (queryError instanceof ApiError && queryError.status === 404) {
      verifyNote.value = 'notFound'
      return
    }
    verifyNote.value = 'failed'
  } finally {
    verifyChecking.value = false
    // 核实停在待核实的结论（不一致、查不到、查询失败）后把焦点放回「重新确认」：
    // checking 期间按钮禁用，浏览器会把聚焦中的禁用元素的焦点交回 body，解除禁用不会自动恢复；
    // 核实一致时 applied() 已清掉待核实并另管焦点，这里不处理。
    if (pendingVerify.value) void nextTick(() => recheckButton.value?.focus())
  }
}

/** 修改与启停都是幂等的：用同一份输入或同一个目标状态再发一次是安全的。 */
async function resubmitPending(): Promise<void> {
  const pending = pendingVerify.value
  // 按钮不可用（核实在途或结论查不到）时点击仍会到达这里：这里的守卫挡住没有意义的重发。
  if (!pending || resubmitDisabled.value) return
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
    void queryClient.invalidateQueries({ queryKey: ['rooms', owner] })
    void queryClient.invalidateQueries({ queryKey: queryKey.value })
  }
  emit('close')
}

/** 404 态的「返回列表」：列表缓存失效（重新打开时重取）并收起面板。 */
function backToList(): void {
  void queryClient.invalidateQueries({ queryKey: ['rooms', owner] })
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
const editButton = ref<HTMLButtonElement | null>(null)
const toggleButton = ref<HTMLButtonElement | null>(null)
/** 待核实提示条的「重新确认」按钮：核实结论落定后把焦点放回它（见 verifyOnce 的注释）。 */
const recheckButton = ref<HTMLButtonElement | null>(null)
const fields = ref<InstanceType<typeof RoomInputFields> | null>(null)

/** 打开面板或换目标后把它滚进视口并把焦点移到面板标题。 */
async function focusPanel(): Promise<void> {
  root.value?.scrollIntoView({ block: 'start' })
  await nextTick()
  heading.value?.focus({ preventScroll: true })
}

defineExpose({ focusPanel })
</script>
