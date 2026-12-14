<template>
  <div class="page">
    <p class="section-title">提交评价</p>
    <ReviewResultPanel v-if="phase === 'success' && result" :review="result" @again="again" @browse="browse" />

    <ReviewCreateForm
      v-else-if="phase === 'form' || phase === 'submitting'"
      ref="formRef"
      :submitting="phase === 'submitting'"
      @submit="startSubmit"
    >
      <NoticeBar v-if="formError" variant="err">{{ formError }}</NoticeBar>
    </ReviewCreateForm>

    <!-- 待核实面板在待核实、核实进行中与面板发起的重发期间保持渲染；重发被拒留在面板显示原因，不换回表单。 -->
    <section v-else class="sheet result-block" aria-label="评价结果待核实">
      <NoticeBar variant="warn" title="评价结果待核实">
        <p>上次提交没有收到明确结果，这条预约可能已经评价过了。</p>
        <p v-if="recordId !== null">
          <template v-if="note === 'notFound'">刚刚查询过，还没有查到这次提交的结果。可以稍后再查，或按原内容重试。</template>
          <template v-else-if="note === 'failed'">暂时无法查询，请稍后再试。</template>
        </p>
        <p v-else>暂时无法查询这次提交的结果，可以直接重试；如果已经评价过，会提示已评价。</p>
      </NoticeBar>
      <NoticeBar v-if="panelError" variant="err">{{ panelError }}</NoticeBar>
      <p v-if="lastInput" class="pending-note">以下是将要按原内容重新提交的内容。</p>
      <dl v-if="lastInput" class="kv">
        <dt>预约编号</dt><dd class="num">{{ lastInput.bookingId }}</dd>
        <dt>评分</dt><dd><span class="rating-badge" aria-hidden="true">★</span><span class="num">{{ lastInput.rating }}</span> 星</dd>
        <dt>留言</dt><dd>{{ lastInput.comment || '（无留言）' }}</dd>
      </dl>
      <div class="form__actions">
        <button v-if="recordId !== null" type="button" class="btn btn-primary" :disabled="busy" @click="verify">
          {{ verifying ? '正在查询…' : '再查一次' }}
        </button>
        <button type="button" class="btn btn-secondary" :disabled="busy" @click="retry">
          {{ resending ? '正在提交…' : '按原内容重试' }}
        </button>
      </div>
    </section>

    <!-- 成功面板替换表单位置，下方的本人评价列表保留：失效缓存后刚提交的这条出现在面板下方，「查看已提交的评价」滚动到列表段。 -->
    <p class="section-title">已提交的评价</p>
    <div ref="listAnchor">
      <ReviewListPanel variant="member" />
    </div>
  </div>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { ApiError, invalidFields, isUnknownOutcome } from '../../../shared/api/errors'
import { isReviewView, useReviewApi, type ReviewCreateInput, type ReviewView } from '../api'
import ReviewCreateForm, { type ReviewFormInput } from '../components/ReviewCreateForm.vue'
import ReviewListPanel from '../components/ReviewListPanel.vue'
import ReviewResultPanel from '../components/ReviewResultPanel.vue'

/**
 * 会员页：上段提交评价表单（成功后由结果面板替换），下段本人评价列表。
 * 提交结果未知时进待核实面板：评价不是请求编号操作，不走 sessionStorage 待核实记录与横幅，
 * 只按 503 verify 附带的 recordId 查详情核实；数据库 UNIQUE(booking_id) 保证重试不会重复写库。
 * 待核实面板用只读键值显示上次提交的原内容——「按原内容重试」前用户看得到将要重发什么。
 * 面板在待核实、核实进行中与面板发起的重发期间保持渲染，重发被拒绝时留在面板显示原因，
 * 用户输入不因核实或重发在途而被空表单替换。
 */
type Phase = 'form' | 'submitting' | 'verifying' | 'pending' | 'resending' | 'success'
/** 待核实面板里的查询说明：unchecked 还没有查询结果，notFound 查到「不存在」，failed 查询本身失败。 */
type Note = 'unchecked' | 'notFound' | 'failed'

const api = useReviewApi()
const queryClient = useQueryClient()
const { auth } = useAppContext()

// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'

const formRef = ref<InstanceType<typeof ReviewCreateForm> | null>(null)
const listAnchor = ref<HTMLElement | null>(null)
const phase = ref<Phase>('form')
const note = ref<Note>('unchecked')
/** 结果未知那次的提交输入与核实编号；重试按原内容原样重发。 */
const lastInput = ref<ReviewCreateInput | null>(null)
const recordId = ref<string | null>(null)
const result = ref<ReviewView | null>(null)

const busy = computed(() => phase.value === 'submitting' || phase.value === 'verifying' || phase.value === 'resending')
/** 待核实面板两个动作各自的进行中标记；面板在 verifying / resending 期间保持渲染，按钮文案随之切换并禁用。 */
const verifying = computed(() => phase.value === 'verifying')
const resending = computed(() => phase.value === 'resending')

/** 提交入口：表单组件已做过前端校验，这里只发请求。 */
async function startSubmit(input: ReviewFormInput): Promise<void> {
  if (busy.value) return
  note.value = 'unchecked'
  recordId.value = null
  lastInput.value = { bookingId: input.bookingId, rating: input.rating, comment: input.comment }
  phase.value = 'submitting'
  await send(lastInput.value, 'form')
}

/** 重试：原样重发上次结果未知的输入；重发期间面板保持渲染，被拒时留在面板显示原因。 */
async function retry(): Promise<void> {
  const input = lastInput.value
  if (!input || busy.value) return
  phase.value = 'resending'
  await send(input, 'panel')
}

/** source 区分这次发送从哪一侧发起：表单提交被拒不进待核实面板，面板重发被拒不回到表单。 */
async function send(input: ReviewCreateInput, source: 'form' | 'panel'): Promise<void> {
  try {
    const review = await api.createReview(input)
    // 2xx 但响应体不是评价对象（空串、null 等）：结果按未知处理，不能带着它进成功态。
    if (!isReviewView(review)) {
      enterPanel()
      return
    }
    confirmed(review)
  } catch (error) {
    // 接口适配把请求失败都包成 ApiError；走到这里的是意料之外的异常，结果同样按未知处理。
    if (!(error instanceof ApiError)) {
      enterPanel()
      return
    }
    if (isUnknownOutcome(error)) {
      // exit 时全局已跳到服务不可用页，本页停在待核实面板即可；verify 按编号自动核实一次。
      if (error.payload.action === 'exit') {
        enterPanel()
        return
      }
      recordId.value = error.payload.recordId
      if (recordId.value !== null) {
        await verify()
        return
      }
      enterPanel()
      return
    }
    // 401 由全局处理器回登录页。
    if (error.status === 401) {
      enterPanel()
      return
    }
    rejected(error, source)
  }
}

/**
 * 明确被拒绝（422 / 403 / 404 / 409）：表单发起的提交回到表单显示原因，保留已填内容；
 * 面板发起的重发留在待核实面板显示原因，只读清单里的原内容仍可见。
 */
function rejected(error: ApiError, source: 'form' | 'panel'): void {
  if (error.status === 409 && error.payload.errorType === 'ConflictError') {
    // 重复评价：极大概率是上次「结果未知」的那次已经成功，按已提交处理并刷新列表。
    // 这里刻意不用 error.payload.message：后端消息「这条预约已有评价」解释的是冲突原因，
    // 页面要把 409 转述成「上次提交已成功」的结论，固定文案不随 backend 措辞变化。
    void queryClient.invalidateQueries({ queryKey: ['reviews', owner] })
    if (source === 'panel') {
      phase.value = 'pending'
      panelError.value = '这条预约已经评价过了。'
      return
    }
    phase.value = 'form'
    formError.value = '这条预约已经评价过了。'
    return
  }
  if (source === 'panel') {
    phase.value = 'pending'
    panelError.value = statusMessage(error)
    return
  }
  phase.value = 'form'
  formError.value = statusMessage(error)
  const fields = error.status === 422 ? invalidFields(error) : []
  const inline: Array<'bookingId' | 'rating' | 'comment'> = []
  for (const field of fields) {
    if (field === 'bookingId' || field === 'rating' || field === 'comment') {
      formRef.value?.setFieldError(field, error.payload.message)
      inline.push(field)
    }
  }
  // 422 且每个字段都对得上输入框时只显示行内错误；其余情况在表单顶部显示后端说明。
  formError.value = fields.length === 0 || inline.length !== fields.length ? error.payload.message : null
}

/** 待核实面板：不再自动重发 POST，等用户「再查一次」或「按原内容重试」。 */
function enterPanel(): void {
  phase.value = 'pending'
}

/** 按 recordId 查详情核实；用户点「再查一次」与结果未知后的自动核实都走这里。 */
async function verify(): Promise<void> {
  const id = recordId.value
  if (!id) return
  phase.value = 'verifying'
  try {
    const review = await api.getReview(id)
    // 2xx 但响应体不是评价对象：这次查询不算数，按查询失败处理。
    if (!isReviewView(review)) {
      queryFailed()
      return
    }
    confirmed(review)
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      phase.value = 'pending'
      note.value = 'notFound'
      return
    }
    // 其余失败（含意料之外的非 ApiError 异常）：面板说明暂时无法查询。
    queryFailed()
  }
}

function queryFailed(): void {
  phase.value = 'pending'
  note.value = 'failed'
}

function confirmed(review: ReviewView): void {
  // 先失效本人评价列表缓存，再判断页面是否已卸载：迟到的成功只留缓存失效，不写已卸载页面的状态。
  void queryClient.invalidateQueries({ queryKey: ['reviews', owner] })
  if (unmounted) return
  result.value = review
  phase.value = 'success'
  note.value = 'unchecked'
  recordId.value = null
  lastInput.value = null
  // 成功确认后清掉两侧的失败提示，避免「再评价一条」回到表单时残留上一次的原因。
  formError.value = null
  panelError.value = null
}

/** 待核实/成功面板之外提交失败时的表单顶部说明；字段行内错误由表单组件在提交前自查，服务端 422 的字段消息进这里。 */
const formError = ref<string | null>(null)

/** 待核实面板里上一次重发被拒绝的原因；再次重发的在途期间保留显示，提交确认成功时清掉。 */
const panelError = ref<string | null>(null)

function statusMessage(error: ApiError): string {
  return error.payload.message
}

/** 「再评价一条」：回到空表单。 */
function again(): void {
  result.value = null
  phase.value = 'form'
  formError.value = null
  formRef.value?.reset()
}

/** 「查看已提交的评价」：滚到列表段。 */
function browse(): void {
  listAnchor.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

// 页面已卸载：之后请求才成功时只失效列表缓存（见 confirmed），失败不提示——
// 用户回到本页重填重提交由 409「已评价」文案兜底，数据库 UNIQUE(booking_id) 保证不会重复写库。
let unmounted = false
onBeforeUnmount(() => { unmounted = true })
</script>
