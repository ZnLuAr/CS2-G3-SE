<template>
  <form ref="root" class="sheet form coach-create" novalidate aria-labelledby="coach-create-title" @submit.prevent="submit">
    <h2 id="coach-create-title" ref="heading" class="sr-only" tabindex="-1">新建教练</h2>
    <NoticeBar v-if="phase === 'unknown'" variant="warn" title="建档结果待核实">
      <!-- 提示按核实结论给：查到这次提交建的档案按成功处理（不在这里显示），查不到与查询失败停在各自的说明 -->
      <p v-if="verifyNote === 'checking'">正在按请求编号核对这次提交…</p>
      <p v-else-if="verifyNote === 'notFound'">这次提交没有建立教练档案。点「重新提交」按原内容再提交一次：沿用同一请求编号，服务端已记录过这次提交就返回首次创建的档案，不会建出第二份。</p>
      <p v-else>暂时无法查询，请稍后再点「重新确认」；或点「取消」收起表单，稍后回来继续处理。</p>
      <!-- 按钮的 DOM 顺序固定，主次只换类名：「查不到」把主按钮换成「重新提交」，其余结论主按钮都是「重新确认」 -->
      <template #actions>
        <button ref="verifyButton" type="button" class="btn" :class="verifyPrimary ? 'btn-primary' : 'btn-secondary'" @click="verify">重新确认</button>
        <button type="button" class="btn" :class="resubmitPrimary ? 'btn-primary' : 'btn-secondary'" :disabled="resubmitting" @click="resubmit">{{ resubmitting ? '正在建档…' : '重新提交' }}</button>
      </template>
    </NoticeBar>
    <!-- 顶部错误提示条可以承接焦点：只在表单顶部有说明（422 字段对不上输入框等）时出现 -->
    <div v-else-if="formError" ref="formNotice" class="coach-form__notice" tabindex="-1">
      <NoticeBar variant="err">{{ formError }}</NoticeBar>
    </div>

    <div class="coach-form__main">
      <p class="form__legend">带 * 的为必填项</p>
      <CoachInputFields ref="inputFields" :model-value="draft" :errors="errors" :readonly="busy" @update:model-value="patchDraft" />
      <div class="form__actions">
        <button type="button" class="btn btn-secondary" :disabled="submitting" @click="requestClose">取消</button>
        <button v-if="phase !== 'unknown'" type="submit" class="btn btn-primary" :disabled="submitting">{{ submitting ? '正在建档…' : '创建教练' }}</button>
      </div>
    </div>
    <!-- 宽屏下的右列说明：只写这页成立的事实与动作；窄屏单列时排在表单之后 -->
    <aside class="coach-form__aside">
      <p class="footnote">建档只建立教练档案，不创建登录账号。教练账号要在账号管理里关联这份档案。</p>
      <p class="footnote">联系方式在列表里脱敏显示，完整号码只在详情里出现。</p>
      <p class="footnote">建档后可以在详情里修改资料或停用教练。</p>
    </aside>
  </form>
  <ConfirmDialog
    v-if="confirming"
    v-model:open="confirmOpen"
    title="提交结果还没有确认？"
    :message="confirmMessage"
    :cancel-label="confirming === 'leave' ? '留在此页' : undefined"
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
import { newRequestId } from '../../../../shared/requests'
import { isCoachView, useCoachApi, type CoachInput, type CoachView } from '../api'
import CoachInputFields from './CoachInputFields.vue'
import { normalizeCoachInput, type CoachFormErrors } from '../validation'

/**
 * 页内新建面板，三个阶段：form 填写、submitting 提交中、unknown 结果待核实。
 * 建档请求带请求编号（与会员建档同一个生成器）：结果未知时按请求编号核实，查到就是这次提交建的档案；
 * 「重新提交」沿用同一请求编号与同一份请求体，服务端已记录过就返回首次创建的档案，不会建出第二份。
 */
type Phase = 'form' | 'submitting' | 'unknown'
/** 按请求编号核实的查询结果：查到按成功处理（不在这里显示），查不到与查询失败停在各自的说明。 */
type VerifyNote = 'checking' | 'notFound' | 'failed'

const emit = defineEmits<{ close: []; created: [view: CoachView] }>()

const api = useCoachApi()
const queryClient = useQueryClient()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号只在 setup 读一次。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

const draft = reactive({ name: '', phone: '' })
// 输入框组件按「整份值」发出更新，这里落回两个字段：draft 是 const reactive，整体替换会丢掉响应性。
function patchDraft(value: { name: string; phone: string }): void {
  draft.name = value.name
  draft.phone = value.phone
}
const errors = reactive<CoachFormErrors>({})
const formError = ref<string | null>(null)
const phase = ref<Phase>('form')
/** 结果未知后保留提交时的输入，「重新提交」按同一份内容再发一次。 */
const submitted = ref<CoachInput | null>(null)
/** 待核实这次提交的请求编号：「重新提交」沿用它；下一次全新提交换成新生成的编号。 */
const pendingRequestId = ref<string | null>(null)
const verifyNote = ref<VerifyNote>('checking')
const verifyChecking = ref(false)
/** 核实流程的代次：每次启动核实或「重新提交」都加一，迟到的上一轮按代次失效，不再动在途标志。 */
let verifyGeneration = 0
/** 是否核对过（核实得出「这次提交没有建出档案」的结论或点过「重新确认」）：核对过之后关闭面板不再弹确认。
    点「重新提交」会回到未核对：新的在途建档命令期间出口仍先确认。 */
const verifyAsked = ref(false)

const submitting = computed(() => phase.value === 'submitting')
const resubmitting = ref(false)
/** 待核实期间两个输入保持显示提交的值但只读；提交期间同样只读。 */
const busy = computed(() => submitting.value || phase.value === 'unknown' || resubmitting.value)

/** 待核实按钮的主次跟着结论走：「查不到」把主按钮换成「重新提交」，其余（查询中、查询失败）主按钮都是「重新确认」。 */
const resubmitPrimary = computed(() => verifyNote.value === 'notFound')
const verifyPrimary = computed(() => !resubmitPrimary.value)

// 用户改动了某个字段，这个字段上的错误说明就不再对应输入内容，先清掉；表单顶部的说明留到下次提交时更新。
watch(() => draft.name, () => { delete errors.name })
watch(() => draft.phone, () => { delete errors.phone })

function clearErrors(): void {
  delete errors.name
  delete errors.phone
  formError.value = null
}

async function submit(): Promise<void> {
  if (busy.value) return
  clearErrors()
  const normalized = normalizeCoachInput({ ...draft })
  // 前端校验不通过时不发请求，错误留在字段下，输入保留。
  if (!normalized.input) {
    Object.assign(errors, normalized.errors)
    return
  }
  phase.value = 'submitting'
  // 每次全新提交生成新的请求编号：同一个待核实提交的重试沿用同一个编号。
  await send(normalized.input, newRequestId())
}

/** 「重新提交」用同一份输入、同一个请求编号再发一次 POST（服务端幂等：已记录就返回首次创建的档案），之后按提交的三种结果处理。
    重新提交先作废旧核实的在途查询：加一代代次让在途的旧核实返回后按代次失效（不动在途标志、不改提示），
    新一轮结果未知时由 enterUnknown 启动核实，不会被旧标志挡在「正在核对」。 */
async function resubmit(): Promise<void> {
  const input = submitted.value
  const requestId = pendingRequestId.value
  if (!input || !requestId || resubmitting.value) return
  // 重新提交是一次新的在途建档命令：回到「未核对」状态，POST 在途期间走出口与全新提交同样先确认。
  verifyAsked.value = false
  const generation = ++verifyGeneration
  resubmitting.value = true
  try {
    await send(input, requestId)
  } finally {
    // 只在代次没换时清在途标志：send 期间新一轮核实可能已经加了代次，标志归它。
    if (verifyGeneration === generation) verifyChecking.value = false
    resubmitting.value = false
  }
}

async function send(input: CoachInput, requestId: string): Promise<void> {
  submitted.value = input
  pendingRequestId.value = requestId
  try {
    const view = await api.createCoach(input, requestId)
    // 2xx 但响应体不是教练档案：结果按未知处理，不能带着它进成功态。
    if (!isCoachView(view)) {
      enterUnknown()
      return
    }
    // 成功：详情缓存先写入返回的档案，列表缓存失效重取；面板由页面关闭并打开这位教练的详情。
    queryClient.setQueryData(['coach', owner, view.id], view)
    void queryClient.invalidateQueries({ queryKey: ['coaches', owner] })
    phase.value = 'form'
    verifyAsked.value = false
    pendingRequestId.value = null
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
    // 401 由全局处理器回登录页，这里只把提交状态复位；请求编号一并清掉，面板回到普通表单态。
    if (error.status === 401) {
      phase.value = 'form'
      pendingRequestId.value = null
      return
    }
    rejected(error)
  }
}

/** 明确被拒绝（403、422）：表单恢复可编辑，输入保留。提交按钮在请求期间被禁用、焦点已掉到页面，
    失败后把焦点移到出错的输入（行内错误时）或表单顶部的提示条，不让焦点停在页面顶部。 */
function rejected(error: ApiError): void {
  phase.value = 'form'
  pendingRequestId.value = null
  const fieldNames = error.status === 422 ? invalidFields(error) : []
  const inline: Array<'name' | 'phone'> = []
  for (const field of fieldNames) {
    if (field === 'name' || field === 'phone') {
      errors[field] = error.payload.message
      inline.push(field)
    }
  }
  // 422 且每个字段都对得上输入框时只显示行内错误；其余情况在表单顶部显示后端说明。
  if (fieldNames.length === 0 || inline.length !== fieldNames.length) formError.value = error.payload.message
  void nextTick(() => {
    // 管理员已把焦点移到面板外（例如侧栏）就不拉回：迟到的失败不抢焦点。
    if (!canTakeFocus()) return
    if (inline.length > 0) inputFields.value?.focusField(inline[0])
    else formNotice.value?.focus({ preventScroll: true })
  })
}

function enterUnknown(): void {
  phase.value = 'unknown'
  verifyAsked.value = false
  // 提交按钮随 unknown 态一起消失、焦点已掉到页面；提示条出现后把焦点放到「重新确认」，
  // 自动核实在这之后启动：先把焦点放稳，再开始查询。
  void nextTick(() => {
    // 管理员已把焦点移到面板外（例如侧栏）就不拉回。
    if (canTakeFocus()) verifyButton.value?.focus()
    void verifyByRequest()
  })
}

/** 按请求编号核实：查到的就是这次提交建的档案，直接按成功处理；404 是「这次提交没有建出档案」，
    其余失败是「查询失败」。核实查询用独立键（含 'by-request' 段）：404 只记在核实自己的键上，
    不把详情键的查询状态记成错误；核实成功后再把档案写进详情缓存。 */
async function verifyByRequest(): Promise<void> {
  const pending = submitted.value
  const requestId = pendingRequestId.value
  if (!pending || !requestId || verifyChecking.value) return
  const generation = ++verifyGeneration
  verifyChecking.value = true
  verifyNote.value = 'checking'
  try {
    // 核实是一次性的主动查询，离线时不挂起等联网，直接落到暂时无法查询（networkMode: 'always'）。
    const view = await queryClient.fetchQuery({
      queryKey: ['coach', owner, 'by-request', requestId],
      queryFn: () => api.getCoachByRequest(requestId),
      staleTime: 0,
      retry: false,
      networkMode: 'always',
    })
    // await 期间管理员用「重新提交」换了输入：迟到的结果属于上一次，直接丢弃。
    if (submitted.value !== pending || pendingRequestId.value !== requestId) return
    if (!isCoachView(view)) {
      verifyNote.value = 'failed'
      return
    }
    // 与正常成功同一去向：回表单态、列表缓存失效重取，页面打开这位教练的详情并提示已建档。
    queryClient.setQueryData(['coach', owner, view.id], view)
    phase.value = 'form'
    verifyAsked.value = false
    pendingRequestId.value = null
    void queryClient.invalidateQueries({ queryKey: ['coaches', owner] })
    emit('created', view)
  } catch (queryError) {
    if (submitted.value !== pending || pendingRequestId.value !== requestId) return
    if (queryError instanceof ApiError && queryError.status === 404) {
      verifyNote.value = 'notFound'
      verifyAsked.value = true
      return
    }
    verifyNote.value = 'failed'
  } finally {
    // 只在代次没换时清在途标志：期间「重新提交」加了代次的话，标志已归新一轮流程。
    if (verifyGeneration === generation) verifyChecking.value = false
  }
}

/** 重新确认：再按请求编号查一次。自动核实还在途时也要能发起：作废那一轮（加一代代次、
    收走在途标志），按新一轮启动；挂起的旧查询返回后不改动这次的提示。 */
function verify(): void {
  verifyAsked.value = true
  verifyGeneration += 1
  verifyChecking.value = false
  void verifyByRequest()
}

/** 是否需要先确认才能关闭：提交在途（结果还没回来）或结果待核实且管理员还没有核对过。
    提交在途就走出口的话，迟到的「结果未知且核实失败」没有人接，列表缓存不失效、
    下一次全新提交换新请求编号，可能建出重复档案；先确认把管理员留在页面等结果。
    「重新提交」在途期间也按未核对处理：之前核对过的结论随新的在途命令作废。 */
function needsConfirm(): boolean {
  if (phase.value === 'submitting') return true
  return phase.value === 'unknown' && !verifyAsked.value
}

/** 收起待核实的面板：待核实状态只保留在面板内，收起即结束这次提交的核实。 */
function closeAfterVerify(): void {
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

/** 离开本页前的确认（页面的路由离开守卫调用）：只决定是否离开，确认通过后什么都不做——
    不改地址栏也不收起面板。离开守卫还在等这个确认的期间改地址栏会另起一次导航，
    把正在进行的跳转按「已取消」丢掉，管理员点了「仍然离开」却留在本页；
    面板与草稿随路由切换自然卸载，不需要先收起。 */
async function confirmLeave(): Promise<boolean> {
  if (!needsConfirm()) return true
  return askConfirm('leave')
}

// 关闭确认：结果待核实时面板内收起与离开本页都先弹这个对话框，两条路径的说明不同。
const confirming = ref<'close' | 'leave' | null>(null)
let resolver: ((ok: boolean) => void) | null = null

/** 两条路径的说明都指出待核实状态随面板结束：离开本页面板随路由卸载，收起则是管理员主动结束。首句相同。 */
const confirmMessage = computed(() => confirming.value === 'leave'
  ? '上次提交的结果还没有确认，教练可能已经建档。离开后这次待核实状态不会保留，请先在列表里确认没有重复建档，再决定是否重新提交。'
  : '上次提交的结果还没有确认，教练可能已经建档。收起后这次待核实状态不会保留，请先在列表里确认没有重复建档，再决定是否重新提交。')

// 对话框的 open 双向绑定：confirming 记录的是来源，关掉（Esc、点遮罩、取消按钮）都按「不离开」收场。
const confirmOpen = computed({
  get: () => confirming.value !== null,
  set: (open: boolean) => { if (!open) resolveConfirm(false) },
})

function askConfirm(kind: 'close' | 'leave'): Promise<boolean> {
  // 上一次还没回答的关闭请求按「不离开」处理，只保留最新的一次。
  resolveConfirm(false)
  confirming.value = kind
  return new Promise<boolean>(resolve => { resolver = resolve })
}

function resolveConfirm(ok: boolean): void {
  confirming.value = null
  const resolve = resolver
  resolver = null
  resolve?.(ok)
}

// 对话框被关闭（Esc、点遮罩、取消按钮）都视为不离开。
watch(confirming, kind => { if (kind === null) resolveConfirm(false) })

const root = ref<HTMLFormElement | null>(null)
const heading = ref<HTMLHeadingElement | null>(null)

/** 焦点是否还在页面主体或本面板内：请求在途时管理员可能已把焦点移到别处（例如侧栏），
    这时迟到的失败或结果不把焦点拉回，只有焦点还在这两处时才移动它。 */
function canTakeFocus(): boolean {
  const active = document.activeElement
  return active === document.body || (active !== null && root.value?.contains(active) === true)
}
/** 待核实的「重新确认」按钮：结果未知后焦点落到这里。 */
const verifyButton = ref<HTMLButtonElement | null>(null)
/** 表单顶部的提示条外壳：只在表单顶部有说明时出现，被拒后承接焦点。 */
const formNotice = ref<HTMLDivElement | null>(null)
const inputFields = ref<InstanceType<typeof CoachInputFields> | null>(null)

/** 打开面板后把它滚进视口并把焦点移到面板标题：列表滚到一半再打开面板时不会落在视口外。 */
async function focusPanel(): Promise<void> {
  root.value?.scrollIntoView({ block: 'start' })
  await nextTick()
  heading.value?.focus({ preventScroll: true })
}

defineExpose({ focusPanel, requestClose, confirmLeave })
</script>
