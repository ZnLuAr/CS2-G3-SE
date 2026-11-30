<template>
  <div class="page">
    <!-- 「没有找到这名会员」时状态卡自己带返回动作，顶部链接让位，避免同一页面出现两个去向互相矛盾的链接 -->
    <RouterLink v-if="!notFound" class="back" :to="detailPath">返回详情</RouterLink>

    <ErrorState v-if="notFound" title="没有找到这名会员" :message="notFoundMessage">
      <template #actions>
        <RouterLink class="btn btn-secondary" :to="exit.to">{{ exit.label }}</RouterLink>
      </template>
    </ErrorState>
    <LoadingState v-else-if="isPending" message="正在加载会员资料…" />
    <ErrorState
      v-else-if="isError"
      title="会员资料加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <form v-else-if="record" class="sheet form" novalidate aria-label="修改资料" @submit.prevent="submit">
      <NoticeBar v-if="notice" :variant="notice.variant">
        <p>{{ notice.text }}</p>
        <template v-if="notice.action" #actions>
          <RouterLink v-if="notice.action === 'back-to-list'" class="btn btn-secondary" :to="exit.to">返回会员列表</RouterLink>
          <button v-else-if="notice.action === 'load-latest'" type="button" class="btn btn-secondary" @click="loadLatest">载入最新值</button>
          <button v-else type="button" class="btn btn-secondary" :disabled="busy" @click="verify()">重新确认</button>
        </template>
      </NoticeBar>

      <div class="form__context">
        <MemberPlate :id="record.id" />
        <span>{{ record.name }}</span>
      </div>
      <p class="form__legend">带 * 的为必填项</p>
      <FormField id="member-name" label="姓名" required :error="errors.name">
        <template #default="{ id, invalid, required, describedby }">
          <input
            :id="id"
            v-model="name"
            class="input"
            type="text"
            name="name"
            autocomplete="off"
            :disabled="busy"
            :aria-invalid="invalid"
            :aria-required="required"
            :aria-describedby="describedby"
          />
        </template>
      </FormField>
      <FormField id="member-phone" label="联系方式" :hint="PHONE_HINT" :error="errors.phone">
        <template #default="{ id, invalid, describedby }">
          <input
            :id="id"
            v-model="phone"
            class="input"
            type="text"
            name="phone"
            autocomplete="off"
            :disabled="busy"
            :aria-invalid="invalid"
            :aria-describedby="describedby"
          />
        </template>
      </FormField>

      <div class="form__actions">
        <button type="submit" class="btn btn-primary" :disabled="!canSave">{{ saveLabel }}</button>
      </div>
    </form>

    <ConfirmDialog
      v-if="confirming"
      v-model:open="confirming"
      title="放弃已修改的内容？"
      message="返回后这次修改不会保存。"
      confirm-label="放弃"
      cancel-label="继续修改"
      danger
      @confirm="resolveLeave(true)"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave, RouterLink, useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import FormField from '../../../shared/components/FormField.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { ApiError, invalidFields, isUnknownOutcome, loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../shared/api/types'
import { isMemberView, useMemberApi, type MemberInput, type MemberView } from '../api'
import MemberPlate from '../components/MemberPlate.vue'
import { memberDetailPath } from '../listQuery'
import { markMemberSaved } from '../savedNotice'
import { canonicalMemberInput, normalizeMemberInput, sameMemberInput, type MemberFormErrors } from '../validation'

const PHONE_HINT = '可留空，最多 32 个字符。'
const INVALID_ID_MESSAGE = '会员编号应是不以 0 开头的正整数，请从会员列表重新进入。'
/** 后端对「档案不存在」和「越权查看」统一返回 404（不泄露档案是否存在），保存时也一样。 */
const NOT_FOUND_MESSAGE = '这名会员的档案不存在，或当前账号无法查看。'
const UNSAVED_MESSAGE = '保存没有成功，修改过的内容还在，改好后请再保存。'
const CONFLICT_MESSAGE = '保存结果未能确认，这份档案刚被其他人修改。'
// Q2 默认值：核实请求本身失败时的说明与动作（黄条 + 「重新确认」）。
const VERIFY_FAILED_MESSAGE = '暂时无法确认保存结果，请稍后再试。'

/** 页面阶段：idle 可编辑（含被拒绝、核实后留在表单）；saving 正在发 PUT；verifying 正在按会员编号核实。 */
type Phase = 'idle' | 'saving' | 'verifying'
/**
 * 表单顶部的提示条。action 是它附带的次按钮：back-to-list 回各自的会员列表（档案已不存在），
 * load-latest 用核实取回的最新值回填（此时 view 带着那份档案），reverify 重新核实。
 */
interface FormNotice {
  variant: 'err' | 'warn'
  text: string
  action: 'back-to-list' | 'load-latest' | 'reverify' | null
  view?: MemberView
}

const api = useMemberApi()
const queryClient = useQueryClient()
const route = useRoute()
const router = useRouter()
const { auth } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号与角色只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'
const role = auth.actor?.role

const memberId = computed<EntityId | undefined>(() => {
  const param = route.params.memberId
  return typeof param === 'string' && isEntityId(param) ? param : undefined
})
const detailPath = computed(() => (memberId.value ? memberDetailPath(memberId.value) : ''))
// 载入原值与详情页共用同一个查询键：从详情进来时直接用缓存，保存后写回缓存，详情页立刻看到新值。
const detailQueryKey = computed(() => ['member', owner, memberId.value])

// useQuery 返回一组 ref，解构后在模板里直接使用；查询键带上当前账号，取消信号交给接口适配。
const { data, isPending, isError, error, refetch } = useQuery({
  queryKey: detailQueryKey,
  queryFn: ({ queryKey, signal }) => api.getMember(queryKey[2] as EntityId, signal),
  // 编号不合法时根本不发请求，页面直接显示「没有找到这名会员」。
  enabled: computed(() => memberId.value !== undefined),
})

const notFound = computed(() => memberId.value === undefined
  || (isError.value && error.value instanceof ApiError && error.value.status === 404))
const notFoundMessage = computed(() => (memberId.value !== undefined ? NOT_FOUND_MESSAGE : INVALID_ID_MESSAGE))
/** 档案不存在时的返回入口：前台和管理员从各自的会员列表进来，回到那张列表。 */
const exit = role === 'admin' ? { label: '返回会员列表', to: '/admin/members' } : { label: '返回会员列表', to: '/front/members' }

/** 表单当前回填自哪份档案：载入的原值，或点「载入最新值」后的最新值；上下文行与脏标记都以它为准。 */
const record = ref<MemberView | null>(null)
const name = ref('')
const phone = ref('')
const errors = reactive<MemberFormErrors>({})
const phase = ref<Phase>('idle')
const notice = ref<FormNotice | null>(null)
/** 最近一次提交的规范化输入；结果未知后核实要与它比较。 */
const submitted = ref<MemberInput | null>(null)
// 保存成功后回详情不再弹离开确认；页面卸载后迟到的响应只同步缓存，不再碰界面。
let leaving = false
let disposed = false

const busy = computed(() => phase.value !== 'idle')
/** 原值按提交时的同一口径规范化（去首尾空白、空 → null），才能与输入公平比较。 */
const original = computed<MemberInput | null>(() => (record.value ? canonicalMemberInput(record.value) : null))
/** 当前输入的规范化值；不做长度校验，脏标记只看内容有没有变。 */
const current = computed(() => canonicalMemberInput({ name: name.value, phone: phone.value }))
const dirty = computed(() => original.value !== null && !sameMemberInput(current.value, original.value))
// Q1 默认值：未修改时「保存修改」禁用、不发 PUT（避免提交值等于原值时核实结论二义）。
const canSave = computed(() => !busy.value && dirty.value)
const saveLabel = computed(() => (phase.value === 'saving' ? '正在保存…' : phase.value === 'verifying' ? '正在确认…' : '保存修改'))
/** 保存或核实时发现档案已不存在：表单里的修改已无处保存，返回会员列表不再确认。 */
const memberGone = computed(() => notice.value?.action === 'back-to-list')

// 用户改动了某个字段，这个字段上的错误说明就不再对应输入内容，先清掉；表单顶部的说明留到下次提交时更新。
watch(name, () => { delete errors.name })
watch(phone, () => { delete errors.phone })

/** 用一份档案回填表单：输入框显示存储的值，原值与上下文行随它更新，脏标记回到未修改。 */
function fill(view: MemberView): void {
  record.value = view
  name.value = view.name
  phone.value = view.phone ?? ''
}

// 拿到原值后回填表单；用户已经改过内容、或正在保存与核实时，不用后来的查询结果覆盖输入。
watch(data, view => { if (view && !dirty.value && !busy.value) fill(view) }, { immediate: true })

function clearErrors(): void {
  delete errors.name
  delete errors.phone
}

/** 把服务器返回的最新值写进详情缓存，并让会员列表缓存失效：保存成功与核实取回最新值后都走这里。 */
function syncCache(view: MemberView): void {
  queryClient.setQueryData(detailQueryKey.value, view)
  void queryClient.invalidateQueries({ queryKey: ['members', owner] })
}

/** 保存已确认：给详情页留下「资料已保存」标记后回详情；先置 leaving，离开守卫不再弹确认。 */
function leaveAsSaved(): void {
  markMemberSaved(memberId.value as EntityId)
  leaving = true
  void router.push(detailPath.value)
}

/** 后端要求回登录页（401）或退出到服务不可用页（action=exit）的错误：全局处理器已接手，页面不再提示或核实。 */
function handledGlobally(error: unknown): boolean {
  return error instanceof ApiError && (error.payload.action === 'login' || error.payload.action === 'exit')
}

async function submit(): Promise<void> {
  // Q1 默认值：未修改时不发 PUT（按钮已禁用，这里是回车等隐式提交的兜底）。
  if (busy.value || !dirty.value) return
  clearErrors()
  const normalized = normalizeMemberInput({ name: name.value, phone: phone.value })
  // 前端校验不通过时只在字段下提示，不发请求。
  if (!normalized.input) {
    Object.assign(errors, normalized.errors)
    return
  }
  notice.value = null
  submitted.value = normalized.input
  phase.value = 'saving'
  try {
    const view = await api.updateMember(memberId.value as EntityId, normalized.input)
    // 2xx 但响应体不是合同形状的会员对象（空响应体、形状不对）不能当作已保存：按结果未知交给核实，不写缓存、不跳转。
    if (!isMemberView(view)) {
      if (disposed) return
      await verify()
      return
    }
    syncCache(view)
    if (disposed) return
    leaveAsSaved()
  } catch (error) {
    if (disposed) return
    if (handledGlobally(error)) {
      phase.value = 'idle'
      return
    }
    // 网络错误、5xx、action=verify：结果未知，不重发 PUT，改为按会员编号取最新值比较；接口适配之外抛出的异常同样按未知处理。
    if (isUnknownOutcome(error) || !(error instanceof ApiError)) {
      await verify()
      return
    }
    rejected(error)
  }
}

/** 明确被拒绝（422 / 403 / 404 等）：回到可编辑状态，输入不动。422 的 fields 都对得上输入框时只显示行内错误，其余在表单顶部说明。 */
function rejected(error: ApiError): void {
  phase.value = 'idle'
  const fields = error.status === 422 ? invalidFields(error) : []
  let inline = 0
  for (const field of fields) {
    if (field === 'name' || field === 'phone') {
      errors[field] = error.payload.message
      inline += 1
    }
  }
  if (fields.length > 0 && inline === fields.length) return
  notice.value = error.status === 404
    ? { variant: 'err', text: NOT_FOUND_MESSAGE, action: 'back-to-list' }
    : { variant: 'err', text: error.payload.message, action: null }
}

/**
 * 结果未知后的核实（自动触发，或用户点「重新确认」）：按会员编号取最新值，与提交值、原值比较。
 * 等于提交值视为已保存；等于原值视为没有保存；两者都不等说明被其他人改了。核实请求本身失败、
 * 或返回的响应体不是合同形状的会员对象时留在表单等用户再试。
 */
async function verify(): Promise<void> {
  const sent = submitted.value
  const before = original.value
  if (!sent || !before || phase.value === 'verifying') return
  phase.value = 'verifying'
  try {
    const view = await api.getMember(memberId.value as EntityId)
    // 没法比较的响应体不进缓存，也不拿去回填表单。
    if (!isMemberView(view)) {
      if (disposed) return
      verifyFailed()
      return
    }
    const latest = canonicalMemberInput(view)
    if (sameMemberInput(latest, sent)) {
      syncCache(view)
      if (disposed) return
      leaveAsSaved()
      return
    }
    // 服务器上现在就是这份值，先写进详情缓存；页面已经卸载（用户在核实期间确认离开）时到此为止。
    queryClient.setQueryData(detailQueryKey.value, view)
    if (disposed) return
    phase.value = 'idle'
    notice.value = sameMemberInput(latest, before)
      ? { variant: 'err', text: UNSAVED_MESSAGE, action: null }
      : { variant: 'warn', text: CONFLICT_MESSAGE, action: 'load-latest', view }
  } catch (error) {
    if (disposed) return
    if (handledGlobally(error)) {
      phase.value = 'idle'
      return
    }
    // 核实被明确拒绝（404 档案已不存在、403 无权查看）：按保存被拒绝的同一套提示处理。
    if (error instanceof ApiError && error.status !== null && error.status < 500) {
      rejected(error)
      return
    }
    // Q2 默认值：网络错误、5xx、适配之外的异常都说明暂时无法确认，不发第二次 PUT。
    verifyFailed()
  }
}

/** 核实没能得出结论（请求失败或响应体不是会员对象）：回到可编辑状态，黄条提示并提供「重新确认」；不发第二次 PUT。 */
function verifyFailed(): void {
  phase.value = 'idle'
  notice.value = { variant: 'warn', text: VERIFY_FAILED_MESSAGE, action: 'reverify' }
}

/** 「载入最新值」：用核实取回的档案回填表单，原值随它更新，提示条清掉；不发请求。 */
function loadLatest(): void {
  const view = notice.value?.view
  if (!view) return
  clearErrors()
  notice.value = null
  fill(view)
}

// 离开确认：有未保存修改时用对话框询问；保存成功后的跳转与档案不存在时的返回不询问。
const confirming = ref(false)
let leaveResolver: ((leave: boolean) => void) | null = null

onBeforeRouteLeave(() => {
  if (leaving || memberGone.value) return true
  // Q4 默认值：保存中与核实中也弹确认（修改资料没有待核实记录，放行会丢掉核实机会）；改为直接放行时在这里加 `if (busy.value) return true`。
  if (!dirty.value && !busy.value) return true
  // 上一次还没回答的离开请求按「继续修改」处理，只保留最新的一次。
  resolveLeave(false)
  confirming.value = true
  return new Promise<boolean>(resolve => { leaveResolver = resolve })
})

function resolveLeave(leave: boolean): void {
  confirming.value = false
  const resolve = leaveResolver
  leaveResolver = null
  resolve?.(leave)
}

// 对话框被关闭（Esc、点遮罩、「继续修改」）都视为不离开。
watch(confirming, open => { if (!open) resolveLeave(false) })
onBeforeUnmount(() => {
  disposed = true
  if (leaveResolver) resolveLeave(true)
})
</script>
