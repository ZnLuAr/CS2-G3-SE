<template>
  <div class="account-link" aria-label="关联档案">
    <h3 class="account-link__title">{{ hasLink ? '移交档案' : '关联档案' }}</h3>
    <NoticeBar v-if="panelError" variant="err">{{ panelError }}</NoticeBar>
    <NoticeBar v-if="panelNotice" variant="ok">{{ panelNotice }}</NoticeBar>
    <!-- 结果未知：不重发关联或移交请求，按这次提交的账号编号核实 -->
    <NoticeBar v-if="pending.active" variant="warn" title="结果待核实">
      <p v-if="pending.phase === 'verifying'">正在查询操作结果…</p>
      <p v-else-if="pending.note === 'notFound'">暂时查不到这次操作的结果，可以稍后再查。</p>
      <p v-else-if="pending.note === 'failed'">暂时无法查询，请稍后再试。</p>
      <template #actions>
        <button type="button" class="btn btn-secondary" :disabled="pending.phase === 'verifying'" @click="verifyPending">
          {{ pending.phase === 'verifying' ? '正在查询…' : '再查一次' }}
        </button>
      </template>
    </NoticeBar>

    <!-- 验收要点：先展示目标账号、旧关联与要关联的档案，确认后才提交 -->
    <dl class="kv account-link__section">
      <dt>目标账号</dt>
      <dd>{{ account.username }}（账号 <span class="num">{{ account.id }}</span>，{{ roleLabel(account.role) }}）</dd>
      <dt>当前关联</dt>
      <dd v-if="currentLinkText">{{ currentLinkText }}</dd>
      <dd v-else class="empty-cell">尚未关联档案</dd>
    </dl>

    <!-- 会员账号搜会员档案；教练档案没有查询接口，只能按编号输入。前台与管理员账号根本不会进这个面板。 -->
    <div v-if="account.role === 'member'" class="account-link__picker">
      <div class="search">
        <input v-model="memberKeyword" class="input" type="search" placeholder="按姓名搜索" aria-label="会员姓名" :readonly="busy" />
        <button type="button" class="btn btn-secondary" :disabled="busy" @click="searchMembers">搜索</button>
      </div>
      <p v-if="memberSearchError" class="field__error" role="alert">{{ memberSearchError }}</p>
      <ul v-if="memberResults.length > 0" class="account-link__results">
        <li v-for="member in memberResults" :key="member.id">
          <span class="num">{{ member.id }}</span>
          <span class="account-link__result-name">{{ member.name }} · <span class="account-link__result-status">{{ member.status === 'archived' ? '已归档' : '有效' }}</span></span>
          <button type="button" class="btn btn-quiet" :disabled="busy" @click="selectMember(member.id)">选择</button>
        </li>
      </ul>
      <!-- 编号直输用与新建表单相同的「标签 → 帮助 → 输入」排法，不靠占位符当标签 -->
      <FormField id="account-link-member-id" label="会员编号" hint="搜索列表里没有时，直接输入会员编号。">
        <template #default="{ id, describedby }">
          <div class="account-link__manual">
            <input
              :id="id"
              v-model="manualMemberId"
              class="input"
              type="text"
              inputmode="numeric"
              maxlength="19"
              :aria-describedby="describedby"
              :readonly="busy"
              @input="onMemberIdInput"
            />
            <button type="button" class="btn btn-secondary" :disabled="busy || !isEntityId(manualMemberId)" @click="selectMember(manualMemberId)">
              使用编号 <span class="num">{{ manualMemberId || '—' }}</span>
            </button>
          </div>
        </template>
      </FormField>
    </div>
    <div v-else-if="account.role === 'coach'" class="account-link__picker">
      <FormField
        id="account-link-coach-id"
        label="教练编号"
        hint="教练档案查询功能尚未提供，请按编号输入。"
        :error="coachIdInvalid ? '教练编号应是不以 0 开头的正整数。' : undefined"
      >
        <template #default="{ id, invalid, describedby }">
          <input
            :id="id"
            v-model="coachIdInput"
            class="input"
            type="text"
            inputmode="numeric"
            maxlength="19"
            :aria-invalid="invalid"
            :aria-describedby="describedby"
            :readonly="busy"
            @input="onCoachIdInput"
          />
        </template>
      </FormField>
    </div>

    <div class="form__actions">
      <button type="button" class="btn btn-quiet" :disabled="busy" @click="emit('close')">取消</button>
      <button
        type="button"
        class="btn btn-secondary"
        :disabled="busy || selected === null || (account.role === 'coach' && coachIdInvalid)"
        @click="confirming = true"
      >
        {{ submitting ? '正在提交…' : hasLink ? '确认移交' : '确认关联' }}
      </button>
    </div>

    <ConfirmDialog
      v-model:open="confirming"
      :title="hasLink ? '确认移交档案？' : '确认关联档案？'"
      :message="confirmMessage"
      :confirm-label="hasLink ? '确认移交' : '确认关联'"
      @confirm="submitLink"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import axios from 'axios'
import { useAppContext } from '../../../app/context'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import FormField from '../../../shared/components/FormField.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { ApiError, isUnknownOutcome, loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../shared/api/types'
import { useMemberApi, type MemberView } from '../../members/api'
import { isAccountView, useAccountApi, type AccountView } from '../api'
import { roleLabel } from '../validation'

const props = defineProps<{ account: AccountView }>()
const emit = defineEmits<{ close: [] }>()

const api = useAccountApi()
const memberApi = useMemberApi()
const queryClient = useQueryClient()
const { auth } = useAppContext()
const owner = auth.actor?.accountId ?? 'anonymous'

const hasLink = computed(() => props.account.memberId !== null || props.account.coachId !== null)

/** 当前旧关联的描述；会员姓名用附属查询，失败只显示编号。 */
const currentMemberId = computed(() => props.account.memberId)
const { data: currentMember } = useQuery({
  queryKey: ['member-name', owner, currentMemberId],
  queryFn: ({ queryKey, signal }) => memberApi.getMember(queryKey[2] as EntityId, signal),
  enabled: computed(() => currentMemberId.value !== null),
  retry: false,
})
const currentLinkText = computed(() => {
  if (props.account.memberId !== null) {
    const name = currentMember.value?.name
    return `会员 ${props.account.memberId}${name ? ` · ${name}` : ''}`
  }
  if (props.account.coachId !== null) return `教练 ${props.account.coachId}`
  return ''
})

// 会员搜索：关键字提交后才发请求；搜索结果与搜索失败都不影响已选档案。
const memberKeyword = ref('')
const memberResults = ref<MemberView[]>([])
const memberSearchError = ref<string | null>(null)
const manualMemberId = ref('')
const coachIdInput = ref('')
const coachIdInvalid = computed(() => coachIdInput.value !== '' && !isEntityId(coachIdInput.value))
/** 已选档案；null 表示还没选。 */
const selected = ref<EntityId | null>(null)

const confirming = ref(false)
const busy = ref(false)
const submitting = computed(() => busy.value)
const panelError = ref<string | null>(null)
const panelNotice = ref<string | null>(null)
/** 一次关联或移交请求在提交时的记录：账号、档案类型、档案编号，以及首次关联还是移交。 */
interface LinkCommand {
  accountId: EntityId
  kind: 'member' | 'coach'
  profileId: EntityId
  method: 'link' | 'relink'
}
/** 结果未知状态，结构与详情面板的 pending 一致。command 是提交时记下的那次请求，核实与成功提示都以它为准，不读之后还能修改的输入；recordId 是核实用的账号编号。 */
const pending = reactive<{ active: boolean; phase: 'idle' | 'verifying'; note: 'unchecked' | 'notFound' | 'failed'; command: LinkCommand | null; recordId: EntityId | null }>({
  active: false, phase: 'idle', note: 'unchecked', command: null, recordId: null,
})

const confirmMessage = computed(() => {
  const target = selected.value === null ? '' : describeTarget(selected.value)
  const account = `${props.account.username}（账号 ${props.account.id}）`
  if (!hasLink.value) return `将把账号 ${account}关联到 ${target}。`
  let message = `将把账号 ${account}移交到 ${target}。`
  if (currentLinkText.value) message += `原关联的档案 ${currentLinkText.value} 将同时解除关联。`
  return message
})

/** 关联目标与成功提示的描述；搜索结果里的姓名只用于展示与确认文案。 */
function describeTarget(id: EntityId): string {
  if (props.account.role === 'member') {
    const member = memberResults.value.find(item => item.id === id) ?? currentMember.value
    return `会员 ${id}${member && member.id === id ? ` · ${member.name}` : ''}`
  }
  return `教练 ${id}`
}

/** 会员搜索的请求代号：每次搜索加一，回调据此只采用最后一次搜索的结果。 */
let searchSeq = 0

/** 搜索结果里的姓名只用于展示与确认文案；已归档档案仍可关联（合同允许 active 和 archived 档案登录），不额外拦截。 */
async function searchMembers(): Promise<void> {
  const seq = ++searchSeq
  // 新一次搜索先清掉上一次的结果行：这次搜索失败时不把旧行留在面板上误导选择。
  memberResults.value = []
  memberSearchError.value = null
  try {
    const page = await memberApi.listMembers({ page: 1, pageSize: 10, keyword: memberKeyword.value.trim() || undefined })
    // 先发出的搜索后回来：结果或错误说明都不属于当前的搜索词，丢弃。
    if (seq !== searchSeq) return
    memberResults.value = page.items
  } catch (error) {
    if (seq !== searchSeq) return
    memberSearchError.value = error instanceof ApiError ? loadFailureMessage(error) : '暂时无法搜索会员，请稍后重试。'
  }
}

/** 只保留数字；值没变化时也把输入框里的非法字符去掉。 */
function onMemberIdInput(event: Event): void {
  const input = event.target as HTMLInputElement
  const next = input.value.replace(/\D/g, '')
  if (input.value !== next) input.value = next
  manualMemberId.value = next
}

function onCoachIdInput(event: Event): void {
  const input = event.target as HTMLInputElement
  const next = input.value.replace(/\D/g, '')
  if (input.value !== next) input.value = next
  coachIdInput.value = next
  selected.value = isEntityId(next) ? next : null
}

function selectMember(id: EntityId): void {
  selected.value = id
}

function clearMessages(): void {
  panelError.value = null
  panelNotice.value = null
  pending.active = false
  pending.phase = 'idle'
  pending.command = null
  pending.recordId = null
}

/** 发送关联或移交请求并处理结果。写入进行中直接返回，所以核实期间（同样持有 busy）发不出新的请求。 */
async function submitLink(): Promise<void> {
  if (!props.account || selected.value === null || busy.value) return
  confirming.value = false
  // 提交时记下这次请求：之后的输入还能修改，核实与成功提示都以这份记录为准。
  const command: LinkCommand = {
    accountId: props.account.id,
    kind: props.account.role === 'member' ? 'member' : 'coach',
    profileId: selected.value,
    method: hasLink.value ? 'relink' : 'link',
  }
  busy.value = true
  clearMessages()
  const target = command.kind === 'member' ? { memberId: command.profileId } : { coachId: command.profileId }
  try {
    // 按账号是否已有关联选动词：无关联用 POST（首次关联），已有关联用 PUT（移交）。
    // 这是前端的用词规则，不是服务端前提：服务端 PUT 在账号没有关联时同样建立关联，POST 在账号已有关联时返回 409。
    const updated = command.method === 'relink'
      ? await api.relinkAccountProfile(command.accountId, target)
      : await api.linkAccountProfile(command.accountId, target)
    // 2xx 但响应体不是账号对象：结果按未知处理，按提交的账号编号核实。
    if (!isAccountView(updated)) {
      enterPending(command, command.accountId)
      await verifyByCommand(command, command.accountId)
      return
    }
    await applyLinkResult(command)
  } catch (caught) {
    if (axios.isCancel(caught)) {
      // 会话取消（登出或切换身份）中断了请求：这次请求属于原会话，不再核实。
      return
    }
    if (!(caught instanceof ApiError)) {
      // 连接中断、超时这类拿不到错误体的失败：结果未知，按提交的账号编号核实。
      enterPending(command, command.accountId)
      await verifyByCommand(command, command.accountId)
      return
    }
    if (isUnknownOutcome(caught)) {
      // 结果未知：不自动重发关联或移交请求，按后端回填的账号编号核实，错误里没有编号时用提交的账号编号。exit 由全局处理跳服务不可用页。
      const recordId = caught.payload.recordId ?? command.accountId
      enterPending(command, recordId)
      if (caught.payload.action !== 'exit') await verifyByCommand(command, recordId)
      return
    }
    if (caught.status === 401) return // 全局处理器回登录页
    // 另一位管理员在这个面板加载后把这个账号关联了出去：重取详情，详情带上关联后面板才切到移交。移交仍要经过确认对话框，这里不发 PUT。
    if (caught.status === 409 && caught.payload.message.includes('目标账号已关联')) {
      await queryClient.invalidateQueries({ queryKey: ['account', owner, props.account.id] })
    }
    // 409 / 404 / 422：输入保留（验收要点），面板顶部显示对应说明，用户改选后可再次提交。
    panelError.value = linkFailureMessage(caught)
  } finally {
    busy.value = false
  }
}

function linkFailureMessage(error: ApiError): string {
  if (error.status === 404) {
    // 按后端说明区分是账号不存在还是会员、教练档案不存在，不按账号的角色推断。
    const message = error.payload.message
    if (message.includes('账号不存在')) return '没有找到这个账号。'
    if (message.includes('教练档案不存在')) return '没有找到对应的教练档案，请确认编号。'
    if (message.includes('会员档案不存在')) return '没有找到对应的会员档案，请确认编号。'
    return '没有找到对应档案，请确认编号。'
  }
  if (error.status === 409) {
    const message = error.payload.message
    if (message.includes('已停用')) return '这个教练档案已停用，不能关联。'
    if (message.includes('不是会员账号') || message.includes('不是教练账号')) return '这个账号的角色与档案类型不匹配。'
    if (message.includes('目标账号已关联')) return '该账号已关联其他档案，请改用移交。'
    return '这个档案已关联其他账号。'
  }
  return loadFailureMessage(error)
}

function enterPending(command: LinkCommand, recordId: EntityId): void {
  pending.active = true
  pending.command = command
  pending.recordId = recordId
  pending.note = 'unchecked'
  pending.phase = 'idle'
}

/** 用户点「再查一次」的入口：关联或移交请求进行中、另一次核实进行中时都不重复发起。提交后的自动核实由 submitLink 在同一个 busy 里直接调 verifyByCommand。 */
async function verifyPending(): Promise<void> {
  const command = pending.command
  const id = pending.recordId
  if (!command || !id || busy.value) return
  busy.value = true
  try {
    await verifyByCommand(command, id)
  } finally {
    busy.value = false
  }
}

/** 按账号编号核实关联或移交的结果；调用方已经持有 busy，核实期间发不出新的关联或移交请求，比较用的是提交时记下的请求。 */
async function verifyByCommand(command: LinkCommand, id: EntityId): Promise<void> {
  pending.phase = 'verifying'
  try {
    // 直接调用接口适配而不是经过查询缓存：同一个查询键上在途的读取会被交给第二个调用方，
    // 详情面板的停用核实正在等响应时，这里拿到的可能是本次提交之前发出的那次读取，读到的是旧关联。
    // 公共客户端在没有传入 signal 时仍然挂上会话取消信号，登出或切换身份照样中止这次读取。
    const view = await api.getAccount(id)
    // 取回的必须正是这个编号的账号，不是的按查询失败处理。
    if (!isAccountView(view) || view.id !== id) {
      pending.phase = 'idle'
      pending.note = 'failed'
      return
    }
    // 查到的关联要与提交的档案一致才算成功；不一致说明这次请求没有落地，或落在了别的档案上（极少数竞态下的结果）。
    const linkedId = command.kind === 'member' ? view.memberId : view.coachId
    if (linkedId !== command.profileId) {
      pending.active = false
      await invalidate()
      panelError.value = '这次操作的结果与提交的档案不一致，请刷新后核对。'
      return
    }
    await applyLinkResult(command)
  } catch (caught) {
    pending.phase = 'idle'
    pending.note = caught instanceof ApiError && caught.status === 404 ? 'notFound' : 'failed'
  }
}

async function invalidate(): Promise<void> {
  await queryClient.invalidateQueries({ queryKey: ['accounts', owner] })
  await queryClient.invalidateQueries({ queryKey: ['account', owner, props.account.id] })
  await queryClient.invalidateQueries({ queryKey: ['member-name', owner] })
}

/** 关联或移交成功的收尾：让列表、详情与会员姓名的缓存失效，成功提示用提交时的动作与档案组成。直接成功与核实成功都走这里。 */
async function applyLinkResult(command: LinkCommand): Promise<void> {
  await invalidate()
  pending.active = false
  pending.phase = 'idle'
  pending.recordId = null
  panelNotice.value = `已${command.method === 'relink' ? '移交' : '关联'} ${describeTarget(command.profileId)}。`
  // 面板回到展示态；详情缓存失效后已经重新拉取，旧关联一栏显示新结果。
  selected.value = null
}
</script>
