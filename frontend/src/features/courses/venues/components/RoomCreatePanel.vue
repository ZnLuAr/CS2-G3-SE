<template>
  <form ref="root" class="sheet form room-create" novalidate aria-labelledby="room-create-title" @submit.prevent="submit">
    <h2 id="room-create-title" ref="heading" class="sr-only" tabindex="-1">新建场地</h2>
    <NoticeBar v-if="phase === 'unknown'" variant="warn" title="建档结果待核实">
      <p v-if="!verifyAsked">上次提交没有收到明确结果，档案可能已经建立。请先刷新核对，确认没有建档再重新提交；重复提交会建出两条同名场地。</p>
      <p v-else>下方列表已按名称「{{ submitted?.name }}」筛选。列表里有这个场地就点开查看；确认没有，再用「重新提交」按原内容再提交一次。</p>
      <template #actions>
        <button type="button" class="btn btn-primary" @click="verify">刷新核对</button>
        <button type="button" class="btn btn-secondary" :disabled="resubmitting" @click="resubmit">{{ resubmitting ? '正在建档…' : '重新提交' }}</button>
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
    message="上次提交的结果还没有确认，场地可能已经建立。离开后请先在列表里按名称核对，再决定是否重新提交。"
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
import { isRoomView, useRoomApi, type RoomInput, type RoomView } from '../api'
import RoomInputFields from './RoomInputFields.vue'
import { normalizeRoomInput, type RoomFormErrors } from '../validation'

/**
 * 页内新建面板，三个阶段：form 填写、submitting 提交中、unknown 结果待核实。
 * 场地建档不带请求编号，且场地名称不是唯一键：结果未知时没有可以自动查询的凭据，
 * 停在待核实，由管理员按名称核对。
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
/** 是否点过「刷新核对」：核对过之后关闭面板不再弹确认，管理员已经看过列表。 */
const verifyAsked = ref(false)

const submitting = computed(() => phase.value === 'submitting')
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

/** 「重新提交」用同一份输入再发一次 POST，之后按提交的三种结果处理。 */
async function resubmit(): Promise<void> {
  const input = submitted.value
  if (!input || resubmitting.value) return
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
      enterUnknown()
      return
    }
    // 成功：详情缓存先写入返回的档案，列表缓存失效重取；面板由页面关闭并打开这个场地的详情。
    queryClient.setQueryData(['room', owner, view.id], view)
    void queryClient.invalidateQueries({ queryKey: ['rooms', owner] })
    phase.value = 'form'
    verifyAsked.value = false
    emit('created', view)
  } catch (error) {
    // 不是 ApiError 的异常（网络错误、超时已由适配层包装，这里是意料之外）：结果按未知处理。
    if (!(error instanceof ApiError)) {
      enterUnknown()
      return
    }
    if (isUnknownOutcome(error)) {
      enterUnknown()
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

function enterUnknown(): void {
  phase.value = 'unknown'
  verifyAsked.value = false
}

/** 刷新核对由页面执行：把地址栏的关键词换成提交的名称并回到第 1 页，列表按新键重新请求。 */
function verify(): void {
  verifyAsked.value = true
  emit('verify', submitted.value?.name ?? '')
}

/** 是否需要先确认才能关闭：结果待核实且管理员还没有核对过。 */
function needsConfirm(): boolean {
  return phase.value === 'unknown' && !verifyAsked.value
}

async function requestClose(): Promise<boolean> {
  if (!needsConfirm()) {
    emit('close')
    return true
  }
  const ok = await askConfirm()
  if (ok) emit('close')
  return ok
}

// 关闭确认：结果待核实时点「取消」、切换面板或离开本页都先弹这个对话框。
const confirming = ref(false)
let resolver: ((ok: boolean) => void) | null = null

function askConfirm(): Promise<boolean> {
  // 上一次还没回答的关闭请求按「不离开」处理，只保留最新的一次。
  resolveConfirm(false)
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

/** 打开面板后把它滚进视口并把焦点移到面板标题：列表滚到一半再打开面板时不会落在视口外。 */
async function focusPanel(): Promise<void> {
  root.value?.scrollIntoView({ block: 'start' })
  await nextTick()
  heading.value?.focus({ preventScroll: true })
}

defineExpose({
  focusPanel,
  requestClose,
  /** 离开确认与 confirmLeave 同一个判定：结果待核实且没有点过「刷新核对」时先弹确认，页面点行切详情时也用它决定是直接切换还是先确认。 */
  confirmLeave: requestClose,
  /** 是否点过「刷新核对」：核对过的面板可以不经确认直接收起或切换。 */
  hasVerified: () => verifyAsked.value,
})
</script>
