<template>
  <form ref="root" class="sheet form room-create" novalidate aria-labelledby="room-create-title" @submit.prevent="submit">
    <h2 id="room-create-title" ref="heading" class="sr-only" tabindex="-1">新建场地</h2>
    <NoticeBar v-if="phase === 'unknown'" variant="warn" title="建档结果待核实" class="room-verify-notice">
      <p v-if="verifyNote === 'unchecked' && pendingRecordId !== null">提交没有收到明确结果，场地可能已经建立（场地编号 {{ pendingRecordId }}）。请先「重新确认」按编号查询，确认没有建档再「重新提交」；重复提交会建出两条同名场地。</p>
      <p v-else-if="verifyNote === 'unchecked'">上次提交没有收到明确结果，档案可能已经建立。请先「重新确认」把列表按名称筛选，人工核对后再决定；重复提交会建出两条同名场地。</p>
      <p v-else-if="verifyNote === 'querying'">正在按场地编号核对…</p>
      <p v-else-if="verifyNote === 'not-found'">这个编号还没有场地档案，建档可能没有完成。稍后再点「重新确认」；或点「取消」收起表单，列表按名称筛选，确认没有再重新填写提交。</p>
      <p v-else-if="verifyNote === 'mismatch'">刚刚查询过，这个编号的场地档案与提交的内容不一致。点「到列表核对」会收起表单，列表按名称筛选；在列表里核对，确认没有再重新填写提交；重复提交会建出两条同名场地。</p>
      <p v-else-if="verifyNote === 'failed'">暂时无法查询。网络恢复后点「重新确认」；或点「取消」收起表单，列表按名称筛选，确认没有再重新填写提交。</p>
      <p v-else-if="verifyNote === 'filtered'">下方列表已按名称「{{ submitted?.name }}」筛选。列表里有这个场地就点开查看；确认没有，再用「重新提交」按原内容再提交一次。</p>
      <template #actions>
        <!-- 三个按钮的 DOM 顺序固定（重新确认、重新提交、到列表核对），主次只切换类名：按钮元素不随结论重建，键盘焦点不会掉回页面；
             前两个按钮始终存在，第三个「到列表核对」只在结论不一致时出现；primaryKind 标出当前结论下的主按钮。
             查询中的「重新确认」与不可用的「重新提交」都用 aria-disabled 标注而不用 disabled：禁用的按钮不可聚焦，
             浏览器会把聚焦中的它的焦点交回 body，键盘焦点掉在页面上；保持可聚焦，焦点留在按钮上等结论落定
             （点击分别由 verify 与 resubmit 的入口守卫挡住） -->
        <button
          ref="recheckButton"
          type="button"
          class="btn"
          :class="primaryKind === 'recheck' ? 'btn-primary' : 'btn-secondary'"
          :aria-disabled="verifying ? 'true' : undefined"
          :aria-busy="verifying ? 'true' : undefined"
          @click="verify()"
        >{{ verifying ? '正在查询…' : '重新确认' }}</button>
        <button
          type="button"
          class="btn"
          :class="primaryKind === 'resubmit' ? 'btn-primary' : 'btn-secondary'"
          :aria-disabled="resubmitDisabled ? 'true' : undefined"
          :title="resubmitDisabledTitle"
          @click="resubmit()"
        >{{ resubmitting ? '正在建档…' : '重新提交' }}</button>
        <button
          v-if="primaryKind === 'to-list'"
          type="button"
          class="btn btn-primary"
          @click="closeAfterVerify"
        >到列表核对</button>
      </template>
    </NoticeBar>
    <NoticeBar v-else-if="formError" variant="err">{{ formError }}</NoticeBar>

    <p class="form__legend">带 * 的为必填项</p>
    <RoomInputFields :model-value="draft" :errors="errors" :readonly="busy" @update:model-value="patchDraft" />
    <div class="form__actions">
      <button type="button" class="btn btn-secondary" :disabled="submitting" @click="requestClose">取消</button>
      <button v-if="phase !== 'unknown'" type="submit" class="btn btn-primary" :disabled="submitting">{{ submitting ? '正在建档…' : '创建场地' }}</button>
    </div>
    <p class="footnote">建档只建立场地档案。新场地默认启用，之后可以在这里停用或恢复。</p>
  </form>
  <ConfirmDialog
    v-if="confirming"
    v-model:open="confirming"
    title="提交结果还没有确认？"
    :message="confirmMessage"
    :cancel-label="confirmKind === 'leave' ? '留在此页' : undefined"
    confirm-label="仍然离开"
    danger
    @confirm="resolveConfirm(true)"
  />
</template>
<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import ConfirmDialog from '../../../../shared/components/ConfirmDialog.vue'
import NoticeBar from '../../../../shared/components/NoticeBar.vue'
import { ApiError, invalidFields, isUnknownOutcome } from '../../../../shared/api/errors'
import type { EntityId } from '../../../../shared/api/types'
import { isRoomView, useRoomApi, type RoomInput, type RoomView } from '../api'
import RoomInputFields from './RoomInputFields.vue'
import { normalizeRoomInput, sameText, type RoomFormErrors } from '../validation'

/**
 * 页内新建面板，三个阶段：form 填写、submitting 提交中、unknown 结果待核实。
 * 建档在提交阶段失败时，后端把新场地的编号回填进 503 verify 错误体：有编号的面板自己按编号查询详情，
 * 与提交内容比对，一致就按成功处理；没有编号的（网络错误、超时、服务返回前失败）交给页面按名称筛选列表人工核对。
 */
type Phase = 'form' | 'submitting' | 'unknown'

const emit = defineEmits<{ close: []; created: [view: RoomView]; verify: [name: string] }>()

const api = useRoomApi()
const queryClient = useQueryClient()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号只在 setup 读一次。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

const draft = reactive({ name: '', location: '' })
// 输入框组件按「整份值」发出更新，这里落回两个字段：draft 是 const reactive，整体替换会丢掉响应性。
function patchDraft(value: { name: string; location: string }): void {
  draft.name = value.name
  draft.location = value.location
}
const errors = reactive<RoomFormErrors>({})
const formError = ref<string | null>(null)
const phase = ref<Phase>('form')
/** 结果未知后保留提交时的输入，「重新提交」按同一份内容再发一次。 */
const submitted = ref<RoomInput | null>(null)
/** 提交阶段失败时错误体带回的新场地编号；网络错误、超时、服务返回前失败时为 null。 */
const pendingRecordId = ref<EntityId | null>(null)
/** 待核实提示条的说明：unchecked 刚进入，querying 正在按编号核对，filtered 已按名称刷新列表，mismatch 编号查到但内容不一致，not-found 编号查不到，failed 查询本身失败。 */
const verifyNote = ref<'unchecked' | 'querying' | 'filtered' | 'mismatch' | 'not-found' | 'failed'>('unchecked')
/** 是否点过「重新确认」或按编号核实已有结论：核对过之后关闭面板不再弹确认，管理员已经看过核对结果。 */
const verifyAsked = ref(false)

const submitting = computed(() => phase.value === 'submitting')
/** 按编号核实在途：两个按钮都禁用，提示条正文说明正在核对。 */
const verifying = computed(() => verifyNote.value === 'querying')
/** 待核实期间两个输入保持显示提交的值但只读；提交期间同样只读。 */
const busy = computed(() => submitting.value || phase.value === 'unknown' || resubmitting.value)
const resubmitting = ref(false)

// 用户改动了某个字段，这个字段上的错误说明就不再对应输入内容，先清掉；表单顶部的说明留到下次提交时更新。
watch(() => draft.name, () => { delete errors.name })
watch(() => draft.location, () => { delete errors.location })

function clearErrors(): void {
  delete errors.name
  delete errors.location
  formError.value = null
}

async function submit(): Promise<void> {
  if (busy.value) return
  clearErrors()
  const normalized = normalizeRoomInput({ ...draft })
  // 前端校验不通过时不发请求，错误留在字段下，输入保留。
  if (!normalized.input) {
    Object.assign(errors, normalized.errors)
    return
  }
  phase.value = 'submitting'
  await send(normalized.input)
}

/** 「重新提交」用同一份输入再发一次 POST，之后按提交与反馈的同样路径处理（带编号的会再走一次按编号核实）。 */
async function resubmit(): Promise<void> {
  const input = submitted.value
  // 按钮不可用（核实在途、重新提交在途、结论不一致）时点击仍会到达这里：这里的守卫挡住不安全的重发。
  if (!input || resubmitDisabled.value) return
  resubmitting.value = true
  await send(input)
  resubmitting.value = false
}

async function send(input: RoomInput): Promise<void> {
  submitted.value = input
  try {
    const view = await api.createRoom(input)
    // 2xx 但响应体不是场地档案：结果按未知处理，不能带着它进成功态。
    if (!isRoomView(view)) {
      enterUnknown(null)
      return
    }
    succeeded(view)
  } catch (error) {
    // 不是 ApiError 的异常（网络错误、超时已由适配层包装，这里是意料之外）：结果按未知处理。
    if (!(error instanceof ApiError)) {
      enterUnknown(null)
      return
    }
    // 结果未知（网络错误、超时、503 verify）：不自动重发。提交阶段失败的 503 带回新场地的编号，按编号核实；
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
    // 401 由全局处理器回登录页，这里只把提交状态复位。
    if (error.status === 401) {
      phase.value = 'form'
      return
    }
    rejected(error)
  }
}

/** 明确被拒绝（403、422）：表单恢复可编辑，输入保留。 */
function rejected(error: ApiError): void {
  phase.value = 'form'
  const fields = error.status === 422 ? invalidFields(error) : []
  const inline: Array<'name' | 'location'> = []
  for (const field of fields) {
    if (field === 'name' || field === 'location') {
      errors[field] = error.payload.message
      inline.push(field)
    }
  }
  // 422 且每个字段都对得上输入框时只显示行内错误；其余情况在表单顶部显示后端说明。
  if (fields.length === 0 || inline.length !== fields.length) formError.value = error.payload.message
}

function enterUnknown(recordId: EntityId | null): void {
  phase.value = 'unknown'
  pendingRecordId.value = recordId
  verifyNote.value = 'unchecked'
  verifyAsked.value = false
}

/** 成功：详情缓存先写入返回的档案，列表缓存失效重取；面板由页面关闭并打开这个场地的详情。 */
function succeeded(view: RoomView): void {
  clearErrors()
  queryClient.setQueryData(['room', owner, view.id], view)
  void queryClient.invalidateQueries({ queryKey: ['rooms', owner] })
  phase.value = 'form'
  pendingRecordId.value = null
  verifyNote.value = 'unchecked'
  verifyAsked.value = false
  emit('created', view)
}

/** 编号查到的场地与提交输入一致：名称与位置都按 sameText 比对（定义在 validation.ts，与详情面板共用）。 */
function matchesSubmitted(view: RoomView, input: RoomInput): boolean {
  return sameText(view.name, input.name) && sameText(view.location ?? null, input.location ?? null)
}

/** 按提交阶段失败带回的场地编号重新查询一次详情（绕过 30 秒新鲜期），与提交内容比对后确认成功或停在待核实。 */
async function verifyByRecord(recordId: EntityId, input: RoomInput): Promise<void> {
  if (verifying.value) return
  verifyNote.value = 'querying'
  try {
    // 核实查询用独立的键：查不到（404）不能写进详情缓存，详情键里没有这条记录（与详情面板同一口径）。
    // 核实是一次性的主动查询，离线时不挂起等联网，直接落到暂时无法查询（networkMode: 'always'）。
    const view = await queryClient.fetchQuery({
      queryKey: ['room', owner, recordId, 'verify'],
      queryFn: ({ signal }) => api.getRoom(recordId, signal),
      staleTime: 0,
      retry: false,
      networkMode: 'always',
    })
    // 2xx 但响应体不是场地档案：这次查询不算数，按查询失败处理，停在待核实。
    if (!isRoomView(view)) {
      verifyNote.value = 'failed'
      verifyAsked.value = true
      return
    }
    if (matchesSubmitted(view, input)) succeeded(view)
    else {
      verifyNote.value = 'mismatch'
      verifyAsked.value = true
    }
  } catch (cause) {
    // 编号查不到说明这次写入没有落地（提交已回滚），重新提交是安全的；查询本身失败也停在待核实。
    verifyNote.value = cause instanceof ApiError && cause.status === 404 ? 'not-found' : 'failed'
    verifyAsked.value = true
  }
}

/**
 * 结果待核实时的「重新确认」：带场地编号的面板自己按编号查询比对；没有编号的交给页面把地址栏改成按提交名称筛选。
 * 核实有了结论（不一致、查不到、查询失败）视为已核对，收起或切换不再弹确认；查询在途时不重复发。
 */
async function verify(): Promise<void> {
  // 查询在途时不重复发：按钮这时是 aria-disabled，点击仍会到达这里，这里的守卫挡住并发。
  if (verifying.value) return
  const recordId = pendingRecordId.value
  const input = submitted.value
  if (recordId !== null && input) {
    await verifyByRecord(recordId, input)
    return
  }
  verifyAsked.value = true
  verifyNote.value = 'filtered'
  emit('verify', input?.name ?? '')
}

/** 待核实提示条的主按钮：按核实结论切换，按钮的 DOM 顺序固定不变（见模板 actions 区的注释）。 */
type PrimaryVerifyButton = 'recheck' | 'resubmit' | 'to-list'

/**
 * 每种结论下的主按钮（引导下一步的动作）：查不到（提交没有落地）与列表已按名称筛选时重新提交是安全的，做主按钮；
 * 不一致时引导到列表核对（面板自己的收起路径）；没有结论与查询失败时先重新确认一次再决定。
 */
const primaryKind = computed<PrimaryVerifyButton>(() => {
  switch (verifyNote.value) {
    case 'not-found':
    case 'filtered':
      return 'resubmit'
    case 'mismatch':
      return 'to-list'
    default:
      return 'recheck'
  }
})

/** 「重新提交」不可用的条件：核实在途、重新提交在途，或结论不一致——重复提交会建出两条同名场地，正文已警告，按钮用 aria-disabled 标注兜底。 */
const resubmitDisabled = computed(() => resubmitting.value || verifying.value || primaryKind.value === 'to-list')
const resubmitDisabledTitle = computed(() =>
  primaryKind.value === 'to-list' ? '档案与提交的内容不一致，重复提交会建出两条同名场地，请先到列表核对。' : undefined)

/** 是否需要先确认才能关闭：结果待核实且管理员还没有核对过（没点过「重新确认」、按编号核实也没有出结论）。 */
function needsConfirm(): boolean {
  return phase.value === 'unknown' && !verifyAsked.value
}

/** 收起待核实的面板：先让页面把列表按提交的名称筛选（带编号的不一致、查不到、查询失败与没有编号的同样处理），再收起。
    关键词写在地址栏，不随面板卸载丢失，管理员收起后就能直接在列表里核对；建档实际成功时新场地也直接出现在筛选结果里。 */
function closeAfterVerify(): void {
  if (phase.value === 'unknown' && submitted.value) emit('verify', submitted.value.name)
  emit('close')
}

async function requestClose(): Promise<boolean> {
  if (!needsConfirm()) {
    closeAfterVerify()
    return true
  }
  const ok = await askConfirm('close')
  if (ok) closeAfterVerify()
  return ok
}

/** 离开本页的确认只决定是否离开：确认后不改地址栏、不收起面板。守卫等待期间 emit('verify') 会让页面
    router.replace 改地址栏关键词，这个另起的导航会让 vue-router 把正在进行的跳转按「已取消」丢掉，
    管理员点了「仍然离开」却留在本页；离开时页面随路由卸载，筛选与收起都不需要再做。 */
async function confirmLeave(): Promise<boolean> {
  if (!needsConfirm()) return true
  return askConfirm('leave')
}

// 关闭确认：结果待核实时点「取消」、切换面板或离开本页都先弹这个对话框；kind 区分收起与离开，两种路径的说明不同。
const confirming = ref(false)
const confirmKind = ref<'close' | 'leave'>('close')
const confirmMessage = computed(() => confirmKind.value === 'leave'
  ? '上次提交的结果还没有确认，场地可能已经建立。离开后请先在列表里按名称核对，再决定是否重新提交。'
  : '上次提交的结果还没有确认，场地可能已经建立。离开后列表会按这个场地的名称筛选，请先核对，再决定是否重新填写提交。')
let resolver: ((ok: boolean) => void) | null = null

function askConfirm(kind: 'close' | 'leave'): Promise<boolean> {
  // 上一次还没回答的关闭请求按「不离开」处理，只保留最新的一次。
  resolveConfirm(false)
  confirmKind.value = kind
  confirming.value = true
  return new Promise<boolean>(resolve => { resolver = resolve })
}

function resolveConfirm(ok: boolean): void {
  confirming.value = false
  const resolve = resolver
  resolver = null
  resolve?.(ok)
}

// 对话框被关闭（Esc、点遮罩、「取消」）都视为不离开。
watch(confirming, open => { if (!open) resolveConfirm(false) })

const root = ref<HTMLFormElement | null>(null)
const heading = ref<HTMLHeadingElement | null>(null)
/** 待核实提示条的「重新确认」按钮：进入待核实态后焦点落在它上面（见下面 watch 的注释）。 */
const recheckButton = ref<HTMLButtonElement | null>(null)

// 进入待核实态后把焦点移到提示条的「重新确认」（与详情面板核实完成后的落点同一处理）：表单区的「创建场地」
// 随阶段切换被卸载，焦点不能掉回 body；自动核实的结论落定前按钮保持可聚焦（aria-disabled 不阻止聚焦），
// 焦点就在它上面等结论。组件卸载后 ref 为 null，nextTick 里的聚焦自然落空。
watch(phase, value => {
  if (value !== 'unknown') return
  void nextTick(() => recheckButton.value?.focus())
})

/** 打开面板后把它滚进视口并把焦点移到面板标题：列表滚到一半再打开面板时不会落在视口外。 */
async function focusPanel(): Promise<void> {
  root.value?.scrollIntoView({ block: 'start' })
  await nextTick()
  heading.value?.focus({ preventScroll: true })
}

defineExpose({
  focusPanel,
  requestClose,
  /** 离开本页的确认：结果待核实且没有点过「重新确认」时只弹对话框，确认后不做筛选与收起（见 confirmLeave 的注释）。 */
  confirmLeave,
  /** 是否点过「重新确认」：核对过的面板可以不经确认直接收起或切换。 */
  hasVerified: () => verifyAsked.value,
})
</script>
