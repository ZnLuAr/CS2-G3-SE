<template>
  <div class="page">
    <RouterLink class="back" :to="exit.to">{{ exit.label }}</RouterLink>

    <section v-if="phase === 'success' && result" class="sheet result-block" aria-label="建档结果">
      <NoticeBar variant="ok" title="已建档">{{ result.name }}的档案已建立，会员编号 {{ result.id }}。</NoticeBar>
      <MemberCard :member="result" />
      <div class="form__actions">
        <RouterLink class="btn btn-primary" :to="memberDetailPath(result.id)">查看详情</RouterLink>
        <button type="button" class="btn btn-secondary" @click="reset">继续建档</button>
      </div>
      <p class="footnote">办理销售：相关功能未实现</p>
    </section>

    <form v-else class="sheet form" novalidate aria-label="会员建档" @submit.prevent="submit">
      <NoticeBar v-if="panel" variant="warn" title="建档结果待核实">
        <p>上次提交没有收到明确结果，档案可能已经建立。查询或重试都使用同一个编号，不会重复建档。</p>
        <p v-if="note === 'notFound'">刚刚查询过，还没有查到这次提交的结果。可以稍后再查，或按原内容重试。</p>
        <p v-else-if="note === 'failed'">暂时无法查询，请稍后再试。</p>
      </NoticeBar>
      <NoticeBar v-else-if="formError" variant="err">{{ formError }}</NoticeBar>

      <p class="form__legend">带 * 的为必填项</p>
      <FormField id="member-name" label="姓名" required :hint="panel ? FROZEN_HINT : undefined" :error="errors.name">
        <template #default="{ id, invalid, required, describedby }">
          <input
            :id="id"
            v-model="name"
            class="input"
            type="text"
            name="name"
            autocomplete="off"
            :readonly="frozen"
            :aria-invalid="invalid"
            :aria-required="required"
            :aria-describedby="describedby"
          />
        </template>
      </FormField>
      <FormField
        id="member-phone"
        label="联系方式"
        :hint="panel ? FROZEN_HINT : '可留空，最多 32 个字符。列表里只显示前 3 位和后 4 位。'"
        :error="errors.phone"
      >
        <template #default="{ id, invalid, describedby }">
          <input
            :id="id"
            v-model="phone"
            class="input"
            type="text"
            name="phone"
            autocomplete="off"
            :readonly="frozen"
            :aria-invalid="invalid"
            :aria-describedby="describedby"
          />
        </template>
      </FormField>

      <div class="form__actions">
        <template v-if="panel">
          <button type="button" class="btn btn-primary" :disabled="busy" @click="verify">
            {{ phase === 'verifying' ? '正在查询…' : '查询建档结果' }}
          </button>
          <button type="button" class="btn btn-secondary" :disabled="busy" @click="retry">
            {{ phase === 'submitting' ? '正在建档…' : '按原内容重试' }}
          </button>
        </template>
        <template v-else>
          <RouterLink class="btn btn-secondary" :to="exit.to">取消</RouterLink>
          <button type="submit" class="btn btn-primary" :disabled="submitting">{{ submitting ? '正在建档…' : '建档' }}</button>
        </template>
      </div>
      <p class="footnote">建档只建立会员档案，不创建登录账号。办卡、约课要在建档之后办理。</p>
    </form>

    <ConfirmDialog
      v-if="confirming"
      v-model:open="confirming"
      title="放弃已填写的内容？"
      message="姓名和联系方式还没有建立档案，返回后需要重新填写。"
      confirm-label="放弃"
      cancel-label="继续填写"
      danger
      @confirm="resolveLeave(true)"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave, RouterLink, useRouter, type RouteLocationNormalized } from 'vue-router'
import { useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import FormField from '../../../shared/components/FormField.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { ApiError, invalidFields, isUnknownOutcome } from '../../../shared/api/errors'
import type { PendingCommand } from '../../../shared/pendingCommands'
import { newRequestId } from '../../../shared/requests'
import MemberCard from '../components/MemberCard.vue'
import { isMemberView, useMemberApi, type MemberInput, type MemberView } from '../api'
import { memberDetailPath } from '../listQuery'
import { isMemberInput, normalizeMemberInput, type MemberFormErrors } from '../validation'

const FROZEN_HINT = '核实期间这两项不能修改。'
const STORAGE_ERROR = '浏览器存储不可用，无法记录本次建档的请求编号。请允许本站使用站点存储后刷新页面再试。'
const REQUEST_ID_CONFLICT = '请求编号已被其他操作使用，请重新提交。'

/**
 * 页面阶段：form 填写；submitting 正在发 POST；verifying 正在按编号查询；pending 查询后仍无结果，等用户查询或重试；
 * success 已建档。
 */
type Phase = 'form' | 'submitting' | 'verifying' | 'pending' | 'success'
/** 待核实面板里的查询说明：unchecked 还没有查询结果，notFound 查到「未建档」，failed 查询本身失败。 */
type Note = 'unchecked' | 'notFound' | 'failed'

const api = useMemberApi()
const queryClient = useQueryClient()
const router = useRouter()
const { auth, pendingCommands } = useAppContext()

// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号与角色只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'
const exit = auth.actor?.role === 'admin' ? { label: '返回会员列表', to: '/admin/members' } : { label: '返回会员列表', to: '/front/members' }

const name = ref('')
const phone = ref('')
const errors = reactive<MemberFormErrors>({})

// 用户改动了某个字段，这个字段上的错误说明就不再对应输入内容，先清掉；表单顶部的说明留到下次提交时更新。
watch(name, () => { delete errors.name })
watch(phone, () => { delete errors.phone })
const formError = ref<string | null>(null)
const phase = ref<Phase>('form')
/** 是否处于待核实面板：上次提交结果未知（或刷新后恢复了记录），页面只提供查询与按原内容重试。 */
const panel = ref(false)
const note = ref<Note>('unchecked')
const result = ref<MemberView | null>(null)
const record = ref<PendingCommand<MemberInput> | null>(null)

const busy = computed(() => phase.value === 'submitting' || phase.value === 'verifying')
const submitting = computed(() => phase.value === 'submitting')
/** 有待核实记录或正在提交时，两项输入冻结为原值，保证重试与首次提交用的是同一份输入。 */
const frozen = computed(() => record.value !== null || submitting.value)
/** 表单里有未提交的内容时，离开页面要先确认。 */
const dirty = computed(() => record.value === null && phase.value === 'form' && (name.value.trim() !== '' || phone.value.trim() !== ''))

function clearErrors(): void {
  delete errors.name
  delete errors.phone
  formError.value = null
}

/** 接管一条待核实记录：输入框显示冻结的原值。 */
function adopt(command: PendingCommand): boolean {
  if (!isMemberInput(command.input)) return false
  record.value = { ...command, input: command.input }
  name.value = command.input.name
  phone.value = command.input.phone ?? ''
  return true
}

// 进入页面时已有本账号的建档待核实记录（刷新、或从横幅进来）：直接进待核实面板并自动查询一次；别的操作的记录留给各自的页面。
const existing = pendingCommands.listFor(owner).find(record => record.operation === 'create_member')
if (existing && adopt(existing)) void verify()

async function submit(): Promise<void> {
  if (busy.value || record.value) return
  clearErrors()
  const normalized = normalizeMemberInput({ name: name.value, phone: phone.value })
  // 前端校验不通过时不生成请求编号，也不发请求。
  if (!normalized.input) {
    Object.assign(errors, normalized.errors)
    return
  }
  const command: PendingCommand<MemberInput> = {
    requestId: newRequestId(), operation: 'create_member', input: normalized.input, savedAt: new Date().toISOString(),
  }
  // 先存记录再发请求：存不下来就不发，避免结果未知时没有编号可查。
  try {
    pendingCommands.save(owner, command)
  } catch {
    formError.value = STORAGE_ERROR
    return
  }
  record.value = command
  phase.value = 'submitting'
  await send(command)
}

/** 重试只读记录里的编号与输入。 */
async function retry(): Promise<void> {
  const command = record.value
  if (!command || busy.value) return
  phase.value = 'submitting'
  await send(command)
}

async function send(command: PendingCommand<MemberInput>): Promise<void> {
  try {
    const member = await api.createMember(command.input, command.requestId)
    // 2xx 但响应体不是会员对象（空串、null 等）：结果按未知处理，记录保留、停在待核实面板，不能带着它进成功态。
    if (!isMemberView(member)) {
      enterPanel()
      return
    }
    confirmed(member)
  } catch (error) {
    // 接口适配把请求失败都包成 ApiError；走到这里的是意料之外的异常，结果同样按未知处理：记录保留，停在待核实面板等用户查询。
    if (!(error instanceof ApiError)) {
      enterPanel()
      return
    }
    if (isUnknownOutcome(error)) {
      // 结果未知：记录保留，只按编号查询，不再发第二次 POST。exit 时全局已跳到服务不可用页，记录留给下次进入再核实。
      if (error.payload.action === 'exit') {
        enterPanel()
        return
      }
      await verify()
      return
    }
    // 401 由全局处理器回登录页，记录留给原账号重新登录后核实。
    if (error.status === 401) {
      enterPanel()
      return
    }
    rejected(error)
  }
}

/** 明确被拒绝（422 / 403 / 404 / 409）：记录清除，表单恢复可编辑，保留已填内容。 */
function rejected(error: ApiError): void {
  forgetRecord()
  panel.value = false
  phase.value = 'form'
  const fields = error.status === 422 ? invalidFields(error) : []
  const inline: Array<'name' | 'phone'> = []
  for (const field of fields) {
    if (field === 'name' || field === 'phone') {
      errors[field] = error.payload.message
      inline.push(field)
    }
  }
  // 422 且每个字段都对得上输入框时只显示行内错误；其余情况在表单顶部显示后端说明。
  if (fields.length === 0 || inline.length !== fields.length) formError.value = error.payload.message
}

/** 进入待核实面板：停留在这里等用户查询或重试。 */
function enterPanel(): void {
  phase.value = 'pending'
  panel.value = true
}

/** 按请求编号查询建档结果；用户点「查询建档结果」与结果未知后的自动核实都走这里。 */
async function verify(): Promise<void> {
  const command = record.value
  if (!command) return
  panel.value = true
  phase.value = 'verifying'
  try {
    const member = await api.getMemberByRequest(command.requestId)
    // 2xx 但响应体不是会员对象：这次查询不算数，按查询失败处理，记录保留。
    if (!isMemberView(member)) {
      queryFailed()
      return
    }
    confirmed(member)
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      phase.value = 'pending'
      note.value = 'notFound'
      return
    }
    if (error instanceof ApiError && error.status === 409) {
      // 编号被别的操作占用：这份记录已无法核实，清掉后按新提交重新开始。
      forgetRecord()
      panel.value = false
      phase.value = 'form'
      formError.value = REQUEST_ID_CONFLICT
      return
    }
    // 其余失败（含意料之外的非 ApiError 异常）：记录保留，面板说明暂时无法查询，用户可稍后再查。
    queryFailed()
  }
}

function queryFailed(): void {
  phase.value = 'pending'
  note.value = 'failed'
}

function confirmed(member: MemberView): void {
  // 让会员列表缓存失效，回到列表时能看到新建的档案。
  void queryClient.invalidateQueries({ queryKey: ['members', owner] })
  // 提交在途时离开了页面，请求在卸载后才成功：记录留给下次进入。这里若删掉，刷新后既没有记录也没有表单内容，
  // 再提交会重复建档；留着的话回到建档页时新实例会按编号查到这次成功。
  if (unmounted) return
  forgetRecord()
  clearErrors()
  result.value = member
  phase.value = 'success'
  note.value = 'unchecked'
}

function forgetRecord(): void {
  const current = record.value
  if (current) pendingCommands.remove(owner, { operation: current.operation, requestId: current.requestId })
  record.value = null
}

/** 「继续建档」：回到空表单，下一次提交会生成新的请求编号。 */
function reset(): void {
  result.value = null
  panel.value = false
  phase.value = 'form'
  name.value = ''
  phone.value = ''
  clearErrors()
}

// 离开确认：表单有未提交内容时用对话框询问；待核实、已建档与提交中直接离开。
const confirming = ref(false)
let leaveResolver: ((leave: boolean) => void) | null = null
/** 页面已卸载：之后请求才成功时不动记录（见 confirmed）。 */
let unmounted = false
/** 用户已在离开确认里选了「放弃」：这次导航结束（成功离开或失败收场）之前，刷新与关闭标签页不再拦。 */
const departing = ref(false)
/** 当前离开确认对应的那次导航的目标路由对象，用户确认「放弃」时记给 departureTarget。 */
let pendingTarget: RouteLocationNormalized | null = null
/**
 * 已确认的那次离开的目标路由对象（离开守卫收到的 to）：失败复位按它认出失败属于哪一次导航——直接目标就是它，
 * 或被守卫改向后的那次导航（改向链上每一跳的 redirectedFrom 都指向它）。
 */
let departureTarget: RouteLocationNormalized | null = null

onBeforeRouteLeave((to) => {
  // 全局的登录失效跳转与服务不可用页直接放行：页面已经把这类错误交给全局处理，草稿守卫不能把跳转拦下来。
  if (to.name === 'login' || to.name === 'unavailable') return true
  if (!dirty.value) return true
  // 已确认的离开被全局守卫改向（如首页按角色改向）：改向后的这次导航是它的延续，用户已经确认过离开，
  // 不再问第二遍，直接放行。目标对象保持为最初确认的那次离开的目标——改向链上每一跳的 redirectedFrom
  // 都指向它（不是上一跳），isConfirmedDeparture 靠它认出整条链；另起的一次独立导航 redirectedFrom 不是它，
  // 落到下面照旧复位标记并重新询问。
  if (departing.value && to.redirectedFrom === departureTarget) {
    return true
  }
  departing.value = false
  // 上一次还没回答的离开请求按「继续填写」处理，只保留最新的一次；已确认的那次离开也随之作废（新导航开始）。
  resolveLeave(false)
  pendingTarget = to
  confirming.value = true
  return new Promise<boolean>(resolve => { leaveResolver = resolve })
})

function resolveLeave(leave: boolean): void {
  confirming.value = false
  const resolve = leaveResolver
  leaveResolver = null
  // 用户确认的离开（页面还没卸载）置 departing 并记下这次导航的目标，失败复位按它认目标；
  // onBeforeUnmount 里那次 resolveLeave(true) 不是用户确认的离开，不置标记。
  if (leave && resolve && !unmounted) {
    departing.value = true
    departureTarget = pendingTarget
  }
  resolve?.(leave)
}

// 对话框被关闭（Esc、点遮罩、「继续填写」）都视为不离开。
watch(confirming, open => { if (!open) resolveLeave(false) })

/** 已确认的离开以失败收场而页面还在：结束 departing，之后的离开确认与刷新拦截恢复原判定。 */
function endDeparture(): void {
  departing.value = false
  departureTarget = null
}

/**
 * 这次导航是不是已确认的那次离开：直接目标就是它，或者它是被守卫改向后的那次——改向后的导航从离开守卫
 * 重新跑一遍、可能以失败或抛错收场，而它自己的 `redirectedFrom` 指向原目标（Vue Router 4.6.4 的
 * `pushWithRedirect` 递归时把最初目标一路传给改向链上的每一跳，不是上一跳）。改向本身不上报 afterEach，
 * 会失败的是改向后的那次，靠 redirectedFrom 认出。
 * 与会员资料修改页（`MemberEditPage.vue`）的 `isConfirmedDeparture` 是同一设计，改其中一处时一并看另一处。
 */
function isConfirmedDeparture(to: RouteLocationNormalized): boolean {
  return to === departureTarget || to.redirectedFrom === departureTarget
}

/**
 * 已确认的离开以失败收场而页面还在时的复位：导航被中止、被别的导航取代走 afterEach；导航抛错
 * （守卫或路由组件加载抛出异常）不经过 afterEach，由 router.onError 复位。两处的失败复位都只认已确认的
 * 那次导航（isConfirmedDeparture）；别的导航（包括被取代的旧导航）的失败上报不复位它——两次都已确认的
 * 导航在途时，较早那次被取代后的失败上报不能误清最新一次。
 * 导航成功不进这两个回调，随页面卸载清理。
 */
const removeAfterEach = router.afterEach((to, _from, failure) => {
  if (!failure || !departing.value || !isConfirmedDeparture(to)) return
  endDeparture()
})

const removeOnError = router.onError((_error, to) => {
  if (!departing.value || !isConfirmedDeparture(to)) return
  endDeparture()
})

/**
 * 刷新或关闭标签页（beforeunload）要不要拦：判定与站内离开守卫同源（dirty），另加三类——
 * 提交中（submitting）或核实中（verifying）时请求还在途，离开会丢掉拿到结果的机会；待核实
 * （pending）时档案可能已经建立，离开前都要拦。空表单且空闲、已建档（success）不拦；用户已在
 * 离开确认里选「放弃」（departing）后、这次导航结束前不拦。与站内守卫的差别：守卫里新导航会先
 * 作废旧确认再重新问（被守卫改向的延续不算新导航，不问第二遍），刷新与关闭没有导航对象可认，
 * departing 为真时一律不拦。
 */
function needsUnloadGuard(): boolean {
  if (departing.value) return false
  return dirty.value || phase.value === 'submitting' || phase.value === 'verifying' || phase.value === 'pending'
}

/** beforeunload 的监听：需要拦时取消事件并给 returnValue 赋值（Chromium 与 Firefox 的既有写法都要），确认框由浏览器自己显示，页面不加自定义文案。 */
function handleBeforeUnload(event: BeforeUnloadEvent): void {
  if (!needsUnloadGuard()) return
  event.preventDefault()
  event.returnValue = ''
}

onMounted(() => window.addEventListener('beforeunload', handleBeforeUnload))

onBeforeUnmount(() => {
  unmounted = true
  removeAfterEach()
  removeOnError()
  window.removeEventListener('beforeunload', handleBeforeUnload)
  if (leaveResolver) resolveLeave(true)
})
</script>
